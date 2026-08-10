import json
import sqlite3
import unittest

from pmn.newsroom.lifecycle import (
    LifecycleDecision,
    apply_story_clocks,
    find_existing_story,
    refresh_story_from_signal,
)


class LifecycleWindowIdentityTests(unittest.TestCase):
    def _connection(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE stories (market_id TEXT, status TEXT, published_at TEXT, story_json TEXT)"
        )
        for window in ("1h", "24h"):
            story = {
                "story_id": f"story-{window}",
                "market_id": "polymarket:one-market",
                "window": window,
                "story_window": window,
                "published_at": f"2026-07-29T0{1 if window == '1h' else 2}:00:00Z",
            }
            conn.execute(
                "INSERT INTO stories VALUES (?, ?, ?, ?)",
                ("polymarket:one-market", "published_active", story["published_at"], json.dumps(story)),
            )
        return conn

    def test_existing_story_lookup_is_exact_market_and_window(self):
        conn = self._connection()
        self.assertEqual(
            find_existing_story(conn, "polymarket:one-market", None, "1h")["story_id"],
            "story-1h",
        )
        self.assertEqual(
            find_existing_story(conn, "polymarket:one-market", None, "24h")["story_id"],
            "story-24h",
        )

    def test_existing_story_lookup_rejects_corrupted_id_window_identity(self):
        conn = self._connection()
        corrupted = {
            "story_id": "story-corrupted-6h",
            "market_id": "polymarket:corrupted-market",
            "window": "7d",
            "story_window": "7d",
            "published_at": "2026-07-30T06:00:00Z",
        }
        conn.execute(
            "INSERT INTO stories VALUES (?, ?, ?, ?)",
            (
                corrupted["market_id"],
                "published_active",
                corrupted["published_at"],
                json.dumps(corrupted),
            ),
        )

        self.assertIsNone(
            find_existing_story(conn, corrupted["market_id"], None, "7d")
        )
        self.assertIsNone(
            find_existing_story(conn, corrupted["market_id"], None, "6h")
        )

    def test_refresh_never_migrates_a_story_to_another_window(self):
        decision = LifecycleDecision(
            action="refresh_existing",
            lifecycle_status="published_active",
            should_generate_copy=False,
            homepage_eligible=True,
            existing_story=None,
            story_id="story-1h",
            reason_codes=["within_ttl_data_refresh"],
        )
        story = refresh_story_from_signal(
            {"story_id": "story-1h", "market_id": "polymarket:one-market", "window": "1h", "story_window": "1h"},
            {"market_id": "polymarket:one-market", "window": "24h", "current_probability": 55, "previous_probability": 42},
            decision,
        )
        self.assertEqual(story["window"], "1h")
        self.assertEqual(story["story_window"], "1h")

    def test_expired_requalification_renews_the_lifecycle_anchor(self):
        decision = LifecycleDecision(
            action="refresh_existing",
            lifecycle_status="published_active",
            should_generate_copy=False,
            homepage_eligible=True,
            existing_story=None,
            story_id="story-1h",
            reason_codes=["ttl_expired_requalified", "new_movement_episode"],
        )
        story = apply_story_clocks(
            {"story_id": "story-1h", "window": "1h", "story_window": "1h", "published_at": "2026-07-27T00:00:00Z"},
            {
                "window": "1h",
                "source": "Polymarket",
                "probability": 61,
                "previous_probability": 44,
                "delta_points": 17,
                "volume_24h": 250_000,
                "liquidity": 80_000,
            },
            decision,
            now_text="2026-07-29T12:00:00Z",
        )
        self.assertEqual(story["last_requalified_at"], "2026-07-29T12:00:00Z")
        self.assertEqual(story["expires_at"], "2026-07-30T12:00:00Z")


if __name__ == "__main__":
    unittest.main()
