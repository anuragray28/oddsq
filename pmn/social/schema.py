"""Schema helpers and constants for the social distribution pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


# ---------------------------------------------------------------------------
# State machine constants
# ---------------------------------------------------------------------------

STATUS_WEBSITE_QUALIFIED = "website_qualified"
STATUS_DRAFTED = "drafted"
STATUS_QA_PASSED = "qa_passed"
STATUS_QUEUED = "queued"
STATUS_SENT_TO_TELEGRAM = "sent_to_telegram"
STATUS_LOCAL_RECEIVED = "local_received"
STATUS_POSTED_X = "posted_x"
STATUS_POSTED_LINKEDIN = "posted_linkedin"
STATUS_COMPLETED = "completed"

STATUS_NEEDS_REPAIR = "needs_repair"
STATUS_DUPLICATE = "duplicate_or_superseded"
STATUS_TELEGRAM_FAILED = "telegram_failed"
STATUS_LOCAL_FAILED = "local_failed"
STATUS_X_FAILED = "x_failed"
STATUS_EXPIRED = "expired"

TERMINAL_STATUSES = {
    STATUS_COMPLETED,
    STATUS_DUPLICATE,
    STATUS_EXPIRED,
}

FAILURE_STATUSES = {
    STATUS_NEEDS_REPAIR,
    STATUS_TELEGRAM_FAILED,
    STATUS_LOCAL_FAILED,
    STATUS_X_FAILED,
}

# ---------------------------------------------------------------------------
# Tier constants
# ---------------------------------------------------------------------------

TIER_URGENT = "A"
TIER_NORMAL = "B"
TIER_REPAIR = "C"
TIER_DUPLICATE = "D"


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class SocialPost:
    """Represents a single social post in the ledger."""

    post_id: str
    signal_id: str
    story_id: str | None = None
    topic: str = ""
    platform_status_json: str = ""
    telegram_status: str = ""
    telegram_message_id: str = ""
    telegram_sent_at: str = ""
    telegram_text: str = ""
    scheduled_telegram_at: str = ""
    local_received_at: str = ""
    social_score: float = 0.0
    quality_score: float = 0.0
    priority_tier: str = TIER_NORMAL
    dedupe_key: str = ""
    content_hash: str = ""
    expires_at: str = ""
    evidence_json: str = ""
    qa_json: str = ""
    error_log: str = ""
    created_at: str = ""
    posted_at: str = ""
    x_url: str = ""

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "SocialPost":
        return cls(
            post_id=row.get("post_id", ""),
            signal_id=row.get("signal_id", ""),
            story_id=row.get("story_id"),
            topic=row.get("topic", ""),
            platform_status_json=row.get("platform_status_json", ""),
            telegram_status=row.get("telegram_status", ""),
            telegram_message_id=row.get("telegram_message_id", ""),
            telegram_sent_at=row.get("telegram_sent_at", ""),
            telegram_text=row.get("telegram_text", ""),
            scheduled_telegram_at=row.get("scheduled_telegram_at", ""),
            local_received_at=row.get("local_received_at", ""),
            social_score=row.get("social_score", 0.0) or 0.0,
            quality_score=row.get("quality_score", 0.0) or 0.0,
            priority_tier=row.get("priority_tier", TIER_NORMAL),
            dedupe_key=row.get("dedupe_key", ""),
            content_hash=row.get("content_hash", ""),
            expires_at=row.get("expires_at", ""),
            evidence_json=row.get("evidence_json", ""),
            qa_json=row.get("qa_json", ""),
            error_log=row.get("error_log", ""),
            created_at=row.get("created_at", ""),
            posted_at=row.get("posted_at", ""),
            x_url=row.get("x_url", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "post_id": self.post_id,
            "signal_id": self.signal_id,
            "story_id": self.story_id,
            "topic": self.topic,
            "platform_status_json": self.platform_status_json,
            "telegram_status": self.telegram_status,
            "telegram_message_id": self.telegram_message_id,
            "telegram_sent_at": self.telegram_sent_at,
            "telegram_text": self.telegram_text,
            "scheduled_telegram_at": self.scheduled_telegram_at,
            "local_received_at": self.local_received_at,
            "social_score": self.social_score,
            "quality_score": self.quality_score,
            "priority_tier": self.priority_tier,
            "dedupe_key": self.dedupe_key,
            "content_hash": self.content_hash,
            "expires_at": self.expires_at,
            "evidence_json": self.evidence_json,
            "qa_json": self.qa_json,
            "error_log": self.error_log,
            "created_at": self.created_at,
            "posted_at": self.posted_at,
            "x_url": self.x_url,
        }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
