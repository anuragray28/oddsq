"""Tests for social distribution engine."""

from __future__ import annotations

import unittest
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.social.selector import _social_score
from pmn.social.copy import build_x_text, validate_x_text
from pmn.social.visual_spec import build_social_visual_spec


class TestSocialEngine(unittest.TestCase):
    def test_social_score_prefers_hero_and_attention(self):
        strong = {"scores": {"hero_score": 90, "attention": 80, "motion": 70, "conviction": 60}}
        weak = {"scores": {"hero_score": 20, "attention": 30, "motion": 40, "conviction": 50}}
        self.assertGreater(_social_score(strong), _social_score(weak))

    def test_copy_is_punchy_not_robotic(self):
        text = build_x_text(
            headline="Iran ceasefire odds fall to 42%",
            probability=42,
            delta_points=-8,
            volume_24h=500000,
            story_url="https://pmn.news/stories/iran",
            why_it_matters="Diplomatic window may be closing.",
        )
        self.assertIn("42%", text)
        self.assertIn("points down", text)
        self.assertNotIn("24h volume", text)  # not in punchy copy
        self.assertLessEqual(len(text), 280)

    def test_copy_validation_rejects_repeated_templates(self):
        bad = "Market-implied probability is not certainty. Market-implied probability is not certainty."
        result = validate_x_text(bad)
        self.assertFalse(result["valid"])

    def test_social_visual_spec_includes_numbers(self):
        spec = build_social_visual_spec({
            "signal_id": "sig_1",
            "headline": "Test",
            "question": "Will it rain?",
            "current_probability": 65,
            "delta_points": 10,
            "window": "1h",
            "source": "Polymarket",
            "category": "WEATHER",
        })
        self.assertEqual(spec["chart"]["type"], "social_delta_card")
        self.assertTrue(spec["chart"]["show_numbers"])


if __name__ == "__main__":
    unittest.main()
