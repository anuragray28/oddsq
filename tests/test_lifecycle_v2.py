"""Tests for lifecycle V2: reframed state and reversal detection."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.newsroom.lifecycle import (
    LifecycleDecision,
    decide_story_lifecycle,
    refresh_story_from_signal,
    _canonical_state,
    WINDOW_TTL_HOURS,
)


class DummyConnection:
    """In-memory conn-like object for lifecycle tests."""

    def __init__(self, stories=None):
        self.stories = stories or []

    def execute(self, sql, params=None):
        return self

    def fetchall(self):
        return self.stories

    def fetchone(self):
        return self.stories[0] if self.stories else None


class TestLifecycleV2(unittest.TestCase):
    def test_one_hour_story_lifetime_is_a_full_day(self):
        self.assertEqual(WINDOW_TTL_HOURS["1h"], 24.0)

    def test_canonical_state_mapping(self):
        self.assertEqual(_canonical_state("published_emerging"), "emerging")
        self.assertEqual(_canonical_state("published_active"), "active")
        self.assertEqual(_canonical_state("published_developing"), "developing")
        self.assertEqual(_canonical_state("published_reframed"), "reframed")
        self.assertEqual(_canonical_state("published_cooling"), "cooling")
        self.assertEqual(_canonical_state("published_archived"), "archived")

    def test_reframe_on_reversal_and_large_move(self):
        story = {
            "story_id": "s1",
            "market_id": "m1",
            "cluster_key": "geo:iran",
            "probability": 60,
            "published_at": "2026-06-04T00:00:00Z",
            "status": "published_active",
        }
        conn = DummyConnection([story])
        signal = {
            "market_id": "m1",
            "cluster_key": "geo:iran",
            "current_probability": 45,
            "delta_points": -15,
            "trigger_type": "reversal",
            "severity": "high",
        }
        decision = decide_story_lifecycle(conn, signal, config={"story_reframe_delta_points": 8})
        self.assertEqual(decision.action, "reframe_existing")
        self.assertEqual(decision.lifecycle_status, "published_reframed")
        self.assertTrue(decision.should_generate_copy)

    def test_update_existing_on_material_change(self):
        story = {
            "story_id": "s1",
            "market_id": "m1",
            "cluster_key": "geo:iran",
            "probability": 60,
            "published_at": "2026-06-04T00:00:00Z",
            "status": "published_active",
        }
        conn = DummyConnection([story])
        signal = {
            "market_id": "m1",
            "cluster_key": "geo:iran",
            "current_probability": 68,
            "delta_points": 8,
            "trigger_type": "absolute_delta",
            "severity": "medium",
        }
        decision = decide_story_lifecycle(conn, signal, config={"story_update_delta_points": 5})
        self.assertEqual(decision.action, "update_existing")
        self.assertEqual(decision.lifecycle_status, "published_developing")

    def test_refresh_within_ttl(self):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        published = now.replace(minute=0, second=0, microsecond=0).isoformat().replace("+00:00", "Z")
        story = {
            "story_id": "s1",
            "market_id": "m1",
            "cluster_key": "geo:iran",
            "probability": 60,
            "current_probability": 60,
            "previous_probability": 59,
            "delta_points": 1,
            "window": "1h",
            "published_at": published,
            "status": "published_active",
        }
        conn = DummyConnection([story])
        signal = {
            "market_id": "m1",
            "cluster_key": "geo:iran",
            "current_probability": 60,
            "previous_probability": 59,
            "delta_points": 1,
            "window": "1h",
            "trigger_type": "absolute_delta",
            "severity": "medium",
        }
        decision = decide_story_lifecycle(conn, signal, config={"story_update_delta_points": 5})
        self.assertEqual(decision.action, "refresh_existing")
        self.assertFalse(decision.should_generate_copy)

    def test_any_displayed_factual_change_requires_fresh_provider_copy(self):
        from datetime import datetime, timezone
        published = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        story = {
            "story_id": "s1",
            "market_id": "m1",
            "question": "Will the test outcome happen?",
            "probability": 17.0,
            "current_probability": 17.0,
            "previous_probability": 10.0,
            "delta_points": 7.0,
            "window": "6h",
            "published_at": published,
            "status": "published_active",
        }
        signal = {
            **story,
            "signal_id": "new-signal",
            "current_probability": 12.5,
            "delta_points": 2.5,
        }
        decision = decide_story_lifecycle(DummyConnection([story]), signal)
        self.assertEqual(decision.action, "update_existing")
        self.assertTrue(decision.should_generate_copy)
        self.assertIn("public_factual_frame_changed", decision.reason_codes)

    def test_refresh_synchronizes_probability_aliases(self):
        decision = LifecycleDecision(
            action="refresh_existing",
            lifecycle_status="published_active",
            should_generate_copy=False,
            homepage_eligible=True,
            existing_story=None,
            story_id="s1",
            reason_codes=["within_ttl_data_refresh"],
        )
        refreshed = refresh_story_from_signal(
            {"story_id": "s1", "probability": 40, "current_probability": 40},
            {"current_probability": 41.25, "previous_probability": 38, "delta_points": 3.25},
            decision,
        )
        self.assertEqual(refreshed["probability"], 41.25)
        self.assertEqual(refreshed["current_probability"], 41.25)


if __name__ == "__main__":
    unittest.main()
