"""Canonical Biggest Belief Shifts selector.

This module is deliberately deterministic and cheap: it turns the latest
checked-or-skipped market/window ledger into public belief-shift rows that can
be shared by the homepage and static API. It does not call Hermes/LLMs.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from .belief_shift_assignment import assign_public_belief_shifts
from .movement_policy import WINDOW_GATES, OFFICIAL_PUBLIC_WINDOWS, evaluate_public_qualification
from .windows import OFFICIAL_WINDOWS
from ..curation.clustering import cluster_key
from ..publish.market_filters import is_editorial_public_market, is_public_current_market

WINDOW_ORDER = OFFICIAL_WINDOWS
LOCAL_LONG_HISTORY_MIN_DAYS = {"30d": 30.0}


def select_belief_shift_candidates(
    conn: sqlite3.Connection,
    *,
    now: str | datetime | None = None,
    local_history_span_days: float | None = None,
    limit: int | None = None,
    assign_public: bool = True,
    allow_near_settled: bool = False,
    allowed_source_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return current-cycle Biggest Belief Shifts from latest ledger evidence.

    The selector intentionally reads the latest `market_window_scan_ledger`
    timestamp instead of all-time `signals`. This prevents stale historical rows
    from leaking into live public shelves just because they have a `1h`/`6h`
    window label.
    """
    wall_clock_now = datetime.now(timezone.utc)
    selection_now = _parse_dt(now) or wall_clock_now
    # A cycle can spend tens of minutes collecting and validating evidence.
    # Never keep a market public merely because it was open at cycle start if
    # it has expired by the time selection actually runs.
    expiry_now = max(selection_now, wall_clock_now)
    allowed = {_source_key(source) for source in (allowed_source_keys or {"polymarket"})}
    allowed &= {"polymarket", "kalshi"}
    if not allowed:
        return []
    blocked_kalshi: set[str] = set()
    if "kalshi" in allowed:
        # A Kalshi row can become public only when this same cycle completed
        # the retrieval-only overlap guard. Any unresolved counterpart stays
        # out of the public selector rather than being merged or compared.
        from ..cross_venue.runtime_guard import kalshi_guard_is_fresh, unresolved_kalshi_market_ids
        if not kalshi_guard_is_fresh(conn):
            allowed.remove("kalshi")
        else:
            blocked_kalshi = unresolved_kalshi_market_ids(conn)
    has_run_type = _ledger_has_run_type(conn)
    source_cutoffs = _latest_public_ledger_cutoffs(conn, allowed, has_run_type=has_run_type)
    if not source_cutoffs:
        return []
    if local_history_span_days is None:
        local_history_span_days = _local_history_span_days(conn)

    # Current state is the production hot index. Snapshot history remains a
    # compatibility fallback for small legacy/test databases only.
    has_current_state = _table_has_rows(conn, "market_current_state")
    has_snapshots = not has_current_state and _table_exists(conn, "market_snapshots")
    live_columns = """
            live.probability AS live_probability,
            live.volume_24h AS live_volume_24h,
            live.liquidity AS live_liquidity,
            live.observed_at AS live_observed_at
    """ if (has_current_state or has_snapshots) else """
            NULL AS live_probability,
            NULL AS live_volume_24h,
            NULL AS live_liquidity,
            NULL AS live_observed_at
    """
    if has_current_state:
        live_join = """
        LEFT JOIN market_current_state live ON live.market_id = l.market_id
        """
    elif has_snapshots:
        live_join = """
        LEFT JOIN market_snapshots live
          ON live.snapshot_id = (
              SELECT s.snapshot_id
              FROM market_snapshots s
              WHERE s.market_id = l.market_id
                AND s.probability IS NOT NULL
              ORDER BY s.observed_at DESC
              LIMIT 1
          )
        """
    else:
        live_join = ""
    source_clause, source_args = _source_cutoff_clause(source_cutoffs, has_run_type=has_run_type)
    rows = conn.execute(
        f"""
        SELECT
            l.scan_id,
            l.market_id,
            l.source AS ledger_source,
            l.window,
            l.provider,
            l.checked_at,
            l.current_probability,
            l.previous_probability,
            l.delta_points,
            l.volume_window,
            l.volume_24h,
            l.liquidity,
            l.raw_json AS ledger_raw_json,
            m.source AS market_source,
            m.source_market_id,
            m.slug,
            m.question,
            m.category,
            m.url,
            m.event_id,
            m.event_slug,
            m.event_title,
            m.condition_id,
            m.question_id,
            m.yes_token_id,
            m.no_token_id,
            m.canonical_event_url,
            m.canonical_market_url,
            m.status,
            m.market_start_date,
            m.market_end_date,
            m.accepting_orders,
            m.active,
            m.closed,
            m.archived,
            {live_columns}
        FROM market_window_scan_ledger l
        LEFT JOIN markets m ON m.market_id = l.market_id
        {live_join}
        WHERE ({source_clause})
          AND l.result_status = 'checked'
          AND l.eligible = 1
          AND lower(l.window) IN ('1h', '6h', '24h', '7d', '30d')
          AND l.current_probability IS NOT NULL
          AND l.previous_probability IS NOT NULL
          AND l.delta_points IS NOT NULL
        """,
        tuple(source_args),
    ).fetchall()

    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        item = _row_to_candidate(
            dict(row),
            local_history_span_days=local_history_span_days,
            allow_near_settled=allow_near_settled,
            blocked_kalshi_market_ids=blocked_kalshi,
            now=expiry_now,
        )
        if item is None:
            continue
        key = (item["market_id"], item["window"])
        if key in seen:
            continue
        seen.add(key)
        candidates.append(item)

    # A combined run has incompatible venue activity units: Polymarket exposes
    # dollar volume while Kalshi exposes contracts plus resting-book dollars.
    # Compare only each candidate's bounded margin above its own source gate.
    # The ordinary Polymarket-only path keeps its established ranking intact.
    if len({_source_key(item.get("source")) for item in candidates}) > 1:
        for item in candidates:
            item["source_relative_quality"] = _source_relative_quality(item)
    candidates.sort(key=_rank_key, reverse=True)
    assigned = assign_public_belief_shifts(candidates) if assign_public else candidates
    if limit is not None:
        return assigned[: int(limit)]
    return assigned


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (name,),
    ).fetchone()
    return row is not None


