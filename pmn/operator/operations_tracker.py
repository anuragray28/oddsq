"""Durable production status and cycle history for OddsQ.

The tracker is deterministic and makes no network or LLM calls. It turns the
hot database, published payload, and cycle result into a current JSON status,
an append-only JSONL history, and a human-readable operator report.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ..orchestrator.config import get_db_path, get_out_dir, load_config
from ..storage.db import init_db
from ..publish.atomic import write_json_atomic

WINDOWS = ("1h", "6h", "24h", "7d", "30d")


def _iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _age_seconds(value: Any, now: datetime) -> int | None:
    parsed = _parse(value)
    return max(0, int((now - parsed).total_seconds())) if parsed else None


def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _one(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> dict[str, Any]:
    try:
        row = conn.execute(sql, tuple(params)).fetchone()
        return dict(row) if row else {}
    except sqlite3.Error:
        return {}


def _all(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    try:
        return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]
    except sqlite3.Error:
        return []


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


_PUBLIC_CONTEXT_ONLY_KEYS = {
    # The asset rail is refreshed from direct Polymarket event snapshots and
    # uses an event-level synthetic ID. It has no matching hot market-state
    # row, so it is reported separately rather than as a false drift.
    "assetPredictions",
    "relatedMarkets",
    "related_markets",
    "eventContext",
    "event_context",
    "sourceLinks",
    "source_links",
    "articleSources",
    "article_sources",
}


def _public_items(value: Any) -> Iterable[dict[str, Any]]:
    """Yield standalone visible-card rows, never editorial context children."""
    if isinstance(value, dict):
        if value.get("marketId") or value.get("market_id"):
            yield value
        for key, child in value.items():
            if key in _PUBLIC_CONTEXT_ONLY_KEYS:
                continue
            yield from _public_items(child)
    elif isinstance(value, list):
        for child in value:
            yield from _public_items(child)


def _current_market_values(conn: sqlite3.Connection, market_ids: set[str]) -> tuple[dict[str, dict[str, Any]], int]:
    """Read the hot current-state table once, with an archive-only fallback.

    Public cards are created from ``market_current_state``. Comparing them to a
    separately retained historical snapshot can flag a false drift even when
    the visible number is current. The fallback keeps older local test and
    rollback databases observable without making the archive a normal hot-path
    dependency.
    """
    if not market_ids:
        return {}, 0
    latest: dict[str, dict[str, Any]] = {}
    current_state_rows = 0
    ids = sorted(market_ids)
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        placeholders = ",".join("?" for _ in chunk)
        rows = _all(
            conn,
            f"SELECT market_id, probability, observed_at FROM market_current_state WHERE market_id IN ({placeholders})",
            chunk,
        )
        for row in rows:
            if row.get("probability") is not None:
                latest[str(row["market_id"])] = {**row, "source": "market_current_state"}
                current_state_rows += 1

    missing = [market_id for market_id in ids if market_id not in latest]
    for start in range(0, len(missing), 250):
        chunk = missing[start:start + 250]
        if not chunk:
            continue
        placeholders = ",".join("?" for _ in chunk)
        rows = _all(
            conn,
            f"""
            SELECT s.market_id, s.probability, s.observed_at
            FROM market_snapshots s
            JOIN (
                SELECT market_id, MAX(observed_at) AS observed_at
                FROM market_snapshots
                WHERE market_id IN ({placeholders})
                GROUP BY market_id
            ) newest
              ON newest.market_id = s.market_id AND newest.observed_at = s.observed_at
            """,
            chunk,
        )
        for row in rows:
            if row.get("probability") is not None:
                latest[str(row["market_id"])] = {**row, "source": "market_snapshots_fallback"}
    return latest, current_state_rows


def _window_evidence_frames(
    conn: sqlite3.Connection,
    market_ids: set[str],
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Load complete historical movement frames for public carry-forward proof."""
    if not market_ids:
        return {}
    frames: dict[tuple[str, str, str], dict[str, Any]] = {}
    ids = sorted(market_ids)
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        placeholders = ",".join("?" for _ in chunk)
        rows = _all(
            conn,
            f"""
            SELECT market_id, window, checked_at, current_probability,
                   previous_probability, delta_points
            FROM market_window_scan_ledger
            WHERE result_status='checked'
              AND market_id IN ({placeholders})
            """,
            chunk,
        )
        for row in rows:
            checked_at = _parse(row.get("checked_at"))
            if not checked_at:
                continue
            key = (
                str(row.get("market_id") or "").strip(),
                str(row.get("window") or "").strip().lower(),
                _iso(checked_at),
            )
            frames[key] = row
    return frames


