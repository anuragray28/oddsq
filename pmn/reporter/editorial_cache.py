"""Content-addressed editorial cache for verified reporter packets."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any


_MATERIAL_PROBABILITY_TOLERANCE = 1.0
_MATERIAL_MOVEMENT_TOLERANCE = 1.5
_MATERIAL_CONTEXT_PROBABILITY_TOLERANCE = 2.0
_MATERIAL_MONEY_RELATIVE_TOLERANCE = 0.30


def _number(value: Any, digits: int = 2) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, digits)


def _money(value: Any) -> float | None:
    """Keep money accurate to roughly 0.1%, matching public-copy QA."""
    number = _number(value, 6)
    if number is None:
        return None
    if number == 0:
        return 0.0
    magnitude = math.floor(math.log10(abs(number)))
    return round(number, 2 - magnitude)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _deadline(signal: dict[str, Any], market: dict[str, Any]) -> str:
    for key in (
        "market_end_date", "marketEndDate", "endDate", "end_date",
        "endDateIso", "expiresAt", "expires_at",
    ):
        value = signal.get(key)
        if value in (None, ""):
            value = market.get(key)
        if value not in (None, ""):
            return _text(value)
    return ""


def _event_context(packet: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    event = packet.get("event") or {}
    cluster = packet.get("cluster") or {}
    related = event.get("related_branches") or cluster.get("related_markets") or []
    rows: list[dict[str, Any]] = []
    for row in related[:8]:
        if not isinstance(row, dict):
            continue
        rows.append({
            "market_id": _text(row.get("market_id") or row.get("marketId")),
            "question": _text(row.get("question")),
            "probability": _number(row.get("probability"), 1),
            "volume_24h": _money(row.get("volume_24h") or row.get("volume24h")),
            "native_changes": {
                str(key): _number(value, 1)
                for key, value in sorted((row.get("native_changes") or {}).items())
            },
        })
    rows.sort(key=lambda row: (row["market_id"], row["question"]))
    encoded = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), rows


def evidence_record(packet: dict[str, Any]) -> dict[str, Any]:
    """Return the exact factual identity used to accept or reuse copy."""
    signal = dict(packet.get("_raw_signal") or {})
    market = dict(packet.get("market") or {})
    event = dict(packet.get("event") or {})
    movement = dict(packet.get("movement") or {})
    attention = dict(packet.get("attention") or {})
    context_hash, context = _event_context(packet)

    current = signal.get("current_probability", movement.get("current_probability"))
    previous = signal.get("previous_probability", movement.get("previous_probability"))
    delta = signal.get("delta_points", movement.get("delta_points"))
    volume = (
        signal.get("volume_window")
        or signal.get("relevant_volume")
        or movement.get("volume_window")
        or signal.get("volume_24h")
        or attention.get("volume_24h")
    )
    liquidity = signal.get("liquidity", movement.get("liquidity", attention.get("liquidity")))
    yes_token = (
        signal.get("yes_token_id")
        or signal.get("outcome_token_id")
        or signal.get("asset_id")
        or market.get("yes_token_id")
        or market.get("outcome_token_id")
    )
    section = (
        signal.get("section_assignment")
        or signal.get("section")
        or signal.get("route")
        or ""
    )
    return {
        "market_id": _text(signal.get("market_id") or market.get("id")),
        "condition_id": _text(signal.get("condition_id") or market.get("condition_id")),
        "outcome_token_id": _text(yes_token),
        "event_id": _text(signal.get("event_id") or event.get("id")),
        "event_slug": _text(signal.get("event_slug") or event.get("slug")),
        "movement_window": _text(signal.get("window") or movement.get("window")),
        "current_probability": _number(current, 1),
        "previous_probability": _number(previous, 1),
        "movement_points": _number(delta, 1),
        "relevant_volume": _money(volume),
        "liquidity": _money(liquidity),
        "market_end_at": _deadline(signal, market),
        "section_assignment": _text(section or signal.get("window") or movement.get("window")),
        "event_context_hash": context_hash,
        "event_context": context,
    }


def evidence_fingerprint(packet: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    evidence = evidence_record(packet)
    encoded = json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), evidence


def _within(value: Any, reference: Any, tolerance: float) -> bool:
    left = _number(value, 6)
    right = _number(reference, 6)
    if left is None or right is None:
        return left is right
    return abs(left - right) < tolerance


def _money_within(value: Any, reference: Any) -> bool:
    left = _number(value, 6)
    right = _number(reference, 6)
    if left is None or right is None:
        return left is right
    scale = max(abs(left), abs(right), 1.0)
    return abs(left - right) / scale <= _MATERIAL_MONEY_RELATIVE_TOLERANCE


def _context_rows(value: Any) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for row in value if isinstance(value, list) else []:
        if not isinstance(row, dict):
            continue
        key = _text(row.get("market_id") or row.get("question"))
        if key:
            rows[key] = row
    return rows


def _context_materially_equal(current: Any, cached: Any) -> bool:
    current_rows = _context_rows(current)
    cached_rows = _context_rows(cached)
    if set(current_rows) != set(cached_rows):
        return False
    for key, row in current_rows.items():
        previous = cached_rows[key]
        if _text(row.get("question")) != _text(previous.get("question")):
            return False
        if not _within(
            row.get("probability"),
            previous.get("probability"),
            _MATERIAL_CONTEXT_PROBABILITY_TOLERANCE,
        ):
            return False
        # Sibling volume is intentionally excluded from material-copy matching.
        # Reused cards retain only approved editorial phrasing while factual body
        # fields are rebuilt from the current packet, so volume churn alone does
        # not justify another model call when sibling identity and prices agree.
        current_changes = row.get("native_changes") or {}
        cached_changes = previous.get("native_changes") or {}
        if set(current_changes) != set(cached_changes):
            return False
        for window, change in current_changes.items():
            if not _within(change, cached_changes.get(window), _MATERIAL_MOVEMENT_TOLERANCE):
                return False
    return True


def materially_equivalent_evidence(current: dict[str, Any], cached: dict[str, Any]) -> bool:
    """Allow copy reuse only when factual changes remain editorially immaterial."""
    for key in (
        "market_id",
        "condition_id",
        "outcome_token_id",
        "event_id",
        "event_slug",
        "movement_window",
        "market_end_at",
        "section_assignment",
    ):
        if _text(current.get(key)) != _text(cached.get(key)):
            return False
    if not _within(
        current.get("current_probability"),
        cached.get("current_probability"),
        _MATERIAL_PROBABILITY_TOLERANCE,
    ):
        return False
    if not _within(
        current.get("previous_probability"),
        cached.get("previous_probability"),
        _MATERIAL_PROBABILITY_TOLERANCE,
    ):
        return False
    if not _within(
        current.get("movement_points"),
        cached.get("movement_points"),
        _MATERIAL_MOVEMENT_TOLERANCE,
    ):
        return False
    if not _money_within(current.get("relevant_volume"), cached.get("relevant_volume")):
        return False
    if not _money_within(current.get("liquidity"), cached.get("liquidity")):
        return False
    return _context_materially_equal(current.get("event_context"), cached.get("event_context"))


def ensure_editorial_cache_schema(conn: Any) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS editorial_cache (
            evidence_fingerprint TEXT PRIMARY KEY,
            market_id TEXT NOT NULL,
            condition_id TEXT,
            outcome_token_id TEXT,
            event_id TEXT,
            movement_window TEXT,
            section_assignment TEXT,
            event_context_hash TEXT,
            evidence_json TEXT NOT NULL,
            story_json TEXT NOT NULL,
            writer_provider TEXT NOT NULL,
            writer_model TEXT NOT NULL,
            writer_tier TEXT NOT NULL,
            writer_generated_at TEXT NOT NULL,
            source_signal_id TEXT,
            source_cycle_id TEXT,
            source_status TEXT NOT NULL DEFAULT 'candidate',
            created_at TEXT NOT NULL,
            last_validated_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_editorial_cache_market_window
            ON editorial_cache(market_id, movement_window, writer_generated_at);
        CREATE INDEX IF NOT EXISTS idx_editorial_cache_source_status
            ON editorial_cache(source_status, created_at);
        """
    )


