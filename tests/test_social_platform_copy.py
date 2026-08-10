"""Tests for pmn.social.platform_copy — social text packager."""

import pytest

from pmn.social.platform_copy import build_telegram_text, build_post_result, _decide_badges


class TestBuildTelegramText:
    def test_normal_post(self):
        evidence = {
            "context": {"homepage_headline": "Trump odds rose from 40% to 50%", "story_url": "stories/trump.html"},
            "market": {"question": "Will Trump win?"},
            "movement": {"window": "1h", "previous_probability": 40, "current_probability": 50, "delta_points": 10, "volume": 10000, "liquidity": 50000},
            "topic": "politics",
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "1H Polymarket:"
        assert text.splitlines()[1] == "The market moved in favor of Trump winning, from 40% to 50%."
        assert "http" not in text
        assert len(text.splitlines()) == 2

    def test_breaking_post(self):
        evidence = {
            "context": {"homepage_headline": "Trump odds surged from 30% to 60%", "story_url": "stories/trump.html"},
            "market": {"question": "Will Trump win?"},
            "movement": {"window": "1h", "previous_probability": 30, "current_probability": 60, "delta_points": 30, "volume": 10000, "liquidity": 50000},
            "topic": "politics",
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "1H Polymarket:"
        assert text.splitlines()[1] == "The market moved in favor of Trump winning, from 30% to 60%."

    def test_kalshi_post_names_the_actual_source(self):
        evidence = {
            "market": {"source": "Kalshi", "question": "Will Congress avoid a shutdown?"},
            "movement": {"window": "24h", "previous_probability": 40, "current_probability": 58, "delta_points": 18},
        }
        result = build_post_result(evidence)
        assert result["telegram_text"].splitlines()[0] == "24H Kalshi:"
        assert result["source"] == "Kalshi"

    def test_high_volume_second_line_only_for_unusually_high_volume(self):
        evidence = {
            "context": {"homepage_headline": "Bitcoin below $55K odds rose", "story_url": "stories/bitcoin.html"},
            "market": {"question": "Will Bitcoin fall below $55K?"},
            "movement": {"window": "24h", "previous_probability": 32, "current_probability": 42, "delta_points": 10, "volume": 1_200_000, "liquidity": 50000},
            "topic": "asset",
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "24H Polymarket:"
        assert text.splitlines()[1] == "Bitcoin falling below $55K strengthened from 32% to 42%."

    def test_no_second_line_for_merely_decent_volume(self):
        evidence = {
            "context": {"homepage_headline": "Bitcoin below $55K odds rose", "story_url": "stories/bitcoin.html"},
            "movement": {"window": "24h", "previous_probability": 32, "current_probability": 42, "delta_points": 10, "volume": 600000, "liquidity": 50000},
            "topic": "asset",
        }
        text = build_telegram_text(evidence)
        assert "$600K volume" not in text

    def test_high_liquidity_second_line_only_for_unusually_high_liquidity(self):
        evidence = {
            "context": {"homepage_headline": "Gold July target band surged", "story_url": "stories/gold.html"},
            "movement": {"window": "24h", "previous_probability": 45, "current_probability": 55, "delta_points": 10, "volume": 10000, "liquidity": 1_200_000},
            "topic": "asset",
        }
        text = build_telegram_text(evidence)
        assert "$1.2M liquidity" not in text

    def test_long_window_wording(self):
        evidence = {
            "context": {"homepage_headline": "Fed hike odds shifted", "story_url": "stories/fed.html"},
            "market": {"question": "Will the Fed hold rates?"},
            "movement": {"window": "7d", "previous_probability": 43, "current_probability": 55, "delta_points": 12, "volume": 10000, "liquidity": 50000},
            "topic": "macro",
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "7D Polymarket:"
        assert text.splitlines()[1] == "The market moved in favor of the Fed holding rates, from 43% to 55%."

    def test_30d_window(self):
        evidence = {
            "context": {"homepage_headline": "OpenAI IPO odds fell", "story_url": "stories/openai.html"},
            "market": {"question": "Will OpenAI launch an IPO?"},
            "movement": {"window": "30d", "previous_probability": 50, "current_probability": 35, "delta_points": -15, "volume": 10000, "liquidity": 50000},
            "topic": "tech",
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "30D Polymarket:"
        assert text.splitlines()[1] == "The market turned against OpenAI launching an IPO, falling from 50% to 35%."

    def test_excludes_story_link(self):
        evidence = {
            "context": {"homepage_headline": "Something moved", "story_url": "stories/update.html"},
            "movement": {"window": "1h", "previous_probability": 50, "current_probability": 55, "delta_points": 5, "volume": 10000, "liquidity": 50000},
            "topic": "other",
        }
        text = build_telegram_text(evidence)
        assert "https://oddsq.com/stories/update.html" not in text
        assert "http" not in text

    def test_uses_market_question_before_a_generic_homepage_headline(self):
        evidence = {
            "context": {"homepage_headline": "Bitcoin target falls below even odds", "story_url": "stories/bitcoin.html"},
            "market": {"question": "Will Harry Kane win the Ballon d'Or?"},
            "movement": {"window": "24h", "previous_probability": 70, "current_probability": 46, "delta_points": -24, "volume": 10000, "liquidity": 50000},
            "topic": "crypto",
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "24H Polymarket:"
        assert text.splitlines()[1] == "The market turned against Harry Kane winning the Ballon d'Or, falling from 70% to 46%."

    def test_rephrases_us_announces_end_of_question_without_changing_the_event(self):
        evidence = {
            "context": {"homepage_headline": "Traders lower expectations for an Iranian blockade announcement"},
            "market": {"question": "US announces end of Iranian blockade by August 31, 2026?"},
            "movement": {"window": "7d", "previous_probability": 45, "current_probability": 28, "delta_points": -17},
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "7D Polymarket:"
        assert text.splitlines()[1] == (
            "The US announcing an end to Iranian blockade by August 31, 2026 weakened from 45% to 28%."
        )

    def test_rephrases_compressed_ceasefire_contract_without_editorial_fallback(self):
        evidence = {
            "context": {"homepage_headline": "Traders lower expectation for US-Iran ceasefire by August 31"},
            "market": {"question": "US x Iran Effective Ceasefire by August 31?"},
            "movement": {"window": "7d", "previous_probability": 72.5, "current_probability": 48.0, "delta_points": -24.5},
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[0] == "7D Polymarket:"
        assert text.splitlines()[1] == (
            "The market turned against an effective US-Iran ceasefire by August 31, falling from 72% to 48%."
        )

    def test_uses_the_market_question_when_a_box_office_outcome_uses_beat(self):
        evidence = {
            "context": {"homepage_headline": "Spider-Man gains momentum ahead of box office debut"},
            "market": {"question": "Will Spider-Man: Brand New Day beat Avengers: Endgame's opening weekend record?"},
            "movement": {"window": "6h", "previous_probability": 42, "current_probability": 62, "delta_points": 20},
        }
        text = build_telegram_text(evidence)
        assert text.splitlines()[1] == (
            "The market moved in favor of Spider-Man: Brand New Day beating Avengers: Endgame's opening weekend record, from 42% to 62%."
        )

    def test_within_x_limit(self):
        evidence = {
            "context": {"homepage_headline": "Trump odds rose from 40% to 50%", "story_url": "stories/trump.html"},
            "movement": {"window": "1h", "previous_probability": 40, "current_probability": 50, "delta_points": 10, "volume": 10000, "liquidity": 50000},
            "topic": "politics",
        }
        result = build_post_result(evidence)
        assert result["within_x_limit"] is True
        assert result["character_count"] <= 280


class TestDecideBadges:
    def test_breaking_badge_large_delta(self):
        evidence = {
            "movement": {"delta_points": 30, "volume": 1000, "liquidity": 1000, "window": "1h"},
            "topic": "politics",
        }
        badges = _decide_badges(evidence)
        assert "breaking" in badges

    def test_no_breaking_for_small_delta(self):
        evidence = {
            "movement": {"delta_points": 5, "volume": 1000, "liquidity": 1000, "window": "1h"},
            "topic": "politics",
        }
        badges = _decide_badges(evidence)
        assert "breaking" not in badges

    def test_high_volume_badge(self):
        evidence = {
            "movement": {"delta_points": 5, "volume": 1_200_000, "liquidity": 1000, "window": "1h"},
            "topic": "other",
        }
        badges = _decide_badges(evidence)
        assert "high_volume" in badges

    def test_very_high_volume_badge(self):
        evidence = {
            "movement": {"delta_points": 5, "volume": 5_200_000, "liquidity": 1000, "window": "1h"},
            "topic": "other",
        }
        badges = _decide_badges(evidence)
        assert "very_high_volume" in badges
        assert "high_volume" not in badges  # very_high takes precedence

    def test_critical_topic_short_window(self):
        evidence = {
            "movement": {"delta_points": 12, "volume": 1000, "liquidity": 1000, "window": "1h"},
            "topic": "geo",
        }
        badges = _decide_badges(evidence)
        assert "breaking" not in badges
