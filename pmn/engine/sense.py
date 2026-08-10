"""PMN Sense layer: convert raw delta signals into MarketEventCandidates.

This is the first engine step after trigger detection. It merges multiple
windows for the same market and builds a clean candidate object.
"""

from __future__ import annotations

from typing import Any

from ..curation.clustering import cluster_key
from ..editorial.window_selector import (
    group_signals_by_market,
    merge_deltas_for_candidate,
    select_dominant_window,
)
from .types import MarketEventCandidate


def _collect_trigger_types(signals: list[dict[str, Any]]) -> list[str]:
    """Collect unique trigger types from all signals for a market."""
    seen: set[str] = set()
    result: list[str] = []
    for sig in signals:
        tt = sig.get("trigger_type")
        if tt and tt not in seen:
            seen.add(tt)
            result.append(tt)
    return result


def _collect_reason_codes(signals: list[dict[str, Any]]) -> list[str]:
    """Collect unique reason codes from all signals for a market."""
    seen: set[str] = set()
    result: list[str] = []
    for sig in signals:
        codes = sig.get("reason_codes")
        if isinstance(codes, str):
            try:
                import json
                codes = json.loads(codes)
            except Exception:
                codes = []
        if isinstance(codes, list):
            for code in codes:
                if code and code not in seen:
                    seen.add(code)
                    result.append(code)
    return result


def _best_severity(signals: list[dict[str, Any]]) -> str:
    order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    best = "low"
    best_rank = 0
    for sig in signals:
        sev = sig.get("severity", "low")
        rank = order.get(sev, 0)
        if rank > best_rank:
            best_rank = rank
            best = sev
    return best


def _max_confidence(signals: list[dict[str, Any]]) -> float:
    return max(
        (sig.get("confidence") or 0 for sig in signals),
        default=0.0,
    )


def _latest_detected_at(signals: list[dict[str, Any]]) -> str:
    latest = ""
    for sig in signals:
        dt = sig.get("detected_at") or ""
        if dt > latest:
            latest = dt
    return latest


def build_market_event_candidates(signals: list[dict[str, Any]]) -> list[MarketEventCandidate]:
    """Build MarketEventCandidates from raw trigger signals.

    One candidate per market, with all windows merged.
    """
    grouped = group_signals_by_market(signals)
    candidates: list[MarketEventCandidate] = []

    for market_id, sigs in grouped.items():
        if not sigs:
            continue

        selection = select_dominant_window(sigs)
        dominant = selection["dominant_signal"]
        all_sigs = selection["all_signals"]

        question = dominant.get("question") or ""
        category = dominant.get("category") or ""
        if not question:
            # Fallback to any signal with a question
            for s in all_sigs:
                if s.get("question"):
                    question = s["question"]
                    if s.get("category"):
                        category = s["category"]
                    break

        ck = cluster_key(question, category)
        slug = str(dominant.get("slug") or market_id).replace(":", "-")

        deltas = merge_deltas_for_candidate(all_sigs)
        volumes: dict[str, float | None] = {}
        liquidities: dict[str, float | None] = {}
        for s in all_sigs:
            w = s.get("window")
            if w:
                volumes[w] = s.get("volume_24h")
                liquidities[w] = s.get("liquidity")

        candidate = MarketEventCandidate(
            market_id=market_id,
            source=dominant.get("source") or "Unknown",
            question=question,
            slug=slug,
            category=category,
            cluster_key=ck,
            current_probability=dominant.get("current_probability"),
            previous_probability=dominant.get("previous_probability"),
            deltas=deltas,
            volumes=volumes,
            liquidities=liquidities,
            dominant_window=selection["dominant_window"],
            supporting_windows=selection["supporting_windows"],
            trigger_types=_collect_trigger_types(all_sigs),
            reason_codes=_collect_reason_codes(all_sigs),
            severity=_best_severity(all_sigs),
            confidence=_max_confidence(all_sigs),
            detected_at=_latest_detected_at(all_sigs),
            updated_at=_latest_detected_at(all_sigs),
        )
        candidates.append(candidate)

    return candidates
