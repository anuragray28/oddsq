"""Polymarket raw payload -> normalized market record."""

import json
from typing import Any

from ..sources.polymarket_identity import event_index, extract_market_identity
from ..storage.snapshots import parse_money
from .models import make_market_record


def _extract_probability(raw: dict[str, Any]) -> float | None:
    """Extract probability from Polymarket raw payload.

    Polymarket stores probability in outcomePrices (JSON string array) when
    the top-level probability field is null.
    """
    # 1. Try top-level probability field
    if "probability" in raw and raw["probability"] is not None:
        prob = _safe_float(raw["probability"])
        if prob is not None:
            return prob * 100.0 if prob <= 1 else prob

    # 2. Try outcomePrices (JSON string array like '["0.53", "0.47"]')
    outcome_prices = raw.get("outcomePrices")
    if outcome_prices:
        try:
            if isinstance(outcome_prices, str):
                prices = json.loads(outcome_prices)
            else:
                prices = outcome_prices
            if isinstance(prices, list) and prices:
                first = _safe_float(prices[0])
                if first is not None:
                    return first * 100.0 if first <= 1 else first
        except Exception:
            pass

    # 3. Try lastTradePrice
    if "lastTradePrice" in raw and raw["lastTradePrice"] is not None:
        ltp = _safe_float(raw["lastTradePrice"])
        if ltp is not None:
            return ltp * 100.0 if ltp <= 1 else ltp

    # 4. Try yes field
    if "yes" in raw and raw["yes"] is not None:
        yes = _safe_float(raw["yes"])
        if yes is not None:
            return yes * 100.0 if yes <= 1 else yes

    return None


def normalize_polymarket_market(raw: dict[str, Any], event: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Normalize a single Polymarket market dict with first-class provenance."""
    question = raw.get("question") or raw.get("title") or ""
    if not question:
        return None

    identity = extract_market_identity(raw, event)
    slug = raw.get("slug", "") or raw.get("market_slug", "") or identity.get("market_slug") or ""
    source_market_id = identity.get("source_market_id") or raw.get("id", "") or slug

    prob = _extract_probability(raw)

    vol = raw.get("volume24Hour") or raw.get("volume24h") or raw.get("volume24hr") or raw.get("volume") or 0
    volume_24h = parse_money(vol)

    liq = raw.get("liquidity") or raw.get("totalLiquidity") or raw.get("liquidityClob") or 0
    liquidity = parse_money(liq)

    url = identity.get("source_url") or raw.get("url")
    if not url and slug:
        url = f"https://polymarket.com/event/{slug}"

    record = make_market_record(
        source="Polymarket",
        source_market_id=str(source_market_id),
        slug=str(slug) if slug else f"poly-{source_market_id}",
        question=str(question).strip(),
        category=raw.get("category") or raw.get("topic") or identity.get("event_category") or "World",
        url=url,
        probability=prob,
        volume_24h=volume_24h,
        liquidity=liquidity,
        updated_at=raw.get("updatedAt") or raw.get("lastUpdated") or raw.get("endDate") or identity.get("event_close_date") or None,
        raw=raw,
    )
    record.update({k: v for k, v in identity.items() if v not in (None, "", [], {})})
    # Gamma commonly leaves child market endDate null while the parent event has
    # the true close date. Preserve a market-level endDate fallback so downstream
    # lifecycle/public filters can reason about deadlines without keeping raw JSON.
    if not record.get("endDate") and not record.get("end_date") and identity.get("event_close_date"):
        record["endDate"] = identity.get("event_close_date")
    # Keep old public field name and new explicit field aligned.
    record["source_url"] = record.get("source_url") or record.get("url")
    record["url"] = record.get("source_url") or record.get("url")
    return record


def normalize_polymarket_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize a full Polymarket collector payload."""
    results = []
    markets = payload.get("markets", [])
    idx = event_index(payload)
    for m in markets:
        event = None
        if isinstance(m, dict):
            for key in (m.get("id"), m.get("marketId"), m.get("slug"), m.get("eventId"), m.get("event_id"), m.get("eventSlug"), m.get("event_slug")):
                if key and str(key) in idx:
                    event = idx[str(key)]
                    break
        norm = normalize_polymarket_market(m, event=event)
        if norm:
            results.append(norm)
    return results


def _safe_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
