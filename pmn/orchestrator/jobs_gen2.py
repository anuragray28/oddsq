"""Gen 2+ orchestrator jobs: feature extraction, prediction logging, learning.

These jobs extend the base jobs.py with new capabilities.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..features.market_features import build_market_feature_vector, persist_features
from ..features.cluster_features import compute_cluster_features
from ..storage.db import connect, json_dumps, make_id, utc_now
from ..storage.snapshots import (
    fetch_current_market_rows_for_ids,
    iter_frontend_rail_market_rows,
    parse_money,
)


def _hydrate_public_signal_row(current: dict[str, Any], memory: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge reusable copy while keeping every live market fact authoritative.

    Kept module-level for the publication safety contract and its regression
    tests. Writer copy may refresh, but it can never replace current evidence.
    """
    hydrated = dict(memory or {})
    hydrated.update({key: value for key, value in dict(current).items() if value is not None})
    for key in ("headline", "cardHeadline", "tickerLabel", "subtitle", "body", "caveat", "lifecycle_action"):
        if memory and memory.get(key) not in (None, ""):
            hydrated[key] = memory[key]
    return hydrated


def _market_id(row: dict[str, Any]) -> str:
    return str(row.get("market_id") or row.get("marketId") or "").strip()


_PUBLIC_MOVEMENT_WINDOWS = frozenset({"1h", "6h", "24h", "7d", "30d"})


def _public_window(row: dict[str, Any]) -> str:
    return str(
        row.get("story_window")
        or row.get("storyWindow")
        or row.get("window")
        or ""
    ).strip().lower()


def _story_identity_matches_window(row: dict[str, Any]) -> bool:
    """Reject legacy stories whose stable ID belongs to another window."""
    story_id = str(row.get("story_id") or row.get("storyId") or "").strip().lower()
    window = _public_window(row)
    match = re.search(r"(?:_|-)(1h|6h|24h|7d|30d)$", story_id)
    return not match or not window or match.group(1) == window


def _canonical_story_id(row: dict[str, Any], *, previous_id: Any = None) -> str:
    """Build a stable exact-market/exact-window identity for repaired rows."""
    market_id = _market_id(row) or "unknown-market"
    window = canonical_window(row) or _public_window(row) or "unknown-window"
    old_id = str(previous_id or row.get("story_id") or row.get("storyId") or "")
    date_match = re.match(r"^story_(\d{4}-\d{2}-\d{2})_", old_id, flags=re.I)
    published = str(
        row.get("first_published_at")
        or row.get("firstPublishedAt")
        or row.get("published_at")
        or row.get("publishedAt")
        or utc_now()
    )
    date_part = date_match.group(1) if date_match else published[:10]
    return make_id("story", date_part, market_id.replace(":", "-"), window)


def _repair_story_window_identity(row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Re-key a proven same-market legacy row instead of silently hiding it."""
    story = dict(row)
    if _story_identity_matches_window(story):
        return story, False
    window = canonical_window(story) or _public_window(story)
    market_id = _market_id(story)
    if not window or not market_id:
        return story, False

    old_story_id = str(story.get("story_id") or story.get("storyId") or "")
    story["story_id"] = _canonical_story_id(story, previous_id=old_story_id)
    story.pop("storyId", None)
    signal_id = str(story.get("signal_id") or story.get("signalId") or "")
    if re.search(r"(?:_|-)(1h|6h|24h|7d|30d)$", signal_id, flags=re.I):
        story["signal_id"] = re.sub(
            r"(?:_|-)(1h|6h|24h|7d|30d)$",
            f"_{window}",
            signal_id,
            flags=re.I,
        )
        story.pop("signalId", None)
    story["identity_repaired_from"] = old_story_id
    story["identity_repair_reason"] = "legacy_story_window_mismatch"
    return story, _story_identity_matches_window(story)


def _window_facts_for_markets(
    conn: sqlite3.Connection,
    market_windows: set[tuple[str, str]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Load one fixed-cycle evidence frame for each visible market/window."""
    requested = {
        (str(market_id).strip(), str(window).strip().lower())
        for market_id, window in market_windows
        if str(market_id).strip() and str(window).strip().lower() in _PUBLIC_MOVEMENT_WINDOWS
    }
    if not requested:
        return {}
    market_ids = sorted({market_id for market_id, _window in requested})
    facts: dict[tuple[str, str], dict[str, Any]] = {}
    # Stay below SQLite's parameter limit even when public inventory grows.
    for offset in range(0, len(market_ids), 800):
        chunk = market_ids[offset:offset + 800]
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"""
            WITH latest_evidence AS (
                SELECT market_id, window, MAX(checked_at) AS checked_at
                FROM market_window_scan_ledger
                WHERE market_id IN ({placeholders})
                  AND result_status = 'checked'
                  AND current_probability IS NOT NULL
                  AND previous_probability IS NOT NULL
                  AND delta_points IS NOT NULL
                GROUP BY market_id, window
            )
            SELECT ledger.market_id, ledger.window, ledger.provider, ledger.checked_at,
                   ledger.current_probability, ledger.previous_probability, ledger.delta_points,
                   ledger.volume_window, ledger.volume_24h, ledger.liquidity
            FROM market_window_scan_ledger AS ledger
            INNER JOIN latest_evidence AS latest
                ON latest.market_id = ledger.market_id
               AND latest.window = ledger.window
               AND latest.checked_at = ledger.checked_at
            WHERE ledger.result_status = 'checked'
            """,
            chunk,
        ).fetchall()
        for db_row in rows:
            value = dict(db_row)
            key = (str(value["market_id"]).strip(), str(value["window"]).strip().lower())
            if key in requested:
                facts[key] = value
    return facts


