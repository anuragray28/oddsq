"""Bounded, source-aware Kalshi shadow lifecycle.

This adapter uses only exact Kalshi ticker history and official order books.
It writes evidence for operator validation but deliberately creates no public
candidate, signal, story, social item, or release.  Public activation needs
separate exact-proposition and editorial gates.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from pmn.collectors.kalshi import fetch_orderbooks, orderbook_depth_dollars
from pmn.history.kalshi_candles import (
    WINDOW_SECONDS,
    KalshiHistoryError,
    build_batch_window_evidence,
    build_batch_multi_window_evidence,
)
from pmn.editorial.movement_policy import evaluate_public_qualification
from pmn.storage.db import json_dumps, make_id


WINDOWS = tuple(WINDOW_SECONDS)
BOOK_BATCH_SIZE = 100


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _parse_ts(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        numeric = float(value)
        if numeric > 10_000_000_000:
            numeric /= 1000.0
        if numeric > 0:
            return int(numeric)
    except (TypeError, ValueError):
        pass
    try:
        text = str(value).replace("Z", "+00:00")
        return int(datetime.fromisoformat(text).astimezone(timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


def _percentage_points(value: Any) -> float | None:
    """Convert Kalshi's official [0, 1] price convention at one boundary."""
    if value is None:
        return None
    probability = _number(value)
    if not 0.0 <= probability <= 1.0:
        return None
    return round(probability * 100.0, 6)


def _chunks(rows: list[dict[str, Any]], size: int = BOOK_BATCH_SIZE) -> Iterable[list[dict[str, Any]]]:
    for index in range(0, len(rows), size):
        yield rows[index:index + size]


