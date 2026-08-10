"""PMN Editorial layer: scoring, topics, deduplication, window selection, routing."""

from .scoring import score_candidate, score_candidates, compute_layered_scores
from .topics import TopicClass, topic_class_for, brand_fit_score, attention_score
from .dedupe import DuplicationTracker, duplication_penalty
from .window_selector import select_dominant_window, group_signals_by_market
from .routing import route_candidate, route_candidates

__all__ = [
    "score_candidate",
    "score_candidates",
    "compute_layered_scores",
    "TopicClass",
    "topic_class_for",
    "brand_fit_score",
    "attention_score",
    "DuplicationTracker",
    "duplication_penalty",
    "select_dominant_window",
    "group_signals_by_market",
    "route_candidate",
    "route_candidates",
]
