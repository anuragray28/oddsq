"""Kalshi fixed-point payload -> canonical shadow market records."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Iterator

from .models import make_market_record


_PARLAY_PATTERNS = (
    re.compile(r"\bparlay\b", re.I),
    re.compile(r"\bmulti[- ]?leg\b", re.I),
    re.compile(r"\bbundle\b", re.I),
    re.compile(r"\bcombo\b", re.I),
    re.compile(r"\bvs\.?\b.*\bvs\.?\b", re.I),
    re.compile(r"\b(and|&)\b.*\b(and|&)\b", re.I),
)
_SPORTS_KEYWORDS = ("nba", "nfl", "mlb", "nhl", "soccer", "tennis", "golf", "ufc", "f1", "cricket")
_CLOSED_STATUSES = {"closed", "determined", "disputed", "amended", "finalized"}
_TRADABLE_STATUSES = {"active", "open"}


def is_kalshi_parlay_bundle(question: str, ticker: str, raw: dict[str, Any] | None = None) -> bool:
    """Reject explicit multivariate products before heuristic title checks."""
    raw = raw or {}
    if raw.get("mve_collection_ticker") or raw.get("mve_selected_legs"):
        return True
    text = f"{question} {ticker}".lower()
    if any(pattern.search(text) for pattern in _PARLAY_PATTERNS):
        return True
    return sum(1 for keyword in _SPORTS_KEYWORDS if keyword in text) >= 2


def _decimal(value: Any) -> Decimal | None:
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).replace(",", "").replace("$", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _dollar_probability(value: Any) -> Decimal | None:
    parsed = _decimal(value)
    return parsed if parsed is not None and Decimal("0") <= parsed <= Decimal("1") else None


def _legacy_probability(value: Any) -> Decimal | None:
    parsed = _decimal(value)
    if parsed is None or parsed < 0:
        return None
    if parsed <= 1:
        return parsed
    if parsed <= 100:
        return parsed / Decimal("100")
    return None


def _extract_probability(raw: dict[str, Any]) -> tuple[float | None, str | None]:
    bid = _dollar_probability(raw.get("yes_bid_dollars"))
    ask = _dollar_probability(raw.get("yes_ask_dollars"))
    if bid is not None and ask is not None and bid <= ask:
        return float(((bid + ask) / 2) * 100), "yes_bid_ask_dollars_midpoint"

    last = _dollar_probability(raw.get("last_price_dollars"))
    if last is not None:
        return float(last * 100), "last_price_dollars"

    if bid is not None:
        return float(bid * 100), "yes_bid_dollars"
    if ask is not None:
        return float(ask * 100), "yes_ask_dollars"

    legacy_bid = _legacy_probability(raw.get("yes_bid"))
    legacy_ask = _legacy_probability(raw.get("yes_ask"))
    if legacy_bid is not None and legacy_ask is not None and legacy_bid <= legacy_ask:
        return float(((legacy_bid + legacy_ask) / 2) * 100), "legacy_yes_bid_ask_midpoint"
    for key in ("last_price", "lastTradePrice", "price", "probability"):
        legacy = _legacy_probability(raw.get(key))
        if legacy is not None:
            return float(legacy * 100), f"legacy_{key}"
    return None, None


def _top_of_book_depth_dollars(raw: dict[str, Any]) -> Decimal:
    """Return a conservative public-market depth proxy from current quotes.

    The market feed includes current bid prices and sizes for both binary
    outcomes.  We deliberately use bids only: Kalshi's displayed asks are the
    complementary bids on the other outcome and adding them would double count
    resting interest.  The full batch-orderbook value, when later fetched for
    a short-listed candidate, supersedes this top-of-book lower bound.
    """
    total = Decimal("0")
    for price_key, size_key in (
        ("yes_bid_dollars", "yes_bid_size_fp"),
        ("no_bid_dollars", "no_bid_size_fp"),
    ):
        price = _dollar_probability(raw.get(price_key))
        size = _decimal(raw.get(size_key))
        if price is not None and size is not None and size > 0:
            total += price * size
    return total


def _slug(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")


def _category(
    event_category: Any,
    series_category: Any,
    market_category: Any,
    question: Any,
) -> str:
    source_values = (event_category, series_category, market_category)
    text = " ".join(str(value or "") for value in (*source_values, question)).lower()
    if any(word in text for word in ("election", "politic", "president", "senate", "congress", "government")):
        return "POLITICS"
    if any(word in text for word in ("crypto", "bitcoin", "btc", "ethereum", "eth", "solana")):
        return "CRYPTO"
    if any(word in text for word in ("fed", "rates", "cpi", "inflation", "economics", "financials", "macro")):
        return "MACRO"
    if any(word in text for word in ("technology", "tech", "artificial intelligence", " ai ")):
        return "TECH"
    if any(word in text for word in ("sports", "nba", "nfl", "mlb", "nhl", "soccer", "tennis", "golf")):
        return "SPORTS"
    if any(word in text for word in ("entertainment", "movies", "music", "awards")):
        return "ENTERTAINMENT"
    if any(word in text for word in ("business", "companies")):
        return "BUSINESS"
    # The question participates in keyword classification, but it is never a
    # category label. Missing venue metadata must fail to WORLD, not leak an
    # arbitrary question into the public taxonomy.
    return str(next((value for value in source_values if value), "WORLD")).upper()


def _kalshi_url(series_ticker: Any) -> str | None:
    """Use Kalshi's documented stable series URL; do not invent deep slugs."""
    ticker = str(series_ticker or "").strip().lower()
    return f"https://kalshi.com/markets/{ticker}" if ticker else None


