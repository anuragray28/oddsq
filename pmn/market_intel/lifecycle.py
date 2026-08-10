"""Checked-or-skipped market-intel lifecycle ledger.

This module is deliberately deterministic. It records whether each active market
was checked or skipped for PMN's official intelligence windows, and why. Native
Polymarket fields cover four windows; official CLOB history supplies the six-hour
baseline. Production evaluates every market that clears the lifecycle and owner
money gates, while an explicit positive cap remains available for diagnostics.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pmn.editorial.movement_policy import WINDOW_GATES
from pmn.editorial.windows import window_duration_map
from pmn.history.polymarket_clob import six_hour_moves
from pmn.storage.db import json_dumps, make_id

OFFICIAL_WINDOWS: dict[str, timedelta] = window_duration_map()

LONG_WINDOWS = {"7d", "30d"}
PRECOMPUTED_STATE_TTL: dict[str, timedelta] = {
    "1h": timedelta(hours=2),
    "6h": timedelta(hours=4),
    "24h": timedelta(hours=6),
    "7d": timedelta(hours=24),
    "30d": timedelta(hours=24),
}

PRECOMPUTED_EVIDENCE_TTL: dict[str, timedelta] = {
    "1h": timedelta(hours=2),
    "6h": timedelta(hours=3),
    "24h": timedelta(hours=6),
    "7d": timedelta(hours=30),
    "30d": timedelta(hours=54),
}


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except Exception:
        return None


def safe_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _boolish_closed(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or "").lower()
    return status not in {"", "active"} or row.get("closed") == 1 or row.get("archived") == 1 or row.get("active") == 0


def _market_anchor(row: dict[str, Any]) -> datetime | None:
    for key in ("market_start_date", "market_created_at", "first_seen_at"):
        dt = parse_dt(row.get(key))
        if dt:
            return dt
    return None


def _priority(row: dict[str, Any]) -> float:
    activity = max(
        safe_float(row.get("volume_24h")) or 0.0,
        safe_float(row.get("liquidity")) or 0.0,
        safe_float(row.get("source_volume_1wk")) or 0.0,
        safe_float(row.get("source_volume_1mo")) or 0.0,
    )
    cached_move = max(
        abs(safe_float(row.get("source_one_week_price_change")) or 0.0),
        abs(safe_float(row.get("source_one_month_price_change")) or 0.0),
    )
    if cached_move <= 1:
        cached_move *= 100.0
    return round(activity / 10_000.0 + cached_move * 2.0, 4)


_LIFECYCLE_MARKET_COLUMNS = """
    m.market_id, m.source, m.status, m.first_seen_at, m.market_created_at,
    m.market_start_date, m.market_end_date, m.active, m.closed, m.archived,
    m.accepting_orders, m.yes_token_id, m.source_one_week_price_change,
    m.source_one_month_price_change, m.source_volume_1wk,
    m.source_volume_1mo, m.source_one_hour_price_change,
    m.source_one_day_price_change, current.probability, current.volume_24h,
    current.liquidity, current.observed_at,
    scan_state.updated_at AS scan_state_updated_at
"""

_LOW_MONEY_SCAN_STATE_REFRESH = timedelta(hours=24)

# Production heartbeat/runtime bounds. Library defaults stay unbounded so
# existing callers, diagnostics, and tests keep their current behavior; the
# production job supplies explicit values.
DEFAULT_LOW_MONEY_SCAN_STATE_WRITE_BUDGET = 10_000
DEFAULT_RUNTIME_BUDGET_SECONDS = 24 * 60
DEFAULT_COMMIT_INTERVAL_MARKETS = 5_000
DEFAULT_SIX_HOUR_RUNTIME_BUDGET_SECONDS = 8 * 60
_SIX_HOUR_WAVE_SIZE_PER_WORKER = 20


def _iter_latest_market_rows(conn: sqlite3.Connection):
    """Yield lifecycle inputs without materializing raw market JSON.

    Lifecycle evaluates the complete active universe, but its ledger and
    movement gates require only the normalized columns below. Loading ``m.*``
    also loaded every retained raw API blob and forced the small VPS into swap.
    """
    cursor = conn.execute(
        """
        SELECT """ + _LIFECYCLE_MARKET_COLUMNS + """
        FROM markets m
        INNER JOIN market_current_state current
          ON current.market_id = m.market_id
        LEFT JOIN market_scan_state scan_state
          ON scan_state.market_id = m.market_id
        WHERE m.source = 'Polymarket'
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
          AND COALESCE(m.active, 1) != 0
        """
    )
    for row in cursor:
        yield dict(row)


def _latest_market_rows(conn: sqlite3.Connection):
    """Compatibility seam returning a re-creatable cursor iterator.

    Tests and diagnostic callers patch this helper. Production deliberately
    receives an iterator rather than a materialized list.
    """
    return _iter_latest_market_rows(conn)


def _window_money_prefilter(row: dict[str, Any], window: str) -> tuple[bool, float, float]:
    """Cheaply reject history work that cannot clear the owner's money gate."""
    gate = WINDOW_GATES[window]
    volume_24h = safe_float(row.get("volume_24h")) or 0.0
    if window == "7d":
        volume = safe_float(row.get("source_volume_1wk"))
        volume = volume_24h if volume is None else volume
    elif window == "30d":
        volume = safe_float(row.get("source_volume_1mo"))
        volume = volume_24h if volume is None else volume
    else:
        volume = volume_24h
    liquidity = safe_float(row.get("liquidity")) or 0.0
    required_liquidity = max(gate.min_liquidity, float(volume or 0.0) * 0.10)
    qualified = float(volume or 0.0) >= gate.min_volume and liquidity >= required_liquidity
    return bool(qualified), float(volume or 0.0), liquidity


