"""PMN Report Plan layer: structured packet for the writer.

Given a NarrativeCandidate, produce a plan that tells the writer exactly what
to write, what not to write, and which output surfaces to target.
"""

from __future__ import annotations

from typing import Any

from .types import NarrativeCandidate, ReportPlan, Route, StoryType


_FORBIDDEN_PHRASES = [
    "traders price a",
    "board opens",
    "narrative intel",
    "juicy",
    "pmn is flagging",
    "insiders know",
    "live editorial signal",
    "PMN surfaced this",
]


def _headline_intent(narrative: NarrativeCandidate) -> str:
    lead = narrative.lead_candidate
    window = lead.dominant_window
    delta = lead.deltas.get(window, 0)
    direction = "rise" if delta > 0 else "fall"
    entity = lead.question[:50]

    if narrative.story_type == StoryType.REVERSAL:
        return f"{entity} odds reverse after {direction}"
    if narrative.story_type == StoryType.THRESHOLD_CROSSING:
        return f"{entity} crosses key probability threshold"
    if narrative.story_type == StoryType.SUSTAINED_BELIEF_SHIFT:
        return f"{entity}: a sustained belief shift over {window}"
    if narrative.story_type == StoryType.BREAKING_MOVE:
        return f"{entity} moves sharply in {window}"
    return f"{entity} reprices in {window}"


def _subtitle_intent(narrative: NarrativeCandidate) -> str:
    lead = narrative.lead_candidate
    prob = lead.current_probability
    prev = lead.previous_probability
    window = lead.dominant_window
    delta = lead.deltas.get(window, 0)
    if prob is not None and prev is not None and delta:
        verb = "rose" if delta > 0 else "fell"
        return f"Odds {verb} from {prev:.0f}% to {prob:.0f}% over the {window} window."
    return f"Prediction-market odds shifted over the {window} window."


def _article_type(route: Route, story_type: StoryType) -> str:
    if route == Route.HERO:
        return "lead_story"
    if route == Route.HOMEPAGE:
        return "homepage_card"
    if route == Route.BRIEF:
        return "brief"
    if route == Route.LIVE_MOVE:
        return "live_move_strip"
    if route == Route.API_ONLY:
        return "api_edge_alert"
    return "data_only"


def _target_outputs(route: Route) -> list[str]:
    outputs: list[str] = []
    if route in {Route.HERO, Route.HOMEPAGE}:
        outputs.extend(["homepage", "story_page", "share_card"])
    if route == Route.BRIEF:
        outputs.extend(["homepage_brief", "story_page"])
    if route == Route.LIVE_MOVE:
        outputs.append("live_move_strip")
    if route in {Route.API_ONLY, Route.HERO, Route.HOMEPAGE, Route.BRIEF, Route.LIVE_MOVE}:
        outputs.append("api")
    return outputs


def build_report_plan(narrative: NarrativeCandidate) -> ReportPlan:
    """Build a structured report plan for a narrative candidate."""
    lead = narrative.lead_candidate
    window = lead.dominant_window
    delta = lead.deltas.get(window, 0)
    prob = lead.current_probability
    prev = lead.previous_probability

    what_changed = f"Probability moved {abs(delta):.1f} points in the {window} window."
    if prob is not None and prev is not None:
        direction = "higher" if delta > 0 else "lower"
        what_changed = f"Odds moved from {prev:.0f}% to {prob:.0f}%, {abs(delta):.0f} points {direction} over {window}."

    why_now = f"Fresh prediction-market repricing detected at {lead.detected_at}."
    if narrative.strongest_evidence:
        why_now = f"Confirmed by: {', '.join(narrative.strongest_evidence[:2])}."

    why_matters = "Money and probability are concentrating around a defined future outcome."
    category = str(lead.category or "").upper()
    if category in {"WORLD", "POLITICS"}:
        why_matters = "Market-implied odds can surface geopolitical or political shifts before traditional coverage converges."
    elif category in {"MACRO", "CRYPTO"}:
        why_matters = "Traders are repricing expectations around policy, liquidity, or price-sensitive events."
    elif category == "TECH":
        why_matters = "Tech contracts reveal whether a product, policy, or company narrative is strengthening."

    probability_summary = f"Current implied probability: {prob:.0f}%" if prob is not None else "Probability not available."

    caveats = ["Market-implied probability is not certainty -- conditions can change quickly."]
    if narrative.counter_signals:
        caveats.append(f"Counter-signals: {', '.join(narrative.counter_signals[:2])}.")

    return ReportPlan(
        story_type=narrative.story_type,
        headline_intent=_headline_intent(narrative),
        subtitle_intent=_subtitle_intent(narrative),
        article_type=_article_type(narrative.route, narrative.story_type),
        evidence_bullets=narrative.strongest_evidence[:4],
        what_changed=what_changed,
        why_now=why_now,
        why_it_matters=why_matters,
        probability_summary=probability_summary,
        caveats=caveats,
        forbidden_phrases=list(_FORBIDDEN_PHRASES),
        rewrite_decision="new",
        target_outputs=_target_outputs(narrative.route),
    )
