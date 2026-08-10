"""SQLite persistence for the canonical cross-venue graph."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from pmn.storage.db import json_dumps, utc_now

from .relationships import RELATIONSHIP_CLASSES, RULE_VERSION


def _id(prefix: str, *parts: Any) -> str:
    raw = "|".join(str(part or "").strip().lower() for part in parts)
    return f"{prefix}_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"


def _required(data: dict[str, Any], *keys: str) -> None:
    missing = [key for key in keys if data.get(key) in (None, "", [], {})]
    if missing:
        raise ValueError(f"missing required fields: {', '.join(missing)}")


def _audit(
    conn: sqlite3.Connection,
    *,
    entity_type: str,
    entity_id: str,
    action: str,
    actor: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    reason: str = "",
    rule_version: str = RULE_VERSION,
) -> str:
    now = utc_now()
    audit_id = _id("xva", entity_type, entity_id, action, now)
    conn.execute(
        """
        INSERT INTO cross_venue_mapping_audit (
            audit_id, entity_type, entity_id, action, actor, rule_version,
            before_json, after_json, reason, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_id,
            entity_type,
            entity_id,
            action,
            actor,
            rule_version,
            json_dumps(before) if before is not None else None,
            json_dumps(after) if after is not None else None,
            reason or None,
            now,
        ),
    )
    return audit_id


def upsert_canonical_event(
    conn: sqlite3.Connection, event: dict[str, Any], *, actor: str = "system"
) -> str:
    _required(event, "title", "graph_version")
    event_id = str(event.get("canonical_event_id") or _id("cve", event["title"], event.get("starts_at")))
    before_row = conn.execute(
        "SELECT * FROM canonical_real_world_events WHERE canonical_event_id = ?", (event_id,)
    ).fetchone()
    before = dict(before_row) if before_row else None
    now = utc_now()
    conn.execute(
        """
        INSERT INTO canonical_real_world_events (
            canonical_event_id, title, category, starts_at, ends_at, status,
            evidence_json, graph_version, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(canonical_event_id) DO UPDATE SET
            title=excluded.title, category=excluded.category,
            starts_at=excluded.starts_at, ends_at=excluded.ends_at,
            status=excluded.status, evidence_json=excluded.evidence_json,
            graph_version=excluded.graph_version, updated_at=excluded.updated_at
        """,
        (
            event_id,
            event["title"],
            event.get("category"),
            event.get("starts_at"),
            event.get("ends_at"),
            event.get("status") or "active",
            json_dumps(event.get("evidence") or {}),
            event["graph_version"],
            now,
            now,
        ),
    )
    after = dict(conn.execute(
        "SELECT * FROM canonical_real_world_events WHERE canonical_event_id = ?", (event_id,)
    ).fetchone())
    _audit(conn, entity_type="canonical_event", entity_id=event_id, action="upsert", actor=actor, before=before, after=after)
    return event_id


def upsert_canonical_proposition(
    conn: sqlite3.Connection, proposition: dict[str, Any], *, actor: str = "system"
) -> str:
    _required(
        proposition,
        "canonical_event_id",
        "subject",
        "predicate",
        "outcomes",
        "close_time",
        "resolution_source",
        "jurisdiction",
        "rules_sha256",
        "proposition_key",
        "graph_version",
    )
    proposition_id = str(
        proposition.get("canonical_proposition_id")
        or _id("cvp", proposition["canonical_event_id"], proposition["proposition_key"])
    )
    before_row = conn.execute(
        "SELECT * FROM canonical_propositions WHERE canonical_proposition_id = ?", (proposition_id,)
    ).fetchone()
    before = dict(before_row) if before_row else None
    now = utc_now()
    conn.execute(
        """
        INSERT INTO canonical_propositions (
            canonical_proposition_id, canonical_event_id, subject, predicate,
            object_text, outcome_schema_json, close_time, resolution_time,
            resolution_source, jurisdiction, rules_sha256, proposition_key,
            evidence_json, graph_version, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(canonical_proposition_id) DO UPDATE SET
            canonical_event_id=excluded.canonical_event_id,
            subject=excluded.subject, predicate=excluded.predicate,
            object_text=excluded.object_text,
            outcome_schema_json=excluded.outcome_schema_json,
            close_time=excluded.close_time, resolution_time=excluded.resolution_time,
            resolution_source=excluded.resolution_source,
            jurisdiction=excluded.jurisdiction, rules_sha256=excluded.rules_sha256,
            proposition_key=excluded.proposition_key,
            evidence_json=excluded.evidence_json, graph_version=excluded.graph_version,
            updated_at=excluded.updated_at
        """,
        (
            proposition_id,
            proposition["canonical_event_id"],
            proposition["subject"],
            proposition["predicate"],
            proposition.get("object"),
            json_dumps(proposition["outcomes"]),
            proposition["close_time"],
            proposition.get("resolution_time"),
            proposition["resolution_source"],
            proposition["jurisdiction"],
            proposition["rules_sha256"],
            proposition["proposition_key"],
            json_dumps(proposition.get("evidence") or {}),
            proposition["graph_version"],
            now,
            now,
        ),
    )
    after = dict(conn.execute(
        "SELECT * FROM canonical_propositions WHERE canonical_proposition_id = ?", (proposition_id,)
    ).fetchone())
    _audit(conn, entity_type="canonical_proposition", entity_id=proposition_id, action="upsert", actor=actor, before=before, after=after)
    return proposition_id


