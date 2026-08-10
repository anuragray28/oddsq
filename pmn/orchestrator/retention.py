"""Cleanup raw archive, job logs, snapshots, and rollups. Dry-run mode.
"""

import json
import os
import sqlite3
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable

from .config import get_db_path, get_out_dir, load_config
from ..storage.db import connect, execute_schema
from ..storage.mysql_archive import sync_sqlite_archive_until_caught_up


MAX_RETENTION_SECONDS_TOTAL = 45.0


def _stop_reason(
    deadline_monotonic: float | None,
    should_stop: Callable[[], bool] | None = None,
) -> str | None:
    if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
        return "global_time_budget_exhausted"
    if should_stop is not None and should_stop():
        return "production_cycle_active"
    return None


def _interrupted_result(
    *,
    result_key: str,
    changed: int,
    dry_run: bool,
    started: float,
    reason: str,
) -> dict[str, Any]:
    return {
        result_key: changed,
        "status": "deferred",
        "reason": reason,
        "limit_reached": True,
        "row_limit_reached": False,
        "time_limit_reached": reason == "global_time_budget_exhausted",
        # An interrupted probe cannot prove that the backlog is empty.
        "backlog_remaining": True,
        "oldest_remaining": None,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "dry_run": dry_run,
    }


def _sqlite_storage_metrics(
    db_path: str | Path,
    *,
    storage_budget_bytes: int,
) -> dict[str, Any]:
    """Keep optional telemetry out of the orchestrator import graph."""
    try:
        from ..operator.cycle_telemetry import sqlite_storage_snapshot

        return sqlite_storage_snapshot(
            db_path,
            storage_budget_bytes=storage_budget_bytes,
        )
    except Exception as exc:
        return {
            "status": "unavailable",
            "error_type": type(exc).__name__,
        }


def _retention_time_budget_seconds(config: dict[str, Any]) -> float:
    configured = max(
        0.1,
        float(config.get("retention_max_seconds_total", 20.0)),
    )
    return min(configured, MAX_RETENTION_SECONDS_TOTAL)


