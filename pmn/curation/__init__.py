"""PMN deterministic curation engine: policy, clustering, and scoring."""

from .policy import (
    load_policy,
    is_excluded_market,
    is_serious_news_topic,
    is_weird_or_low_quality,
    freshness_score,
)
from .clustering import cluster_key, CLUSTER_RULES
from .scoring import score_signals, rank_signals, diversify_by_cluster

__all__ = [
    "load_policy",
    "is_excluded_market",
    "is_serious_news_topic",
    "is_weird_or_low_quality",
    "freshness_score",
    "cluster_key",
    "CLUSTER_RULES",
    "score_signals",
    "rank_signals",
    "diversify_by_cluster",
]