def _rebase_public_market_facts(
    row: dict[str, Any],
    current_by_market: dict[str, dict[str, Any]],
    window_by_market: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Refresh public facts without mixing evidence from different scans."""
    market_id = _market_id(row)
    current = current_by_market.get(market_id)
    if not current or current.get("probability") is None:
        return dict(row), False
    row_token = str(row.get("yes_token_id") or row.get("yesTokenId") or "").strip()
    current_token = str(current.get("yes_token_id") or current.get("yesTokenId") or "").strip()
    if row_token and current_token and row_token != current_token:
        return dict(row), False

    rebased = dict(row)
    window = _public_window(row)
    if window in _PUBLIC_MOVEMENT_WINDOWS and window_by_market is not None:
        evidence = window_by_market.get((market_id, window))
        if not evidence:
            # Never refresh only the current probability of a movement card.
            # That creates impossible triples such as 13 -> 8.5 with +5.5.
            return rebased, False
        current_probability = evidence.get("current_probability")
        previous_probability = evidence.get("previous_probability")
        delta_points = evidence.get("delta_points")
        rebased.update(
            {
                "probability": current_probability,
                "current_probability": current_probability,
                "previous_probability": previous_probability,
                "previousProbability": previous_probability,
                "delta_points": delta_points,
                "deltaPoints": delta_points,
                "window": window,
                "story_window": window,
                "storyWindow": window,
                "volume_window": evidence.get("volume_window"),
                "volumeWindow": evidence.get("volume_window"),
                "volume_24h": evidence.get("volume_24h"),
                "liquidity": evidence.get("liquidity"),
                "observed_at": evidence.get("checked_at"),
                "evidence_observed_at": evidence.get("checked_at"),
                "evidenceObservedAt": evidence.get("checked_at"),
                "evidence_source": evidence.get("provider") or "polymarket",
            }
        )
        return rebased, True

    probability = current.get("probability")
    if probability is not None:
        rebased["probability"] = probability
        rebased["current_probability"] = probability
    for key in ("volume_24h", "liquidity", "observed_at", "updated_at"):
        if current.get(key) is not None:
            rebased[key] = current[key]
    return rebased, True


def _current_facts_for_markets(
    all_markets: list[tuple[dict[str, Any], dict[str, Any] | None]],
    market_ids: set[str],
) -> dict[str, dict[str, Any]]:
    """Project only public-inventory facts from the already-loaded hot state."""
    if not market_ids:
        return {}
    projected: dict[str, dict[str, Any]] = {}
    for market, snapshot in all_markets:
        market_id = _market_id(market)
        if market_id not in market_ids:
            continue
        snapshot = snapshot or {}
        projected[market_id] = {
            "market_id": market_id,
            "yes_token_id": market.get("yes_token_id"),
            "probability": snapshot.get("probability"),
            "volume_24h": snapshot.get("volume_24h"),
            "liquidity": snapshot.get("liquidity"),
            "observed_at": snapshot.get("observed_at"),
            "updated_at": market.get("updated_at") or snapshot.get("observed_at"),
        }
    return projected


def _current_market_tuple(row: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split a normalized current-state row without retaining raw API payloads."""
    market = dict(row)
    snapshot = {
        "probability": market.pop("probability", None),
        "volume_24h": market.pop("volume_24h", None),
        "liquidity": market.pop("liquidity", None),
        "observed_at": market.pop("observed_at", None),
    }
    return market, snapshot
from ..storage.movement_evidence import upsert_movement_evidence
from .config import get_db_path, get_out_dir
from ..curation.scoring import score_signals, rank_signals, diversify_by_cluster, update_signal_scores_in_db
from ..curation.policy import is_weird_or_low_quality
from ..learning.ranker import rank_signals_hybrid
from ..learning.features import build_feature_vector, FEATURE_VERSION
from ..reporter.packet import build_reporter_packet
from ..reporter.hermes_engine import build_writer
from ..reporter.rule_based import build_raw_story, build_story, build_social_draft
from ..reporter.editorial_cache import evidence_fingerprint
from ..reporter.schema import Story
from ..reporter.validation import validate_story
from ..reporter.article import build_article_sections, apply_article_context_editorial_pass
from ..newsroom.lifecycle import (
    apply_story_clocks,
    archive_stale_stories,
    decide_story_lifecycle,
    mark_existing_story_state,
    refresh_story_from_signal,
    story_within_memory_window,
)
from ..publish.frontend import (
    collect_frontend_rail_candidates,
    prepare_frontend_v2_payload,
    publish_data_json,
    publish_frontend_v2,
)
from ..publish.market_filters import (
    editorial_exclusion_reason,
    is_editorial_public_market,
    is_public_current_market,
    is_public_market_retainable,
)
from ..publish.stories import publish_all_story_pages
from ..publish.api_static import (
    publish_signals_api,
    publish_stories_api,
    publish_health_api,
    publish_intel_feed,
    publish_live_moves_api,
)
from ..publish.social_queue import queue_social_draft, persist_social_draft
from ..editorial.allocator import allocate_sections
from ..editorial.belief_shifts import (
    belief_shift_window_sections,
    select_belief_shift_candidates,
    select_editorial_event_representatives,
    select_editorial_window_shortlist,
)
from ..editorial.movement_policy import canonical_window, evaluate_public_qualification, is_public_movement
from ..editorial.movement_policy import WINDOW_GATES
from .budget import CycleBudget
from ..engine.event_thinking import (
    apply_event_decisions_to_signals,
    build_event_packets,
    persist_event_cache,
)
from ..engine.sense import build_market_event_candidates
from ..engine.synthesize import synthesize_narrative_candidates
from ..engine.report_plan import build_report_plan
from ..engine.learn import evaluate_routed_candidates
from ..editorial.scoring import score_candidates
from ..editorial.dedupe import DuplicationTracker
from ..editorial.routing import route_candidates, pick_hero
from ..market_intel.lifecycle import run_market_intel_lifecycle
# Heisenberg ingestion is retired from the active runtime. The module remains on
# disk as inert rollback material; it must not be imported or executed here.
# from ..market_intel.heisenberg_ingestion import compute_variations


def _public_story_signal(sig: dict[str, Any]) -> bool:
    """Public newsroom stories require material movement or liquid first reads."""
    return is_public_movement(sig)


def _event_identity(row: dict[str, Any]) -> str:
    events = row.get("events") or []
    event = events[0] if isinstance(events, list) and events and isinstance(events[0], dict) else {}
    event_id = str(event.get("id") or "").strip()
    if event_id:
        return f"id:{event_id}"
    event_slug = str(event.get("slug") or "").strip().lower()
    if event_slug:
        return f"slug:{event_slug}"
    market_key = str(row.get("id") or row.get("slug") or "").strip().lower()
    return f"market:{market_key}" if market_key else ""


def _event_activity(row: dict[str, Any]) -> float:
    values = [
        row.get("volume24Hour"), row.get("volume24h"), row.get("volume24hr"),
        row.get("volume1wk"), row.get("volume1mo"), row.get("liquidity"),
        row.get("liquidityNum"), row.get("liquidityClob"),
    ]
    events = row.get("events") or []
    if isinstance(events, list) and events and isinstance(events[0], dict):
        event = events[0]
        values.extend((
            event.get("volume24hr"), event.get("volume1wk"),
            event.get("volume1mo"), event.get("liquidity"),
        ))
    return max((parse_money(value) for value in values), default=0.0)


def _compact_event_working_payload(
    payload: dict[str, Any],
    *,
    min_activity: float,
) -> tuple[dict[str, Any], int]:
    """Retain every sibling only for events capable of public use.

    The complete universe has already been persisted before this stage. This
    bounded working set avoids duplicating tens of thousands of Python objects
    on the production VPS while preserving full event context for candidates.
    """
    markets = [row for row in (payload.get("markets") or []) if isinstance(row, dict)]
    eligible = {_event_identity(row) for row in markets if _event_activity(row) >= min_activity}
    eligible.discard("")
    filtered = [row for row in markets if _event_identity(row) in eligible]

    event_rows: list[dict[str, Any]] = []
    for event in payload.get("events") or []:
        if not isinstance(event, dict):
            continue
        if event.get("id"):
            key = f"id:{event.get('id')}"
        else:
            key = f"slug:{str(event.get('slug') or '').strip().lower()}"
        if key in eligible:
            event_rows.append(event)

    return {
        "markets": filtered,
        "events": event_rows,
        "_meta": payload.get("_meta") or {},
    }, len(markets)


_EVENT_THINKING_DEFAULT_ROW_LIMIT = 3_000
_EVENT_THINKING_DEFAULT_EVENT_LIMIT = 300
_EVENT_THINKING_DEFAULT_BRANCH_LIMIT = 12
_EVENT_THINKING_DEFAULT_SEED_SCAN_LIMIT = 12_000
_EVENT_THINKING_DEFAULT_TIME_BUDGET_SECONDS = 12.0


def _bounded_number(
    config: dict[str, Any],
    key: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    try:
        value = float(config.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _event_row_activity(row: dict[str, Any]) -> float:
    if str(row.get("source") or "").strip().lower() == "kalshi":
        return max(
            parse_money(row.get("activity_value")),
            parse_money(row.get("top_of_book_depth_dollars")),
            parse_money(row.get("volume_24h")),
        )
    return max(parse_money(row.get("volume_24h")), parse_money(row.get("liquidity")))


def _event_working_slug(row: dict[str, Any]) -> str:
    value = (
        row.get("slug")
        or row.get("source_market_id")
        or row.get("market_id")
        or "market"
    )
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-") or "market"


def _event_group_key(row: dict[str, Any]) -> tuple[str, str]:
    event_id = str(row.get("event_id") or "").strip()
    if event_id:
        return "id", event_id
    event_slug = str(row.get("event_slug") or "").strip()
    if event_slug:
        return "slug", event_slug
    return "market", str(row.get("market_id") or "").strip()


def _event_payload_market(row: dict[str, Any]) -> dict[str, Any]:
    source = str(row.get("source") or "").strip()
    slug = _event_working_slug(row)
    event_slug = str(row.get("event_slug") or row.get("event_id") or slug).strip()
    event_title = str(row.get("event_title") or row.get("question") or "Market event").strip()
    activity = _event_row_activity(row)
    liquidity = (
        parse_money(row.get("top_of_book_depth_dollars"))
        if source.lower() == "kalshi"
        else parse_money(row.get("liquidity"))
    )
    event = {
        "id": str(row.get("event_id") or event_slug),
        "slug": event_slug,
        "title": event_title,
        "volume24hr": activity,
        "liquidity": liquidity,
        "category": row.get("category"),
        "url": row.get("canonical_event_url") or row.get("url"),
    }
    return {
        "id": row.get("source_market_id") or slug,
        "slug": slug,
        "question": row.get("question"),
        "groupItemTitle": row.get("question"),
        "category": row.get("category"),
        "probability": row.get("probability"),
        "volume24hr": activity,
        "liquidity": liquidity,
        "lastTradePrice": row.get("probability"),
        "oneHourPriceChange": row.get("source_one_hour_price_change"),
        "oneDayPriceChange": row.get("source_one_day_price_change"),
        "oneWeekPriceChange": row.get("source_one_week_price_change"),
        "oneMonthPriceChange": row.get("source_one_month_price_change"),
        "conditionId": row.get("condition_id"),
        "url": row.get("canonical_market_url") or row.get("url"),
        "active": bool(row.get("active", 1)),
        "closed": bool(row.get("closed", 0)),
        "archived": bool(row.get("archived", 0)),
        "events": [event],
    }


_EVENT_THINKING_COLUMNS = """
    SELECT m.market_id, m.source, m.source_market_id, m.slug, m.question,
           m.category, m.url, m.event_id, m.event_slug, m.event_title,
           m.condition_id, m.canonical_event_url, m.canonical_market_url,
           m.active, m.closed, m.archived, m.source_one_hour_price_change,
           m.source_one_day_price_change, m.source_one_week_price_change,
           m.source_one_month_price_change, current.probability,
           current.volume_24h, current.liquidity, current.activity_value,
           current.top_of_book_depth_dollars, current.observed_at
"""


_EVENT_THINKING_SELECT = _EVENT_THINKING_COLUMNS + """
    FROM markets AS m
    INNER JOIN market_current_state AS current ON current.market_id = m.market_id
"""


def _event_source_values(source: str) -> tuple[str, str]:
    canonical = "Polymarket" if source == "polymarket" else "Kalshi"
    return source, canonical


def _event_seed_rows(
    conn: sqlite3.Connection,
    *,
    source: str,
    min_activity: float,
    seed_limit: int,
    seed_scan_limit: int,
    available_indexes: set[str],
) -> tuple[list[sqlite3.Row], str, str]:
    """Select event seeds without sorting the complete current-state table."""
    source_values = _event_source_values(source)
    active_market_sql = """
          AND m.source IN (?, ?)
          AND m.status = 'active'
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
          AND COALESCE(m.active, 1) != 0
          AND COALESCE(m.question, '') != ''
    """
    if (
        source == "polymarket"
        and min_activity >= 5_000
        and "idx_market_current_frontend_values" in available_indexes
    ):
        rows = conn.execute(
            _EVENT_THINKING_COLUMNS
            + """
            FROM market_current_state AS current INDEXED BY idx_market_current_frontend_values
            INNER JOIN markets AS m ON m.market_id = current.market_id
            WHERE current.source IN (?, ?)
              AND current.volume_24h >= 5000
              AND current.volume_24h >= ?
              AND current.liquidity >= 500
              AND current.probability > 0
              AND current.probability < 99
            """
            + active_market_sql
            + """
            ORDER BY current.volume_24h DESC, current.market_id
            LIMIT ?
            """,
            (*source_values, min_activity, *source_values, seed_limit),
        ).fetchall()
        return rows, "direct_volume_index", "volume_24h"

    if (
        source == "kalshi"
        and min_activity >= 500
        and "idx_market_current_event_seed_kalshi" in available_indexes
    ):
        rows = conn.execute(
            _EVENT_THINKING_COLUMNS
            + """
            FROM market_current_state AS current
                 INDEXED BY idx_market_current_event_seed_kalshi
            INNER JOIN markets AS m ON m.market_id = current.market_id
            WHERE current.source IN ('Kalshi', 'kalshi')
              AND MAX(
                  COALESCE(current.activity_value, current.volume_24h, 0),
                  COALESCE(current.top_of_book_depth_dollars, current.liquidity, 0)
              ) >= 500
              AND MAX(
                  COALESCE(current.activity_value, current.volume_24h, 0),
                  COALESCE(current.top_of_book_depth_dollars, current.liquidity, 0)
              ) >= ?
            """
            + active_market_sql
            + """
            ORDER BY MAX(
                COALESCE(current.activity_value, current.volume_24h, 0),
                COALESCE(current.top_of_book_depth_dollars, current.liquidity, 0)
            ) DESC, current.market_id
            LIMIT ?
            """,
            (min_activity, *source_values, seed_limit),
        ).fetchall()
        return rows, "direct_kalshi_activity_index", "activity_value"

    metric = "activity_value" if source == "kalshi" else "volume_24h"
    bounded_scan = max(seed_limit, seed_scan_limit)
    rows = conn.execute(
        """
        WITH bounded_current AS MATERIALIZED (
            SELECT market_id, source, probability, volume_24h, liquidity,
                   activity_value, top_of_book_depth_dollars, observed_at
            FROM market_current_state INDEXED BY idx_market_current_source
            WHERE source IN (?, ?)
            LIMIT ?
        )
        """
        + _EVENT_THINKING_COLUMNS
        + """
        FROM bounded_current AS current
        INNER JOIN markets AS m ON m.market_id = current.market_id
        WHERE COALESCE(current."""
        + metric
        + ", 0) >= ?"
        + active_market_sql
        + " ORDER BY current."
        + metric
        + " DESC, current.market_id LIMIT ?",
        (
            *source_values,
            bounded_scan,
            min_activity,
            *source_values,
            seed_limit,
        ),
    ).fetchall()
    return rows, "bounded_source_sample", metric


def _load_persisted_event_rows(
    conn: sqlite3.Connection,
    *,
    sources: list[str],
    row_limit: int,
    event_limit: int,
    branch_limit: int,
    seed_scan_limit: int,
    time_budget_seconds: float,
    polymarket_min_activity: float,
    kalshi_min_activity: float,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Load a bounded current-state event projection without raw JSON."""
    started = time.monotonic()
    deadline = started + time_budget_seconds
    rows_by_source: dict[str, list[dict[str, Any]]] = {source: [] for source in sources}
    telemetry: dict[str, Any] = {
        "row_limit": row_limit,
        "event_limit": event_limit,
        "branch_limit": branch_limit,
        "seed_scan_limit": seed_scan_limit,
        "time_budget_seconds": time_budget_seconds,
        "timed_out": False,
        "sources": {
            source: {
                "status": "not_started",
                "complete": False,
                "timed_out": False,
                "legitimate_zero": False,
                "seed_rows": 0,
                "selected_events": 0,
                "working_rows": 0,
            }
            for source in sources
        },
    }
    if not sources or row_limit <= 0 or event_limit <= 0:
        telemetry["elapsed_seconds"] = 0.0
        return rows_by_source, telemetry

    def interrupt_when_due() -> int:
        return 1 if time.monotonic() >= deadline else 0

    available_indexes = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND name IN ('idx_market_current_frontend_values', "
            "'idx_market_current_event_seed_kalshi')"
        ).fetchall()
    }
    conn.set_progress_handler(interrupt_when_due, 5_000)
    try:
        source_row_limit = max(1, row_limit // len(sources))
        source_event_limit = max(1, event_limit // len(sources))
        for source in sources:
            source_telemetry = telemetry["sources"][source]
            if time.monotonic() >= deadline:
                telemetry["timed_out"] = True
                source_telemetry.update({
                    "status": "timed_out_before_start",
                    "timed_out": True,
                    "timeout_phase": "before_seed",
                })
                break
            min_activity = kalshi_min_activity if source == "kalshi" else polymarket_min_activity
            seed_limit = min(source_row_limit, source_event_limit * 4)
            per_source_scan_limit = max(
                seed_limit,
                min(seed_scan_limit, max(seed_limit * 8, 4_000)),
            )
            try:
                seed_rows, selection_mode, activity_metric = _event_seed_rows(
                    conn,
                    source=source,
                    min_activity=min_activity,
                    seed_limit=seed_limit,
                    seed_scan_limit=per_source_scan_limit,
                    available_indexes=available_indexes,
                )
            except sqlite3.OperationalError as exc:
                if "interrupted" not in str(exc).lower():
                    raise
                telemetry["timed_out"] = True
                source_telemetry.update({
                    "status": "timed_out_partial",
                    "timed_out": True,
                    "timeout_phase": "seed",
                })
                break

            seeds = [dict(row) for row in seed_rows]
            source_telemetry.update({
                "status": "in_progress",
                "selection_mode": selection_mode,
                "activity_metric": activity_metric,
                "seed_scan_limit": per_source_scan_limit,
                "seed_rows": len(seeds),
                "min_activity": min_activity,
            })
            event_keys: list[tuple[str, str]] = []
            seen_event_keys: set[tuple[str, str]] = set()
            for row in seeds:
                key = _event_group_key(row)
                if key not in seen_event_keys:
                    seen_event_keys.add(key)
                    event_keys.append(key)
                if len(event_keys) >= source_event_limit:
                    break

            selected: list[dict[str, Any]] = []
            selected_ids: set[str] = set()
            per_event: dict[tuple[str, str], int] = {}

            def add_rows(candidates: list[dict[str, Any]]) -> None:
                for candidate in candidates:
                    market_id = str(candidate.get("market_id") or "")
                    key = _event_group_key(candidate)
                    if (
                        not market_id
                        or market_id in selected_ids
                        or key not in seen_event_keys
                        or per_event.get(key, 0) >= branch_limit
                        or len(selected) >= source_row_limit
                    ):
                        continue
                    selected.append(candidate)
                    selected_ids.add(market_id)
                    per_event[key] = per_event.get(key, 0) + 1

            add_rows(seeds)
            for key_kind in ("id", "slug"):
                values = [value for kind, value in event_keys if kind == key_kind]
                column = "m.event_id" if key_kind == "id" else "m.event_slug"
                for offset in range(0, len(values), 150):
                    if len(selected) >= source_row_limit or time.monotonic() >= deadline:
                        telemetry["timed_out"] = time.monotonic() >= deadline
                        if telemetry["timed_out"]:
                            source_telemetry.update({
                                "status": "timed_out_partial",
                                "timed_out": True,
                                "timeout_phase": "siblings",
                            })
                        break
                    chunk = values[offset:offset + 150]
                    placeholders = ",".join("?" for _ in chunk)
                    try:
                        sibling_rows = conn.execute(
                            _EVENT_THINKING_SELECT
                            + f"""
                            WHERE m.source IN (?, ?)
                              AND {column} IN ({placeholders})
                              AND COALESCE(m.closed, 0) = 0
                              AND COALESCE(m.archived, 0) = 0
                              AND COALESCE(m.active, 1) != 0
                              AND m.status = 'active'
                              AND COALESCE(m.question, '') != ''
                            ORDER BY current.{activity_metric} DESC, m.market_id
                            LIMIT ?
                            """,
                            [*_event_source_values(source), *chunk, source_row_limit * 2],
                        ).fetchall()
                    except sqlite3.OperationalError as exc:
                        if "interrupted" not in str(exc).lower():
                            raise
                        telemetry["timed_out"] = True
                        source_telemetry.update({
                            "status": "timed_out_partial",
                            "timed_out": True,
                            "timeout_phase": "siblings",
                        })
                        break
                    add_rows([dict(row) for row in sibling_rows])
                if telemetry["timed_out"]:
                    break

            rows_by_source[source] = selected
            source_telemetry.update({
                "selected_events": len(event_keys),
                "working_rows": len(selected),
            })
            if not source_telemetry["timed_out"]:
                source_telemetry.update({
                    "status": "complete_empty" if not selected else "complete",
                    "complete": True,
                    "legitimate_zero": not selected,
                })
            if telemetry["timed_out"]:
                break
    finally:
        conn.set_progress_handler(None, 0)

    telemetry["working_rows"] = sum(len(rows) for rows in rows_by_source.values())
    if telemetry["timed_out"]:
        for source, source_telemetry in telemetry["sources"].items():
            if source_telemetry["status"] == "not_started":
                source_telemetry.update({
                    "status": "timed_out_before_start",
                    "timed_out": True,
                    "timeout_phase": "prior_source",
                })
    telemetry["complete_sources"] = [
        source for source, details in telemetry["sources"].items() if details["complete"]
    ]
    telemetry["empty_sources"] = [
        source for source, details in telemetry["sources"].items() if details["legitimate_zero"]
    ]
    telemetry["timed_out_sources"] = [
        source for source, details in telemetry["sources"].items() if details["timed_out"]
    ]
    telemetry["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return rows_by_source, telemetry


def _write_belief_shift_coverage(
    config: dict[str, Any],
    candidates: list[dict[str, Any]],
    home_count: int | None = None,
    live_api_count: int | None = None,
) -> str:
    """Write owner-facing coverage telemetry for Biggest Belief Shifts."""
    sections = belief_shift_window_sections(candidates)
    by_window: dict[str, dict[str, Any]] = {}
    for window, rows in sections.items():
        providers: dict[str, int] = {}
        for row in rows:
            provider = str(row.get("provider") or row.get("history_provider") or "unknown")
            providers[provider] = providers.get(provider, 0) + 1
        by_window[window] = {
            "displayed_candidates": len(rows),
            "distinct_markets": len({row.get("market_id") or row.get("marketId") for row in rows}),
            "providers": providers,
            "max_abs_delta": max([abs(float(row.get("delta_points") or row.get("deltaPoints") or 0.0)) for row in rows] or [0.0]),
        }
    payload = {
        "generated_at": utc_now(),
        "official_windows": list(sections.keys()),
        "candidate_count": len(candidates),
        "homepage_public_move_count": home_count,
        "live_moves_api_count": live_api_count,
        "homepage_api_agree": None if home_count is None or live_api_count is None else home_count == live_api_count,
        "by_window": by_window,
        "safe_to_claim_complete_coverage": False,
        "notes": [
            "This artifact describes current-cycle Biggest Belief Shifts selector output, not all historical signals.",
            "Coverage completeness remains in window_coverage_latest.json; native Polymarket fields power 1h/24h/7d/30d and official CLOB history powers 6h.",
        ],
    }
    path = get_out_dir(config) / "operator" / "belief_shift_coverage_latest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return str(path)


def _missing_article_sections(story: dict[str, Any]) -> bool:
    required = ("lede", "what_moved", "why_it_matters", "market_context", "pmn_read", "source_links")
    return any(not story.get(key) for key in required)


def _story_quality_publishable(story: dict[str, Any]) -> bool:
    """Final second-page floor before story/API publishing.

    The homepage may track useful movement from thin markets, but public story
    pages must not spend article inventory on low-liquidity novelty rows.
    """
    text = " ".join(str(story.get(k) or "") for k in ("headline", "question", "body", "research_brief")).lower()
    if str(story.get("source") or "").lower().find("kalshi") >= 0:
        # Calshi does not expose a comparable dollar-volume field.  Re-run the
        # source-bound public contract rather than treating contract counts as
        # USD and accidentally rejecting or inflating a Calshi story.
        return evaluate_public_qualification(story).qualified
    try:
        volume = float(story.get("volume_24h") or story.get("volumeRaw") or 0)
    except (TypeError, ValueError):
        volume = 0.0
    try:
        liquidity = float(story.get("liquidity") or story.get("liquidityRaw") or 0)
    except (TypeError, ValueError):
        liquidity = 0.0
    low_value_markers = (
        "visit oregon", "oregon visit", "visit kansas", "kansas visit", "visit north dakota", "north dakota visit", "visit south dakota", "south dakota visit",
        "visit new hampshire", "new hampshire visit", "taylor swift", "wedding", "launch a token", " fdv ",
    )
    if any(marker in text for marker in low_value_markers) and (volume < 50_000 or liquidity < 1_000):
        return False
    if volume < 15_000 or liquidity < 500:
        important = any(token in text for token in (
            "iran", "israel", "russia", "ukraine", "china", "taiwan", "fed", "bitcoin",
            "ethereum", "openai", "spacex", "anthropic", "nvidia",
        ))
        return important and volume >= 5_000
    return True


def _story_has_public_editorial_provenance(
    story: dict[str, Any],
    *,
    require_judge: bool,
) -> bool:
    """Return whether a story may enter a V5 public edition."""
    if str(story.get("writer_tier") or "") == "deterministic_raw":
        return False
    if require_judge and str(story.get("editorial_judge_status") or "") != "accepted":
        return False
    return bool(str(story.get("headline") or "").strip())


def _slug_for_story_page(story: dict[str, Any]) -> str:
    raw = str(story.get("slug") or story.get("marketSlug") or story.get("market_id") or story.get("story_id") or "story")
    return raw.replace(":", "-")


def _existing_copy_needs_editorial_rewrite(story: dict[str, Any] | None) -> bool:
    """Identify legacy copy that fails the current owner editorial contract."""
    if not story:
        return False
    headline = re.sub(r"\s+", " ", str(story.get("headline") or "")).strip()
    card = re.sub(r"\s+", " ", str(story.get("cardHeadline") or story.get("card_headline") or "")).strip()
    ticker = re.sub(r"\s+", " ", str(story.get("tickerLabel") or story.get("ticker_label") or "")).strip()
    body = re.sub(r"\s+", " ", str(story.get("body") or "")).strip()
    article_copy = " ".join(
        re.sub(r"\s+", " ", str(story.get(field) or "")).strip()
        for field in ("subtitle", "lede", "why_it_matters", "market_context", "research_brief")
    )
    question = re.sub(
        r"\s+",
        " ",
        str(story.get("question") or story.get("marketQuestion") or story.get("sourceContract") or ""),
    ).strip().lower()
    public_copy = f"{headline} {card} {ticker} {body} {article_copy}".lower()
    if "golden ball" in question and "gold price" in public_copy:
        return True
    if any(phrase in public_copy for phrase in (
        "absorbed new information",
        "critical mass of capital",
        "genuine change in consensus",
        "real conviction behind the move",
        "live read on crowd expectations around a defined future event",
        "the price is a live read on crowd expectations",
        "market-implied probability is not certainty -- conditions can change quickly",
        "pmn reads this as a signal of attention and pricing pressure",
    )):
        return True
    if re.search(r"(?:\b(?:at|being|the|to|of|in|from)|\b\d{4})\s+(?:strengthens|weakens)$", ticker, flags=re.I):
        return True
    if any(fragment in public_copy for fragment in (
        "there being between",
        "being the national outlook",
        "perform at the 2026 fifa outlook",
        "reach the 2026 fifa world outlook",
        "golden ball at the 2026 fifa outlook",
    )):
        return True
    # Old rows can predate writer provenance, and model output can still use
    # the same mechanical fallback template. Judge the public copy itself.
    if re.search(
        r"\boutlook\s+(?:strengthens|weakens|gains ground|loses ground)\s+after\b",
        headline,
        flags=re.I,
    ):
        return True
    words = headline.rstrip("?.").split()
    if not headline or headline.endswith("?") or re.match(r"^Will\b", headline, flags=re.I):
        return True
    if len(words) < 7 or len(words) > 17 or len(headline) > 115:
        return True
    generic_move = r"\bodds?\s+(?:jump|jumps|surge|surges|collapse|collapses|fall|falls|slide|slides)\b"
    if re.search(generic_move, headline, flags=re.I) and len(words) <= 8:
        return True
    if not card or len(card.split()) < 7 or len(card.split()) > 17 or len(card) > 110:
        return True
    if not ticker or len(ticker.split()) < 5 or len(ticker.split()) > 6 or len(ticker) > 48:
        return True
    return False


def _materialize_approved_story(
    approved_story: Story,
    signal: dict[str, Any],
    decision: Any,
) -> dict[str, Any]:
    """Attach deterministic truth without replacing judge-approved copy."""
    story = approved_story.to_dict()
    market_id = str(signal.get("market_id") or story.get("market_id") or "")
    slug = str(signal.get("slug") or market_id.replace(":", "-") or "market")
    candidate_story_id = decision.story_id or story.get("story_id")
    identity_probe = {
        **story,
        **signal,
        "story_id": candidate_story_id,
        "story_window": canonical_window(signal),
    }
    story_id = (
        candidate_story_id
        if candidate_story_id and _story_identity_matches_window(identity_probe)
        else _canonical_story_id(identity_probe, previous_id=candidate_story_id)
    )
    story.update({
        "story_id": story_id,
        "signal_id": signal.get("signal_id") or story.get("signal_id"),
        "market_id": market_id,
        "slug": slug,
        "probability": signal.get("current_probability"),
        "current_probability": signal.get("current_probability"),
        "previous_probability": signal.get("previous_probability"),
        "delta_points": signal.get("delta_points") or 0,
        "question": signal.get("question"),
        "source_url": signal.get("url") or signal.get("source_url"),
        "trigger_type": signal.get("trigger_type"),
        "window": signal.get("window"),
        "volume_24h": signal.get("volume_24h"),
        "liquidity": signal.get("liquidity"),
        "editorial_score": signal.get("editorial_score"),
        "source": signal.get("source"),
        "category": signal.get("category"),
        "cluster_key": signal.get("cluster_key"),
        "event_id": signal.get("event_id") or signal.get("eventId"),
        "event_slug": signal.get("event_slug") or signal.get("eventSlug"),
        "event_title": signal.get("event_title") or signal.get("eventTitle"),
        "event_thinking": signal.get("event_thinking"),
        "qualified_event_branches": signal.get("qualified_event_branches") or signal.get("qualifiedEventBranches") or [],
        "story_url": f"stories/{slug}.html",
        "status": "draft",
        "lifecycle_status": decision.lifecycle_status,
        "lifecycle_action": decision.action,
        "lifecycle_reasons": decision.reason_codes,
        "movement_episode_key": signal.get("movement_episode_key") or signal.get("movementEpisodeKey"),
        "relevant_volume": signal.get("relevant_volume") or signal.get("relevantVolume"),
        "volume_window": signal.get("volume_window") or signal.get("volumeWindow"),
        "source_key": signal.get("source_key") or signal.get("sourceKey"),
        "activity_value": signal.get("activity_value") or signal.get("activityValue"),
        "activity_unit": signal.get("activity_unit") or signal.get("activityUnit"),
        "top_of_book_depth_dollars": signal.get("top_of_book_depth_dollars") or signal.get("book_depth_dollars") or signal.get("bookDepthRaw"),
        "liquidity_unit": signal.get("liquidity_unit") or signal.get("liquidityUnit"),
        "evidence_provider": signal.get("evidence_provider") or signal.get("evidenceProvider"),
        "source_public_contract": signal.get("source_public_contract") or signal.get("sourcePublicContract"),
        "qualification_reason": signal.get("qualification_reason") or signal.get("qualificationReason"),
        "gate_version": signal.get("gate_version") or signal.get("gateVersion"),
        "source_relative_quality": signal.get("source_relative_quality") or signal.get("sourceRelativeQuality"),
    })
    existing = dict(getattr(decision, "existing_story", None) or {})
    for field in (
        "created_at", "first_published_at", "published_at", "last_refreshed_at",
        "last_requalified_at", "last_rewritten_at", "expires_at", "next_review_at",
    ):
        if existing.get(field) not in (None, ""):
            story[field] = existing[field]
    story.setdefault("created_at", utc_now())
    if not str(story.get("caveat") or "").strip():
        story["caveat"] = (
            "Market-implied probability is not certainty; conditions can change quickly."
        )
    return story


def _dedupe_story_memory(stories: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Prefer fresh, contract-safe copy over later carry-forward duplicates."""
    output: list[dict[str, Any]] = []
    index_by_key: dict[str, int] = {}
    removed = 0
    for story in stories:
        key = str(story.get("signal_id") or story.get("signalId") or story.get("story_id") or "").strip()
        if not key or key not in index_by_key:
            if key:
                index_by_key[key] = len(output)
            output.append(story)
            continue
        removed += 1
        existing_index = index_by_key[key]
        existing = output[existing_index]
        if _existing_copy_needs_editorial_rewrite(existing) and not _existing_copy_needs_editorial_rewrite(story):
            output[existing_index] = story
    return output, removed


def _merge_public_story_inventory(
    current_rows: list[dict[str, Any]],
    active_stories: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Prefer current evidence without erasing another window's live shelf."""
    current_market_windows = {
        (
            str(row.get("market_id") or row.get("marketId") or "").strip(),
            str(row.get("window") or "").strip().lower(),
        )
        for row in current_rows
        if str(row.get("market_id") or row.get("marketId") or "").strip()
    }
    merged = [dict(row) for row in current_rows]
    merged.extend(
        dict(story)
        for story in active_stories
        if (
            str(story.get("market_id") or story.get("marketId") or "").strip(),
            str(story.get("window") or "").strip().lower(),
        )
        not in current_market_windows
    )
    return _dedupe_story_memory(merged)[0]


def _restore_active_public_story_memory(
    conn: sqlite3.Connection,
    current_stories: list[dict[str, Any]],
    config: dict[str, Any] | None = None,
    *,
    require_editorial_judge: bool = False,
) -> list[dict[str, Any]]:
    """Restore every unexpired approved DB story before homepage allocation."""
    memory = [
        dict(story)
        for story in current_stories
        if _story_identity_matches_window(story)
    ]
    existing_story_ids = {
        str(story.get("story_id") or story.get("storyId") or "").strip()
        for story in memory
        if str(story.get("story_id") or story.get("storyId") or "").strip()
    }
    memory.extend(
        story
        for story in _load_memory_stories(
            conn,
            existing_story_ids,
            config,
            require_editorial_judge=require_editorial_judge,
        )
        if _story_identity_matches_window(story)
    )
    return _dedupe_story_memory(memory)[0]


def _merge_exact_event_identity(
    current: dict[str, Any],
    story: dict[str, Any] | None,
) -> dict[str, Any]:
    """Restore packet-grounded event identity without replacing live facts."""
    hydrated = dict(current)
    if not story:
        return hydrated
    for key in (
        "event_id", "eventId",
        "event_slug", "eventSlug",
        "event_title", "eventTitle",
    ):
        if hydrated.get(key) in (None, "") and story.get(key) not in (None, ""):
            hydrated[key] = story[key]
    return hydrated


def _ensure_public_copy_safety(
    story: dict[str, Any],
    signal: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Replace unresolved legacy copy with the factual final cascade tier."""
    if not _existing_copy_needs_editorial_rewrite(story):
        return story, False
    replacement = build_raw_story(signal).to_dict()
    for field in (
        "story_id", "first_published_at", "published_at", "last_refreshed_at",
        "last_requalified_at", "expires_at", "next_review_at",
    ):
        if story.get(field) not in (None, ""):
            replacement[field] = story[field]
    replacement["lifecycle_status"] = story.get("lifecycle_status") or "published_developing"
    replacement["lifecycle_action"] = "quality_rewrite"
    replacement["lifecycle_reasons"] = [
        "final_public_copy_safety_rewrite",
        *list(story.get("lifecycle_reasons") or []),
    ]
    fingerprint = (
        signal.get("evidence_fingerprint")
        or story.get("evidence_fingerprint")
        or evidence_fingerprint({"_raw_signal": signal})[0]
    )
    replacement.update({
        "writer_provider": "deterministic",
        "writer_model": "rule_based_v2",
        "writer_tier": "deterministic_raw",
        "writer_generated_at": utc_now(),
        "writer_reused": False,
        "source_signal_id": signal.get("signal_id") or story.get("signal_id"),
        "evidence_fingerprint": fingerprint,
        "fallback_reason": "final_public_copy_safety_rewrite",
    })
    return replacement, True


def _public_story_pages(stories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Story-detail pages are intentionally outside the public product."""
    return []


def job_extract_features(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Extract and persist features for all active markets."""
    config = config or {}
    close_conn = conn is None
    if conn is None:
        from .config import get_db_path
        conn = connect(get_db_path(config))

    rows = conn.execute(
        "SELECT market_id FROM markets WHERE status = 'active'"
    ).fetchall()

    extracted = 0
    for row in rows:
        try:
            features = build_market_feature_vector(conn, row["market_id"], feature_version=FEATURE_VERSION)
            persist_features(conn, "market", row["market_id"], FEATURE_VERSION, features)
            extracted += 1
        except Exception:
            pass

    if close_conn:
        conn.commit()
        conn.close()
    return {"markets_processed": len(rows), "features_extracted": extracted}


def job_event_thinking_layer(
    config: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Build exact event-first packets and tiny cache rows."""
    config = config or {}
    if not config.get("event_thinking_enabled", True):
        return {"enabled": False, "events": 0, "packets": 0, "heisenberg_candidates": 0}

    close_conn = conn is None
    if conn is None:
        from .config import get_db_path
        conn = connect(get_db_path(config))

    try:
        configured_sources = {
            str(source).strip().lower()
            for source in config.get("sources", ["polymarket", "kalshi"])
        }
        sources = [source for source in ("polymarket", "kalshi") if source in configured_sources]
        min_activity = _bounded_number(
            config, "event_thinking_min_activity", 10_000, 0, 1_000_000_000
        )
        kalshi_min_activity = _bounded_number(
            config,
            "event_thinking_kalshi_min_activity",
            float(config.get("kalshi_min_book_depth_dollars", 1_000)),
            0,
            1_000_000_000,
        )
        row_limit = int(_bounded_number(
            config, "event_thinking_row_limit", _EVENT_THINKING_DEFAULT_ROW_LIMIT, 1, 10_000
        ))
        event_limit = int(_bounded_number(
            config, "event_thinking_event_limit", _EVENT_THINKING_DEFAULT_EVENT_LIMIT, 1, 1_000
        ))
        branch_limit = int(_bounded_number(
            config, "event_thinking_branch_limit", _EVENT_THINKING_DEFAULT_BRANCH_LIMIT, 1, 32
        ))
        rows_by_source, load_telemetry = _load_persisted_event_rows(
            conn,
            sources=sources,
            row_limit=row_limit,
            event_limit=event_limit,
            branch_limit=branch_limit,
            seed_scan_limit=int(_bounded_number(
                config,
                "event_thinking_seed_scan_limit",
                _EVENT_THINKING_DEFAULT_SEED_SCAN_LIMIT,
                100,
                50_000,
            )),
            time_budget_seconds=_bounded_number(
                config,
                "event_thinking_time_budget_seconds",
                _EVENT_THINKING_DEFAULT_TIME_BUDGET_SECONDS,
                0.25,
                30.0,
            ),
            polymarket_min_activity=min_activity,
            kalshi_min_activity=kalshi_min_activity,
        )
        packets = []
        for source, persisted_rows in rows_by_source.items():
            if not persisted_rows:
                continue
            payload_rows = [_event_payload_market(row) for row in persisted_rows]
            packet_rows = build_event_packets(
                {"events": [], "markets": payload_rows},
                min_activity=kalshi_min_activity if source == "kalshi" else min_activity,
                limit=None,
            )
            market_id_by_slug = {
                _event_working_slug(row): str(row.get("market_id") or "")
                for row in persisted_rows
            }
            for packet in packet_rows:
                branches = [
                    replace(
                        branch,
                        market_id=market_id_by_slug.get(branch.slug, branch.market_id),
                    )
                    for branch in packet.branches
                ]
                packets.append(replace(packet, branches=branches))

        packets.sort(
            key=lambda packet: (
                packet.publish,
                packet.confidence,
                packet.best_branch.activity if packet.best_branch else 0,
                packet.event_market_count,
            ),
            reverse=True,
        )
        packet_limit = int(_bounded_number(
            config, "event_thinking_limit", 0, 0, 5_000
        ))
        if packet_limit > 0:
            packets = packets[:packet_limit]
        config["_event_thinking_runtime_packets"] = packets
        config["_event_thinking_packets"] = [p.to_packet() for p in packets]
        config["_event_thinking_markets"] = []

        persist_event_cache(
            conn,
            packets,
            heisenberg_market_ids=set(),
        )
        updated_signals = apply_event_decisions_to_signals(conn, packets)
        if close_conn:
            conn.commit()
        return {
            "enabled": True,
            "events": len(packets),
            "data_source": "persisted_current_market_state",
            "sources": {
                source: len(rows) for source, rows in rows_by_source.items()
            },
            "raw_markets_seen": load_telemetry.get("working_rows", 0),
            "event_working_markets": load_telemetry.get("working_rows", 0),
            "load": load_telemetry,
            "load_complete": not load_telemetry.get("timed_out", False),
            "load_timed_out_sources": load_telemetry.get("timed_out_sources", []),
            "load_empty_sources": load_telemetry.get("empty_sources", []),
            "packets": len(packets),
            "publishable_packets": sum(1 for p in packets if p.publish),
            "heisenberg_candidates": 0,
            "heisenberg_budget": 0,
            "signals_enriched": updated_signals,
            "families": _count_packet_attr(packets, "family"),
            "routes": _count_packet_attr(packets, "route"),
        }
    finally:
        if close_conn:
            conn.close()


def _existing_market_ids(conn: sqlite3.Connection, market_ids: list[str]) -> set[str]:
    ids = sorted({market_id for market_id in market_ids if market_id})
    if not ids:
        return set()
    found: set[str] = set()
    for i in range(0, len(ids), 900):
        chunk = ids[i:i + 900]
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT market_id FROM markets WHERE market_id IN ({placeholders})",
            chunk,
        ).fetchall()

        found.update(str(row["market_id"]) for row in rows)
    return found


def _count_packet_attr(packets: list[Any], attr: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for packet in packets:
        key = str(getattr(packet, attr, "unknown"))
        counts[key] = counts.get(key, 0) + 1
    return counts


def job_market_intel_lifecycle(
    config: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Write checked-or-skipped coverage for official PMN windows."""
    config = config or {}
    close_conn = conn is None
    if conn is None:
        conn = connect(get_db_path(config))
    try:
        # The historical Heisenberg cache is retained only for rollback. Active
        # lifecycle evidence is Gamma-native plus official CLOB 6h history.
        cached_state_refresh = {"enabled": False, "reason": "polymarket_only_production"}
        raw_six_hour_limit = config.get("polymarket_clob_history_max_candidates", 0)
        try:
            parsed_six_hour_limit = int(raw_six_hour_limit or 0)
        except (TypeError, ValueError):
            parsed_six_hour_limit = 0
        def bounded_int(key: str, default: int, minimum: int, maximum: int) -> int:
            try:
                return max(minimum, min(int(config.get(key, default)), maximum))
            except (TypeError, ValueError):
                return default
        report = run_market_intel_lifecycle(
            conn,
            # Zero/negative means complete production evaluation after the
            # deterministic lifecycle and owner-money prefilter.
            six_hour_max_candidates=parsed_six_hour_limit or None,
            six_hour_concurrency=bounded_int("polymarket_clob_history_concurrency", 4, 1, 4),
            six_hour_request_timeout_seconds=bounded_int("polymarket_clob_history_timeout_seconds", 12, 5, 30),
            six_hour_retries=bounded_int("polymarket_clob_history_retries", 1, 0, 3),
            six_hour_failure_circuit_threshold=bounded_int(
                "polymarket_clob_history_failure_circuit_threshold", 8, 1, 32
            ),
            six_hour_runtime_budget_seconds=bounded_int(
                "lifecycle_six_hour_runtime_budget_seconds", 8 * 60, 30, 30 * 60
            ),
            # Production supplies the bounds; the library default stays
            # unbounded so other callers keep their current behavior.
            low_money_scan_state_write_budget=bounded_int(
                "lifecycle_low_money_scan_state_write_budget", 10_000, 0, 1_000_000
            )
            or None,
            runtime_budget_seconds=bounded_int(
                "lifecycle_runtime_budget_seconds", 24 * 60, 0, 6 * 60 * 60
            )
            or None,
            # Never commit a transaction owned by a caller that supplied conn.
            commit_interval_markets=(
                bounded_int("lifecycle_commit_interval_markets", 5_000, 0, 1_000_000)
                or None
            ) if close_conn else None,
            out_dir=get_out_dir(config),
        )
        kalshi_report: dict[str, Any] = {"enabled": False, "reason": "kalshi_shadow_disabled"}
        kalshi_overlap_guard: dict[str, Any] = {"enabled": False, "reason": "kalshi_public_disabled"}
        configured_sources = {str(source).strip().lower() for source in config.get("sources", [])}
        if config.get("kalshi_shadow_enabled", False) and "kalshi" in configured_sources:
            # Kalshi is source-bound throughout. Public eligibility is still
            # blocked unless the explicit source contract and overlap guard are
            # both enabled for this combined candidate/production cycle.
            from ..market_intel.kalshi_lifecycle import run_kalshi_market_intel_lifecycle
            kalshi_report = run_kalshi_market_intel_lifecycle(
                conn,
                min_book_depth_dollars=float(config.get("kalshi_min_book_depth_dollars", 1_000)),
                min_contract_volume_24h=float(config.get("kalshi_min_contract_volume_24h", 500)),
                max_candidates_per_window=int(config.get("kalshi_max_candidates_per_window", 1_000)),
                public_candidate_enabled=bool(config.get("kalshi_public_enabled", False)),
                consolidated_history_enabled=bool(config.get("kalshi_consolidated_candles_enabled", False)),
                legacy_history_concurrency=int(config.get("kalshi_legacy_history_concurrency", 3)),
            )
            kalshi_report["enabled"] = True
            if config.get("kalshi_public_enabled", False):
                from ..cross_venue.runtime_guard import refresh_kalshi_overlap_guard
                kalshi_overlap_guard = {"enabled": True, **refresh_kalshi_overlap_guard(conn)}
        if close_conn:
            conn.commit()
        lifecycle_status = str(report.get("status") or "ok").lower()
        return {
            "status": lifecycle_status,
            "total_active_markets": report.get("total_active_markets", 0),
            # Surface lifecycle completeness so the runner can reject a
            # degraded/cached scan explicitly instead of inferring health.
            "scan_complete": bool(report.get("scan_complete", True)),
            "degraded": bool(report.get("degraded", False)),
            "degraded_reason": report.get("degraded_reason"),
            "lifecycle_status": report.get("status", "ok"),
            "cached_ledger_rows": report.get("cached_ledger_rows"),
            "cached_ledger": report.get("cached_ledger", {}),
            "runtime": report.get("runtime", {}),
            "scan_state": report.get("scan_state", {}),
            "windows": report.get("windows", {}),
            "six_hour": report.get("six_hour", {}),
            "cached_state_refresh": cached_state_refresh,
            "kalshi_shadow": kalshi_report,
            "kalshi_overlap_guard": kalshi_overlap_guard,
            "path": report.get("path"),
        }
    finally:
        if close_conn:
            conn.close()


def _attach_event_thinking_context(
    candidates: list[dict[str, Any]],
    packets: list[Any] | None,
) -> int:
    """Attach compact event reasoning to canonical publisher candidates."""
    by_market: dict[str, tuple[Any, Any]] = {}
    for packet in packets or []:
        for branch in getattr(packet, "branches", []) or []:
            market_id = str(getattr(branch, "market_id", "") or "")
            if market_id:
                by_market.setdefault(market_id, (packet, branch))

    matched = 0
    for candidate in candidates:
        match = by_market.get(str(candidate.get("market_id") or ""))
        if match is None:
            continue
        packet, branch = match
        candidate["event_thinking"] = {
            "event_id": getattr(packet, "event_id", None),
            "event_slug": getattr(packet, "event_slug", None),
            "event_title": getattr(packet, "event_title", None),
            "event_family": getattr(packet, "family", None),
            "route_suggestion": getattr(packet, "route", None),
            "event_label": getattr(packet, "event_label", None),
            "short_label": getattr(packet, "short_label", None),
            "headline_suggestion": getattr(packet, "headline", None),
            "summary_suggestion": getattr(packet, "summary", None),
            "reasoning": getattr(packet, "reasoning", None),
            "confidence": getattr(packet, "confidence", None),
            "dedupe_key": getattr(packet, "dedupe_key", None),
            "branch_market_id": getattr(branch, "market_id", None),
            "branch_label": getattr(branch, "branch_label", None),
            "branch_probability": getattr(branch, "probability", None),
            "event_market_count": getattr(packet, "event_market_count", None),
        }
        matched += 1
    return matched


def job_apply_event_thinking_decisions(
    config: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Apply in-memory event decisions to signal rows created later in the cycle."""
    config = config or {}
    packets = config.get("_event_thinking_runtime_packets")
    if not packets:
        return {"enabled": bool(config.get("event_thinking_enabled", True)), "signals_enriched": 0}
    close_conn = conn is None
    if conn is None:
        from .config import get_db_path
        conn = connect(get_db_path(config))
    try:
        updated = apply_event_decisions_to_signals(
            conn,
            packets,
            lookback_hours=max(1, int(config.get("curation_lookback_hours", 2))),
        )
        if close_conn:
            conn.commit()
        return {"enabled": True, "signals_enriched": updated}
    finally:
        if close_conn:
            conn.close()


def log_prediction(
    conn: sqlite3.Connection,
    stage: str,
    signal_id: str | None = None,
    story_id: str | None = None,
    market_id: str | None = None,
    feature_version: str | None = None,
    model_version: str | None = None,
    prompt_version: str | None = None,
    input_data: dict[str, Any] | None = None,
    output_data: dict[str, Any] | None = None,
    decision: dict[str, Any] | None = None,
) -> None:
    """Write a prediction log row for traceability."""
    conn.execute(
        """
        INSERT INTO prediction_logs (
            ts, signal_id, story_id, market_id, stage,
            feature_version, model_version, prompt_version,
            input_json, output_json, decision_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            utc_now(),
            signal_id,
            story_id,
            market_id,
            stage,
            feature_version,
            model_version,
            prompt_version,
            json_dumps(input_data or {}),
            json_dumps(output_data or {}),
            json_dumps(decision or {}),
        ),
    )


def job_curate_signals_gen2(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Gen 2 curation with hybrid ranker and prediction logging."""
    config = config or {}
    close_conn = conn is None
    if conn is None:
        from .config import get_db_path
        conn = connect(get_db_path(config))

    try:
        lookback_hours = max(1, int(config.get("curation_lookback_hours", 2)))
        conn.execute(
            "UPDATE signals SET status = 'candidate' WHERE status = 'curated' "
            "AND datetime(detected_at) >= datetime('now', ?)",
            (f"-{lookback_hours} hours",),
        )

        # Get candidate signals with market info
        rows = conn.execute("""
            SELECT s.*, m.question, m.category, m.source, m.url AS source_url, m.slug
            FROM signals s
            LEFT JOIN markets m ON m.market_id = s.market_id
            WHERE s.status = 'candidate'
              AND datetime(s.detected_at) >= datetime('now', ?)
            ORDER BY s.detected_at DESC
        """, (f"-{lookback_hours} hours",)).fetchall()

        # Score deterministically first
        from ..curation.scoring import _score_single
        from ..curation.policy import load_policy
        policy = load_policy()
        scored = [_score_single(r, policy) for r in rows]

        # Apply hybrid ranker if available
        try:
            scored = rank_signals_hybrid(conn, rows)
            ranker_used = any("learned" in (sig.get("reason_codes") or []) for sig in scored)
        except Exception:
            scored = rank_signals(scored, top_n=50)
            ranker_used = False

        update_signal_scores_in_db(conn, scored)
        buckets = diversify_by_cluster(scored)

        for sig in buckets["lead"] + buckets["hot"] + buckets["sharp"]:
            conn.execute(
                "UPDATE signals SET status = 'curated' WHERE signal_id = ?",
                (sig["signal_id"],),
            )

        # Log predictions for lead stories
        for sig in buckets["lead"][:3]:
            log_prediction(
                conn,
                stage="curation",
                signal_id=sig.get("signal_id"),
                market_id=sig.get("market_id"),
                feature_version=FEATURE_VERSION,
                model_version="ranker_hybrid_v1" if ranker_used else "ranker_rule_v1",
                decision={
                    "publish": True,
                    "section": "lead" if sig in buckets["lead"] else "hot",
                    "score": sig.get("score"),
                    "reason_codes": list(sig.get("reason_codes") or []),
                    "breakdown": sig.get("breakdown") or {},
                },
            )

        if close_conn:
            conn.commit()
        return {
            "scored": len(scored),
            "lead": len(buckets["lead"]),
            "hot": len(buckets["hot"]),
            "sharp": len(buckets["sharp"]),
            "browse": len(buckets["browse"]),
            "ranker_used": ranker_used,
        }
    finally:
        if close_conn:
            conn.close()


def _background_window_state_deltas(
    conn: sqlite3.Connection,
    *,
    windows: list[str],
    min_activity: float,
) -> list[dict[str, Any]]:
    """Use background-computed official-window state as long-window signal input.

    This prevents full website cycles from making synchronous Heisenberg calls for
    markets that the candle queue already checked and computed.
    """
    if not windows:
        return []
    placeholders = ",".join("?" for _ in windows)
    rows = conn.execute(
        f"""
        SELECT ws.market_id, m.source, m.question, m.category, m.slug,
               ws.window, ws.current_probability, ws.previous_probability,
               ws.delta_points, ws.provider, ws.confidence, ws.checked_at,
               ws.volume_window, ws.volume_24h,
               COALESCE(ws.liquidity, s.liquidity) AS liquidity
        FROM market_window_state ws
        JOIN markets m ON m.market_id = ws.market_id
        LEFT JOIN (
            SELECT market_id, MAX(observed_at) AS max_obs
            FROM market_snapshots GROUP BY market_id
        ) latest ON latest.market_id = m.market_id
        LEFT JOIN market_snapshots s
          ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs
        WHERE ws.window IN ({placeholders})
          AND COALESCE(ws.is_public_candidate, 0) = 1
          AND ws.current_probability IS NOT NULL
          AND ws.previous_probability IS NOT NULL
          AND ws.delta_points IS NOT NULL
          AND lower(m.source) LIKE '%poly%'
          AND COALESCE(m.closed, 0) = 0
          AND COALESCE(m.archived, 0) = 0
          AND COALESCE(m.active, 1) != 0
        ORDER BY abs(ws.delta_points) DESC, COALESCE(s.volume_24h, 0) DESC
        """,
        tuple(windows),
    ).fetchall()
    deltas: list[dict[str, Any]] = []
    for r in rows:
        row = dict(r)
        volume_24h = _safe_float(row.get("volume_24h"))
        volume_window = _safe_float(row.get("volume_window"))
        liquidity = _safe_float(row.get("liquidity"))
        activity = max(volume_window or 0.0, volume_24h or 0.0, liquidity or 0.0)
        if activity < min_activity:
            continue
        signal = {
            "window": row.get("window"),
            "delta_points": row.get("delta_points"),
            "volume_24h": volume_24h,
            "volume_window": volume_window,
            "liquidity": liquidity,
            "trigger_type": "long_window_repricing",
        }
        if not is_public_movement(signal):
            continue
        deltas.append({
            "market_id": row.get("market_id"),
            "source": row.get("source") or "Polymarket",
            "question": row.get("question"),
            "category": row.get("category"),
            "slug": row.get("slug"),
            "window": row.get("window"),
            "current_probability": _safe_float(row.get("current_probability")),
            "previous_probability": _safe_float(row.get("previous_probability")),
            "prior_probability": _safe_float(row.get("previous_probability")),
            "delta_points": _safe_float(row.get("delta_points")),
            "volume_24h": volume_24h,
            "volume_window": volume_window,
            "relevant_volume": volume_window or volume_24h,
            "liquidity": liquidity,
            "observed_at": row.get("checked_at") or utc_now(),
            "trigger_type": "long_window_repricing",
            "history_provider": row.get("provider") or "heisenberg_precomputed",
            "coverage_status": "checked",
        })
    return deltas


def job_detect_heisenberg_long_window_signals(
    config: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Detect 3d+ movement signals from Heisenberg, not local snapshots.

    This job is intentionally bounded. It scans only already-tracked,
    high-activity Polymarket rows so PMN gets long-memory headlines without
    filling the VPS or spending calls on irrelevant markets.
    """
    # Dormant rollback-only path. Imports are deliberately local so loading the
    # production jobs module cannot initialize or call Heisenberg.
    from ..history.heisenberg_moves import scan_long_window_candidates
    from ..history.provider import get_history_provider
    from ..market_intel.lifecycle import select_due_long_window_markets

    config = config or {}
    if not config.get("heisenberg_long_history_enabled", True):
        return {"enabled": False, "markets_checked": 0, "signals": 0}

    close_conn = conn is None
    if conn is None:
        from .config import get_db_path
        conn = connect(get_db_path(config))

    try:
        min_activity = float(config.get("heisenberg_long_history_min_activity", 50_000))
        windows = config.get("heisenberg_long_history_windows") or ["7d", "30d"]
        if isinstance(windows, str):
            windows = [w.strip() for w in windows.split(",") if w.strip()]
        provider = get_history_provider(conn=conn, prefer="hybrid")
        heisenberg_available = bool(getattr(provider, "external", provider).is_available())
        if heisenberg_available:
            limit = int(config.get("heisenberg_event_budget", config.get("heisenberg_long_history_market_limit", 50)))
        else:
            limit = int(config.get("cached_long_history_market_limit", 1000))

        event_markets = config.get("_event_thinking_markets")
        due_markets = select_due_long_window_markets(conn, limit=limit)
        if due_markets:
            markets = due_markets
        elif isinstance(event_markets, list) and event_markets:
            markets = [dict(row) for row in event_markets[:limit] if isinstance(row, dict)]
        else:
            rows = conn.execute(
                """
                SELECT m.market_id, m.source, m.source_market_id, m.slug, m.question,
                       m.category, m.raw_json, s.probability, s.volume_24h, s.liquidity
                FROM markets m
                INNER JOIN (
                    SELECT market_id, MAX(observed_at) AS max_obs
                    FROM market_snapshots GROUP BY market_id
                ) latest ON latest.market_id = m.market_id
                LEFT JOIN market_snapshots s
                  ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs
                WHERE lower(m.source) LIKE '%poly%'
                  AND max(COALESCE(s.volume_24h, 0), COALESCE(s.liquidity, 0)) >= ?
                  AND m.status = 'active'
                ORDER BY max(COALESCE(s.volume_24h, 0), COALESCE(s.liquidity, 0)) DESC
                LIMIT ?
                """,
                (min_activity, limit),
            ).fetchall()
            markets = [dict(r) for r in rows]
        background_deltas = _background_window_state_deltas(conn, windows=list(windows), min_activity=min_activity)
        candidates = []
        deltas = list(background_deltas)
        if not deltas and config.get("heisenberg_sync_fallback_enabled", False):
            candidates = scan_long_window_candidates(provider, markets, windows=list(windows))
            for candidate in candidates:
                delta = candidate.as_signal_stub()
                delta["previous_probability"] = candidate.previous_probability
                delta["prior_probability"] = candidate.previous_probability
                deltas.append(delta)
        fallback_deltas = []
        if not deltas and not heisenberg_available and config.get("polymarket_cached_long_fields_fallback", True):
            fallback_deltas = _cached_polymarket_long_deltas(markets, windows=list(windows), min_activity=min_activity)
            deltas.extend(fallback_deltas)
        evidence_written = 0
        for delta in deltas:
            evidence = upsert_movement_evidence(conn, delta)
            if evidence.get("market_id") and evidence.get("window"):
                evidence_written += 1
        from ..signals.triggers import detect_triggers, upsert_signal
        signals = detect_triggers(deltas, conn=conn)
        for sig in signals:
            upsert_signal(conn, sig)

        if close_conn:
            conn.commit()
        return {
            "enabled": True,
            "markets_checked": len(markets),
            "candidates": len(candidates),
            "background_window_state_deltas": len(background_deltas),
            "cached_fallback_deltas": len(fallback_deltas),
            "signals": len(signals),
            "movement_evidence_written": evidence_written,
            "windows": list(windows),
            "provider": "heisenberg",
            "heisenberg_available": heisenberg_available,
        }
    finally:
        if close_conn:
            conn.close()


def _cached_polymarket_long_deltas(
    markets: list[dict[str, Any]],
    windows: list[str],
    min_activity: float,
) -> list[dict[str, Any]]:
    """Use Polymarket's own long-window change fields as a dev/demo fallback.

    This is not a replacement for Heisenberg candles. It exists so PMN can
    surface real long-window repricing on localhost when credentials are not
    present, while production can keep using Heisenberg for exact candles.
    """
    deltas: list[dict[str, Any]] = []
    field_map = {
        "7d": ("oneWeekPriceChange", "volume1wk"),
        "30d": ("oneMonthPriceChange", "volume1mo"),
    }
    for market in markets:
        raw = _decode_raw_market(market.get("raw_json"))
        if not raw:
            continue
        current = _safe_float(market.get("probability"))
        if current is None:
            current = _probability_from_raw(raw)
        if current is None:
            continue
        if 0 <= current <= 1:
            current *= 100.0
        liquidity = _safe_float(market.get("liquidity")) or _safe_float(raw.get("liquidity"))
        for window, (change_field, volume_field) in field_map.items():
            if window not in windows:
                continue
            change = _safe_float(raw.get(change_field))
            if change is None:
                continue
            delta_points = round(change * 100.0 if abs(change) <= 1 else change, 2)
            volume_window = _safe_float(raw.get(volume_field))
            volume_24h = _safe_float(raw.get("volume24hr") or raw.get("volume24h") or market.get("volume_24h"))
            activity_volume = volume_window if volume_window is not None else volume_24h
            if max(activity_volume or 0.0, liquidity or 0.0) < min_activity:
                continue
            gate = WINDOW_GATES.get(window)
            if gate is None or abs(delta_points) < gate.public_delta:
                continue
            previous = round(current - delta_points, 2)
            if previous < 0 or previous > 100 or current < 0 or current > 100:
                continue
            deltas.append({
                "market_id": market["market_id"],
                "source": market.get("source") or "Polymarket",
                "window": window,
                "current_probability": round(current, 2),
                "previous_probability": previous,
                "delta_points": delta_points,
                "volume_24h": volume_24h,
                "volume_window": volume_window,
                "liquidity": liquidity,
                "observed_at": utc_now(),
                "history_provider": "polymarket_cached_fields",
            })
    return deltas


def _decode_raw_market(raw_json: Any) -> dict[str, Any]:
    if isinstance(raw_json, dict):
        return raw_json
    if not raw_json:
        return {}
    try:
        parsed = json.loads(str(raw_json))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _probability_from_raw(raw: dict[str, Any]) -> float | None:
    raw_prices = raw.get("outcomePrices")
    if isinstance(raw_prices, str):
        try:
            raw_prices = json.loads(raw_prices)
        except Exception:
            raw_prices = []
    if isinstance(raw_prices, list) and raw_prices:
        return _safe_float(raw_prices[0])
    return _safe_float(raw.get("lastTradePrice") or raw.get("bestBid") or raw.get("bestAsk"))


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _top_story_inventory_rows(rows: list[dict[str, Any]], *, per_source_limit: int = 32) -> list[dict[str, Any]]:
    """Keep a bounded verified lead pool outside the editorial write shortlist.

    The writer intentionally receives only a few representatives per window,
    but Top Story must still be able to select the most consequential current
    short-window movement.  Source pools are ranked independently so Kalshi
    contracts are never compared directly with Polymarket USD volume.  The
    frontend remains the final source-aware hero gate.
    """
    grouped: dict[str, list[dict[str, Any]]] = {"polymarket": [], "kalshi": []}
    for raw in rows:
        row = dict(raw)
        window = canonical_window(row)
        if window not in {"1h", "6h", "24h"}:
            continue
        source = str(row.get("source") or "").lower()
        key = "kalshi" if "kalshi" in source else "polymarket" if "poly" in source else ""
        if not key:
            continue
        delta = abs(_safe_float(row.get("delta_points")) or 0.0)
        if key == "kalshi":
            contracts = _safe_float(row.get("activity_value") or row.get("activityValue")) or 0.0
            depth = _safe_float(row.get("top_of_book_depth_dollars") or row.get("bookDepthRaw")) or 0.0
            if delta < 20.0 or contracts < 1_000.0 or depth < 2_000.0:
                continue
        else:
            volume = _safe_float(row.get("relevant_volume") or row.get("relevantVolume") or row.get("volume_24h")) or 0.0
            if delta < 20.0 or volume < 100_000.0:
                continue
        grouped[key].append(row)

    def rank_polymarket(row: dict[str, Any]) -> tuple[float, float, float]:
        return (
            _safe_float(row.get("relevant_volume") or row.get("relevantVolume") or row.get("volume_24h")) or 0.0,
            abs(_safe_float(row.get("delta_points")) or 0.0),
            _safe_float(row.get("editorial_score")) or 0.0,
        )

    def rank_kalshi(row: dict[str, Any]) -> tuple[float, float, float]:
        contracts = _safe_float(row.get("activity_value") or row.get("activityValue")) or 0.0
        depth = _safe_float(row.get("top_of_book_depth_dollars") or row.get("bookDepthRaw")) or 0.0
        return (
            (contracts / 500.0) + (depth / 1_000.0),
            abs(_safe_float(row.get("delta_points")) or 0.0),
            _safe_float(row.get("editorial_score")) or 0.0,
        )

    return [
        *sorted(grouped["polymarket"], key=rank_polymarket, reverse=True)[:per_source_limit],
        *sorted(grouped["kalshi"], key=rank_kalshi, reverse=True)[:per_source_limit],
    ]


def _has_verified_current_window_evidence(row: dict[str, Any]) -> bool:
    """Allow a fresh lifecycle ledger row when compact current-state is absent.

    History compaction can remove a ``market_current_state`` row while its
    current-cycle, exact-window lifecycle evidence remains authoritative. This
    fallback is intentionally narrow: it requires complete checked evidence
    and an active market record, then frontend expiry/public gates run again.
    """
    if str(row.get("coverage_status") or "").lower() != "checked":
        return False
    if canonical_window(row) not in _PUBLIC_MOVEMENT_WINDOWS:
        return False
    if any(row.get(key) is None for key in ("current_probability", "previous_probability", "delta_points")):
        return False
    return (
        bool(row.get("active", True))
        and not bool(row.get("closed", False))
        and not bool(row.get("archived", False))
        and bool(row.get("accepting_orders", row.get("acceptingOrders", True)))
    )


def job_publish_frontend_gen2(config: dict[str, Any] | None = None, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Gen 2 publish with variant generation, quality gate, and prediction logging.

    Hermes can be enabled for bounded story writing. If Hermes is disabled or
    fails, the deterministic rule-based fallback still publishes the cycle.
    """
    config = config or {}
    close_conn = conn is None
    if conn is None:
        from .config import get_db_path
        conn = connect(get_db_path(config))

    writer_config = dict(config)
    writer_config["_ai_log_conn"] = conn
    writer = build_writer(writer_config)
    budget = CycleBudget.from_config(config)
    if len(writer.providers) > 1:
        writer_mode = "provider_cascade"
    elif writer.has_ai_providers:
        writer_mode = "hermes_cli"
    else:
        writer_mode = "rule_based"
    previous_research_flag = os.environ.get("PMN_RESEARCH_FETCH")
    previous_research_max = os.environ.get("PMN_RESEARCH_MAX_FETCHES")
    previous_review_interval = os.environ.get("PMN_STORY_REVIEW_INTERVAL_HOURS")
    research_env = os.environ.get("PMN_RESEARCH_FETCH_ENABLED")
    if research_env is not None and str(research_env).strip() != "":
        research_enabled = str(research_env).strip().lower() in {"1", "true", "yes", "on", "y"}
    else:
        research_enabled = bool(config.get("research_fetch_enabled", True))
    os.environ["PMN_RESEARCH_FETCH"] = "1" if research_enabled else "0"
    os.environ["PMN_RESEARCH_MAX_FETCHES"] = str(config.get("research_max_fetches_per_cycle", 24))
    os.environ["PMN_STORY_REVIEW_INTERVAL_HOURS"] = str(config.get("story_review_interval_hours", 1))
    phase_timings: dict[str, float] = {}
    phase_started = time.perf_counter()

    def mark_phase(name: str) -> None:
        nonlocal phase_started
        now = time.perf_counter()
        phase_timings[name] = round(now - phase_started, 3)
        phase_started = now

    try:
        # The public writing/lifecycle pass consumes only the latest complete
        # checked-window ledger. All-time `signals.status=curated` rows are
        # historical analytics and must never repopulate a current homepage.
        belief_shift_signals = select_belief_shift_candidates(
            conn,
            assign_public=False,
            allow_near_settled=False,
            allowed_source_keys={
                "polymarket",
                *( {"kalshi"} if config.get("kalshi_public_enabled", False)
                   and "kalshi" in {str(source).lower() for source in config.get("sources", [])} else set() ),
            },
        )
        event_thinking_candidates_matched = _attach_event_thinking_context(
            belief_shift_signals,
            config.get("_event_thinking_runtime_packets"),
        )
        event_representatives = select_editorial_event_representatives(belief_shift_signals)
        event_candidates_suppressed = len(belief_shift_signals) - len(event_representatives)
        editorial_signals = select_editorial_window_shortlist(
            event_representatives,
            max_per_window=int(config.get("editorial_max_stories_per_window", 3)),
        )
        event_thinking_shortlist_matched = sum(
            1 for candidate in editorial_signals
            if isinstance(candidate.get("event_thinking"), dict)
        )
        shortlist_candidates_suppressed = len(event_representatives) - len(editorial_signals)
        rows = list(editorial_signals)
        mark_phase("candidate_selection")

        stories: list[dict[str, Any]] = []
        variants_generated = 0
        variants_selected = 0
        quality_failures = 0
        editorial_candidates_omitted = 0
        editorial_omission_reasons: dict[str, int] = {}
        lifecycle_counts: dict[str, int] = {}
        active_story_ids: set[str] = set()
        fresh_story_ids: set[str] = set()
        prepared_rows: list[tuple[dict[str, Any], Any, dict[str, Any] | None]] = []
        batch_packets: list[dict[str, Any]] = []

        # Decide lifecycle and copy reuse before any provider call. This keeps
        # unchanged, ineligible, and retired rows out of paid editorial input.
        for row in rows:
            sig = dict(row)
            if not _public_story_signal(sig):
                continue
            if not is_public_current_market(sig, allow_near_settled=True):
                continue
            if not is_editorial_public_market(sig):
                omission_reason = editorial_exclusion_reason(sig) or "non_editorial_market"
                editorial_omission_reasons[omission_reason] = (
                    editorial_omission_reasons.get(omission_reason, 0) + 1
                )
                editorial_candidates_omitted += 1
                continue

            decision = decide_story_lifecycle(conn, sig, config)
            if decision.existing_story and _existing_copy_needs_editorial_rewrite(decision.existing_story):
                decision = replace(
                    decision,
                    action="quality_rewrite",
                    lifecycle_status="published_developing",
                    should_generate_copy=True,
                    reason_codes=["legacy_copy_below_editorial_contract", *decision.reason_codes],
                )
            lifecycle_counts[decision.action] = lifecycle_counts.get(decision.action, 0) + 1

            packet: dict[str, Any] | None = None
            if decision.homepage_eligible and decision.should_generate_copy:
                packet = build_reporter_packet(sig, conn)
                if (
                    writer.has_ai_providers
                    and not budget.allow_story_generation(decision.action, decision.story_id)
                ):
                    # Budget limits provider spending, never factual coverage.
                    packet["_force_deterministic_raw"] = True
                batch_packets.append(packet)
            prepared_rows.append((sig, decision, packet))

        batch_write = writer.prepare_batch(batch_packets)
        mark_phase("provider_batch")

        for sig, decision, packet in prepared_rows:

            if not decision.homepage_eligible:
                mark_existing_story_state(conn, decision.story_id, decision.lifecycle_status, decision.reason_codes)
                continue

            if not decision.should_generate_copy and decision.existing_story:
                story_data = refresh_story_from_signal(decision.existing_story, sig, decision)
                stories.append(story_data)
                if story_data.get("story_id"):
                    active_story_ids.add(str(story_data["story_id"]))
                log_prediction(
                    conn,
                    stage="story_lifecycle",
                    signal_id=sig.get("signal_id"),
                    story_id=story_data.get("story_id"),
                    market_id=sig.get("market_id"),
                    feature_version=FEATURE_VERSION,
                    model_version="lifecycle_v1",
                    input_data={"signal": sig},
                    output_data=story_data,
                    decision={
                        "action": decision.action,
                        "status": decision.lifecycle_status,
                        "copy_reused": True,
                        "reason_codes": decision.reason_codes,
                    },
                )
                continue

            if packet is None:
                # Defensive path: a copy-generating lifecycle decision must
                # always have been included in the prepared cascade batch.
                packet = build_reporter_packet(sig, conn)
                packet["_force_deterministic_raw"] = True

            approved_story = writer.prepared_public_story(packet)
            if approved_story is None:
                diagnostic_story = writer.write(packet)
                reason = str(
                    diagnostic_story.get("fallback_reason")
                    or diagnostic_story.get("editorial_judge_reason")
                    or "editorial_copy_not_approved"
                )
                editorial_candidates_omitted += 1
                editorial_omission_reasons[reason] = editorial_omission_reasons.get(reason, 0) + 1
                continue

            # The provider draft has already passed deterministic validation
            # and independent adjudication. Do not replace its copy with the
            # legacy deterministic variant generator after that approval.
            base_story = approved_story
            story_id = base_story.get("story_id")
            writer_version = str(base_story.get("writer_model") or "unknown")
            prompt_version = str(base_story.get("editorial_prompt_version") or writer_version)
            story_data = _materialize_approved_story(base_story, sig, decision)
            event_context = packet.get("event") if isinstance(packet.get("event"), dict) else {}
            related_branches = event_context.get("related_branches")
            if isinstance(related_branches, list) and related_branches:
                story_data["related_markets"] = [
                    dict(branch) for branch in related_branches[:5] if isinstance(branch, dict)
                ]
            qualified_branches = event_context.get("qualified_moved_branches")
            if isinstance(qualified_branches, list) and qualified_branches:
                story_data["qualified_event_branches"] = [
                    dict(branch) for branch in qualified_branches[:5] if isinstance(branch, dict)
                ]
            for target, source in (
                ("event_id", "id"),
                ("event_slug", "slug"),
                ("event_title", "title"),
            ):
                if event_context.get(source) not in (None, ""):
                    story_data[target] = event_context[source]
            story_data = apply_story_clocks(story_data, sig, decision, generated_copy=True)

            story = validate_story(Story(story_data))
            if story["valid"]:
                stories.append(story_data)
                if story_data.get("story_id"):
                    active_story_ids.add(str(story_data["story_id"]))
                    fresh_story_ids.add(str(story_data["story_id"]))

                # Log prediction for story generation
                log_prediction(
                    conn,
                    stage="story_generation",
                    signal_id=sig.get("signal_id"),
                    story_id=story_id,
                    market_id=sig.get("market_id"),
                    feature_version=FEATURE_VERSION,
                    model_version="reporter_rule_v2",
                    prompt_version=prompt_version,
                    input_data={"packet": packet},
                    output_data=story_data,
                    decision={
                        "variant_selected": False,
                        "quality_passed": True,
                        "lifecycle_action": decision.action,
                        "lifecycle_status": decision.lifecycle_status,
                        "lifecycle_reason_codes": decision.reason_codes,
                    },
                )
            else:
                # A judge-approved story that fails deterministic validation must
                # never vanish silently: count it, log it, and block the stale
                # memory carry-forward for this story_id so an old evidence
                # frame cannot publish under tonight's signal stats.
                editorial_candidates_omitted += 1
                validation_reason = "story_validation_failed:" + ";".join(
                    story.get("errors") or ["invalid"]
                )[:120]
                editorial_omission_reasons[validation_reason] = (
                    editorial_omission_reasons.get(validation_reason, 0) + 1
                )
                if decision.story_id:
                    active_story_ids.add(str(decision.story_id))
                log_prediction(
                    conn,
                    stage="story_validation",
                    signal_id=sig.get("signal_id"),
                    story_id=decision.story_id,
                    market_id=sig.get("market_id"),
                    feature_version=FEATURE_VERSION,
                    model_version="reporter_rule_v2",
                    prompt_version=prompt_version,
                    input_data={"packet": packet},
                    output_data=story_data,
                    decision={
                        "quality_passed": False,
                        "errors": story.get("errors"),
                        "warnings": story.get("warnings"),
                        "lifecycle_action": decision.action,
                    },
                )

        batch_write["public_omitted"] = editorial_candidates_omitted
        batch_write["public_omission_reasons"] = dict(editorial_omission_reasons)
        mark_phase("story_materialization")
        carry_forward = _load_memory_stories(
            conn,
            active_story_ids,
            config,
            require_editorial_judge=writer.editorial_judge_enabled,
        )
        stories.extend(carry_forward)
        for story in carry_forward:
            if story.get("story_id"):
                active_story_ids.add(str(story["story_id"]))
        if carry_forward:
            lifecycle_counts["carry_forward_memory"] = len(carry_forward)
        stories, memory_duplicates_removed = _dedupe_story_memory(stories)

        archived_stories = archive_stale_stories(
            conn,
            active_story_ids,
            max_age_hours=float(config.get("archive_unselected_after_hours", 48)),
        )
        mark_phase("memory_lifecycle")

        health_rows = [dict(r) for r in conn.execute("SELECT * FROM source_health").fetchall()]

        public_market_ids = {
            _market_id(row)
            for row in [*stories, *editorial_signals]
            if _market_id(row)
        }
        # The bounded Top Story pool is current verified movement evidence,
        # not writer-only inventory. Include it in factual hydration or the
        # later frontend pass will correctly fail closed for lack of a current
        # snapshot and leave the hero empty.
        top_story_inventory = _top_story_inventory_rows(belief_shift_signals)
        public_market_ids.update(
            _market_id(row) for row in top_story_inventory if _market_id(row)
        )
        current_public_facts = _current_facts_for_markets(
            [_current_market_tuple(row) for row in fetch_current_market_rows_for_ids(conn, public_market_ids)],
            public_market_ids,
        )
        public_window_facts = _window_facts_for_markets(
            conn,
            {
                (_market_id(row), _public_window(row))
                for row in [*stories, *editorial_signals, *top_story_inventory]
                if _market_id(row) and _public_window(row)
            },
        )
        mark_phase("fact_hydration")
        public_facts_rebased = 0
        public_missing_current_state = 0

        # Story pages use deterministic article sections, so refresh them at
        # publish time even when lifecycle copy is being reused. The article
        # context pass runs before final headline/body selection so copy is not
        # finalized before research/context exists.
        refreshed_stories: list[dict[str, Any]] = []
        story_quality_filtered = 0
        public_copy_safety_rewrites = 0
        for story_data in stories:
            sig = next((row for row in editorial_signals if row.get("signal_id") == story_data.get("signal_id")), story_data)
            story_data, has_current_state = _rebase_public_market_facts(
                story_data,
                current_public_facts,
                public_window_facts,
            )
            public_facts_rebased += int(has_current_state)
            story_data, safety_rewritten = _ensure_public_copy_safety(story_data, sig)
            public_copy_safety_rewrites += int(safety_rewritten)
            article = build_article_sections(story_data, sig, conn)
            updated_story = apply_article_context_editorial_pass(story_data, article)
            updated_story.update(article)
            updated_story.pop("story_json", None)
            updated_story = apply_story_clocks(
                updated_story,
                sig,
                None,
                # Only stories actually rewritten this cycle may move the
                # rewrite clock; carried-forward or copy-reused stories keep
                # their true last_rewritten_at so freshness telemetry stays honest.
                generated_copy=str(story_data.get("story_id") or "") in fresh_story_ids,
            )
            if not _story_quality_publishable(updated_story):
                # Quality affects copy/placement, never deterministic market
                # availability. Keep a grounded fallback story for every row.
                story_quality_filtered += 1
                updated_story["quality_fallback"] = True
            if _story_has_public_editorial_provenance(
                updated_story,
                require_judge=writer.editorial_judge_enabled,
            ):
                refreshed_stories.append(updated_story)
            else:
                editorial_candidates_omitted += 1
                editorial_omission_reasons["post_context_editorial_provenance_failed"] = (
                    editorial_omission_reasons.get("post_context_editorial_provenance_failed", 0) + 1
                )
        stories = refreshed_stories
        mark_phase("article_context")

        approved_signal_ids = {
            str(story.get("signal_id") or story.get("signalId") or "").strip()
            for story in stories
            if str(story.get("signal_id") or story.get("signalId") or "").strip()
        }
        approved_market_ids = {
            str(story.get("market_id") or story.get("marketId") or "").strip()
            for story in stories
            if str(story.get("market_id") or story.get("marketId") or "").strip()
        }
        public_editorial_signals = [
            row for row in editorial_signals
            if (
                str(row.get("signal_id") or row.get("signalId") or "").strip() in approved_signal_ids
                or str(row.get("market_id") or row.get("marketId") or "").strip() in approved_market_ids
            )
        ]
        rebased_editorial_signals: list[dict[str, Any]] = []
        for row in public_editorial_signals:
            rebased, has_current_state = _rebase_public_market_facts(
                row,
                current_public_facts,
                public_window_facts,
            )
            if not has_current_state:
                public_missing_current_state += 1
                continue
            public_facts_rebased += 1
            rebased_editorial_signals.append(rebased)
        public_editorial_signals = rebased_editorial_signals
        # Current-cycle rows carry the newest evidence. Unexpired provider-
        # approved stories carry the public inventory across hourly editions.
        active_public_story_memory = _restore_active_public_story_memory(
            conn,
            stories,
            config,
            require_editorial_judge=writer.editorial_judge_enabled,
        )
        active_memory_ids = {_market_id(story) for story in active_public_story_memory if _market_id(story)}
        missing_memory_ids = active_memory_ids - set(current_public_facts)
        current_public_facts.update(_current_facts_for_markets(
            [_current_market_tuple(row) for row in fetch_current_market_rows_for_ids(conn, missing_memory_ids)],
            missing_memory_ids,
        ))
        public_window_facts.update(
            _window_facts_for_markets(
                conn,
                {
                    (_market_id(story), _public_window(story))
                    for story in active_public_story_memory
                    if _market_id(story) and _public_window(story)
                },
            )
        )
        rebased_active_memory: list[dict[str, Any]] = []
        for story in active_public_story_memory:
            rebased, has_current_state = _rebase_public_market_facts(
                story,
                current_public_facts,
                public_window_facts,
            )
            if not has_current_state:
                public_missing_current_state += 1
                continue
            public_facts_rebased += 1
            rebased_active_memory.append(rebased)
        active_public_story_memory = rebased_active_memory
        public_inventory_signals = _merge_public_story_inventory(
            list(public_editorial_signals),
            active_public_story_memory,
        )

        # Rejected drafts remain operator telemetry only. The routed/API feed
        # stays current-cycle-only; homepage and window shelves use inventory.
        routed_signals = list(public_editorial_signals)
        allocated = allocate_sections(list(public_editorial_signals))
        allocated["live_moves"] = list(public_editorial_signals)
        allocated["api"] = list(public_editorial_signals)
        allocated["browse"] = list(public_editorial_signals)
        # Window shelves are editorial memory, not a claim that every retained
        # article moved again in this hour. Keep them out of live/lead surfaces.
        allocated["window_inventory"] = list(public_inventory_signals)
        allocated["hero"] = []
        allocated["homepage"] = []
        allocated["brief"] = []
        allocated["asset_rail"] = list(public_editorial_signals)
        allocated["finance_section"] = list(public_editorial_signals)
        # The hero must not disappear merely because a source-verified lead
        # fell outside the intentionally tiny AI writing shortlist. These rows
        # are bounded, current, and enter only the hero plus native window
        # shelf; all normal frontend/QA gates still apply.
        allocated["top_story_inventory"] = top_story_inventory
        batch_write["public_omitted"] = editorial_candidates_omitted
        batch_write["public_omission_reasons"] = dict(editorial_omission_reasons)
        batch_write["public_provider_backed"] = len(public_editorial_signals)
        batch_write["public_deterministic_raw"] = 0
        mark_phase("inventory_allocation")

        # Publish. Hydrate routed signal rows with refreshed story/article copy so
        # homepage/ticker/biggest-belief-shift surfaces use the same journalism
        # pass as second pages instead of falling back to thin signal headlines.
        story_by_signal = {
            st.get("signal_id"): st
            for st in stories
            if st.get("signal_id") and _story_identity_matches_window(st)
        }
        story_by_market_window = {
            (
                str(st.get("market_id") or "").strip(),
                str(st.get("window") or "").strip().lower(),
            ): st
            for st in stories
            if st.get("market_id") and st.get("window") and _story_identity_matches_window(st)
        }

        def _hydrate_public_row(row: dict[str, Any]) -> dict[str, Any] | None:
            row, has_current_state = _rebase_public_market_facts(
                row,
                current_public_facts,
                public_window_facts,
            )
            if not has_current_state and not _has_verified_current_window_evidence(row):
                return None
            story_copy = story_by_signal.get(row.get("signal_id")) or story_by_market_window.get((
                str(row.get("market_id") or "").strip(),
                str(row.get("window") or "").strip().lower(),
            ))
            if row.get("coverage_status") == "checked" and row.get("route") == "live_move":
                # Canonical Biggest Belief Shifts rows carry the current-cycle
                # window/probability/provider evidence. Merge only authored
                # editorial fields so story memory can improve the language
                # without overwriting current movement truth.
                if not story_copy:
                    return row
                hydrated = _merge_exact_event_identity(dict(row), story_copy)
                editorial_fields = (
                    "story_id", "storyId", "story_url", "storyUrl",
                    "created_at", "first_published_at", "published_at",
                    "last_refreshed_at", "last_requalified_at", "last_rewritten_at",
                    "expires_at", "next_review_at",
                    "headline", "subtitle", "body", "cardHeadline", "card_headline",
                    "tickerLabel", "ticker_label", "lede", "what_moved", "whatMoved",
                    "why_it_matters", "whyItMatters", "market_context", "marketContext",
                    "external_context", "externalContext", "pmn_read", "pmnRead",
                    "related_markets", "relatedMarkets", "source_links", "sourceLinks",
                    "article_sources", "articleSources", "image_url", "imageUrl",
                )
                for key in editorial_fields:
                    if story_copy.get(key) not in (None, "", [], {}):
                        hydrated[key] = story_copy[key]
                return hydrated
            if not story_copy:
                return row
            hydrated = dict(row)
            route = hydrated.get("route")
            status = hydrated.get("status")
            hydrated.update(story_copy)
            if route and not hydrated.get("route"):
                hydrated["route"] = route
            if status and not hydrated.get("status"):
                hydrated["status"] = status
            # Story memory may contain a previous quote. Restore current facts
            # after merging its editorial copy so no later dict update can
            # overwrite the fixed-cycle Polymarket snapshot.
            return _rebase_public_market_facts(
                hydrated,
                current_public_facts,
                public_window_facts,
            )[0]

        hydrated_allocated: dict[str, list[dict[str, Any]]] = {}
        for key, rows in allocated.items():
            hydrated_rows: list[dict[str, Any]] = []
            for row in rows:
                hydrated = _hydrate_public_row(dict(row))
                if hydrated is not None:
                    hydrated_rows.append(hydrated)
            hydrated_allocated[key] = hydrated_rows
        public_frontend_signals = hydrated_allocated.get("live_moves", [])
        publish_root = get_out_dir(config)
        data_path = publish_data_json(
            stories,
            out_path=publish_root / "data.json",
            source_health=health_rows,
        )
        rail_candidates = collect_frontend_rail_candidates(
            (_current_market_tuple(row) for row in iter_frontend_rail_market_rows(conn))
        )
        prepared_home = prepare_frontend_v2_payload(
            public_frontend_signals,
            source_health=health_rows,
            allocated=hydrated_allocated,
            rail_candidates=rail_candidates,
        )
        frontend_v2_path = publish_frontend_v2(
            public_frontend_signals,
            out_dir=publish_root / "frontend" / "v2",
            prepared_payload=prepared_home,
            enforce_qa=True,
        )
        mark_phase("frontend_payload")
        public_story_rows: list[dict[str, Any]] = []
        for bucket in (
            "hero", "homepage", "live_moves", "window_inventory",
            "brief", "asset_rail", "finance_section",
        ):
            value = hydrated_allocated.get(bucket)
            if isinstance(value, list):
                public_story_rows.extend(dict(row) for row in value if isinstance(row, dict))
        public_story_rows.extend(dict(row) for row in public_frontend_signals if isinstance(row, dict))
        # Public story inventory: include cycle-selected stories plus all active published stories within TTL window
        current_public_stories = list(active_public_story_memory)

        provider_stories_published = sum(
            1 for story in current_public_stories
            if str(story.get("writer_tier") or "") != "deterministic_raw"
        )
        deterministic_stories_published = sum(
            1 for story in current_public_stories
            if str(story.get("writer_tier") or "") == "deterministic_raw"
        )
        # Lifecycle copy-reuse is a first-class path: a still-valid story that
        # was provider-written and judge-approved in an earlier cycle is carried
        # forward without a fresh write. Those rows are provider-authored too,
        # so the editorial gate must see them alongside this cycle's batch.
        reused_provider_stories_published = sum(
            1 for story in current_public_stories
            if str(story.get("writer_tier") or "") != "deterministic_raw"
            and str(story.get("story_id") or "") not in fresh_story_ids
        )
        # Only AI-approved story records receive article pages. Raw market rows
        # remain source-only, so publication cannot fabricate a fallback page
        # merely to satisfy a frontend link.
        public_story_records = _public_story_pages(current_public_stories)
        story_paths = publish_all_story_pages(
            public_story_records,
            out_dir=publish_root / "stories",
            cards_out_dir=publish_root / "social" / "cards",
            prune=True,
        )
        # Republish the legacy data artifact from the same public inventory so
        # no secondary consumer can resurrect a retired carry-forward story.
        data_path = publish_data_json(
            public_story_records,
            out_path=publish_root / "data.json",
            source_health=health_rows,
        )

        # Publish split API files. Biggest Belief Shifts/live moves use the
        # same canonical selector as the homepage so API never says zero while
        # the public page shows live movement rows.
        api_out = publish_root / "api" / "v1"
        # The split API is a public surface too. Never fall back to the raw
        # shortlist when every candidate was rejected by the editorial gate.
        belief_api_signals = list(public_editorial_signals)
        publish_signals_api(belief_api_signals, out_dir=api_out, allow_near_settled=True)
        publish_intel_feed(routed_signals, out_dir=api_out, allow_near_settled=True)
        live_moves_path = publish_live_moves_api(
            belief_api_signals,
            out_dir=api_out,
            assign_public=False,
            allow_near_settled=True,
        )
        publish_stories_api(public_story_records, out_dir=api_out)
        publish_health_api(health_rows, out_dir=api_out)
        home_public_move_count = None
        live_moves_api_count = None
        try:
            home_payload = json.loads(Path(frontend_v2_path).read_text(encoding="utf-8"))
            home_public_move_count = len(home_payload.get("breaking") or []) + (1 if home_payload.get("lead") else 0)
        except Exception:
            pass
        try:
            live_payload = json.loads(Path(live_moves_path).read_text(encoding="utf-8"))
            live_moves_api_count = len(live_payload.get("items") or [])
        except Exception:
            pass
        try:
            publish_belief_shift_coverage_artifact(
                config,
                sections=sections,
                candidates=routed_signals,
                home_count=home_public_move_count,
                live_api_count=live_moves_api_count,
            )
        except Exception:
            pass
        mark_phase("static_outputs")

        # Persist stories to SQLite DB and perform lifecycle archiving of expired stories
        active_story_ids: set[str] = set()
        stories_persisted = 0
        try:
            if conn is not None:
                for st in current_public_stories:
                    sid = str(st.get("story_id") or st.get("storyId") or "").strip()
                    if sid:
                        active_story_ids.add(sid)
                    conn.execute(
                        "INSERT INTO stories (story_id, signal_id, market_id, slug, headline, subtitle, body, story_url, source_url, published_at, first_published_at, last_refreshed_at, last_requalified_at, last_rewritten_at, expires_at, next_review_at, status, story_json) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(story_id) DO UPDATE SET "
                        "published_at=COALESCE(stories.published_at, excluded.published_at), "
                        "first_published_at=COALESCE(stories.first_published_at, excluded.first_published_at, stories.published_at), "
                        "last_refreshed_at=excluded.last_refreshed_at, "
                        "last_requalified_at=COALESCE(excluded.last_requalified_at, stories.last_requalified_at), "
                        "last_rewritten_at=COALESCE(excluded.last_rewritten_at, stories.last_rewritten_at), "
                        "expires_at=COALESCE(excluded.expires_at, stories.expires_at), "
                        "next_review_at=COALESCE(excluded.next_review_at, stories.next_review_at), "
                        "status=excluded.status, story_json=excluded.story_json",
                        (
                            st.get("story_id"), st.get("signal_id"), st.get("market_id"), st.get("slug"),
                            st.get("headline"), st.get("subtitle"), st.get("body"),
                            st.get("story_url") or f"stories/{st.get('slug', st.get('story_id'))}.html",
                            st.get("source_url"), st.get("published_at"), st.get("first_published_at"),
                            st.get("last_refreshed_at"), st.get("last_requalified_at"),
                            st.get("last_rewritten_at"), st.get("expires_at"), st.get("next_review_at"),
                            st.get("lifecycle_status") or "published_active", json_dumps(st),
                        ),
                    )
                    stories_persisted += 1
                archive_stale_stories(
                    conn,
                    active_story_ids,
                    max_age_hours=float(config.get("archive_unselected_after_hours", 48)),
                )
                if close_conn:
                    conn.commit()
            mark_phase("database_persist")
        except sqlite3.OperationalError as e:
            if close_conn:
                conn.rollback()
            mark_phase("database_persist")
            return {
                "data_json": str(data_path),
                "frontend_v2": str(frontend_v2_path),
                "story_pages": len(story_paths),
                "stories_persisted": stories_persisted,
                "markets_in_frontend": rail_candidates["scanned_market_count"],
                "variants_generated": variants_generated,
                "variants_selected": variants_selected,
                "quality_failures": quality_failures,
                "story_quality_filtered": story_quality_filtered,
                "memory_duplicates_removed": memory_duplicates_removed,
                "public_copy_safety_rewrites": public_copy_safety_rewrites,
                "public_fact_reconciliation": {
                    "rebased": public_facts_rebased,
                    "omitted_without_current_state": public_missing_current_state,
                },
                "lifecycle": lifecycle_counts,
                "archived_stories": archived_stories,
                "writer_mode": writer_mode,
                "batch_write": batch_write,
                "editorial_candidates_omitted": editorial_candidates_omitted,
                "editorial_omission_reasons": dict(editorial_omission_reasons),
                "public_editorial_candidates": len(public_editorial_signals),
                "provider_stories_published": provider_stories_published,
                "deterministic_stories_published": deterministic_stories_published,
                "reused_provider_stories_published": reused_provider_stories_published,
                "budget": budget.summary(),
                "belief_shift_coverage": None,
                "raw_belief_shift_candidates": len(belief_shift_signals),
                "editorial_event_candidates": len(editorial_signals),
                "event_candidates_suppressed": event_candidates_suppressed,
                "event_representatives": len(event_representatives),
                "shortlist_candidates_suppressed": shortlist_candidates_suppressed,
                "event_thinking_candidates_matched": event_thinking_candidates_matched,
                "event_thinking_shortlist_matched": event_thinking_shortlist_matched,
                "event_thinking_reporter_packets": sum(
                    1 for packet in batch_packets
                    if isinstance((packet.get("event") or {}).get("thinking"), dict)
                ),
                "phase_timings": dict(phase_timings),
                "error": f"database_locked: {e}",
                "status": "degraded",
            }
        return {
            "data_json": str(data_path),
            "frontend_v2": str(frontend_v2_path),
            "story_pages": len(story_paths),
            "stories_persisted": stories_persisted,
            "markets_in_frontend": rail_candidates["scanned_market_count"],
            "variants_generated": variants_generated,
            "variants_selected": variants_selected,
            "quality_failures": quality_failures,
            "story_quality_filtered": story_quality_filtered,
            "memory_duplicates_removed": memory_duplicates_removed,
            "public_copy_safety_rewrites": public_copy_safety_rewrites,
            "public_fact_reconciliation": {
                "rebased": public_facts_rebased,
                "omitted_without_current_state": public_missing_current_state,
            },
            "lifecycle": lifecycle_counts,
            "archived_stories": archived_stories,
            "writer_mode": writer_mode,
            "batch_write": batch_write,
            "editorial_candidates_omitted": editorial_candidates_omitted,
            "editorial_omission_reasons": dict(editorial_omission_reasons),
            "public_editorial_candidates": len(public_editorial_signals),
            "provider_stories_published": provider_stories_published,
            "deterministic_stories_published": deterministic_stories_published,
            "reused_provider_stories_published": reused_provider_stories_published,
            "budget": budget.summary(),
            "belief_shift_coverage": None,
            "raw_belief_shift_candidates": len(belief_shift_signals),
            "editorial_event_candidates": len(editorial_signals),
            "event_candidates_suppressed": event_candidates_suppressed,
            "event_representatives": len(event_representatives),
            "shortlist_candidates_suppressed": shortlist_candidates_suppressed,
            "event_thinking_candidates_matched": event_thinking_candidates_matched,
            "event_thinking_shortlist_matched": event_thinking_shortlist_matched,
            "event_thinking_reporter_packets": sum(
                1 for packet in batch_packets
                if isinstance((packet.get("event") or {}).get("thinking"), dict)
            ),
            "phase_timings": dict(phase_timings),
        }
    finally:
        if previous_research_flag is None:
            os.environ.pop("PMN_RESEARCH_FETCH", None)
        else:
            os.environ["PMN_RESEARCH_FETCH"] = previous_research_flag
        if previous_research_max is None:
            os.environ.pop("PMN_RESEARCH_MAX_FETCHES", None)
        else:
            os.environ["PMN_RESEARCH_MAX_FETCHES"] = previous_research_max
        if previous_review_interval is None:
            os.environ.pop("PMN_STORY_REVIEW_INTERVAL_HOURS", None)
        else:
            os.environ["PMN_STORY_REVIEW_INTERVAL_HOURS"] = previous_review_interval
        if close_conn:
            conn.close()


def _load_memory_stories(
    conn: sqlite3.Connection,
    active_story_ids: set[str],
    config: dict[str, Any] | None = None,
    *,
    require_editorial_judge: bool = False,
    blocked_market_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Carry forward recently deployed stories that are still inside their TTL.

    This gives the frontend a stable newsroom memory after a reboot or hard
    refresh, instead of forcing the homepage to depend only on the latest cycle.
    """
    rows = conn.execute(
        """
        SELECT *
        FROM stories
        WHERE status IN ('published', 'published_active', 'published_developing', 'published_cooling', 'published_emerging', 'published_reframed')
        ORDER BY published_at DESC
        LIMIT 250
        """
    ).fetchall()
    out: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    blocked_markets = {
        str(market_id).strip()
        for market_id in (blocked_market_ids or set())
        if str(market_id).strip()
    }
    for row in rows:
        raw_row = dict(row)
        story = dict(raw_row)
        raw_story_json = story.get("story_json")
        if isinstance(raw_story_json, str) and raw_story_json.strip().startswith("{"):
            try:
                stored_story = json.loads(raw_story_json)
                raw_market_id = str(raw_row.get("market_id") or "").strip()
                stored_market_id = str(stored_story.get("market_id") or stored_story.get("marketId") or "").strip()
                if raw_market_id and stored_market_id and raw_market_id != stored_market_id:
                    continue
                story.update(stored_story)
            except json.JSONDecodeError:
                pass
        # The database row is authoritative for lifecycle state. Older JSON can
        # retain the pre-publication `draft` value and must not demote a live
        # story during carry-forward eligibility.
        for key in ("story_id", "market_id", "status", "published_at", "first_published_at", "last_refreshed_at", "expires_at"):
            if raw_row.get(key) not in (None, ""):
                story[key] = raw_row[key]
        raw_market_id = str(raw_row.get("market_id") or "").strip()
        if raw_market_id in blocked_markets:
            continue
        story, identity_repaired = _repair_story_window_identity(story)
        sid = str(story.get("story_id") or "")
        if not sid or sid in active_story_ids:
            continue
        if not _story_identity_matches_window(story):
            continue
        if identity_repaired:
            story["lifecycle_action"] = "repair_legacy_window_identity"
        if not story_within_memory_window(story, config):
            continue
        if not is_public_market_retainable(story):
            continue
        if not _story_has_public_editorial_provenance(
            story,
            require_judge=require_editorial_judge,
        ):
            continue
        dedupe_key = str(
            story.get("story_id")
            or story.get("market_id")
            or story.get("cluster_key")
            or story.get("slug")
            or ""
        )
        if not dedupe_key or dedupe_key in seen_keys:
            continue
        seen_keys.add(dedupe_key)
        story["lifecycle_action"] = story.get("lifecycle_action") or "carry_forward_memory"
        story["lifecycle_retained"] = True
        out.append(story)
    return out


def job_engine_pipeline_gen2(
    config: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
    signals: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the new Sense -> Synthesize -> Score -> Route -> Report pipeline.

    This is additive to the existing curation pipeline. It produces:
      - market_event_candidates
      - narrative_candidates
      - routed_candidates with layered scores
      - report_plans for top candidates
      - enriched API output

    No LLM is called. All scoring, routing, and synthesis is deterministic.
    """
    config = config or {}
    close_conn = conn is None
    if conn is None:
        from .config import get_db_path
        conn = connect(get_db_path(config))

    try:
        if signals is None:
            rows = conn.execute(
                "SELECT s.*, m.question, m.category, m.slug "
                "FROM signals s LEFT JOIN markets m ON m.market_id = s.market_id "
                "WHERE s.status IN ('candidate', 'curated') ORDER BY s.detected_at DESC LIMIT 500"
            ).fetchall()
            signals = [dict(r) for r in rows]

        # Sense: merge multi-window signals into one candidate per market
        market_candidates = build_market_event_candidates(signals)

        # Synthesize: group by cluster, pick lead, build narratives
        narratives = synthesize_narrative_candidates(market_candidates)

        # Build deduplication tracker from live stories
        story_rows = conn.execute(
            "SELECT * FROM stories "
            "WHERE status IN ('published', 'published_active', 'published_developing', 'published_cooling', 'published_reframed', 'published_emerging')"
        ).fetchall()
        live_stories = []
        for row in story_rows:
            story = dict(row)
            raw_story_json = story.get("story_json")
            if isinstance(raw_story_json, str) and raw_story_json.strip().startswith("{"):
                try:
                    story.update(json.loads(raw_story_json))
                except json.JSONDecodeError:
                    pass
            live_stories.append(story)
        tracker = DuplicationTracker.from_stories(live_stories)

        # Convert narrative candidates to candidate dicts for scoring/routing
        candidate_dicts = []
        for nar in narratives:
            lead = nar.lead_candidate
            candidate_dicts.append({
                "market_id": lead.market_id,
                "source": lead.source,
                "question": lead.question,
                "slug": lead.slug,
                "category": lead.category,
                "cluster_key": nar.cluster_key,
                "current_probability": lead.current_probability,
                "previous_probability": lead.previous_probability,
                "delta_points": lead.deltas.get(lead.dominant_window, 0),
                "volume_24h": lead.volumes.get(lead.dominant_window),
                "liquidity": lead.liquidities.get(lead.dominant_window),
                "dominant_window": lead.dominant_window,
                "supporting_windows": lead.supporting_windows,
                "trigger_types": lead.trigger_types,
                "reason_codes": lead.reason_codes,
                "severity": lead.severity,
                "confidence": lead.confidence,
                "detected_at": lead.detected_at,
                "narrative_angle": nar.narrative_angle,
            })

        # Score: layered scores for each candidate
        scored_candidates = score_candidates(candidate_dicts, tracker=tracker)

        # Route: assign product surface
        routed = route_candidates(scored_candidates)

        # Build report plans for publishable routes
        publishable = [r for r in routed if r["route"] not in {"ignore", "track_only"}]
        report_plans = []
        for r in publishable[:10]:
            # Find matching narrative
            nar = next((n for n in narratives if n.cluster_key == r["cluster_key"]), None)
            if nar is None:
                continue
            # Update narrative route/story_type from routing result
            from ..engine.types import Route, StoryType
            try:
                nar.route = Route(r["route"])
                nar.story_type = StoryType(r["story_type"])
            except Exception:
                pass
            nar.is_duplicate_suppressed = r.get("is_duplicate_suppressed", False)
            plan = build_report_plan(nar)
            report_plans.append({
                "market_id": r["market_id"],
                "cluster_key": r["cluster_key"],
                "route": r["route"],
                "plan": plan.to_dict(),
            })

        hero = pick_hero(routed)
        eval_metrics = evaluate_routed_candidates(routed)

        # Persist layered scores back to signals for API enrichment
        for r in routed:
            mid = r.get("market_id")
            if not mid:
                continue
            decision = {
                "scores": r.get("scores", {}),
                "route": r.get("route", "track_only"),
                "story_type": r.get("story_type", "live_repricing"),
                "dominant_window": r.get("dominant_window", r.get("window", "")),
                "supporting_windows": r.get("supporting_windows", []),
                "topic_class": r.get("topic_class"),
                "is_duplicate_suppressed": bool(r.get("is_duplicate_suppressed")),
                "narrative_angle": r.get("narrative_angle"),
            }
            conn.execute(
                "UPDATE signals SET decision_json = ? WHERE market_id = ? AND status IN ('candidate', 'curated')",
                (json_dumps(decision), mid),
            )

        if close_conn:
            conn.commit()

        return {
            "market_candidates": len(market_candidates),
            "narratives": len(narratives),
            "routed": len(routed),
            "publishable": len(publishable),
            "hero": hero["market_id"] if hero else None,
            "report_plans": len(report_plans),
            "eval_metrics": eval_metrics,
        }
    finally:
        if close_conn:
            conn.close()
