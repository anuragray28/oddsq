"""Tests for pmn.social.quality_gate — QA and deduplication."""

import pytest

from pmn.social.quality_gate import run_quality_gate


class TestQualityGateReady:
    def test_clean_package_is_ready(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {
                "question": "Will Trump win?",
                "source_url": "https://polymarket.com/event/trump",
            },
            "movement": {
                "window": "1h",
                "previous_probability": 40,
                "current_probability": 50,
                "delta_points": 10,
                "volume": 100000,
                "liquidity": 500000,
            },
            "context": {
                "homepage_headline": "Trump odds rose from 40% to 50%",
                "story_url": "https://oddsq.com/stories/trump",
            },
            "content_hash": "abc123",
        }
        post_result = {
            "telegram_text": "Trump odds rose from 40% to 50%\n50% now, up 10 pts in the last 1h on Polymarket",
            "source": "Polymarket",
            "badges_used": [],
            "character_count": 62,
            "within_x_limit": True,
        }
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "ready"
        assert qa["quality_score"] >= 8.0
        assert not qa["hard_repairs"]

    def test_missing_source_url_needs_repair(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {
                "question": "Will Trump win?",
                "source_url": "",
            },
            "movement": {
                "window": "1h",
                "previous_probability": 40,
                "current_probability": 50,
                "delta_points": 10,
            },
            "context": {
                "homepage_headline": "Trump odds rose from 40% to 50%",
                "story_url": "https://oddsq.com/stories/trump",
            },
            "content_hash": "abc123",
        }
        post_result = {
            "telegram_text": "Trump odds rose from 40% to 50%\n50% now, up 10 pts in the last 1h on Polymarket",
            "within_x_limit": True,
        }
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "needs_repair"
        assert any("missing Polymarket source URL" in r for r in qa["hard_repairs"])

    def test_missing_oddsq_story_url_does_not_block_telegram_headline_only(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {
                "question": "Will Trump win?",
                "source_url": "https://polymarket.com/event/trump",
            },
            "movement": {
                "window": "1h",
                "previous_probability": 40,
                "current_probability": 50,
                "delta_points": 10,
            },
            "context": {"homepage_headline": "Trump moves from 40% to 50%"},
            "content_hash": "abc123",
        }
        post_result = {
            "telegram_text": "Trump moves from 40% to 50%\n50% now, up 10 pts in the last 1h on Polymarket",
            "within_x_limit": True,
        }
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())

        assert qa["status"] == "ready"
        assert "missing or invalid OddsQ story URL" not in qa["hard_repairs"]

    def test_exceeds_280_chars_needs_repair(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {"question": "X", "source_url": "https://polymarket.com/event/x"},
            "movement": {"window": "1h", "delta_points": 10, "current_probability": 50},
            "context": {"homepage_headline": "X", "story_url": "https://oddsq.com/stories/x"},
            "content_hash": "abc123",
        }
        post_result = {
            "telegram_text": "A" * 300,
            "within_x_limit": False,
        }
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "needs_repair"
        assert any("exceeds 280" in r for r in qa["hard_repairs"])

    def test_forbidden_phrase_needs_repair(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {"question": "X", "source_url": "https://polymarket.com/event/x"},
            "movement": {"window": "1h", "delta_points": 10, "current_probability": 50},
            "context": {"homepage_headline": "X", "story_url": "https://oddsq.com/stories/x"},
            "content_hash": "abc123",
        }
        post_result = {
            "telegram_text": "X\nInsiders are betting on this outcome in the last 1h on Polymarket",
            "within_x_limit": True,
        }
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "needs_repair"
        assert any("forbidden phrase" in r for r in qa["hard_repairs"])


class TestQualityGateDuplicates:
    def test_duplicate_dedupe_key_blocked(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {
                "question": "Will Trump win?",
                "source_url": "https://polymarket.com/event/trump",
                "event_id": "evt_1",
                "market_id": "mkt_1",
            },
            "movement": {"window": "1h", "delta_points": 10, "current_probability": 50},
            "context": {"homepage_headline": "Trump odds rose", "story_url": "https://oddsq.com/stories/trump"},
            "content_hash": "abc123",
        }
        post_result = {"telegram_text": "Trump odds rose in the last 1h on Polymarket", "within_x_limit": True}
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys={"politics:evt_1:mkt_1:::trump-odds-rose"}, recent_content_hashes=set())
        assert qa["status"] == "duplicate_or_superseded"
        assert qa["quality_score"] == 0.0

    def test_duplicate_content_hash_blocked(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {"question": "Will Trump win?", "source_url": "https://polymarket.com/event/trump"},
            "movement": {"window": "1h", "delta_points": 10, "current_probability": 50},
            "context": {"homepage_headline": "Trump odds rose", "story_url": "https://oddsq.com/stories/trump"},
            "content_hash": "hash123",
        }
        post_result = {"telegram_text": "Trump odds rose in the last 1h on Polymarket", "within_x_limit": True}
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes={"hash123"})
        assert qa["status"] == "duplicate_or_superseded"


