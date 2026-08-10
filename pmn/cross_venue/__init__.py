"""Canonical cross-venue proposition graph and fail-closed comparison gates."""

from .relationships import (
    RELATIONSHIP_CLASSES,
    RULE_VERSION,
    allow_arbitrage_claim,
    allow_direct_price_comparison,
    build_proposition_evidence,
    calculate_probability_spread,
    candidate_title_similarity,
    validate_relationship,
)
from .candidates import (
    CANDIDATE_RULE_VERSION,
    hydrate_exact_provider_details,
    select_mapping_candidates,
)

__all__ = [
    "RELATIONSHIP_CLASSES",
    "RULE_VERSION",
    "allow_arbitrage_claim",
    "allow_direct_price_comparison",
    "build_proposition_evidence",
    "calculate_probability_spread",
    "candidate_title_similarity",
    "validate_relationship",
    "CANDIDATE_RULE_VERSION",
    "hydrate_exact_provider_details",
    "select_mapping_candidates",
]