def _table_has_rows(conn: sqlite3.Connection, name: str) -> bool:
    if not _table_exists(conn, name):
        return False
    try:
        return conn.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        return False


def belief_shift_window_sections(candidates: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group selector rows by official public window."""
    grouped = {window: [] for window in WINDOW_ORDER}
    for item in candidates:
        window = str(item.get("window") or "").lower()
        if window in grouped:
            grouped[window].append(item)
    return grouped


def select_editorial_event_representatives(
    candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return one strongest writing candidate per exact Polymarket event.

    The movement ledger remains market/window granular. Public journalism does
    not: several winner branches or several qualified windows from one event
    are context for one story, not independent articles. Exact event identity
    is required for sibling suppression; rows without it remain isolated by
    market identity so fuzzy topic similarity cannot collapse unrelated facts.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        row = dict(candidate)
        grouped.setdefault(_editorial_event_key(row), []).append(row)

    representatives: list[dict[str, Any]] = []
    for event_key, rows in grouped.items():
        rows.sort(key=_rank_key, reverse=True)
        selected = dict(rows[0])
        selected_market_id = str(selected.get("market_id") or selected.get("marketId") or "").strip()
        branches = _qualified_event_branches(rows, selected_market_id=selected_market_id)
        selected["editorial_event_key"] = event_key
        selected["editorialEventKey"] = event_key
        selected["qualified_event_branches"] = branches
        selected["qualifiedEventBranches"] = branches
        selected["suppressed_event_candidate_count"] = max(0, len(rows) - 1)
        selected["suppressedEventCandidateCount"] = selected["suppressed_event_candidate_count"]
        selected["suppressed_event_market_ids"] = sorted({
            str(row.get("market_id") or row.get("marketId") or "").strip()
            for row in rows[1:]
            if str(row.get("market_id") or row.get("marketId") or "").strip()
            and str(row.get("market_id") or row.get("marketId") or "").strip() != selected_market_id
        })
        selected["suppressedEventMarketIds"] = selected["suppressed_event_market_ids"]
        selected["suppressed_event_windows"] = sorted({
            str(row.get("window") or row.get("dominant_window") or "").strip().lower()
            for row in rows[1:]
            if str(row.get("window") or row.get("dominant_window") or "").strip()
        }, key=lambda window: WINDOW_ORDER.index(window) if window in WINDOW_ORDER else len(WINDOW_ORDER))
        selected["suppressedEventWindows"] = selected["suppressed_event_windows"]
        representatives.append(selected)

    representatives.sort(key=_rank_key, reverse=True)
    return representatives


def select_editorial_window_shortlist(
    candidates: list[dict[str, Any]],
    *,
    max_per_window: int = 3,
) -> list[dict[str, Any]]:
    """Choose a bounded, high-quality event shortlist for public writing.

    V5 targets roughly three excellent event stories per window, not every raw
    movement row. Certain News and dedicated rails have separate selectors, so
    near-settled contracts and ambiguous head-to-head prices do not belong in
    this movement-story funnel.
    """
    limit = max(0, int(max_per_window))
    if limit == 0:
        return []
    grouped = {window: [] for window in WINDOW_ORDER}
    for candidate in candidates:
        if not isinstance(candidate, dict) or not _editorial_story_eligible(candidate):
            continue
        window = str(candidate.get("window") or candidate.get("dominant_window") or "").lower()
        if window in grouped:
            grouped[window].append(dict(candidate))

    selected: list[dict[str, Any]] = []
    for window in WINDOW_ORDER:
        rows = grouped[window]
        rows.sort(key=_editorial_shortlist_rank_key, reverse=True)
        window_rows: list[dict[str, Any]] = []
        used_topics: set[str] = set()
        for row in rows:
            topic = _editorial_topic_key(row)
            if topic in used_topics:
                continue
            used_topics.add(topic)
            window_rows.append(row)
            if len(window_rows) >= limit:
                break
        for position, row in enumerate(window_rows, start=1):
            row["editorial_window_rank"] = position
            row["editorialWindowRank"] = position
            row["editorial_topic_key"] = _editorial_topic_key(row)
            row["editorialTopicKey"] = row["editorial_topic_key"]
            selected.append(row)
    selected.sort(key=_rank_key, reverse=True)
    return selected


def _editorial_story_eligible(item: dict[str, Any]) -> bool:
    if not is_public_current_market(item, allow_near_settled=False):
        return False
    if not is_editorial_public_market(item):
        return False
    try:
        probability = float(item.get("current_probability"))
    except (TypeError, ValueError):
        return False
    # Certain News owns active consensus tails. Keeping them out of movement
    # shelves prevents one market from occupying two primary public surfaces.
    if probability <= 10.0 or probability >= 90.0:
        return False
    question = re.sub(r"\s+", " ", str(item.get("question") or "")).strip()
    if not question:
        return False
    # Gamma's first token is not semantically "YES" for many two-team sports
    # markets. Until the outcome label is persisted and verified, publishing
    # its probability would attach a number to an unknown team.
    if re.search(r"\b(?:vs\.?|v\.)\b", question, flags=re.I) and not question.lower().startswith("will "):
        return False
    if re.search(r"\bup\s+or\s+down\b", question, flags=re.I):
        return False
    if re.search(r"\belon\s+musk\b", question, flags=re.I) and re.search(r"\b(?:tweets?|posts?)\b", question, flags=re.I):
        return False
    if not _main_shelf_topic_allowed(question, item.get("category")):
        return False
    return True


def _main_shelf_topic_allowed(question: Any, category: Any = None) -> bool:
    """Keep crypto price boards on Asset Odds, not the editorial shelves.

    Policy/regulatory crypto events remain eligible because they are ordinary
    political or financial intelligence. The rule is deterministic and has no
    effect on ingestion, history, Certain News, or Asset Price Odds.
    """
    text = f"{question or ''} {category or ''}".lower()
    crypto = bool(re.search(
        r"\b(?:bitcoin|btc|ethereum|ether|eth|solana|sol|xrp|dogecoin|doge|crypto(?:currency)?)\b",
        text,
    ))
    if not crypto:
        return True
    policy_context = bool(re.search(
        r"\b(?:law|bill|ban|regulat\w*|reserve|government|treasury|sec|cftc|etf|"
        r"court|election|tax|sanction|adopt\w*|legal\w*)\b",
        text,
    ))
    price_board = bool(re.search(
        r"(?:\$\s*\d|\b(?:price|finish|close|reach|hit|above|below|over|under|"
        r"high|low|target|between|dip|drop)\b)",
        text,
    ))
    return policy_context and not price_board


def _editorial_topic_key(item: dict[str, Any]) -> str:
    topic = cluster_key(str(item.get("question") or ""), item.get("category"))
    if not topic.startswith("misc:"):
        return topic
    return str(item.get("editorial_event_key") or _editorial_event_key(item))


def _editorial_shortlist_rank_key(item: dict[str, Any]) -> tuple[float, float, float, float]:
    relative_quality = _number(item.get("source_relative_quality"))
    if relative_quality is not None:
        return (
            relative_quality,
            float(item.get("editorial_score") or item.get("editorialScore") or 0.0),
            abs(float(item.get("delta_points") or item.get("deltaPoints") or 0.0)),
            -WINDOW_ORDER.index(str(item.get("window") or "30d"))
            if str(item.get("window") or "") in WINDOW_ORDER
            else -99.0,
        )
    activity = max(
        float(item.get("volumeRaw") or 0.0),
        float(item.get("volume_window") or item.get("volumeWindow") or 0.0),
        float(item.get("volume_24h") or 0.0),
    )
    return (
        float(item.get("editorial_score") or item.get("editorialScore") or 0.0),
        float(item.get("liquidity") or item.get("liquidityRaw") or 0.0),
        activity,
        abs(float(item.get("delta_points") or item.get("deltaPoints") or 0.0)),
    )


def _editorial_event_key(item: dict[str, Any]) -> str:
    for key in ("event_id", "eventId"):
        value = str(item.get(key) or "").strip().lower()
        if value:
            return f"event-id:{value}"
    for key in ("event_slug", "eventSlug"):
        value = str(item.get(key) or "").strip().lower()
        if value:
            return f"event-slug:{value}"
    for key in ("market_id", "marketId", "condition_id", "question_id", "slug"):
        value = str(item.get(key) or "").strip().lower()
        if value:
            return f"market:{value}"
    # A malformed row must not accidentally merge with another malformed row.
    return f"anonymous:{id(item)}"


def _qualified_event_branches(
    rows: list[dict[str, Any]],
    *,
    selected_market_id: str,
) -> list[dict[str, Any]]:
    by_market: dict[str, list[dict[str, Any]]] = {}
    for index, item in enumerate(rows):
        market_id = str(item.get("market_id") or item.get("marketId") or "").strip()
        key = market_id or f"signal:{item.get('signal_id') or item.get('signalId') or index}"
        by_market.setdefault(key, []).append(item)

    branches: list[dict[str, Any]] = []
    for market_rows in by_market.values():
        market_rows.sort(key=_rank_key, reverse=True)
        lead = market_rows[0]
        evidence = [
            {
                "signal_id": item.get("signal_id") or item.get("signalId"),
                "window": item.get("window") or item.get("dominant_window"),
                "current_probability": item.get("current_probability", item.get("probability")),
                "previous_probability": item.get("previous_probability", item.get("previousProbability")),
                "delta_points": item.get("delta_points", item.get("deltaPoints")),
                "volume_window": item.get("volume_window", item.get("volumeWindow")),
                "observed_at": item.get("evidence_observed_at") or item.get("observed_at"),
            }
            for item in sorted(
                market_rows,
                key=lambda row: WINDOW_ORDER.index(str(row.get("window") or row.get("dominant_window") or ""))
                if str(row.get("window") or row.get("dominant_window") or "") in WINDOW_ORDER
                else len(WINDOW_ORDER),
            )
        ]
        market_id = str(lead.get("market_id") or lead.get("marketId") or "").strip()
        branches.append({
            "signal_id": lead.get("signal_id") or lead.get("signalId"),
            "market_id": market_id,
            "question": lead.get("question"),
            "window": lead.get("window") or lead.get("dominant_window"),
            "qualified_windows": [entry["window"] for entry in evidence],
            "movement_evidence": evidence,
            "current_probability": lead.get("current_probability", lead.get("probability")),
            "previous_probability": lead.get("previous_probability", lead.get("previousProbability")),
            "delta_points": lead.get("delta_points", lead.get("deltaPoints")),
            "volume_window": lead.get("volume_window", lead.get("volumeWindow")),
            "volume_24h": lead.get("volume_24h", lead.get("volume24h")),
            "liquidity": lead.get("liquidity", lead.get("liquidityRaw")),
            "source_url": lead.get("source_url") or lead.get("sourceUrl") or lead.get("url"),
            "source": lead.get("source"),
            "event_id": lead.get("event_id") or lead.get("eventId"),
            "event_slug": lead.get("event_slug") or lead.get("eventSlug"),
            "status": lead.get("status"),
            "market_end_date": lead.get("market_end_date") or lead.get("marketEndDate"),
            "active": lead.get("active"),
            "closed": lead.get("closed"),
            "archived": lead.get("archived"),
            "accepting_orders": lead.get("accepting_orders") if lead.get("accepting_orders") is not None else lead.get("acceptingOrders"),
            "observed_at": lead.get("evidence_observed_at") or lead.get("observed_at"),
            "is_selected_market": bool(market_id and market_id == selected_market_id),
        })
    branches.sort(key=lambda branch: (not branch["is_selected_market"], -float(branch.get("liquidity") or 0.0)))
    return branches


def _latest_ledger_checked_at(conn: sqlite3.Connection) -> str | None:
    try:
        row = conn.execute("SELECT max(checked_at) AS checked_at FROM market_window_scan_ledger").fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    return row["checked_at"] if hasattr(row, "keys") else row[0]


def _latest_complete_ledger_checked_at(conn: sqlite3.Connection) -> str | None:
    """Return the latest complete lifecycle ledger timestamp.

    Background Heisenberg compute jobs also write compatibility rows into
    `market_window_scan_ledger`, but those batches can cover only a few dozen
    markets. Public Biggest Belief Shifts must use the latest complete lifecycle
    scan, not simply the newest partial batch.

    Until the schema has an explicit run_id/run_type marker, infer completeness
    by comparing per-timestamp row/market counts and choose the latest timestamp
    whose size is close to the largest observed lifecycle batch.
    """
    try:
        columns = {str(row["name"]) for row in conn.execute("PRAGMA table_info(market_window_scan_ledger)").fetchall()}
        if "run_type" in columns:
            lifecycle = conn.execute(
                "SELECT max(checked_at) AS checked_at FROM market_window_scan_ledger WHERE run_type = 'lifecycle'"
            ).fetchone()
            if lifecycle and lifecycle["checked_at"]:
                return str(lifecycle["checked_at"])
        rows = conn.execute(
            """
            SELECT checked_at, COUNT(*) AS rows, COUNT(DISTINCT market_id) AS markets
            FROM market_window_scan_ledger
            WHERE lower(window) IN ('1h', '6h', '24h', '7d', '30d')
            GROUP BY checked_at
            ORDER BY checked_at DESC
            LIMIT 250
            """
        ).fetchall()
    except sqlite3.Error:
        return _latest_ledger_checked_at(conn)
    if not rows:
        return None
    stats = [dict(r) for r in rows]
    max_rows = max(int(r.get("rows") or 0) for r in stats)
    max_markets = max(int(r.get("markets") or 0) for r in stats)
    if max_rows <= 0 or max_markets <= 0:
        return stats[0].get("checked_at")
    import math
    min_rows = max(1, math.ceil(max_rows * 0.8))
    min_markets = max(1, math.ceil(max_markets * 0.8))
    for row in stats:  # already newest first
        if int(row.get("rows") or 0) >= min_rows and int(row.get("markets") or 0) >= min_markets:
            return str(row.get("checked_at"))
    return str(stats[0].get("checked_at"))


def _source_key(value: Any) -> str:
    value = str(value or "").strip().lower()
    if "kalshi" in value:
        return "kalshi"
    if "poly" in value:
        return "polymarket"
    return value


def _ledger_has_run_type(conn: sqlite3.Connection) -> bool:
    try:
        columns = {
            str(row["name"] if hasattr(row, "keys") else row[1])
            for row in conn.execute("PRAGMA table_info(market_window_scan_ledger)").fetchall()
        }
    except sqlite3.Error:
        return False
    return "run_type" in columns


def _latest_public_ledger_cutoffs(
    conn: sqlite3.Connection,
    sources: set[str],
    *,
    has_run_type: bool,
) -> dict[str, str]:
    """Return independently complete public lifecycle batches per venue."""
    cutoffs: dict[str, str] = {}
    if "polymarket" in sources:
        if has_run_type:
            row = conn.execute(
                """
                SELECT max(checked_at) AS checked_at
                FROM market_window_scan_ledger
                WHERE source IN ('Polymarket', 'polymarket')
                  AND run_type = 'lifecycle'
                """
            ).fetchone()
            if row and row["checked_at"]:
                cutoffs["polymarket"] = str(row["checked_at"])
        else:
            # Legacy schema: only the established Polymarket path can use the
            # old complete-batch inference. Kalshi has no safe legacy mode.
            cutoff = _latest_complete_ledger_checked_at(conn)
            if cutoff:
                cutoffs["polymarket"] = cutoff
    if "kalshi" in sources and has_run_type:
        row = conn.execute(
            """
            SELECT max(checked_at) AS checked_at
            FROM market_window_scan_ledger
            WHERE source IN ('Kalshi', 'kalshi')
              AND run_type = 'kalshi_public'
            """
        ).fetchone()
        if row and row["checked_at"]:
            cutoffs["kalshi"] = str(row["checked_at"])
    return cutoffs


def _source_cutoff_clause(
    cutoffs: dict[str, str],
    *,
    has_run_type: bool,
) -> tuple[str, list[str]]:
    clauses: list[str] = []
    args: list[str] = []
    if "polymarket" in cutoffs:
        run_clause = " AND l.run_type = 'lifecycle'" if has_run_type else ""
        clauses.append(f"(l.source IN ('Polymarket', 'polymarket'){run_clause} AND l.checked_at = ?)")
        args.append(cutoffs["polymarket"])
    if "kalshi" in cutoffs and has_run_type:
        clauses.append("(l.source IN ('Kalshi', 'kalshi') AND l.run_type = 'kalshi_public' AND l.checked_at = ?)")
        args.append(cutoffs["kalshi"])
    return " OR ".join(clauses) or "0", args


def _local_history_span_days(conn: sqlite3.Connection) -> float:
    try:
        row = conn.execute("SELECT min(observed_at) AS min_obs, max(observed_at) AS max_obs FROM market_snapshots").fetchone()
    except sqlite3.Error:
        return 0.0
    if row is None:
        return 0.0
    min_obs = row["min_obs"] if hasattr(row, "keys") else row[0]
    max_obs = row["max_obs"] if hasattr(row, "keys") else row[1]
    start = _parse_dt(min_obs)
    end = _parse_dt(max_obs)
    if not start or not end or end <= start:
        return 0.0
    return (end - start).total_seconds() / 86400.0


def _row_to_candidate(
    row: dict[str, Any],
    *,
    local_history_span_days: float,
    allow_near_settled: bool = False,
    blocked_kalshi_market_ids: set[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    window = str(row.get("window") or "").lower()
    if window not in OFFICIAL_PUBLIC_WINDOWS:
        return None
    if _is_closed_or_archived(row):
        return None
    if not is_public_current_market(
        row,
        allow_near_settled=allow_near_settled,
        now=now,
    ):
        return None
    source = row.get("market_source") or row.get("ledger_source") or "Polymarket"
    source_key = _source_key(source)
    market_id = str(row.get("market_id") or "")
    if source_key == "kalshi" and market_id in (blocked_kalshi_market_ids or set()):
        return None
    provider = str(row.get("provider") or "unknown")
    if window in LOCAL_LONG_HISTORY_MIN_DAYS and provider == "local":
        if local_history_span_days < LOCAL_LONG_HISTORY_MIN_DAYS[window]:
            return None

    gate = WINDOW_GATES.get(window)
    if gate is None:
        return None
    live_current = _number(row.get("live_probability")) if source_key == "polymarket" else None
    current = live_current
    if current is None:
        current = _number(row.get("current_probability"))
    previous = _number(row.get("previous_probability"))
    delta = (
        round(float(current) - float(previous), 6)
        if live_current is not None and previous is not None
        else _number(row.get("delta_points"))
    )
    volume_24h = _number(row.get("live_volume_24h")) if source_key == "polymarket" else None
    if volume_24h is None:
        volume_24h = _number(row.get("volume_24h"))
    volume_window = _number(row.get("volume_window"))
    liquidity = _number(row.get("live_liquidity")) if source_key == "polymarket" else None
    if liquidity is None:
        liquidity = _number(row.get("liquidity"))
    activity_volume = _activity_volume(row, window)
    if None in (delta, current, previous):
        return None
    if not (0.0 <= float(current) <= 100.0 and 0.0 <= float(previous) <= 100.0):
        return None
    # Public Biggest Belief Shifts should not be dominated by effectively
    # settled contracts. This mirrors the public current-market filter.
    if not allow_near_settled and (float(current) <= 1.0 or float(current) >= 95.0):
        return None
    raw = _json_obj(row.get("ledger_raw_json"))
    # Polymarket's lifecycle writer already applies the production gate before
    # recording an eligible ledger row. Keep that established authority rather
    # than silently changing the live inventory here. Kalshi is new and must
    # prove its source-specific contracts/depth evidence again at the shared
    # selector boundary.
    if source_key == "kalshi":
        qualification = evaluate_public_qualification({
            "source": source,
            "window": window,
            "delta_points": delta,
            "current_probability": current,
            "previous_probability": previous,
            "volume_24h": volume_24h,
            "volume_window": volume_window,
            "liquidity": liquidity,
            "activity_value": raw.get("activity_value"),
            "activity_unit": raw.get("activity_unit"),
            "liquidity_unit": raw.get("liquidity_unit"),
            "top_of_book_depth_dollars": raw.get("top_of_book_depth_dollars"),
            "evidence_provider": raw.get("evidence_provider"),
            "source_public_contract": raw.get("source_public_contract"),
        })
        if not qualification.qualified:
            return None
        relevant_volume = qualification.relevant_volume
        liquidity_required = qualification.liquidity_required
        qualification_reason = qualification.primary_reason
        gate_version = qualification.gate_version
    else:
        relevant_volume = activity_volume or 0.0
        liquidity_required = 0.0
        qualification_reason = "lifecycle_ledger_qualified"
        gate_version = "polymarket_lifecycle_ledger_v1"

    if not market_id:
        return None
    source_url = (
        row.get("canonical_market_url")
        or row.get("canonical_event_url")
        or row.get("url")
        or _source_url(source, row.get("event_slug") or row.get("slug"))
    )
    question = row.get("question") or market_id.replace("polymarket:", "").replace("-", " ")
    signal_id = f"belief_{str(row.get('checked_at') or '')[:10]}_{market_id.replace(':', '-')}_{window}"
    direction = "up" if float(delta) > 0 else "down" if float(delta) < 0 else "flat"
    delta_bucket = int(abs(float(delta)) // max(gate.public_delta, 1.0))
    probability_band = int(float(current) // 10)
    movement_episode_key = f"{market_id}:{window}:{direction}:{delta_bucket}:{probability_band}"
    editorial_score = _editorial_score(
        question,
        row.get("category"),
        float(delta),
        activity_volume or 0.0,
        liquidity or 0.0,
        window,
        source=source_key,
    )
    headline = _headline(question, float(current), float(previous), float(delta), window)
    decision = {
        "route": "live_move",
        "source": "belief_shift_selector",
        "provider": provider,
        "live_observed_at": row.get("live_observed_at"),
        "event_id": row.get("event_id"),
        "event_slug": row.get("event_slug"),
        "event_title": row.get("event_title"),
        "dominant_window": window,
        "coverage_status": "checked",
        "scores": {
            "api_score": editorial_score,
            "live_move_score": min(100.0, abs(float(delta)) * 8.0),
            "homepage_score": editorial_score,
        },
    }
    return {
        "signal_id": signal_id,
        "signalId": signal_id,
        "market_id": market_id,
        "marketId": market_id,
        "source": source,
        "source_key": source_key,
        "sourceKey": source_key,
        "question": question,
        "headline": headline,
        "category": row.get("category"),
        "slug": row.get("slug") or market_id.replace("polymarket:", ""),
        "event_id": row.get("event_id"),
        "eventId": row.get("event_id"),
        "event_slug": row.get("event_slug"),
        "eventSlug": row.get("event_slug"),
        "event_title": row.get("event_title"),
        "eventTitle": row.get("event_title"),
        "condition_id": row.get("condition_id"),
        "question_id": row.get("question_id"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "market_start_date": row.get("market_start_date"),
        "market_end_date": row.get("market_end_date"),
        "active": row.get("active"),
        "closed": row.get("closed"),
        "archived": row.get("archived"),
        "acceptingOrders": row.get("accepting_orders"),
        "market_slug": row.get("slug"),
        "marketSlug": row.get("slug"),
        "source_url": source_url,
        "sourceUrl": source_url,
        "url": source_url,
        "sourceUrlOk": bool(str(source_url or "").startswith(("http://", "https://"))),
        "window": window,
        "dominant_window": window,
        "current_probability": float(current),
        "probability": float(current),
        "previous_probability": float(previous),
        "previousProbability": float(previous),
        "delta_points": float(delta),
        "deltaPoints": float(delta),
        "volume_24h": volume_24h or 0.0,
        "volume24h": volume_24h or 0.0,
        "volume_window": volume_window if volume_window is not None else (volume_24h or 0.0),
        "volumeWindow": volume_window if volume_window is not None else (volume_24h or 0.0),
        "volumeRaw": activity_volume or 0.0,
        "relevant_volume": relevant_volume,
        "relevantVolume": relevant_volume,
        "liquidityRequired": liquidity_required,
        "qualificationReason": qualification_reason,
        "gateVersion": gate_version,
        "liquidity": liquidity or 0.0,
        "liquidityRaw": liquidity or 0.0,
        "activity_value": raw.get("activity_value"),
        "activityValue": raw.get("activity_value"),
        "activity_unit": raw.get("activity_unit"),
        "activityUnit": raw.get("activity_unit"),
        "liquidity_unit": raw.get("liquidity_unit"),
        "liquidityUnit": raw.get("liquidity_unit"),
        "top_of_book_depth_dollars": raw.get("top_of_book_depth_dollars"),
        "evidence_provider": raw.get("evidence_provider"),
        "source_public_contract": raw.get("source_public_contract"),
        "provider": provider,
        "history_provider": provider,
        "detected_at": row.get("checked_at"),
        "updated_at": row.get("checked_at"),
        "observed_at": raw.get("observed_at") or row.get("checked_at"),
        "evidence_observed_at": raw.get("observed_at") or row.get("checked_at"),
        "prior_observed_at": raw.get("prior_observed_at"),
        "coverage_status": "checked",
        "coverage_confidence": _coverage_confidence(provider),
        "trigger_type": "belief_shift",
        "triggerType": "belief_shift",
        "status": "candidate",
        "route": "live_move",
        "editorial_score": editorial_score,
        "editorialScore": editorial_score,
        "decision_json": json.dumps(decision, sort_keys=True),
        "scores": decision["scores"],
        "story_url": None,
        "storyUrl": None,
        "storyUrlOk": False,
        "hasStory": False,
        "movement_episode_key": movement_episode_key,
        "movementEpisodeKey": movement_episode_key,
    }


def _rank_key(item: dict[str, Any]) -> tuple[float, float, float, float, int]:
    relative_quality = _number(item.get("source_relative_quality"))
    if relative_quality is not None:
        return (
            relative_quality,
            abs(float(item.get("delta_points") or 0.0)),
            float(item.get("editorial_score") or 0.0),
            float(item.get("probability") or item.get("current_probability") or 0.0),
            -WINDOW_ORDER.index(str(item.get("window") or "30d")) if str(item.get("window") or "") in WINDOW_ORDER else -99,
        )
    return (
        float(item.get("liquidity") or item.get("liquidityRaw") or 0.0),
        max(
            float(item.get("volumeRaw") or 0.0),
            float(item.get("volume_window") or 0.0),
            float(item.get("volume_24h") or 0.0),
            float(item.get("liquidity") or 0.0),
        ),
        abs(float(item.get("delta_points") or 0.0)),
        float(item.get("editorial_score") or 0.0),
        -WINDOW_ORDER.index(str(item.get("window") or "30d")) if str(item.get("window") or "") in WINDOW_ORDER else -99,
    )


def _source_relative_quality(item: dict[str, Any]) -> float:
    """Bounded qualification margin used only in a multi-venue candidate run.

    This deliberately avoids an exchange-rate fiction between Kalshi contracts
    and Polymarket dollars. A score expresses how comfortably a row clears its
    own verified public gate, then rewards the verified probability movement.
    """
    source = _source_key(item.get("source"))
    window = str(item.get("window") or "").lower()
    gate = WINDOW_GATES.get(window)
    delta_floor = float(gate.public_delta if gate else 1.0)
    movement = min(2.0, abs(float(item.get("delta_points") or 0.0)) / max(delta_floor, 1.0))
    if source == "kalshi":
        activity = _number(item.get("activity_value")) or 0.0
        depth = _number(item.get("top_of_book_depth_dollars")) or _number(item.get("liquidity")) or 0.0
        activity_margin = min(2.0, activity / 500.0)
        depth_margin = min(2.0, depth / 1_000.0)
    else:
        activity = max(
            _number(item.get("volume_24h")) or 0.0,
            _number(item.get("volume_window")) or 0.0,
            _number(item.get("volumeRaw")) or 0.0,
        )
        required_activity = float(gate.min_volume if gate else 1.0)
        required_depth = max(float(gate.min_liquidity if gate else 0.0), activity * 0.10)
        depth = _number(item.get("liquidity")) or _number(item.get("liquidityRaw")) or 0.0
        activity_margin = min(2.0, activity / max(required_activity, 1.0))
        depth_margin = min(2.0, depth / max(required_depth, 1.0))
    return round((movement * 4.0) + (activity_margin * 2.0) + (depth_margin * 2.0), 6)


def _activity_volume(row: dict[str, Any], window: str) -> float:
    """Return the volume measure relevant to the public activity gate.

    Short-window rows should clear current 24h activity. Long-window rows may be
    valid even when today's volume is quiet, so use the explicit window/source
    volume when available.
    """
    volume_24h = _number(row.get("volume_24h")) or 0.0
    if window in {"7d", "30d"}:
        return max(
            volume_24h,
            _number(row.get("volume_window")) or 0.0,
            _number(row.get("volumeWindow")) or 0.0,
            _number(row.get("volumeWindowRaw")) or 0.0,
            _number(row.get("source_volume_1wk")) or 0.0,
            _number(row.get("source_volume_1mo")) or 0.0,
        )
    return volume_24h


def _headline(question: Any, current: float, previous: float, delta: float, window: str) -> str:
    subject = str(question or "Market").strip().rstrip("?")
    direction = "jump" if delta > 0 else "collapse" if delta < 0 else "move"
    return f"{subject} odds {direction} from {previous:.0f}% to {current:.0f}% over {window}"


def _editorial_score(
    question: Any,
    category: Any,
    delta: float,
    volume: float,
    liquidity: float,
    window: str,
    *,
    source: str = "polymarket",
) -> float:
    text = f"{question or ''} {category or ''}".lower()
    score = min(60.0, abs(delta) * 1.8)
    if any(token in text for token in ("iran", "israel", "russia", "ukraine", "china", "taiwan", "nuclear", "ceasefire")):
        score += 35
    if any(token in text for token in ("fed", "rate", "oil", "gold", "openai", "spacex")):
        score += 25
    if source == "kalshi":
        # Kalshi's activity is contracts, so retain only its own bounded
        # contract/depth milestones rather than applying dollar thresholds.
        if volume >= 1_000:
            score += 18
        elif volume >= 500:
            score += 10
        if liquidity >= 1_000:
            score += 8
    else:
        if volume >= 1_000_000:
            score += 18
        elif volume >= 100_000:
            score += 10
        if liquidity >= 50_000:
            score += 8
    if window in {"1h", "6h", "24h"}:
        score += 10
    return round(score, 3)


def _source_url(source: Any, slug: Any) -> str | None:
    if _source_key(source) != "polymarket" or not slug:
        return None
    return f"https://polymarket.com/event/{slug}"


def _is_closed_or_archived(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or "active").lower()
    return status not in {"", "active"} or row.get("closed") == 1 or row.get("archived") == 1 or row.get("active") == 0


def _coverage_confidence(provider: str) -> float:
    if provider == "heisenberg":
        return 0.95
    if provider == "local":
        return 0.9
    if provider == "polymarket_cached_fields":
        return 0.8
    return 0.6


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_dt(value: str | datetime | None) -> datetime | None:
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
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _json_obj(value: Any) -> dict[str, Any]:
    if not value:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}
