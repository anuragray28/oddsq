from __future__ import annotations

import sqlite3

import pytest

from pmn.cross_venue.relationships import (
    RELATIONSHIP_CLASSES,
    allow_arbitrage_claim,
    allow_direct_price_comparison,
    build_proposition_evidence,
    calculate_probability_spread,
    candidate_title_similarity,
    validate_relationship,
)
from pmn.cross_venue.storage import (
    persist_relationship,
    relationship_evidence,
    upsert_canonical_event,
    upsert_canonical_proposition,
    upsert_venue_mapping,
)
from pmn.reporter.prompt_registry import load_prompt_contract
from pmn.storage.db import execute_schema


def _evidence(source: str, **changes):
    base = {
        "source": source,
        "source_market_id": f"{source}-market",
        "source_event_id": f"{source}-event",
        "market_id": f"{source}:market",
        "title": "Will the Federal Reserve cut rates by June 2027?",
        "canonical_event_id": "event-fed-2027",
        "canonical_proposition_key": "fed-cut-by-2027-06-30",
        "subject": "federal reserve",
        "predicate": "cuts rates by",
        "object": "june 30 2027",
        "outcomes": ("no", "yes"),
        "outcome_side": "yes",
        "close_time": "2027-06-30T23:59:00Z",
        "resolution_time": "2027-07-01T12:00:00Z",
        "resolution_source": "https://federalreserve.gov",
        "jurisdiction": "us",
        "rules_sha256": "a" * 64,
        "rules_complete": True,
        "exclusivity_group": "",
        "probability": 60.0 if source == "polymarket" else 56.0,
        "observed_at": "2026-07-16T09:00:00Z",
        "public_eligible": True,
        "tradable": True,
    }
    base.update(changes)
    return base


def _db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    execute_schema(conn)
    return conn


def test_six_relationship_classes_are_explicit_and_stable():
    assert RELATIONSHIP_CLASSES == (
        "exact_equivalent",
        "related_proposition",
        "mutually_exclusive",
        "confirming_context",
        "contradicting_context",
        "unrelated",
    )


def test_title_similarity_is_retrieval_only_and_cannot_prove_equivalence():
    left = build_proposition_evidence({"source": "Polymarket", "question": "Will X happen?"})
    right = build_proposition_evidence({"source": "Kalshi", "question": "Will X happen?"})
    assert candidate_title_similarity(left, right) == 1.0
    decision = validate_relationship(left, right, "exact_equivalent")
    assert decision["accepted"] is False
    assert "same_canonical_event" in decision["rejection_reasons"]
    assert "complete_rules" in decision["rejection_reasons"]


def test_exact_equivalence_allows_fresh_public_spread_only():
    left = _evidence("polymarket")
    right = _evidence("kalshi")
    decision = validate_relationship(left, right, "exact_equivalent")
    assert decision["accepted"] is True
    assert allow_direct_price_comparison(decision, left, right) is True
    assert calculate_probability_spread(decision, left, right) == 4.0


@pytest.mark.parametrize(
    "field,value,gate",
    [
        ("canonical_proposition_key", "different", "same_proposition_key"),
        ("outcomes", ("candidate-a", "candidate-b"), "same_outcomes"),
        ("close_time", "2027-07-31T23:59:00Z", "same_close_time"),
        ("resolution_source", "different source", "same_resolution_source"),
        ("jurisdiction", "uk", "same_jurisdiction"),
        ("rules_sha256", "b" * 64, "same_rules"),
        ("outcome_side", "no", "same_outcome_side"),
    ],
)
def test_exact_equivalence_rejects_material_mismatch(field, value, gate):
    decision = validate_relationship(_evidence("polymarket"), _evidence("kalshi", **{field: value}), "exact_equivalent")
    assert decision["accepted"] is False
    assert gate in decision["rejection_reasons"]


def test_projected_rules_are_not_complete_equivalence_evidence():
    projected = build_proposition_evidence({
        "source": "Kalshi",
        "source_market_id": "KX1",
        "question": "Will X happen?",
        "rules_primary": "Primary",
        "rules_secondary": "excerpt",
        "rules_secondary_length": 900,
        "rules_secondary_sha256": "c" * 64,
    })
    assert projected["rules_sha256"] == "c" * 64
    assert projected["rules_complete"] is False


def test_complete_rules_fingerprint_includes_primary_and_secondary_text():
    first = build_proposition_evidence({
        "source": "Kalshi",
        "question": "Will X happen?",
        "rules_primary": "Resolve from source A",
        "rules_secondary": "At midnight UTC",
    })
    second = build_proposition_evidence({
        "source": "Polymarket",
        "question": "Will X happen?",
        "rules_primary": "Resolve from source B",
        "rules_secondary": "At midnight UTC",
    })
    assert first["rules_complete"] is True
    assert second["rules_complete"] is True
    assert first["rules_sha256"] != second["rules_sha256"]


