"""Bounded, retrieval-only cross-venue mapping candidates.

This module finds pairs worth reviewing. It never classifies a relationship,
creates canonical semantics, or permits a public numerical comparison.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Callable

from pmn.collectors.kalshi import fetch_event as fetch_kalshi_event
from pmn.collectors.kalshi import fetch_market as fetch_kalshi_market
from pmn.collectors.polymarket import fetch_market_by_id

from .relationships import candidate_title_similarity


CANDIDATE_RULE_VERSION = "oddsq-cross-venue-candidates-20260716.1"
_STOPWORDS = {
    "a", "an", "and", "are", "at", "be", "before", "by", "for", "from",
    "in", "is", "of", "on", "or", "the", "to", "will", "with", "yes", "no",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _source(value: Any) -> str:
    return _text(value).lower()


def _identity(record: dict[str, Any]) -> str:
    return _text(record.get("source_market_id") or record.get("sourceMarketId") or record.get("id"))


def _title(record: dict[str, Any]) -> str:
    return _text(record.get("question") or record.get("title"))


def _tokens(value: Any) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", _text(value).lower())
        if len(token) >= 3 and token not in _STOPWORDS
    }


def _timestamp(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _deadline(record: dict[str, Any]) -> datetime | None:
    return _timestamp(
        record.get("close_time")
        or record.get("market_end_date")
        or record.get("endDate")
        or record.get("end_date")
    )


def _eligible(record: dict[str, Any]) -> bool:
    if not _source(record.get("source")) or not _identity(record) or not _title(record):
        return False
    if record.get("closed") is True or record.get("archived") is True:
        return False
    status = _text(record.get("status")).lower()
    if status in {"closed", "determined", "disputed", "amended", "finalized", "resolved", "expired"}:
        return False
    active = record.get("active", True)
    if isinstance(active, str):
        active = active.strip().lower() not in {"0", "false", "no", "off"}
    return bool(active)


def _number(value: Any) -> float:
    try:
        result = float(str(value or "0").replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return 0.0
    return result if result > 0 else 0.0


def _activity_score(record: dict[str, Any]) -> float:
    """Rank within one venue only; units are never compared across venues."""
    return max(
        _number(record.get(key))
        for key in (
            "volume_24h", "volume24h", "volume24hr", "volume_24h_contracts",
            "liquidity", "liquidity_dollars", "open_interest_contracts",
        )
    )


def _bounded_source_pool(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        if _eligible(record):
            grouped[_source(record.get("source"))].append(record)
    selected: list[dict[str, Any]] = []
    for source in sorted(grouped):
        ranked = sorted(
            grouped[source],
            key=lambda row: (-_activity_score(row), _identity(row)),
        )
        selected.extend(ranked[: max(1, int(limit))])
    return selected


def _pair_key(left: dict[str, Any], right: dict[str, Any]) -> tuple[str, str]:
    a = f"{_source(left.get('source'))}:{_identity(left)}"
    b = f"{_source(right.get('source'))}:{_identity(right)}"
    return tuple(sorted((a, b)))


def select_mapping_candidates(
    left_records: list[dict[str, Any]],
    right_records: list[dict[str, Any]],
    *,
    min_title_similarity: float = 0.58,
    minimum_shared_tokens: int = 2,
    max_deadline_delta_seconds: float = 3 * 24 * 3600,
    max_candidates_per_market: int = 3,
    max_candidates_total: int = 200,
    max_postings_per_token: int = 2000,
    max_indexed_tokens_per_market: int = 8,
    max_pairs_evaluated_per_market: int = 500,
    max_records_per_source: int = 8000,
    work_candidate_multiplier: int = 3,
) -> list[dict[str, Any]]:
    """Retrieve a deterministic bounded review set without semantic inference."""
    left = _bounded_source_pool(left_records, max_records_per_source)
    right = _bounded_source_pool(right_records, max_records_per_source)
    token_index: dict[str, set[int]] = defaultdict(set)
    right_tokens: list[set[str]] = []
    for index, row in enumerate(right):
        tokens = _tokens(_title(row))
        right_tokens.append(tokens)
        for token in tokens:
            token_index[token].add(index)

    candidates: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    work_candidate_cap = max(
        max(0, int(max_candidates_total)),
        max(0, int(max_candidates_total)) * max(1, int(work_candidate_multiplier)),
    )
    for left_row in left:
        if work_candidate_cap and len(candidates) >= work_candidate_cap:
            break
        tokens = _tokens(_title(left_row))
        usable_tokens = sorted(
            (
                token
                for token in tokens
                if 0 < len(token_index.get(token, ())) <= max(1, int(max_postings_per_token))
            ),
            key=lambda token: (len(token_index[token]), token),
        )[: max(1, int(max_indexed_tokens_per_market))]
        overlap_counts: Counter[int] = Counter()
        for token in usable_tokens:
            overlap_counts.update(token_index[token])
        possible = [
            index
            for index, overlap in overlap_counts.most_common()
            if overlap >= max(1, int(minimum_shared_tokens))
        ][: max(1, int(max_pairs_evaluated_per_market))]
        scored: list[dict[str, Any]] = []
        for index in possible:
            right_row = right[index]
            if _source(left_row.get("source")) == _source(right_row.get("source")):
                continue
            pair = _pair_key(left_row, right_row)
            if pair in seen_pairs:
                continue
            shared = len(tokens & right_tokens[index])
            if shared < max(1, int(minimum_shared_tokens)):
                continue
            similarity = candidate_title_similarity(
                {"title": _title(left_row)}, {"title": _title(right_row)}
            )
            if similarity < float(min_title_similarity):
                continue
            left_deadline = _deadline(left_row)
            right_deadline = _deadline(right_row)
            deadline_delta = (
                abs((left_deadline - right_deadline).total_seconds())
                if left_deadline is not None and right_deadline is not None
                else None
            )
            if deadline_delta is not None and deadline_delta > max_deadline_delta_seconds:
                continue
            left_category = _text(left_row.get("category")).upper()
            right_category = _text(right_row.get("category")).upper()
            same_category = bool(left_category and left_category == right_category)
            reasons = ["shared_meaningful_tokens", "title_similarity_review_only"]
            reasons.append("deadline_within_retrieval_tolerance" if deadline_delta is not None else "deadline_missing_requires_review")
            if same_category:
                reasons.append("same_provider_taxonomy_category")
            scored.append({
                "left": _candidate_side(left_row),
                "right": _candidate_side(right_row),
                "title_similarity": similarity,
                "shared_token_count": shared,
                "same_category": same_category,
                "deadline_delta_seconds": deadline_delta,
                "retrieval_reasons": reasons,
                "retrieval_only": True,
                "public_eligible": False,
                "relationship_class": None,
                "rule_version": CANDIDATE_RULE_VERSION,
                "pair_key": list(pair),
            })
        scored.sort(
            key=lambda item: (
                -item["shared_token_count"],
                -item["title_similarity"],
                item["pair_key"],
            )
        )
        for item in scored[: max(1, int(max_candidates_per_market))]:
            pair = tuple(item["pair_key"])
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            candidates.append(item)

    candidates.sort(
        key=lambda item: (
            -item["shared_token_count"],
            -item["title_similarity"],
            item["pair_key"],
        )
    )
    return candidates[: max(0, int(max_candidates_total))]


def _candidate_side(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": _text(record.get("source")),
        "source_market_id": _identity(record),
        "source_event_id": _text(record.get("source_event_id") or record.get("event_id")),
        "market_id": _text(record.get("market_id")),
        "title": _title(record),
        "category": _text(record.get("category")).upper() or None,
        "close_time": (_deadline(record).isoformat().replace("+00:00", "Z") if _deadline(record) else None),
        "activity_score_within_venue": _activity_score(record),
    }


def hydrate_exact_provider_details(
    candidate: dict[str, Any],
    *,
    polymarket_fetcher: Callable[[str], dict[str, Any]] = fetch_market_by_id,
    kalshi_market_fetcher: Callable[[str], dict[str, Any]] = fetch_kalshi_market,
    kalshi_event_fetcher: Callable[[str], dict[str, Any]] = fetch_kalshi_event,
) -> dict[str, Any]:
    """Fetch exact shortlisted rules; output remains non-public review evidence."""
    if candidate.get("retrieval_only") is not True:
        raise ValueError("exact detail hydration requires a retrieval-only candidate")
    details: dict[str, Any] = {}
    for side_name in ("left", "right"):
        side = candidate.get(side_name)
        if not isinstance(side, dict):
            raise ValueError(f"candidate omitted {side_name} side")
        source = _source(side.get("source"))
        identity = _identity(side)
        if source == "polymarket":
            market = polymarket_fetcher(identity)
            if str(market.get("id") or "").strip() != identity:
                raise ValueError("Polymarket exact-detail identity mismatch")
            details[side_name] = {
                **side,
                "question": market.get("question"),
                "outcomes": market.get("outcomes"),
                "close_time": market.get("endDate"),
                "resolution_source": market.get("resolutionSource"),
                "rules_primary": market.get("question"),
                "rules_secondary": market.get("description"),
                "rules_complete": bool(market.get("question") and market.get("description")),
                "raw_identity": {"id": market.get("id"), "condition_id": market.get("conditionId")},
            }
        elif source == "kalshi":
            payload = kalshi_market_fetcher(identity)
            market = payload.get("market") if isinstance(payload, dict) else None
            if not isinstance(market, dict) or str(market.get("ticker") or "").strip() != identity:
                raise ValueError("Kalshi exact-detail identity mismatch")
            event_ticker = str(market.get("event_ticker") or side.get("source_event_id") or "").strip()
            event_payload = kalshi_event_fetcher(event_ticker) if event_ticker else {}
            event = event_payload.get("event") if isinstance(event_payload, dict) else None
            if event is not None and (
                not isinstance(event, dict)
                or str(event.get("event_ticker") or "").strip() != event_ticker
            ):
                raise ValueError("Kalshi event exact-detail identity mismatch")
            event = event if isinstance(event, dict) else {}
            details[side_name] = {
                **side,
                "question": market.get("title"),
                "outcomes": ["yes", "no"],
                "close_time": market.get("close_time") or market.get("latest_expiration_time"),
                "resolution_source": event.get("settlement_sources"),
                "rules_primary": market.get("rules_primary"),
                "rules_secondary": market.get("rules_secondary"),
                "rules_complete": bool(market.get("rules_primary") and market.get("rules_secondary")),
                "raw_identity": {"ticker": market.get("ticker"), "event_ticker": event_ticker},
            }
        else:
            raise ValueError(f"unsupported candidate source: {source}")
    return {
        "candidate": candidate,
        "details": details,
        "retrieval_only": True,
        "public_eligible": False,
        "relationship_class": None,
        "rule_version": CANDIDATE_RULE_VERSION,
    }