def _parse_dt_from_filename(name: str) -> datetime | None:
    """Try to extract a date from archive filenames like 20240602_120000_events.json."""
    try:
        # Look for YYYY-MM-DD in parent directory
        parts = name.split("_")
        if len(parts) >= 1 and len(parts[0]) == 8 and parts[0].isdigit():
            return datetime.strptime(parts[0], "%Y%m%d").replace(tzinfo=timezone.utc)
        if len(parts) >= 1 and len(parts[0]) == 10 and parts[0][4] == "-":
            return datetime.strptime(parts[0], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except Exception:
        pass
    return None


def _parse_dt_from_dir(path: Path) -> datetime | None:
    """Try to parse YYYY-MM-DD from a directory name."""
    try:
        return datetime.strptime(path.name, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except Exception:
        pass
    try:
        return datetime.strptime(path.name, "%Y%m%d").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _table_exists(conn, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone() is not None


def _bounded_delete(
    conn,
    *,
    table: str,
    where_sql: str,
    params: tuple[Any, ...],
    order_sql: str,
    dry_run: bool,
    max_rows: int = 100_000,
    batch_rows: int = 5_000,
    max_seconds: float = 8.0,
    deadline_monotonic: float | None = None,
    should_stop: Callable[[], bool] | None = None,
    set_sql: str | None = None,
    result_key: str = "deleted_rows",
) -> dict[str, Any]:
    """Mutate oldest matching rows without allowing retention to own the cycle.

    Table names and predicates are internal constants from this module. Each
    batch commits independently so SQLite can reuse freed pages immediately and
    a later retention pass can continue where this one stopped.
    """
    initial_stop = _stop_reason(deadline_monotonic, should_stop)
    if initial_stop:
        return {
            result_key: 0,
            "status": "skipped",
            "reason": initial_stop,
            "dry_run": dry_run,
        }
    if not _table_exists(conn, table):
        return {result_key: 0, "status": "table_missing", "dry_run": dry_run}

    row_cap = max(1, int(max_rows))
    batch_cap = max(1, min(int(batch_rows), row_cap))
    time_cap = max(0.1, float(max_seconds))
    if deadline_monotonic is not None:
        time_cap = max(0.0, min(time_cap, deadline_monotonic - time.monotonic()))
    select_sql = (
        f"SELECT t.rowid FROM {table} AS t WHERE {where_sql} "
        f"ORDER BY {order_sql}, t.rowid LIMIT ?"
    )

    def backlog_probe() -> dict[str, Any]:
        if _stop_reason(deadline_monotonic, should_stop):
            return {"backlog_remaining": True, "oldest_remaining": None}
        try:
            row = conn.execute(
                f"SELECT {order_sql} AS oldest_value FROM {table} AS t "
                f"WHERE {where_sql} ORDER BY {order_sql}, t.rowid LIMIT 1",
                params,
            ).fetchone()
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            return {"backlog_remaining": True, "oldest_remaining": None}
        return {
            "backlog_remaining": row is not None,
            "oldest_remaining": row[0] if row is not None else None,
        }
    started = time.monotonic()

    if time_cap <= 0:
        return {
            result_key: 0,
            "status": "skipped",
            "reason": "global_time_budget_exhausted",
            "dry_run": dry_run,
        }

    if dry_run:
        try:
            candidate_count = conn.execute(
                f"SELECT COUNT(1) FROM ({select_sql})",
                (*params, row_cap + 1),
            ).fetchone()[0]
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            return _interrupted_result(
                result_key=result_key,
                changed=0,
                dry_run=True,
                started=started,
                reason="global_time_budget_exhausted",
            )
        return {
            result_key: min(candidate_count, row_cap),
            "limit_reached": candidate_count > row_cap,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "dry_run": True,
            **backlog_probe(),
        }

    changed = 0
    time_limit_reached = False
    while changed < row_cap:
        reason = _stop_reason(deadline_monotonic, should_stop)
        if reason:
            return _interrupted_result(
                result_key=result_key,
                changed=changed,
                dry_run=False,
                started=started,
                reason=reason,
            )
        if time.monotonic() - started >= time_cap:
            time_limit_reached = True
            break
        limit = min(batch_cap, row_cap - changed)
        before = conn.total_changes
        try:
            if set_sql:
                conn.execute(
                    f"UPDATE {table} SET {set_sql} WHERE rowid IN ({select_sql})",
                    (*params, limit),
                )
            else:
                conn.execute(
                    f"DELETE FROM {table} WHERE rowid IN ({select_sql})",
                    (*params, limit),
                )
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            if conn.in_transaction:
                conn.rollback()
            return _interrupted_result(
                result_key=result_key,
                changed=changed,
                dry_run=False,
                started=started,
                reason="global_time_budget_exhausted",
            )
        removed = conn.total_changes - before
        conn.commit()
        changed += removed
        if removed < limit:
            break

    row_limit_reached = changed >= row_cap
    return {
        result_key: changed,
        "limit_reached": row_limit_reached or time_limit_reached,
        "row_limit_reached": row_limit_reached,
        "time_limit_reached": time_limit_reached,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "dry_run": False,
        **backlog_probe(),
    }


def cleanup_raw_archive(
    retention_days: int = 7,
    dry_run: bool = True,
    archive_dir: Path | None = None,
    max_bytes: int = 250 * 1024 * 1024,
) -> dict[str, Any]:
    """Delete expired raw buckets, then only enough oldest buckets to fit."""
    archive_dir = archive_dir or (get_out_dir() / "raw")
    if not archive_dir.exists():
        return {"deleted": 0, "bytes_freed": 0, "dry_run": dry_run}

    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    buckets: list[tuple[datetime, Path, list[Path], int]] = []
    total_bytes = 0
    for source_dir in archive_dir.iterdir():
        if not source_dir.is_dir():
            continue
        for date_dir in source_dir.iterdir():
            if not date_dir.is_dir():
                continue
            dt = _parse_dt_from_dir(date_dir)
            if dt is None:
                continue
            files = [f for f in date_dir.iterdir() if f.is_file()]
            bucket_bytes = sum(f.stat().st_size for f in files)
            total_bytes += bucket_bytes
            buckets.append((dt, date_dir, files, bucket_bytes))

    selected: list[tuple[datetime, Path, list[Path], int]] = []
    selected_paths: set[Path] = set()
    remaining_bytes = total_bytes
    for bucket in sorted(buckets, key=lambda item: (item[0], str(item[1]))):
        if bucket[0] < cutoff:
            selected.append(bucket)
            selected_paths.add(bucket[1])
            remaining_bytes -= bucket[3]
    if remaining_bytes > max_bytes:
        for bucket in sorted(buckets, key=lambda item: (item[0], str(item[1]))):
            if remaining_bytes <= max_bytes:
                break
            if bucket[1] in selected_paths:
                continue
            selected.append(bucket)
            selected_paths.add(bucket[1])
            remaining_bytes -= bucket[3]

    deleted = sum(len(bucket[2]) for bucket in selected)
    bytes_freed = sum(bucket[3] for bucket in selected)
    if not dry_run:
        for _dt, date_dir, files, _bucket_bytes in selected:
            for file_path in files:
                file_path.unlink()
            try:
                date_dir.rmdir()
            except OSError:
                pass

    return {
        "deleted": deleted,
        "bytes_freed": bytes_freed,
        "bytes_before": total_bytes,
        "bytes_after": max(0, total_bytes - bytes_freed),
        "dry_run": dry_run,
    }


def cleanup_job_logs(
    retention_days: int = 30,
    dry_run: bool = True,
    jobs_dir: Path | None = None,
) -> dict[str, Any]:
    """Delete old job log entries from history.jsonl by rewriting the file."""
    jobs_dir = jobs_dir or (get_out_dir() / "jobs")
    history = jobs_dir / "history.jsonl"
    if not history.exists():
        return {"deleted_lines": 0, "dry_run": dry_run}

    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    kept = []
    deleted = 0

    with open(history, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                ts = obj.get("cycle_at", "")
                dt = _parse_iso(ts)
                if dt and dt < cutoff:
                    deleted += 1
                else:
                    kept.append(line)
            except Exception:
                kept.append(line)

    if not dry_run:
        with open(history, "w", encoding="utf-8") as f:
            for line in kept:
                f.write(line + "\n")

    return {"deleted_lines": deleted, "dry_run": dry_run}


def cleanup_snapshots(
    conn,
    retention_days: int = 7,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Bound old history while current-state keeps the latest market truth."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    cutoff_str = cutoff.isoformat().replace("+00:00", "Z")

    result = _bounded_delete(
        conn,
        table="market_snapshots",
        where_sql="""
            t.observed_at < ? AND (
                EXISTS (
                    SELECT 1 FROM market_current_state AS current
                    WHERE current.market_id = t.market_id
                )
                OR EXISTS (
                    SELECT 1 FROM market_snapshots AS newer
                    WHERE newer.market_id = t.market_id
                      AND (
                          newer.observed_at > t.observed_at
                          OR (newer.observed_at = t.observed_at AND newer.snapshot_id > t.snapshot_id)
                      )
                )
            )
        """,
        params=(cutoff_str,),
        order_sql="t.observed_at",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff_str
    return result


def cleanup_hourly_rollups(
    conn,
    retention_days: int = 45,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Delete old hourly rollup rows older than retention_days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    cutoff_str = cutoff.strftime("%Y-%m-%dT%H")

    result = _bounded_delete(
        conn,
        table="hourly_rollup",
        where_sql="t.hour < ?",
        params=(cutoff_str,),
        order_sql="t.hour",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff_str
    return result


def cleanup_daily_rollups(
    conn,
    retention_days: int = 400,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Delete old daily rollup rows older than retention_days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    cutoff_str = cutoff.strftime("%Y-%m-%d")

    result = _bounded_delete(
        conn,
        table="daily_rollup",
        where_sql="t.day < ?",
        params=(cutoff_str,),
        order_sql="t.day",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff_str
    return result


def _table_columns(conn, table: str) -> set[str]:
    if not _table_exists(conn, table):
        return set()
    return {str(row["name"]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _refresh_retention_protected_markets(
    conn,
    *,
    signal_days: int = 7,
    include_event_siblings: bool = True,
) -> int:
    """Build a small temporary set of identities retention must never prune.

    The live market universe does not belong in this table: active/open rows
    are excluded by the cold-market predicate itself. This set captures the
    durable references whose context must survive even after a market closes.
    """
    conn.execute(
        "CREATE TEMP TABLE IF NOT EXISTS retention_protected_market_ids "
        "(market_id TEXT PRIMARY KEY)"
    )
    conn.execute("DELETE FROM retention_protected_market_ids")

    def add(sql: str, params: tuple[Any, ...] = ()) -> None:
        conn.execute(
            "INSERT OR IGNORE INTO retention_protected_market_ids (market_id) " + sql,
            params,
        )

    if _table_exists(conn, "stories"):
        add("SELECT DISTINCT market_id FROM stories WHERE market_id IS NOT NULL")
    if _table_exists(conn, "story_variants"):
        add("SELECT DISTINCT market_id FROM story_variants WHERE market_id IS NOT NULL")
    # movement_evidence is an append-only proof stream archived to MySQL before
    # this pass. It is not read by the live selector, lifecycle, publisher, or
    # QA, so its presence must not pin an otherwise dead market in SQLite.
    if _table_exists(conn, "signal_feedback"):
        add("SELECT DISTINCT market_id FROM signal_feedback WHERE market_id IS NOT NULL")
    if _table_exists(conn, "training_examples"):
        add("SELECT DISTINCT market_id FROM training_examples WHERE market_id IS NOT NULL")
    if _table_exists(conn, "event_thinking_cache"):
        add("SELECT DISTINCT market_id FROM event_thinking_cache WHERE market_id IS NOT NULL")
    if _table_exists(conn, "editorial_cache"):
        add(
            "SELECT DISTINCT market_id FROM editorial_cache "
            "WHERE market_id IS NOT NULL AND source_status = 'approved_edition'"
        )
    if _table_exists(conn, "market_scan_queue"):
        add(
            "SELECT DISTINCT market_id FROM market_scan_queue "
            "WHERE market_id IS NOT NULL AND status IN ('pending', 'running')"
        )
    if _table_exists(conn, "market_window_state"):
        add(
            "SELECT DISTINCT market_id FROM market_window_state "
            "WHERE market_id IS NOT NULL AND is_public_candidate = 1"
        )
    if _table_exists(conn, "signals"):
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(signal_days)))).isoformat().replace("+00:00", "Z")
        add(
            "SELECT DISTINCT market_id FROM signals "
            "WHERE market_id IS NOT NULL AND detected_at >= ?",
            (cutoff,),
        )

    # Social rows refer to signals/stories. Resolve those indirect links before
    # touching a market identity.
    if _table_exists(conn, "social_posts") and _table_exists(conn, "signals"):
        add(
            "SELECT DISTINCT s.market_id FROM signals s "
            "JOIN social_posts p ON p.signal_id = s.signal_id "
            "WHERE s.market_id IS NOT NULL"
        )
    if _table_exists(conn, "social_posts") and _table_exists(conn, "stories"):
        add(
            "SELECT DISTINCT s.market_id FROM stories s "
            "JOIN social_posts p ON p.story_id = s.story_id "
            "WHERE s.market_id IS NOT NULL"
        )

    if include_event_siblings:
        # Identity pruning protects the full event so sibling-market subtitles
        # can still be regenerated. Ledger cleanup removes no market identity,
        # mapping, or current state and does not need this costly expansion.
        if _table_exists(conn, "event_markets"):
            add(
                "SELECT DISTINCT siblings.market_id FROM event_markets siblings "
                "JOIN event_markets protected ON protected.event_id = siblings.event_id "
                "JOIN retention_protected_market_ids ids ON ids.market_id = protected.market_id"
            )
        if _table_exists(conn, "markets"):
            add(
                "SELECT DISTINCT siblings.market_id FROM markets siblings "
                "JOIN markets protected ON protected.event_id = siblings.event_id "
                "JOIN retention_protected_market_ids ids ON ids.market_id = protected.market_id "
                "WHERE siblings.event_id IS NOT NULL"
            )
    return int(conn.execute("SELECT COUNT(*) FROM retention_protected_market_ids").fetchone()[0])


def _unreferenced_signal_clause(conn, alias: str = "t") -> str:
    """Return SQL that preserves every durable use of a signal identifier."""
    references: list[str] = []
    for table, column in (
        ("stories", "signal_id"),
        ("social_posts", "signal_id"),
        ("story_events", "signal_id"),
        ("signal_feedback", "signal_id"),
        ("training_examples", "signal_id"),
        ("story_variants", "signal_id"),
        ("editorial_cache", "source_signal_id"),
    ):
        if _table_exists(conn, table) and column in _table_columns(conn, table):
            references.append(
                f"NOT EXISTS (SELECT 1 FROM {table} ref WHERE ref.{column} = {alias}.signal_id)"
            )
    return " AND ".join(references) if references else "1=1"


def cleanup_market_window_scan_ledger(
    conn,
    retention_days: int = 7,
    success_hours: int | None = None,
    failure_days: int | None = None,
    signal_days: int = 7,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Keep fresh successes through scheduled checks and failures for seven days.

    The production index is `(run_type, checked_at)`. Processing each run type
    separately uses that index and avoids a multi-gigabyte index rebuild on the
    live database. Public/story-linked markets are never selected.
    """
    if not _table_exists(conn, "market_window_scan_ledger"):
        return {"deleted_rows": 0, "status": "table_missing", "dry_run": dry_run}
    success_hours = int(success_hours if success_hours is not None else retention_days * 24)
    failure_days = int(failure_days if failure_days is not None else retention_days)
    observed_now = datetime.now(timezone.utc)
    success_cutoff = (observed_now - timedelta(hours=max(1, success_hours))).isoformat().replace("+00:00", "Z")
    failure_cutoff = (observed_now - timedelta(days=max(1, failure_days))).isoformat().replace("+00:00", "Z")
    scheduled_cutoff = observed_now.isoformat().replace("+00:00", "Z")
    protected_count = _refresh_retention_protected_markets(
        conn,
        signal_days=signal_days,
        include_event_siblings=False,
    )
    run_types = [
        str(row[0] or "lifecycle")
        for row in conn.execute("SELECT DISTINCT COALESCE(run_type, 'lifecycle') FROM market_window_scan_ledger").fetchall()
    ]
    remaining_rows = max(1, int(limits.get("max_rows", 100_000)))
    totals = {"deleted_rows": 0, "limit_reached": False, "backlog_remaining": False, "oldest_remaining": None}
    per_run_type: dict[str, dict[str, Any]] = {}
    for run_type in run_types:
        if remaining_rows <= 0:
            totals["limit_reached"] = True
            break
        local_limits = {**limits, "max_rows": remaining_rows}
        result = _bounded_delete(
            conn,
            table="market_window_scan_ledger",
            where_sql="""
                t.run_type = ?
                AND (
                    (
                        COALESCE(t.result_status, '') IN ('checked', 'skipped', 'ok')
                        AND t.checked_at < ?
                        AND (t.next_check_at IS NULL OR t.next_check_at < ?)
                    )
                    OR (COALESCE(t.result_status, '') NOT IN ('checked', 'skipped', 'ok') AND t.checked_at < ?)
                )
                AND NOT EXISTS (
                    SELECT 1 FROM retention_protected_market_ids ids WHERE ids.market_id = t.market_id
                )
            """,
            params=(run_type, success_cutoff, scheduled_cutoff, failure_cutoff),
            order_sql="t.checked_at",
            dry_run=dry_run,
            **local_limits,
        )
        per_run_type[run_type] = result
        changed = int(result.get("deleted_rows") or 0)
        totals["deleted_rows"] += changed
        remaining_rows -= changed
        totals["limit_reached"] = totals["limit_reached"] or bool(result.get("limit_reached"))
        totals["backlog_remaining"] = totals["backlog_remaining"] or bool(result.get("backlog_remaining"))
        oldest = result.get("oldest_remaining")
        if oldest and (totals["oldest_remaining"] is None or oldest < totals["oldest_remaining"]):
            totals["oldest_remaining"] = oldest
        if result.get("reason") == "global_time_budget_exhausted":
            break
    return {
        **totals,
        "dry_run": dry_run,
        "success_cutoff": success_cutoff,
        "failure_cutoff": failure_cutoff,
        "protected_market_count": protected_count,
        "run_types": per_run_type,
    }


def cleanup_completed_scan_queue(
    conn,
    retention_days: int = 3,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Drop terminal queue history without ever deleting pending/running work."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="market_scan_queue",
        where_sql="t.status IN ('done', 'dead') AND COALESCE(t.finished_at, t.created_at) < ?",
        params=(cutoff,),
        order_sql="COALESCE(t.finished_at, t.created_at)",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def cleanup_movement_evidence(
    conn,
    retention_days: int = 7,
    raw_json_hours: int = 24,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Bound archived proof rows while preserving recent failure diagnosis.

    MySQL receives every scalar evidence field before SQLite pruning is
    allowed. The large raw packet is useful only for short-term diagnosis, so
    it is compacted first; complete hot-store rows remain for seven days.
    """
    observed_now = datetime.now(timezone.utc)
    delete_cutoff = (
        observed_now - timedelta(days=max(1, int(retention_days)))
    ).isoformat().replace("+00:00", "Z")
    compact_cutoff = (
        observed_now - timedelta(hours=max(1, int(raw_json_hours)))
    ).isoformat().replace("+00:00", "Z")
    row_cap = max(1, int(limits.get("max_rows", 100_000)))
    compact_cap = max(1, row_cap // 2)
    delete_result = _bounded_delete(
        conn,
        table="movement_evidence",
        where_sql="t.checked_at < ?",
        params=(delete_cutoff,),
        order_sql="t.checked_at",
        dry_run=dry_run,
        **{**limits, "max_rows": row_cap - compact_cap},
    )
    stop = _stop_reason(limits.get("deadline_monotonic"), limits.get("should_stop"))
    if stop:
        compact_result = {
            "compacted_rows": 0,
            "status": "deferred",
            "reason": stop,
            "backlog_remaining": True,
            "dry_run": dry_run,
        }
    else:
        compact_result = _bounded_delete(
            conn,
            table="movement_evidence",
            where_sql="t.checked_at < ? AND COALESCE(t.raw_json, '') <> ''",
            params=(compact_cutoff,),
            order_sql="t.checked_at",
            dry_run=dry_run,
            set_sql="raw_json = NULL",
            result_key="compacted_rows",
            **{**limits, "max_rows": compact_cap},
        )
    return {
        "deleted_rows": int(delete_result.get("deleted_rows") or 0),
        "compacted_rows": int(compact_result.get("compacted_rows") or 0),
        "delete_cutoff": delete_cutoff,
        "compact_cutoff": compact_cutoff,
        "delete": delete_result,
        "compact": compact_result,
        "limit_reached": bool(
            delete_result.get("limit_reached") or compact_result.get("limit_reached")
        ),
        "backlog_remaining": bool(
            delete_result.get("backlog_remaining") or compact_result.get("backlog_remaining")
        ),
        "dry_run": dry_run,
    }


def cleanup_market_tombstones(
    conn,
    retention_days: int = 30,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Keep a bounded operator audit trail without rebuilding a shadow DB."""
    cutoff = (
        datetime.now(timezone.utc) - timedelta(days=max(1, int(retention_days)))
    ).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="market_tombstones",
        where_sql="t.tombstoned_at < ?",
        params=(cutoff,),
        order_sql="t.tombstoned_at",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def cleanup_inactive_signals(
    conn,
    retention_days: int = 30,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Delete old unreferenced signals after references have been protected."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="signals",
        where_sql=(
            """
            t.detected_at < ?
            AND """ + _unreferenced_signal_clause(conn)
        ),
        params=(cutoff,),
        order_sql="t.detected_at",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def compact_signal_decision_json(
    conn,
    retention_hours: int = 48,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Discard verbose candidate reasoning once it is no longer actionable."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, retention_hours))).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="signals",
        where_sql="""
            t.status = 'candidate'
            AND t.detected_at < ?
            AND COALESCE(t.decision_json, '') <> ''
            AND """ + _unreferenced_signal_clause(conn),
        params=(cutoff,),
        order_sql="t.detected_at",
        dry_run=dry_run,
        set_sql="decision_json = NULL",
        result_key="compacted_rows",
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def cleanup_cold_markets(
    conn,
    retention_days: int = 30,
    signal_days: int = 7,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Tombstone conclusively closed, unreferenced market identities safely.

    This is deliberately more restrictive than ordinary historical cleanup.
    It only operates on a market closed/archived/resolved for the full grace
    period, creates a compact tombstone first, and then deletes child rows in
    foreign-key-safe order. Active markets are excluded by the predicate, and
    public/story, social, training, queue, cache, evidence, and sibling-market
    references are protected by the temporary set built above.
    """
    if not _table_exists(conn, "markets") or not _table_exists(conn, "market_tombstones"):
        return {"deleted_rows": 0, "status": "table_missing", "dry_run": dry_run}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(retention_days)))).isoformat().replace("+00:00", "Z")
    protected_count = _refresh_retention_protected_markets(conn, signal_days=signal_days)
    row_cap = max(1, int(limits.get("max_rows", 100_000)))
    batch_cap = max(1, min(int(limits.get("batch_rows", 5_000)), row_cap))
    time_cap = max(0.1, float(limits.get("max_seconds", 8.0)))
    deadline = limits.get("deadline_monotonic")
    should_stop = limits.get("should_stop")
    if deadline is not None:
        time_cap = max(0.0, min(time_cap, float(deadline) - time.monotonic()))
    initial_stop = _stop_reason(deadline, should_stop)
    if time_cap <= 0 or initial_stop:
        return {
            "deleted_rows": 0,
            "status": "skipped",
            "reason": initial_stop or "global_time_budget_exhausted",
            "dry_run": dry_run,
        }

    where_sql = """
        t.last_seen_at < ?
        AND (
            COALESCE(t.active, 1) = 0
            OR COALESCE(t.closed, 0) != 0
            OR COALESCE(t.archived, 0) != 0
            OR lower(COALESCE(t.status, '')) IN ('closed', 'resolved', 'settled', 'inactive', 'archived')
        )
        AND NOT EXISTS (
            SELECT 1 FROM retention_protected_market_ids ids WHERE ids.market_id = t.market_id
        )
        AND NOT EXISTS (
            SELECT 1 FROM market_scan_queue queue
            WHERE queue.market_id = t.market_id AND queue.status IN ('pending', 'running')
        )
    """
    select_sql = (
        "SELECT t.market_id FROM markets t WHERE " + where_sql + " "
        "ORDER BY t.last_seen_at, t.market_id LIMIT ?"
    )

    def backlog() -> tuple[bool, str | None]:
        if _stop_reason(deadline, should_stop):
            return True, None
        try:
            row = conn.execute(
                "SELECT t.last_seen_at FROM markets t WHERE " + where_sql + " "
                "ORDER BY t.last_seen_at, t.market_id LIMIT 1",
                (cutoff,),
            ).fetchone()
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            return True, None
        return row is not None, str(row[0]) if row else None

    if dry_run:
        try:
            candidate_count = int(conn.execute(
                "SELECT COUNT(*) FROM (" + select_sql + ")",
                (cutoff, row_cap + 1),
            ).fetchone()[0])
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            return _interrupted_result(
                result_key="deleted_rows",
                changed=0,
                dry_run=True,
                started=time.monotonic(),
                reason=_stop_reason(deadline, should_stop) or "global_time_budget_exhausted",
            )
        has_backlog, oldest = backlog()
        return {
            "deleted_rows": min(candidate_count, row_cap),
            "tombstoned_rows": min(candidate_count, row_cap),
            "limit_reached": candidate_count > row_cap,
            "backlog_remaining": has_backlog,
            "oldest_remaining": oldest,
            "dry_run": True,
            "cutoff": cutoff,
            "protected_market_count": protected_count,
        }

    started = time.monotonic()
    deleted = 0
    child_rows: dict[str, int] = {}
    time_limit_reached = False
    deferred_reason: str | None = None
    while deleted < row_cap:
        deferred_reason = _stop_reason(deadline, should_stop)
        if deferred_reason:
            break
        if time.monotonic() - started >= time_cap:
            time_limit_reached = True
            break
        try:
            market_ids = [
                str(row[0])
                for row in conn.execute(select_sql, (cutoff, min(batch_cap, row_cap - deleted))).fetchall()
            ]
        except sqlite3.OperationalError as exc:
            if "interrupted" not in str(exc).lower():
                raise
            deferred_reason = "global_time_budget_exhausted"
            if conn.in_transaction:
                conn.rollback()
            break
        if not market_ids:
            break
        placeholders = ",".join("?" for _ in market_ids)
        tombstoned_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            conn.execute("SAVEPOINT cold_market_batch")
            conn.execute(
                """
                INSERT INTO market_tombstones (
                    market_id, source, source_market_id, event_id, final_status,
                    market_end_date, first_seen_at, last_seen_at, tombstoned_at, reason
                )
                SELECT market_id, source, source_market_id, event_id, status,
                       market_end_date, first_seen_at, last_seen_at, ?,
                       'closed_or_expired_retention'
                FROM markets WHERE market_id IN (""" + placeholders + ") "
                "ON CONFLICT(market_id) DO UPDATE SET "
                "final_status=excluded.final_status, market_end_date=excluded.market_end_date, "
                "last_seen_at=excluded.last_seen_at, tombstoned_at=excluded.tombstoned_at, reason=excluded.reason",
                (tombstoned_at, *market_ids),
            )
            # Keep any table that can still be a durable public reference out
            # of this list. Every child here is a recalculable hot cache/history.
            for table, where in (
                ("market_window_scan_ledger", "market_id IN ({})"),
                ("market_window_state", "market_id IN ({})"),
                ("market_window_state_pre_6h", "market_id IN ({})"),
                ("price_candles", "market_id IN ({})"),
                ("market_snapshots", "market_id IN ({})"),
                ("market_current_state", "market_id IN ({})"),
                ("market_scan_state", "market_id IN ({})"),
                ("market_tokens", "market_id IN ({})"),
                ("event_markets", "market_id IN ({})"),
                ("hourly_rollup", "market_id IN ({})"),
                ("daily_rollup", "market_id IN ({})"),
                ("market_scan_queue", "market_id IN ({}) AND status IN ('done', 'dead', 'failed')"),
            ):
                if not _table_exists(conn, table):
                    continue
                before = conn.total_changes
                conn.execute(f"DELETE FROM {table} WHERE " + where.format(placeholders), market_ids)
                child_rows[table] = child_rows.get(table, 0) + (conn.total_changes - before)
            # Old unreferenced signal rows are a cache/diagnostic, not public
            # history. Recent and referenced signals are in the protected set.
            if _table_exists(conn, "signals"):
                before = conn.total_changes
                conn.execute(
                    "DELETE FROM signals WHERE market_id IN (" + placeholders + ") "
                    "AND " + _unreferenced_signal_clause(conn, alias="signals"),
                    market_ids,
                )
                child_rows["signals"] = child_rows.get("signals", 0) + (conn.total_changes - before)
            before = conn.total_changes
            conn.execute("DELETE FROM markets WHERE market_id IN (" + placeholders + ")", market_ids)
            removed = conn.total_changes - before
            conn.execute("RELEASE SAVEPOINT cold_market_batch")
            conn.commit()
        except sqlite3.OperationalError as exc:
            # Once the deadline callback starts interrupting statements it
            # would also interrupt SAVEPOINT cleanup. Disable it before the
            # rollback; this pass exits immediately afterward.
            conn.set_progress_handler(None, 0)
            conn.execute("ROLLBACK TO SAVEPOINT cold_market_batch")
            conn.execute("RELEASE SAVEPOINT cold_market_batch")
            if "interrupted" not in str(exc).lower():
                raise
            deferred_reason = "global_time_budget_exhausted"
            break
        except Exception:
            conn.execute("ROLLBACK TO SAVEPOINT cold_market_batch")
            conn.execute("RELEASE SAVEPOINT cold_market_batch")
            raise
        deleted += removed
        if removed < len(market_ids):
            break
    has_backlog, oldest = backlog()
    return {
        "deleted_rows": deleted,
        "status": "deferred" if deferred_reason else "completed",
        "reason": deferred_reason,
        "tombstoned_rows": deleted,
        "child_rows_deleted": child_rows,
        "limit_reached": deleted >= row_cap or time_limit_reached or bool(deferred_reason),
        "backlog_remaining": has_backlog,
        "oldest_remaining": oldest,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "dry_run": False,
        "cutoff": cutoff,
        "protected_market_count": protected_count,
    }


def cleanup_event_thinking_cache(
    conn,
    retention_days: int = 30,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Drop stale compact event memory after both sighting and publication age out."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="event_thinking_cache",
        where_sql="t.last_seen_at < ? AND COALESCE(t.last_published_at, '') < ?",
        params=(cutoff, cutoff),
        order_sql="t.last_seen_at",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def cleanup_prediction_logs(
    conn,
    retention_days: int = 45,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Bound verbose legacy decision traces; durable public stories remain."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="prediction_logs",
        where_sql="t.ts < ?",
        params=(cutoff,),
        order_sql="t.ts",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def cleanup_feature_store(
    conn,
    retention_days: int = 45,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Remove obsolete materialized legacy features when extraction is disabled."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="feature_store",
        where_sql="t.ts < ?",
        params=(cutoff,),
        order_sql="t.ts",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def cleanup_ai_decision_log(
    conn,
    retention_days: int = 45,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Bound per-call AI diagnostics without touching accepted story output."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="ai_decision_log",
        where_sql="t.created_at < ?",
        params=(cutoff,),
        order_sql="t.created_at",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def cleanup_rejected_editorial_cache(
    conn,
    retention_days: int = 14,
    dry_run: bool = True,
    **limits: Any,
) -> dict[str, Any]:
    """Remove only old rejected-cycle copy; approved reusable copy is durable."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat().replace("+00:00", "Z")
    result = _bounded_delete(
        conn,
        table="editorial_cache",
        where_sql="t.source_status = 'rejected_cycle_recovery_candidate' AND t.created_at < ?",
        params=(cutoff,),
        order_sql="t.created_at",
        dry_run=dry_run,
        **limits,
    )
    result["cutoff"] = cutoff
    return result


def classify_market_storage(conn, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Report bounded storage classes without deleting canonical identities.

    HOT/WATCH/COLD/EXPIRED are operational labels. Identity rows, event links,
    active story context, and current state are never removed by this pass.
    Historical payload tables remain governed by the archive-aware cleanup
    tasks below.
    """
    config = config or {}
    now = datetime.now(timezone.utc)
    watch_cutoff = (now - timedelta(hours=float(config.get("storage_watch_hours", 72)))).isoformat().replace("+00:00", "Z")
    total = int(conn.execute("SELECT COUNT(*) FROM markets").fetchone()[0])
    hot = int(conn.execute(
        "SELECT COUNT(DISTINCT s.market_id) FROM stories s "
        "JOIN markets m ON m.market_id=s.market_id "
        "WHERE s.status IN ('published','published_active','published_developing','published_cooling','published_emerging','published_reframed') "
        "AND COALESCE(m.active,1)!=0 AND COALESCE(m.closed,0)=0 "
        "AND COALESCE(m.archived,0)=0 "
        "AND lower(COALESCE(m.status,'active')) NOT IN ('closed','resolved','settled','inactive','archived')"
    ).fetchone()[0]) if _table_exists(conn, "stories") else 0
    active_recent = int(conn.execute(
        "SELECT COUNT(*) FROM markets m JOIN market_current_state c ON c.market_id=m.market_id "
        "WHERE COALESCE(m.active,1)!=0 AND COALESCE(m.closed,0)=0 "
        "AND COALESCE(m.archived,0)=0 AND c.observed_at>=?",
        (watch_cutoff,),
    ).fetchone()[0]) if _table_exists(conn, "market_current_state") else 0
    expired = int(conn.execute(
        "SELECT COUNT(*) FROM markets WHERE COALESCE(active,1)=0 OR COALESCE(closed,0)!=0 "
        "OR COALESCE(archived,0)!=0 OR lower(COALESCE(status,'')) IN ('closed','resolved','settled','inactive','archived')"
    ).fetchone()[0])
    watch = max(0, active_recent - min(hot, active_recent))
    cold = max(0, total - hot - watch - expired)
    db_path = Path(get_db_path(config))
    db_bytes = db_path.stat().st_size if db_path.exists() else 0
    wal_path = Path(str(db_path) + "-wal")
    wal_bytes = wal_path.stat().st_size if wal_path.exists() else 0
    budget_bytes = int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024))
    used = db_bytes + wal_bytes
    return {
        "schema_version": 1,
        "classified_at": now.isoformat().replace("+00:00", "Z"),
        "classes": {"HOT": hot, "WATCH": watch, "COLD": cold, "EXPIRED": expired},
        "total_markets": total,
        "identity_rows_deleted": 0,
        "policy": "classify_and_shed_history_only",
        "db_bytes": db_bytes,
        "wal_bytes": wal_bytes,
        "storage_budget_bytes": budget_bytes,
        "storage_budget_ratio": round(used / budget_bytes, 4) if budget_bytes else None,
        "storage_budget_status": "warn" if budget_bytes and used >= budget_bytes * 0.85 else "ok",
    }


def _has_backlog(result: dict[str, Any] | None) -> bool:
    row = result or {}
    return bool(row.get("backlog_remaining") or row.get("limit_reached"))


def run_retention(config: dict[str, Any] | None = None, dry_run: bool = True) -> dict[str, Any]:
    """Archive first, then perform two bounded hot-store maintenance tasks.

    SQLite is the live operational store, not the long-term archive. Every pass
    services snapshot growth plus one rotating backlog, and every SQL statement
    shares the deadline established before preflight work begins.
    """
    config = config or load_config()
    results: dict[str, Any] = {}
    started = time.monotonic()
    budget_seconds = _retention_time_budget_seconds(config)
    headroom_provider = config.get("_retention_seconds_until_cycle")
    cycle_guard_seconds = max(0.0, float(config.get("retention_min_cycle_headroom_seconds", 90)))
    cycle_headroom = None
    if callable(headroom_provider):
        try:
            cycle_headroom = max(0.0, float(headroom_provider()))
            budget_seconds = min(budget_seconds, max(0.0, cycle_headroom - cycle_guard_seconds))
        except (OSError, TypeError, ValueError):
            cycle_headroom = None
    deadline = started + budget_seconds
    should_stop = config.get("_retention_should_stop")
    if not callable(should_stop):
        should_stop = None
    limits = {
        "max_rows": int(config.get("retention_max_rows_per_table", 10_000)),
        "batch_rows": int(config.get("retention_batch_rows", 1_000)),
        "max_seconds": float(config.get("retention_max_seconds_per_table", 12.0)),
        "deadline_monotonic": deadline,
        "should_stop": should_stop,
    }
    results["retention_window"] = {
        "budget_seconds": round(budget_seconds, 3),
        "cycle_headroom_seconds": round(cycle_headroom, 3) if cycle_headroom is not None else None,
        "cycle_guard_seconds": cycle_guard_seconds,
    }
    initial_stop = _stop_reason(deadline, should_stop)
    if budget_seconds <= 0 or initial_stop:
        results["sqlite_prune"] = {
            "status": "skipped",
            "reason": initial_stop or "insufficient_cycle_headroom",
        }
        results["storage_metrics"] = _sqlite_storage_metrics(
            get_db_path(config),
            storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
        )
        return results

    results["raw_archive"] = cleanup_raw_archive(
        retention_days=config.get("retention_days_raw", 7),
        dry_run=dry_run,
        max_bytes=int(config.get("retention_raw_max_bytes", 250 * 1024 * 1024)),
    )
    results["job_logs"] = cleanup_job_logs(
        retention_days=config.get("retention_days_jobs", 30),
        dry_run=dry_run,
    )
    conn = connect(get_db_path(config))
    try:
        if not dry_run:
            conn.set_progress_handler(
                lambda: 1 if _stop_reason(deadline, should_stop) else 0,
                max(100, int(config.get("retention_sql_progress_ops", 2_000))),
            )
        if config.get("retention_apply_schema", False):
            execute_schema(conn)
        results["schema"] = {
            "status": "checked_by_deployment" if not config.get("retention_apply_schema", False) else "applied",
        }
        if _stop_reason(deadline, should_stop):
            results["sqlite_prune"] = {
                "status": "skipped",
                "reason": _stop_reason(deadline, should_stop) or "global_time_budget_exhausted",
            }
            results["storage_metrics"] = _sqlite_storage_metrics(
                get_db_path(config),
                storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
            )
            return results

        archive = sync_sqlite_archive_until_caught_up(
            conn,
            max_batches=int(config.get("retention_archive_max_batches", 1)),
        )
        results["mysql_archive"] = archive
        stop_after_archive = _stop_reason(deadline, should_stop)
        if stop_after_archive:
            results["sqlite_prune"] = {"status": "skipped", "reason": stop_after_archive}
            results["storage_metrics"] = _sqlite_storage_metrics(
                get_db_path(config),
                storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
            )
            return results
        if config.get("retention_require_mysql_archive", True) and not archive.get("enabled"):
            results["sqlite_prune"] = {
                "status": "skipped",
                "reason": "managed_mysql_archive_disabled",
            }
            results["storage_metrics"] = _sqlite_storage_metrics(
                get_db_path(config),
                storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
            )
            return results
        if archive.get("enabled") and (
            archive.get("status") != "ok" or archive.get("caught_up") is not True
        ):
            reason = (
                "managed_mysql_archive_unreachable"
                if archive.get("status") != "ok"
                else "managed_mysql_archive_behind"
            )
            results["sqlite_prune"] = {"status": "skipped", "reason": reason}
            results["storage_metrics"] = _sqlite_storage_metrics(
                get_db_path(config),
                storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
            )
            return results

        # Full million-row classification is diagnostic work, not a prerequisite
        # for a delete batch. Keeping it out of the idle pass is what makes the
        # 45-second contract real on the 2 GB VPS.
        results["storage_classification"] = {
            "status": "deferred",
            "reason": "separate_daily_storage_audit",
        }

        snapshot_args = {
            "retention_days": int(config.get("retention_days_snapshots", 1)),
        }
        snapshots = cleanup_snapshots(conn, dry_run=dry_run, **{**limits, **snapshot_args})
        results["snapshots"] = snapshots

        tasks: list[tuple[str, Callable[..., dict[str, Any]], dict[str, Any]]] = []
        if config.get("retention_cold_market_prune_enabled", True):
            tasks.append((
                "cold_markets",
                cleanup_cold_markets,
                {
                    "retention_days": int(config.get("retention_cold_market_grace_days", 2)),
                    "signal_days": int(config.get("retention_days_signals", 7)),
                    "max_rows": min(
                        int(limits["max_rows"]),
                        int(config.get("retention_cold_market_batch_rows", 2_000)),
                    ),
                },
            ))
        tasks.extend([
            (
                "scan_ledger",
                cleanup_market_window_scan_ledger,
                {
                    "retention_days": int(config.get("retention_days_scan_ledger", 4)),
                    "success_hours": int(config.get("retention_ledger_success_hours", 96)),
                    "failure_days": int(config.get("retention_ledger_failure_days", 7)),
                    "signal_days": int(config.get("retention_days_signals", 7)),
                },
            ),
            (
                "movement_evidence",
                cleanup_movement_evidence,
                {
                    "retention_days": int(config.get("retention_days_movement_evidence", 7)),
                    "raw_json_hours": int(config.get("retention_movement_raw_json_hours", 24)),
                },
            ),
            (
                "signal_decision_compaction",
                compact_signal_decision_json,
                {"retention_hours": int(config.get("retention_signal_decision_compact_hours", 24))},
            ),
            (
                "inactive_signals",
                cleanup_inactive_signals,
                {"retention_days": int(config.get("retention_days_signals", 7))},
            ),
            ("hourly_rollups", cleanup_hourly_rollups, {"retention_days": int(config.get("retention_days_hourly", 45))}),
            ("daily_rollups", cleanup_daily_rollups, {"retention_days": int(config.get("retention_days_daily", 400))}),
            ("scan_queue", cleanup_completed_scan_queue, {"retention_days": int(config.get("retention_days_scan_queue", 3))}),
            ("event_thinking_cache", cleanup_event_thinking_cache, {"retention_days": int(config.get("retention_days_event_thinking", 14))}),
            ("prediction_logs", cleanup_prediction_logs, {"retention_days": int(config.get("retention_days_prediction_logs", 14))}),
            ("feature_store", cleanup_feature_store, {"retention_days": int(config.get("retention_days_feature_store", 14))}),
            ("ai_decision_log", cleanup_ai_decision_log, {"retention_days": int(config.get("retention_days_ai_decisions", 14))}),
            ("rejected_editorial_cache", cleanup_rejected_editorial_cache, {"retention_days": int(config.get("retention_days_rejected_editorial_cache", 7))}),
            ("market_tombstones", cleanup_market_tombstones, {"retention_days": int(config.get("retention_days_market_tombstones", 30))}),
        ])
        rotation = int(config.get("_retention_rotation_index", 0)) % len(tasks)
        known_before = {
            str(key) for key in (config.get("_retention_known_backlog") or []) if key
        }
        priority_turn = bool(config.get("_retention_priority_turn", False))
        cold_is_known = "cold_markets" in known_before and tasks[0][0] == "cold_markets"
        selected_index = 0 if priority_turn and cold_is_known else rotation
        selected_key, selected_cleanup, selected_args = tasks[selected_index]
        selected_result: dict[str, Any]
        reason = _stop_reason(deadline, should_stop)
        if reason:
            selected_result = {
                "status": "skipped",
                "reason": reason,
                "backlog_remaining": True,
                "dry_run": dry_run,
            }
        else:
            try:
                selected_result = selected_cleanup(
                    conn,
                    dry_run=dry_run,
                    **{**limits, **selected_args},
                )
            except sqlite3.OperationalError as exc:
                if "interrupted" not in str(exc).lower():
                    raise
                selected_result = {
                    "status": "deferred",
                    "reason": _stop_reason(deadline, should_stop) or "global_time_budget_exhausted",
                    "backlog_remaining": True,
                    "limit_reached": True,
                    "dry_run": dry_run,
                }
        results[selected_key] = selected_result
        snapshot_backlog = _has_backlog(snapshots)
        selected_backlog = _has_backlog(selected_result)
        # Never let a large cold-market backlog starve the other maintenance
        # families. Remember known backlogs in the state file and advance one
        # slot every pass; the two-minute retry drains all families fairly.
        next_rotation = rotation
        if selected_index == rotation:
            next_rotation = (rotation + 1) % len(tasks)
        elif rotation == 0:
            # A priority cold pass also satisfies slot zero in the regular
            # rotation; avoid running the same expensive protection query twice.
            next_rotation = 1 % len(tasks)
        backlog_tasks = set(known_before)
        if snapshot_backlog:
            backlog_tasks.add("snapshots")
        else:
            backlog_tasks.discard("snapshots")
        if selected_backlog:
            backlog_tasks.add(selected_key)
        else:
            backlog_tasks.discard(selected_key)
        next_priority_turn = bool(
            "cold_markets" in backlog_tasks and selected_key != "cold_markets"
        )
        results["retention_control"] = {
            "rotation_index": rotation,
            "selected_task": selected_key,
            "selected_task_index": selected_index,
            "next_rotation_index": next_rotation,
            "next_priority_turn": next_priority_turn,
            "attempted_tasks": 2,
            "task_count": len(tasks),
            "priority_task_count": 1,
            "maintenance_backlog": bool(backlog_tasks),
            "backlog_tasks": sorted(backlog_tasks),
        }
        # Protection sets live in TEMP tables but still open a transaction.
        # Close that transaction before asking SQLite to checkpoint its WAL.
        if conn.in_transaction:
            conn.commit()
        if not dry_run and not _stop_reason(deadline, should_stop):
            try:
                row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE);").fetchone()
                busy = row[0] if row else 1
                results["wal_checkpoint"] = {
                    "status": "ok" if busy == 0 else "busy",
                    "checkpoint_result": tuple(row) if row else (),
                }
                freelist = conn.execute("PRAGMA freelist_count").fetchone()[0]
                if freelist > 500:
                    results["vacuum"] = {
                        "status": "deferred",
                        "reason": "offline_rebuild_required",
                        "freelist_pages": freelist,
                    }
            except sqlite3.OperationalError as exc:
                if "interrupted" not in str(exc).lower():
                    raise
                results["wal_checkpoint"] = {
                    "status": "deferred",
                    "reason": "global_time_budget_exhausted",
                }
        results["storage_metrics"] = _sqlite_storage_metrics(
            get_db_path(config),
            storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
        )
    finally:
        if not dry_run:
            conn.set_progress_handler(None, 0)
        conn.close()
    return results


def _write_retention_state(state_path: Path, payload: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_path.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, indent=2))
        handle.flush()
        os.fsync(handle.fileno())
    tmp_path.replace(state_path)


def _last_success_age_hours(
    completed_at: datetime | None,
    *,
    now: datetime | None = None,
) -> float | None:
    if completed_at is None:
        return None
    observed_at = now or datetime.now(timezone.utc)
    return round(max(0.0, (observed_at - completed_at).total_seconds()) / 3600, 3)


def _state_has_maintenance_backlog(state: dict[str, Any]) -> bool:
    if state.get("maintenance_backlog") is not None:
        return bool(state.get("maintenance_backlog"))
    results = state.get("results") if isinstance(state.get("results"), dict) else {}
    control = results.get("retention_control") if isinstance(results.get("retention_control"), dict) else {}
    if control.get("maintenance_backlog"):
        return True
    for key in ("snapshots", "scan_ledger", "cold_markets", "signal_decision_compaction"):
        value = results.get(key)
        if isinstance(value, dict) and _has_backlog(value):
            return True
    # Migrate the pre-incremental state without another million-row count.
    classification = results.get("storage_classification")
    classes = classification.get("classes") if isinstance(classification, dict) else {}
    return int((classes or {}).get("EXPIRED") or 0) > 0


def run_retention_if_due(config: dict[str, Any] | None = None, dry_run: bool = False) -> dict[str, Any]:
    """Run hourly maintenance or a short backlog retry during an idle window.

    The data cycle remains cheap every hour while a small state file makes the
    more expensive retention scan predictable on a Lightsail-sized instance.
    """
    config = config or load_config()
    if not config.get("retention_enabled", True):
        return {
            "status": "disabled",
            "storage_metrics": _sqlite_storage_metrics(
                get_db_path(config),
                storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
            ),
        }
    interval_hours = max(1, int(config.get("retention_interval_hours", 24)))
    configured_state_path = config.get("retention_state_path")
    state_path = (
        Path(str(configured_state_path))
        if configured_state_path
        else get_out_dir(config) / "operator" / "retention_state.json"
    )
    previous = None
    state: dict[str, Any] = {}
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        previous = _parse_iso(state.get("completed_at")) if isinstance(state, dict) else None
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        pass
    if not isinstance(state, dict):
        state = {}
    now = datetime.now(timezone.utc)
    backlog_pending = _state_has_maintenance_backlog(state)
    backlog_due_at = _parse_iso(state.get("next_backlog_due_at"))
    backlog_due = backlog_pending and (backlog_due_at is None or now >= backlog_due_at)
    if previous and now - previous < timedelta(hours=interval_hours) and not backlog_due:
        last_success_age = _last_success_age_hours(previous, now=now)
        # Keep the operator state useful between full cleanup passes. This does
        # not advance completed_at or the rotation and therefore cannot postpone
        # retention; it only refreshes the age observed by cycle telemetry.
        if not dry_run:
            state = {
                **state,
                "last_success_age_hours": last_success_age,
                "last_success_age_observed_at": now.isoformat(),
            }
            _write_retention_state(state_path, state)
        regular_due_at = previous + timedelta(hours=interval_hours)
        next_due_at = min(
            value for value in (regular_due_at, backlog_due_at) if value is not None
        )
        return {
            "status": "skipped",
            "next_due_at": next_due_at.isoformat(),
            "maintenance_backlog": backlog_pending,
            "consecutive_deferrals": int(state.get("consecutive_deferrals") or 0),
            "total_deferrals": int(state.get("total_deferrals") or 0),
            "last_success_age_hours": last_success_age,
            "last_success_age_observed_at": now.isoformat(),
            "storage_metrics": _sqlite_storage_metrics(
                get_db_path(config),
                storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
            ),
        }

    run_config = dict(config)
    rotation = int(state.get("next_rotation_index") or 0)
    if backlog_pending and not state.get("maintenance_backlog"):
        # Old state contains the expired-market classification but no task
        # cursor. Start the new rotation at cold-market cleanup exactly once.
        rotation = 0
    run_config["_retention_rotation_index"] = rotation
    known_backlog = list(state.get("backlog_tasks") or [])
    if backlog_pending and not state.get("maintenance_backlog"):
        known_backlog.append("cold_markets")
    run_config["_retention_known_backlog"] = sorted({str(key) for key in known_backlog if key})
    run_config["_retention_priority_turn"] = bool(state.get("next_priority_turn", False))
    results = run_retention(run_config, dry_run=dry_run)
    archive = results.get("mysql_archive") or {}
    sqlite_prune = results.get("sqlite_prune") or {}
    if sqlite_prune.get("status") == "skipped":
        deferred_at = datetime.now(timezone.utc)
        previous_count = int(state.get("consecutive_deferrals") or 0)
        completed_at = _parse_iso(state.get("completed_at"))
        first_deferred_at = (
            state.get("first_deferred_at")
            if previous_count > 0 and state.get("first_deferred_at")
            else deferred_at.isoformat()
        )
        reason = sqlite_prune.get("reason") or "managed_mysql_archive_unavailable_or_behind"
        deferred_state = {
            **state,
            "consecutive_deferrals": previous_count + 1,
            "total_deferrals": int(state.get("total_deferrals") or 0) + 1,
            "first_deferred_at": first_deferred_at,
            "last_deferred_at": deferred_at.isoformat(),
            "last_deferred_reason": reason,
            "last_success_age_hours": _last_success_age_hours(
                completed_at,
                now=deferred_at,
            ),
            "last_success_age_observed_at": deferred_at.isoformat(),
            "maintenance_backlog": backlog_pending,
            "backlog_tasks": list(state.get("backlog_tasks") or []),
        }
        if not dry_run:
            _write_retention_state(state_path, deferred_state)
        return {
            "status": "deferred",
            "reason": reason,
            "consecutive_deferrals": deferred_state["consecutive_deferrals"],
            "total_deferrals": deferred_state["total_deferrals"],
            "first_deferred_at": first_deferred_at,
            "last_success_age_hours": deferred_state["last_success_age_hours"],
            "last_success_age_observed_at": deferred_state["last_success_age_observed_at"],
            "maintenance_backlog": deferred_state["maintenance_backlog"],
            "storage_metrics": results.get("storage_metrics"),
            "results": results,
        }
    if not dry_run:
        completed_at = datetime.now(timezone.utc)
        control = results.get("retention_control") or {}
        maintenance_backlog = bool(control.get("maintenance_backlog"))
        retry_seconds = max(60, int(config.get("retention_backlog_retry_seconds", 120)))
        next_backlog_due_at = (
            completed_at + timedelta(seconds=retry_seconds)
            if maintenance_backlog
            else None
        )
        payload = {
            "completed_at": completed_at.isoformat(),
            "next_rotation_index": int(control.get("next_rotation_index") or 0),
            "next_priority_turn": bool(control.get("next_priority_turn", False)),
            "maintenance_backlog": maintenance_backlog,
            "backlog_tasks": list(control.get("backlog_tasks") or []),
            "next_backlog_due_at": next_backlog_due_at.isoformat() if next_backlog_due_at else None,
            "consecutive_deferrals": 0,
            "total_deferrals": int(state.get("total_deferrals") or 0),
            "first_deferred_at": None,
            "last_deferred_at": state.get("last_deferred_at"),
            "last_deferred_reason": None,
            "consecutive_process_failures": 0,
            "total_process_failures": int(state.get("total_process_failures") or 0),
            "last_process_failure": state.get("last_process_failure"),
            "last_success_age_hours": 0.0,
            "last_success_age_observed_at": completed_at.isoformat(),
            "results": results,
        }
        _write_retention_state(state_path, payload)
    return {
        "status": "completed",
        "results": results,
        "storage_metrics": results.get("storage_metrics"),
        "completed_at": completed_at.isoformat() if not dry_run else datetime.now(timezone.utc).isoformat(),
        "maintenance_backlog": bool((results.get("retention_control") or {}).get("maintenance_backlog")),
        "last_success_age_hours": 0.0 if not dry_run else None,
    }


def storage_doctor(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Report actual storage pressure and a non-destructive index audit."""
    config = config or load_config()
    out = get_out_dir(config)

    # Estimate raw archive size
    raw_dir = out / "raw"
    raw_bytes = 0
    if raw_dir.exists():
        for root, _dirs, files in os.walk(raw_dir):
            for f in files:
                try:
                    raw_bytes += os.path.getsize(os.path.join(root, f))
                except Exception:
                    pass

    # Estimate output size
    api_bytes = 0
    frontend_bytes = 0
    for sub in ("api", "frontend"):
        sub_dir = out / sub
        if sub_dir.exists():
            for root, _dirs, files in os.walk(sub_dir):
                for f in files:
                    try:
                        sz = os.path.getsize(os.path.join(root, f))
                        if sub == "api":
                            api_bytes += sz
                        else:
                            frontend_bytes += sz
                    except Exception:
                        pass

    db_path = Path(get_db_path(config))
    storage_metrics = _sqlite_storage_metrics(
        db_path,
        storage_budget_bytes=int(config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)),
    )
    table_counts: dict[str, int | None] = {}
    index_audit: dict[str, Any] = {"status": "unavailable", "dropped_indexes": []}
    if db_path.exists():
        conn = connect(db_path)
        try:
            for table in (
                "markets", "market_current_state", "market_window_scan_ledger",
                "signals", "market_snapshots", "market_scan_state", "market_tokens",
                "event_markets", "market_tombstones",
            ):
                table_counts[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]) if _table_exists(conn, table) else None
            indexes = {}
            for table in ("markets", "market_window_scan_ledger", "signals", "market_snapshots"):
                if _table_exists(conn, table):
                    indexes[table] = [str(row[1]) for row in conn.execute(f"PRAGMA index_list({table})")]
            index_audit = {
                "status": "report_only",
                "indexes": indexes,
                "dropped_indexes": [],
                "note": "No production index is dropped automatically; inspect query plans before any rebuild.",
            }
        finally:
            conn.close()

    return {
        "current_raw_archive_mb": round(raw_bytes / (1024 * 1024), 2),
        "current_api_output_mb": round(api_bytes / (1024 * 1024), 2),
        "current_frontend_output_mb": round(frontend_bytes / (1024 * 1024), 2),
        # Kept for compatibility. Static growth guesses were removed in favour
        # of real table counts and page/free-page telemetry above.
        "estimated_daily_snapshot_mb": None,
        "estimated_weekly_snapshot_mb": None,
        "sqlite": storage_metrics,
        "storage_table_counts": table_counts,
        "index_audit": index_audit,
        "store_raw_json": config.get("store_raw_json", False),
        "archive_raw": config.get("archive_raw", False),
        "recommendations": [
            "Keep store_raw_json=False on VPS" if config.get("store_raw_json") else "store_raw_json is already False (good)",
            "Keep archive_raw=False on VPS" if config.get("archive_raw") else "archive_raw is already False (good)",
            "Run bounded retention only while pmn-cycle.service is idle",
            "Plan an offline database rebuild only after reusable-page pressure warrants it",
        ],
    }


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None
