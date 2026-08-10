"""Tests for the active PMN website-story -> Telegram social pipeline."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pmn.social.migrations import run_migrations
from pmn.social.pipeline import (
    build_evidence_from_story,
    queue_website_stories_for_telegram,
    replay_failed_telegram_post,
    run_social_telegram_cycle,
    send_due_telegram_posts,
)


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE stories (
            story_id TEXT PRIMARY KEY,
            signal_id TEXT,
            market_id TEXT NOT NULL,
            slug TEXT,
            headline TEXT,
            subtitle TEXT,
            body TEXT,
            story_url TEXT,
            source_url TEXT,
            published_at TEXT,
            first_published_at TEXT,
            last_refreshed_at TEXT,
            last_requalified_at TEXT,
            last_rewritten_at TEXT,
            expires_at TEXT,
            next_review_at TEXT,
            status TEXT DEFAULT 'draft',
            story_json TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE markets (
            market_id TEXT PRIMARY KEY,
            question TEXT,
            source TEXT,
            url TEXT,
            slug TEXT,
            event_id TEXT,
            event_slug TEXT,
            category TEXT
        )
        """
    )
    conn.commit()
    run_migrations(str(db_path))
    return conn


def _insert_story(
    conn: sqlite3.Connection,
    *,
    story_id: str,
    headline: str,
    status: str = "published_developing",
    delta: float = 16,
    volume: float = 75_000,
    liquidity: float = 25_000,
    source_url: str | None = None,
    market_id: str | None = None,
    question: str = "Will the test outcome happen?",
    event_id: str | None = None,
    previous_probability: float = 30,
    current_probability: float = 42,
    window: str = "1h",
) -> None:
    market_id = market_id or f"polymarket:{story_id}"
    event_id = event_id or f"event_{story_id}"
    source_url = source_url or f"https://polymarket.com/event/{story_id}"
    story_json = {
        "story_id": story_id,
        "signal_id": f"sig_{story_id}",
        "market_id": market_id,
        "headline": headline,
        "subtitle": "Odds moved in the website-qualified story.",
        "question": question,
        "source_url": source_url,
        "window": window,
        "probability": current_probability,
        "previous_probability": previous_probability,
        "delta_points": delta,
        "volume_24h": volume,
        "liquidity": liquidity,
        "category": "World",
    }
    conn.execute(
        """
        INSERT INTO stories (
            story_id, signal_id, market_id, slug, headline, subtitle, body,
            story_url, source_url, published_at, first_published_at, status, story_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            story_id,
            f"sig_{story_id}",
            market_id,
            story_id,
            headline,
            "Odds moved in the website-qualified story.",
            "Body",
            f"stories/{story_id}.html",
            source_url,
            "2026-07-02T12:00:00Z",
            "2026-07-02T12:00:00Z",
            status,
            json.dumps(story_json),
        ),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO markets (market_id, question, source, url, slug, event_id, event_slug, category)
        VALUES (?, ?, 'Polymarket', ?, ?, ?, ?, 'World')
        """,
        (
            market_id,
            question,
            source_url,
            story_id,
            event_id,
            "test-event",
        ),
    )
    conn.commit()


class FakeBridge:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_post(self, post_id: str, text: str) -> dict[str, object]:
        self.sent.append((post_id, text))
        return {"ok": True, "telegram_message_id": f"msg_{len(self.sent)}", "error": None}