class TestQualityGateNumbers:
    def test_consistent_majority_benchmark_is_supported(self):
        evidence = {
            "post_id": "p-majority",
            "signal_id": "s-majority",
            "topic": "politics",
            "market": {"question": "Will the official leave?", "source_url": "https://polymarket.com/event/official"},
            "movement": {"window": "1h", "previous_probability": 18.5, "current_probability": 26.65, "delta_points": 8.15},
            "context": {
                "homepage_headline": "Exit probability rises but remains below 50%",
                "story_url": "https://oddsq.com/stories/official",
                "supported_probabilities": [18.5, 26.65],
            },
            "content_hash": "majority-benchmark",
        }
        post = {
            "telegram_text": "Exit probability rises but remains below 50%\n27% now, up 8 pts in the last 1h on Polymarket",
        }
        qa = run_quality_gate(evidence, post, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "ready"
        assert "unsupported percentage in website headline" not in qa["hard_repairs"]

    def test_inconsistent_majority_benchmark_is_rejected(self):
        evidence = {
            "post_id": "p-majority-wrong",
            "signal_id": "s-majority-wrong",
            "topic": "politics",
            "market": {"question": "Will the official leave?", "source_url": "https://polymarket.com/event/official"},
            "movement": {"window": "1h", "previous_probability": 52, "current_probability": 61, "delta_points": 9},
            "context": {
                "homepage_headline": "Exit probability rises but remains below 50%",
                "story_url": "https://oddsq.com/stories/official",
                "supported_probabilities": [52, 61],
            },
            "content_hash": "majority-benchmark-wrong",
        }
        post = {
            "telegram_text": "Exit probability rises but remains below 50%\n61% now, up 9 pts in the last 1h on Polymarket",
        }
        qa = run_quality_gate(evidence, post, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "needs_repair"
        assert "unsupported percentage in website headline" in qa["hard_repairs"]

    def test_numbers_match(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {"question": "X", "source_url": "https://polymarket.com/event/x"},
            "movement": {"window": "1h", "previous_probability": 40, "current_probability": 50, "delta_points": 10},
            "context": {"homepage_headline": "X", "story_url": "https://oddsq.com/stories/x"},
            "content_hash": "abc123",
        }
        post_result = {"telegram_text": "X\n50% now, up 10 pts in the last 1h on Polymarket", "within_x_limit": True}
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "ready"
        assert not any("numbers" in r for r in qa["hard_repairs"])

    def test_numbers_mismatch(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {"question": "X", "source_url": "https://polymarket.com/event/x"},
            "movement": {"window": "1h", "previous_probability": 40, "current_probability": 50, "delta_points": 10},
            "context": {"homepage_headline": "X", "story_url": "https://oddsq.com/stories/x"},
            "content_hash": "abc123",
        }
        post_result = {"telegram_text": "X\n99% now, up 99 pts in the last 1h on Polymarket", "within_x_limit": True}
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert qa["status"] == "needs_repair"
        assert any("numbers" in r for r in qa["hard_repairs"])


class TestQualityGateScore:
    def test_score_range(self):
        evidence = {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {"question": "X", "source_url": "https://polymarket.com/event/x"},
            "movement": {"window": "1h", "delta_points": 10, "current_probability": 50},
            "context": {"homepage_headline": "Something happened that is quite important", "story_url": "https://oddsq.com/stories/something"},
            "content_hash": "abc123",
        }
        post_result = {"telegram_text": "Something happened that is quite important\n50% now, up 10 pts in the last 1h on Polymarket", "within_x_limit": True}
        qa = run_quality_gate(evidence, post_result, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert 0.0 <= qa["quality_score"] <= 10.0


class TestTelegramContract:
    def _evidence(self):
        return {
            "post_id": "p1",
            "signal_id": "s1",
            "topic": "politics",
            "market": {"question": "Will Trump win?", "source_url": "https://polymarket.com/event/trump"},
            "movement": {"window": "1h", "previous_probability": 40, "current_probability": 50, "delta_points": 10},
            "context": {"homepage_headline": "Trump odds rose from 40% to 50%", "story_url": "https://oddsq.com/stories/trump"},
            "content_hash": "contract",
        }

    def test_rejects_link(self):
        post = {"telegram_text": "Trump odds rose from 40% to 50%\n50% now on Polymarket https://oddsq.com/stories/trump"}
        qa = run_quality_gate(self._evidence(), post, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert "Telegram copy must not contain a URL" in qa["hard_repairs"]

    def test_rejects_more_than_two_lines(self):
        post = {"telegram_text": "Trump odds rose from 40% to 50%\n50% now on Polymarket\nExtra"}
        qa = run_quality_gate(self._evidence(), post, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert "Telegram copy must contain exactly two non-empty lines" in qa["hard_repairs"]

    def test_rejects_changed_headline(self):
        post = {"telegram_text": "Trump market update\n50% now, up 10 pts in the last 1h on Polymarket"}
        qa = run_quality_gate(self._evidence(), post, recent_dedupe_keys=set(), recent_content_hashes=set())
        assert "Telegram first line must identify the source window and venue" in qa["hard_repairs"]
