"""Tests for pmn.social.evidence — evidence packet builder."""

import pytest

from pmn.social.evidence import build_evidence_packet, build_from_home_candidate


class TestBuildEvidencePacket:
    def test_minimal_packet(self):
        packet = build_evidence_packet(
            post_id="test_001",
            signal_id="sig_001",
            story_id=None,
            topic="politics",
            family="politics",
            surface="homepage_story",
            market={
                "question": "Will Trump win?",
                "source": "Polymarket",
                "source_url": "https://polymarket.com/event/trump",
                "market_id": "mkt_1",
                "event_id": "evt_1",
                "slug": "trump-win",
            },
            movement={
                "window": "1h",
                "previous_probability": 45,
                "current_probability": 55,
                "delta_points": 10,
                "direction": "up",
                "trigger": "news",
                "volume": 100000,
                "liquidity": 500000,
            },
            context={
                "story_url": "https://oddsq.com/stories/trump-win",
                "homepage_headline": "Trump odds rose from 45% to 55%",
                "article_lede": "Market repriced...",
                "source_articles": [],
            },
        )
        assert packet["post_id"] == "test_001"
        assert packet["topic"] == "politics"
        assert packet["content_hash"] != ""
        assert "built_at" in packet

    def test_content_hash_is_deterministic(self):
        args = dict(
            post_id="test_001",
            signal_id="sig_001",
            story_id=None,
            topic="politics",
            family="politics",
            surface="homepage_story",
            market={"question": "Q", "source": "Polymarket", "source_url": "", "market_id": "m", "event_id": "e", "slug": ""},
            movement={"window": "1h", "previous_probability": 40, "current_probability": 50, "delta_points": 10, "direction": "up", "trigger": "", "volume": 1000, "liquidity": 5000},
            context={"story_url": "", "homepage_headline": "H", "article_lede": "", "source_articles": []},
        )
        p1 = build_evidence_packet(**args)
        p2 = build_evidence_packet(**args)
        assert p1["content_hash"] == p2["content_hash"]

    def test_content_hash_changes_with_data(self):
        base = dict(
            post_id="test_001",
            signal_id="sig_001",
            story_id=None,
            topic="politics",
            family="politics",
            surface="homepage_story",
            market={"question": "Q", "source": "Polymarket", "source_url": "", "market_id": "m", "event_id": "e", "slug": ""},
            movement={"window": "1h", "previous_probability": 40, "current_probability": 50, "delta_points": 10, "direction": "up", "trigger": "", "volume": 1000, "liquidity": 5000},
            context={"story_url": "", "homepage_headline": "H", "article_lede": "", "source_articles": []},
        )
        p1 = build_evidence_packet(**base)
        base["movement"]["delta_points"] = 15
        p2 = build_evidence_packet(**base)
        assert p1["content_hash"] != p2["content_hash"]


class TestBuildFromHomeCandidate:
    def test_valid_candidate(self):
        candidate = {
            "candidate_id": "lead:m1:1h",
            "market_id": "m1",
            "event_id": "e1",
            "headline": "Trump odds rose from 40% to 50%",
            "probability": 50,
            "previous_probability": 40,
            "delta_points": 10,
            "window": "1h",
            "volume_24h": 100000,
            "liquidity": 500000,
            "source_url": "https://polymarket.com/event/trump",
            "story_url": "https://oddsq.com/stories/trump-odds.html",
            "category": "politics",
            "topic_class": "politics",
            "source": "lead",
        }
        packet = build_from_home_candidate(candidate)
        assert packet is not None
        assert packet["market"]["question"] == "Trump odds rose from 40% to 50%"
        assert packet["movement"]["delta_points"] == 10
        assert packet["context"]["story_url"] == "https://oddsq.com/stories/trump-odds.html"

    def test_missing_market_id_returns_none(self):
        candidate = {
            "candidate_id": "lead::1h",
            "headline": "Something happened",
        }
        assert build_from_home_candidate(candidate) is None

    def test_missing_headline_returns_none(self):
        candidate = {
            "candidate_id": "lead:m1:1h",
            "market_id": "m1",
        }
        assert build_from_home_candidate(candidate) is None

    def test_topic_class_mapping(self):
        candidate = {
            "candidate_id": "lead:m1:1h",
            "market_id": "m1",
            "headline": "Bitcoin above $100K",
            "topic_class": "asset",
            "source": "lead",
        }
        packet = build_from_home_candidate(candidate)
        assert packet["topic"] == "asset"
        assert packet["family"] == "assets"
