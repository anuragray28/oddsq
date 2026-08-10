"""Tests for frontend URL routing contract."""

from __future__ import annotations

import unittest

from pmn.publish.frontend import (
    _certain_news_headline,
    _frontend_item,
    _new_market_headline,
    _polish_public_text,
    _unlikely_news_headline,
)


class FrontendUrlTests(unittest.TestCase):
    def _signal(self, **overrides) -> dict:
        base = {
            "signal_id": "sig-1",
            "market_id": "polymarket:mkt-1",
            "slug": "test-market",
            "headline": "Test headline",
            "question": "Will something happen?",
            "current_probability": 45,
            "previous_probability": 40,
            "delta_points": 5,
            "window": "24h",
            "volume_24h": 250_000,
            "liquidity": 200_000,
            "source": "Polymarket",
            "source_url": "https://polymarket.com/event/test-market",
            "category": "POLITICS",
            "trigger_type": "major_repricing",
        }
        base.update(overrides)
        return base

    def test_ticker_item_has_polymarket_source_url(self):
        sig = self._signal()
        item = _frontend_item(sig)
        self.assertEqual(item["sourceUrl"], "https://polymarket.com/event/test-market")
        self.assertIsNone(item["storyUrl"])
        self.assertFalse(item["hasStory"])

    def test_asset_rail_item_has_polymarket_source_url(self):
        sig = self._signal(
            question="Will Bitcoin dip below $60,000?",
            category="CRYPTO",
            eventRoute="asset_rail",
        )
        item = _frontend_item(sig)
        self.assertEqual(item["sourceUrl"], "https://polymarket.com/event/test-market")
        self.assertIsNone(item["storyUrl"])
        self.assertFalse(item["hasStory"])

    def test_homepage_card_has_no_local_story_url(self):
        sig = self._signal()
        item = _frontend_item(sig)
        self.assertIsNone(item["storyUrl"])
        self.assertFalse(item["hasStory"])
        # sourceUrl must also be present for the "Open on Polymarket" CTA
        self.assertEqual(item["sourceUrl"], "https://polymarket.com/event/test-market")

    def test_editorial_story_no_longer_preserves_local_story_url(self):
        item = _frontend_item(self._signal(
            story_id="story-1",
            story_url="stories/test-market.html",
        ))
        # OddsQ no longer publishes local story pages.
        self.assertIsNone(item["storyUrl"])
        self.assertFalse(item["storyUrlOk"])
        self.assertFalse(item["hasStory"])

    def test_lead_story_has_only_source_url(self):
        sig = self._signal(
            headline="Major event shifts market odds",
            source_url="https://polymarket.com/event/major-event",
        )
        item = _frontend_item(sig)
        self.assertIsNone(item["storyUrl"])
        self.assertFalse(item["hasStory"])
        self.assertEqual(item["sourceUrl"], "https://polymarket.com/event/major-event")

    def test_market_item_without_story_has_source_url(self):
        """Lightweight market items should still link to the source."""
        from pmn.publish.frontend import _market_to_frontend_item
        market = {
            "market_id": "polymarket:mkt-2",
            "slug": "lightweight",
            "question": "Will it rain?",
            "source": "Polymarket",
            "url": "https://polymarket.com/event/rain",
            "category": "WEIRD",
        }
        item = _market_to_frontend_item(market)
        self.assertEqual(item["sourceUrl"], "https://polymarket.com/event/rain")
        self.assertIsNone(item["storyUrl"])
        self.assertFalse(item["hasStory"])
        self.assertTrue(item["sourceUrlOk"])

    def test_consensus_labels_avoid_repetitive_likely_language(self):
        high = _certain_news_headline("Will the Fed hold rates in July?")
        low = _unlikely_news_headline("Will the Fed cut rates by 100 bps in July?")
        self.assertNotRegex(high.lower(), r"strongly favored|likely")
        self.assertNotRegex(low.lower(), r"unlikely|long shot|remains")
        self.assertNotIn(":", high)
        self.assertNotIn(":", low)

    def test_new_market_labels_are_explicit_and_not_copied_questions(self):
        headline = _new_market_headline("Will OpenAI launch a new model this month?")
        self.assertFalse(headline.startswith("New market: "))
        self.assertNotIn("Will ", headline)

    def test_public_copy_never_ends_with_a_dangling_connective(self):
        self.assertEqual(
            _polish_public_text(
                "U.S. anti-cartel operations outside the U.S. by July 31 odds jump from 34% to 68% over"
            ),
            "U.S. anti-cartel operations outside the U.S. by July 31 odds jump from 34% to 68%",
        )

    def test_public_headline_drops_redundant_window_suffix(self):
        self.assertEqual(
            _polish_public_text("SpaceX $140 July close above case slips in one hour"),
            "SpaceX $140 July close above case slips",
        )
        self.assertEqual(
            _polish_public_text(
                "U.S. anti-cartel operation odds jump from 34% to 68% over 24h"
            ),
            "U.S. anti-cartel operation odds jump from 34% to 68%",
        )

    def test_card_cannot_drop_the_named_market_subject(self):
        item = _frontend_item(self._signal(
            question="Iran leadership change by June 30, 2027?",
            headline="Iran leadership change odds gain ground before the June 2027 deadline",
            cardHeadline="Leadership change by June 30 moves higher but remains below majority view",
        ))
        self.assertIn("Iran", item["cardHeadline"])
        self.assertNotIn("remains below majority", item["cardHeadline"])


if __name__ == "__main__":
    unittest.main()
