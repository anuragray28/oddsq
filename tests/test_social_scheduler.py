"""Tests for pmn.social.scheduler — priority scoring and queue timing."""

import pytest

from pmn.social.scheduler import (
    SocialScheduler,
    compute_social_priority_score,
    _urgency_score,
    _move_size_score,
    _intensity_score,
    _topic_importance_score,
    _readability_score,
)


class TestComputeSocialPriorityScore:
    def test_politics_1h_large_move(self):
        evidence = {
            "topic": "politics",
            "context": {"homepage_headline": "Trump odds surged"},
            "movement": {
                "window": "1h",
                "delta_points": 30,
                "volume": 1_000_000,
                "liquidity": 500_000,
            },
        }
        score = compute_social_priority_score(evidence)
        assert score > 70  # high urgency + large move + good volume

    def test_asset_30d_small_move(self):
        evidence = {
            "topic": "asset",
            "context": {"homepage_headline": "Bitcoin drifted"},
            "movement": {
                "window": "30d",
                "delta_points": 3,
                "volume": 10_000,
                "liquidity": 50_000,
            },
        }
        score = compute_social_priority_score(evidence)
        assert score < 40  # low urgency, small move

    def test_geo_breaking(self):
        evidence = {
            "topic": "geo",
            "context": {"homepage_headline": "Iran deal odds jumped"},
            "movement": {
                "window": "1h",
                "delta_points": 25,
                "volume": 500_000,
                "liquidity": 2_000_000,
            },
        }
        score = compute_social_priority_score(evidence)
        assert score > 80


class TestUrgencyScore:
    def test_1h_is_highest(self):
        assert _urgency_score("1h") == 100.0

    def test_30d_is_lowest(self):
        assert _urgency_score("30d") == 15.0

    def test_unknown_window(self):
        assert _urgency_score("unknown") == 50.0


class TestMoveSizeScore:
    def test_50_plus_is_max(self):
        assert _move_size_score(50) == 100.0
        assert _move_size_score(100) == 100.0

    def test_10_is_moderate(self):
        assert _move_size_score(10) == 60.0

    def test_none_is_zero(self):
        assert _move_size_score(None) == 0.0


class TestIntensityScore:
    def test_high_volume(self):
        assert _intensity_score(1_000_000, 0) == 85.0

    def test_high_liquidity(self):
        assert _intensity_score(0, 10_000_000) == 100.0

    def test_both_present_takes_max(self):
        assert _intensity_score(1_000_000, 10_000_000) == 100.0


class TestTopicImportanceScore:
    def test_geo_is_highest(self):
        assert _topic_importance_score("geo") == 100.0

    def test_entertainment_is_lowest(self):
        assert _topic_importance_score("entertainment") == 20.0


class TestReadabilityScore:
    def test_ideal_length(self):
        assert _readability_score("This is a headline of ideal length for social") == 100.0

    def test_too_short(self):
        assert _readability_score("Hi") < 50.0

    def test_too_long(self):
        assert _readability_score("A" * 200) < 60.0


class TestSocialScheduler:
    def test_schedule_respects_gap(self):
        scheduler = SocialScheduler(min_gap_seconds=300)
        posts = [
            {"post_id": "p1", "social_priority_score": 80, "created_at": "2026-07-08T12:00:00Z", "status": "queued"},
            {"post_id": "p2", "social_priority_score": 60, "created_at": "2026-07-08T12:00:00Z", "status": "queued"},
        ]
        scheduled = scheduler.schedule_posts(posts)
        assert len(scheduled) == 2
        # Both should have scheduled_send_at
        assert scheduled[0]["scheduled_send_at"] is not None
        assert scheduled[1]["scheduled_send_at"] is not None

    def test_schedule_sorts_by_priority(self):
        scheduler = SocialScheduler(min_gap_seconds=300)
        posts = [
            {"post_id": "p_low", "social_priority_score": 20, "created_at": "2026-07-08T12:00:00Z", "status": "queued"},
            {"post_id": "p_high", "social_priority_score": 90, "created_at": "2026-07-08T12:00:00Z", "status": "queued"},
        ]
        scheduled = scheduler.schedule_posts(posts)
        assert scheduled[0]["post_id"] == "p_high"
        assert scheduled[1]["post_id"] == "p_low"

    def test_get_due_posts(self):
        scheduler = SocialScheduler(min_gap_seconds=300)
        now = "2026-07-08T12:00:00Z"
        past = "2026-07-08T10:00:00Z"
        posts = [
            {"post_id": "p1", "status": "queued", "scheduled_send_at": past},
            {"post_id": "p2", "status": "queued", "scheduled_send_at": now},
            {"post_id": "p3", "status": "sent_to_telegram", "scheduled_send_at": past},
        ]
        due = scheduler.get_due_posts(posts)
        ids = {p["post_id"] for p in due}
        assert "p1" in ids
        assert "p2" in ids
        assert "p3" not in ids

    def test_empty_posts(self):
        scheduler = SocialScheduler(min_gap_seconds=300)
        assert scheduler.schedule_posts([]) == []
        assert scheduler.get_due_posts([]) == []