def _matches_evidence_frame(item: dict[str, Any], frame: dict[str, Any] | None) -> bool:
    """Require the visible movement triple to match one stored source frame."""
    if not frame:
        return False
    visible = (
        _number(item.get("probability"))
        if item.get("probability") is not None
        else _number(item.get("currentProbability"))
    )
    previous = _number(item.get("previousProbability", item.get("previous_probability")))
    delta = _number(item.get("deltaPoints", item.get("delta_points")))
    expected = (
        _number(frame.get("current_probability")),
        _number(frame.get("previous_probability")),
        _number(frame.get("delta_points")),
    )
    if any(value is None for value in (visible, previous, delta, *expected)):
        return False
    return all(abs(actual - wanted) <= 0.05 for actual, wanted in zip((visible, previous, delta), expected))


def _public_drift(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    asset_snapshot_items = sum(
        1
        for item in (payload.get("assetPredictions") or [])
        if isinstance(item, dict)
        and (item.get("marketId") or item.get("market_id"))
        and item.get("probability") is not None
    )
    displayed: dict[str, dict[str, Any]] = {}
    for item in _public_items(payload):
        market_id = str(item.get("marketId") or item.get("market_id") or "")
        if not market_id:
            continue
        shown = item.get("currentProbability", item.get("current_probability", item.get("probability")))
        if shown is None:
            shown = item.get("probability")
        shown_value = _number(shown)
        if shown_value is None:
            continue
        evidence_at = next(
            (
                _parse(item.get(key))
                for key in (
                    "evidenceObservedAt", "evidence_observed_at", "observedAt", "observed_at",
                    "updatedAt", "updated_at", "lastRefreshedAt", "last_refreshed_at",
                    "lastUpdatedAt", "last_updated_at",
                )
                if item.get(key) and _parse(item.get(key))
            ),
            None,
        )
        candidate = {
            "probability": shown_value,
            "previousProbability": item.get("previousProbability", item.get("previous_probability")),
            "deltaPoints": item.get("deltaPoints", item.get("delta_points")),
            "window": item.get("window", item.get("storyWindow", item.get("story_window"))),
            "evidence_at": evidence_at,
        }
        existing = displayed.get(market_id)
        # The same story can appear in the hero, ticker, and native window. Use
        # the newest visible evidence rather than whichever surface is walked
        # first, otherwise a legitimate carry-forward can create false drift.
        if (
            existing is None
            or (
                evidence_at is not None
                and (existing.get("evidence_at") is None or evidence_at > existing["evidence_at"])
            )
        ):
            displayed[market_id] = candidate

    latest_values, current_state_rows = _current_market_values(conn, set(displayed))
    evidence_frames = _window_evidence_frames(conn, set(displayed))
    mismatches: list[dict[str, Any]] = []
    evidence_newer_than_state: list[dict[str, Any]] = []
    evidence_older_than_state: list[dict[str, Any]] = []
    unverified_older_evidence: list[dict[str, Any]] = []
    for market_id, public_value in displayed.items():
        latest = latest_values.get(market_id)
        if not latest or latest.get("probability") is None:
            continue
        shown_value = float(public_value["probability"])
        public_observed_at = public_value.get("evidence_at")
        state_observed_at = _parse(latest.get("observed_at"))
        if public_observed_at and state_observed_at and public_observed_at > state_observed_at:
            evidence_newer_than_state.append({
                "market_id": market_id,
                "public_evidence_at": _iso(public_observed_at),
                "state_observed_at": _iso(state_observed_at),
                "source": latest.get("source"),
            })
            continue
        if public_observed_at and state_observed_at and public_observed_at < state_observed_at:
            window = str(public_value.get("window") or "").strip().lower()
            frame_key = (market_id, window, _iso(public_observed_at))
            frame = evidence_frames.get(frame_key)
            if _matches_evidence_frame(public_value, frame):
                evidence_older_than_state.append({
                    "market_id": market_id,
                    "window": window,
                    "public_evidence_at": _iso(public_observed_at),
                    "state_observed_at": _iso(state_observed_at),
                    "source": latest.get("source"),
                })
                continue
            unverified_older_evidence.append({
                "market_id": market_id,
                "window": window,
                "public_evidence_at": _iso(public_observed_at),
                "state_observed_at": _iso(state_observed_at),
                "source": latest.get("source"),
                "reason": "no_exact_complete_window_frame",
            })
            mismatches.append({
                "market_id": market_id,
                "shown": shown_value,
                "latest_probability": float(latest["probability"]),
                "drift_points": round(shown_value - float(latest["probability"]), 4),
                "observed_at": latest.get("observed_at"),
                "public_evidence_at": _iso(public_observed_at),
                "source": latest.get("source"),
                "reason": "no_exact_complete_window_frame",
            })
            continue
        drift = round(shown_value - float(latest["probability"]), 4)
        if abs(drift) > 0.5:
            mismatches.append({
                "market_id": market_id,
                "shown": shown_value,
                "latest_probability": float(latest["probability"]),
                "drift_points": drift,
                "observed_at": latest.get("observed_at"),
                "public_evidence_at": _iso(public_observed_at) if public_observed_at else None,
                "source": latest.get("source"),
            })
    return {
        "mode": "shadow",
        "checked_markets": len(displayed),
        "current_state_rows": current_state_rows,
        "archive_fallback_rows": sum(1 for row in latest_values.values() if row.get("source") == "market_snapshots_fallback"),
        "missing_current_values": max(0, len(displayed) - len(latest_values)),
        "separately_refreshed_asset_items": asset_snapshot_items,
        "public_evidence_newer_than_state_count": len(evidence_newer_than_state),
        "public_evidence_newer_than_state": evidence_newer_than_state[:25],
        "public_evidence_older_than_state_count": len(evidence_older_than_state),
        "public_evidence_older_than_state": evidence_older_than_state[:25],
        "unverified_older_public_evidence_count": len(unverified_older_evidence),
        "unverified_older_public_evidence": unverified_older_evidence[:25],
        "mismatch_count": len(mismatches),
        "mismatches": mismatches[:25],
    }


def build_operations_status(
    conn: sqlite3.Connection,
    out_dir: Path,
    *,
    cycle_results: dict[str, Any] | None = None,
    heisenberg_enabled: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    latest_snapshot = _one(conn, "SELECT MAX(observed_at) AS observed_at, COUNT(*) AS total FROM market_current_state")
    latest_snapshot_source = "market_current_state"
    if not latest_snapshot.get("observed_at"):
        latest_snapshot = _one(conn, "SELECT MAX(observed_at) AS observed_at, COUNT(*) AS total FROM market_snapshots")
        latest_snapshot_source = "market_snapshots_fallback"
    queue_rows = _all(
        conn,
        "SELECT status, COUNT(*) AS count, MIN(next_due_at) AS oldest_due FROM market_scan_queue GROUP BY status",
    )
    queue = {str(row.get("status")): int(row.get("count") or 0) for row in queue_rows}
    oldest_pending = next((row.get("oldest_due") for row in queue_rows if row.get("status") == "pending"), None)
    windows: dict[str, Any] = {}
    for window in WINDOWS:
        state = _one(
            conn,
            """
            SELECT COUNT(*) AS state_rows,
                   SUM(CASE WHEN is_public_candidate=1 THEN 1 ELSE 0 END) AS candidates,
                   MAX(checked_at) AS checked_at,
                   MAX(evidence_observed_at) AS newest_evidence,
                   MIN(CASE WHEN skip_reason IS NULL THEN evidence_observed_at END) AS oldest_evidence
            FROM market_window_state WHERE window=?
            """,
            (window,),
        )
        windows[window] = {
            **state,
            "checked_age_seconds": _age_seconds(state.get("checked_at"), now),
            "newest_evidence_age_seconds": _age_seconds(state.get("newest_evidence"), now),
            "oldest_evidence_age_seconds": _age_seconds(state.get("oldest_evidence"), now),
        }

    # ``out/current`` is the atomically promoted public edition. The root
    # output path can legitimately retain an older candidate, so inspecting it
    # produces stale health findings for an otherwise current website.
    current_home_path = out_dir / "current" / "frontend" / "v2" / "home.json"
    home_path = current_home_path if current_home_path.exists() else out_dir / "frontend" / "v2" / "home.json"
    home = _load_json(home_path)
    drift = _public_drift(conn, home)
    public_counts = {}
    for window in WINDOWS:
        rows = home.get("windowSections", home.get("window_sections", {}))
        public_counts[window] = len(rows.get(window, [])) if isinstance(rows, dict) and isinstance(rows.get(window), list) else 0

    current_qa_path = out_dir / "current" / "operator" / "public_qa_latest.json"
    qa_path = current_qa_path if current_qa_path.exists() else out_dir / "operator" / "public_qa_latest.json"
    qa = (cycle_results or {}).get("public_qa") or _load_json(qa_path)
    errors: list[dict[str, str]] = []
    for stage, result in (cycle_results or {}).items():
        if not isinstance(result, dict):
            continue
        if result.get("error") or str(result.get("status", "")).lower() in {"fail", "failed", "error"}:
            errors.append({"stage": stage, "error": str(result.get("error") or result.get("status"))})

    risks: list[str] = []
    snapshot_age = _age_seconds(latest_snapshot.get("observed_at"), now)
    if snapshot_age is None or snapshot_age > 7200:
        risks.append("latest_market_snapshot_is_stale")
    if drift["mismatch_count"]:
        risks.append("public_probability_drift")
    if drift["unverified_older_public_evidence_count"]:
        risks.append("public_evidence_unverified")
    if heisenberg_enabled:
        if queue.get("dead", 0):
            risks.append("dead_heisenberg_jobs")
        oldest_pending_age = _age_seconds(oldest_pending, now)
        if oldest_pending_age is not None and oldest_pending_age > 21600:
            risks.append("heisenberg_queue_starvation")
    if errors:
        risks.append("cycle_stage_errors")
    if str(qa.get("safe_to_publish", qa.get("safeToPublish", "yes"))).lower() == "no":
        risks.append("public_qa_rejected")

    detect_heisenberg = (cycle_results or {}).get("detect_heisenberg_long", {})
    heisenberg_requests = int(detect_heisenberg.get("heisenberg_requests", 0)) if detect_heisenberg.get("enabled") else 0

    return {
        "schema_version": 2,
        "checked_at": _iso(now),
        "cycle_id": (cycle_results or {}).get("_cycle_id"),
        "edition_id": (cycle_results or {}).get("_edition_id"),
        "status": "healthy" if not risks else "degraded",
        "risks": risks,
        "source": {
            "latest_snapshot_at": latest_snapshot.get("observed_at"),
            "latest_snapshot_age_seconds": snapshot_age,
            "snapshot_rows": int(latest_snapshot.get("total") or 0),
            "snapshot_source": latest_snapshot_source,
        },
        "heisenberg_enabled": heisenberg_enabled,
        "heisenberg_requests": heisenberg_requests,
        "heisenberg_queue": {
            "counts": queue,
            "oldest_pending_due_at": oldest_pending,
            "oldest_pending_age_seconds": _age_seconds(oldest_pending, now),
        },
        "windows": windows,
        "public": {
            "generated_at": home.get("generatedAt") or home.get("generated_at"),
            "artifact_age_seconds": _age_seconds(home.get("generatedAt") or home.get("generated_at"), now),
            "window_counts": public_counts,
            "probability_truth_check": drift,
        },
        "public_qa": qa,
        "mysql_archive": (cycle_results or {}).get("mysql_archive", {}),
        "timing": (cycle_results or {}).get("_timing", {}),
        "errors": errors,
    }


def _canonical_health(status: dict[str, Any]) -> dict[str, Any]:
    """Return the one compact health artifact attached to a candidate edition."""
    public = status.get("public") or {}
    truth = public.get("probability_truth_check") or {}
    qa = status.get("public_qa") or {}
    return {
        "schema_version": 1,
        "checked_at": status.get("checked_at"),
        "cycle_id": status.get("cycle_id"),
        "edition_id": status.get("edition_id"),
        "status": status.get("status"),
        "publication_gate": "shadow",
        "source_freshness_seconds": (status.get("source") or {}).get("latest_snapshot_age_seconds"),
        "probability_truth": {
            "mode": truth.get("mode", "shadow"),
            "checked_markets": truth.get("checked_markets", 0),
            "mismatch_count": truth.get("mismatch_count", 0),
            "missing_current_values": truth.get("missing_current_values", 0),
            "separately_refreshed_asset_items": truth.get("separately_refreshed_asset_items", 0),
            "carry_forward_evidence_count": truth.get("public_evidence_older_than_state_count", 0),
            "unverified_older_evidence_count": truth.get("unverified_older_public_evidence_count", 0),
        },
        "window_counts": public.get("window_counts") or {},
        "heisenberg_requests": status.get("heisenberg_requests", 0),
        "telegram_status": "not_evaluated_in_cycle",
        "public_qa": {
            "status": qa.get("status"),
            "safe_to_publish": qa.get("safe_to_publish", qa.get("safeToPublish")),
        },
    }


def _markdown(status: dict[str, Any]) -> str:
    lines = [
        "# OddsQ Operations Status",
        "",
        f"- Checked: `{status['checked_at']}`",
        f"- Overall: **{status['status'].upper()}**",
        f"- Risks: {', '.join(status['risks']) if status['risks'] else 'none'}",
        f"- Latest market snapshot age: `{status['source'].get('latest_snapshot_age_seconds')}` seconds",
        f"- Public probability mismatches: `{status['public']['probability_truth_check']['mismatch_count']}`",
        f"- Oldest pending history job age: `{status['heisenberg_queue'].get('oldest_pending_age_seconds')}` seconds",
        "",
        "## Public Windows",
        "",
        "| Window | State rows | Candidates | Public rows | Newest evidence age (s) |",
        "|---|---:|---:|---:|---:|",
    ]
    for window in WINDOWS:
        row = status["windows"][window]
        lines.append(
            f"| {window} | {row.get('state_rows') or 0} | {row.get('candidates') or 0} | "
            f"{status['public']['window_counts'].get(window, 0)} | {row.get('newest_evidence_age_seconds')} |"
        )
    lines.extend(["", "## Errors", ""])
    lines.extend([f"- `{row['stage']}`: {row['error']}" for row in status["errors"]] or ["- None"])
    return "\n".join(lines) + "\n"


def write_operations_status(
    conn: sqlite3.Connection,
    out_dir: Path,
    *,
    cycle_results: dict[str, Any] | None = None,
    docs_dir: Path | None = None,
    heisenberg_enabled: bool = False,
) -> dict[str, Any]:
    status = build_operations_status(conn, out_dir, cycle_results=cycle_results, heisenberg_enabled=heisenberg_enabled)
    operator_dir = out_dir / "operator"
    operator_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(operator_dir / "operations_status.json", status)
    write_json_atomic(operator_dir / "current_health.json", _canonical_health(status))
    with (operator_dir / "operations_history.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(status, ensure_ascii=True, separators=(",", ":")) + "\n")
    docs = docs_dir or (Path(__file__).resolve().parents[2] / "docs")
    docs.mkdir(parents=True, exist_ok=True)
    target = docs / "ODDSQ_OPERATIONS_STATUS.md"
    temp = target.with_suffix(".md.tmp")
    temp.write_text(_markdown(status), encoding="utf-8")
    temp.replace(target)
    return status


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--observe", action="store_true", help="Write a no-network status observation")
    parser.parse_args()
    config = load_config()
    conn = init_db(get_db_path(config))
    try:
        status = write_operations_status(conn, get_out_dir(config))
    finally:
        conn.close()
    print(json.dumps(status, separators=(",", ":")))
    return 0 if status["status"] == "healthy" else 1


if __name__ == "__main__":
    raise SystemExit(main())
