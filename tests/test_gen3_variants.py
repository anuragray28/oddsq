"""Tests for reporter variant selection helpers."""

from __future__ import annotations

import unittest

from pmn.storage.db import init_db, utc_now
from pmn.reporter.variants import get_recent_headlines


class TestVariantHelpers(unittest.TestCase):
    def setUp(self):
        self.conn = init_db(":memory:")
        now = utc_now()
        self.conn.execute(
            "INSERT INTO stories (story_id, signal_id, market_id, headline, published_at, status) VALUES (?, ?, ?, ?, ?, ?)",
            ("story_a", "sig_a", "market_a", "Same market headline", now, "published"),
        )
        self.conn.execute(
            "INSERT INTO stories (story_id, signal_id, market_id, headline, published_at, status) VALUES (?, ?, ?, ?, ?, ?)",
            ("story_b", "sig_b", "market_b", "Different market headline", now, "published"),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_recent_headlines_excludes_same_market(self):
        headlines = get_recent_headlines(self.conn, n=10, exclude_market_id="market_a")
        self.assertNotIn("Same market headline", headlines)
        self.assertIn("Different market headline", headlines)


if __name__ == "__main__":
    unittest.main()
