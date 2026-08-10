"""Social post approval workflow.

Statuses: pending -> approved -> posted | rejected | failed
"""

import sqlite3
from typing import Any


def list_pending_posts(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, Any]]:
    """List social posts awaiting approval."""
    rows = conn.execute(
        "SELECT * FROM social_posts WHERE approval_status = 'pending' ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def approve_post(conn: sqlite3.Connection, post_id: str) -> bool:
    """Mark a social post as approved."""
    c = conn.execute(
        "UPDATE social_posts SET approval_status = 'approved' WHERE post_id = ?",
        (post_id,),
    )
    return c.rowcount > 0


def reject_post(conn: sqlite3.Connection, post_id: str) -> bool:
    """Mark a social post as rejected."""
    c = conn.execute(
        "UPDATE social_posts SET approval_status = 'rejected' WHERE post_id = ?",
        (post_id,),
    )
    return c.rowcount > 0


def mark_posted(conn: sqlite3.Connection, post_id: str, x_url: str | None = None) -> bool:
    """Mark a social post as posted with optional X URL."""
    from ..storage.db import utc_now
    c = conn.execute(
        "UPDATE social_posts SET approval_status = 'posted', posted_at = ?, x_url = ? WHERE post_id = ?",
        (utc_now(), x_url, post_id),
    )
    return c.rowcount > 0


def mark_failed(conn: sqlite3.Connection, post_id: str, error: str) -> bool:
    """Mark a social post as failed."""
    c = conn.execute(
        "UPDATE social_posts SET approval_status = 'failed' WHERE post_id = ?",
        (post_id,),
    )
    return c.rowcount > 0
