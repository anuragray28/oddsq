"""Deterministic relationship validation for cross-venue propositions.

Similarity is deliberately limited to candidate retrieval. A direct numerical
comparison requires a separately verified exact-equivalence decision.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Iterable


RULE_VERSION = "oddsq-cross-venue-relationships-20260716.1"
RELATIONSHIP_CLASSES = (
    "exact_equivalent",
    "related_proposition",
    "mutually_exclusive",
    "confirming_context",
    "contradicting_context",
    "unrelated",
)

_EXACT_GATES = (
    "different_venues",
    "same_canonical_event",
    "same_proposition_key",
    "same_subject",
    "same_predicate",
    "same_object",
    "same_outcomes",
    "same_close_time",
    "same_resolution_time",
    "same_resolution_source",
    "same_jurisdiction",
    "same_rules",
    "complete_rules",
    "same_outcome_side",
)


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).lower()


def _timestamp(value: Any) -> str:
    if value in (None, ""):
        return ""
    raw = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _outcomes(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError, json.JSONDecodeError):
            value = [part for part in value.split(",")]
    if not isinstance(value, (list, tuple, set)):
        return ()
    return tuple(sorted({_text(item) for item in value if _text(item)}))


def _settlement_source(value: Any) -> str:
    if isinstance(value, list):
        normalized = []
        for item in value:
            if isinstance(item, dict):
                normalized.append(_text(item.get("url") or item.get("name")))
            else:
                normalized.append(_text(item))
        return "|".join(sorted(item for item in normalized if item))
    if isinstance(value, dict):
        return _text(value.get("url") or value.get("name"))
    return _text(value)


def _rules_evidence(record: dict[str, Any]) -> tuple[str, bool]:
    explicit_full_hash = _text(record.get("rules_sha256"))
    secondary_hash = _text(record.get("rules_secondary_sha256"))
    primary = str(record.get("rules_primary") or "").strip()
    secondary = str(record.get("rules_secondary") or "").strip()
    reported_length = record.get("rules_secondary_length")
    try:
        projected = reported_length not in (None, "") and int(reported_length) > len(secondary)
    except (TypeError, ValueError):
        projected = True
    if explicit_full_hash and record.get("rules_complete") is True:
        return explicit_full_hash, True
    complete = bool(primary and secondary and not projected)
    if not complete:
        return explicit_full_hash or secondary_hash, False
    if not primary and not secondary:
        return "", False
    canonical = json.dumps(
        {"primary": primary, "secondary": secondary},
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), complete


def build_proposition_evidence(record: dict[str, Any]) -> dict[str, Any]:
    """Project one venue market into mapping evidence without inferring semantics."""
    rules_sha256, rules_complete = _rules_evidence(record)
    event_id = record.get("canonical_event_id")
    proposition_key = record.get("canonical_proposition_key") or record.get("proposition_key")
    return {
        "source": _text(record.get("source")),
        "source_market_id": _text(record.get("source_market_id") or record.get("sourceMarketId")),
        "source_event_id": _text(record.get("source_event_id") or record.get("sourceEventId")),
        "market_id": _text(record.get("market_id")),
        "title": str(record.get("question") or record.get("title") or "").strip(),
        "canonical_event_id": _text(event_id),
        "canonical_proposition_key": _text(proposition_key),
        "subject": _text(record.get("canonical_subject") or record.get("subject")),
        "predicate": _text(record.get("canonical_predicate") or record.get("predicate")),
        "object": _text(record.get("canonical_object") or record.get("object")),
        "outcomes": _outcomes(record.get("canonical_outcomes") or record.get("outcomes")),
        "outcome_side": _text(record.get("outcome_side") or "yes"),
        "close_time": _timestamp(record.get("close_time") or record.get("market_end_date")),
        "resolution_time": _timestamp(record.get("resolution_time") or record.get("expected_expiration_time")),
        "resolution_source": _settlement_source(
            record.get("resolution_source") or record.get("settlement_sources")
        ),
        "jurisdiction": _text(record.get("jurisdiction")),
        "rules_sha256": rules_sha256,
        "rules_complete": rules_complete,
        "exclusivity_group": _text(record.get("exclusivity_group")),
        "probability": record.get("probability"),
        "observed_at": _timestamp(record.get("observed_at") or record.get("updated_at")),
        "public_eligible": bool(record.get("public_eligible")),
        "tradable": bool(record.get("tradable") or record.get("accepting_orders")),
    }


def candidate_title_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    """Return retrieval-only title similarity; never a mapping decision."""
    a = _text(left.get("title") or left.get("question"))
    b = _text(right.get("title") or right.get("question"))
    return round(SequenceMatcher(None, a, b).ratio(), 6) if a and b else 0.0


def _equal_nonempty(left: dict[str, Any], right: dict[str, Any], key: str) -> bool:
    return bool(left.get(key)) and left.get(key) == right.get(key)


def _exact_gates(left: dict[str, Any], right: dict[str, Any]) -> dict[str, bool]:
    return {
        "different_venues": bool(left.get("source") and right.get("source") and left["source"] != right["source"]),
        "same_canonical_event": _equal_nonempty(left, right, "canonical_event_id"),
        "same_proposition_key": _equal_nonempty(left, right, "canonical_proposition_key"),
        "same_subject": _equal_nonempty(left, right, "subject"),
        "same_predicate": _equal_nonempty(left, right, "predicate"),
        "same_object": left.get("object", "") == right.get("object", ""),
        "same_outcomes": _equal_nonempty(left, right, "outcomes"),
        "same_close_time": _equal_nonempty(left, right, "close_time"),
        "same_resolution_time": left.get("resolution_time", "") == right.get("resolution_time", ""),
        "same_resolution_source": _equal_nonempty(left, right, "resolution_source"),
        "same_jurisdiction": _equal_nonempty(left, right, "jurisdiction"),
        "same_rules": _equal_nonempty(left, right, "rules_sha256"),
        "complete_rules": bool(left.get("rules_complete") and right.get("rules_complete")),
        "same_outcome_side": _equal_nonempty(left, right, "outcome_side"),
    }


def validate_relationship(
    left: dict[str, Any],
    right: dict[str, Any],
    proposed_class: str,
    *,
    relationship_basis: Iterable[str] = (),
    basis_verified: bool = False,
) -> dict[str, Any]:
    """Validate a proposed six-class relationship; ambiguity fails closed."""
    if proposed_class not in RELATIONSHIP_CLASSES:
        raise ValueError(f"unsupported relationship class: {proposed_class}")
    exact = _exact_gates(left, right)
    reasons: list[str] = []
    accepted = False
    basis = tuple(str(item).strip() for item in relationship_basis if str(item).strip())

    if proposed_class == "exact_equivalent":
        reasons = [gate for gate in _EXACT_GATES if not exact[gate]]
        accepted = not reasons
    elif proposed_class == "related_proposition":
        accepted = bool(exact["same_canonical_event"] and basis_verified and basis)
        if not exact["same_canonical_event"]:
            reasons.append("different_or_missing_canonical_event")
        if not basis_verified or not basis:
            reasons.append("unverified_relationship_basis")
    elif proposed_class == "mutually_exclusive":
        accepted = bool(
            exact["same_canonical_event"]
            and left.get("exclusivity_group")
            and left.get("exclusivity_group") == right.get("exclusivity_group")
            and left.get("canonical_proposition_key") != right.get("canonical_proposition_key")
            and basis_verified
        )
        if not accepted:
            reasons.append("explicit_exclusivity_not_verified")
    elif proposed_class in {"confirming_context", "contradicting_context"}:
        accepted = bool(exact["same_canonical_event"] and basis_verified and basis)
        if not accepted:
            reasons.append("context_relationship_not_verified")
    else:
        accepted = True

    return {
        "relationship_class": proposed_class,
        "accepted": accepted,
        "confidence_cap": 1.0 if accepted and proposed_class == "exact_equivalent" else 0.95 if accepted else 0.0,
        "exact_gates": exact,
        "rejection_reasons": reasons,
        "relationship_basis": list(basis),
        "basis_verified": bool(basis_verified),
        "rule_version": RULE_VERSION,
        "direct_price_comparison_allowed": bool(accepted and proposed_class == "exact_equivalent"),
        "arbitrage_claim_allowed": False,
    }


def _observations_compatible(left: dict[str, Any], right: dict[str, Any], max_age_seconds: int) -> bool:
    try:
        a = datetime.fromisoformat(str(left["observed_at"]).replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(right["observed_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return False
    return abs((a - b).total_seconds()) <= max_age_seconds


def allow_direct_price_comparison(
    decision: dict[str, Any],
    left: dict[str, Any],
    right: dict[str, Any],
    *,
    max_observation_skew_seconds: int = 300,
) -> bool:
    return bool(
        decision.get("accepted")
        and decision.get("relationship_class") == "exact_equivalent"
        and decision.get("direct_price_comparison_allowed")
        and left.get("public_eligible")
        and right.get("public_eligible")
        and left.get("tradable")
        and right.get("tradable")
        and isinstance(left.get("probability"), (int, float))
        and isinstance(right.get("probability"), (int, float))
        and _observations_compatible(left, right, max_observation_skew_seconds)
    )


def calculate_probability_spread(
    decision: dict[str, Any], left: dict[str, Any], right: dict[str, Any]
) -> float:
    if not allow_direct_price_comparison(decision, left, right):
        raise ValueError("direct price comparison is not permitted")
    return round(float(left["probability"]) - float(right["probability"]), 6)


def allow_arbitrage_claim(
    decision: dict[str, Any],
    left: dict[str, Any],
    right: dict[str, Any],
    execution_evidence: dict[str, Any],
) -> bool:
    required = (
        "rules_verified",
        "timing_verified",
        "fees_verified",
        "liquidity_verified",
        "execution_verified",
        "jurisdiction_verified",
    )
    return bool(
        allow_direct_price_comparison(decision, left, right)
        and all(execution_evidence.get(key) is True for key in required)
    )