def _cached_move(row: dict[str, Any], window: str) -> dict[str, Any] | None:
    if window == "1h":
        change = safe_float(row.get("source_one_hour_price_change"))
        volume_window = safe_float(row.get("volume_24h"))
    elif window == "24h":
        change = safe_float(row.get("source_one_day_price_change"))
        volume_window = safe_float(row.get("volume_24h"))
    elif window == "7d":
        change = safe_float(row.get("source_one_week_price_change"))
        volume_window = safe_float(row.get("source_volume_1wk"))
    elif window == "30d":
        change = safe_float(row.get("source_one_month_price_change"))
        volume_window = safe_float(row.get("source_volume_1mo"))
    else:
        return None
    current = safe_float(row.get("probability"))
    if change is None or current is None:
        return None
    delta = change * 100.0 if abs(change) <= 1 else change
    previous = round(current - delta, 2)
    if previous < 0 or previous > 100:
        return None
    return {
        "provider": "polymarket_cached_fields",
        "current_probability": round(current, 2),
        "previous_probability": previous,
        "delta_points": round(delta, 2),
        "volume_window": volume_window,
    }


def _rebase_move_to_live_snapshot(move: dict[str, Any] | None, row: dict[str, Any]) -> dict[str, Any] | None:
    """Keep historical baselines while making Gamma snapshots current truth."""
    if not move or move.get("unavailable") or move.get("provider_error"):
        return move
    live = safe_float(row.get("probability"))
    previous = safe_float(move.get("previous_probability"))
    if previous is None:
        previous = safe_float(move.get("prior_probability"))
    if live is None or previous is None:
        return move
    rebased = dict(move)
    rebased["current_probability"] = round(live, 4)
    rebased["previous_probability"] = round(previous, 4)
    rebased["delta_points"] = round(live - previous, 4)
    rebased["evidence_observed_at"] = row.get("observed_at")
    return rebased


def _stored_window_state_move(conn: sqlite3.Connection, market_id: str, window: str, *, now: datetime | None = None) -> dict[str, Any] | None:
    """Return the latest background-computed Heisenberg/window-state move.

    PMN's current architecture fetches candles in `market_scan_queue`, stores them
    in `price_candles`, and computes official-window movement into
    `market_window_state`. The lifecycle ledger should consume that state first;
    otherwise a normal full cycle can make thousands of synchronous Heisenberg
    calls and time out even though the background candle refill already finished.
    """
    row = conn.execute(
        """
        SELECT window, is_eligible, skip_reason, checked_at, current_probability,
               previous_probability, delta_points, provider, volume_window,
               volume_24h, liquidity, relevant_volume, volume_source,
               evidence_observed_at, baseline_observed_at
        FROM market_window_state
        WHERE market_id = ? AND window = ?
        ORDER BY checked_at DESC
        LIMIT 1
        """,
        (market_id, window),
    ).fetchone()
    if row is None:
        return None
    data = dict(row)
    checked_at = parse_dt(data.get("checked_at"))
    ttl = PRECOMPUTED_STATE_TTL.get(window)
    anchor = now or datetime.now(timezone.utc)
    if ttl is not None and (checked_at is None or anchor - checked_at > ttl):
        return {
            "provider": "heisenberg_precomputed",
            "unavailable": True,
            "skip_reason": "stale_precomputed_state",
        }
    evidence_at = parse_dt(data.get("evidence_observed_at"))
    evidence_ttl = PRECOMPUTED_EVIDENCE_TTL.get(window)
    if evidence_ttl is not None and (evidence_at is None or anchor - evidence_at > evidence_ttl):
        return {
            "provider": "heisenberg_precomputed",
            "unavailable": True,
            "skip_reason": "stale_precomputed_evidence",
        }
    current = safe_float(data.get("current_probability"))
    previous = safe_float(data.get("previous_probability"))
    delta = safe_float(data.get("delta_points"))
    provider = str(data.get("provider") or "heisenberg_precomputed")
    if provider == "skipped":
        provider = "heisenberg_precomputed"
    if current is not None and previous is not None and delta is not None:
        return {
            "provider": provider,
            "current_probability": current,
            "previous_probability": previous,
            "delta_points": delta,
            "volume_window": safe_float(data.get("volume_window")),
            "volume_24h": safe_float(data.get("volume_24h")),
            "liquidity": safe_float(data.get("liquidity")),
            "relevant_volume": safe_float(data.get("relevant_volume")),
            "volume_source": data.get("volume_source"),
            "evidence_observed_at": data.get("evidence_observed_at"),
            "baseline_observed_at": data.get("baseline_observed_at"),
        }
    if data.get("skip_reason"):
        return {
            "provider": provider,
            "unavailable": True,
            "skip_reason": str(data.get("skip_reason")),
        }
    return None


