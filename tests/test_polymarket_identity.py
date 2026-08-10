import json
import sqlite3
import unittest

from pmn.normalizers.polymarket import normalize_polymarket_payload
from pmn.storage.db import execute_schema
from pmn.storage.snapshots import write_market_snapshot


class PolymarketIdentityStorageTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        execute_schema(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_normalizer_preserves_event_market_tokens_and_links(self):
        payload = {
            "events": [
                {
                    "id": "evt-iran",
                    "slug": "iran-nuclear-deal-2026",
                    "title": "Will the U.S. and Iran reach a nuclear deal in 2026?",
                    "category": "World",
                    "markets": [
                        {"id": "mkt-yes", "slug": "us-iran-nuclear-deal-yes", "conditionId": "cond-1"},
                        {"id": "mkt-no", "slug": "us-iran-nuclear-deal-no", "conditionId": "cond-2"},
                    ],
                }
            ],
            "markets": [
                {
                    "id": "mkt-yes",
                    "slug": "us-iran-nuclear-deal-yes",
                    "question": "Will the U.S. and Iran reach a nuclear deal in 2026?",
                    "conditionId": "cond-1",
                    "questionID": "q-1",
                    "clobTokenIds": '["yes-token", "no-token"]',
                    "outcomePrices": '["0.39", "0.61"]',
                    "volume24hr": "50000",
                    "liquidity": "100000",
                }
            ],
        }

        [record] = normalize_polymarket_payload(payload)

        self.assertEqual(record["source_market_id"], "mkt-yes")
        self.assertEqual(record["event_id"], "evt-iran")
        self.assertEqual(record["event_slug"], "iran-nuclear-deal-2026")
        self.assertEqual(record["condition_id"], "cond-1")
        self.assertEqual(record["question_id"], "q-1")
        self.assertEqual(record["yes_token_id"], "yes-token")
        self.assertEqual(record["no_token_id"], "no-token")
        self.assertIn("mkt-no", record["related_market_ids"])
        self.assertEqual(record["source_url"], "https://polymarket.com/event/iran-nuclear-deal-2026")
        self.assertEqual(record["probability"], 39.0)

    def test_normalizer_falls_back_to_event_end_date_for_branch_markets(self):
        payload = {
            "events": [
                {
                    "id": "evt-election",
                    "slug": "michigan-senate-election-winner",
                    "title": "Michigan Senate Election Winner",
                    "endDate": "2026-11-03T00:00:00Z",
                    "markets": [
                        {
                            "id": "mkt-republican",
                            "slug": "will-republicans-win-michigan-senate",
                            "question": "Will the Republicans win the Michigan Senate race in 2026?",
                            "conditionId": "cond-r",
                            "endDate": None,
                        }
                    ],
                }
            ],
            "markets": [
                {
                    "id": "mkt-republican",
                    "slug": "will-republicans-win-michigan-senate",
                    "question": "Will the Republicans win the Michigan Senate race in 2026?",
                    "conditionId": "cond-r",
                    "clobTokenIds": '["yes-token", "no-token"]',
                    "outcomePrices": '["0.29", "0.71"]',
                    "volume24hr": "50000",
                    "liquidity": "100000",
                    "endDate": None,
                }
            ],
        }

        [record] = normalize_polymarket_payload(payload)
        self.assertEqual(record["endDate"], "2026-11-03T00:00:00Z")
        write_market_snapshot(self.conn, record, observed_at="2026-06-13T00:00:00Z")
        row = self.conn.execute("SELECT market_end_date FROM markets WHERE source_market_id='mkt-republican'").fetchone()
        self.assertEqual(row["market_end_date"], "2026-11-03T00:00:00Z")

    def test_snapshot_writer_populates_identity_tables(self):
        record = {
            "source": "Polymarket",
            "source_market_id": "mkt-yes",
            "slug": "us-iran-nuclear-deal-yes",
            "question": "Will the U.S. and Iran reach a nuclear deal in 2026?",
            "category": "World",
            "source_url": "https://polymarket.com/event/iran-nuclear-deal-2026",
            "probability": 39,
            "volume24h": 50000,
            "liquidity": 100000,
            "event_id": "evt-iran",
            "event_slug": "iran-nuclear-deal-2026",
            "event_title": "U.S.-Iran nuclear deal",
            "condition_id": "cond-1",
            "question_id": "q-1",
            "clob_token_ids": ["yes-token", "no-token"],
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "related_market_ids": ["mkt-no"],
            "canonical_event_url": "https://polymarket.com/event/iran-nuclear-deal-2026",
            "canonical_market_url": "https://polymarket.com/market/us-iran-nuclear-deal-yes",
        }

        write_market_snapshot(self.conn, record, observed_at="2026-06-13T00:00:00Z")

        market = self.conn.execute("SELECT * FROM markets WHERE source_market_id = 'mkt-yes'").fetchone()
        self.assertEqual(market["event_id"], "evt-iran")
        self.assertEqual(market["condition_id"], "cond-1")
        self.assertEqual(json.loads(market["related_market_ids_json"]), ["mkt-no"])
        event = self.conn.execute("SELECT * FROM events WHERE event_id = 'evt-iran'").fetchone()
        self.assertEqual(event["event_slug"], "iran-nuclear-deal-2026")
        link = self.conn.execute("SELECT * FROM event_markets WHERE event_id = 'evt-iran'").fetchone()
        self.assertEqual(link["market_id"], market["market_id"])
        tokens = self.conn.execute("SELECT * FROM market_tokens WHERE market_id = ?", (market["market_id"],)).fetchone()
        self.assertEqual(tokens["yes_token_id"], "yes-token")


if __name__ == "__main__":
    unittest.main()
