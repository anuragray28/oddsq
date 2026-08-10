"""Regression coverage for the public asset spot-price contract."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from pmn.publish.polymarket_supplement import build_asset_predictions


class AssetSpotContractTests(unittest.TestCase):
    def test_spy_target_uses_spy_spot_not_cash_index(self) -> None:
        spec = {
            "event_key": "spy",
            "asset": "S&P 500 (SPY)",
            "family": "Finance",
            "spot_symbol": "SPY",
        }
        event = {
            "slug": "what-price-will-spy-hit-in-july-2026",
            "title": "What will S&P 500 (SPY) hit in July 2026?",
            "active": True,
            "closed": False,
            "archived": False,
            "endDate": "2026-07-31T23:59:59Z",
            "markets": [
                {
                    "slug": "spy-low-720",
                    "question": "Will SPY dip to $720 in July 2026?",
                    "groupItemTitle": "↓ $720",
                    "outcomePrices": '["0.54", "0.46"]',
                    "oneDayPriceChange": -0.10,
                    "volume24hr": 20_000,
                    "liquidity": 10_000,
                    "active": True,
                    "closed": False,
                    "archived": False,
                    "acceptingOrders": True,
                    "endDate": "2026-07-31T23:59:59Z",
                },
                {
                    "slug": "spy-low-730",
                    "question": "Will SPY dip to $730 in July 2026?",
                    "groupItemTitle": "↓ $730",
                    "outcomePrices": '["0.32", "0.68"]',
                    "oneDayPriceChange": -0.04,
                    "volume24hr": 15_000,
                    "liquidity": 8_000,
                    "active": True,
                    "closed": False,
                    "archived": False,
                    "acceptingOrders": True,
                    "endDate": "2026-07-31T23:59:59Z",
                },
            ],
        }
        with patch("pmn.publish.polymarket_supplement.ASSET_EVENT_SPECS", [spec]), patch(
            "pmn.publish.polymarket_supplement._fetch_event_by_slug", return_value=event
        ), patch(
            "pmn.publish.polymarket_supplement._fetch_daily_spot_prices",
            return_value={"S&P 500 (SPY)": {"price": 742.0, "source": "test", "observed_at": "2026-07-29T00:00:00Z"}},
        ):
            rows = build_asset_predictions(now=datetime(2026, 7, 29, tzinfo=timezone.utc))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["asset"], "S&P 500 (SPY)")
        self.assertEqual(rows[0]["spotPrice"], 742.0)
        self.assertEqual(rows[0]["rangeDirection"], "down")


if __name__ == "__main__":
    unittest.main()
