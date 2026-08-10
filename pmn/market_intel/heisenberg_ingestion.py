"""Background Heisenberg candle ingestion and local variation computation.

This module implements the architecture PMN wants for full-market intelligence:
Heisenberg calls happen in a queue/background layer, while 1h/8h/24h/7d/30d
movement variations are derived locally from stored candles. The website should
consume the resulting state/artifacts, never call Heisenberg synchronously.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pmn.editorial.movement_policy import WINDOW_GATES, evaluate_public_qualification
from pmn.editorial.windows import OFFICIAL_WINDOWS, WINDOWS
from pmn.history.heisenberg import HeisenbergAPIError, HeisenbergClient, HeisenbergConfig
from pmn.storage.db import json_dumps, make_id

FETCH_RECENT = "fetch_recent_candles"
FETCH_LONG = "fetch_long_candles"
COMPUTE_VARIATIONS = "compute_variations"
JOB_TYPES = (FETCH_RECENT, FETCH_LONG, COMPUTE_VARIATIONS)

RECENT_INTERVAL = "1h"
LONG_INTERVAL = "1d"
RECENT_RANGE = timedelta(hours=24)
LONG_RANGE = timedelta(days=30)
RECENT_CADENCE = timedelta(minutes=15)
LONG_CADENCE = timedelta(hours=1)
COMPUTE_CADENCE = timedelta(minutes=5)
MAX_ATTEMPTS = 5
STALE_RUNNING_AFTER = timedelta(hours=2)

SHORT_WINDOWS = ("1h", "8h", "24h")
LONG_WINDOWS = ("7d", "30d")
WINDOW_INTERVAL = {"1h": RECENT_INTERVAL, "8h": RECENT_INTERVAL, "24h": RECENT_INTERVAL, "7d": LONG_INTERVAL, "30d": LONG_INTERVAL}


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _probability(value: Any) -> float | None:
    number = _float(value)
    if number is None:
        return None
    return round(number * 100.0, 6) if 0.0 <= number <= 1.0 else round(number, 6)


def _token_from_row(row: dict[str, Any]) -> str | None:
    for key in ("yes_token_id", "token_id"):
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    clob = row.get("clob_token_ids_json") or row.get("clobTokenIds")
    if isinstance(clob, str) and clob.strip():
        try:
            clob = json.loads(clob)
        except Exception:
            clob = []
    if isinstance(clob, list) and clob:
        return str(clob[0])
    return None


def _market_anchor(row: dict[str, Any]) -> datetime | None:
    for key in ("market_start_date", "market_created_at", "first_seen_at"):
        dt = parse_dt(row.get(key))
        if dt:
            return dt
    return None


def _closed(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or "").lower()
    return status not in {"", "active"} or row.get("closed") == 1 or row.get("archived") == 1 or row.get("active") == 0


def active_market_tokens(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return active Polymarket markets with a best-effort yes token id."""
    rows = conn.execute(
        """
        SELECT m.market_id, m.source, m.slug, m.question, m.url, m.status,
               m.first_seen_at, m.market_created_at, m.market_start_date, m.market_end_date,
               m.active, m.closed, m.archived, m.accepting_orders,
               m.yes_token_id, m.no_token_id, m.clob_token_ids_json,
               m.source_one_hour_price_change, m.source_one_day_price_change,
               m.source_one_week_price_change, m.source_one_month_price_change,
               m.source_volume_1wk, m.source_volume_1mo,
               mt.yes_token_id AS token_yes, mt.clob_token_ids_json AS token_clob,
               s.volume_24h, s.liquidity, s.probability, s.observed_at
        FROM markets m
        LEFT JOIN market_tokens mt ON mt.market_id = m.market_id
        LEFT JOIN (
            SELECT market_id, MAX(observed_at) AS max_obs
            FROM market_snapshots GROUP BY market_id
        ) latest ON latest.market_id = m.market_id
        LEFT JOIN market_snapshots s ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs
        WHERE lower(m.source) LIKE '%poly%'
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
          AND COALESCE(m.active, 1) != 0
        """
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        row = dict(r)
        token = _token_from_row(row) or row.get("token_yes") or _token_from_row({"clob_token_ids_json": row.get("token_clob")})
        row["token_id"] = str(token) if token not in (None, "") else None
        out.append(row)
    return out


def _clears_money_gate(volume: float | None, liquidity: float | None, *, min_volume: float, min_liquidity: float) -> bool:
    """Return whether a market can satisfy an owner-approved money gate."""
    volume_value = float(volume or 0.0)
    liquidity_value = float(liquidity or 0.0)
    return volume_value >= min_volume and liquidity_value >= max(min_liquidity, volume_value * 0.10)


def history_requirements(market: dict[str, Any]) -> dict[str, bool]:
    """Decide which external history ranges can affect a public result.

    Gamma supplies native 1h, 24h, 7d and 30d changes. Heisenberg remains
    necessary for the missing 8h baseline and for independently verifiable
    long-window evidence, but only after the market clears a possible public
    volume/liquidity gate. This prevents a complete Gamma universe from turning
    into tens of thousands of calls that can never produce a public story.
    """
    volume_24h = _float(market.get("volume_24h"))
    liquidity = _float(market.get("liquidity"))
    volume_7d = _float(market.get("source_volume_1wk"))
    volume_30d = _float(market.get("source_volume_1mo"))

    recent = _clears_money_gate(
        volume_24h,
        liquidity,
        min_volume=WINDOW_GATES["1h"].min_volume,
        min_liquidity=WINDOW_GATES["1h"].min_liquidity,
    )
    long_7d = _clears_money_gate(
        volume_7d if volume_7d is not None else volume_24h,
        liquidity,
        min_volume=WINDOW_GATES["7d"].min_volume,
        min_liquidity=WINDOW_GATES["7d"].min_liquidity,
    )
    long_30d = _clears_money_gate(
        volume_30d if volume_30d is not None else volume_24h,
        liquidity,
        min_volume=WINDOW_GATES["30d"].min_volume,
        min_liquidity=WINDOW_GATES["30d"].min_liquidity,
    )
    return {"recent": recent, "long": long_7d or long_30d, "compute": recent or long_7d or long_30d}


def enqueue_due_jobs(
    conn: sqlite3.Connection,
    *,
    now: datetime | None = None,
    recent_cadence: timedelta = RECENT_CADENCE,
    long_cadence: timedelta = LONG_CADENCE,
    compute_cadence: timedelta = COMPUTE_CADENCE,
) -> dict[str, Any]:
    """Create due background jobs per token × candle type plus compute jobs.

    This intentionally enqueues two candle-fetch job types, not five window jobs.
    """
    now = now or datetime.now(timezone.utc)
    markets = active_market_tokens(conn)
    allowed_jobs: set[tuple[str, str, str]] = set()
    requirements_by_market: dict[str, dict[str, bool]] = {}
    for market in markets:
        market_id = str(market.get("market_id") or "")
        token = str(market.get("token_id") or "")
        needs = history_requirements(market)
        requirements_by_market[market_id] = needs
        if not market_id or not token:
            continue
        if needs["recent"]:
            allowed_jobs.add((market_id, token, FETCH_RECENT))
        if needs["long"]:
            allowed_jobs.add((market_id, token, FETCH_LONG))
        if needs["compute"]:
            allowed_jobs.add((market_id, token, COMPUTE_VARIATIONS))

    obsolete_pending_removed = cleanup_obsolete_pending_jobs(conn, allowed_jobs=allowed_jobs)
    created = 0
    skipped_no_token = 0
    skipped_not_money_qualified = 0
    eligible_markets = 0
    for market in markets:
        token = market.get("token_id")
        if not token:
            skipped_no_token += 1
            continue
        needs = requirements_by_market.get(str(market.get("market_id") or ""), {})
        if not needs.get("compute"):
            skipped_not_money_qualified += 1
            continue
        eligible_markets += 1
        priority = _priority(market)
        if needs.get("recent") and _job_due(conn, market["market_id"], token, FETCH_RECENT, now, recent_cadence):
            _insert_job(conn, market["market_id"], token, FETCH_RECENT, now, priority)
            created += 1
        anchor = _market_anchor(market)
        if needs.get("long") and anchor and now - anchor >= WINDOWS["7d"].duration:
            if _job_due(conn, market["market_id"], token, FETCH_LONG, now, long_cadence):
                _insert_job(conn, market["market_id"], token, FETCH_LONG, now, priority)
                created += 1
        if needs.get("compute") and _job_due(conn, market["market_id"], token, COMPUTE_VARIATIONS, now, compute_cadence):
            _insert_job(conn, market["market_id"], token, COMPUTE_VARIATIONS, now, priority)
            created += 1
    conn.commit()
    return {
        "markets_seen": len(markets),
        "markets_history_eligible": eligible_markets,
        "enqueued": created,
        "skipped_no_token": skipped_no_token,
        "skipped_not_money_qualified": skipped_not_money_qualified,
        "obsolete_pending_removed": obsolete_pending_removed,
        "job_types": list(JOB_TYPES),
    }


def cleanup_obsolete_pending_jobs(
    conn: sqlite3.Connection,
    *,
    allowed_jobs: set[tuple[str, str, str]] | None = None,
) -> int:
    """Remove pending work that can no longer affect an active public market."""
    cursor = conn.execute(
        """
        DELETE FROM market_scan_queue
        WHERE status = 'pending'
          AND NOT EXISTS (
              SELECT 1 FROM markets m
              WHERE m.market_id = market_scan_queue.market_id
                AND lower(m.source) LIKE '%poly%'
                AND COALESCE(m.closed, 0) = 0
                AND COALESCE(m.archived, 0) = 0
                AND COALESCE(m.active, 1) != 0
          )
        """
    )
    removed = max(int(cursor.rowcount or 0), 0)
    if allowed_jobs is not None:
        pending = conn.execute(
            "SELECT id, market_id, token_id, job_type FROM market_scan_queue WHERE status = 'pending'"
        ).fetchall()
        stale_ids = [
            int(row["id"])
            for row in pending
            if (str(row["market_id"]), str(row["token_id"]), str(row["job_type"])) not in allowed_jobs
        ]
        if stale_ids:
            conn.executemany("DELETE FROM market_scan_queue WHERE id = ?", ((row_id,) for row_id in stale_ids))
            removed += len(stale_ids)
    return removed


def _job_due(conn: sqlite3.Connection, market_id: str, token_id: str, job_type: str, now: datetime, cadence: timedelta) -> bool:
    unfinished = conn.execute(
        """
        SELECT 1 FROM market_scan_queue
        WHERE market_id = ? AND token_id = ? AND job_type = ?
          AND status IN ('pending', 'running')
        LIMIT 1
        """,
        (market_id, token_id, job_type),
    ).fetchone()
    if unfinished is not None:
        return False
    existing = conn.execute(
        """
        SELECT status, next_due_at, finished_at, last_run_at
        FROM market_scan_queue
        WHERE market_id = ? AND token_id = ? AND job_type = ?
        ORDER BY COALESCE(finished_at, last_run_at, created_at) DESC, id DESC LIMIT 1
        """,
        (market_id, token_id, job_type),
    ).fetchone()
    if existing is None:
        return True
    status = existing["status"]
    last = parse_dt(existing["finished_at"] or existing["last_run_at"])
    return last is None or now - last >= cadence


def _insert_job(conn: sqlite3.Connection, market_id: str, token_id: str, job_type: str, now: datetime, priority: int) -> None:
    conn.execute(
        """
        INSERT INTO market_scan_queue (market_id, token_id, job_type, next_due_at, priority, status, attempts, created_at)
        VALUES (?, ?, ?, ?, ?, 'pending', 0, ?)
        """,
        (market_id, token_id, job_type, iso(now), int(priority), iso(now)),
    )


def run_due_jobs(
    conn: sqlite3.Connection,
    *,
    client: Any | None = None,
    now: datetime | None = None,
    limit: int = 100,
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run due queue jobs. Intended for a systemd timer/background worker."""
    now = now or datetime.now(timezone.utc)
    client = client if client is not None else HeisenbergClient(HeisenbergConfig.from_env())
    recovered_stale_running = recover_stale_running_jobs(conn, now=now)
    rows = conn.execute(
        """
        SELECT * FROM market_scan_queue
        WHERE status = 'pending' AND next_due_at <= ?
        ORDER BY next_due_at ASC, priority DESC, id ASC
        LIMIT ?
        """,
        (iso(now), int(limit)),
    ).fetchall()
    processed = 0
    failed = 0
    by_type: dict[str, int] = {}
    for row in rows:
        job = dict(row)
        by_type[job["job_type"]] = by_type.get(job["job_type"], 0) + 1
        ok = _run_one_job(conn, job, client, now)
        processed += 1
        failed += 0 if ok else 1
    if out_dir:
        write_precomputed_artifacts(conn, out_dir=out_dir, now=now)
    conn.commit()
    failure_rate = (failed / processed) if processed else 0.0
    return {
        "processed": processed,
        "failed": failed,
        "failure_rate": round(failure_rate, 4),
        "by_type": by_type,
        "recovered_stale_running": recovered_stale_running,
    }


def recover_stale_running_jobs(
    conn: sqlite3.Connection,
    *,
    now: datetime | None = None,
    stale_after: timedelta = STALE_RUNNING_AFTER,
) -> int:
    """Return abandoned `running` jobs to the pending queue.

    Long SSH/session interruptions can leave a queue row stuck in `running` even
    though the systemd worker has exited. A stuck row should not permanently
    block that token/window from refresh; the next durable worker tick can retry
    it with normal attempts/backoff accounting.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = now - stale_after
    rows = conn.execute(
        """
        SELECT id, last_run_at, created_at
        FROM market_scan_queue
        WHERE status = 'running'
        """
    ).fetchall()
    recovered = 0
    for row in rows:
        last = parse_dt(row["last_run_at"] or row["created_at"])
        if last is not None and last > cutoff:
            continue
        conn.execute(
            """
            UPDATE market_scan_queue
            SET status='pending', next_due_at=?, last_error=?
            WHERE id=?
            """,
            (iso(now), "recovered_stale_running_job", row["id"]),
        )
        recovered += 1
    if recovered:
        conn.commit()
    return recovered


def _run_one_job(conn: sqlite3.Connection, job: dict[str, Any], client: Any, now: datetime) -> bool:
    attempts = int(job.get("attempts") or 0) + 1
    conn.execute("UPDATE market_scan_queue SET status='running', attempts=?, last_run_at=? WHERE id=?", (attempts, iso(now), job["id"]))
    try:
        if job["job_type"] == COMPUTE_VARIATIONS:
            compute_variations(conn, now=now, market_ids=[job["market_id"]])
        else:
            if not bool(client.is_available()):
                raise RuntimeError("heisenberg_unavailable:no_token")
            if job["job_type"] == FETCH_RECENT:
                start, end, interval = now - RECENT_RANGE, now, RECENT_INTERVAL
            elif job["job_type"] == FETCH_LONG:
                start, end, interval = now - LONG_RANGE, now, LONG_INTERVAL
            else:
                raise ValueError(f"unknown job_type {job['job_type']}")
            candles = client.fetch_polymarket_candlesticks(
                token_id=str(job["token_id"]),
                start=start,
                end=end,
                interval=interval,
                limit=200,
            )
            _upsert_candles(conn, market_id=job["market_id"], token_id=job["token_id"], interval=interval, candles=candles, fetched_at=now)
        conn.execute("UPDATE market_scan_queue SET status='done', finished_at=?, last_error=NULL WHERE id=?", (iso(now), job["id"]))
        return True
    except HeisenbergAPIError as exc:
        _mark_job_failure(conn, job, attempts, now, str(exc), retry_after=exc.retry_after)
        return False
    except Exception as exc:
        _mark_job_failure(conn, job, attempts, now, str(exc))
        return False


def _mark_job_failure(conn: sqlite3.Connection, job: dict[str, Any], attempts: int, now: datetime, error: str, *, retry_after: float | None = None) -> None:
    if attempts >= MAX_ATTEMPTS:
        conn.execute(
            "UPDATE market_scan_queue SET status='dead', last_error=?, finished_at=? WHERE id=?",
            (error[:1000], iso(now), job["id"]),
        )
        return
    if retry_after is not None and retry_after > 0:
        delay = timedelta(seconds=float(retry_after))
    else:
        delay = timedelta(minutes=min(2 ** max(attempts - 1, 0), 8))
    conn.execute(
        "UPDATE market_scan_queue SET status='pending', last_error=?, next_due_at=? WHERE id=?",
        (error[:1000], iso(now + delay), job["id"]),
    )


def _upsert_candles(conn: sqlite3.Connection, *, market_id: str, token_id: str, interval: str, candles: list[dict[str, Any]], fetched_at: datetime) -> int:
    count = 0
    for row in candles or []:
        # Heisenberg Polymarket Candlesticks (agent 568) returns `candle_time`.
        # Keep the older aliases for tests/backward compatibility, but make the
        # production field first-class so successful API responses become stored
        # evidence instead of silently producing zero inserted candles.
        observed = parse_dt(row.get("candle_time") or row.get("timestamp") or row.get("observed_at") or row.get("time"))
        probability = _probability(row.get("close") or row.get("probability") or row.get("price") or row.get("yes_price"))
        if not observed or probability is None:
            continue
        volume = _float(row.get("volume") or row.get("volume_24h"))
        conn.execute(
            """
            INSERT INTO price_candles (market_id, token_id, provider, interval, observed_at, probability, volume, raw_json, fetched_at)
            VALUES (?, ?, 'heisenberg', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(token_id, interval, observed_at) DO UPDATE SET
                market_id=excluded.market_id,
                probability=excluded.probability,
                volume=excluded.volume,
                raw_json=excluded.raw_json,
                fetched_at=excluded.fetched_at
            """,
            (market_id, token_id, interval, iso(observed), probability, volume, json_dumps(row), iso(fetched_at)),
        )
        count += 1
    return count


def compute_variations(
    conn: sqlite3.Connection,
    *,
    now: datetime | None = None,
    market_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Derive all official-window deltas locally from stored candles.

    This function never calls Heisenberg. It is safe to run every few minutes.
    """
    now = now or datetime.now(timezone.utc)
    markets = [market for market in active_market_tokens(conn) if history_requirements(market)["compute"]]
    if market_ids is not None:
        allowed = set(market_ids)
        markets = [m for m in markets if m["market_id"] in allowed]
    processed = 0
    states = 0
    public_candidates = 0
    for market in markets:
        processed += 1
        token = market.get("token_id")
        for window in OFFICIAL_WINDOWS:
            state = _compute_one_window(conn, market, token, window, now)
            states += 1
            public_candidates += 1 if state.get("is_public_candidate") else 0
            _upsert_window_state(conn, state)
            _upsert_compat_ledger(conn, market, state, now)
    conn.commit()
    return {"markets_processed": processed, "states_written": states, "public_candidates": public_candidates}


def _compute_one_window(conn: sqlite3.Connection, market: dict[str, Any], token: str | None, window: str, now: datetime) -> dict[str, Any]:
    base: dict[str, Any] = {
        "market_id": market["market_id"],
        "token_id": token or "",
        "window": window,
        "checked_at": iso(now),
        "current_probability": None,
        "previous_probability": None,
        "delta_points": None,
        "delta_pct": None,
        "volume_window": None,
        "volume_24h": _float(market.get("volume_24h")),
        "liquidity": _float(market.get("liquidity")),
        "relevant_volume": None,
        "volume_source": None,
        "evidence_observed_at": None,
        "baseline_observed_at": None,
        "gate_version": "owner_public_v2",
        "rejection_json": None,
        "provider": "skipped",
        "confidence": "unknown",
        "is_public_candidate": 0,
        "public_reason": None,
    }
    if not token:
        return {**base, "is_eligible": 0, "skip_reason": "no_token"}
    if _closed(market):
        return {**base, "is_eligible": 0, "skip_reason": "closed"}
    anchor = _market_anchor(market)
    if anchor and now - anchor < WINDOWS[window].duration:
        return {**base, "is_eligible": 0, "skip_reason": "too_young"}
    if anchor is None:
        return {**base, "is_eligible": 0, "skip_reason": "deferred"}
    interval = WINDOW_INTERVAL[window]
    # Gamma snapshots are the canonical present price. Provider candles supply
    # historical baselines only; an old final candle must never become the
    # current probability merely because the queue refreshed `checked_at`.
    current = _nearest_snapshot(conn, market["market_id"], now, prefer_before=True)
    if current is not None and not _baseline_is_fresh(current, now, "1h"):
        current = None
    prior_target = now - WINDOWS[window].duration
    previous = _nearest_snapshot(conn, market["market_id"], prior_target, prefer_before=True, allow_after=False)
    provider = "local_cache"
    confidence = "high"

    if previous is None or not _baseline_is_fresh(previous, prior_target, window):
        previous = _nearest_candle(conn, token, interval, prior_target, prefer_before=True)
        provider = "heisenberg"
        confidence = "high" if window == "30d" else "medium"

    # Short windows should not depend exclusively on Heisenberg. PMN already
    # stores Polymarket snapshots every production cycle, and those snapshots
    # are the most reliable fallback for 1h/8h/24h when the provider returns an
    # empty recent-candle response for an otherwise active token. Keep long
    # windows on Heisenberg/daily candles so 30d truth is not inferred from an
    # insufficient local history span.
    if (current is None or previous is None) and window in SHORT_WINDOWS:
        previous = _nearest_snapshot(conn, market["market_id"], prior_target, prefer_before=True)
        if current is not None and previous is not None:
            provider = "local_cache"
            confidence = "medium"

    if current is None or previous is None:
        return {**base, "is_eligible": 1, "skip_reason": "provider_error", "provider": "skipped"}
    current_p = float(current["probability"])
    previous_p = float(previous["probability"])
    delta = round(current_p - previous_p, 6)
    delta_pct = round((delta / previous_p) * 100.0, 6) if previous_p else None
    volume_window, volume_source = _relevant_window_volume(conn, market, token, window, prior_target, now)
    public, reason, qualification = _public_gate(
        market,
        window,
        delta,
        volume_window=volume_window,
        current_probability=current_p,
        previous_probability=previous_p,
    )
    return {
        **base,
        "is_eligible": 1,
        "skip_reason": None,
        "current_probability": current_p,
        "previous_probability": previous_p,
        "delta_points": delta,
        "delta_pct": delta_pct,
        "volume_window": volume_window,
        "volume_24h": _float(market.get("volume_24h")),
        "liquidity": _float(market.get("liquidity")),
        "relevant_volume": qualification.relevant_volume,
        "volume_source": volume_source,
        "evidence_observed_at": current["observed_at"],
        "baseline_observed_at": previous["observed_at"],
        "gate_version": qualification.gate_version,
        "rejection_json": json_dumps({"reason_codes": qualification.reason_codes}),
        "provider": provider,
        "confidence": confidence,
        "is_public_candidate": 1 if public else 0,
        "public_reason": reason,
    }


def _baseline_is_fresh(row: sqlite3.Row | dict[str, Any], target: datetime, window: str) -> bool:
    observed = parse_dt(row["observed_at"] if hasattr(row, "keys") else row.get("observed_at"))
    if observed is None:
        return False
    tolerance = {
        "1h": timedelta(hours=2),
        "8h": timedelta(hours=3),
        "24h": timedelta(hours=6),
        "7d": timedelta(hours=24),
        "30d": timedelta(days=2),
    }.get(window, timedelta(hours=6))
    return abs(observed - target) <= tolerance


def _nearest_candle(conn: sqlite3.Connection, token_id: str, interval: str, target: datetime, *, prefer_before: bool) -> sqlite3.Row | None:
    if prefer_before:
        row = conn.execute(
            """
            SELECT * FROM price_candles
            WHERE token_id = ? AND interval = ? AND observed_at <= ? AND probability IS NOT NULL
            ORDER BY observed_at DESC LIMIT 1
            """,
            (token_id, interval, iso(target)),
        ).fetchone()
        if row:
            return row
    return conn.execute(
        """
        SELECT * FROM price_candles
        WHERE token_id = ? AND interval = ? AND probability IS NOT NULL
        ORDER BY ABS(strftime('%s', observed_at) - strftime('%s', ?)) ASC LIMIT 1
        """,
        (token_id, interval, iso(target)),
    ).fetchone()


def _nearest_snapshot(
    conn: sqlite3.Connection,
    market_id: str,
    target: datetime,
    *,
    prefer_before: bool,
    allow_after: bool = True,
) -> sqlite3.Row | None:
    if prefer_before:
        row = conn.execute(
            """
            SELECT probability, observed_at
            FROM market_snapshots
            WHERE market_id = ? AND observed_at <= ? AND probability IS NOT NULL
            ORDER BY observed_at DESC LIMIT 1
            """,
            (market_id, iso(target)),
        ).fetchone()
        if row:
            return row
        if not allow_after:
            return None
    return conn.execute(
        """
        SELECT probability, observed_at
        FROM market_snapshots
        WHERE market_id = ? AND probability IS NOT NULL
        ORDER BY ABS(strftime('%s', observed_at) - strftime('%s', ?)) ASC LIMIT 1
        """,
        (market_id, iso(target)),
    ).fetchone()


def _relevant_window_volume(
    conn: sqlite3.Connection,
    market: dict[str, Any],
    token_id: str,
    window: str,
    start: datetime,
    end: datetime,
) -> tuple[float | None, str]:
    if window == "7d" and _float(market.get("source_volume_1wk")) is not None:
        return _float(market.get("source_volume_1wk")), "polymarket_volume1wk"
    if window == "30d" and _float(market.get("source_volume_1mo")) is not None:
        return _float(market.get("source_volume_1mo")), "polymarket_volume1mo"
    if window in LONG_WINDOWS:
        row = conn.execute(
            """
            SELECT SUM(volume) AS volume_window
            FROM price_candles
            WHERE token_id = ? AND interval = ? AND observed_at > ? AND observed_at <= ?
            """,
            (token_id, WINDOW_INTERVAL[window], iso(start), iso(end)),
        ).fetchone()
        candle_volume = _float(row["volume_window"]) if row else None
        if candle_volume is not None and candle_volume > 0:
            return candle_volume, "heisenberg_candle_sum"
    return _float(market.get("volume_24h")), "polymarket_volume24h_fallback"


def _public_gate(
    market: dict[str, Any],
    window: str,
    delta: float,
    *,
    volume_window: float | None = None,
    current_probability: float | None = None,
    previous_probability: float | None = None,
) -> tuple[bool, str, Any]:
    qualification = evaluate_public_qualification({
        "source": market.get("source") or "polymarket",
        "window": window,
        "delta_points": delta,
        "current_probability": current_probability,
        "previous_probability": previous_probability,
        "volume_24h": market.get("volume_24h"),
        "volume_window": volume_window,
        "liquidity": market.get("liquidity"),
    })
    return qualification.qualified, qualification.primary_reason, qualification


def _upsert_window_state(conn: sqlite3.Connection, state: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO market_window_state (
            market_id, token_id, window, is_eligible, skip_reason, checked_at,
            current_probability, previous_probability, delta_points, delta_pct,
            volume_window, volume_24h, liquidity, relevant_volume, volume_source,
            evidence_observed_at, baseline_observed_at, gate_version, rejection_json,
            provider, confidence, is_public_candidate, public_reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            provider=excluded.provider,
            confidence=excluded.confidence,
            is_public_candidate=excluded.is_public_candidate,
            public_reason=excluded.public_reason
        """,
        (
            state["market_id"], state["token_id"], state["window"], state.get("is_eligible"), state.get("skip_reason"), state.get("checked_at"),
            state.get("current_probability"), state.get("previous_probability"), state.get("delta_points"), state.get("delta_pct"),
            state.get("volume_window"), state.get("volume_24h"), state.get("liquidity"), state.get("relevant_volume"), state.get("volume_source"),
            state.get("evidence_observed_at"), state.get("baseline_observed_at"), state.get("gate_version"), state.get("rejection_json"),
            state.get("provider"), state.get("confidence"), int(state.get("is_public_candidate") or 0), state.get("public_reason"),
        ),
    )


def _upsert_compat_ledger(conn: sqlite3.Connection, market: dict[str, Any], state: dict[str, Any], now: datetime) -> None:
    result_status = "checked" if state.get("is_eligible") and state.get("skip_reason") is None else "skipped"
    provider = state.get("provider") if result_status == "checked" else None
    scan_id = make_id("precomp", "background", str(state["market_id"]).replace(":", "-"), state["window"])
    conn.execute(
        """
        INSERT INTO market_window_scan_ledger (
            scan_id, market_id, source, run_type, window, eligible, eligibility_reason,
            provider, first_checked_at, checked_at, current_probability, previous_probability,
            delta_points, volume_window, volume_24h, liquidity, result_status,
            skip_reason, next_check_at, raw_json
        ) VALUES (?, ?, 'Polymarket', 'background', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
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
            volume_24h=excluded.volume_24h,
            liquidity=excluded.liquidity,
            result_status=excluded.result_status,
            skip_reason=excluded.skip_reason,
            raw_json=excluded.raw_json
        """,
        (
            scan_id,
            state["market_id"],
            state["window"],
            int(state.get("is_eligible") or 0),
            "eligible_by_market_age" if state.get("is_eligible") else (state.get("skip_reason") or "skipped"),
            provider,
            state["checked_at"],
            state["checked_at"],
            state.get("current_probability"),
            state.get("previous_probability"),
            state.get("delta_points"),
            None,
            _float(market.get("volume_24h")) or 0.0,
            _float(market.get("liquidity")) or 0.0,
            result_status,
            state.get("skip_reason"),
            json_dumps({"source": "heisenberg_background_ingestion", "confidence": state.get("confidence"), "public_reason": state.get("public_reason")}),
        ),
    )


def write_coverage_report(conn: sqlite3.Connection, *, now: datetime | None = None, public_rows_shown: dict[str, int] | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    generated = iso(now)
    active_markets = active_market_tokens(conn)
    active_market_ids = {str(row["market_id"]) for row in active_markets}
    total_active = len(active_market_ids)
    by_window: dict[str, dict[str, Any]] = {}
    for window in OFFICIAL_WINDOWS:
        rows = [
            dict(r)
            for r in conn.execute("SELECT * FROM market_window_state WHERE window = ?", (window,)).fetchall()
            if str(r["market_id"]) in active_market_ids
        ]
        stats = {
            "total_active_markets": total_active,
            "state_rows": len(rows),
            "unchecked_markets": max(total_active - len(rows), 0),
            "total_eligible": sum(1 for r in rows if r.get("is_eligible")),
            "checked_heisenberg": sum(1 for r in rows if r.get("provider") == "heisenberg" and r.get("skip_reason") is None),
            "checked_local_cache": sum(1 for r in rows if r.get("provider") == "local_cache" and r.get("skip_reason") is None),
            "skipped_too_young": sum(1 for r in rows if r.get("skip_reason") == "too_young"),
            "skipped_closed": sum(1 for r in rows if r.get("skip_reason") in {"closed", "resolved"}),
            "skipped_no_token": sum(1 for r in rows if r.get("skip_reason") == "no_token"),
            "skipped_provider_error": sum(1 for r in rows if r.get("skip_reason") == "provider_error"),
            "deferred_budget": sum(1 for r in rows if r.get("skip_reason") == "deferred"),
            "public_candidates": sum(1 for r in rows if r.get("is_public_candidate")),
            "public_rows_shown": int((public_rows_shown or {}).get(window, 0)),
        }
        checked = stats["checked_heisenberg"] + stats["checked_local_cache"]
        stats["coverage_pct"] = round((checked / stats["total_eligible"]) * 100.0, 2) if stats["total_eligible"] else 0.0
        stats["processed_pct_active"] = round((stats["state_rows"] / total_active) * 100.0, 2) if total_active else 0.0
        stats["heisenberg_checked_pct_active"] = round((stats["checked_heisenberg"] / total_active) * 100.0, 2) if total_active else 0.0
        by_window[window] = stats
        conn.execute(
            """
            INSERT INTO coverage_report (
                generated_at, window, total_active_markets, total_eligible,
                checked_heisenberg, checked_local_cache, skipped_too_young,
                skipped_closed, skipped_no_token, skipped_provider_error,
                deferred_budget, public_candidates, public_rows_shown
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                generated,
                window,
                stats["total_active_markets"],
                stats["total_eligible"],
                stats["checked_heisenberg"],
                stats["checked_local_cache"],
                stats["skipped_too_young"],
                stats["skipped_closed"],
                stats["skipped_no_token"],
                stats["skipped_provider_error"],
                stats["deferred_budget"],
                stats["public_candidates"],
                stats["public_rows_shown"],
            ),
        )
    conn.commit()
    return {"generated_at": generated, "total_active_markets": total_active, "by_window": by_window}


def public_candidates(conn: sqlite3.Connection, *, limit: int | None = None) -> list[dict[str, Any]]:
    sql = """
        SELECT st.*, m.question, m.category, m.slug, m.url AS source_url, s.volume_24h, s.liquidity
        FROM market_window_state st
        LEFT JOIN markets m ON m.market_id = st.market_id
        LEFT JOIN (
            SELECT market_id, MAX(observed_at) AS max_obs FROM market_snapshots GROUP BY market_id
        ) latest ON latest.market_id = st.market_id
        LEFT JOIN market_snapshots s ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs
        WHERE st.is_public_candidate = 1
          AND lower(m.source) LIKE '%poly%'
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
          AND COALESCE(m.active, 1) != 0
        ORDER BY ABS(COALESCE(st.delta_points, 0)) DESC, COALESCE(s.volume_24h, 0) DESC
    """
    if limit is not None:
        sql += f" LIMIT {int(limit)}"
    out = []
    for row in conn.execute(sql).fetchall():
        r = dict(row)
        out.append({
            "signal_id": make_id("precomp", r["market_id"], r["window"]),
            "market_id": r["market_id"],
            "marketId": r["market_id"],
            "source": "Polymarket",
            "question": r.get("question"),
            "headline": _headline(r),
            "category": r.get("category"),
            "slug": r.get("slug"),
            "source_url": r.get("source_url"),
            "sourceUrl": r.get("source_url"),
            "window": r["window"],
            "current_probability": r.get("current_probability"),
            "probability": r.get("current_probability"),
            "previous_probability": r.get("previous_probability"),
            "previousProbability": r.get("previous_probability"),
            "delta_points": r.get("delta_points"),
            "deltaPoints": r.get("delta_points"),
            "deltaPct": r.get("delta_pct"),
            "provider": r.get("provider"),
            "confidence": r.get("confidence"),
            "volume_24h": r.get("volume_24h") or 0,
            "volume24h": r.get("volume_24h") or 0,
            "liquidity": r.get("liquidity") or 0,
            "trigger_type": "heisenberg_precomputed_move",
            "status": "candidate",
            "detected_at": r.get("checked_at"),
        })
    return out


def write_precomputed_artifacts(conn: sqlite3.Connection, *, out_dir: str | Path, now: datetime | None = None) -> dict[str, str]:
    """Write atomic precomputed artifacts without blocking on external APIs."""
    now = now or datetime.now(timezone.utc)
    dest = Path(out_dir)
    operator_dir = dest / "operator"
    api_dir = dest / "api" / "v1"
    frontend_dir = dest / "frontend" / "v2"
    for d in (operator_dir, api_dir, frontend_dir):
        d.mkdir(parents=True, exist_ok=True)
    moves = public_candidates(conn)
    shown_by_window: dict[str, int] = {}
    for row in moves:
        shown_by_window[row["window"]] = shown_by_window.get(row["window"], 0) + 1
    coverage = write_coverage_report(conn, now=now, public_rows_shown=shown_by_window)
    live_payload = {"liveMoves": moves, "meta": {"count": len(moves), "generatedAt": iso(now), "source": "heisenberg_precomputed"}}
    home_payload = {
        "generated_at": iso(now),
        "total_active": coverage["total_active_markets"],
        "coverage": coverage,
        "windowSections": {w: [m for m in moves if m["window"] == w][:25] for w in OFFICIAL_WINDOWS},
        "liveMoves": moves[:50],
    }
    coverage_path = operator_dir / "heisenberg_window_coverage_latest.json"
    live_path = api_dir / "precomputed-live-moves.json"
    home_path = frontend_dir / "precomputed-home.json"
    _atomic_json(coverage_path, coverage)
    _atomic_json(live_path, live_payload)
    _atomic_json(home_path, home_payload)
    return {"coverage": str(coverage_path), "live_moves": str(live_path), "home": str(home_path)}


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2, sort_keys=True, default=str)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _headline(row: dict[str, Any]) -> str:
    subject = str(row.get("question") or row.get("market_id") or "Market").strip().rstrip("?")
    delta = _float(row.get("delta_points")) or 0.0
    direction = "jump" if delta > 0 else "collapse" if delta < 0 else "move"
    prev = _float(row.get("previous_probability")) or 0.0
    curr = _float(row.get("current_probability")) or 0.0
    return f"{subject} odds {direction} from {prev:.0f}% to {curr:.0f}% over {row.get('window')}"


def _priority(row: dict[str, Any]) -> int:
    volume = _float(row.get("volume_24h")) or 0.0
    liquidity = _float(row.get("liquidity")) or 0.0
    return int(min(1000, max(volume, liquidity) / 1000.0))
