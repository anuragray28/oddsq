"""PMN snapshot delta engine — Gen 2 expanded windows.

Compares the latest snapshot to prior snapshots across multiple time windows
and computes probability deltas, slopes, and trend features.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

# Gen 2 expanded windows
WINDOWS = {
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "3h": timedelta(hours=3),
    "4h": timedelta(hours=4),
    "6h": timedelta(hours=6),
    "24h": timedelta(hours=24),
    "3d": timedelta(days=3),
    "7d": timedelta(days=7),
    "10d": timedelta(days=10),
    "15d": timedelta(days=15),
    "21d": timedelta(days=21),
    "14d": timedelta(days=14),
    "30d": timedelta(days=30),
}

TOLERANCES = {
    "5m": timedelta(minutes=2),
    "15m": timedelta(minutes=5),
    "1h": timedelta(minutes=15),
    "3h": timedelta(minutes=30),
    "4h": timedelta(minutes=30),
    "6h": timedelta(minutes=30),
    "24h": timedelta(hours=1),
    "3d": timedelta(hours=3),
    "7d": timedelta(hours=6),
    "10d": timedelta(hours=8),
    "15d": timedelta(hours=12),
    "21d": timedelta(hours=18),
    "14d": timedelta(hours=12),
    "30d": timedelta(days=1),
}


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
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


def get_latest_snapshots(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    has_current = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_current_state'"
    ).fetchone()
    if has_current and conn.execute("SELECT 1 FROM market_current_state LIMIT 1").fetchone():
        rows = conn.execute("SELECT * FROM market_current_state").fetchall()
    else:
        rows = conn.execute("""
            SELECT s.*
            FROM market_snapshots s
            INNER JOIN (
                SELECT market_id, MAX(observed_at) AS max_observed
                FROM market_snapshots
                GROUP BY market_id
            ) latest ON s.market_id = latest.market_id AND s.observed_at = latest.max_observed
        """).fetchall()
    return rows


def find_prior_snapshot(conn: sqlite3.Connection, market_id: str, current_observed_at: datetime, window: str) -> sqlite3.Row | None:
    if window not in WINDOWS:
        return None
    target = current_observed_at - WINDOWS[window]
    tolerance = TOLERANCES[window]
    lo = (target - tolerance).isoformat().replace("+00:00", "Z")
    hi = (target + tolerance).isoformat().replace("+00:00", "Z")
    rows = conn.execute("""
        SELECT *, ABS(julianday(observed_at) - julianday(?)) AS dist
        FROM market_snapshots
        WHERE market_id = ?
          AND observed_at < ?
          AND observed_at BETWEEN ? AND ?
        ORDER BY dist ASC
        LIMIT 1
    """, (
        target.isoformat().replace("+00:00", "Z"),
        market_id,
        current_observed_at.isoformat().replace("+00:00", "Z"),
        lo,
        hi,
    )).fetchall()
    return rows[0] if rows else None


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def compute_delta(current: sqlite3.Row | dict[str, Any], previous: sqlite3.Row | dict[str, Any], window: str) -> dict[str, Any] | None:
    cur = _row_to_dict(current) if hasattr(current, "keys") else dict(current)
    prev = _row_to_dict(previous) if hasattr(previous, "keys") else dict(previous)
    cur_prob = cur.get("probability")
    prev_prob = prev.get("probability")
    if cur_prob is None or prev_prob is None:
        return None
    delta_points = round(float(cur_prob) - float(prev_prob), 2)
    return {
        "market_id": cur["market_id"],
        "source": cur.get("source", "Unknown"),
        "window": window,
        "current_probability": float(cur_prob),
        "previous_probability": float(prev_prob),
        "delta_points": delta_points,
        "volume_24h": cur.get("volume_24h"),
        "liquidity": cur.get("liquidity"),
        "observed_at": cur.get("observed_at"),
        "previous_observed_at": prev.get("observed_at"),
    }


def compute_all_deltas(conn: sqlite3.Connection, windows: list[str] | None = None) -> list[dict[str, Any]]:
    windows = windows or list(WINDOWS.keys())
    latest = get_latest_snapshots(conn)
    deltas = []
    for snap in latest:
        current_dt = _parse_dt(snap["observed_at"])
        if current_dt is None:
            continue
        for window in windows:
            prior = find_prior_snapshot(conn, snap["market_id"], current_dt, window)
            if prior is None:
                continue
            delta = compute_delta(snap, prior, window)
            if delta is not None:
                deltas.append(delta)
    return deltas
