"""PMN signal scoring, ranking, and diversification.

Deterministic editorial scoring with no LLM dependency.

Gen 2: now also computes layered scores (attention, narrative, conviction,
motion, freshness, brand_fit, duplication penalty) and surface-specific
scores (hero, homepage, brief, live_move, api). The legacy ``score`` field
is preserved for compatibility and aliases ``homepage_score``.
"""

import sqlite3
from typing import Any

from .policy import load_policy, is_serious_news_topic, is_weird_or_low_quality, freshness_score
from .clustering import cluster_key
from ..editorial.movement_policy import is_api_signal, is_public_movement



def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


def _score_single(signal_row: sqlite3.Row, policy: dict[str, Any] | None = None) -> dict[str, Any]:
    """Score a single signal row into an editorial score and breakdown."""
    policy = policy or load_policy()
    weights = policy.get("quality_weights", {})

    raw = dict(signal_row)
    text = raw.get("question") or raw.get("slug") or ""
    category = raw.get("category")

    delta = abs(raw.get("delta_points") or 0)
    base = delta * (weights.get("absolute_move", 8) / 10.0)

    vol = raw.get("volume_24h") or 0
    vol_score = min(25, (vol / 500_000) * weights.get("volume_24h", 18))

    liq = raw.get("liquidity") or 0
    liq_score = min(15, (liq / 1_000_000) * weights.get("liquidity", 8))

    fresh = freshness_score(raw.get("updated_at"), raw.get("detected_at"))
    fresh_score = fresh["score"] * weights.get("source_freshness", 30)
    fresh_penalty = fresh["penalty"]

    if is_weird_or_low_quality(text, category):
        topic_mod = -weights.get("serious_news_bonus", 35)
    elif is_serious_news_topic(text, category):
        topic_mod = weights.get("serious_news_bonus", 35)
    else:
        topic_mod = 0

    prob = raw.get("current_probability")
    near_settled_penalty = 0
    if prob is not None:
        if prob <= 2 or prob >= 98:
            near_settled_penalty = weights.get("near_settled_penalty", 60)
        elif prob <= 5 or prob >= 95:
            near_settled_penalty = weights.get("near_settled_penalty", 60) * 0.5

    # Layered scores (new) -- computed from the same raw signal
    from ..editorial.scoring import compute_layered_scores
    from ..editorial.topics import topic_class_for
    from ..editorial.routing import route_candidate
    candidate_for_scores = {
        "question": text,
        "category": category,
        "dominant_window": raw.get("window", ""),
        "delta_points": raw.get("delta_points"),
        "volume_24h": raw.get("volume_24h"),
        "liquidity": raw.get("liquidity"),
        "confidence": raw.get("confidence") or 0,
        "current_probability": prob,
        "detected_at": raw.get("detected_at"),
        "trigger_types": [raw.get("trigger_type", "")],
    }
    layered = compute_layered_scores(candidate_for_scores)
    route = route_candidate(candidate_for_scores, layered)
    layered_dict = layered.to_dict()
    legacy_score = _clamp(base + vol_score + liq_score + fresh_score + topic_mod - fresh_penalty - near_settled_penalty)
    total = layered.homepage

    decision_meta = {
        "scores": layered_dict,
        "route": route.value,
        "story_type": _story_type_for_signal(raw.get("window", ""), raw.get("trigger_type")),
        "dominant_window": raw.get("window", ""),
        "supporting_windows": [],
        "topic_class": topic_class_for(text, category).value,
        "legacy_score": round(legacy_score, 2),
    }

    return {
        "signal_id": raw["signal_id"],
        "market_id": raw["market_id"],
        "trigger_type": raw.get("trigger_type"),
        "current_probability": prob,
        "previous_probability": raw.get("previous_probability"),
        "delta_points": raw.get("delta_points"),
        "window": raw.get("window"),
        "volume_24h": raw.get("volume_24h"),
        "liquidity": raw.get("liquidity"),
        "detected_at": raw.get("detected_at"),
        "severity": raw.get("severity"),
        "confidence": raw.get("confidence"),
        "reason_codes": raw.get("reason_codes"),
        "score": round(total, 2),
        "breakdown": {
            "base": round(base, 2),
            "volume": round(vol_score, 2),
            "liquidity": round(liq_score, 2),
            "freshness": round(fresh_score, 2),
            "freshness_penalty": fresh_penalty,
            "topic_mod": round(topic_mod, 2),
            "near_settled_penalty": round(near_settled_penalty, 2),
            "fresh_label": fresh["label"],
            "layered_scores": layered_dict,
            "topic_class": topic_class_for(text, category).value,
            "legacy_score": round(legacy_score, 2),
        },
        "cluster_key": cluster_key(text, category),
        "is_serious": topic_mod > 0 and not is_weird_or_low_quality(text, category),
        # Expose layered scores at top level for newer consumers
        "layered_scores": layered_dict,
        "hero_score": layered_dict["hero_score"],
        "homepage_score": layered_dict["homepage_score"],
        "brief_score": layered_dict["brief_score"],
        "live_move_score": layered_dict["live_move_score"],
        "api_score": layered_dict["api_score"],
        "edge_score": layered_dict["edge_score"],
        "freshness_label": layered_dict.get("freshness_label", "fresh"),
        "topic_class": topic_class_for(text, category).value,
        "route": route.value,
        "story_type": decision_meta["story_type"],
        "dominant_window": raw.get("window", ""),
        "supporting_windows": [],
        "decision_meta": decision_meta,
    }


