"""Deterministic baselines for signal classification and quality.

These are the benchmarks. Any model or prompt must beat these before adoption.
"""

from typing import Any

from ..curation.policy import is_serious_news_topic, is_weird_or_low_quality


def baseline_classify_serious(question: str, category: str | None = None) -> dict[str, Any]:
    """Rule-based serious/weird classifier."""
    if is_weird_or_low_quality(question, category):
        return {"seriousness": "weird", "confidence": 1.0, "source": "rule"}
    if is_serious_news_topic(question, category):
        return {"seriousness": "serious", "confidence": 1.0, "source": "rule"}
    return {"seriousness": "low_quality", "confidence": 0.5, "source": "rule"}


def baseline_classify_publishable(
    question: str,
    delta_points: float | None,
    volume_24h: float | None,
    editorial_score: float | None,
) -> dict[str, Any]:
    """Rule-based publishable signal classifier."""
    score = editorial_score or 0
    delta = abs(delta_points or 0)
    vol = volume_24h or 0

    if score > 70 and delta >= 5 and vol >= 50_000:
        return {"is_publishable": True, "confidence": 0.9, "source": "rule"}
    if score > 50 and delta >= 3 and vol >= 10_000:
        return {"is_publishable": True, "confidence": 0.7, "source": "rule"}
    return {"is_publishable": False, "confidence": 0.8, "source": "rule"}


def baseline_priority(editorial_score: float | None) -> dict[str, Any]:
    """Rule-based priority assignment."""
    score = editorial_score or 0
    if score > 85:
        return {"priority": "lead_candidate", "confidence": 0.9, "source": "rule"}
    if score > 60:
        return {"priority": "story_candidate", "confidence": 0.8, "source": "rule"}
    if score > 30:
        return {"priority": "browse_only", "confidence": 0.7, "source": "rule"}
    return {"priority": "reject", "confidence": 0.9, "source": "rule"}


def baseline_headline(question: str, probability: float | None, delta_points: float | None) -> dict[str, Any]:
    """Template headline baseline."""
    prob = probability or 0
    delta = delta_points or 0
    direction = "rises" if delta > 0 else "falls" if delta < 0 else "shifts"
    headline = f"{question}: Probability {direction} to {prob:.0f}%"
    return {"headline": headline, "source": "template"}


def baseline_cluster(question: str, category: str | None = None) -> dict[str, Any]:
    """Cluster-key baseline using the existing clustering engine."""
    from ..curation.clustering import cluster_key
    ck = cluster_key(question, category)
    return {"cluster_key": ck, "source": "rule"}