def _tier_rank(tier: str) -> int:
    return {"kimi_primary": 3, "luna_fallback": 2, "deterministic_raw": 1}.get(tier, 0)


def store_editorial_cache(
    conn: Any,
    *,
    fingerprint: str,
    evidence: dict[str, Any],
    story: dict[str, Any],
    source_cycle_id: str | None,
    source_status: str,
) -> bool:
    ensure_editorial_cache_schema(conn)
    existing = conn.execute(
        "SELECT writer_tier FROM editorial_cache WHERE evidence_fingerprint = ?",
        (fingerprint,),
    ).fetchone()
    if existing and _tier_rank(str(existing[0] or "")) > _tier_rank(str(story.get("writer_tier") or "")):
        return False
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    conn.execute(
        """
        INSERT INTO editorial_cache (
            evidence_fingerprint, market_id, condition_id, outcome_token_id,
            event_id, movement_window, section_assignment, event_context_hash,
            evidence_json, story_json, writer_provider, writer_model, writer_tier,
            writer_generated_at, source_signal_id, source_cycle_id, source_status,
            created_at, last_validated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(evidence_fingerprint) DO UPDATE SET
            evidence_json=excluded.evidence_json,
            story_json=excluded.story_json,
            writer_provider=excluded.writer_provider,
            writer_model=excluded.writer_model,
            writer_tier=excluded.writer_tier,
            writer_generated_at=excluded.writer_generated_at,
            source_signal_id=excluded.source_signal_id,
            source_cycle_id=excluded.source_cycle_id,
            source_status=excluded.source_status,
            last_validated_at=excluded.last_validated_at
        """,
        (
            fingerprint,
            evidence.get("market_id"), evidence.get("condition_id"),
            evidence.get("outcome_token_id"), evidence.get("event_id"),
            evidence.get("movement_window"), evidence.get("section_assignment"),
            evidence.get("event_context_hash"),
            json.dumps(evidence, ensure_ascii=False, sort_keys=True, default=str),
            json.dumps(story, ensure_ascii=False, sort_keys=True, default=str),
            story.get("writer_provider") or "unknown",
            story.get("writer_model") or "unknown",
            story.get("writer_tier") or "unknown",
            story.get("writer_generated_at") or now,
            story.get("source_signal_id"), source_cycle_id, source_status, now, now,
        ),
    )
    return True


