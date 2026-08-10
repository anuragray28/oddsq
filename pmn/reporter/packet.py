"""Structured reporter input packet.

Enriches a raw signal row with feature vectors and editorial constraints.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from ..curation.clustering import cluster_key
from .style_guide import MUST_INCLUDE_FIELDS, MUST_NOT_CLAIM, AVOID_PHRASES, TONE


def _prob_from_features(features: dict[str, Any], window: str) -> float | None:
    prob_map = features.get("probability", {})
    return prob_map.get(f"prob_{window}")


def _delta_from_features(features: dict[str, Any], window: str) -> float | None:
    delta_map = features.get("deltas", {})
    return delta_map.get(f"delta_{window}")


def _volume_zscore(features: dict[str, Any]) -> float | None:
    vol = features.get("volume", {})
    return vol.get("zscore_7d") or vol.get("zscore_24h")


def _confidence_band(features: dict[str, Any], sig: dict[str, Any]) -> str:
    """Estimate confidence band from data quality and liquidity."""
    liquidity = float(sig.get("liquidity") or 0)
    volume_24h = float(sig.get("volume_24h") or 0)
    meta = features.get("meta", {})
    snapshot_count = meta.get("snapshot_count_7d", 0)

    if liquidity >= 1_000_000 and volume_24h >= 100_000 and snapshot_count >= 50:
        return "high"
    if liquidity >= 100_000 or volume_24h >= 10_000:
        return "medium"
    return "low"


def _severity(sig: dict[str, Any]) -> str:
    trigger = str(sig.get("trigger_type", ""))
    delta = float(sig.get("delta_points") or 0)
    if trigger == "major_repricing" and abs(delta) >= 10:
        return "critical"
    if trigger in ("threshold_crossing", "velocity_delta"):
        return "high"
    if trigger == "new_high_volume_market":
        return "medium"
    return "low"


def _reason_codes(sig: dict[str, Any]) -> list[str]:
    codes: list[str] = []
    trigger = str(sig.get("trigger_type", ""))
    delta = float(sig.get("delta_points") or 0)
    if trigger:
        codes.append(trigger)
    if abs(delta) >= 10:
        codes.append("large_delta")
    elif abs(delta) >= 5:
        codes.append("moderate_delta")
    if sig.get("volume_24h") and float(sig.get("volume_24h")) > 1_000_000:
        codes.append("high_volume")
    return codes


def _get_related_markets(
    conn: sqlite3.Connection,
    ck: str,
    exclude_market_id: str | None,
    *,
    event_id: str | None = None,
    event_slug: str | None = None,
    category: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Return bounded same-event branch context plus the full branch count.

    Exact Polymarket event identity outranks fuzzy text clustering. The bounded
    list keeps a single cycle batch affordable while showing the writer the
    event leaders and alternatives that make a branch move understandable.
    """
    where = "m.status = 'active'"
    params: list[Any] = []
    if event_id:
        where += " AND m.event_id = ?"
        params.append(str(event_id))
    elif event_slug:
        where += " AND m.event_slug = ?"
        params.append(str(event_slug))
    else:
        # Markets without event identity receive only bounded same-category
        # fuzzy context. Exact event identity remains the normal path.
        where += " AND lower(COALESCE(m.category, '')) = lower(COALESCE(?, ''))"
        params.append(str(category or ""))
    use_current = bool(
        conn.execute("SELECT 1 FROM market_current_state LIMIT 1").fetchone()
    )
    if use_current:
        rows = conn.execute(
            """
            SELECT m.market_id, m.source, m.question, m.category, m.slug, m.event_id,
                   m.event_slug, m.canonical_market_url, m.url,
                   m.status, m.market_end_date, m.active, m.closed, m.archived,
                   m.accepting_orders,
                   m.source_one_hour_price_change, m.source_one_day_price_change,
                   m.source_one_week_price_change, m.source_one_month_price_change,
                   current.probability, current.volume_24h, current.liquidity,
                   current.observed_at
            FROM markets m
            LEFT JOIN market_current_state current ON current.market_id = m.market_id
            WHERE """ + where + """
              AND COALESCE(m.closed, 0) = 0
              AND COALESCE(m.archived, 0) = 0
            ORDER BY COALESCE(current.probability, 0) DESC,
                     COALESCE(current.volume_24h, 0) DESC
            LIMIT 200
            """,
            params,
        ).fetchall()
    else:
        # Safe compatibility path for a fresh migration or small tests. A
        # production cycle fills the hot table before any packet is built.
        rows = conn.execute(
            """
            SELECT m.market_id, m.source, m.question, m.category, m.slug, m.event_id,
                   m.event_slug, m.canonical_market_url, m.url,
                   m.status, m.market_end_date, m.active, m.closed, m.archived,
                   m.accepting_orders,
                   m.source_one_hour_price_change, m.source_one_day_price_change,
                   m.source_one_week_price_change, m.source_one_month_price_change,
                   s.probability, s.volume_24h, s.liquidity, s.observed_at
            FROM markets m
            LEFT JOIN (
                SELECT market_id, MAX(observed_at) AS max_obs
                FROM market_snapshots GROUP BY market_id
            ) latest ON m.market_id = latest.market_id
            LEFT JOIN market_snapshots s
              ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs
            WHERE """ + where + """
              AND COALESCE(m.closed, 0) = 0
              AND COALESCE(m.archived, 0) = 0
            ORDER BY COALESCE(s.probability, 0) DESC,
                     COALESCE(s.volume_24h, 0) DESC
            LIMIT 200
            """,
            params,
        ).fetchall()

    related: list[dict[str, Any]] = []
    for r in rows:
        if exclude_market_id and r["market_id"] == exclude_market_id:
            continue
        exact_event = bool(event_id or event_slug)
        r_ck = cluster_key(r["question"] or "", r["category"])
        if exact_event or r_ck == ck:
            related.append({
                "market_id": r["market_id"],
                "source": r["source"],
                "question": r["question"],
                "slug": r["slug"],
                "event_id": r["event_id"],
                "event_slug": r["event_slug"],
                "source_url": r["canonical_market_url"] or r["url"],
                "probability": r["probability"],
                "volume_24h": r["volume_24h"],
                "liquidity": r["liquidity"],
                "status": r["status"],
                "market_end_date": r["market_end_date"],
                "active": r["active"],
                "closed": r["closed"],
                "archived": r["archived"],
                "accepting_orders": r["accepting_orders"],
                "observed_at": r["observed_at"],
                "native_changes": {
                    "1h": r["source_one_hour_price_change"],
                    "24h": r["source_one_day_price_change"],
                    "7d": r["source_one_week_price_change"],
                    "30d": r["source_one_month_price_change"],
                },
            })
    total = len(related)
    return related[:20], total


