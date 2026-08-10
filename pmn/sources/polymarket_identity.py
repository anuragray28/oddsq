"""Polymarket identity and provenance extraction.

This module is deliberately small and deterministic: it preserves the IDs,
slugs, related markets, token IDs, and canonical URLs PMN needs for event-aware
curation, correct Polymarket CTAs, Heisenberg lookups, and story provenance.
"""

from __future__ import annotations

import json
from typing import Any


def extract_event_identity(event: dict[str, Any] | None) -> dict[str, Any]:
    """Return compact first-class identity fields for a Polymarket event."""
    event = event if isinstance(event, dict) else {}
    event_id = _as_text(_first(event, "id", "eventId", "event_id"))
    event_slug = _as_text(_first(event, "slug", "eventSlug", "event_slug", "ticker"))
    event_title = _as_text(_first(event, "title", "question", "name"))
    url = _as_text(_first(event, "url", "source_url", "sourceUrl")) or _canonical_event_url(event_slug)
    markets = _markets_from_event(event)
    child_ids = [_as_text(_first(m, "id", "marketId", "market_id")) for m in markets]
    child_slugs = [_as_text(_first(m, "slug", "marketSlug", "market_slug")) for m in markets]
    child_condition_ids = [_as_text(_first(m, "conditionId", "condition_id")) for m in markets]
    related = _dedupe([*child_ids, *_as_list(event.get("relatedMarketIds") or event.get("related_market_ids"))])
    return {
        "event_id": event_id,
        "source_event_id": event_id,
        "event_slug": event_slug,
        "event_title": event_title,
        "event_url": url,
        "canonical_event_url": _canonical_event_url(event_slug),
        "event_category": _as_text(_first(event, "category", "topic")),
        "event_tags": _as_list(_first(event, "tags", "tagSlugs", "tag_slug")),
        "event_close_date": _as_text(_first(event, "endDate", "end_date", "closeTime", "closedTime")),
        "child_market_ids": _dedupe([v for v in child_ids if v]),
        "child_market_slugs": _dedupe([v for v in child_slugs if v]),
        "child_condition_ids": _dedupe([v for v in child_condition_ids if v]),
        "related_market_ids": related,
        "raw_event_reference": _compact(event, ["id", "slug", "title", "question", "url", "category", "tags", "endDate"]),
    }


def extract_market_identity(market: dict[str, Any], event: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return compact first-class identity fields for a Polymarket market."""
    market = market if isinstance(market, dict) else {}
    event = event if isinstance(event, dict) else _embedded_event(market)
    event_identity = extract_event_identity(event)

    market_id = _as_text(_first(market, "id", "marketId", "market_id"))
    market_slug = _as_text(_first(market, "slug", "marketSlug", "market_slug"))
    condition_id = _as_text(_first(market, "conditionId", "condition_id"))
    question_id = _as_text(_first(market, "questionID", "questionId", "question_id"))
    token_ids = _token_ids(market)
    yes_token_id, no_token_id = _yes_no_tokens(market, token_ids)
    source_url = _as_text(_first(market, "url", "source_url", "sourceUrl"))
    canonical_market_url = _canonical_market_url(market_slug)
    canonical_event_url = event_identity.get("canonical_event_url") or _canonical_event_url(event_identity.get("event_slug"))
    if not source_url:
        source_url = canonical_event_url or canonical_market_url

    related = _dedupe([
        *_as_list(_first(market, "relatedMarketIds", "related_market_ids")),
        *event_identity.get("related_market_ids", []),
    ])
    if market_id:
        related = [value for value in related if value != market_id]

    return {
        "source": "Polymarket",
        "source_market_id": market_id or market_slug,
        "condition_id": condition_id,
        "question_id": question_id,
        "market_slug": market_slug,
        "event_id": event_identity.get("event_id"),
        "event_slug": event_identity.get("event_slug"),
        "event_title": event_identity.get("event_title"),
        "event_url": event_identity.get("event_url"),
        "event_close_date": event_identity.get("event_close_date"),
        "canonical_event_url": canonical_event_url,
        "canonical_market_url": canonical_market_url,
        "related_market_ids": related,
        "clob_token_ids": token_ids,
        "yes_token_id": yes_token_id,
        "no_token_id": no_token_id,
        "source_url": source_url,
        "raw_provenance": {
            "market": _compact(market, ["id", "slug", "conditionId", "questionID", "clobTokenIds", "url"]),
            "event": event_identity.get("raw_event_reference") or {},
        },
    }


def enrich_market_with_identity(market: dict[str, Any], event: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a shallow copy of market with identity fields added."""
    enriched = dict(market)
    enriched.update({k: v for k, v in extract_market_identity(market, event).items() if v not in (None, "", [], {})})
    return enriched


def event_index(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index payload events by event id, event slug, child market id, and child slug."""
    out: dict[str, dict[str, Any]] = {}
    for event in payload.get("events") or []:
        if not isinstance(event, dict):
            continue
        ident = extract_event_identity(event)
        for key in (ident.get("event_id"), ident.get("event_slug")):
            if key:
                out[str(key)] = event
        for market in _markets_from_event(event):
            for key in (_first(market, "id", "marketId", "market_id"), _first(market, "slug", "marketSlug", "market_slug")):
                if key:
                    out[str(key)] = event
    return out


def _embedded_event(market: dict[str, Any]) -> dict[str, Any] | None:
    events = market.get("events") or market.get("event")
    if isinstance(events, dict):
        return events
    if isinstance(events, list) and events and isinstance(events[0], dict):
        return events[0]
    return None


def _markets_from_event(event: dict[str, Any]) -> list[dict[str, Any]]:
    markets = event.get("markets") or event.get("childMarkets") or []
    return [m for m in markets if isinstance(m, dict)] if isinstance(markets, list) else []


def _token_ids(market: dict[str, Any]) -> list[str]:
    raw = _first(market, "clobTokenIds", "clob_token_ids", "tokenIds", "token_ids")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            raw = parsed
        except Exception:
            raw = [part.strip() for part in raw.split(",")]
    if isinstance(raw, list):
        return _dedupe([_as_text(v) for v in raw if _as_text(v)])
    return []


def _yes_no_tokens(market: dict[str, Any], token_ids: list[str]) -> tuple[str | None, str | None]:
    yes = _as_text(_first(market, "yesTokenId", "yes_token_id"))
    no = _as_text(_first(market, "noTokenId", "no_token_id"))
    if (not yes or not no) and len(token_ids) >= 2:
        yes = yes or token_ids[0]
        no = no or token_ids[1]
    return yes, no


def _canonical_event_url(event_slug: Any) -> str | None:
    slug = _as_text(event_slug)
    return f"https://polymarket.com/event/{slug}" if slug else None


def _canonical_market_url(market_slug: Any) -> str | None:
    slug = _as_text(market_slug)
    return f"https://polymarket.com/market/{slug}" if slug else None


def _first(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _as_text(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value).strip() or None


def _as_list(value: Any) -> list[str]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                value = parsed
            else:
                value = [value]
        except Exception:
            value = [part.strip() for part in value.split(",")]
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, dict):
                text = _as_text(_first(item, "id", "marketId", "slug"))
            else:
                text = _as_text(item)
            if text:
                out.append(text)
        return out
    text = _as_text(value)
    return [text] if text else []


def _dedupe(values: list[str | None]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


def _compact(row: dict[str, Any], keys: list[str]) -> dict[str, Any]:
    return {key: row.get(key) for key in keys if row.get(key) not in (None, "", [], {})}
