"""PMN lightweight learning hooks.

This module provides practical, low-cost learning infrastructure:
- feedback aggregation helpers
- evaluation metrics
- replay label generation
- champion/challenger routing hooks

It intentionally does not train neural models. Deterministic rules + simple
learned weights are the starting point.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_LEARN_DIR = Path(__file__).resolve().parent.parent.parent / "out" / "learning"


@dataclass
class SignalOutcome:
    """Outcome label for a signal after it has been live."""

    signal_id: str
    market_id: str
    label: str = "unknown"  # valuable_edge, good_public_story, api_only, noise, duplicate, late
    confidence: float = 0.0
    features: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "market_id": self.market_id,
            "label": self.label,
            "confidence": self.confidence,
            "features": self.features,
            "notes": self.notes,
        }


def _learn_dir(path: Path | None = None) -> Path:
    d = path or DEFAULT_LEARN_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def record_signal_outcome(
    outcome: SignalOutcome,
    learn_dir: Path | None = None,
) -> Path:
    """Persist a single signal outcome to JSONL for later training."""
    d = _learn_dir(learn_dir)
    path = d / "signal_outcomes.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(outcome.to_dict(), ensure_ascii=False, default=str) + "\n")
    return path


def weak_label_from_outcome(
    signal: dict[str, Any],
    later_prob: float | None,
    initial_delta: float,
    engagement_score: float = 0.0,
) -> SignalOutcome:
    """Generate a weak label from post-signal market behavior.

    Rules:
    - If market continued in same direction: valuable_edge
    - If engagement high: good_public_story
    - If reversed quickly with low liquidity: noise
    - Otherwise: api_only or unknown
    """
    sig_id = signal.get("signal_id", "unknown")
    market_id = signal.get("market_id", "unknown")
    notes: list[str] = []

    if later_prob is None:
        return SignalOutcome(sig_id, market_id, "unknown", 0.5, notes=["no later price"])

    continued = (later_prob - signal.get("current_probability", later_prob)) * initial_delta
    if continued > 0 and abs(later_prob - signal.get("current_probability", later_prob)) >= 2:
        label = "valuable_edge"
        confidence = 0.7
        notes.append("market continued in signal direction")
    elif engagement_score >= 0.7:
        label = "good_public_story"
        confidence = 0.6
        notes.append("high engagement")
    elif continued < -3:
        label = "noise"
        confidence = 0.6
        notes.append("market reversed against signal")
    elif engagement_score <= 0.2:
        label = "api_only"
        confidence = 0.5
        notes.append("low engagement")
    else:
        label = "api_only"
        confidence = 0.5
        notes.append("no strong outcome signal")

    return SignalOutcome(
        signal_id=sig_id,
        market_id=market_id,
        label=label,
        confidence=confidence,
        features=dict(signal),
        notes=notes,
    )


def evaluate_routed_candidates(
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute lightweight evaluation metrics for a batch of routed candidates."""
    total = len(candidates)
    if total == 0:
        return {"total": 0}

    routes: dict[str, int] = {}
    story_types: dict[str, int] = {}
    topic_classes: dict[str, int] = {}
    total_duplication_penalty = 0.0
    total_confidence = 0.0

    for c in candidates:
        r = c.get("route", "unknown")
        routes[r] = routes.get(r, 0) + 1
        st = c.get("story_type", "unknown")
        story_types[st] = story_types.get(st, 0) + 1
        tc = c.get("topic_class", "unknown")
        topic_classes[tc] = topic_classes.get(tc, 0) + 1
        scores = c.get("scores", {})
        total_duplication_penalty += scores.get("duplication_penalty", 0)
        total_confidence += c.get("confidence", 0)

    return {
        "total": total,
        "routes": routes,
        "story_types": story_types,
        "topic_classes": topic_classes,
        "avg_duplication_penalty": round(total_duplication_penalty / total, 2),
        "avg_confidence": round(total_confidence / total, 4),
        "duplicate_rate": round(
            sum(1 for c in candidates if c.get("is_duplicate_suppressed")) / total, 4
        ),
    }


def update_learned_weights(
    outcomes: list[SignalOutcome],
    current_weights: dict[str, float] | None = None,
    learning_rate: float = 0.01,
) -> dict[str, float]:
    """Simple online weight update based on outcome labels.

    Moves weights slightly toward successful score components and away from
    unsuccessful ones. Keeps weights explainable.
    """
    weights = dict(current_weights) if current_weights else {
        "attention": 0.24,
        "narrative": 0.20,
        "conviction": 0.18,
        "motion": 0.16,
        "freshness": 0.10,
        "brand_fit": 0.12,
    }

    positive_labels = {"valuable_edge", "good_public_story"}
    negative_labels = {"noise", "duplicate", "low_attention"}

    for out in outcomes:
        feats = out.features.get("scores", {})
        if not isinstance(feats, dict):
            continue
        for key in weights:
            val = feats.get(key, 0) / 100.0  # normalize
            if out.label in positive_labels:
                weights[key] += learning_rate * val * out.confidence
            elif out.label in negative_labels:
                weights[key] -= learning_rate * val * out.confidence

    # Renormalize to sum 1.0
    total = sum(weights.values())
    if total > 0:
        weights = {k: round(v / total, 4) for k, v in weights.items()}
    return weights