def _next_check(now: datetime, window: str, priority: float, checked: bool) -> str | None:
    if window != "30d":
        return None
    if checked:
        hours = 24 if priority >= 50 else 72
    else:
        hours = 4 if priority >= 50 else 24
    return iso(now + timedelta(hours=hours))


def _insert_ledger(
    conn: sqlite3.Connection,
    *,
    row: dict[str, Any],
    window: str,
    now: datetime,
    eligible: bool,
    eligibility_reason: str,
    provider: str | None,
    result_status: str,
    skip_reason: str | None = None,
    move: dict[str, Any] | None = None,
    next_check_at: str | None = None,
) -> None:
    checked_at = iso(now)
    # This table is the current checked-or-skipped verification frame, not an
    # append-only event log. Movement evidence and published stories preserve
    # durable history separately. A stable key prevents every hourly scan from
    # adding another copy of the same market/window row.
    scan_id = make_id("scan", "lifecycle", str(row["market_id"]).replace(":", "-"), window)
    conn.execute(
        """
        INSERT INTO market_window_scan_ledger (
            scan_id, market_id, source, run_type, window, eligible, eligibility_reason,
            provider, first_checked_at, checked_at, current_probability, previous_probability,
            delta_points, volume_window, volume_24h, liquidity, result_status,
            skip_reason, next_check_at, raw_json
        ) VALUES (?, ?, ?, 'lifecycle', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(scan_id) DO UPDATE SET
            source=excluded.source,
            run_type=excluded.run_type,
            window=excluded.window,
            eligible=excluded.eligible,
            eligibility_reason=excluded.eligibility_reason,
            provider=excluded.provider,
            checked_at=excluded.checked_at,
            current_probability=excluded.current_probability,
            previous_probability=excluded.previous_probability,
            delta_points=excluded.delta_points,
            volume_window=excluded.volume_window,
            volume_24h=excluded.volume_24h,
            liquidity=excluded.liquidity,
            result_status=excluded.result_status,
            skip_reason=excluded.skip_reason,
            next_check_at=excluded.next_check_at,
            raw_json=excluded.raw_json
        """,
        (
            scan_id,
            row["market_id"],
            row.get("source"),
            window,
            1 if eligible else 0,
            eligibility_reason,
            provider,
            checked_at,
            checked_at,
            (move or {}).get("current_probability"),
            (move or {}).get("previous_probability"),
            (move or {}).get("delta_points"),
            (move or {}).get("volume_window"),
            safe_float(row.get("volume_24h")),
            safe_float(row.get("liquidity")),
            result_status,
            skip_reason,
            next_check_at,
            json_dumps({"market_start_date": row.get("market_start_date"), "observed_at": row.get("observed_at")}),
        ),
    )


