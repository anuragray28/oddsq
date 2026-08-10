from __future__ import annotations

import unittest

from pmn.orchestrator.jobs_gen2 import (
    _rebase_public_market_facts,
    _repair_story_window_identity,
    _story_identity_matches_window,
)


class PublicFactReconciliationTests(unittest.TestCase):
    def test_fixed_window_snapshot_rebases_the_complete_evidence_frame(self):
        story = {
            "market_id": "polymarket:one",
            "yes_token_id": "yes-one",
            "probability": 42,
            "current_probability": 42,
            "previous_probability": 30,
            "delta_points": 12,
            "window": "6h",
            "headline": "Context-rich approved headline",
        }
        current = {
            "polymarket:one": {
                "market_id": "polymarket:one",
                "yes_token_id": "yes-one",
                "probability": 55,
                "volume_24h": 250_000,
                "liquidity": 80_000,
                "observed_at": "2026-07-29T04:00:00Z",
                "updated_at": "2026-07-29T04:00:00Z",
            }
        }
        window_facts = {
            ("polymarket:one", "6h"): {
                "current_probability": 55,
                "previous_probability": 61,
                "delta_points": -6,
                "volume_window": 175_000,
                "volume_24h": 250_000,
                "liquidity": 80_000,
                "checked_at": "2026-07-29T04:00:00Z",
                "provider": "polymarket_clob",
            }
        }
        rebased, available = _rebase_public_market_facts(story, current, window_facts)
        self.assertTrue(available)
        self.assertEqual(rebased["probability"], 55)
        self.assertEqual(rebased["current_probability"], 55)
        self.assertEqual(rebased["previous_probability"], 61)
        self.assertEqual(rebased["delta_points"], -6)
        self.assertEqual(rebased["window"], "6h")
        self.assertEqual(rebased["headline"], "Context-rich approved headline")

    def test_missing_fixed_window_snapshot_cannot_partially_rebase_a_movement_story(self):
        story = {
            "market_id": "polymarket:one",
            "yes_token_id": "yes-one",
            "probability": 42,
            "previous_probability": 30,
            "delta_points": 12,
            "window": "6h",
        }
        current = {
            "polymarket:one": {
                "yes_token_id": "yes-one",
                "probability": 55,
            }
        }
        rebased, available = _rebase_public_market_facts(story, current, {})
        self.assertFalse(available)
        self.assertEqual(rebased["probability"], 42)
        self.assertEqual(rebased["previous_probability"], 30)
        self.assertEqual(rebased["delta_points"], 12)

    def test_token_mismatch_is_not_rebased(self):
        story = {"market_id": "polymarket:one", "yes_token_id": "yes-one", "probability": 42}
        current = {"polymarket:one": {"yes_token_id": "no-one", "probability": 55}}
        rebased, available = _rebase_public_market_facts(story, current)
        self.assertFalse(available)
        self.assertEqual(rebased["probability"], 42)

    def test_missing_current_probability_is_not_published_as_stale_fact(self):
        story = {"market_id": "polymarket:one", "yes_token_id": "yes-one", "probability": 42}
        current = {"polymarket:one": {"yes_token_id": "yes-one", "probability": None}}
        _rebased, available = _rebase_public_market_facts(story, current)
        self.assertFalse(available)

    def test_story_identity_cannot_change_lifecycle_window(self):
        self.assertFalse(_story_identity_matches_window({
            "story_id": "story_market_7d",
            "story_window": "1h",
        }))
        self.assertFalse(_story_identity_matches_window({
            "story_id": "story-market-6h",
            "story_window": "7d",
        }))
        self.assertTrue(_story_identity_matches_window({
            "story_id": "story_market_1h",
            "story_window": "1h",
        }))

    def test_legacy_window_mismatch_is_rekeyed_without_changing_copy_or_clocks(self):
        legacy = {
            "story_id": "story_2026-07-25_polymarket-harry-kane_7d",
            "signal_id": "belief_2026-07-25_polymarket-harry-kane_7d",
            "market_id": "polymarket:harry-kane",
            "story_window": "30d",
            "window": "30d",
            "headline": "Harry Kane strengthens his Ballon d'Or position",
            "first_published_at": "2026-07-25T10:00:00Z",
            "last_requalified_at": "2026-07-28T19:15:52Z",
        }
        repaired, changed = _repair_story_window_identity(legacy)
        self.assertTrue(changed)
        self.assertTrue(repaired["story_id"].endswith("_30d"))
        self.assertTrue(repaired["signal_id"].endswith("_30d"))
        self.assertEqual(repaired["headline"], legacy["headline"])
        self.assertEqual(repaired["last_requalified_at"], legacy["last_requalified_at"])


if __name__ == "__main__":
    unittest.main()