def build_reporter_packet(
    signal_row: dict[str, Any] | sqlite3.Row,
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    """Build a structured reporter packet from a signal row and DB connection.

    Returns a dict with market, probability, attention, signal, cluster,
    and writing_constraints sections.
    """
    sig = dict(signal_row)
    market_id = sig.get("market_id")

    question = sig.get("question") or ""
    category = sig.get("category")
    ck = cluster_key(question, category)

    event_id = sig.get("event_id") or sig.get("eventId")
    event_slug = sig.get("event_slug") or sig.get("eventSlug")
    related, related_total = _get_related_markets(
        conn,
        ck,
        market_id,
        event_id=str(event_id) if event_id else None,
        event_slug=str(event_slug) if event_slug else None,
        category=str(category or ""),
    )

    prob_current = sig.get("current_probability")
    signal_window = str(sig.get("window") or sig.get("dominant_window") or "").lower()
    signal_previous = sig.get("previous_probability")
    signal_delta = sig.get("delta_points")
    prob_24h = signal_previous if signal_window == "24h" else None
    prob_7d = signal_previous if signal_window == "7d" else None
    delta_24h = signal_delta if signal_window == "24h" else None
    qualified_branches = list(
        sig.get("qualified_event_branches")
        or sig.get("qualifiedEventBranches")
        or []
    )
    event_thinking = (
        dict(sig.get("event_thinking"))
        if isinstance(sig.get("event_thinking"), dict)
        else None
    )
    cluster_total_volume = sum(
        float(row.get("volume_24h") or row.get("volume_window") or 0.0)
        for row in related
        if isinstance(row, dict)
    )

    packet: dict[str, Any] = {
        "market": {
            "id": market_id,
            "source": sig.get("source"),
            "question": question,
            "url": sig.get("url") or sig.get("source_url"),
            "category": category,
            "topic_key": ck,
            "slug": sig.get("slug") or sig.get("market_slug"),
            "condition_id": sig.get("condition_id"),
            "question_id": sig.get("question_id"),
            "yes_token_id": sig.get("yes_token_id"),
            "no_token_id": sig.get("no_token_id"),
            "market_end_date": sig.get("market_end_date") or sig.get("marketEndDate") or sig.get("endDate"),
            "active": sig.get("active"),
            "closed": sig.get("closed"),
            "archived": sig.get("archived"),
            "accepting_orders": sig.get("accepting_orders") if sig.get("accepting_orders") is not None else sig.get("acceptingOrders"),
        },
        "event": {
            "id": event_id,
            "slug": event_slug,
            "title": sig.get("event_title") or sig.get("eventTitle"),
            "url": sig.get("canonical_event_url") or sig.get("event_url"),
            "branch_market_id": market_id,
            "branch_question": question,
            "related_branch_count": related_total,
            "related_branches": related,
            "qualified_moved_branches": qualified_branches,
        },
        "probability": {
            "current": prob_current,
            "previous_24h": prob_24h,
            "previous_7d": prob_7d,
            "delta_24h": delta_24h,
            "confidence_band": _confidence_band({}, sig),
        },
        "attention": {
            "volume_24h": sig.get("volume_24h"),
            "liquidity": sig.get("liquidity"),
            "volume_zscore_7d": None,
        },
        "signal": {
            "trigger_type": sig.get("trigger_type"),
            "severity": _severity(sig),
            "reason_codes": _reason_codes(sig),
        },
        "cluster": {
            "cluster_key": ck,
            "related_markets": related,
            "related_market_count": related_total,
            "cluster_total_volume_24h": cluster_total_volume,
        },
        "writing_constraints": {
            "must_include": list(MUST_INCLUDE_FIELDS),
            "must_not_claim": list(MUST_NOT_CLAIM),
            "avoid_phrases": list(AVOID_PHRASES),
            "tone": TONE,
        },
        "_raw_signal": sig,
    }
    if event_thinking:
        packet["event"]["thinking"] = event_thinking
    return packet
