"""Raw event logging for PMN telemetry.

Lightweight, privacy-safe, append-only.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..storage.db import json_dumps, make_id, utc_now


VALID_EVENT_TYPES = {
    "page_view",
    "story_open",
    "story_dwell",
    "scroll_depth",
    "source_market_click",
    "share_click",
    "copy_link",
    "api_signal_pull",
    "search",
    "category_click",
    "x_post_engagement_import",
}


def log_event(
    conn: sqlite3.Connection,
    event_type: str,
    story_id: str | None = None,
    signal_id: str | None = None,
    market_id: str | None = None,
    source: str | None = None,
    session_id: str | None = None,
    user_hash: str | None = None,
    referrer: str | None = None,
    page_url: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> str:
    """Insert a single story event. Returns event_id."""
    if event_type not in VALID_EVENT_TYPES:
        raise ValueError(f"Invalid event_type: {event_type}")

    import uuid
    event_id = make_id("evt", utc_now()[:19], event_type, uuid.uuid4().hex[:6])
    conn.execute(
        """
        INSERT INTO story_events (
            event_id, ts, session_id, user_hash, story_id, signal_id, market_id,
            source, event_type, referrer, page_url, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_id,
            utc_now(),
            session_id,
            user_hash,
            story_id,
            signal_id,
            market_id,
            source,
            event_type,
            referrer,
            page_url,
            json_dumps(metadata or {}),
        ),
    )
    return event_id


def batch_log_events(conn: sqlite3.Connection, events: list[dict[str, Any]]) -> list[str]:
    """Insert multiple events efficiently. Returns list of event_ids."""
    ids: list[str] = []
    for ev in events:
        ev_type = ev.get("event_type")
        if ev_type not in VALID_EVENT_TYPES:
            continue
        eid = log_event(
            conn,
            event_type=ev_type,
            story_id=ev.get("story_id"),
            signal_id=ev.get("signal_id"),
            market_id=ev.get("market_id"),
            source=ev.get("source"),
            session_id=ev.get("session_id"),
            user_hash=ev.get("user_hash"),
            referrer=ev.get("referrer"),
            page_url=ev.get("page_url"),
            metadata=ev.get("metadata"),
        )
        ids.append(eid)
    return ids