def upsert_venue_mapping(
    conn: sqlite3.Connection, mapping: dict[str, Any], *, actor: str = "system"
) -> str:
    _required(
        mapping,
        "canonical_proposition_id",
        "source",
        "source_market_id",
        "relationship_class",
        "mapping_method",
        "status",
        "evidence",
    )
    if mapping["relationship_class"] not in RELATIONSHIP_CLASSES:
        raise ValueError("unsupported relationship class")
    confidence = float(mapping.get("confidence", 0.0))
    if not 0.0 <= confidence <= 1.0:
        raise ValueError("mapping confidence must be between 0 and 1")
    mapping_id = str(
        mapping.get("mapping_id")
        or _id("cvm", mapping["source"], mapping["source_market_id"], mapping["canonical_proposition_id"])
    )
    before_row = conn.execute(
        "SELECT * FROM venue_proposition_mappings WHERE mapping_id = ?", (mapping_id,)
    ).fetchone()
    before = dict(before_row) if before_row else None
    now = utc_now()
    values = (
        mapping_id,
        mapping["canonical_proposition_id"],
        mapping["source"],
        mapping["source_market_id"],
        mapping.get("source_event_id"),
        mapping.get("market_id"),
        mapping["relationship_class"],
        confidence,
        int(bool(mapping.get("rules_verified"))),
        int(bool(mapping.get("deadlines_verified"))),
        int(bool(mapping.get("outcomes_verified"))),
        int(bool(mapping.get("resolution_source_verified"))),
        int(bool(mapping.get("jurisdiction_verified"))),
        mapping["mapping_method"],
        mapping.get("rule_version") or RULE_VERSION,
        mapping.get("model_version"),
        mapping.get("prompt_version"),
        int(bool(mapping.get("human_override"))),
        mapping["status"],
        json_dumps(mapping["evidence"]),
        now,
        now,
    )
    conn.execute(
        """
        INSERT INTO venue_proposition_mappings (
            mapping_id, canonical_proposition_id, source, source_market_id,
            source_event_id, market_id, relationship_class, confidence,
            rules_verified, deadlines_verified, outcomes_verified,
            resolution_source_verified, jurisdiction_verified, mapping_method,
            rule_version, model_version, prompt_version, human_override, status,
            evidence_json, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(mapping_id) DO UPDATE SET
            relationship_class=excluded.relationship_class,
            confidence=excluded.confidence, rules_verified=excluded.rules_verified,
            deadlines_verified=excluded.deadlines_verified,
            outcomes_verified=excluded.outcomes_verified,
            resolution_source_verified=excluded.resolution_source_verified,
            jurisdiction_verified=excluded.jurisdiction_verified,
            mapping_method=excluded.mapping_method, rule_version=excluded.rule_version,
            model_version=excluded.model_version, prompt_version=excluded.prompt_version,
            human_override=excluded.human_override, status=excluded.status,
            evidence_json=excluded.evidence_json, updated_at=excluded.updated_at
        """,
        values,
    )
    after = dict(conn.execute(
        "SELECT * FROM venue_proposition_mappings WHERE mapping_id = ?", (mapping_id,)
    ).fetchone())
    _audit(conn, entity_type="venue_mapping", entity_id=mapping_id, action="upsert", actor=actor, before=before, after=after)
    return mapping_id


