from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

from pmn.publish.polymarket_supplement import build_asset_predictions


def _event(end_date: str) -> dict:
    return {
        "slug": "what-price-will-bitcoin-hit-in-july-2026",
        "title": "What price will Bitcoin hit in July 2026?",
        "active": True,
        "closed": False,
        "archived": False,
        "endDate": end_date,
        "markets": [
            {
                "slug": "bitcoin-above-70000-july-2026",
                "question": "Will Bitcoin hit $70,000 in July 2026?",
                "groupItemTitle": "$70,000",
                "outcomePrices": '["0.55", "0.45"]',
                "oneDayPriceChange": 0.06,
                "volume24hr": 100_000,
                "volume": 500_000,
                "liquidity": 250_000,
                "active": True,
                "closed": False,
                "archived": False,
                "acceptingOrders": True,
                "endDate": end_date,
            },
            {
                "slug": "bitcoin-above-80000-july-2026",
                "question": "Will Bitcoin hit $80,000 in July 2026?",
                "groupItemTitle": "$80,000",
                "outcomePrices": '["0.40", "0.60"]',
                "oneDayPriceChange": 0.03,
                "volume24hr": 80_000,
                "volume": 400_000,
                "liquidity": 200_000,
                "active": True,
                "closed": False,
                "archived": False,
                "acceptingOrders": True,
                "endDate": end_date,
            },
        ],
    }


def test_asset_supplement_preserves_authoritative_lifecycle_fields() -> None:
    specs = [{"event_key": "bitcoin", "asset": "BTC", "family": "Crypto"}]
    with patch("pmn.publish.polymarket_supplement.ASSET_EVENT_SPECS", specs), patch(
        "pmn.publish.polymarket_supplement._fetch_event_by_slug",
        return_value=_event("2026-07-31T23:59:59Z"),
    ):
        rows = build_asset_predictions(now=datetime(2026, 7, 29, tzinfo=timezone.utc))

    assert len(rows) == 1
    assert rows[0]["endDate"] == "2026-07-31T23:59:59Z"
    assert rows[0]["active"] is True
    assert rows[0]["acceptingOrders"] is True


def test_asset_supplement_rejects_expired_event() -> None:
    specs = [{"event_key": "bitcoin", "asset": "BTC", "family": "Crypto"}]
    with patch("pmn.publish.polymarket_supplement.ASSET_EVENT_SPECS", specs), patch(
        "pmn.publish.polymarket_supplement._fetch_event_by_slug",
        return_value=_event("2020-07-31T23:59:59Z"),
    ):
        rows = build_asset_predictions(now=datetime(2026, 7, 29, tzinfo=timezone.utc))

    assert rows == []


def test_asset_supplement_ignores_closed_hundred_percent_branches() -> None:
    event = _event("2026-07-31T23:59:59Z")
    event["markets"] = [
        {
            "slug": "gold-high-4200",
            "question": "Will Gold hit (HIGH) $4,200 in July?",
            "groupItemTitle": "↑ $4,200",
            "outcomePrices": '["1", "0"]',
            "oneDayPriceChange": 0.08,
            "volume24hr": 0,
            "liquidity": 0,
            "active": True,
            "closed": True,
            "acceptingOrders": False,
            "endDate": "2026-07-31T23:59:59Z",
        },
        {
            "slug": "gold-low-3900",
            "question": "Will Gold hit (LOW) $3,900 in July?",
            "groupItemTitle": "↓ $3,900",
            "outcomePrices": '["0.54", "0.46"]',
            "oneDayPriceChange": 0.19,
            "volume24hr": 4_500,
            "volume": 50_000,
            "liquidity": 2_000,
            "active": True,
            "closed": False,
            "acceptingOrders": True,
            "endDate": "2026-07-31T23:59:59Z",
        },
        {
            "slug": "gold-low-3800",
            "question": "Will Gold hit (LOW) $3,800 in July?",
            "groupItemTitle": "↓ $3,800",
            "outcomePrices": '["0.23", "0.77"]',
            "oneDayPriceChange": 0.09,
            "volume24hr": 10_000,
            "volume": 80_000,
            "liquidity": 4_000,
            "active": True,
            "closed": False,
            "acceptingOrders": True,
            "endDate": "2026-07-31T23:59:59Z",
        },
    ]
    event["slug"] = "what-price-will-xauusd-hit-in-july-2026"
    event["title"] = "What will Gold hit in July 2026?"
    specs = [{"event_key": "xauusd", "asset": "Gold", "family": "Finance"}]
    with patch("pmn.publish.polymarket_supplement.ASSET_EVENT_SPECS", specs), patch(
        "pmn.publish.polymarket_supplement._fetch_event_by_slug",
        return_value=event,
    ):
        rows = build_asset_predictions(now=datetime(2026, 7, 29, tzinfo=timezone.utc))

    assert len(rows) == 1
    assert rows[0]["assetRange"] == "Priced $3,800–$3,900 by July end 2026"
    assert rows[0]["probability"] == 54.0
    assert rows[0]["marketSlug"] == "gold-low-3900"
