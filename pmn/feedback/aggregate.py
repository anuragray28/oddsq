"""Aggregate raw story events into signal_feedback rows."""

from __future__ import annotations

import sqlite3
from typing import Any

from ..storage.db import utc_now
from .scoring import compute_feedback_score


def _query_metrics(conn: sqlite3.Connection, signal_id: str | None, story_id: str | None) -> dict[str, Any]:
    """Aggregate raw events for a signal/story into metric dict."""
    where = []
    params: list[Any] = []
    if signal_id:
        where.append("signal_id = ?")
        params.append(signal_id)
    if story_id:
        where.append("story_id = ?")
        params.append(story_id)
    if not where:
        return {}

    clause = " OR ".join(where)

    # Count views
    views_row = conn.execute(
        f"SELECT COUNT(*) FROM story_events WHERE ({clause}) AND event_type = 'page_view'",
        params,
    ).fetchone()
    views = views_row[0] if views_row else 0

    # Unique views
    uniq_row = conn.execute(
        f"SELECT COUNT(DISTINCT session_id) FROM story_events WHERE ({clause}) AND event_type = 'page_view'",
        params,
    ).fetchone()
    unique_views = uniq_row[0] if uniq_row else 0

    # Source clicks
    sc_row = conn.execute(
        f"SELECT COUNT(*) FROM story_events WHERE ({clause}) AND event_type = 'source_market_click'",
        params,
    ).fetchone()
    source_clicks = sc_row[0] if sc_row else 0

    # Shares
    sh_row = conn.execute(
        f"SELECT COUNT(*) FROM story_events WHERE ({clause}) AND event_type IN ('share_click', 'copy_link')",
        params,
    ).fetchone()
    shares = sh_row[0] if sh_row else 0

    # API pulls
    api_row = conn.execute(
        f"SELECT COUNT(*) FROM story_events WHERE ({clause}) AND event_type = 'api_signal_pull'",
        params,
    ).fetchone()
    api_pulls = api_row[0] if api_row else 0

    # Dwell time avg
    dwell_row = conn.execute(
        f"""SELECT AVG(CAST(json_extract(metadata_json, '$.dwell_seconds') AS REAL))
        FROM story_events WHERE ({clause}) AND event_type = 'story_dwell'""",
        params,
    ).fetchone()
    avg_dwell = dwell_row[0] if dwell_row and dwell_row[0] is not None else None

    # Scroll depth avg
    scroll_row = conn.execute(
        f"""SELECT AVG(CAST(json_extract(metadata_json, '$.scroll_depth') AS REAL))
        FROM story_events WHERE ({clause}) AND event_type = 'scroll_depth'""",
        params,
    ).fetchone()
    avg_scroll = scroll_row[0] if scroll_row and scroll_row[0] is not None else None

    # Bounce estimation: sessions with only 1 event vs total sessions
    bounce_row = conn.execute(
        f"""SELECT 
            COUNT(DISTINCT session_id) as total_sessions,
            SUM(CASE WHEN event_count = 1 THEN 1 ELSE 0 END) as single_event_sessions
        FROM (
            SELECT session_id, COUNT(*) as event_count
            FROM story_events
            WHERE ({clause}) AND session_id IS NOT NULL
            GROUP BY session_id
        )""",
        params,
    ).fetchone()
    bounce_rate = None
    if bounce_row and bounce_row[0] and bounce_row[0] > 0:
        bounce_rate = bounce_row[1] / bounce_row[0]

    return {
        "views": views,
        "unique_views": unique_views,
        "source_clicks": source_clicks,
        "shares": shares,
        "api_pulls": api_pulls,
        "avg_dwell_seconds": avg_dwell,
        "avg_scroll_depth": avg_scroll,
        "bounce_rate": bounce_rate,
    }


def aggregate_feedback_for_signal(
    conn: sqlite3.Connection,
    signal_id: str,
    story_id: str | None = None,
    market_id: str | None = None,
    source: str | None = None,
) -> dict[str, Any]:
    """Aggregate events for a signal into a feedback row. Returns the row data."""
    metrics = _query_metrics(conn, signal_id, story_id)
    score_result = compute_feedback_score(
        unique_views=metrics.get("unique_views"),
        dwell_seconds=metrics.get("avg_dwell_seconds"),
        source_clicks=metrics.get("source_clicks"),
        shares=metrics.get("shares"),
        api_pulls=metrics.get("api_pulls"),
        bounce_rate=metrics.get("bounce_rate"),
    )

    conn.execute(
        """
        INSERT INTO signal_feedback (
            ts, signal_id, story_id, market_id, source,
            views, unique_views, source_clicks, shares, api_pulls,
            avg_dwell_seconds, avg_scroll_depth, bounce_rate,
            feedback_score, aggregation_window, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT DO NOTHING
        """,
        (
            utc_now(),
            signal_id,
            story_id,
            market_id,
            source,
            metrics.get("views", 0),
            metrics.get("unique_views", 0),
            metrics.get("source_clicks", 0),
            metrics.get("shares", 0),
            metrics.get("api_pulls", 0),
            metrics.get("avg_dwell_seconds"),
            metrics.get("avg_scroll_depth"),
            metrics.get("bounce_rate"),
            score_result["score"],
            "rolling_24h",
            "{}",
        ),
    )
    return {
        "signal_id": signal_id,
        "story_id": story_id,
        **metrics,
        "feedback_score": score_result["score"],
        "score_breakdown": score_result["breakdown"],
    }


def aggregate_all_pending(conn: sqlite3.Connection, limit: int = 100) -> int:
    """Find signals with events but no recent feedback row and aggregate them.

    Returns number of signals aggregated.
    """
    rows = conn.execute(
        """
        SELECT DISTINCT
            s.signal_id,
            st.story_id,
            s.market_id,
            m.source
        FROM signals s
        LEFT JOIN stories st ON st.signal_id = s.signal_id AND st.status = 'published'
        LEFT JOIN markets m ON m.market_id = s.market_id
        INNER JOIN story_events e ON e.signal_id = s.signal_id
        WHERE s.status = 'curated'
          AND s.signal_id NOT IN (
              SELECT signal_id FROM signal_feedback
              WHERE ts > datetime('now', '-1 hour')
          )
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    count = 0
    for row in rows:
        aggregate_feedback_for_signal(
            conn,
            signal_id=row["signal_id"],
            story_id=row["story_id"],
            market_id=row["market_id"],
            source=row["source"],
        )
        count += 1
    return count