def load_editorial_cache(
    conn: Any,
    *,
    fingerprint: str,
    market_id: str,
    movement_window: str,
    max_age_hours: float,
    current_evidence: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str, int]:
    ensure_editorial_cache_schema(conn)
    stale_matches = int(conn.execute(
        "SELECT COUNT(*) FROM editorial_cache "
        "WHERE market_id = ? AND movement_window = ? AND evidence_fingerprint <> ?",
        (market_id, movement_window, fingerprint),
    ).fetchone()[0])
    row = conn.execute(
        "SELECT * FROM editorial_cache WHERE evidence_fingerprint = ? "
        "AND source_status IN ('approved_edition', 'rejected_cycle_recovery_candidate')",
        (fingerprint,),
    ).fetchone()
    match_kind = "exact"
    if row is None:
        candidates = conn.execute(
            "SELECT * FROM editorial_cache WHERE market_id = ? AND movement_window = ? "
            "AND source_status = 'approved_edition' ORDER BY writer_generated_at DESC LIMIT 12",
            (market_id, movement_window),
        ).fetchall()
        for candidate in candidates:
            try:
                cached_evidence = json.loads(dict(candidate).get("evidence_json") or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if (
                isinstance(current_evidence, dict)
                and isinstance(cached_evidence, dict)
                and materially_equivalent_evidence(current_evidence, cached_evidence)
            ):
                row = candidate
                match_kind = "material"
                break
    if not row:
        return None, "fingerprint_miss", stale_matches
    data = dict(row)
    generated = str(data.get("writer_generated_at") or "")
    try:
        parsed = datetime.fromisoformat(generated.replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds() / 3600
    except Exception:
        return None, "cache_timestamp_invalid", stale_matches
    if age > max(0.0, float(max_age_hours)):
        return None, "editorial_refresh_age_exceeded", stale_matches
    try:
        story = json.loads(data.get("story_json") or "{}")
    except Exception:
        return None, "cache_story_invalid", stale_matches
    if not isinstance(story, dict):
        return None, "cache_story_invalid", stale_matches
    story["_cache_source_status"] = data.get("source_status")
    story["_cache_source_signal_id"] = data.get("source_signal_id")
    story["_cache_match_kind"] = match_kind
    story["_cache_matched_fingerprint"] = data.get("evidence_fingerprint")
    return story, f"{match_kind}_hit", stale_matches


def mark_cache_validated(conn: Any, fingerprint: str) -> None:
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    conn.execute(
        "UPDATE editorial_cache SET last_validated_at = ? WHERE evidence_fingerprint = ?",
        (now, fingerprint),
    )


def mark_editorial_cycle_status(
    conn: Any,
    cycle_id: str,
    source_status: str,
    *,
    from_statuses: tuple[str, ...] = ("cycle_candidate",),
) -> int:
    """Promote or reject cached copy produced by one completed cycle."""
    ensure_editorial_cache_schema(conn)
    allowed = tuple(str(value) for value in from_statuses if str(value))
    if not allowed:
        return 0
    placeholders = ", ".join("?" for _ in allowed)
    cursor = conn.execute(
        "UPDATE editorial_cache SET source_status = ?, last_validated_at = ? "
        f"WHERE source_cycle_id = ? AND source_status IN ({placeholders})",
        (
            str(source_status),
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            str(cycle_id),
            *allowed,
        ),
    )
    return int(cursor.rowcount or 0)