def _upsert_scan_state(conn: sqlite3.Connection, row: dict[str, Any], now: datetime, priority: float, checked: dict[str, str | None], last_skip_reason: str | None) -> None:
    conn.execute(
        """
        INSERT INTO market_scan_state (
            market_id, source, first_seen_at, market_created_at, market_start_date,
            market_end_date, active, closed, archived, accepting_orders,
            first_history_scan_at, first_history_scan_status, first_history_scan_provider,
            last_checked_1h_at, last_checked_6h_at, last_checked_24h_at,
            last_checked_7d_at, last_checked_30d_at, next_checked_30d_at,
            last_skip_reason, scan_priority, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market_id) DO UPDATE SET
            source=excluded.source,
            market_created_at=COALESCE(excluded.market_created_at, market_scan_state.market_created_at),
            market_start_date=COALESCE(excluded.market_start_date, market_scan_state.market_start_date),
            market_end_date=COALESCE(excluded.market_end_date, market_scan_state.market_end_date),
            active=COALESCE(excluded.active, market_scan_state.active),
            closed=COALESCE(excluded.closed, market_scan_state.closed),
            archived=COALESCE(excluded.archived, market_scan_state.archived),
            accepting_orders=COALESCE(excluded.accepting_orders, market_scan_state.accepting_orders),
            first_history_scan_at=COALESCE(market_scan_state.first_history_scan_at, excluded.first_history_scan_at),
            first_history_scan_status=COALESCE(market_scan_state.first_history_scan_status, excluded.first_history_scan_status),
            first_history_scan_provider=COALESCE(market_scan_state.first_history_scan_provider, excluded.first_history_scan_provider),
            last_checked_1h_at=COALESCE(excluded.last_checked_1h_at, market_scan_state.last_checked_1h_at),
            last_checked_6h_at=COALESCE(excluded.last_checked_6h_at, market_scan_state.last_checked_6h_at),
            last_checked_24h_at=COALESCE(excluded.last_checked_24h_at, market_scan_state.last_checked_24h_at),
            last_checked_7d_at=COALESCE(excluded.last_checked_7d_at, market_scan_state.last_checked_7d_at),
            last_checked_30d_at=COALESCE(excluded.last_checked_30d_at, market_scan_state.last_checked_30d_at),
            next_checked_30d_at=COALESCE(excluded.next_checked_30d_at, market_scan_state.next_checked_30d_at),
            last_skip_reason=excluded.last_skip_reason,
            scan_priority=excluded.scan_priority,
            updated_at=excluded.updated_at
        """,
        (
            row["market_id"], row.get("source"), row.get("first_seen_at"), row.get("market_created_at"),
            row.get("market_start_date"), row.get("market_end_date"), row.get("active"), row.get("closed"),
            row.get("archived"), row.get("accepting_orders"), iso(now), "completed", "metadata_or_cached",
            checked.get("1h"), checked.get("6h"), checked.get("24h"), checked.get("7d"), checked.get("30d"),
            checked.get("next_30d"), last_skip_reason, priority, iso(now),
        ),
    )


def _should_refresh_scan_state(
    row: dict[str, Any],
    *,
    now: datetime,
    money_eligible: bool,
) -> bool:
    """Avoid rewriting inert scan state every hour without skipping evaluation.

    Every active market is still evaluated on every cycle. A market that is
    below every money gate cannot feed any public surface, so its stored
    lifecycle state only needs a daily heartbeat once it already exists. The
    instant it becomes eligible, or if it has never been tracked, it is written
    immediately.
    """
    if money_eligible:
        return True
    updated_at = parse_dt(row.get("scan_state_updated_at"))
    return updated_at is None or now - updated_at >= _LOW_MONEY_SCAN_STATE_REFRESH


