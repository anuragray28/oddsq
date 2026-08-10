from __future__ import annotations

import unittest
from unittest.mock import patch

from pmn.collectors.http import FetchError
from pmn.collectors.kalshi import (
    KALSHI_API_BASE,
    fetch_orderbooks,
    orderbook_depth_dollars,
    _RequestTelemetry,
    collect_all,
    fetch_markets_page,
)
from pmn.normalizers.kalshi import normalize_kalshi_market, normalize_kalshi_payload


class KalshiCollectorContractTests(unittest.TestCase):
    @patch("pmn.collectors.kalshi._fetch_with_retry")
    def test_batch_orderbooks_repeat_ticker_query_and_preserve_exact_identity(self, fetch):
        fetch.return_value = {"orderbooks": [
            {"ticker": "KX-A", "orderbook_fp": {"yes_dollars": [], "no_dollars": []}},
            {"ticker": "KX-B", "orderbook_fp": {"yes_dollars": [], "no_dollars": []}},
        ]}
        rows = fetch_orderbooks(["KX-A", "KX-B"])
        self.assertEqual(set(rows), {"KX-A", "KX-B"})
        url = fetch.call_args.args[0]
        self.assertIn("tickers=KX-A", url)
        self.assertIn("tickers=KX-B", url)
        self.assertNotIn("%5B", url)

    def test_orderbook_depth_uses_bid_notional_without_ask_double_counting(self):
        self.assertEqual(orderbook_depth_dollars({"orderbook_fp": {
            "yes_dollars": [["0.25", "40"], ["0.10", "20"]],
            "no_dollars": [["0.75", "10"]],
        }}), 19.5)
    @patch("pmn.collectors.kalshi.fetch_series", return_value={"series": {"ticker": "KXFED"}})
    @patch("pmn.collectors.kalshi.fetch_events_page")
    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_complete_cursor_traversal_and_metadata(self, markets, events, _series):
        markets.side_effect = [
            {"markets": [{"ticker": "M1", "status": "active"}], "cursor": "m-next"},
            {"markets": [{"ticker": "M2", "status": "active"}], "cursor": ""},
        ]
        events.side_effect = [
            {"events": [{"event_ticker": "E1", "series_ticker": "KXFED"}], "cursor": "e-next"},
            {"events": [{"event_ticker": "E2", "series_ticker": "KXFED"}], "cursor": ""},
        ]

        payload = collect_all(minimum_request_interval=0, include_series=True)

        self.assertEqual([row["ticker"] for row in payload["markets"]], ["M1", "M2"])
        self.assertEqual([row["event_ticker"] for row in payload["events"]], ["E1", "E2"])
        self.assertTrue(payload["_meta"]["complete"])
        self.assertFalse(payload["_meta"]["public_eligible"])
        self.assertTrue(payload["_meta"]["tls_verified"])
        self.assertEqual(payload["_meta"]["market_pages"], 2)
        self.assertEqual(payload["_meta"]["event_pages"], 2)
        self.assertEqual(payload["_meta"]["series_count"], 1)
        self.assertEqual(payload["_meta"]["series_reference_count"], 1)
        self.assertEqual(markets.call_args_list[1].kwargs["cursor"], "m-next")

    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_repeated_cursor_fails_loudly(self, markets):
        markets.side_effect = [
            {"markets": [{"ticker": "M1"}], "cursor": "again"},
            {"markets": [{"ticker": "M2"}], "cursor": "again"},
        ]
        with self.assertRaisesRegex(FetchError, "cursor repeated"):
            collect_all(include_events=False, include_series=False, minimum_request_interval=0)

    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_repeated_page_with_new_cursor_fails_loudly(self, markets):
        markets.side_effect = [
            {"markets": [{"ticker": "M1"}], "cursor": "one"},
            {"markets": [{"ticker": "M1"}], "cursor": "two"},
        ]
        with self.assertRaisesRegex(FetchError, "page repeated"):
            collect_all(include_events=False, include_series=False, minimum_request_interval=0)

    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_page_cap_refuses_truncated_universe(self, markets):
        markets.return_value = {"markets": [{"ticker": "M1"}], "cursor": "more"}
        with self.assertRaisesRegex(FetchError, "traversal incomplete"):
            collect_all(
                include_events=False,
                include_series=False,
                max_market_pages=1,
                minimum_request_interval=0,
            )

    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_empty_page_with_cursor_is_not_natural_completion(self, markets):
        markets.return_value = {"markets": [], "cursor": "more"}
        with self.assertRaisesRegex(FetchError, "empty page"):
            collect_all(include_events=False, include_series=False, minimum_request_interval=0)

    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_malformed_or_identityless_rows_fail(self, markets):
        markets.return_value = {"markets": [{"title": "missing ticker"}], "cursor": ""}
        with self.assertRaisesRegex(FetchError, "stable identity"):
            collect_all(include_events=False, include_series=False, minimum_request_interval=0)

    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_duplicate_rows_are_deduplicated_and_counted(self, markets):
        markets.return_value = {
            "markets": [{"ticker": "M1"}, {"ticker": "M1"}, {"ticker": "M2"}],
            "cursor": "",
        }
        payload = collect_all(include_events=False, include_series=False, minimum_request_interval=0)
        self.assertEqual(len(payload["markets"]), 2)
        self.assertEqual(payload["_meta"]["market_raw_count"], 3)
        self.assertEqual(payload["_meta"]["market_duplicate_count"], 1)

    @patch("pmn.collectors.kalshi.fetch_markets_page")
    def test_projection_preserves_evidence_and_fingerprints_large_secondary_rules(self, markets):
        markets.return_value = {
            "markets": [{
                "ticker": "M1",
                "event_ticker": "E1",
                "status": "active",
                "yes_bid_dollars": "0.42",
                "volume_24h_fp": "10.00",
                "liquidity_dollars": "25.00",
                "rules_primary": "Primary rule",
                "rules_secondary": "S" * 2000,
                "unused_large_field": "X" * 10000,
            }],
            "cursor": "",
        }
        payload = collect_all(include_events=False, include_series=False, minimum_request_interval=0)
        row = payload["markets"][0]
        self.assertEqual(row["yes_bid_dollars"], "0.42")
        self.assertEqual(row["rules_primary"], "Primary rule")
        self.assertEqual(row["rules_secondary_length"], 2000)
        self.assertEqual(len(row["rules_secondary_excerpt"]), 512)
        self.assertEqual(len(row["rules_secondary_sha256"]), 64)
        self.assertNotIn("rules_secondary", row)
        self.assertNotIn("unused_large_field", row)

    @patch("pmn.collectors.kalshi.fetch_json")
    def test_official_url_cursor_and_mve_exclusion(self, fetch):
        fetch.return_value = {"markets": [], "cursor": ""}
        fetch_markets_page(limit=5000, cursor="opaque cursor")
        url = fetch.call_args.args[0]
        self.assertTrue(url.startswith(f"{KALSHI_API_BASE}/markets?"))
        self.assertIn("limit=1000", url)
        self.assertIn("cursor=opaque+cursor", url)
        self.assertIn("status=open", url)
        self.assertIn("mve_filter=exclude", url)

    @patch("pmn.collectors.kalshi.random.uniform", return_value=0.0)
    @patch("pmn.collectors.kalshi.time.sleep")
    @patch("pmn.collectors.kalshi.fetch_json")
    def test_rate_limit_retries_are_bounded_and_recorded(self, fetch, sleep, _uniform):
        fetch.side_effect = [FetchError("HTTP Error 429"), {"markets": [], "cursor": ""}]
        telemetry = _RequestTelemetry()
        response = fetch_markets_page(telemetry=telemetry)
        self.assertEqual(response["markets"], [])
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(telemetry.retries, 1)
        self.assertEqual(telemetry.rate_limits, 1)
        self.assertEqual(sleep.call_count, 1)


