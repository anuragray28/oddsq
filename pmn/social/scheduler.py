"""Scheduler: controls VPS-side timing and ordering of Telegram sends.

Hard rule: never send more than one Telegram post command every 5 minutes.
Priority decides ordering, not whether the article posts.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Any


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

class SocialScheduler:
    """Manages the social posting queue with a hard 5-minute gap."""

    def __init__(
        self,
        min_gap_seconds: int = 300,
        db_path: str | None = None,
    ) -> None:
        self.min_gap_seconds = min_gap_seconds
        self.db_path = db_path or os.environ.get("PMN_SOCIAL_DB_PATH", "pmn_social.db")

    def schedule_posts(self, posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Assign scheduled_send_at to each post, respecting priority and gap.

        Input: list of posts with 'social_priority_score' and 'post_id'.
        Output: same list with 'scheduled_send_at' filled.
        """
        if not posts:
            return []

        # Sort by priority descending (highest first)
        sorted_posts = sorted(
            posts,
            key=lambda p: (
                -_get_priority_score(p),
                p.get("created_at", "") or "",
            ),
        )

        # Find the last scheduled/send time so a new batch does not overlap
        # previously queued Telegram commands.
        last_scheduled = self._get_last_scheduled_time()
        now = datetime.now(timezone.utc)
        cursor = max(last_scheduled + timedelta(seconds=self.min_gap_seconds), now)

        for post in sorted_posts:
            post["scheduled_send_at"] = cursor.isoformat().replace("+00:00", "Z")
            cursor += timedelta(seconds=self.min_gap_seconds)

        return sorted_posts

    def get_due_posts(self, posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return posts whose scheduled_send_at has passed and status is 'queued'."""
        now = datetime.now(timezone.utc)
        due = []
        for post in posts:
            status = post.get("status", "")
            scheduled = post.get("scheduled_send_at")
            if status != "queued" or not scheduled:
                continue
            dt = _parse_iso(scheduled)
            if dt and dt <= now:
                due.append(post)
        return due

    def _get_last_scheduled_time(self) -> datetime:
        """Get the most recent scheduled send time from the queue."""
        if not self.db_path or not os.path.exists(self.db_path):
            return datetime.now(timezone.utc) - timedelta(seconds=self.min_gap_seconds)

        try:
            conn = sqlite3.connect(self.db_path)
            row = conn.execute(
                """
                SELECT MAX(COALESCE(scheduled_telegram_at, telegram_sent_at))
                FROM social_posts
                WHERE COALESCE(scheduled_telegram_at, telegram_sent_at) IS NOT NULL
                  AND COALESCE(scheduled_telegram_at, telegram_sent_at) != ''
                """
            ).fetchone()
        except sqlite3.Error:
            return datetime.now(timezone.utc) - timedelta(seconds=self.min_gap_seconds)
        finally:
            try:
                conn.close()
            except Exception:
                pass

        dt = _parse_iso(row[0]) if row and row[0] else None
        return dt or (datetime.now(timezone.utc) - timedelta(seconds=self.min_gap_seconds))


# ---------------------------------------------------------------------------
# Priority scoring
# ---------------------------------------------------------------------------

def compute_social_priority_score(evidence: dict[str, Any]) -> float:
    """Compute a social priority score (0-100) from an evidence packet.

    Weights:
      30% urgency/freshness
      25% move size
      20% volume/liquidity intensity
      15% topic importance
      10% readability
      - duplicate penalty (applied externally)
    """
    mov = evidence.get("movement", {})
    topic = evidence.get("topic", "")
    window = mov.get("window", "")

    # Urgency/freshness (30%): shorter windows = higher urgency
    urgency = _urgency_score(window)

    # Move size (25%): larger deltas = higher score
    delta = mov.get("delta_points")
    move_size = _move_size_score(delta)

    # Volume/liquidity intensity (20%)
    vol = mov.get("volume")
    liq = mov.get("liquidity")
    intensity = _intensity_score(vol, liq)

    # Topic importance (15%)
    topic_score = _topic_importance_score(topic)

    # Readability (10%): headline length and clarity
    headline = evidence.get("context", {}).get("homepage_headline", "")
    readability = _readability_score(headline)

    score = (
        urgency * 0.30 +
        move_size * 0.25 +
        intensity * 0.20 +
        topic_score * 0.15 +
        readability * 0.10
    )
    return round(score, 2)


def _urgency_score(window: str) -> float:
    mapping = {
        "1h": 100.0,
        "6h": 85.0,
        "24h": 60.0,
        "7d": 30.0,
        "30d": 15.0,
    }
    return mapping.get(str(window).lower(), 50.0)


def _move_size_score(delta: Any) -> float:
    if delta is None:
        return 0.0
    try:
        d = abs(float(delta))
    except (TypeError, ValueError):
        return 0.0
    if d >= 50:
        return 100.0
    if d >= 25:
        return 90.0
    if d >= 15:
        return 75.0
    if d >= 10:
        return 60.0
    if d >= 5:
        return 40.0
    return 20.0


def _intensity_score(volume: Any, liquidity: Any) -> float:
    vol_score = 0.0
    liq_score = 0.0

    if volume is not None:
        try:
            v = float(volume)
            if v >= 5_000_000:
                vol_score = 100.0
            elif v >= 1_000_000:
                vol_score = 85.0
            elif v >= 500_000:
                vol_score = 70.0
            elif v >= 100_000:
                vol_score = 50.0
            elif v >= 50_000:
                vol_score = 30.0
            else:
                vol_score = 15.0
        except (TypeError, ValueError):
            pass

    if liquidity is not None:
        try:
            l = float(liquidity)
            if l >= 10_000_000:
                liq_score = 100.0
            elif l >= 5_000_000:
                liq_score = 85.0
            elif l >= 1_000_000:
                liq_score = 70.0
            elif l >= 500_000:
                liq_score = 50.0
            else:
                liq_score = 25.0
        except (TypeError, ValueError):
            pass

    return max(vol_score, liq_score)


def _topic_importance_score(topic: str) -> float:
    mapping = {
        "geo": 100.0,
        "politics": 95.0,
        "macro": 90.0,
        "asset": 80.0,
        "tech": 70.0,
        "sports": 40.0,
        "business": 60.0,
        "entertainment": 20.0,
        "culture": 15.0,
        "low_value": 10.0,
        "other": 50.0,
    }
    return mapping.get(str(topic).lower(), 50.0)


def _readability_score(headline: str) -> float:
    h = str(headline)
    if not h:
        return 0.0
    length = len(h)
    if 40 <= length <= 120:
        return 100.0
    if 20 <= length < 40:
        return 80.0
    if 120 < length <= 180:
        return 70.0
    if length < 20:
        return 40.0
    return 50.0


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_priority_score(post: dict[str, Any]) -> float:
    """Extract priority score from a post dict, defaulting to 0."""
    score = post.get("social_priority_score")
    if score is not None:
        try:
            return float(score)
        except (TypeError, ValueError):
            pass
    return 0.0


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None
