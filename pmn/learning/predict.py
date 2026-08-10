"""Prediction helpers using simple weighted linear models."""

from __future__ import annotations

import math
from typing import Any

try:
    import numpy as np

    _HAS_NUMPY = True
except Exception:  # pragma: no cover
    _HAS_NUMPY = False


def _sigmoid(z: float) -> float:
    """Stable sigmoid clamped to avoid overflow."""
    if z > 500:
        return 1.0
    if z < -500:
        return 0.0
    try:
        return 1.0 / (1.0 + math.exp(-z))
    except OverflowError:
        return 1.0 if z > 0 else 0.0


def _linear_score(feature_vector: dict[str, Any], weights: dict[str, Any]) -> float:
    """Compute a sigmoid-scored linear combination of overlapping features."""
    intercept = float(weights.get("intercept", 0.0))
    vals: list[float] = []
    w: list[float] = []

    for k, v in weights.items():
        if k == "intercept":
            continue
        if not isinstance(v, (int, float)):
            continue
        fv = feature_vector.get(k)
        if fv is None:
            continue
        try:
            vals.append(float(fv))
            w.append(float(v))
        except (TypeError, ValueError):
            continue

    if not vals:
        return 0.5

    if _HAS_NUMPY:
        dot = float(np.dot(np.array(vals, dtype=float), np.array(w, dtype=float)))
    else:
        dot = sum(v * weight for v, weight in zip(vals, w))

    z = dot + intercept
    return _sigmoid(z)


def predict_publishable_score(
    feature_vector: dict[str, Any],
    weights: dict[str, Any],
) -> float:
    """Return 0-1 probability that a signal should be published."""
    return round(_linear_score(feature_vector, weights), 4)


def predict_lead_candidate_score(
    feature_vector: dict[str, Any],
    weights: dict[str, Any],
) -> float:
    """Return 0-1 probability that a signal is lead-story material."""
    base = _linear_score(feature_vector, weights)
    seriousness = feature_vector.get("topic_seriousness") or 0.0
    confirmation = feature_vector.get("cluster_confirmation_score")
    penalty = (feature_vector.get("near_settled_penalty") or 0.0) / 100.0
    adjustment = (
        seriousness * 0.1
        + ((confirmation if confirmation is not None else 0.0) * 0.1)
        - penalty * 0.2
    )
    score = base + adjustment
    return round(max(0.0, min(1.0, score)), 4)
