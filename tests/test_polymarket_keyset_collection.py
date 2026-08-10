from __future__ import annotations

import sys
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


class PolymarketKeysetCollectionTests(unittest.TestCase):
    def test_retry_after_supports_seconds_and_http_date(self):
        from pmn.collectors.http import _parse_retry_after, _retry_delay

        now = datetime(2026, 8, 6, tzinfo=timezone.utc)
        self.assertEqual(_parse_retry_after("12", now=now), 12.0)
        self.assertEqual(
            _parse_retry_after(format_datetime(now + timedelta(seconds=30)), now=now),
            30.0,
        )
        with patch("pmn.collectors.http.random.uniform", return_value=0.0):
            self.assertEqual(
                _retry_delay(0, backoff=2.0, retry_after_seconds=45.0, max_backoff=60.0),
                45.0,
            )
            self.assertEqual(
                _retry_delay(5, backoff=2.0, retry_after_seconds=120.0, max_backoff=60.0),
                60.0,
            )

    def test_retry_sleep_has_a_cumulative_budget(self):
        from pmn.collectors.http import FetchError, fetch_json

        error = urllib.error.HTTPError(
            "https://example.invalid",
            403,
            "Forbidden",
            {"Retry-After": "60"},
            None,
        )
        with (
            patch("pmn.collectors.http.urllib.request.urlopen", side_effect=error),
            patch("pmn.collectors.http.time.sleep") as sleep,
            patch("pmn.collectors.http.random.uniform", return_value=0.0),
        ):
            with self.assertRaises(FetchError):
                fetch_json(
                    "https://example.invalid",
                    retries=2,
                    backoff=2,
                    max_backoff=60,
                    max_total_backoff=75,
                )
        self.assertEqual(sum(call.args[0] for call in sleep.call_args_list), 75)

    def test_collect_all_traverses_cursors_until_completion(self):
        from pmn.collectors.polymarket import collect_all

        pages = [
            {"markets": [{"id": "1"}, {"id": "2"}], "next_cursor": "next"},
            {"markets": [{"id": "3"}]},
        ]
        with patch("pmn.collectors.polymarket.fetch_markets_keyset", side_effect=pages) as fetch:
            payload = collect_all(limit=2, max_pages=5, include_events=False)

        self.assertEqual([row["id"] for row in payload["markets"]], ["1", "2", "3"])
        self.assertEqual(fetch.call_args_list[1].kwargs["after_cursor"], "next")
        self.assertTrue(payload["_meta"]["complete"])
        self.assertEqual(payload["_meta"]["market_pages"], 2)

    def test_collect_all_refuses_truncated_universe_at_page_cap(self):
        from pmn.collectors.http import FetchError
        from pmn.collectors.polymarket import collect_all

        page = {"markets": [{"id": "1"}], "next_cursor": "still-more"}
        with patch("pmn.collectors.polymarket.fetch_markets_keyset", return_value=page):
            with self.assertRaisesRegex(FetchError, "refusing to publish a truncated universe"):
                collect_all(limit=1, max_pages=1, include_events=False)

    def test_stream_markets_yields_pages_without_retaining_universe(self):
        from pmn.collectors.polymarket import stream_markets

        pages = [
            {"markets": [{"id": "1"}, {"id": "2"}], "next_cursor": "next"},
            {"markets": [{"id": "3"}]},
        ]
        with patch("pmn.collectors.polymarket.fetch_markets_keyset", side_effect=pages):
            stream = stream_markets(limit=2, max_pages=5)
            batches = list(stream)

        self.assertEqual([[row["id"] for row in page] for page in batches], [["1", "2"], ["3"]])
        self.assertTrue(stream.meta["complete"])
        self.assertEqual(stream.meta["market_pages"], 2)
        self.assertEqual(stream.meta["market_count"], 3)

    def test_stream_markets_rejects_repeated_page_with_new_cursor(self):
        from pmn.collectors.http import FetchError
        from pmn.collectors.polymarket import stream_markets

        pages = [
            {"markets": [{"id": "1"}], "next_cursor": "one"},
            {"markets": [{"id": "1"}], "next_cursor": "two"},
        ]
        with patch("pmn.collectors.polymarket.fetch_markets_keyset", side_effect=pages):
            with self.assertRaisesRegex(FetchError, "page repeated"):
                list(stream_markets(limit=1, max_pages=5))

    def test_stream_markets_deduplicates_stable_market_identities(self):
        from pmn.collectors.polymarket import stream_markets

        page = {"markets": [{"id": "1"}, {"id": "1"}, {"id": "2"}]}
        with patch("pmn.collectors.polymarket.fetch_markets_keyset", return_value=page):
            stream = stream_markets(limit=3, max_pages=5)
            rows = [row for batch in stream for row in batch]

        self.assertEqual([row["id"] for row in rows], ["1", "2"])
        self.assertEqual(stream.meta["market_raw_count"], 3)
        self.assertEqual(stream.meta["market_duplicate_count"], 1)

    def test_stream_failure_reports_progress_without_exposing_cursor(self):
        from pmn.collectors.http import FetchError
        from pmn.collectors.polymarket import stream_markets

        pages = [
            {"markets": [{"id": "1"}], "next_cursor": "opaque-secret-cursor"},
            FetchError("HTTP Error 403: Forbidden", attempts=6, status_code=403),
        ]
        with patch("pmn.collectors.polymarket.fetch_markets_keyset", side_effect=pages):
            stream = stream_markets(
                limit=1,
                max_pages=5,
                traversal_cooldown_seconds=0,
                max_traversal_recoveries=0,
            )
            with self.assertRaisesRegex(FetchError, "1 completed pages and 1 raw rows") as raised:
                list(stream)

        self.assertNotIn("opaque-secret-cursor", str(raised.exception))
        self.assertEqual(stream.meta["failure"]["status_code"], 403)
        self.assertEqual(stream.meta["failure"]["attempts"], 6)
        self.assertEqual(len(stream.meta["failure"]["cursor_fingerprint"]), 12)

    def test_keyset_page_uses_cursor_and_never_offset(self):
        from pmn.collectors.polymarket import fetch_markets_keyset

        with patch("pmn.collectors.polymarket.fetch_json", return_value={"markets": []}) as fetch:
            fetch_markets_keyset(limit=100, after_cursor="opaque cursor", active=True)
        url = fetch.call_args.args[0]
        self.assertIn("after_cursor=opaque+cursor", url)
        self.assertIn("active=true", url)
        self.assertNotIn("offset=", url)

    def test_keyset_page_retries_transient_gateway_response(self):
        from pmn.collectors.http import FetchError
        from pmn.collectors.polymarket import fetch_markets_keyset

        with patch("pmn.collectors.polymarket.fetch_json", return_value={"markets": []}) as fetch:
            payload = fetch_markets_keyset(limit=100, active=True)

        self.assertEqual(payload, {"markets": []})
        self.assertEqual(fetch.call_count, 1)
        self.assertGreaterEqual(fetch.call_args.kwargs["retries"], 2)
        self.assertGreater(fetch.call_args.kwargs["backoff"], 0)

    def test_collection_compacts_large_raw_rows_but_preserves_product_evidence(self):
        from pmn.collectors.polymarket import collect_all

        page = {"markets": [{
            "id": "1",
            "slug": "test-market",
            "question": "Will the test happen?",
            "description": "large unused description" * 100,
            "oneHourPriceChange": 0.06,
            "oneDayPriceChange": 0.12,
            "volume24hr": 25000,
            "volume1wk": 70000,
            "liquidity": 10000,
            "clobTokenIds": '["yes", "no"]',
            "events": [{"id": "event-1", "slug": "test-event", "title": "Test event", "description": "unused" * 100}],
        }]}
        with patch("pmn.collectors.polymarket.fetch_markets_keyset", return_value=page):
            payload = collect_all(limit=1, max_pages=2, include_events=False)

        row = payload["markets"][0]
        self.assertNotIn("description", row)
        self.assertEqual(row["oneHourPriceChange"], 0.06)
        self.assertEqual(row["oneDayPriceChange"], 0.12)
        self.assertEqual(row["events"][0]["id"], "event-1")
        self.assertNotIn("description", row["events"][0])


if __name__ == "__main__":
    unittest.main()
