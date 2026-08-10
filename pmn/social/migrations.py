"""Database migrations for the extended social_posts ledger.

Idempotent migration helper that checks existing columns before adding.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


# SQL to extend the existing social_posts table with Telegram and tracking fields.
_SOCIAL_POSTS_MIGRATION = """
-- Core Telegram fields
ALTER TABLE social_posts ADD COLUMN topic TEXT;
ALTER TABLE social_posts ADD COLUMN platform_status_json TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_status TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_message_id TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_sent_at TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_text TEXT;
ALTER TABLE social_posts ADD COLUMN scheduled_telegram_at TEXT;
ALTER TABLE social_posts ADD COLUMN local_received_at TEXT;
ALTER TABLE social_posts ADD COLUMN social_score REAL;
ALTER TABLE social_posts ADD COLUMN quality_score REAL;
ALTER TABLE social_posts ADD COLUMN priority_tier TEXT;
ALTER TABLE social_posts ADD COLUMN dedupe_key TEXT;
ALTER TABLE social_posts ADD COLUMN content_hash TEXT;
ALTER TABLE social_posts ADD COLUMN expires_at TEXT;
ALTER TABLE social_posts ADD COLUMN evidence_json TEXT;
ALTER TABLE social_posts ADD COLUMN qa_json TEXT;
ALTER TABLE social_posts ADD COLUMN error_log TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_attempt_count INTEGER DEFAULT 0;
ALTER TABLE social_posts ADD COLUMN telegram_last_attempt_at TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_next_retry_at TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_market_key TEXT;
ALTER TABLE social_posts ADD COLUMN telegram_event_outcome_key TEXT;
"""

_INDEX_MIGRATION = """
CREATE INDEX IF NOT EXISTS idx_social_dedupe_key ON social_posts(dedupe_key);
CREATE INDEX IF NOT EXISTS idx_social_telegram_status ON social_posts(telegram_status);
CREATE INDEX IF NOT EXISTS idx_social_scheduled_telegram ON social_posts(scheduled_telegram_at);
CREATE INDEX IF NOT EXISTS idx_social_quality ON social_posts(quality_score);
CREATE INDEX IF NOT EXISTS idx_social_telegram_retry ON social_posts(telegram_status, telegram_next_retry_at);
CREATE INDEX IF NOT EXISTS idx_social_story_id ON social_posts(story_id);
CREATE INDEX IF NOT EXISTS idx_social_telegram_history ON social_posts(telegram_status, telegram_sent_at, created_at);
CREATE INDEX IF NOT EXISTS idx_social_telegram_market_activity ON social_posts(telegram_market_key, telegram_status, telegram_sent_at);
CREATE INDEX IF NOT EXISTS idx_social_telegram_event_outcome_activity ON social_posts(telegram_event_outcome_key, telegram_status, telegram_sent_at);
"""

# State machine status values for reference
VALID_STATUSES = {
    "website_qualified",
    "drafted",
    "qa_passed",
    "queued",
    "sent_to_telegram",
    "local_received",
    "posted_x",
    "posted_linkedin",
    "completed",
    "needs_repair",
    "duplicate_or_superseded",
    "telegram_sending",
    "telegram_delivery_unknown",
    "telegram_failed",
    "local_failed",
    "x_failed",
    "expired",
}

VALID_TIERS = {"A", "B", "C", "D"}


def run_migrations(db_path: str) -> list[str]:
    """Run idempotent migrations on the social database.

    Returns list of actions taken (for logging).
    """
    actions: list[str] = []
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    try:
        # 1. Ensure base social_posts table exists (minimal schema)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS social_posts (
                post_id TEXT PRIMARY KEY,
                signal_id TEXT,
                story_id TEXT,
                cluster_key TEXT,
                x_text TEXT,
                image_prompt TEXT,
                image_path TEXT,
                approval_status TEXT DEFAULT 'pending',
                created_at TEXT,
                posted_at TEXT,
                x_url TEXT,
                post_json TEXT
            )
        """)
        actions.append("ensured base social_posts table exists")

        # 2. Add missing columns idempotently
        existing = _get_existing_columns(conn, "social_posts")
        for line in _SOCIAL_POSTS_MIGRATION.strip().split("\n"):
            line = line.strip()
            if not line or line.startswith("--"):
                continue
            col_name = _extract_column_name(line)
            if col_name and col_name not in existing:
                try:
                    conn.execute(line)
                    actions.append(f"added column {col_name}")
                except sqlite3.OperationalError as exc:
                    # Column might already exist with different casing
                    if "duplicate column name" in str(exc).lower():
                        actions.append(f"column {col_name} already exists")
                    else:
                        raise

        # 3. Create indexes
        conn.executescript(_INDEX_MIGRATION)
        actions.append("ensured indexes exist")

        conn.commit()
    finally:
        conn.close()

    return actions


def _get_existing_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    """Return set of existing column names for a table."""
    cursor = conn.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in cursor.fetchall()}


def _extract_column_name(alter_stmt: str) -> str | None:
    """Extract column name from an ALTER TABLE ADD COLUMN statement."""
    # Format: ALTER TABLE table_name ADD COLUMN column_name TYPE;
    parts = alter_stmt.replace(";", "").split()
    if len(parts) >= 6 and parts[0].upper() == "ALTER" and parts[3].upper() == "ADD":
        # ALTER TABLE social_posts ADD COLUMN topic TEXT
        return parts[5]
    return None


def reset_social_posts(db_path: str) -> None:
    """Drop and recreate the social_posts table. USE WITH CAUTION."""
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DROP TABLE IF EXISTS social_posts")
        conn.commit()
    finally:
        conn.close()
    run_migrations(db_path)
