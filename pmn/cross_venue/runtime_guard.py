"""Fail-closed runtime guard for Kalshi public candidates.

Candidate similarity is retrieval evidence only.  This module never turns a
fuzzy match into an equivalence decision, and it never compares Kalshi contract
activity or resting-book depth with Polymarket dollar-volume metrics.  A Kalshi
candidate with any unresolved possible Polymarket counterpart is withheld.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from .candidates import select_mapping_candidates
from .storage import upsert_mapping_candidate
from ..storage.db import make_id, utc_now


GUARD_VERSION = "kalshi-runtime-overlap-guard-v1"


def _as_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def _kalshi_candidates(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT DISTINCT m.market_id, m.source, m.source_market_id, m.question,
               m.category, m.market_end_date, m.event_id, m.active, m.closed,
               m.archived,
               COALESCE(current.activity_value, ws.activity_value) AS volume_24h_contracts,
               COALESCE(current.top_of_book_depth_dollars, ws.liquidity) AS liquidity
        FROM market_window_state ws
        JOIN markets m ON m.market_id = ws.market_id
        LEFT JOIN market_current_state current ON current.market_id = m.market_id
        WHERE lower(m.source) LIKE '%kalshi%'
          AND ws.is_public_candidate = 1
          AND COALESCE(m.active, 1) != 0
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
        """
    ).fetchall()
    return _as_dicts(rows)