def _index(rows: Any, key: str) -> dict[str, dict[str, Any]]:
    return {
        str(row[key]): row
        for row in (rows or [])
        if isinstance(row, dict) and row.get(key) not in (None, "")
    }


def normalize_kalshi_market(
    raw: dict[str, Any],
    *,
    event: dict[str, Any] | None = None,
    series: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Normalize one market without confusing contracts, dollars, or IDs."""
    question = str(raw.get("title") or raw.get("question") or "").strip()
    ticker = str(raw.get("ticker") or "").strip()
    if not question or not ticker or is_kalshi_parlay_bundle(question, ticker, raw):
        return None

    event = event or {}
    series = series or {}
    event_ticker = str(raw.get("event_ticker") or event.get("event_ticker") or "").strip()
    series_ticker = str(event.get("series_ticker") or raw.get("series_ticker") or series.get("ticker") or "").strip()
    probability, probability_source = _extract_probability(raw)
    volume_contracts = _decimal(raw.get("volume_24h_fp"))
    open_interest_contracts = _decimal(raw.get("open_interest_fp"))
    liquidity_dollars = _decimal(raw.get("liquidity_dollars"))
    top_of_book_depth = _top_of_book_depth_dollars(raw)
    snapshot_liquidity = top_of_book_depth if top_of_book_depth > 0 else (liquidity_dollars or Decimal("0"))
    liquidity_method = (
        "top_of_book_bid_notional" if top_of_book_depth > 0 else "deprecated_provider_liquidity_snapshot"
    )
    status = str(raw.get("status") or "unknown").strip().lower()
    source_url = _kalshi_url(series_ticker)

    raw_with_context = raw
    raw_with_context["_oddsq_kalshi"] = {
        "schema_version": "2026-04-fixed-point-v1",
        "probability_source": probability_source,
        "volume_24h_unit": "contracts",
        "liquidity_unit": "resting_bid_dollars",
        "liquidity_method": liquidity_method,
        "top_of_book_depth_dollars": float(top_of_book_depth),
        "event_ticker": event_ticker or None,
        "series_ticker": series_ticker or None,
    }

    record = make_market_record(
        source="Kalshi",
        source_market_id=ticker,
        slug=_slug(ticker) or f"kalshi-{ticker.lower()}",
        question=question,
        category=_category(event.get("category"), series.get("category"), raw.get("category"), question),
        url=source_url,
        probability=probability,
        # Kalshi reports 24h volume in contracts, never traded USD.  Keep the
        # generic volume field at zero so a generic dollar-volume policy cannot
        # accidentally qualify the venue.  Its generic liquidity field holds a
        # clearly documented, conservative *resting book depth* lower bound.
        volume_24h=0.0,
        liquidity=float(snapshot_liquidity),
        updated_at=raw.get("updated_time") or event.get("last_updated_ts") or series.get("last_updated_ts"),
        raw=raw_with_context,
    )
    record.update(
        {
            "source_url": source_url,
            "canonical_market_url": source_url,
            "canonical_event_url": source_url,
            "source_event_id": event_ticker or None,
            "event_id": f"kalshi:{event_ticker}" if event_ticker else None,
            "event_slug": _slug(event_ticker) or None,
            "event_title": str(event.get("title") or "").strip() or None,
            "series_ticker": series_ticker or None,
            "series_title": str(series.get("title") or "").strip() or None,
            "status": status,
            # The collection endpoint returns open contracts as ``open``;
            # detail responses also use ``active``. Both are live/tradable.
            "active": status in _TRADABLE_STATUSES,
            "closed": status in _CLOSED_STATUSES,
            "archived": status == "finalized",
            "accepting_orders": status in _TRADABLE_STATUSES,
            "tradable": status in _TRADABLE_STATUSES,
            "market_created_at": raw.get("created_time"),
            "market_start_date": raw.get("open_time"),
            "market_end_date": raw.get("close_time") or raw.get("latest_expiration_time"),
            "expected_expiration_time": raw.get("expected_expiration_time"),
            "latest_expiration_time": raw.get("latest_expiration_time"),
            "probability_source": probability_source,
            "volume_24h_contracts": float(volume_contracts or 0),
            "volume_24h_notional_max_dollars": float(volume_contracts or 0),
            "volume_24h_unit": "contracts",
            "liquidity_dollars": float(liquidity_dollars or 0),
            "top_of_book_depth_dollars": float(top_of_book_depth),
            "liquidity_method": liquidity_method,
            "open_interest_contracts": float(open_interest_contracts or 0),
            "settlement_sources": event.get("settlement_sources") or series.get("settlement_sources") or [],
            "rules_primary": raw.get("rules_primary"),
            "rules_secondary": raw.get("rules_secondary") or raw.get("rules_secondary_excerpt"),
            "rules_secondary_sha256": raw.get("rules_secondary_sha256"),
            "rules_secondary_length": raw.get("rules_secondary_length"),
            "mutually_exclusive_event": bool(event.get("mutually_exclusive")),
            "is_multivariate": bool(raw.get("mve_collection_ticker") or raw.get("mve_selected_legs")),
            "public_eligible": False,
            "shadow_only": True,
        }
    )
    return record


def iter_normalized_kalshi_payload(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield normalized rows without allocating a second 70k-row list."""
    meta = payload.get("_meta")
    if isinstance(meta, dict) and meta.get("complete") is not True:
        raise ValueError("Refusing to normalize an incomplete Kalshi collection")
    markets = payload.get("markets", [])
    if not isinstance(markets, list):
        raise ValueError("Kalshi payload 'markets' must be a list")
    event_idx = _index(payload.get("events"), "event_ticker")
    series_idx = _index(payload.get("series"), "ticker")
    seen: set[str] = set()
    for market in markets:
        if not isinstance(market, dict):
            raise ValueError("Kalshi payload contained a non-object market")
        ticker = str(market.get("ticker") or "")
        if ticker in seen:
            continue
        seen.add(ticker)
        event = event_idx.get(str(market.get("event_ticker") or ""), {})
        series = series_idx.get(str(event.get("series_ticker") or market.get("series_ticker") or ""), {})
        normalized = normalize_kalshi_market(market, event=event, series=series)
        if normalized:
            yield normalized


def normalize_kalshi_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Compatibility list wrapper for callers that require a materialized set."""
    return list(iter_normalized_kalshi_payload(payload))