def persist_relationship(
    conn: sqlite3.Connection,
    left_mapping_id: str,
    right_mapping_id: str,
    decision: dict[str, Any],
    *,
    confidence: float,
    actor: str = "system",
    model_version: str | None = None,
    prompt_version: str | None = None,
) -> str:
    relationship_class = str(decision.get("relationship_class") or "")
    if relationship_class not in RELATIONSHIP_CLASSES:
        raise ValueError("unsupported relationship class")
    if left_mapping_id == right_mapping_id:
        raise ValueError("relationship mappings must be distinct")
    left_mapping_id, right_mapping_id = sorted((left_mapping_id, right_mapping_id))
    confidence = float(confidence)
    if not 0.0 <= confidence <= float(decision.get("confidence_cap", 0.0)):
        raise ValueError("relationship confidence exceeds validated cap")
    relationship_id = _id("cvr", left_mapping_id, right_mapping_id)
    before_row = conn.execute(
        "SELECT * FROM proposition_relationships WHERE relationship_id = ?", (relationship_id,)
    ).fetchone()
    before = dict(before_row) if before_row else None
    now = utc_now()
    conn.execute(
        """
        INSERT INTO proposition_relationships (
            relationship_id, left_mapping_id, right_mapping_id,
            relationship_class, confidence, accepted,
            direct_price_comparison_allowed, arbitrage_claim_allowed,
            rule_version, model_version, prompt_version, evidence_json,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(relationship_id) DO UPDATE SET
            relationship_class=excluded.relationship_class,
            confidence=excluded.confidence, accepted=excluded.accepted,
            direct_price_comparison_allowed=excluded.direct_price_comparison_allowed,
            arbitrage_claim_allowed=excluded.arbitrage_claim_allowed,
            rule_version=excluded.rule_version, model_version=excluded.model_version,
            prompt_version=excluded.prompt_version,
            evidence_json=excluded.evidence_json, updated_at=excluded.updated_at
        """,
        (
            relationship_id,
            left_mapping_id,
            right_mapping_id,
            relationship_class,
            confidence,
            int(bool(decision.get("accepted"))),
            int(bool(decision.get("direct_price_comparison_allowed"))),
            int(bool(decision.get("arbitrage_claim_allowed"))),
            decision.get("rule_version") or RULE_VERSION,
            model_version,
            prompt_version,
            json_dumps(decision),
            now,
            now,
        ),
    )
    after = dict(conn.execute(
        "SELECT * FROM proposition_relationships WHERE relationship_id = ?", (relationship_id,)
    ).fetchone())
    _audit(conn, entity_type="relationship", entity_id=relationship_id, action="upsert", actor=actor, before=before, after=after)
    return relationship_id


def relationship_evidence(conn: sqlite3.Connection, relationship_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM proposition_relationships WHERE relationship_id = ?", (relationship_id,)
    ).fetchone()
    if not row:
        return None
    result = dict(row)
    result["evidence"] = json.loads(result.pop("evidence_json"))
    return result


def upsert_mapping_candidate(
    conn: sqlite3.Connection,
    candidate: dict[str, Any],
    *,
    status: str = "candidate",
    rejection_reason: str | None = None,
    actor: str = "system",
) -> str:
    """Persist retrieval evidence without converting it into a relationship."""
    if candidate.get("retrieval_only") is not True or candidate.get("relationship_class") is not None:
        raise ValueError("only unclassified retrieval candidates may be persisted here")
    left = candidate.get("left")
    right = candidate.get("right")
    if not isinstance(left, dict) or not isinstance(right, dict):
        raise ValueError("candidate must contain left and right sides")
    _required(left, "source", "source_market_id")
    _required(right, "source", "source_market_id")
    if status not in {"candidate", "reviewing", "approved", "rejected"}:
        raise ValueError("unsupported candidate status")
    if status == "approved":
        raise ValueError("candidate approval requires canonical mapping creation, not candidate-only persistence")
    ordered = sorted((left, right), key=lambda row: f"{row['source'].lower()}:{row['source_market_id'].lower()}")
    left, right = ordered
    candidate_id = _id(
        "cvc", left["source"], left["source_market_id"], right["source"], right["source_market_id"]
    )
    before_row = conn.execute(
        "SELECT * FROM cross_venue_mapping_candidates WHERE candidate_id = ?", (candidate_id,)
    ).fetchone()
    before = dict(before_row) if before_row else None
    now = utc_now()
    conn.execute(
        """
        INSERT INTO cross_venue_mapping_candidates (
            candidate_id, left_source, left_source_market_id,
            right_source, right_source_market_id, title_similarity,
            shared_token_count, same_category, deadline_delta_seconds,
            retrieval_reasons_json, evidence_json, status, rejection_reason,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(candidate_id) DO UPDATE SET
            title_similarity=excluded.title_similarity,
            shared_token_count=excluded.shared_token_count,
            same_category=excluded.same_category,
            deadline_delta_seconds=excluded.deadline_delta_seconds,
            retrieval_reasons_json=excluded.retrieval_reasons_json,
            evidence_json=excluded.evidence_json, status=excluded.status,
            rejection_reason=excluded.rejection_reason, updated_at=excluded.updated_at
        """,
        (
            candidate_id,
            left["source"],
            left["source_market_id"],
            right["source"],
            right["source_market_id"],
            float(candidate.get("title_similarity") or 0.0),
            int(candidate.get("shared_token_count") or 0),
            int(bool(candidate.get("same_category"))),
            candidate.get("deadline_delta_seconds"),
            json_dumps(candidate.get("retrieval_reasons") or []),
            json_dumps(candidate),
            status,
            rejection_reason,
            now,
            now,
        ),
    )
    after = dict(conn.execute(
        "SELECT * FROM cross_venue_mapping_candidates WHERE candidate_id = ?", (candidate_id,)
    ).fetchone())
    _audit(
        conn,
        entity_type="mapping_candidate",
        entity_id=candidate_id,
        action="upsert",
        actor=actor,
        before=before,
        after=after,
        reason=rejection_reason or "retrieval-only candidate",
    )
    return candidate_id