def _polymarket_public_pool(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Load only markets that can meet the lowest existing Polymarket gate."""
    rows = conn.execute(
        """
        SELECT m.market_id, m.source, m.source_market_id, m.question, m.category,
               m.market_end_date, m.event_id, m.active, m.closed, m.archived,
               current.volume_24h, current.liquidity
        FROM markets m
        JOIN market_current_state current ON current.market_id = m.market_id
        WHERE lower(m.source) LIKE '%poly%'
          AND COALESCE(m.active, 1) != 0
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
          AND COALESCE(current.volume_24h, 0) >= 10000
          AND COALESCE(current.liquidity, 0) >= 1000
        """
    ).fetchall()
    return _as_dicts(rows)


def _record_run(
    conn: sqlite3.Connection,
    *,
    checked_at: str,
    status: str,
    candidates: int,
    blocked: int,
    error: str | None = None,
) -> None:
    run_id = make_id("cvguard", checked_at[:19], "kalshi")
    conn.execute(
        """
        INSERT INTO cross_venue_guard_runs (
            run_id, source, checked_at, status, candidate_count,
            blocked_market_count, rule_version, error
        ) VALUES (?, 'kalshi', ?, ?, ?, ?, ?, ?)
        ON CONFLICT(run_id) DO UPDATE SET
            status=excluded.status,
            candidate_count=excluded.candidate_count,
            blocked_market_count=excluded.blocked_market_count,
            rule_version=excluded.rule_version,
            error=excluded.error
        """,
        (run_id, checked_at, status, candidates, blocked, GUARD_VERSION, error),
    )


def refresh_kalshi_overlap_guard(conn: sqlite3.Connection) -> dict[str, Any]:
    """Persist bounded review candidates and return withheld Kalshi markets."""
    checked_at = utc_now()
    kalshi = _kalshi_candidates(conn)
    if not kalshi:
        _record_run(conn, checked_at=checked_at, status="ok", candidates=0, blocked=0)
        return {"status": "ok", "checked_at": checked_at, "kalshi_candidates": 0, "mapping_candidates": 0, "blocked_market_ids": []}
    try:
        candidates = select_mapping_candidates(
            _polymarket_public_pool(conn),
            kalshi,
            max_candidates_per_market=3,
            max_candidates_total=max(1000, len(kalshi) * 3),
            max_records_per_source=50_000,
        )
        for candidate in candidates:
            upsert_mapping_candidate(conn, candidate, actor="kalshi_runtime_guard")

        blocked_rows = conn.execute(
            """
            SELECT DISTINCT k.market_id
            FROM markets k
            JOIN cross_venue_mapping_candidates c
              ON (
                   (lower(c.left_source) LIKE '%kalshi%' AND c.left_source_market_id = k.source_market_id)
                OR (lower(c.right_source) LIKE '%kalshi%' AND c.right_source_market_id = k.source_market_id)
              )
            WHERE lower(k.source) LIKE '%kalshi%'
              AND c.status IN ('candidate', 'reviewing')
            UNION
            SELECT DISTINCT k.market_id
            FROM markets k
            JOIN venue_proposition_mappings km
              ON lower(km.source) LIKE '%kalshi%' AND km.source_market_id = k.source_market_id
            JOIN venue_proposition_mappings pm
              ON pm.canonical_proposition_id = km.canonical_proposition_id
             AND lower(pm.source) LIKE '%poly%'
            WHERE lower(k.source) LIKE '%kalshi%'
              AND km.status = 'accepted'
              AND pm.status = 'accepted'
              AND km.relationship_class = 'exact_equivalent'
              AND pm.relationship_class = 'exact_equivalent'
            """
        ).fetchall()
        blocked_ids = sorted({str(row[0]) for row in blocked_rows if row[0]})
        _record_run(
            conn,
            checked_at=checked_at,
            status="ok",
            candidates=len(candidates),
            blocked=len(blocked_ids),
        )
        return {
            "status": "ok",
            "checked_at": checked_at,
            "kalshi_candidates": len(kalshi),
            "mapping_candidates": len(candidates),
            "blocked_market_ids": blocked_ids,
            "rule_version": GUARD_VERSION,
        }
    except Exception as exc:
        _record_run(conn, checked_at=checked_at, status="failed", candidates=0, blocked=len(kalshi), error=str(exc)[:500])
        return {
            "status": "failed",
            "checked_at": checked_at,
            "kalshi_candidates": len(kalshi),
            "mapping_candidates": 0,
            "blocked_market_ids": sorted(str(row["market_id"]) for row in kalshi),
            "error": str(exc),
            "rule_version": GUARD_VERSION,
        }


def kalshi_guard_is_fresh(conn: sqlite3.Connection, *, max_age_minutes: int = 90) -> bool:
    """Return true only for a successful, recent candidate scan."""
    row = conn.execute(
        """
        SELECT checked_at, status FROM cross_venue_guard_runs
        WHERE source='kalshi' ORDER BY checked_at DESC LIMIT 1
        """
    ).fetchone()
    if row is None or str(row["status"] if hasattr(row, "keys") else row[1]) != "ok":
        return False
    text = str(row["checked_at"] if hasattr(row, "keys") else row[0]).replace("Z", "+00:00")
    try:
        checked = datetime.fromisoformat(text).astimezone(timezone.utc)
    except ValueError:
        return False
    return checked >= datetime.now(timezone.utc) - timedelta(minutes=max(1, int(max_age_minutes)))


def unresolved_kalshi_market_ids(conn: sqlite3.Connection) -> set[str]:
    """Return active Kalshi markets whose venue relationship remains unknown."""
    rows = conn.execute(
        """
        SELECT DISTINCT k.market_id
        FROM markets k
        JOIN cross_venue_mapping_candidates c
          ON (
               (lower(c.left_source) LIKE '%kalshi%' AND c.left_source_market_id = k.source_market_id)
            OR (lower(c.right_source) LIKE '%kalshi%' AND c.right_source_market_id = k.source_market_id)
          )
        WHERE lower(k.source) LIKE '%kalshi%'
          AND c.status IN ('candidate', 'reviewing')
        UNION
        SELECT DISTINCT k.market_id
        FROM markets k
        JOIN venue_proposition_mappings km
          ON lower(km.source) LIKE '%kalshi%' AND km.source_market_id = k.source_market_id
        JOIN venue_proposition_mappings pm
          ON pm.canonical_proposition_id = km.canonical_proposition_id
         AND lower(pm.source) LIKE '%poly%'
        WHERE lower(k.source) LIKE '%kalshi%'
          AND km.status = 'accepted'
          AND pm.status = 'accepted'
          AND km.relationship_class = 'exact_equivalent'
          AND pm.relationship_class = 'exact_equivalent'
        """
    ).fetchall()
    return {str(row[0]) for row in rows if row[0]}
