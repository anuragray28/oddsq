"""Cluster-level features for cross-market context."""

from __future__ import annotations

import sqlite3
from typing import Any

from ..curation.clustering import cluster_key


def compute_cluster_features(
    conn: sqlite3.Connection,
    market_id: str,
    text: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    """Compute cluster-level context for a market.

    Returns:
        - cluster_key
        - cluster_market_count
        - cluster_total_volume_24h
        - cluster_avg_delta_24h
        - cluster_max_delta_1h
        - cluster_leader_market_id
        - cluster_confirmation_score
        - is_duplicate_variant
    """
    target = conn.execute(
        """
        SELECT question, category, event_id, event_slug
        FROM markets WHERE market_id = ?
        """,
        (market_id,),
    ).fetchone()
    target_question = text or (target["question"] if target else "")
    target_category = category or (target["category"] if target else None)
    ck = cluster_key(target_question or "", target_category)

    # Exact event identity is both more accurate and much cheaper than scanning
    # the market universe for every ranked candidate. The category fallback is
    # bounded and then filtered by the deterministic topic key.
    where = ["m.status = 'active'", "COALESCE(m.closed, 0) = 0", "COALESCE(m.archived, 0) = 0"]
    params: list[Any] = []
    exact_event = False
    if target and target["event_id"]:
        where.append("m.event_id = ?")
        params.append(str(target["event_id"]))
        exact_event = True
    elif target and target["event_slug"]:
        where.append("m.event_slug = ?")
        params.append(str(target["event_slug"]))
        exact_event = True
    elif target_category:
        where.append("lower(COALESCE(m.category, '')) = lower(?)")
        params.append(str(target_category))
    else:
        where.append("m.market_id = ?")
        params.append(market_id)

    rows = conn.execute(
        """
        SELECT m.market_id, m.question, m.category,
               m.source_one_hour_price_change,
               m.source_one_day_price_change,
               current.probability, current.volume_24h,
               current.liquidity, current.observed_at
        FROM markets m
        LEFT JOIN market_current_state current ON current.market_id = m.market_id
        WHERE """ + " AND ".join(where) + """
        ORDER BY COALESCE(current.volume_24h, 0) DESC
        LIMIT 250
        """,
        params,
    ).fetchall()

    cluster_markets: list[dict[str, Any]] = []
    for raw in rows:
        row = dict(raw)
        if exact_event or cluster_key(row.get("question") or "", row.get("category")) == ck:
            cluster_markets.append(row)

    if not cluster_markets:
        return {
            "cluster_key": ck,
            "cluster_market_count": 0,
            "cluster_total_volume_24h": 0,
            "cluster_avg_delta_24h": None,
            "cluster_max_delta_1h": None,
            "cluster_leader_market_id": None,
            "cluster_confirmation_score": None,
            "is_duplicate_variant": False,
        }

    total_vol = sum(float(m.get("volume_24h") or 0) for m in cluster_markets)

    def native_points(value: Any) -> float | None:
        try:
            change = float(value)
        except (TypeError, ValueError):
            return None
        return change * 100.0 if abs(change) <= 1.0 else change

    # Official Gamma movement fields provide cluster direction without archive
    # lookups or locally reconstructed claims.
    deltas_24h: list[tuple[str, float]] = []
    deltas_1h: list[tuple[str, float]] = []
    for m in cluster_markets:
        delta_24h = native_points(m.get("source_one_day_price_change"))
        delta_1h = native_points(m.get("source_one_hour_price_change"))
        if delta_24h is not None:
            deltas_24h.append((str(m["market_id"]), delta_24h))
        if delta_1h is not None:
            deltas_1h.append((str(m["market_id"]), delta_1h))

    avg_delta_24h = round(sum(value for _, value in deltas_24h) / len(deltas_24h), 2) if deltas_24h else None
    max_delta_1h = round(max(value for _, value in deltas_1h), 2) if deltas_1h else None

    # Leader = highest volume market in cluster
    leader = max(cluster_markets, key=lambda x: float(x.get("volume_24h") or 0))
    leader_id = leader["market_id"]

    # Confirmation score: what fraction of cluster members moved in same direction as leader
    confirmation = None
    if len(deltas_24h) >= 2:
        leader_delta = next((value for mid, value in deltas_24h if mid == leader_id), 0)
        if leader_delta != 0:
            same_dir = sum(1 for _, value in deltas_24h if value * leader_delta > 0)
            confirmation = round(same_dir / len(deltas_24h), 4)

    # Duplicate variant detection: same cluster, similar probability, similar question
    is_dup = False
    if len(cluster_markets) > 1 and market_id != leader_id:
        this = next((m for m in cluster_markets if m["market_id"] == market_id), None)
        if this:
            leader_prob = leader.get("probability")
            this_prob = this.get("probability")
            if leader_prob is not None and this_prob is not None and abs(float(leader_prob) - float(this_prob)) <= 5:
                is_dup = True

    return {
        "cluster_key": ck,
        "cluster_market_count": len(cluster_markets),
        "cluster_total_volume_24h": round(total_vol, 2),
        "cluster_avg_delta_24h": avg_delta_24h,
        "cluster_max_delta_1h": max_delta_1h,
        "cluster_leader_market_id": leader_id,
        "cluster_confirmation_score": confirmation,
        "is_duplicate_variant": is_dup,
    }
