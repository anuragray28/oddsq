"""Tests for newsroom lifecycle and per-cycle budget gates."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from pmn.newsroom.lifecycle import (
    WINDOW_TTL_HOURS,
    decide_story_lifecycle,
    refresh_story_from_signal,
    story_within_memory_window,
)
from pmn.orchestrator.jobs_gen2 import (
    _load_memory_stories,
    _merge_public_story_inventory,
    _restore_active_public_story_memory,
)
from pmn.orchestrator.budget import CycleBudget
from pmn.storage.db import init_db, json_dumps


def _ts(hours_ago: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


class TestNewsroomLifecycle(unittest.TestCase):
    def setUp(self):
        self.conn = init_db(":memory:")
        self.conn.execute(
            "INSERT INTO markets (market_id, source, slug, question, category, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("m1", "polymarket", "test-market", "Will test market happen?", "world", _ts(), _ts()),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def _signal(self, probability=75, score=80):
        return {
            "signal_id": "sig1",
            "market_id": "m1",
            "trigger_type": "absolute_delta",
            "current_probability": probability,
            "previous_probability": 70,
            "delta_points": 5,
            "window": "24h",
            "volume_24h": 100000,
            "liquidity": 50000,
            "editorial_score": score,
            "cluster_key": "world:test",
            "severity": "high",
        }

    def _story(self, probability=75, hours_ago=1, window="24h"):
        story = {
            "story_id": "story1",
            "signal_id": "old_sig",
            "market_id": "m1",
            "slug": "test-market",
            "headline": "Test market reprices",
            "subtitle": "A useful test story.",
            "body": "The story body.",
            "probability": probability,
            "delta_points": 5,
            "window": window,
            "cluster_key": "world:test",
            "created_at": _ts(hours_ago),
            "status": "published_active",
        }
        self.conn.execute(
            "INSERT INTO stories (story_id, signal_id, market_id, slug, headline, subtitle, body, story_url, source_url, published_at, status, story_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                story["story_id"],
                story["signal_id"],
                story["market_id"],
                story["slug"],
                story["headline"],
                story["subtitle"],
                story["body"],
                "stories/test-market.html",
                "https://example.com",
                _ts(hours_ago),
                "published_active",
                json_dumps(story),
            ),
        )
        self.conn.commit()
        return story

    def test_new_signal_publishes_new_story(self):
        decision = decide_story_lifecycle(self.conn, self._signal())
        self.assertEqual(decision.action, "publish_new")
        self.assertTrue(decision.should_generate_copy)
        self.assertTrue(decision.homepage_eligible)

    def test_existing_story_rewrites_copy_when_public_probability_changes_inside_ttl(self):
        self._story(probability=75, hours_ago=1)
        decision = decide_story_lifecycle(self.conn, self._signal(probability=76))
        self.assertEqual(decision.action, "update_existing")
        self.assertTrue(decision.should_generate_copy)
        self.assertIn("public_factual_frame_changed", decision.reason_codes)
        refreshed = refresh_story_from_signal(decision.existing_story, self._signal(probability=76), decision)
        self.assertEqual(refreshed["headline"], "Test market reprices")
        self.assertEqual(refreshed["probability"], 76)

    def test_copy_reuse_refreshes_verified_sibling_evidence(self):
        self._story(probability=75, hours_ago=1)
        signal = self._signal(probability=76)
        signal["qualified_event_branches"] = [{
            "market_id": "sibling",
            "question": "Will the sibling win?",
            "window": "24h",
            "current_probability": 47,
            "previous_probability": 14,
            "delta_points": 33,
        }]
        decision = decide_story_lifecycle(self.conn, signal)

        refreshed = refresh_story_from_signal(decision.existing_story, signal, decision)

        self.assertEqual(
            refreshed["qualified_event_branches"][0]["current_probability"],
            47,
        )

    def test_material_move_updates_existing_story(self):
        self._story(probability=75, hours_ago=1)
        decision = decide_story_lifecycle(self.conn, self._signal(probability=65))
        self.assertEqual(decision.action, "update_existing")
        self.assertTrue(decision.should_generate_copy)
        self.assertIn("material_probability_change", decision.reason_codes)

    def test_same_cluster_different_market_publishes_new_story(self):
        """Cluster memory must not contaminate identity across contracts."""
        self._story(probability=75, hours_ago=1)
        self.conn.execute(
            "INSERT INTO markets (market_id, source, slug, question, category, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("m2", "polymarket", "other-market", "Will the other market happen?", "world", _ts(), _ts()),
        )
        self.conn.commit()
        signal = self._signal(probability=76)
        signal["signal_id"] = "sig2"
        signal["market_id"] = "m2"
        signal["slug"] = "other-market"
        signal["question"] = "Will the other market happen?"

        decision = decide_story_lifecycle(self.conn, signal)

        self.assertEqual(decision.action, "publish_new")
        self.assertIsNone(decision.existing_story)
        self.assertIsNone(decision.story_id)

    def test_mismatched_story_identity_publishes_new_story(self):
        """A stale story_id from another market cannot own the new market."""
        stale = self._story(probability=75, hours_ago=1)
        stale.update({
            "signal_id": "sig2",
            "market_id": "m2",
            "slug": "other-market",
            "question": "Will the other market happen?",
        })
        self.conn.execute(
            "INSERT INTO markets (market_id, source, slug, question, category, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("m2", "polymarket", "other-market", "Will the other market happen?", "world", _ts(), _ts()),
        )
        self.conn.execute(
            "UPDATE stories SET source_url = ?, story_json = ? WHERE story_id = ?",
            ("https://polymarket.com/event/other-market", json_dumps(stale), "story1"),
        )
        self.conn.commit()
        signal = self._signal(probability=76)
        signal["signal_id"] = "sig2"
        signal["market_id"] = "m2"
        signal["slug"] = "other-market"
        signal["question"] = "Will the other market happen?"

        decision = decide_story_lifecycle(self.conn, signal)

        self.assertEqual(decision.action, "publish_new")
        self.assertIsNone(decision.existing_story)

    def test_expired_short_window_new_episode_rewrites_copy(self):
        story = self._story(probability=75, hours_ago=25)
        story["movement_episode_key"] = "m1:1h:up:1:7"
        self.conn.execute("UPDATE stories SET story_json = ? WHERE story_id = ?", (json_dumps(story), "story1"))
        self.conn.commit()
        signal = self._signal(probability=76)
        signal["window"] = "1h"
        signal["delta_points"] = 5
        signal["movement_episode_key"] = "m1:1h:up:1:8"
        decision = decide_story_lifecycle(self.conn, signal)
        self.assertEqual(decision.action, "update_existing")
        self.assertTrue(decision.should_generate_copy)
        self.assertTrue(decision.homepage_eligible)
        self.assertIn("new_movement_episode", decision.reason_codes)

    def test_expired_short_window_cools_without_requalifying_move(self):
        self._story(probability=75, hours_ago=25)
        signal = self._signal(probability=76)
        signal["window"] = "1h"
        signal["delta_points"] = 4
        decision = decide_story_lifecycle(self.conn, signal)
        self.assertEqual(decision.action, "cool_existing")
        self.assertFalse(decision.homepage_eligible)

    def test_story_within_memory_window_uses_story_window_ttl(self):
        story = self._story(probability=75, hours_ago=23)
        story["window"] = "24h"
        self.assertTrue(story_within_memory_window(story))

    def test_window_shelf_lives_match_public_contract(self):
        self.assertEqual(WINDOW_TTL_HOURS["1h"], 24.0)
        self.assertEqual(WINDOW_TTL_HOURS["6h"], 48.0)
        self.assertEqual(WINDOW_TTL_HOURS["24h"], 72.0)
        self.assertEqual(WINDOW_TTL_HOURS["7d"], 168.0)
        self.assertEqual(WINDOW_TTL_HOURS["30d"], 720.0)

    def test_story_outside_memory_window_does_not_carry_forward(self):
        story = self._story(probability=75, hours_ago=25)
        story["window"] = "1h"
        self.assertFalse(story_within_memory_window(story))

    def test_load_memory_stories_carries_recent_story_from_last_deployment(self):
        self._story(probability=75, hours_ago=23)
        rows = _load_memory_stories(self.conn, active_story_ids=set(), config={})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["lifecycle_action"], "carry_forward_memory")

    def test_homepage_inventory_reloads_unexpired_database_story(self):
        self._story(probability=75, hours_ago=23, window="30d")

        rows = _restore_active_public_story_memory(
            self.conn,
            [],
            {},
            require_editorial_judge=False,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["window"], "30d")

    def test_load_memory_stories_does_not_reintroduce_rejected_current_market(self):
        self._story(probability=75, hours_ago=1)
        rows = _load_memory_stories(
            self.conn,
            active_story_ids=set(),
            config={},
            blocked_market_ids={"m1"},
        )
        self.assertEqual(rows, [])

    def test_load_memory_stories_skips_mismatched_identity(self):
        stale = self._story(probability=75, hours_ago=1)
        stale.update({
            "signal_id": "sig2",
            "market_id": "m2",
            "slug": "other-market",
        })
        self.conn.execute(
            "UPDATE stories SET story_json = ? WHERE story_id = ?",
            (json_dumps(stale), "story1"),
        )
        self.conn.commit()

        rows = _load_memory_stories(self.conn, active_story_ids=set(), config={})

        self.assertEqual(rows, [])

    def test_load_memory_stories_skips_expired_story_from_last_deployment(self):
        self._story(probability=75, hours_ago=25)
        row = self.conn.execute("SELECT * FROM stories WHERE story_id = ?", ("story1",)).fetchone()
        payload = json_dumps({
            **dict(row),
            "story_id": "story1",
            "window": "1h",
            "created_at": _ts(25),
            "published_at": _ts(25),
            "status": "published_active",
        })
        self.conn.execute("UPDATE stories SET story_json = ? WHERE story_id = ?", (payload, "story1"))
        self.conn.commit()
        rows = _load_memory_stories(self.conn, active_story_ids=set(), config={})
        self.assertEqual(rows, [])

    def test_inventory_retains_same_market_story_from_another_live_window(self):
        current = [{"signal_id": "current-1h", "market_id": "m1", "window": "1h"}]
        retained = [{"story_id": "retained-30d", "market_id": "m1", "window": "30d"}]

        rows = _merge_public_story_inventory(current, retained)

        self.assertEqual({row["window"] for row in rows}, {"1h", "30d"})

    def test_inventory_replaces_same_market_story_inside_same_window(self):
        current = [{"signal_id": "current-30d", "market_id": "m1", "window": "30d"}]
        retained = [{"story_id": "retained-30d", "market_id": "m1", "window": "30d"}]

        rows = _merge_public_story_inventory(current, retained)

        self.assertEqual(rows, current)


class TestCycleBudget(unittest.TestCase):
    def test_publish_new_is_not_capped_per_cycle(self):
        budget = CycleBudget(max_story_generations=1)

        self.assertTrue(budget.allow_story_generation("publish_new", "story1"))
        self.assertTrue(budget.allow_story_generation("publish_new", "story2"))

        self.assertEqual(budget.summary()["story_generations"], 2)
        self.assertEqual(budget.summary()["denials"], [])

    def test_existing_story_rewrites_are_still_capped(self):
        budget = CycleBudget(max_story_rewrites=1)
        self.assertTrue(budget.allow_story_generation("update_existing", "story1"))
        self.assertFalse(budget.allow_story_generation("update_existing", "story2"))
        self.assertEqual(len(budget.summary()["denials"]), 1)


if __name__ == "__main__":
    unittest.main()
