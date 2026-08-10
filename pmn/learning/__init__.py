"""PMN Gen 3-5 Learning System.

Rankers, model registry, champion/challenger, bandits, and feedback attribution.
"""

from .features import build_feature_vector, FEATURE_VERSION
from .ranker import rank_signals_hybrid, load_ranker, DEFAULT_RANKER_PATH
from .model_registry import register_model, get_champion, list_models
from .predict import predict_publishable_score

__all__ = [
    "build_feature_vector",
    "FEATURE_VERSION",
    "rank_signals_hybrid",
    "load_ranker",
    "DEFAULT_RANKER_PATH",
    "register_model",
    "get_champion",
    "list_models",
    "predict_publishable_score",
]