def test_related_and_context_relationships_require_verified_basis():
    left = _evidence("polymarket", canonical_proposition_key="a")
    right = _evidence("kalshi", canonical_proposition_key="b")
    rejected = validate_relationship(left, right, "related_proposition", relationship_basis=["same policy event"])
    accepted = validate_relationship(
        left, right, "related_proposition", relationship_basis=["same policy event"], basis_verified=True
    )
    confirming = validate_relationship(
        left, right, "confirming_context", relationship_basis=["same official decision"], basis_verified=True
    )
    contradicting = validate_relationship(
        left, right, "contradicting_context", relationship_basis=["opposing verified implication"], basis_verified=True
    )
    assert rejected["accepted"] is False
    assert accepted["accepted"] is True
    assert confirming["accepted"] is True
    assert contradicting["accepted"] is True
    assert not accepted["direct_price_comparison_allowed"]


def test_mutual_exclusivity_requires_explicit_group():
    left = _evidence("polymarket", canonical_proposition_key="candidate-a", exclusivity_group="winner")
    right = _evidence("kalshi", canonical_proposition_key="candidate-b", exclusivity_group="winner")
    accepted = validate_relationship(left, right, "mutually_exclusive", basis_verified=True)
    rejected = validate_relationship(left, {**right, "exclusivity_group": "other"}, "mutually_exclusive", basis_verified=True)
    assert accepted["accepted"] is True
    assert rejected["accepted"] is False


def test_direct_comparison_rejects_shadow_or_stale_observations():
    left = _evidence("polymarket")
    right = _evidence("kalshi")
    decision = validate_relationship(left, right, "exact_equivalent")
    assert not allow_direct_price_comparison(decision, {**left, "public_eligible": False}, right)
    assert not allow_direct_price_comparison(
        decision, left, {**right, "observed_at": "2026-07-16T10:00:00Z"}
    )
    with pytest.raises(ValueError, match="not permitted"):
        calculate_probability_spread(decision, {**left, "public_eligible": False}, right)


def test_arbitrage_claim_requires_every_execution_gate():
    left = _evidence("polymarket")
    right = _evidence("kalshi")
    decision = validate_relationship(left, right, "exact_equivalent")
    gates = {
        "rules_verified": True,
        "timing_verified": True,
        "fees_verified": True,
        "liquidity_verified": True,
        "execution_verified": True,
        "jurisdiction_verified": True,
    }
    assert allow_arbitrage_claim(decision, left, right, gates)
    assert not allow_arbitrage_claim(decision, left, right, {**gates, "fees_verified": False})


def test_additive_graph_schema_persists_provenance_and_audit():
    conn = _db()
    event_id = upsert_canonical_event(conn, {
        "canonical_event_id": "event-fed-2027",
        "title": "Federal Reserve policy through June 2027",
        "category": "MACRO",
        "graph_version": "graph-v1",
    })
    proposition_id = upsert_canonical_proposition(conn, {
        "canonical_proposition_id": "prop-fed-cut",
        "canonical_event_id": event_id,
        "subject": "Federal Reserve",
        "predicate": "cuts rates by",
        "object": "June 30 2027",
        "outcomes": ["yes", "no"],
        "close_time": "2027-06-30T23:59:00Z",
        "resolution_time": "2027-07-01T12:00:00Z",
        "resolution_source": "https://federalreserve.gov",
        "jurisdiction": "US",
        "rules_sha256": "a" * 64,
        "proposition_key": "fed-cut-by-2027-06-30",
        "graph_version": "graph-v1",
    })
    mappings = []
    for source in ("Polymarket", "Kalshi"):
        mappings.append(upsert_venue_mapping(conn, {
            "canonical_proposition_id": proposition_id,
            "source": source,
            "source_market_id": f"{source}-1",
            "relationship_class": "exact_equivalent",
            "confidence": 1.0,
            "rules_verified": True,
            "deadlines_verified": True,
            "outcomes_verified": True,
            "resolution_source_verified": True,
            "jurisdiction_verified": True,
            "mapping_method": "deterministic-plus-review",
            "status": "accepted",
            "evidence": {"rules_sha256": "a" * 64},
        }, actor="test"))
    decision = validate_relationship(_evidence("polymarket"), _evidence("kalshi"), "exact_equivalent")
    relationship_id = persist_relationship(conn, mappings[1], mappings[0], decision, confidence=1.0, actor="test")
    stored = relationship_evidence(conn, relationship_id)
    assert stored["accepted"] == 1
    assert stored["left_mapping_id"] < stored["right_mapping_id"]
    assert stored["direct_price_comparison_allowed"] == 1
    assert stored["arbitrage_claim_allowed"] == 0
    assert conn.execute("SELECT COUNT(*) FROM cross_venue_mapping_audit").fetchone()[0] == 5


def test_rejected_relationship_cannot_receive_positive_confidence():
    conn = _db()
    decision = validate_relationship({}, {}, "exact_equivalent")
    with pytest.raises(ValueError, match="confidence exceeds"):
        persist_relationship(conn, "mapping-a", "mapping-b", decision, confidence=0.1)


def test_cross_venue_prompt_uses_new_six_class_contract():
    contract = load_prompt_contract("cross_venue")
    assert contract.version == "oddsq-v5-cross-venue-20260716.2"
    prompt = " ".join(contract.data["instructions"]).lower()
    for phrase in (
        "exact equivalent",
        "related proposition",
        "mutually exclusive",
        "confirming context",
        "contradicting context",
        "unrelated",
    ):
        assert phrase in prompt