def score_signals(conn, status: str = "candidate") -> list[dict[str, Any]]:
    """Fetch signals by status and score them all."""
    rows = conn.execute(        """
        SELECT s.*, m.question, m.category
        FROM signals s
        LEFT JOIN markets m ON m.market_id = s.market_id
        WHERE s.status = ?
        ORDER BY s.detected_at DESC
        """,
        (status,),
    ).fetchall()
    policy = load_policy()
    return [_score_single(r, policy) for r in rows]


def rank_signals(scored: list[dict[str, Any]], top_n: int = 50) -> list[dict[str, Any]]:
    """Sort by score descending, then by detected_at descending."""
    scored = sorted(scored, key=lambda x: (-x["score"], x.get("detected_at", "")), reverse=False)
    return scored[:top_n]


def diversify_by_cluster(    scored: list[dict[str, Any]],
    max_per_cluster: int = 1,
    serious_only_for_lead: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Diversify ranked signals across clusters.

    Returns buckets:
        lead      -> top 1 serious signal
        hot       -> next 3 serious signals (diversified)
        sharp     -> next 5 serious velocity/absolute signals
        browse    -> everything else (including non-serious)
    """
    counts: dict[str, int] = {}
    serious = []
    browse = []

    def is_movement(sig: dict[str, Any]) -> bool:
        if sig.get("trigger_type") == "new_high_volume_market":
            return False
        if sig.get("previous_probability") is None:
            return False
        return abs(float(sig.get("delta_points") or 0)) >= 0.05

    public_scored = [sig for sig in scored if is_public_movement(sig)]
    ordered = [sig for sig in public_scored if is_movement(sig)] + [sig for sig in public_scored if not is_movement(sig)]

    for sig in ordered:
        ck = sig.get("cluster_key") or "misc"
        prob = sig.get("current_probability")
        if prob is not None and (prob <= 1 or prob >= 99):
            browse.append(sig)
            continue
        if counts.get(ck, 0) >= max_per_cluster:
            continue
        counts[ck] = counts.get(ck, 0) + 1
        if serious_only_for_lead and sig.get("is_serious"):
            serious.append(sig)
        else:
            browse.append(sig)

    movement_serious = [sig for sig in serious if is_movement(sig)]
    if movement_serious:
        serious = movement_serious + [sig for sig in serious if sig not in movement_serious]

    if len(serious) < 4:
        for sig in browse:
            if sig not in serious:
                serious.append(sig)
            if len(serious) >= 4:
                break

    lead = serious[:1]
    hot = serious[1:4]
    sharp_candidates = [sig for sig in serious[4:] if is_movement(sig)]
    sharp = (sharp_candidates + [sig for sig in serious[4:] if sig not in sharp_candidates])[:5]
    browse_rest = [s for s in scored if s not in lead and s not in hot and s not in sharp and is_api_signal(s)]

    return {
        "lead": lead,
        "hot": hot,
        "sharp": sharp,
        "browse": browse_rest,
    }


def update_signal_scores_in_db(conn, scored: list[dict[str, Any]]) -> int:
    """Persist editorial_score, cluster_key, and layered scores back to signals table."""
    import json
    updated = 0
    for sig in scored:
        decision = sig.get("decision_meta") or {
            "scores": sig.get("breakdown", {}).get("layered_scores", {}),
            "route": sig.get("route", "track_only"),
            "story_type": sig.get("story_type", "live_repricing"),
            "dominant_window": sig.get("dominant_window", ""),
            "supporting_windows": sig.get("supporting_windows", []),
            "topic_class": sig.get("topic_class"),
        }
        scores = decision.get("scores")
        if isinstance(scores, dict):
            decision = {**scores, **decision}
        decision_json = json.dumps(decision, ensure_ascii=False, default=str) if decision else "{}"
        conn.execute(            """
            UPDATE signals
            SET editorial_score = ?, cluster_key = ?, decision_json = ?
            WHERE signal_id = ?
            """,
            (sig["score"], sig.get("cluster_key"), decision_json, sig["signal_id"]),
        )
        updated += 1
    return updated


def _story_type_for_signal(window: str | None, trigger_type: str | None) -> str:
    trigger = str(trigger_type or "")
    if trigger == "reversal":
        return "reversal"
    if trigger in {"threshold_crossing", "breakout"}:
        return "threshold_crossing"
    if trigger == "new_high_volume_market":
        return "first_liquid_board"
    if window in {"5m", "15m", "1h"}:
        return "breaking_move"
    if window in {"3d", "7d", "14d", "30d"}:
        return "sustained_belief_shift"
    return "live_repricing"