def _latest_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Read the active Kalshi working set from the compact indexed state table."""
    rows = conn.execute(
        """
        SELECT m.market_id, m.source_market_id, m.status, m.market_created_at,
               m.market_start_date, m.active, m.closed, m.archived,
               current.probability, current.liquidity,
               current.activity_value, current.activity_unit,
               current.top_of_book_depth_dollars, current.liquidity_method,
               current.observed_at
        FROM market_current_state current INDEXED BY idx_market_current_source
        JOIN markets m ON m.market_id = current.market_id
        WHERE current.source IN ('Kalshi', 'kalshi')
          AND COALESCE(m.active, 1) != 0
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
        """
    ).fetchall()
    result: list[dict[str, Any]] = []
    for item in rows:
        row = dict(item)
        ticker = str(row.get("source_market_id") or "").strip()
        # PMN stores probabilities in percentage points; Kalshi candle closes
        # are dollars/probabilities in [0, 1]. Convert once at this boundary.
        stored_probability = _number(row.get("probability"))
        current = stored_probability / 100.0
        contracts = _number(row.get("activity_value"))
        snapshot_depth = _number(row.get("top_of_book_depth_dollars"))
        if str(row.get("liquidity_method") or "") not in {"", "top_of_book_bid_notional"}:
            snapshot_depth = 0.0
        if not ticker or not 0.0 <= current <= 1.0:
            continue
        row.update({
            "ticker": ticker,
            "current_probability": current,
            "contracts_24h": contracts,
            "snapshot_depth": snapshot_depth,
            "opened_ts": _parse_ts(row.get("market_start_date")) or _parse_ts(row.get("market_created_at")),
        })
        result.append(row)
    return result


def _write_state(
    conn: sqlite3.Connection,
    row: dict[str, Any],
    *,
    window: str,
    observed_at: str,
    evidence: Any | None,
    book_depth: float,
    rejection: str | None,
    public_candidate_enabled: bool,
) -> None:
    current_points = _percentage_points(
        getattr(evidence, "current_probability", row["current_probability"])
    )
    previous_points = _percentage_points(
        getattr(evidence, "baseline_probability", None)
    )
    evidence_payload = {
        "source": "Kalshi",
        "market_ticker": row["ticker"],
        "activity_value": row["contracts_24h"],
        "activity_unit": "contracts_24h",
        "book_depth_dollars": book_depth,
        "liquidity_unit": "resting_bid_dollars",
        "evidence_provider": "kalshi_batch_candles",
        "rejection": rejection,
    }
    public_candidate = False
    public_reason = "kalshi_shadow_only"
    if public_candidate_enabled:
        if evidence is None:
            public_reason = rejection or "missing_verified_kalshi_evidence"
        else:
            qualification = evaluate_public_qualification({
                "source": "Kalshi",
                "window": window,
                "current_probability": getattr(evidence, "current_probability", None),
                "previous_probability": getattr(evidence, "baseline_probability", None),
                "delta_points": getattr(evidence, "delta_points", None),
                "activity_value": row["contracts_24h"],
                "activity_unit": "contracts_24h",
                "liquidity": book_depth,
                "liquidity_unit": "resting_bid_dollars",
                "evidence_provider": "kalshi_batch_candles",
                "source_public_contract": "kalshi_public_v1",
            })
            public_candidate = qualification.qualified
            public_reason = qualification.primary_reason

    # Existing PMN state rows constrain skip_reason to a small compatibility
    # vocabulary. Preserve Kalshi's exact reason in rejection_json while using
    # the canonical generic code in the constrained column.
    skip_reason = "provider_error" if rejection else None
    conn.execute(
        """
        INSERT INTO market_window_state (
            market_id, token_id, window, is_eligible, skip_reason, checked_at,
            current_probability, previous_probability, delta_points, delta_pct,
            volume_window, volume_24h, liquidity, relevant_volume, volume_source,
            evidence_observed_at, baseline_observed_at, gate_version, rejection_json,
            evidence_provider, activity_value, activity_unit, liquidity_unit,
            provider, confidence, is_public_candidate, public_reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market_id, token_id, window) DO UPDATE SET
            is_eligible=excluded.is_eligible,
            skip_reason=excluded.skip_reason,
            checked_at=excluded.checked_at,
            current_probability=excluded.current_probability,
            previous_probability=excluded.previous_probability,
            delta_points=excluded.delta_points,
            delta_pct=excluded.delta_pct,
            volume_window=excluded.volume_window,
            volume_24h=excluded.volume_24h,
            liquidity=excluded.liquidity,
            relevant_volume=excluded.relevant_volume,
            volume_source=excluded.volume_source,
            evidence_observed_at=excluded.evidence_observed_at,
            baseline_observed_at=excluded.baseline_observed_at,
            gate_version=excluded.gate_version,
            rejection_json=excluded.rejection_json,
            evidence_provider=excluded.evidence_provider,
            activity_value=excluded.activity_value,
            activity_unit=excluded.activity_unit,
            liquidity_unit=excluded.liquidity_unit,
            provider=excluded.provider,
            confidence=excluded.confidence,
            is_public_candidate=excluded.is_public_candidate,
            public_reason=excluded.public_reason
        """,
        (
            row["market_id"], row["ticker"], window, 1, skip_reason, observed_at,
            current_points,
            previous_points,
            getattr(evidence, "delta_points", None),
            getattr(evidence, "delta_points", None),
            row["contracts_24h"], 0.0, book_depth, row["contracts_24h"], "kalshi_contracts",
            observed_at if evidence else None,
            datetime.fromtimestamp(evidence.actual_baseline_ts, tz=timezone.utc).isoformat().replace("+00:00", "Z") if evidence else None,
            "kalshi_public_v1" if public_candidate_enabled else "kalshi_shadow_v1",
            json_dumps(evidence_payload),
            "kalshi_batch_candles",
            row["contracts_24h"], "contracts_24h", "resting_bid_dollars",
            "local_cache", "high", int(public_candidate), public_reason,
        ),
    )
    _write_ledger(
        conn,
        row=row,
        window=window,
        observed_at=observed_at,
        evidence=evidence,
        book_depth=book_depth,
        rejection=rejection,
        public_candidate=public_candidate,
        public_reason=public_reason,
        run_type="kalshi_public" if public_candidate_enabled else "kalshi_shadow",
    )


def _write_ledger(
    conn: sqlite3.Connection,
    *,
    row: dict[str, Any],
    window: str,
    observed_at: str,
    evidence: Any | None,
    book_depth: float,
    rejection: str | None,
    public_candidate: bool,
    public_reason: str,
    run_type: str,
) -> None:
    """Write source-bound lifecycle evidence for the unified selector.

    The ledger intentionally preserves Kalshi's unit metadata in `raw_json`;
    the generic `volume_24h` field remains zero because it is not dollar volume.
    """
    result_status = "checked" if evidence is not None else "skipped"
    # Keep one current source-bound verification row per market/window. Durable
    # public movement history is stored outside this operational ledger.
    scan_id = make_id("kalshi", run_type, row["market_id"].replace(":", "-"), window)
    raw = {
        "source": "Kalshi",
        "observed_at": observed_at,
        "evidence_observed_at": observed_at if evidence else None,
        "baseline_observed_at": (
            datetime.fromtimestamp(evidence.actual_baseline_ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")
            if evidence else None
        ),
        "activity_value": row["contracts_24h"],
        "activity_unit": "contracts_24h",
        "top_of_book_depth_dollars": book_depth,
        "liquidity_unit": "resting_bid_dollars",
        "evidence_provider": "kalshi_batch_candles",
        "source_public_contract": "kalshi_public_v1" if run_type == "kalshi_public" else None,
        "is_public_candidate": public_candidate,
        "public_reason": public_reason,
        "rejection": rejection,
    }
    conn.execute(
        """
        INSERT INTO market_window_scan_ledger (
            scan_id, market_id, source, run_type, window, eligible, eligibility_reason,
            provider, first_checked_at, checked_at, current_probability, previous_probability,
            delta_points, volume_window, volume_24h, liquidity, result_status,
            skip_reason, next_check_at, raw_json
        ) VALUES (?, ?, 'Kalshi', ?, ?, 1, 'verified_kalshi_lifecycle', ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, NULL, ?)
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
            raw_json=excluded.raw_json
        """,
        (
            scan_id,
            row["market_id"],
            run_type,
            window,
            "kalshi_batch_candles" if evidence else None,
            observed_at,
            observed_at,
            _percentage_points(getattr(evidence, "current_probability", None)),
            _percentage_points(getattr(evidence, "baseline_probability", None)),
            getattr(evidence, "delta_points", None),
            row["contracts_24h"],
            book_depth,
            result_status,
            "provider_error" if rejection else None,
            json_dumps(raw),
        ),
    )


def run_kalshi_market_intel_lifecycle(
    conn: sqlite3.Connection,
    *,
    now: datetime | None = None,
    min_book_depth_dollars: float = 1_000.0,
    min_contract_volume_24h: float = 500.0,
    max_candidates_per_window: int = 1_000,
    public_candidate_enabled: bool = False,
    orderbook_fetcher: Callable[[list[str]], dict[str, dict[str, Any]]] = fetch_orderbooks,
    evidence_builder: Callable[..., tuple[dict[str, Any], dict[str, str]]] = build_batch_window_evidence,
    multi_window_evidence_builder: Callable[..., tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]], dict[str, Any]]] = build_batch_multi_window_evidence,
    consolidated_history_enabled: bool = False,
    legacy_history_concurrency: int = 3,
) -> dict[str, Any]:
    """Persist bounded Kalshi evidence with an explicit public-candidate gate.

    Snapshot depth is merely a candidate prefilter. A fresh full orderbook
    fetch independently proves resting book depth before any candle request.
    Contract counts and dollars stay in separate fields throughout.
    """
    now = now or datetime.now(timezone.utc)
    now_ts = int(now.timestamp())
    observed_at = now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    rows = _latest_rows(conn)
    report: dict[str, Any] = {
        "source": "Kalshi",
        "mode": "public_candidate" if public_candidate_enabled else "shadow_only",
        "observed_at": observed_at,
        "active_markets": len(rows),
        "prefilter_candidates": 0,
        "orderbook_requests": 0,
        "orderbook_failures": 0,
        "full_depth_candidates": 0,
        "history_mode": "consolidated" if consolidated_history_enabled else "legacy_per_window",
        "history_requests": 0,
        "history_concurrency": 1,
        "history_consolidated_runs": 1 if consolidated_history_enabled else 0,
        "history_consolidated_successes": 0,
        "history_fallbacks": 0,
        "windows": {window: {"age_eligible": 0, "requested": 0, "verified": 0, "rejected": 0} for window in WINDOWS},
    }
    initial = [
        row for row in rows
        if row["snapshot_depth"] >= float(min_book_depth_dollars)
        and row["contracts_24h"] >= float(min_contract_volume_24h)
    ]
    report["prefilter_candidates"] = len(initial)

    fresh_depth: dict[str, float] = {}
    for batch in _chunks(initial):
        report["orderbook_requests"] += 1
        try:
            books = orderbook_fetcher([row["ticker"] for row in batch])
        except Exception:
            report["orderbook_failures"] += 1
            continue
        for ticker, book in books.items():
            fresh_depth[ticker] = orderbook_depth_dollars(book)
    candidates = [row for row in initial if fresh_depth.get(row["ticker"], 0.0) >= float(min_book_depth_dollars)]
    candidates.sort(key=lambda row: (fresh_depth.get(row["ticker"], 0.0), row["contracts_24h"]), reverse=True)
    report["full_depth_candidates"] = len(candidates)
    limit = max(1, int(max_candidates_per_window))

    selected_by_window: dict[str, list[dict[str, Any]]] = {}
    for window, seconds in WINDOW_SECONDS.items():
        age_eligible = [row for row in candidates if row["opened_ts"] is not None and now_ts - row["opened_ts"] >= seconds]
        selected_by_window[window] = age_eligible[:limit]
        report["windows"][window]["age_eligible"] = len(age_eligible)
        report["windows"][window]["requested"] = len(selected_by_window[window])

    if consolidated_history_enabled:
        union: list[dict[str, Any]] = []
        seen: set[str] = set()
        for window in WINDOWS:
            for row in selected_by_window[window]:
                if row["ticker"] not in seen:
                    seen.add(row["ticker"])
                    union.append(row)
        aggregate_evidence = {window: {} for window in WINDOWS}
        aggregate_rejected = {window: {} for window in WINDOWS}
        try:
            for batch in _chunks(union):
                probabilities = {row["ticker"]: row["current_probability"] for row in batch}
                evidence_by_window, rejected_by_window, metadata = multi_window_evidence_builder(
                    probabilities,
                    observation_ts=now_ts,
                    windows=list(WINDOWS),
                )
                report["history_requests"] += int(metadata.get("request_count") or 0)
                for window in WINDOWS:
                    aggregate_evidence[window].update(evidence_by_window.get(window) or {})
                    aggregate_rejected[window].update(rejected_by_window.get(window) or {})
        except Exception:
            report["history_mode"] = "legacy_fallback"
            report["history_fallbacks"] += 1
        else:
            report["history_consolidated_successes"] = 1
            for window in WINDOWS:
                stats = report["windows"][window]
                for row in selected_by_window[window]:
                    ticker = row["ticker"]
                    item = aggregate_evidence[window].get(ticker)
                    reason = aggregate_rejected[window].get(ticker)
                    _write_state(conn, row, window=window, observed_at=observed_at, evidence=item,
                                 book_depth=fresh_depth[ticker], rejection=reason,
                                 public_candidate_enabled=public_candidate_enabled)
                    stats["verified" if item is not None else "rejected"] += 1
            return report

    jobs: list[tuple[str, list[dict[str, Any]], dict[str, float]]] = []
    for window in WINDOWS:
        for batch in _chunks(selected_by_window[window]):
            jobs.append((
                window,
                batch,
                {row["ticker"]: row["current_probability"] for row in batch},
            ))
    report["history_requests"] = len(jobs)
    max_workers = max(1, min(int(legacy_history_concurrency), 4, len(jobs) or 1))
    # Injected builders are commonly stateful test doubles. Keep those serial;
    # only the production network-only builder uses bounded parallel I/O.
    if evidence_builder is not build_batch_window_evidence:
        max_workers = 1
    report["history_concurrency"] = max_workers

    results: dict[int, tuple[dict[str, Any], dict[str, str]]] = {}

    def fetch_job(index: int) -> tuple[int, dict[str, Any], dict[str, str]]:
        window, _batch, probabilities = jobs[index]
        try:
            evidence, rejected = evidence_builder(
                probabilities,
                observation_ts=now_ts,
                window=window,
            )
        except Exception as exc:
            evidence = {}
            rejected = {ticker: f"batch_error:{exc}" for ticker in probabilities}
        return index, evidence, rejected

    if max_workers > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(fetch_job, index) for index in range(len(jobs))]
            for future in as_completed(futures):
                index, evidence, rejected = future.result()
                results[index] = (evidence, rejected)
    else:
        for index in range(len(jobs)):
            _, evidence, rejected = fetch_job(index)
            results[index] = (evidence, rejected)

    # SQLite writes remain single-threaded and deterministic.
    for index, (window, batch, _probabilities) in enumerate(jobs):
        evidence, rejected = results[index]
        stats = report["windows"][window]
        for row in batch:
            ticker = row["ticker"]
            item = evidence.get(ticker)
            reason = rejected.get(ticker)
            _write_state(conn, row, window=window, observed_at=observed_at, evidence=item,
                         book_depth=fresh_depth[ticker], rejection=reason,
                         public_candidate_enabled=public_candidate_enabled)
            stats["rejected" if item is None else "verified"] += 1
    return report