class KalshiNormalizerContractTests(unittest.TestCase):
    def _market(self, **overrides):
        row = {
            "ticker": "KXFED-26MAR-T4.00",
            "event_ticker": "KXFED-26MAR",
            "title": "Will the federal funds rate be above 4.00%?",
            "status": "active",
            "yes_bid_dollars": "0.4200",
            "yes_ask_dollars": "0.4400",
            "last_price_dollars": "0.4100",
            "volume_24h_fp": "1234.50",
            "open_interest_fp": "500.25",
            "liquidity_dollars": "9876.54",
            "created_time": "2026-01-01T00:00:00Z",
            "open_time": "2026-01-02T00:00:00Z",
            "close_time": "2026-03-20T18:00:00Z",
            "updated_time": "2026-02-01T00:00:00Z",
        }
        row.update(overrides)
        return row

    def _event(self):
        return {
            "event_ticker": "KXFED-26MAR",
            "series_ticker": "KXFED",
            "title": "March 2026 federal funds rate",
            "category": "Economics",
            "mutually_exclusive": True,
            "settlement_sources": [{"name": "Federal Reserve", "url": "https://federalreserve.gov"}],
        }

    def _series(self):
        return {"ticker": "KXFED", "title": "Federal funds rate", "category": "Economics"}

    def test_fixed_point_midpoint_and_units(self):
        record = normalize_kalshi_market(self._market(), event=self._event(), series=self._series())
        self.assertEqual(record["probability"], 43.0)
        self.assertEqual(record["probability_source"], "yes_bid_ask_dollars_midpoint")
        self.assertEqual(record["volume_24h"], 0.0)
        self.assertEqual(record["volume_24h_contracts"], 1234.5)
        self.assertEqual(record["volume_24h_unit"], "contracts")
        self.assertEqual(record["liquidity"], 9876.54)
        self.assertEqual(record["open_interest_contracts"], 500.25)

    def test_top_of_book_depth_supersedes_deprecated_liquidity_snapshot(self):
        record = normalize_kalshi_market(
            self._market(
                yes_bid_dollars="0.40",
                yes_bid_size_fp="100",
                no_bid_dollars="0.30",
                no_bid_size_fp="50",
            ),
            event=self._event(),
            series=self._series(),
        )
        self.assertEqual(record["top_of_book_depth_dollars"], 55.0)
        self.assertEqual(record["liquidity"], 55.0)
        self.assertEqual(record["liquidity_method"], "top_of_book_bid_notional")

    def test_last_price_precedes_one_sided_quote(self):
        raw = self._market(yes_ask_dollars=None, last_price_dollars="0.3750")
        record = normalize_kalshi_market(raw, event=self._event(), series=self._series())
        self.assertEqual(record["probability"], 37.5)
        self.assertEqual(record["probability_source"], "last_price_dollars")

    def test_invalid_prices_are_not_coerced(self):
        raw = self._market(
            yes_bid_dollars="1.20",
            yes_ask_dollars="garbage",
            last_price_dollars="-0.1",
        )
        record = normalize_kalshi_market(raw, event=self._event(), series=self._series())
        self.assertIsNone(record["probability"])

    def test_legacy_cent_prices_remain_compatible(self):
        raw = self._market(
            yes_bid_dollars=None,
            yes_ask_dollars=None,
            last_price_dollars=None,
            yes_bid=45,
            yes_ask=47,
        )
        record = normalize_kalshi_market(raw, event=self._event(), series=self._series())
        self.assertEqual(record["probability"], 46.0)

    def test_identity_context_lifecycle_and_safe_url(self):
        record = normalize_kalshi_market(self._market(), event=self._event(), series=self._series())
        self.assertEqual(record["source_market_id"], "KXFED-26MAR-T4.00")
        self.assertEqual(record["source_event_id"], "KXFED-26MAR")
        self.assertEqual(record["event_id"], "kalshi:KXFED-26MAR")
        self.assertEqual(record["event_slug"], "kxfed-26mar")
        self.assertEqual(record["event_title"], "March 2026 federal funds rate")
        self.assertEqual(record["series_ticker"], "KXFED")
        self.assertEqual(record["url"], "https://kalshi.com/markets/kxfed")
        self.assertEqual(record["canonical_market_url"], "https://kalshi.com/markets/kxfed")
        self.assertTrue(record["active"])
        self.assertTrue(record["accepting_orders"])
        self.assertFalse(record["closed"])
        self.assertFalse(record["public_eligible"])

    def test_finalized_market_is_closed_and_not_tradable(self):
        record = normalize_kalshi_market(
            self._market(status="finalized"), event=self._event(), series=self._series()
        )
        self.assertFalse(record["active"])
        self.assertTrue(record["closed"])
        self.assertTrue(record["archived"])
        self.assertFalse(record["accepting_orders"])

    def test_open_collection_status_is_active_and_tradable(self):
        record = normalize_kalshi_market(
            self._market(status="open"), event=self._event(), series=self._series()
        )
        self.assertTrue(record["active"])
        self.assertTrue(record["accepting_orders"])
        self.assertTrue(record["tradable"])

    def test_explicit_mve_market_is_rejected(self):
        raw = self._market(mve_collection_ticker="KXMVE-1")
        self.assertIsNone(normalize_kalshi_market(raw, event=self._event(), series=self._series()))

    def test_payload_joins_event_and_series_and_deduplicates(self):
        payload = {
            "markets": [self._market(), self._market()],
            "events": [self._event()],
            "series": [self._series()],
            "_meta": {"complete": True},
        }
        records = normalize_kalshi_payload(payload)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["category"], "MACRO")
        self.assertEqual(records[0]["event_title"], "March 2026 federal funds rate")

    def test_missing_category_never_uses_question_as_taxonomy(self):
        record = normalize_kalshi_market(
            self._market(
                event_ticker="UNKNOWN-EVENT",
                title="Will an unusual thing happen?",
            )
        )
        self.assertEqual(record["category"], "WORLD")

    def test_incomplete_collection_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            normalize_kalshi_payload({"markets": [], "_meta": {"complete": False}})


if __name__ == "__main__":
    unittest.main()
