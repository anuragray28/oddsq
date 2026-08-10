"""SQLite query layer for API responses.

All queries return plain dicts.
"""

import sqlite3
import os
from typing import Any

PUBLIC_SOURCE_KEYS = {"polymarket"}


def _source_key(source: Any) -> str:
    raw = str(source or "").lower()
    if "poly" in raw:
        return "polymarket"
    if "kalshi" in raw:
        return "kalshi"
    if "galaxy" in raw:
        return "galaxy"
    return raw.strip() or "unknown"


def _allowed_source_keys() -> set[str]:
    raw = os.environ.get("PMN_PUBLIC_SOURCE_KEYS", "")
    if not raw:
        return set(PUBLIC_SOURCE_KEYS)
    return {_source_key(part.strip()) for part in raw.split(",") if part.strip()}


def _source_filter_sql(alias: str = "m") -> tuple[str, list[str]]:
    keys = sorted(_allowed_source_keys())
    placeholders = ",".join("?" for _ in keys)
    return f"LOWER({alias}.source) IN ({placeholders})", keys


def list_signals(conn, status=None, limit=100):
    source_sql, source_args = _source_filter_sql("m")
    if status:
        rows = conn.execute(
            f"""
            SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug
            FROM signals s
            LEFT JOIN markets m ON m.market_id = s.market_id
            WHERE s.status = ? AND {source_sql}
            ORDER BY s.detected_at DESC
            LIMIT ?
            """,
            (status, *source_args, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            f"""
            SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug
            FROM signals s
            LEFT JOIN markets m ON m.market_id = s.market_id
            WHERE {source_sql}
            ORDER BY s.detected_at DESC
            LIMIT ?
            """,
            (*source_args, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_signal(conn, signal_id):
    source_sql, source_args = _source_filter_sql("m")
    row = conn.execute(
        f"""
        SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug
        FROM signals s
        LEFT JOIN markets m ON m.market_id = s.market_id
        WHERE s.signal_id = ? AND {source_sql}
        """,
        (signal_id, *source_args),
    ).fetchone()
    return dict(row) if row else None


def list_stories(conn, status=None, limit=100):
    source_sql, source_args = _source_filter_sql("m")
    if status:
        rows = conn.execute(
            f"""
            SELECT st.*, m.source
            FROM stories st
            LEFT JOIN markets m ON m.market_id = st.market_id
            WHERE st.status = ? AND {source_sql}
            ORDER BY COALESCE(st.first_published_at, st.published_at) DESC
            LIMIT ?
            """,
            (status, *source_args, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            f"""
            SELECT st.*, m.source
            FROM stories st
            LEFT JOIN markets m ON m.market_id = st.market_id
            WHERE {source_sql}
            ORDER BY COALESCE(st.first_published_at, st.published_at) DESC
            LIMIT ?
            """,
            (*source_args, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_story(conn, story_id):
    source_sql, source_args = _source_filter_sql("m")
    row = conn.execute(
        f"""
        SELECT st.*, m.source
        FROM stories st
        LEFT JOIN markets m ON m.market_id = st.market_id
        WHERE st.story_id = ? AND {source_sql}
        """,
        (story_id, *source_args),
    ).fetchone()
    return dict(row) if row else None


def list_source_health(conn):
    keys = sorted(_allowed_source_keys())
    placeholders = ",".join("?" for _ in keys)
    rows = conn.execute(
        f"SELECT * FROM source_health WHERE LOWER(source) IN ({placeholders}) ORDER BY source",
        keys,
    ).fetchall()
    return [dict(r) for r in rows]


def get_homepage_stories(conn):
    source_sql, source_args = _source_filter_sql("m")
    rows = conn.execute(
        f"""
        SELECT st.*, sig.cluster_key, sig.editorial_score, m.source
        FROM stories st
        LEFT JOIN signals sig ON sig.signal_id = st.signal_id
        LEFT JOIN markets m ON m.market_id = st.market_id
        WHERE st.status IN ('published', 'published_active', 'published_developing', 'published_cooling', 'published_emerging', 'published_reframed')
          AND {source_sql}
        ORDER BY COALESCE(st.first_published_at, st.published_at) DESC
        LIMIT 200
        """,
        source_args,
    ).fetchall()
    return {"all": [dict(r) for r in rows]}