def _lifecycle_ledger_cache_state(
    conn: sqlite3.Connection,
    *,
    now: datetime,
    max_age: timedelta = timedelta(hours=6),
) -> dict[str, Any]:
    """Describe the pre-existing lifecycle ledger available for fallback.

    A degraded cycle may only continue on cached evidence that a previous
    healthy cycle actually wrote. An empty ledger means there is nothing to
    fall back to, so the caller must fail instead of publishing on nothing.
    """
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS rows, MAX(checked_at) AS latest_checked_at
            FROM market_window_scan_ledger
            WHERE run_type = 'lifecycle'
            """
        ).fetchone()
    except sqlite3.Error:
        return {"rows": 0, "latest_checked_at": None, "age_seconds": None, "usable": False}
    if row is None:
        return {"rows": 0, "latest_checked_at": None, "age_seconds": None, "usable": False}
    try:
        rows = int(row["rows"])
        latest_text = row["latest_checked_at"]
    except (TypeError, KeyError, IndexError):
        try:
            rows = int(row[0])
            latest_text = row[1]
        except (TypeError, ValueError, IndexError):
            return {"rows": 0, "latest_checked_at": None, "age_seconds": None, "usable": False}
    latest = parse_dt(latest_text)
    age_seconds = max(0.0, (now - latest).total_seconds()) if latest else None
    return {
        "rows": rows,
        "latest_checked_at": iso(latest) if latest else None,
        "age_seconds": round(age_seconds, 3) if age_seconds is not None else None,
        "usable": bool(rows > 0 and age_seconds is not None and age_seconds <= max_age.total_seconds()),
    }


def _bounded_six_hour_moves(
    rows: list[dict[str, Any]],
    *,
    observed_at: datetime,
    concurrency: int,
    request_timeout_seconds: int,
    retries: int,
    failure_circuit_threshold: int,
    deadline_monotonic: float | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Run CLOB history in finite waves that stop before a lifecycle deadline."""
    started = time.monotonic()
    results: dict[str, dict[str, Any]] = {}
    wave_size = max(1, min(int(concurrency), 4)) * _SIX_HOUR_WAVE_SIZE_PER_WORKER
    telemetry: dict[str, Any] = {
        "requests": 0,
        "eligible_rows": len(rows),
        "unique_tokens": 0,
        "deduplicated_rows": 0,
        "batches": 0,
        "failed_or_missing": 0,
        "concurrency": max(1, min(int(concurrency), 4)),
        "request_timeout_seconds": max(5, min(int(request_timeout_seconds), 30)),
        "retries": max(0, min(int(retries), 3)),
        "failure_circuit_threshold": max(1, int(failure_circuit_threshold)),
        "circuit_open": False,
        "circuit_reason": None,
        "not_attempted": 0,
        "batch_error_counts": {},
        "split_recovery_batches": 0,
        "split_recovery_requests": 0,
        "split_recovery_tokens_recovered": 0,
        "split_recovery_error_counts": {},
        "waves": 0,
        "deadline_exhausted": False,
    }

    def merge_counts(target: dict[str, int], values: dict[str, Any]) -> None:
        for key, value in values.items():
            target[str(key)] = target.get(str(key), 0) + int(value or 0)

    attempted_rows = 0
    stop_reason: str | None = None
    for offset in range(0, len(rows), wave_size):
        remaining = None if deadline_monotonic is None else deadline_monotonic - time.monotonic()
        # Reserve for the initial retry path plus the serial split recovery that
        # can follow each failed worker batch. The HTTP layer cannot cancel a
        # socket already inside urlopen, so the safe boundary is between waves.
        request_timeout = telemetry["request_timeout_seconds"]
        retry_attempts = telemetry["retries"] + 1
        worst_case_wave_seconds = (
            request_timeout * retry_attempts
            + telemetry["concurrency"] * 2 * min(request_timeout, 8)
            + 3.0
        )
        telemetry["wave_worst_case_seconds"] = worst_case_wave_seconds
        if remaining is not None and remaining <= worst_case_wave_seconds:
            telemetry["deadline_exhausted"] = True
            stop_reason = "six_hour_runtime_budget_exhausted"
            break
        wave = rows[offset:offset + wave_size]
        timeout = request_timeout
        if remaining is not None:
            timeout = max(5, min(timeout, int(max(5.0, remaining / retry_attempts - 1.0))))
        wave_results, wave_telemetry = six_hour_moves(
            wave,
            observed_at=observed_at,
            concurrency=telemetry["concurrency"],
            request_timeout_seconds=timeout,
            retries=telemetry["retries"],
            failure_circuit_threshold=telemetry["failure_circuit_threshold"],
        )
        attempted_rows += len(wave)
        results.update(wave_results)
        telemetry["waves"] += 1
        for key in (
            "requests", "unique_tokens", "deduplicated_rows", "batches",
            "failed_or_missing", "not_attempted", "split_recovery_batches",
            "split_recovery_requests", "split_recovery_tokens_recovered",
        ):
            telemetry[key] += int(wave_telemetry.get(key) or 0)
        merge_counts(telemetry["batch_error_counts"], wave_telemetry.get("batch_error_counts") or {})
        merge_counts(
            telemetry["split_recovery_error_counts"],
            wave_telemetry.get("split_recovery_error_counts") or {},
        )
        if wave_telemetry.get("circuit_open"):
            telemetry["circuit_open"] = True
            telemetry["circuit_reason"] = wave_telemetry.get("circuit_reason")
            stop_reason = "clob_circuit_open"
            break

    remaining_rows = rows[attempted_rows:]
    if remaining_rows:
        reason = stop_reason or "six_hour_runtime_budget_exhausted"
        if reason == "six_hour_runtime_budget_exhausted":
            telemetry["deadline_exhausted"] = True
        telemetry["not_attempted"] += len(remaining_rows)
        telemetry["failed_or_missing"] += len(remaining_rows)
        for row in remaining_rows:
            results[str(row["market_id"])] = {
                "unavailable": True,
                "reason": reason,
                "token_id": str(row.get("yes_token_id") or ""),
            }
    telemetry["elapsed_seconds"] = round(time.monotonic() - started, 3)
    telemetry["runtime_complete"] = not telemetry["deadline_exhausted"]
    return results, telemetry


