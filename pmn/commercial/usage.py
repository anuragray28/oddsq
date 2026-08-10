"""API usage logging and summary queries.
"""

import sqlite3
from typing import Any

from ..storage.db import utc_now


def log_usage(
    conn: sqlite3.Connection,
    key_id: str | None,
    endpoint: str,
    status_code: int,
    response_count: int = 0,
    latency_ms: int | None = None,
    user_agent: str | None = None,
) -> None:
    """Record a single API usage row."""
    conn.execute(
        "INSERT INTO api_usage (key_id, endpoint, status_code, requested_at, response_count, latency_ms, user_agent) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (key_id, endpoint, status_code, utc_now(), response_count, latency_ms, user_agent),
    )


def usage_summary(conn: sqlite3.Connection, days: int = 7) -> list[dict[str, Any]]:
    """Aggregate usage by key and endpoint for the last N days."""
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        """
        SELECT key_id, endpoint, status_code, COUNT(*) AS cnt
        FROM api_usage
        WHERE requested_at >= ?
        GROUP BY key_id, endpoint, status_code
        ORDER BY cnt DESC
        """,
        (cutoff,),
    ).fetchall()
    return [dict(r) for r in rows]


def usage_by_key(conn: sqlite3.Connection, key_id: str, days: int = 7) -> list[dict[str, Any]]:
    """Usage details for a specific key."""
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        "SELECT * FROM api_usage WHERE key_id = ? AND requested_at >= ? ORDER BY requested_at DESC",
        (key_id, cutoff),
    ).fetchall()
    return [dict(r) for r in rows]
