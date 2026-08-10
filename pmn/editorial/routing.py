"""PMN section routing: decide where a candidate belongs.

Maps scored, deduplicated narrative candidates into product surfaces.
"""

from __future__ import annotations

from typing import Any

from ..engine.types import LayeredScores, Route, StoryType
from .topics import TopicClass, topic_class_for


def _story_type_from_window(window: str, trigger_types: list[str]) -> str:
    band = "mid"
    if window in {"5m", "15m", "1h"}:
        band = "short"
    elif window in {"3h", "6h", "24h"}:
        band = "mid"
    elif window in {"3d", "7d"}:
        band = "trend"
    elif window in {"14d", "30d"}:
        band = "long"

    triggers = set(trigger_types or [])
    if "reversal" in triggers:
        return StoryType.REVERSAL.value
    if "threshold_crossing" in triggers:
        return StoryType.THRESHOLD_CROSSING.value
    if "breakout" in triggers:
        return StoryType.THRESHOLD_CROSSING.value
    if "new_high_volume_market" in triggers:
        return StoryType.FIRST_LIQUID_BOARD.value

    if band == "short":
        return StoryType.BREAKING_MOVE.value
    if band == "mid":
        return StoryType.LIVE_REPRICING.value
    if band in ("trend", "long"):
        return StoryType.SUSTAINED_BELIEF_SHIFT.value
    return StoryType.LIVE_REPRICING.value


def route_candidate(
    candidate: dict[str, Any],
    scores: LayeredScores | dict[str, float] | None = None,
) -> Route:
    """Route a single narrative candidate to its best product surface.

    Routing depends on composite scores, topic class, and window/story type.
    """
    if isinstance(scores, LayeredScores):
        s = scores
    elif isinstance(scores, dict):
        s = LayeredScores(
            attention=scores.get("attention", 0),
            narrative=scores.get("narrative", 0),
            conviction=scores.get("conviction", 0),
            motion=scores.get("motion", 0),
            freshness=scores.get("freshness", 0),
            brand_fit=scores.get("brand_fit", 0),
            duplication_penalty=scores.get("duplication_penalty", 0),
        )
    else:
        s = LayeredScores()

    text = candidate.get("question", "")
    category = candidate.get("category")
    tclass = topic_class_for(text, category)
    story_type = candidate.get("story_type", StoryType.LIVE_REPRICING.value)
    window = candidate.get("dominant_window", "")
    is_duplicate = bool(candidate.get("is_duplicate_suppressed"))

    # Duplicates with penalty >= 80 are ignored entirely
    if is_duplicate and s.duplication_penalty >= 80:
        return Route.IGNORE

    # Low-value topics get API-only at best
    if tclass == TopicClass.LOW_VALUE:
        if s.api >= 50 and s.conviction >= 40:
            return Route.API_ONLY
        return Route.IGNORE

    # Sports: capped, mostly API or brief, only hero if exceptional
    if tclass == TopicClass.SPORTS:
        if s.hero >= 75 and s.attention >= 80:
            return Route.HERO
        if s.homepage >= 60:
            return Route.HOMEPAGE
        if s.brief >= 50:
            return Route.BRIEF
        if s.live_move >= 40:
            return Route.LIVE_MOVE
        return Route.API_ONLY if s.api >= 35 else Route.IGNORE

    # Adjacent (celebrity/culture): higher gate
    if tclass == TopicClass.ADJACENT:
        if s.hero >= 70 and s.attention >= 75 and s.conviction >= 50:
            return Route.HERO
        if s.homepage >= 60 and s.attention >= 65:
            return Route.HOMEPAGE
        if s.brief >= 50:
            return Route.BRIEF
        if s.live_move >= 45:
            return Route.LIVE_MOVE
        return Route.API_ONLY if s.api >= 40 else Route.IGNORE

    # Core topics: standard routing
    if s.hero >= 65 and s.narrative >= 50 and s.conviction >= 45 and not is_duplicate:
        return Route.HERO
    if s.homepage >= 55 and s.narrative >= 45 and s.conviction >= 35:
        return Route.HOMEPAGE
    if s.brief >= 45 and s.narrative >= 40:
        return Route.BRIEF

    # Short-window sharp moves go to live strip
    if window in {"5m", "15m", "1h"} and s.live_move >= 40 and s.motion >= 45:
        return Route.LIVE_MOVE

    # Useful edge even if not public-story worthy
    if s.api >= 40 and s.conviction >= 35:
        return Route.API_ONLY

    # Track but don't publish if plausible but weak
    if s.edge >= 25:
        return Route.TRACK_ONLY

    return Route.IGNORE


def route_candidates(
    candidates: list[dict[str, Any]],
    score_accessor: str = "scores",
) -> list[dict[str, Any]]:
    """Route a list of candidates, adding ``route`` field to each."""
    out: list[dict[str, Any]] = []
    for cand in candidates:
        scores = cand.get(score_accessor)
        if isinstance(scores, dict):
            scores_obj = LayeredScores(
                attention=scores.get("attention", 0),
                narrative=scores.get("narrative", 0),
                conviction=scores.get("conviction", 0),
                motion=scores.get("motion", 0),
                freshness=scores.get("freshness", 0),
                brand_fit=scores.get("brand_fit", 0),
                duplication_penalty=scores.get("duplication_penalty", 0),
            )
        elif isinstance(scores, LayeredScores):
            scores_obj = scores
        else:
            scores_obj = LayeredScores()
        enriched = dict(cand)
        enriched["route"] = route_candidate(cand, scores_obj).value
        enriched["story_type"] = _story_type_from_window(
            cand.get("dominant_window", ""),
            cand.get("trigger_types", []),
        )
        out.append(enriched)
    return out


def pick_hero(candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the single hero candidate from routed candidates."""
    hero_pool = [
        c for c in candidates
        if c.get("route") == Route.HERO.value and not c.get("is_duplicate_suppressed")
    ]
    if not hero_pool:
        # Fallback to homepage candidates
        hero_pool = [
            c for c in candidates
            if c.get("route") == Route.HOMEPAGE.value and not c.get("is_duplicate_suppressed")
        ]
    if not hero_pool:
        return None

    def sort_key(c: dict[str, Any]) -> tuple[int, float, float, float]:
        scores = c.get("scores", {})
        cat = str(c.get("category", "")).upper()
        # Politics, World, Macro get priority #1 over Crypto for the Hero/Lead spot
        is_political = 1 if cat in {"POLITICS", "WORLD", "MACRO"} else 0
        return (
            -is_political,
            -scores.get("hero_score", 0),
            -scores.get("attention", 0),
            -scores.get("motion", 0),
        )

    return sorted(hero_pool, key=sort_key)[0]