def test_build_evidence_uses_website_headline_as_base(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_a", headline="OpenAI IPO odds jump from 30% to 42% over 1h")

    row = conn.execute("SELECT st.*, m.event_id, m.event_slug FROM stories st LEFT JOIN markets m ON m.market_id = st.market_id").fetchone()
    packet = build_evidence_from_story(dict(row))

    assert packet["context"]["homepage_headline"] == "OpenAI IPO odds jump from 30% to 42% over 1h"
    assert packet["movement"]["delta_points"] == 16
    assert packet["market"]["source"] == "Polymarket"


def test_queue_website_stories_only_queues_verified_fifteen_point_moves(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_low", headline="Obscure market odds move from 30% to 42% over 1h", delta=14, volume=10)
    _insert_story(conn, story_id="story_b", headline="France World Cup odds move from 30% to 42% over 1h")
    _insert_story(conn, story_id="draft_story", headline="Draft should not queue", status="draft")

    result = queue_website_stories_for_telegram(conn)

    assert result["website_qualified_stories"] == 2
    assert result["queued"] == 1
    assert result["below_broadcast_threshold"] == 1
    rows = conn.execute("SELECT story_id, telegram_text, telegram_status FROM social_posts ORDER BY story_id").fetchall()
    assert [r["story_id"] for r in rows] == ["story_b"]
    assert all(r["telegram_text"].splitlines()[0] == "1H Polymarket:" for r in rows)
    assert all("http" not in r["telegram_text"] for r in rows)
    assert all(len(r["telegram_text"].splitlines()) == 2 for r in rows)
    assert all(r["telegram_status"] == "queued" for r in rows)


def test_telegram_headline_only_package_does_not_require_retired_story_url(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_headline_only", headline="OpenAI IPO odds move from 30% to 42% over 1h")
    conn.execute("UPDATE stories SET story_url = '' WHERE story_id = ?", ("story_headline_only",))
    conn.commit()

    result = queue_website_stories_for_telegram(conn)

    assert result["queued"] == 1
    assert result["needs_repair"] == 0
    row = conn.execute(
        "SELECT telegram_status, telegram_text, error_log FROM social_posts WHERE story_id = ?",
        ("story_headline_only",),
    ).fetchone()
    assert row["telegram_status"] == "queued"
    assert row["telegram_text"].splitlines()[0] == "1H Polymarket:"
    assert "story URL" not in (row["error_log"] or "")


def test_queue_website_stories_suppresses_exact_duplicate_on_second_cycle(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_a", headline="OpenAI IPO odds jump from 30% to 42% over 1h")

    first = queue_website_stories_for_telegram(conn)
    second = queue_website_stories_for_telegram(conn)

    assert first["queued"] == 1
    assert second["duplicates"] == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts").fetchone()[0] == 1


def test_queue_suppresses_story_id_churn_for_the_same_market(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    market_id = "polymarket:stable-market"
    _insert_story(
        conn,
        story_id="story_window_1h",
        headline="Stable market moves in the one-hour window",
        market_id=market_id,
    )
    first = queue_website_stories_for_telegram(conn)
    conn.execute("UPDATE social_posts SET telegram_status='sent_to_telegram'")
    conn.execute("DELETE FROM stories")
    _insert_story(
        conn,
        story_id="story_window_24h",
        headline="Stable market moves in the daily window",
        market_id=market_id,
    )

    second = queue_website_stories_for_telegram(conn)

    assert first["queued"] == 1
    assert second["queued"] == 0
    assert second["duplicates"] == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts").fetchone()[0] == 1


def test_market_cooldown_blocks_changed_window_and_probability_pair(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    now = datetime.now(timezone.utc)
    market_id = "polymarket:stable-market"
    _insert_story(
        conn,
        story_id="story_first",
        headline="Stable market moves over one hour",
        market_id=market_id,
    )
    queue_website_stories_for_telegram(conn, now=now)
    conn.execute(
        "UPDATE social_posts SET telegram_status='sent_to_telegram', telegram_sent_at=?",
        ((now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),),
    )
    conn.execute("DELETE FROM stories")
    _insert_story(
        conn,
        story_id="story_second",
        headline="Stable market moves over twenty-four hours",
        market_id=market_id,
        previous_probability=25,
        current_probability=47,
        window="24h",
    )

    result = queue_website_stories_for_telegram(conn, now=now)

    assert result["queued"] == 0
    assert result["cooldown_suppressed"] == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts").fetchone()[0] == 1


def test_event_cooldown_blocks_same_outcome_id_churn_but_allows_sibling_outcome(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    now = datetime.now(timezone.utc)
    event_id = "election-2028"
    source_url = "https://polymarket.com/event/election-2028"
    question = "Will Candidate A win the 2028 election?"
    _insert_story(
        conn,
        story_id="candidate_a_first",
        headline="Candidate A gains ground",
        market_id="polymarket:candidate-a-v1",
        question=question,
        event_id=event_id,
        source_url=source_url,
    )
    queue_website_stories_for_telegram(conn, now=now)
    conn.execute(
        "UPDATE social_posts SET telegram_status='sent_to_telegram', telegram_sent_at=?",
        ((now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),),
    )
    conn.execute("DELETE FROM stories")
    _insert_story(
        conn,
        story_id="candidate_a_rekeyed",
        headline="Candidate A makes another move",
        market_id="polymarket:candidate-a-v2",
        question=question,
        event_id=event_id,
        source_url=source_url,
        previous_probability=20,
        current_probability=45,
    )
    blocked = queue_website_stories_for_telegram(conn, now=now)
    assert blocked["cooldown_suppressed"] == 1

    conn.execute("DELETE FROM stories")
    _insert_story(
        conn,
        story_id="candidate_b",
        headline="Candidate B loses ground",
        market_id="polymarket:candidate-b",
        question="Will Candidate B win the 2028 election?",
        event_id=event_id,
        source_url=source_url,
        previous_probability=60,
        current_probability=40,
    )
    sibling = queue_website_stories_for_telegram(conn, now=now)

    assert sibling["queued"] == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts").fetchone()[0] == 2


def test_market_cooldown_expires_for_a_material_new_update(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    now = datetime.now(timezone.utc)
    market_id = "polymarket:durable-market"
    _insert_story(
        conn,
        story_id="durable_first",
        headline="Durable market first move",
        market_id=market_id,
    )
    queue_website_stories_for_telegram(conn, now=now)
    conn.execute(
        "UPDATE social_posts SET telegram_status='sent_to_telegram', telegram_sent_at=?",
        ((now - timedelta(hours=25)).isoformat().replace("+00:00", "Z"),),
    )
    conn.execute("DELETE FROM stories")
    _insert_story(
        conn,
        story_id="durable_second",
        headline="Durable market makes a materially different move",
        market_id=market_id,
        previous_probability=10,
        current_probability=55,
        window="24h",
    )

    result = queue_website_stories_for_telegram(conn, now=now)

    assert result["queued"] == 1
    assert result["cooldown_suppressed"] == 0


def test_old_sent_evidence_is_outside_the_bounded_dedupe_scan(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    now = datetime.now(timezone.utc)
    market_id = "polymarket:old-history"
    _insert_story(
        conn,
        story_id="old_history_first",
        headline="Old history market move",
        market_id=market_id,
    )
    queue_website_stories_for_telegram(conn, now=now)
    conn.execute(
        "UPDATE social_posts SET telegram_status='sent_to_telegram', telegram_sent_at=?",
        ((now - timedelta(days=8)).isoformat().replace("+00:00", "Z"),),
    )
    conn.execute("DELETE FROM stories")
    _insert_story(
        conn,
        story_id="old_history_second",
        headline="Old history market returns after eight days",
        market_id=market_id,
    )

    result = queue_website_stories_for_telegram(conn, now=now)

    assert result["queued"] == 1
    assert result["cooldown_suppressed"] == 0


def test_social_migration_adds_cooldown_columns_and_indexes(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    run_migrations(str(db_path))
    columns = {row[1] for row in conn.execute("PRAGMA table_info(social_posts)")}
    indexes = {row[1] for row in conn.execute("PRAGMA index_list(social_posts)")}

    assert {"telegram_market_key", "telegram_event_outcome_key"}.issubset(columns)
    assert {
        "idx_social_story_id",
        "idx_social_telegram_history",
        "idx_social_telegram_market_activity",
        "idx_social_telegram_event_outcome_activity",
    }.issubset(indexes)


def test_queue_withholds_legacy_subthreshold_posts_before_they_can_send(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_low", headline="Low move", delta=14)
    conn.execute(
        """
        INSERT INTO social_posts (post_id, story_id, signal_id, telegram_status, evidence_json)
        VALUES (?, ?, ?, 'queued', ?)
        """,
        (
            "telegram_story_low",
            "story_low",
            "sig_story_low",
            json.dumps({"movement": {"delta_points": 14}}),
        ),
    )
    conn.commit()

    result = queue_website_stories_for_telegram(conn)

    assert result["withheld_below_broadcast_threshold"] == 1
    status = conn.execute(
        "SELECT telegram_status FROM social_posts WHERE post_id = 'telegram_story_low'"
    ).fetchone()[0]
    assert status == "withheld_below_broadcast_threshold"


def test_window_identity_repair_does_not_requeue_already_sent_story(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    old_story_id = "story_2026-07-27_polymarket-harry-kane_7d"
    new_story_id = "story_2026-07-27_polymarket-harry-kane_30d"
    _insert_story(conn, story_id=old_story_id, headline="Harry Kane leads the Ballon d'Or market")
    queue_website_stories_for_telegram(conn)
    conn.execute(
        "UPDATE social_posts SET telegram_status='sent_to_telegram' WHERE story_id=?",
        (old_story_id,),
    )
    conn.execute("DELETE FROM stories WHERE story_id=?", (old_story_id,))
    _insert_story(conn, story_id=new_story_id, headline="Harry Kane leads the Ballon d'Or market")
    story_json = json.loads(
        conn.execute("SELECT story_json FROM stories WHERE story_id=?", (new_story_id,)).fetchone()[0]
    )
    story_json["identity_repaired_from"] = old_story_id
    conn.execute(
        "UPDATE stories SET story_json=? WHERE story_id=?",
        (json.dumps(story_json), new_story_id),
    )
    conn.commit()

    result = queue_website_stories_for_telegram(conn)

    assert result["queued"] == 0
    assert result["duplicates"] == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts").fetchone()[0] == 1


def test_current_edition_identity_alias_suppresses_replay(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    old_story_id = "story_2026-07-27_polymarket-harry-kane_7d"
    new_story_id = "story_2026-07-27_polymarket-harry-kane_30d"
    headline = "Harry Kane leads the Ballon d'Or market"
    _insert_story(conn, story_id=old_story_id, headline=headline)
    queue_website_stories_for_telegram(conn)
    conn.execute(
        "UPDATE social_posts SET telegram_status='sent_to_telegram' WHERE story_id=?",
        (old_story_id,),
    )
    conn.commit()

    home_path = tmp_path / "home.json"
    card = {
        "signalId": "sig_harry_kane_30d",
        "storyId": new_story_id,
        "identityRepairedFrom": old_story_id,
        "marketId": "polymarket:will-harry-kane-win-the-2026-ballon-dor",
        "headline": headline,
        "question": "Will Harry Kane win the 2026 Ballon d'Or?",
        "sourceUrl": "https://polymarket.com/event/2026-ballon-dor",
        "window": "30d",
        "probability": 42,
        "previousProbability": 30,
        "deltaPoints": 12,
        "volumeRaw": 75_000,
        "liquidityRaw": 25_000,
        "category": "Sports",
    }
    home_path.write_text(json.dumps({
        "lead": card,
        "signals": [card],
        "windowSections": {"30d": [card]},
    }), encoding="utf-8")

    result = queue_website_stories_for_telegram(conn, config={
        "social_require_current_edition": True,
        "social_current_edition_path": str(home_path),
    })

    assert result["website_qualified_stories"] == 1
    assert result["queued"] == 0
    assert result["duplicates"] == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts").fetchone()[0] == 1


def test_strict_current_edition_supersedes_old_queue_and_sends_only_current_story(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_old", headline="Old website story")
    _insert_story(conn, story_id="story_current", headline="Current website story")
    queue_website_stories_for_telegram(conn)

    home_path = tmp_path / "home.json"
    home_path.write_text(json.dumps({
        "lead": {"signalId": "sig_story_current"},
        "signals": [{"signalId": "sig_story_current"}],
        "windowSections": {"1h": [{"signalId": "sig_story_current"}]},
    }), encoding="utf-8")
    config = {
        "social_require_current_edition": True,
        "social_current_edition_path": str(home_path),
        "social_min_gap_seconds": 300,
    }

    result = queue_website_stories_for_telegram(conn, config=config)
    assert result["superseded"] == 1
    rows = conn.execute(
        "SELECT story_id, telegram_status FROM social_posts ORDER BY story_id"
    ).fetchall()
    assert [(row["story_id"], row["telegram_status"]) for row in rows] == [
        ("story_current", "queued"),
        ("story_old", "superseded_by_current_edition"),
    ]

    run_social_telegram_cycle(conn, config={**config, "social_telegram_live": False})
    conn.execute(
        "UPDATE social_posts SET scheduled_telegram_at = '2026-07-02T10:00:00Z' WHERE telegram_status = 'queued'"
    )
    conn.commit()
    bridge = FakeBridge()
    sent = send_due_telegram_posts(
        conn,
        config=config,
        bridge=bridge,
        now=datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc),
        min_gap_seconds=300,
    )
    assert sent["sent"] == 1
    assert bridge.sent[0][1].splitlines()[0] == "1H Polymarket:"


def test_run_cycle_schedules_with_hard_five_minute_spacing(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_a", headline="OpenAI IPO odds jump from 30% to 42% over 1h")
    _insert_story(conn, story_id="story_b", headline="France World Cup odds move from 30% to 42% over 1h")

    result = run_social_telegram_cycle(conn, config={"social_min_gap_seconds": 300, "social_telegram_live": False})

    assert result["queued"] == 2
    assert result["scheduled"] == 2
    rows = conn.execute("SELECT scheduled_telegram_at FROM social_posts ORDER BY scheduled_telegram_at").fetchall()
    t0 = datetime.fromisoformat(rows[0][0].replace("Z", "+00:00"))
    t1 = datetime.fromisoformat(rows[1][0].replace("Z", "+00:00"))
    assert (t1 - t0).total_seconds() >= 300


def test_send_due_telegram_posts_sends_at_most_one_due_post_per_call(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_a", headline="OpenAI IPO odds jump from 30% to 42% over 1h")
    _insert_story(conn, story_id="story_b", headline="France World Cup odds move from 30% to 42% over 1h")
    queue_website_stories_for_telegram(conn)
    conn.execute("UPDATE social_posts SET scheduled_telegram_at = '2026-07-02T10:00:00Z', telegram_status = 'queued'")
    conn.commit()

    bridge = FakeBridge()
    result = send_due_telegram_posts(conn, bridge=bridge, now=datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc), min_gap_seconds=300)

    assert result["sent"] == 1
    assert len(bridge.sent) == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts WHERE telegram_status = 'sent_to_telegram'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM social_posts WHERE telegram_status = 'queued'").fetchone()[0] == 1


def test_send_due_dry_run_is_pure_and_previews_only_current_edition(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_old", headline="Old website story")
    _insert_story(conn, story_id="story_current", headline="Current website story")
    queue_website_stories_for_telegram(conn)
    conn.execute(
        "UPDATE social_posts SET scheduled_telegram_at = '2026-07-02T10:00:00Z', telegram_status = 'queued'"
    )
    conn.commit()
    home_path = tmp_path / "home.json"
    home_path.write_text(json.dumps({
        "lead": {"signalId": "sig_story_current"},
        "signals": [{"signalId": "sig_story_current"}],
    }), encoding="utf-8")
    config = {
        "social_require_current_edition": True,
        "social_current_edition_path": str(home_path),
    }
    before = [tuple(row) for row in conn.execute(
        "SELECT post_id, telegram_status, telegram_message_id, telegram_sent_at FROM social_posts ORDER BY post_id"
    )]

    result = send_due_telegram_posts(
        conn,
        config=config,
        now=datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc),
        min_gap_seconds=0,
        dry_run=True,
    )

    after = [tuple(row) for row in conn.execute(
        "SELECT post_id, telegram_status, telegram_message_id, telegram_sent_at FROM social_posts ORDER BY post_id"
    )]
    assert result["dry_run"] is True
    assert result["sent"] == 0
    assert result["would_supersede"] == 1
    assert result["post_id"] == "telegram_story_current"
    assert result["telegram_text"].splitlines()[0] == "1H Polymarket:"
    assert after == before


def test_overlong_approved_headline_does_not_bloat_deterministic_telegram_copy(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    long_headline = "OpenAI IPO odds jump from 30% to 42% over 1h " + ("very long detail " * 25)
    _insert_story(conn, story_id="story_long", headline=long_headline)

    result = queue_website_stories_for_telegram(conn)

    assert result["queued"] == 1
    assert result["needs_repair"] == 0
    row = conn.execute("SELECT telegram_text, qa_json, telegram_status FROM social_posts WHERE story_id = 'story_long'").fetchone()
    assert len(row["telegram_text"]) <= 280
    assert row["telegram_status"] == "queued"
    assert row["telegram_text"].splitlines()[0] == "1H Polymarket:"


def test_telegram_uses_shared_editorial_filter_with_reason_telemetry(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(
        conn,
        story_id="story_bitcoin_target",
        headline="Bitcoin price target gains support",
        question="Will Bitcoin trade above $120,000 on August 31?",
    )
    _insert_story(
        conn,
        story_id="story_solana_etf",
        headline="Solana ETF approval gains support",
        question="Will the SEC approve a Solana ETF in 2026?",
    )

    result = queue_website_stories_for_telegram(conn)

    assert result["queued"] == 1
    assert result["editorial_filtered"] == 1
    assert result["editorial_filter_reasons"] == {"direct_asset_price_market": 1}
    rows = conn.execute("SELECT story_id FROM social_posts ORDER BY story_id").fetchall()
    assert [row["story_id"] for row in rows] == ["story_solana_etf"]


def test_website_headline_with_unsupported_percentages_is_not_queued(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    # Evidence says 30 -> 42, so the unrelated 64 -> 48 claim must not escape
    # merely because it already exists in a website row.
    _insert_story(conn, story_id="story_mismatch", headline="Netanyahu odds slide from 64% to 48% over 7d")

    result = queue_website_stories_for_telegram(conn)

    assert result["queued"] == 0
    assert result["needs_repair"] == 1
    row = conn.execute("SELECT telegram_text, qa_json, telegram_status FROM social_posts WHERE story_id = 'story_mismatch'").fetchone()
    assert row["telegram_status"] == "needs_repair"
    assert row["telegram_text"].splitlines()[0] == "1H Polymarket:"
    assert "unsupported percentage in website headline" in row["qa_json"]


def test_website_headline_with_consistent_majority_benchmark_is_queued(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_benchmark", headline="OpenAI IPO probability remains below 50%")

    result = queue_website_stories_for_telegram(conn)

    assert result["queued"] == 1
    assert result["needs_repair"] == 0
    row = conn.execute("SELECT telegram_status, qa_json FROM social_posts WHERE story_id = 'story_benchmark'").fetchone()
    assert row["telegram_status"] == "queued"
    assert "unsupported percentage in website headline" not in row["qa_json"]


def test_repaired_social_row_restores_approval_status(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_repaired", headline="OpenAI IPO probability remains below 50%")
    first = queue_website_stories_for_telegram(conn)
    assert first["queued"] == 1
    conn.execute(
        "UPDATE social_posts SET telegram_status='needs_repair', approval_status='needs_repair', scheduled_telegram_at='' WHERE story_id='story_repaired'"
    )
    conn.commit()

    second = queue_website_stories_for_telegram(conn)

    assert second["queued"] == 1
    row = conn.execute(
        "SELECT telegram_status, approval_status FROM social_posts WHERE story_id='story_repaired'"
    ).fetchone()
    assert row["telegram_status"] == "queued"
    assert row["approval_status"] == "approved"


class FailingBridge:
    def __init__(self, *, retryable=True, retry_after_seconds=None):
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds

    def send_post(self, post_id: str, text: str) -> dict[str, object]:
        return {
            "ok": False,
            "error": "safe delivery failure",
            "retryable": self.retryable,
            "retry_after_seconds": self.retry_after_seconds,
        }


def test_retryable_failure_is_rescheduled_with_provider_delay(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_retry", headline="OpenAI IPO probability resets")
    queue_website_stories_for_telegram(conn)
    now = datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc)
    conn.execute(
        "UPDATE social_posts SET scheduled_telegram_at = ? WHERE telegram_status = 'queued'",
        ((now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),),
    )
    conn.commit()

    result = send_due_telegram_posts(
        conn,
        bridge=FailingBridge(retry_after_seconds=42),
        now=now,
        min_gap_seconds=300,
    )
    row = conn.execute(
        "SELECT telegram_status, telegram_attempt_count, scheduled_telegram_at FROM social_posts"
    ).fetchone()

    assert result["retry_scheduled"] is True
    assert row["telegram_status"] == "queued"
    assert row["telegram_attempt_count"] == 1
    assert row["scheduled_telegram_at"] == (now + timedelta(seconds=42)).isoformat().replace("+00:00", "Z")


def test_non_retryable_failure_enters_manual_replay_queue(tmp_path: Path) -> None:
    db_path = tmp_path / "pmn.db"
    conn = _connect(db_path)
    _insert_story(conn, story_id="story_failed", headline="OpenAI IPO probability resets")
    queue_website_stories_for_telegram(conn)
    conn.execute(
        "UPDATE social_posts SET scheduled_telegram_at = '2026-07-02T10:00:00Z' WHERE telegram_status = 'queued'"
    )
    conn.commit()

    result = send_due_telegram_posts(
        conn,
        bridge=FailingBridge(retryable=False),
        now=datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc),
    )
    post_id = result["post_id"]
    assert result["terminal"] is True
    assert conn.execute(
        "SELECT telegram_status FROM social_posts WHERE post_id = ?", (post_id,)
    ).fetchone()[0] == "telegram_failed"

    replay = replay_failed_telegram_post(
        conn,
        post_id,
        now=datetime(2026, 7, 2, 12, 5, tzinfo=timezone.utc),
    )
    assert replay["requeued"] == 1
    row = conn.execute(
        "SELECT telegram_status, telegram_attempt_count FROM social_posts WHERE post_id = ?", (post_id,)
    ).fetchone()
    assert tuple(row) == ("queued", 0)