def run_market_intel_lifecycle(
    conn: sqlite3.Connection,
    *,
    now: datetime | None = None,
    six_hour_max_candidates: int | None = None,
    six_hour_concurrency: int = 4,
    six_hour_request_timeout_seconds: int = 12,
    six_hour_retries: int = 1,
    six_hour_failure_circuit_threshold: int = 8,
    six_hour_runtime_budget_seconds: float | None = None,
    heisenberg_budget: int | None = None,
    low_money_scan_state_write_budget: int | None = None,
    runtime_budget_seconds: float | None = None,
    commit_interval_markets: int | None = None,
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Record current checked-or-skipped coverage for official PMN windows.

    Production bounds are opt-in so library defaults keep today's behavior:

    - ``low_money_scan_state_write_budget`` caps how many *low-money* scan-state
      heartbeat rows one cycle may rewrite. Money-eligible rows are always
      written regardless of the budget; deferred low-money refreshes are
      reported rather than silently dropped.
    - ``runtime_budget_seconds`` bounds the evaluation loop with an internal
      wall clock so a heartbeat burst degrades honestly instead of being killed
      by the service timeout.
    - ``commit_interval_markets`` enables bounded intermediate commits. When it
      is ``None`` the function performs no commits at all, preserving the
      caller-owned transaction semantics existing callers rely on.
    """
    now = now or datetime.now(timezone.utc)
    started_monotonic = time.monotonic()
    runtime_budget: float | None = None
    if runtime_budget_seconds is not None:
        try:
            parsed_runtime = float(runtime_budget_seconds)
        except (TypeError, ValueError):
            parsed_runtime = 0.0
        runtime_budget = parsed_runtime if parsed_runtime > 0 else None
    global_deadline = (
        started_monotonic + runtime_budget if runtime_budget is not None else None
    )
    six_hour_runtime_budget: float | None = None
    if six_hour_runtime_budget_seconds is not None:
        try:
            parsed_six_hour_runtime = float(six_hour_runtime_budget_seconds)
        except (TypeError, ValueError):
            parsed_six_hour_runtime = 0.0
        six_hour_runtime_budget = parsed_six_hour_runtime if parsed_six_hour_runtime > 0 else None
    six_hour_deadline = (
        started_monotonic + six_hour_runtime_budget
        if six_hour_runtime_budget is not None
        else global_deadline
    )
    if global_deadline is not None and six_hour_deadline is not None:
        six_hour_deadline = min(global_deadline, six_hour_deadline)
    # Capture fallback state before this run writes or checkpoints anything.
    # A partial current scan must never qualify itself as prior cached evidence.
    cached_ledger = _lifecycle_ledger_cache_state(conn, now=now)
    # Only markets capable of clearing the owner money gate are sent to CLOB.
    # Gamma provides every other active production window natively.
    # ``heisenberg_budget`` remains an ignored compatibility argument for old
    # callers while the dormant integration is being retained for rollback.
    six_hour_age = OFFICIAL_WINDOWS["6h"]
    six_eligible: list[dict[str, Any]] = []
    total_active_markets = 0
    candidate_scan_budget_exhausted = False
    for row in _latest_market_rows(conn):
        if global_deadline is not None and time.monotonic() >= global_deadline:
            candidate_scan_budget_exhausted = True
            break
        total_active_markets += 1
        if (
            _window_money_prefilter(row, "6h")[0]
            and row.get("yes_token_id")
            and safe_float(row.get("probability")) is not None
            and (anchor := _market_anchor(row)) is not None
            and now - anchor >= six_hour_age
        ):
            six_eligible.append(row)
    six_eligible.sort(key=_priority, reverse=True)
    explicit_limit = None
    if six_hour_max_candidates is not None:
        parsed_limit = int(six_hour_max_candidates)
        explicit_limit = parsed_limit if parsed_limit > 0 else None
    six_candidates = six_eligible[:explicit_limit] if explicit_limit is not None else six_eligible
    six_selected_ids = {str(row["market_id"]) for row in six_candidates}
    six_moves, six_telemetry = _bounded_six_hour_moves(
        six_candidates,
        observed_at=now,
        concurrency=six_hour_concurrency,
        request_timeout_seconds=six_hour_request_timeout_seconds,
        retries=six_hour_retries,
        failure_circuit_threshold=six_hour_failure_circuit_threshold,
        deadline_monotonic=six_hour_deadline,
    ) if six_candidates and not candidate_scan_budget_exhausted else ({}, {
        "requests": 0,
        "failed_or_missing": 0,
        "concurrency": 0,
        "elapsed_seconds": 0.0,
        "circuit_open": False,
        "not_attempted": 0,
        "deadline_exhausted": candidate_scan_budget_exhausted,
        "runtime_complete": not candidate_scan_budget_exhausted,
    })
    six_telemetry = dict(six_telemetry)
    six_telemetry.update({
        "prefiltered_candidates": len(six_eligible),
        "selected_candidates": len(six_candidates),
        "truncated_candidates": max(0, len(six_eligible) - len(six_candidates)),
        "selection_complete": len(six_candidates) == len(six_eligible),
        "explicit_candidate_limit": explicit_limit,
        "runtime_budget_seconds": six_hour_runtime_budget,
    })

    low_money_budget: int | None = None
    if low_money_scan_state_write_budget is not None:
        try:
            parsed_budget = int(low_money_scan_state_write_budget)
        except (TypeError, ValueError):
            parsed_budget = 0
        low_money_budget = parsed_budget if parsed_budget > 0 else None
    commit_interval: int | None = None
    if commit_interval_markets is not None:
        try:
            parsed_commit = int(commit_interval_markets)
        except (TypeError, ValueError):
            parsed_commit = 0
        commit_interval = parsed_commit if parsed_commit > 0 else None

    report: dict[str, Any] = {
        "generated_at": iso(now),
        "total_active_markets": total_active_markets,
        "history_provider": "polymarket_native_plus_clob_six_hour",
        "heisenberg_enabled": False,
        "heisenberg_requests": 0,
        "six_hour": six_telemetry,
        "scan_complete": True,
        "degraded": False,
        "degraded_reason": None,
        "cached_ledger": cached_ledger,
        "runtime": {
            "budget_seconds": runtime_budget,
            "elapsed_seconds": 0.0,
            "markets_processed": 0,
            "markets_unprocessed": 0,
            "commit_interval_markets": commit_interval,
            "checkpoint_commits": 0,
        },
        "scan_state": {
            "updated": 0,
            "skipped_recent_low_money": 0,
            "deferred_due_low_money_refresh": 0,
            "low_money_write_budget": low_money_budget,
            "low_money_refresh_hours": int(_LOW_MONEY_SCAN_STATE_REFRESH.total_seconds() // 3600),
        },
        "windows": {w: {"eligible": 0, "money_eligible": 0, "screened_out_before_history": 0, "checked": 0, "skipped": 0, "providers": {}, "skip_reasons": {}, "candidates_found": 0} for w in OFFICIAL_WINDOWS},
    }

    low_money_writes = 0
    markets_processed = 0
    evaluation_budget_exhausted = False

    # A second cursor pass keeps the complete universe out of Python memory;
    # the bounded six-hour candidate list above is the only retained subset.
    for row in _latest_market_rows(conn):
        if runtime_budget is not None and time.monotonic() - started_monotonic >= runtime_budget:
            # Stop honestly rather than letting the service watchdog kill the
            # cycle mid-write. Everything already written stays committed and
            # the report declares the scan incomplete.
            evaluation_budget_exhausted = True
            break
        priority = _priority(row)
        checked: dict[str, str | None] = {w: None for w in OFFICIAL_WINDOWS}
        checked["next_30d"] = None
        last_skip = None
        money_eligible_for_any_window = False
        closed = _boolish_closed(row)
        anchor = _market_anchor(row)
        market_completed = True
        for window, required_age in OFFICIAL_WINDOWS.items():
            if runtime_budget is not None and time.monotonic() - started_monotonic >= runtime_budget:
                evaluation_budget_exhausted = True
                market_completed = False
                break
            win = report["windows"][window]
            move: dict[str, Any] | None = None
            provider = None
            next_check = None
            if closed:
                win["skipped"] += 1
                win["skip_reasons"]["closed_or_archived"] = win["skip_reasons"].get("closed_or_archived", 0) + 1
                _insert_ledger(conn, row=row, window=window, now=now, eligible=False, eligibility_reason="closed_or_archived", provider=None, result_status="skipped", skip_reason="closed_or_archived")
                last_skip = "closed_or_archived"
                continue
            money_eligible, _, _ = _window_money_prefilter(row, window)
            if not money_eligible:
                win["skipped"] += 1
                win["screened_out_before_history"] += 1
                win["skip_reasons"]["below_owner_money_gate"] = win["skip_reasons"].get("below_owner_money_gate", 0) + 1
                last_skip = "below_owner_money_gate"
                continue
            money_eligible_for_any_window = True
            win["money_eligible"] += 1
            if anchor is None:
                win["skipped"] += 1
                win["skip_reasons"]["missing_market_start"] = win["skip_reasons"].get("missing_market_start", 0) + 1
                _insert_ledger(conn, row=row, window=window, now=now, eligible=False, eligibility_reason="missing_market_start", provider=None, result_status="skipped", skip_reason="missing_market_start")
                last_skip = "missing_market_start"
                continue
            if now - anchor < required_age:
                win["skipped"] += 1
                win["skip_reasons"]["too_young"] = win["skip_reasons"].get("too_young", 0) + 1
                _insert_ledger(conn, row=row, window=window, now=now, eligible=False, eligibility_reason="too_young", provider=None, result_status="skipped", skip_reason="too_young")
                last_skip = "too_young"
                continue

            win["eligible"] += 1
            if window == "30d":
                next_check = _next_check(now, window, priority, checked=False)
                checked["next_30d"] = next_check

            move = six_moves.get(str(row["market_id"])) if window == "6h" else _cached_move(row, window)
            unavailable_reason = str((move or {}).get("reason") or "") if move and move.get("unavailable") else ""
            if move and move.get("unavailable"):
                move = None
            provider = (move or {}).get("provider")
            if move:
                skip = None
            elif window == "6h" and str(row["market_id"]) not in six_selected_ids:
                skip = "six_hour_not_evaluated_by_explicit_cap"
            elif window == "6h":
                skip = unavailable_reason or "six_hour_history_unavailable"
            else:
                skip = "missing_polymarket_native_change"
            if move:
                move = _rebase_move_to_live_snapshot(move, row)
                if window == "30d":
                    next_check = _next_check(now, window, priority, checked=True)
                    checked["next_30d"] = next_check
                gate = WINDOW_GATES.get(window)
                if gate and abs(float(move.get("delta_points") or 0.0)) >= gate.public_delta:
                    win["candidates_found"] += 1
                win["checked"] += 1
                provider = str(provider or "unknown")
                win["providers"][provider] = win["providers"].get(provider, 0) + 1
                checked[window] = iso(now)
                _insert_ledger(conn, row=row, window=window, now=now, eligible=True, eligibility_reason="eligible_by_market_age", provider=provider, result_status="checked", move=move, next_check_at=next_check)
            else:
                win["skipped"] += 1
                win["skip_reasons"][skip] = win["skip_reasons"].get(skip, 0) + 1
                if provider:
                    win["providers"][provider] = win["providers"].get(provider, 0) + 1
                _insert_ledger(conn, row=row, window=window, now=now, eligible=True, eligibility_reason="eligible_by_market_age", provider=provider, result_status="skipped", skip_reason=skip, next_check_at=next_check)
                last_skip = skip
        if not market_completed:
            break
        if _should_refresh_scan_state(
            row,
            now=now,
            money_eligible=money_eligible_for_any_window,
        ):
            # Money-eligible rows are always written. Low-money heartbeat rows
            # are bounded per cycle so a synchronized 24h refresh burst cannot
            # rewrite the entire universe in a single run.
            if money_eligible_for_any_window or low_money_budget is None or low_money_writes < low_money_budget:
                _upsert_scan_state(conn, row, now, priority, checked, last_skip)
                report["scan_state"]["updated"] += 1
                if not money_eligible_for_any_window:
                    low_money_writes += 1
            else:
                report["scan_state"]["deferred_due_low_money_refresh"] += 1
        else:
            report["scan_state"]["skipped_recent_low_money"] += 1

        markets_processed += 1
        if commit_interval is not None and markets_processed % commit_interval == 0:
            # Bounded checkpoints keep a long cycle's work durable and cap WAL
            # growth. Only enabled when the caller opts in.
            conn.commit()
            report["runtime"]["checkpoint_commits"] += 1

    elapsed_seconds = round(time.monotonic() - started_monotonic, 3)
    report["runtime"]["elapsed_seconds"] = elapsed_seconds
    report["runtime"]["markets_processed"] = markets_processed
    report["runtime"]["markets_unprocessed"] = max(0, total_active_markets - markets_processed)

    scan_incomplete_reasons = []
    if candidate_scan_budget_exhausted:
        scan_incomplete_reasons.append("candidate_scan_runtime_budget_exhausted")
    if six_telemetry.get("deadline_exhausted"):
        scan_incomplete_reasons.append("six_hour_runtime_budget_exhausted")
    if evaluation_budget_exhausted:
        scan_incomplete_reasons.append("evaluation_runtime_budget_exhausted")
    if scan_incomplete_reasons:
        # Degraded cycles may only continue on evidence a prior healthy cycle
        # wrote. With no cached ledger there is nothing honest to publish.
        report["scan_complete"] = False
        report["degraded"] = True
        report["degraded_reason"] = ",".join(scan_incomplete_reasons)
        report["cached_ledger_rows"] = int(cached_ledger.get("rows") or 0)
        if not cached_ledger.get("usable"):
            report["status"] = "error"
            report["error"] = "runtime_budget_exhausted_without_recent_cached_ledger"
        else:
            report["status"] = "degraded_cached"

    for stats in report["windows"].values():
        denom = int(stats["eligible"] or 0)
        stats["coverage_pct"] = round((int(stats["checked"] or 0) / denom) * 100, 2) if denom else 0.0
    if out_dir:
        path = Path(out_dir) / "operator" / "window_coverage_latest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        report["path"] = str(path)
    return report


def select_due_long_window_markets(conn: sqlite3.Connection, *, limit: int, now: datetime | None = None) -> list[dict[str, Any]]:
    """Return high-priority markets due for 7d/30d Heisenberg checks."""
    now_text = iso(now or datetime.now(timezone.utc))
    rows = conn.execute(
        """
        SELECT m.market_id, m.source, m.source_market_id, m.slug, m.question,
               m.category, m.raw_json, m.source_one_week_price_change,
               m.source_one_month_price_change, current.probability,
               current.volume_24h, current.liquidity,
               st.scan_priority, st.next_checked_30d_at
        FROM market_scan_state st
        JOIN markets m ON m.market_id = st.market_id
        LEFT JOIN market_current_state current ON current.market_id = m.market_id
        WHERE COALESCE(st.closed, 0) = 0
          AND COALESCE(st.archived, 0) = 0
          AND (st.next_checked_30d_at IS NULL OR st.next_checked_30d_at <= ?)
        ORDER BY st.scan_priority DESC, COALESCE(st.next_checked_30d_at, '') ASC
        LIMIT ?
        """,
        (now_text, int(limit)),
    ).fetchall()
    return [dict(r) for r in rows]
