"""PMN Synthesize layer: turn market-event candidates into narrative candidates.

Groups by cluster, picks a lead market, decides narrative angle, and recommends
output route. This is where PMN decides "what is the story here?"
"""

from __future__ import annotations

from typing import Any

from .types import MarketEventCandidate, NarrativeCandidate, Route, StoryType


def _cluster_group_key(candidate: MarketEventCandidate) -> str:
    return candidate.cluster_key or "misc:unknown"


def _narrative_angle_for(candidate: MarketEventCandidate) -> str:
    """Build a simple narrative angle string from the dominant signal."""
    window = candidate.dominant_window
    delta = candidate.deltas.get(window, 0)
    direction = "rise" if delta > 0 else "fall"
    triggers = candidate.trigger_types

    if "reversal" in triggers:
        return f"{candidate.question[:60]}: odds reversed sharply in {window}"
    if "threshold_crossing" in triggers:
        return f"{candidate.question[:60]}: crossed key threshold at {window}"
    if "breakout" in triggers:
        return f"{candidate.question[:60]}: broke to new {window} high"
    if window in {"14d", "30d"}:
        return f"{candidate.question[:60]}: sustained belief shift over {window}"
    if window in {"3d", "7d"}:
        return f"{candidate.question[:60]}: narrative building over {window}"
    if window in {"5m", "15m", "1h"}:
        return f"{candidate.question[:60]}: sharp {direction} in {window}"
    return f"{candidate.question[:60]}: repricing in {window}"


def _strongest_evidence(candidate: MarketEventCandidate) -> list[str]:
    """List strongest evidence strings for the narrative."""
    evidence: list[str] = []
    window = candidate.dominant_window
    delta = candidate.deltas.get(window, 0)
    prob = candidate.current_probability
    prev = candidate.previous_probability

    if delta:
        evidence.append(f"{abs(delta):.1f}-point move in {window}")
    if prob is not None and prev is not None:
        evidence.append(f"probability shifted from {prev:.0f}% to {prob:.0f}%")

    vol = candidate.volumes.get(window)
    if vol and vol >= 100_000:
        evidence.append(f"${vol:,.0f} 24h volume")
    elif vol and vol >= 10_000:
        evidence.append(f"${vol:,.0f} 24h volume")

    liq = candidate.liquidities.get(window)
    if liq and liq >= 500_000:
        evidence.append(f"${liq:,.0f} liquidity")

    if "reversal" in candidate.trigger_types:
        evidence.append("reversal detected vs prior trend")
    if "threshold_crossing" in candidate.trigger_types:
        evidence.append("crossed major probability threshold")

    return evidence


def _counter_signals(candidate: MarketEventCandidate) -> list[str]:
    """Detect conflicting evidence across windows."""
    counters: list[str] = []
    dom_window = candidate.dominant_window
    dom_delta = candidate.deltas.get(dom_window, 0)

    # If another window shows opposite direction
    for w, d in candidate.deltas.items():
        if w == dom_window:
            continue
        if dom_delta * d < 0 and abs(d) >= 3:
            counters.append(f"{w} shows opposite {d:+.1f} move")

    # Near-settled warning
    prob = candidate.current_probability
    if prob is not None and (prob <= 2 or prob >= 98):
        counters.append("market is near settled")

    return counters


def synthesize_narrative_candidates(
    candidates: list[MarketEventCandidate],
) -> list[NarrativeCandidate]:
    """Group candidates by cluster and build narrative candidates.

    Each cluster gets one lead candidate. Supporting candidates are kept as
    context but do not generate their own public stories.
    """
    by_cluster: dict[str, list[MarketEventCandidate]] = {}
    for cand in candidates:
        ck = _cluster_group_key(cand)
        by_cluster.setdefault(ck, []).append(cand)

    narratives: list[NarrativeCandidate] = []
    for ck, cands in by_cluster.items():
        if not cands:
            continue

        # Pick lead: highest motion score, then attention, then freshness
        def lead_sort_key(c: MarketEventCandidate) -> tuple[float, float, str]:
            dom_delta = abs(c.deltas.get(c.dominant_window, 0))
            # crude attention proxy: volume + delta
            vol = c.volumes.get(c.dominant_window) or 0
            return (dom_delta + min(vol / 100_000, 10), dom_delta, c.detected_at)

        sorted_cands = sorted(cands, key=lead_sort_key, reverse=True)
        lead = sorted_cands[0]
        supporting = sorted_cands[1:]

        narrative = NarrativeCandidate(
            cluster_key=ck,
            lead_market_id=lead.market_id,
            lead_candidate=lead,
            supporting_candidates=supporting,
            narrative_angle=_narrative_angle_for(lead),
            strongest_evidence=_strongest_evidence(lead),
            counter_signals=_counter_signals(lead),
        )
        narratives.append(narrative)

    return narratives


def apply_route_to_narratives(
    narratives: list[NarrativeCandidate],
    route_map: dict[str, Route],
) -> list[NarrativeCandidate]:
    """Apply precomputed routes to narrative candidates."""
    for nar in narratives:
        nar.route = route_map.get(nar.lead_market_id, Route.TRACK_ONLY)
    return narratives
