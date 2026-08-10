"""Tests for Gen 1 feedback system."""

from __future__ import annotations

import unittest

from pmn.storage.db import init_db, utc_now
from pmn.feedback.events import log_event, batch_log_events, VALID_EVENT_TYPES
from pmn.feedback.scoring import compute_feedback_score
from pmn.feedback.aggregate import aggregate_feedback_for_signal


class TestFeedbackSystem(unittest.TestCase):
    def setUp(self):
        self.conn = init_db(":memory:")
        self.conn.execute(
            "INSERT INTO markets (market_id, source, slug, question, category, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("poly_test", "polymarket", "test-market", "Will BTC hit 100k?", "crypto", utc_now(), utc_now()),
        )
        self.conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, current_probability, delta_points, window, detected_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("sig_test", "poly_test", "major_repricing", 55.0, 15.0, "24h", utc_now(), "curated"),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_log_event(self):
        eid = log_event(self.conn, "page_view", signal_id="sig_test", session_id="sess_1")
        self.assertTrue(eid.startswith("evt_"))
        row = self.conn.execute("SELECT * FROM story_events WHERE event_id = ?", (eid,)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["event_type"], "page_view")

    def test_invalid_event_type(self):
        with self.assertRaises(ValueError):
            log_event(self.conn, "invalid_event")

    def test_compute_feedback_score(self):
        result = compute_feedback_score(
            unique_views=100,
            dwell_seconds=120,
            source_clicks=10,
            shares=5,
        )
        self.assertIn("score", result)
        self.assertIn("breakdown", result)
        self.assertGreater(result["score"], 0)

    def test_aggregate_feedback(self):
        # Seed events with slight time staggering
        for i in range(5):
            import time
            time.sleep(0.01)
            log_event(self.conn, "page_view", signal_id="sig_test", session_id=f"sess_{i}")
        time.sleep(0.01)
        log_event(self.conn, "source_market_click", signal_id="sig_test", session_id="sess_0")
        self.conn.commit()

        result = aggregate_feedback_for_signal(self.conn, signal_id="sig_test")
        self.assertEqual(result["signal_id"], "sig_test")
        self.assertEqual(result["unique_views"], 5)
        self.assertEqual(result["source_clicks"], 1)
        self.assertGreater(result["feedback_score"], 0)


if __name__ == "__main__":
    unittest.main()
