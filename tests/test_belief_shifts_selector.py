"""Regression tests for the canonical Biggest Belief Shifts selector."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.publish.api_static import publish_live_moves_api
from pmn.publish.frontend import build_frontend_v2


LATEST = "2026-06-28T12:00:00Z"
NEWER_PARTIAL = "2026-06-28T12:15:00Z"
OLD = "2026-06-08T12:00:00Z"


def keep_rows_current_for_frontend(rows: list[dict]) -> None:
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    expires_at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    for row in rows:
        row.update({
            "detected_at": observed_at,
            "updated_at": observed_at,
            "observed_at": observed_at,
            "evidence_observed_at": observed_at,
            "expires_at": expires_at,
        })


def make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE markets (
            market_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            source_market_id TEXT,
            slug TEXT,
            question TEXT,
            category TEXT,
            url TEXT,
            first_seen_at TEXT,
            last_seen_at TEXT,
            status TEXT DEFAULT 'active',
            raw_json TEXT,
            event_id TEXT,
            event_slug TEXT,
            event_title TEXT,
            condition_id TEXT,
            question_id TEXT,
            yes_token_id TEXT,
            no_token_id TEXT,
            clob_token_ids_json TEXT,
            related_market_ids_json TEXT,
            canonical_event_url TEXT,
            canonical_market_url TEXT,
            market_created_at TEXT,
            market_start_date TEXT,
            market_end_date TEXT,
            active INTEGER,
            closed INTEGER,
            archived INTEGER,
            accepting_orders INTEGER,
            source_one_week_price_change REAL,
            source_one_month_price_change REAL,
            source_volume_1wk REAL,
            source_volume_1mo REAL
        );
        CREATE TABLE market_window_scan_ledger (
            scan_id TEXT PRIMARY KEY,
            market_id TEXT NOT NULL,
            source TEXT,
            window TEXT NOT NULL,
            eligible INTEGER NOT NULL DEFAULT 0,
            eligibility_reason TEXT,
            provider TEXT,
            checked_at TEXT NOT NULL,
            current_probability REAL,
            previous_probability REAL,
            delta_points REAL,
            volume_window REAL,
            volume_24h REAL,
            liquidity REAL,
            result_status TEXT NOT NULL,
            skip_reason TEXT,
            next_check_at TEXT,
            raw_json TEXT
        );
        CREATE TABLE signals (
            signal_id TEXT PRIMARY KEY,
            market_id TEXT NOT NULL,
            trigger_type TEXT NOT NULL,
            current_probability REAL,
            previous_probability REAL,
            delta_points REAL,
            window TEXT,
            volume_24h REAL,
            liquidity REAL,
            editorial_score REAL,
            cluster_key TEXT,
            detected_at TEXT NOT NULL,
            status TEXT DEFAULT 'candidate',
            decision_json TEXT,
            severity TEXT,
            confidence REAL,
            reason_codes TEXT
        );
        """
    )
    return conn


def add_market(
    conn: sqlite3.Connection,
    market_id: str,
    *,
    question: str | None = None,
    market_end_date: str | None = None,
) -> None:
    slug = market_id.replace("polymarket:", "")
    conn.execute(
        """
        INSERT INTO markets (
            market_id, source, slug, question, category, url, first_seen_at, last_seen_at,
            status, event_id, event_slug, canonical_event_url, market_created_at,
            market_start_date, market_end_date, active, closed, archived, accepting_orders
        ) VALUES (?, 'Polymarket', ?, ?, 'WORLD', ?, '2026-05-01T00:00:00Z', ?,
                  'active', 'evt1', 'event-one', ?, '2026-05-01T00:00:00Z',
                  '2026-05-01T00:00:00Z', ?, 1, 0, 0, 1)
        """,
        (
            market_id,
            slug,
            question or f"Will {slug} happen?",
            f"https://polymarket.com/event/{slug}",
            LATEST,
            f"https://polymarket.com/event/{slug}",
            market_end_date,
        ),
    )


def add_ledger(
    conn: sqlite3.Connection,
    market_id: str,
    window: str,
    *,
    checked_at: str = LATEST,
    provider: str = "local",
    current: float = 65,
    previous: float = 50,
    delta: float = 15,
    volume: float = 200_000,
    liquidity: float = 50_000,
    volume_window: float | None = None,
    volume_24h: float | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO market_window_scan_ledger (
            scan_id, market_id, source, window, eligible, eligibility_reason, provider,
            checked_at, current_probability, previous_probability, delta_points,
            volume_window, volume_24h, liquidity, result_status, raw_json
        ) VALUES (?, ?, 'Polymarket', ?, 1, 'eligible_by_market_age', ?, ?, ?, ?, ?, ?, ?, ?, 'checked', ?)
        """,
        (
            f"scan-{checked_at}-{market_id}-{window}",
            market_id,
            window,
            provider,
            checked_at,
            current,
            previous,
            delta,
            volume_window if volume_window is not None else volume,
            volume_24h if volume_24h is not None else volume,
            liquidity,
            json.dumps({"observed_at": checked_at, "prior_observed_at": "2026-06-27T12:00:00Z"}),
        ),
    )


def add_signal(
    conn: sqlite3.Connection,
    market_id: str,
    window: str,
    *,
    detected_at: str,
    delta: float = 25,
) -> None:
    conn.execute(
        """
        INSERT INTO signals (
            signal_id, market_id, trigger_type, current_probability, previous_probability,
            delta_points, window, volume_24h, liquidity, editorial_score, cluster_key,
            detected_at, status, decision_json
        ) VALUES (?, ?, 'threshold_crossing', 75, 50, ?, ?, 200000, 50000, 70,
                  'cluster', ?, 'candidate', '{}')
        """,
        (f"sig-{market_id}-{window}-{detected_at}", market_id, delta, window, detected_at),
    )


class TestBeliefShiftSelector(unittest.TestCase):
    def test_selector_prefers_compact_current_state_over_snapshot_history(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        conn.execute(
            """
            CREATE TABLE market_current_state (
                market_id TEXT PRIMARY KEY,
                source TEXT,
                probability REAL,
                volume_24h REAL,
                liquidity REAL,
                observed_at TEXT
            )
            """
        )
        add_market(conn, "polymarket:current-state", question="Will Congress pass the bill in 2026?")
        add_ledger(
            conn,
            "polymarket:current-state",
            "24h",
            current=65,
            previous=50,
            delta=15,
            volume=200_000,
            liquidity=50_000,
        )
        conn.execute(
            """
            INSERT INTO market_current_state (
                market_id, source, probability, volume_24h, liquidity, observed_at
            ) VALUES (?, 'Polymarket', 70, 350000, 90000, ?)
            """,
            ("polymarket:current-state", LATEST),
        )

        rows = select_belief_shift_candidates(conn, now=LATEST, assign_public=False)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["current_probability"], 70)
        self.assertEqual(rows[0]["delta_points"], 20)
        self.assertEqual(rows[0]["volume_24h"], 350_000)
        self.assertEqual(rows[0]["liquidity"], 90_000)

    def test_editorial_event_selection_collapses_sibling_winner_branches(self):
        from pmn.editorial.belief_shifts import select_editorial_event_representatives

        spain = {
            "signal_id": "spain-24h", "market_id": "spain", "event_id": "world-cup-winner",
            "question": "Will Spain win the World Cup?", "window": "24h", "liquidity": 90_000,
            "volume_24h": 500_000, "delta_points": 8, "editorial_score": 80,
        }
        argentina = {
            "signal_id": "argentina-24h", "market_id": "argentina", "event_id": "world-cup-winner",
            "question": "Will Argentina win the World Cup?", "window": "24h", "liquidity": 70_000,
            "volume_24h": 450_000, "delta_points": 12, "editorial_score": 85,
        }

        rows = select_editorial_event_representatives([argentina, spain])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["market_id"], "spain")
        self.assertEqual(rows[0]["suppressed_event_market_ids"], ["argentina"])
        self.assertEqual({branch["market_id"] for branch in rows[0]["qualified_event_branches"]}, {"spain", "argentina"})

    def test_editorial_event_selection_collapses_windows_to_strongest_evidence(self):
        from pmn.editorial.belief_shifts import select_editorial_event_representatives

        rows = select_editorial_event_representatives([
            {"signal_id": "event-24h", "market_id": "same", "event_slug": "same-event", "window": "24h", "liquidity": 40_000, "volume_24h": 100_000, "delta_points": 20, "editorial_score": 70},
            {"signal_id": "event-7d", "market_id": "same", "event_slug": "same-event", "window": "7d", "liquidity": 80_000, "volume_24h": 200_000, "delta_points": 30, "editorial_score": 80},
        ])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["window"], "7d")
        self.assertEqual(rows[0]["suppressed_event_windows"], ["24h"])
        self.assertEqual(len(rows[0]["qualified_event_branches"]), 1)
        self.assertEqual(rows[0]["qualified_event_branches"][0]["qualified_windows"], ["24h", "7d"])
        self.assertEqual(len(rows[0]["qualified_event_branches"][0]["movement_evidence"]), 2)
        self.assertEqual(rows[0]["suppressed_event_market_ids"], [])

    def test_editorial_event_selection_keeps_unrelated_events_separate(self):
        from pmn.editorial.belief_shifts import select_editorial_event_representatives

        rows = select_editorial_event_representatives([
            {"market_id": "a", "event_id": "event-a", "window": "24h", "liquidity": 10_000},
            {"market_id": "b", "event_id": "event-b", "window": "24h", "liquidity": 10_000},
        ])
        self.assertEqual({row["market_id"] for row in rows}, {"a", "b"})

    def test_editorial_event_selection_without_event_identity_is_market_scoped(self):
        from pmn.editorial.belief_shifts import select_editorial_event_representatives

        rows = select_editorial_event_representatives([
            {"market_id": "a", "question": "Will A happen?", "window": "24h", "liquidity": 10_000},
            {"market_id": "b", "question": "Will B happen?", "window": "24h", "liquidity": 10_000},
        ])
        self.assertEqual({row["market_id"] for row in rows}, {"a", "b"})

    def test_editorial_shortlist_is_three_per_window_and_rejects_ambiguous_sports(self):
        from pmn.editorial.belief_shifts import select_editorial_window_shortlist

        rows = [
            {
                "market_id": f"market-{index}", "event_id": f"event-{index}",
                "question": f"Will important event {index} happen?", "window": "24h",
                "current_probability": 60, "active": 1, "closed": 0, "archived": 0,
                "acceptingOrders": 1, "editorial_score": 100 - index,
                "liquidity": 100_000 - index, "volume_24h": 200_000,
                "delta_points": 10,
            }
            for index in range(5)
        ]
        rows.append({
            "market_id": "ambiguous", "event_id": "sports-event",
            "question": "LoL: Bilibili Gaming vs T1 (BO1)", "window": "24h",
            "current_probability": 60, "active": 1, "closed": 0, "archived": 0,
            "acceptingOrders": 1, "editorial_score": 200, "liquidity": 1_000_000,
            "volume_24h": 2_000_000, "delta_points": 30,
        })

        selected = select_editorial_window_shortlist(rows, max_per_window=3)
        self.assertEqual([row["market_id"] for row in selected], ["market-0", "market-1", "market-2"])
        self.assertEqual([row["editorial_window_rank"] for row in selected], [1, 2, 3])

    def test_editorial_shortlist_rejects_near_settled_movement_rows(self):
        from pmn.editorial.belief_shifts import select_editorial_window_shortlist

        common = {
            "window": "1h", "active": 1, "closed": 0, "archived": 0,
            "acceptingOrders": 1, "editorial_score": 90, "liquidity": 100_000,
            "volume_24h": 200_000, "delta_points": 10,
        }
        selected = select_editorial_window_shortlist([
            {**common, "market_id": "settled", "question": "Will settled happen?", "current_probability": 100},
            {**common, "market_id": "live", "question": "Will live happen?", "current_probability": 60},
        ])
        self.assertEqual([row["market_id"] for row in selected], ["live"])

    def test_editorial_shortlist_reserves_consensus_tails_for_certain_news(self):
        from pmn.editorial.belief_shifts import select_editorial_window_shortlist

        common = {
            "window": "24h", "active": 1, "closed": 0, "archived": 0,
            "acceptingOrders": 1, "editorial_score": 90, "liquidity": 100_000,
            "volume_24h": 200_000, "delta_points": 12,
        }
        selected = select_editorial_window_shortlist([
            {**common, "market_id": "low", "question": "Will low happen?", "current_probability": 10},
            {**common, "market_id": "high", "question": "Will high happen?", "current_probability": 90},
            {**common, "market_id": "movement", "question": "Will movement happen?", "current_probability": 55},
        ])
        self.assertEqual([row["market_id"] for row in selected], ["movement"])

    def test_editorial_shortlist_diversifies_known_topics_per_window(self):
        from pmn.editorial.belief_shifts import select_editorial_window_shortlist

        common = {
            "window": "1h", "active": 1, "closed": 0, "archived": 0,
            "acceptingOrders": 1, "current_probability": 60,
            "liquidity": 100_000, "volume_24h": 200_000, "delta_points": 10,
        }
        selected = select_editorial_window_shortlist([
            {**common, "market_id": "btc-a", "event_id": "btc-a", "question": "Will Bitcoin exceed $70,000?", "editorial_score": 100},
            {**common, "market_id": "btc-b", "event_id": "btc-b", "question": "Will Bitcoin exceed $75,000?", "editorial_score": 99},
            {**common, "market_id": "fed", "event_id": "fed", "question": "Will the Fed cut rates?", "editorial_score": 90},
        ], max_per_window=3)
        self.assertEqual([row["market_id"] for row in selected], ["fed"])

    def test_editorial_shortlist_rejects_unlabeled_up_or_down_contract(self):
        from pmn.editorial.belief_shifts import select_editorial_window_shortlist

        row = {
            "market_id": "btc-direction", "event_id": "btc-direction",
            "question": "Bitcoin Up or Down on July 16?", "window": "24h",
            "active": 1, "closed": 0, "archived": 0, "acceptingOrders": 1,
            "current_probability": 20, "editorial_score": 100, "liquidity": 100_000,
            "volume_24h": 200_000, "delta_points": -30,
        }
        self.assertEqual(select_editorial_window_shortlist([row]), [])

    def test_editorial_shortlist_rejects_social_post_count_novelty(self):
        from pmn.editorial.belief_shifts import select_editorial_window_shortlist

        row = {
            "market_id": "musk-posts", "event_id": "musk-posts",
            "question": "Will Elon Musk post 120-139 tweets this week?", "window": "24h",
            "active": 1, "closed": 0, "archived": 0, "acceptingOrders": 1,
            "current_probability": 60, "editorial_score": 100, "liquidity": 100_000,
            "volume_24h": 200_000, "delta_points": 20,
        }
        self.assertEqual(select_editorial_window_shortlist([row]), [])

    def test_latest_ledger_rows_are_selected_and_stale_signal_rows_are_excluded(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:fresh")
        add_market(conn, "polymarket:stale")
        add_ledger(conn, "polymarket:fresh", "1h", delta=12)
        add_signal(conn, "polymarket:stale", "1h", detected_at=OLD, delta=35)

        rows = select_belief_shift_candidates(conn, now=LATEST)

        ids = {row["market_id"] for row in rows}
        self.assertIn("polymarket:fresh", ids)
        self.assertNotIn("polymarket:stale", ids)
        fresh = next(row for row in rows if row["market_id"] == "polymarket:fresh")
        self.assertEqual(fresh["window"], "1h")
        self.assertEqual(fresh["provider"], "local")
        self.assertEqual(fresh["detected_at"], LATEST)

    def test_selector_ignores_newer_partial_background_ledger_batch(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:full-a", question="Fed rate hike in 2026?")
        add_market(conn, "polymarket:full-b", question="OpenAI IPO before 2027?")
        add_market(conn, "polymarket:partial-only", question="Tiny background batch market?")
        add_ledger(conn, "polymarket:full-a", "24h", checked_at=LATEST, delta=16, volume=500_000, liquidity=80_000)
        add_ledger(conn, "polymarket:full-b", "24h", checked_at=LATEST, delta=17, volume=500_000, liquidity=80_000)
        # Background Heisenberg compute can write a newer partial ledger timestamp.
        # Public selector must not treat that tiny batch as the whole public universe.
        add_ledger(conn, "polymarket:partial-only", "24h", checked_at=NEWER_PARTIAL, delta=18, volume=500_000, liquidity=80_000)

        rows = select_belief_shift_candidates(conn, now=NEWER_PARTIAL, assign_public=False)

        ids = {row["market_id"] for row in rows}
        self.assertEqual(ids, {"polymarket:full-a", "polymarket:full-b"})

    def test_long_window_selector_uses_window_volume_not_only_24h_volume(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:openai-ipo", question="OpenAI IPO before 2027?")
        add_ledger(
            conn,
            "polymarket:openai-ipo",
            "30d",
            provider="polymarket_cached_fields",
            current=25.5,
            previous=76.0,
            delta=-50.5,
            volume_24h=2_487,
            volume_window=138_933,
            liquidity=13_901,
        )

        rows = select_belief_shift_candidates(conn, now=LATEST, assign_public=False)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["market_id"], "polymarket:openai-ipo")
        self.assertEqual(rows[0]["window"], "30d")
        self.assertEqual(rows[0]["volumeWindow"], 138_933)

    def test_near_settled_rows_are_not_public_belief_shifts(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:settled")
        add_ledger(conn, "polymarket:settled", "24h", current=99, previous=20, delta=79, volume=2_000_000, liquidity=100_000)

        rows = select_belief_shift_candidates(conn, now=LATEST)

        self.assertEqual(rows, [])

    def test_past_market_end_date_is_not_a_public_belief_shift(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(
            conn,
            "polymarket:expired-sport",
            question="Will Goiás EC win on 2026-06-27?",
            market_end_date="2026-06-27T22:00:00Z",
        )
        add_ledger(conn, "polymarket:expired-sport", "24h", current=20, previous=50, delta=-30)

        rows = select_belief_shift_candidates(conn, now=LATEST, allow_near_settled=True)

        self.assertEqual(rows, [])

    def test_market_expiring_during_cycle_is_not_published(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        wall_clock = datetime.now(timezone.utc)
        cycle_started = wall_clock - timedelta(hours=2)
        expired_during_cycle = wall_clock - timedelta(minutes=30)
        cycle_iso = cycle_started.isoformat().replace("+00:00", "Z")
        conn = make_conn()
        add_market(
            conn,
            "polymarket:expired-mid-cycle",
            question="Will the mid-cycle event happen?",
            market_end_date=expired_during_cycle.isoformat().replace("+00:00", "Z"),
        )
        add_ledger(
            conn,
            "polymarket:expired-mid-cycle",
            "24h",
            checked_at=cycle_iso,
            current=60,
            previous=40,
            delta=20,
        )

        rows = select_belief_shift_candidates(
            conn,
            now=cycle_iso,
            assign_public=False,
            allow_near_settled=True,
        )

        self.assertEqual(rows, [])

    def test_thirty_day_local_rows_are_blocked_until_local_history_spans_thirty_days(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:local-30d")
        add_market(conn, "polymarket:cached-30d")
        add_ledger(conn, "polymarket:local-30d", "30d", provider="local", delta=30, volume=500_000, liquidity=50_000)
        add_ledger(conn, "polymarket:cached-30d", "30d", provider="polymarket_cached_fields", delta=-28, volume=500_000, liquidity=50_000)

        rows = select_belief_shift_candidates(conn, now=LATEST, local_history_span_days=21)

        ids = {row["market_id"] for row in rows}
        self.assertNotIn("polymarket:local-30d", ids)
        self.assertIn("polymarket:cached-30d", ids)

    def test_homepage_breaking_and_live_moves_api_can_share_selector_rows(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:api-match", question="US-Iran nuclear deal before 2027?")
        add_market(conn, "polymarket:api-match-2", question="Fed rate hike in 2026?")
        add_ledger(conn, "polymarket:api-match", "24h", delta=18, volume=2_000_000, liquidity=100_000)
        add_ledger(conn, "polymarket:api-match-2", "24h", delta=16, volume=500_000, liquidity=80_000)

        rows = select_belief_shift_candidates(conn, now=LATEST)
        keep_rows_current_for_frontend(rows)
        payload = build_frontend_v2(
            rows,
            allocated={"hero": [], "homepage": [], "live_moves": rows, "brief": [], "browse": rows, "api": rows},
        )
        with tempfile.TemporaryDirectory() as tmp:
            live_path = publish_live_moves_api(rows, out_dir=tmp)
            live_payload = json.loads(live_path.read_text())

        public_home_moves = len(payload["breaking"]) + (1 if payload.get("lead") else 0)
        self.assertGreater(public_home_moves, 0)
        self.assertGreaterEqual(len(live_payload["liveMoves"]), public_home_moves)
        self.assertEqual(len(live_payload["liveMoves"]), len(rows))
    def test_legacy_static_api_job_preserves_canonical_belief_shift_live_moves(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates
        from pmn.orchestrator.jobs import job_publish_static_api
        import os

        conn = make_conn()
        conn.executescript(
            """
            CREATE TABLE stories (
                story_id TEXT PRIMARY KEY,
                signal_id TEXT,
                market_id TEXT,
                headline TEXT,
                subtitle TEXT,
                body TEXT,
                caveat TEXT,
                probability REAL,
                delta_points REAL,
                status TEXT,
                first_published_at TEXT,
                published_at TEXT,
                last_refreshed_at TEXT,
                last_requalified_at TEXT,
                expires_at TEXT
            );
            CREATE TABLE source_health (
                source TEXT PRIMARY KEY,
                status TEXT,
                last_success_at TEXT,
                last_failure_at TEXT,
                last_error TEXT,
                last_count INTEGER
            );
            """
        )
        add_market(conn, "polymarket:canonical-api-a", question="Fed rate hike in 2026?")
        add_market(conn, "polymarket:canonical-api-b", question="US-Iran nuclear deal before 2027?")
        add_ledger(conn, "polymarket:canonical-api-a", "6h", delta=15, volume=500_000, liquidity=80_000)
        add_ledger(conn, "polymarket:canonical-api-b", "30d", provider="polymarket_cached_fields", delta=-30, volume=800_000, liquidity=120_000)
        # Older signal table rows should not be allowed to overwrite the canonical API feed.
        add_signal(conn, "polymarket:canonical-api-a", "1h", detected_at=OLD, delta=8)

        expected = select_belief_shift_candidates(conn, now=LATEST, assign_public=False, allow_near_settled=True)
        with tempfile.TemporaryDirectory() as tmp:
            old_out = os.environ.get("PMN_API_OUT_DIR")
            os.environ["PMN_API_OUT_DIR"] = tmp
            try:
                job_publish_static_api({"db_path": ":memory:"}, conn=conn)
                live_payload = json.loads((Path(tmp) / "live-moves.json").read_text())
                signal_payload = json.loads((Path(tmp) / "signals.json").read_text())
            finally:
                if old_out is None:
                    os.environ.pop("PMN_API_OUT_DIR", None)
                else:
                    os.environ["PMN_API_OUT_DIR"] = old_out

        self.assertEqual(len(live_payload["liveMoves"]), len(expected))
        self.assertEqual(live_payload["meta"]["count"], len(expected))
        self.assertEqual(signal_payload["meta"]["count"], len(expected))

    def test_canonical_live_moves_control_window_sections_even_with_stale_story_rows(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:canonical-24h", question="Fed rate hike in 2026?")
        add_ledger(conn, "polymarket:canonical-24h", "24h", delta=24, volume=500_000, liquidity=80_000)
        stale_story = {
            "signal_id": "old-story",
            "market_id": "polymarket:old-story",
            "source": "Polymarket",
            "question": "Will stale story leak?",
            "headline": "Will stale story leak?",
            "source_url": "https://polymarket.com/event/old-story",
            "slug": "old-story",
            "window": "1h",
            "delta_points": 20,
            "previous_probability": 30,
            "probability": 50,
            "current_probability": 50,
            "volume_24h": 200_000,
            "liquidity": 50_000,
            "detected_at": OLD,
            "status": "candidate",
        }

        rows = select_belief_shift_candidates(conn, now=LATEST)
        keep_rows_current_for_frontend(rows)
        payload = build_frontend_v2(
            [stale_story],
            allocated={"hero": [], "homepage": [], "live_moves": rows, "brief": [], "browse": rows, "api": rows},
        )

        self.assertEqual(len(payload["windowSections"]["1h"]), 0)
        # The canonical 24h move is the strongest public item: it is promoted
        # to lead and remains discoverable in its native rail. The stale story
        # row leaks nowhere.
        self.assertEqual((payload.get("lead") or {}).get("marketId"), "polymarket:canonical-24h")
        self.assertEqual(len(payload["windowSections"]["24h"]), 1)
    def test_homepage_and_api_dedupe_repeated_market_window_rows(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:multi-window", question="Will Lebanon recognize Israel by December 31?")
        add_ledger(conn, "polymarket:multi-window", "7d", current=59, previous=3, delta=56, volume=500_000, liquidity=80_000)
        add_ledger(conn, "polymarket:multi-window", "30d", provider="polymarket_cached_fields", current=59, previous=4, delta=55, volume=500_000, liquidity=80_000)

        rows = select_belief_shift_candidates(conn, now=LATEST)
        keep_rows_current_for_frontend(rows)
        payload = build_frontend_v2(
            rows,
            allocated={"hero": [], "homepage": [], "live_moves": rows, "brief": [], "browse": rows, "api": rows},
        )
        visible = payload["windowSections"]["7d"]

        self.assertEqual(len(rows), 1)
        self.assertEqual(len(visible), 1)
        self.assertTrue(visible[0].get("volumeWindow"))
        self.assertEqual(rows[0].get("also_qualified_windows"), ["7d", "30d"])

    def test_proof_mode_can_publish_each_owner_qualified_market_window_row(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:multi-window-proof", question="Will proof mode publish rows?")
        add_ledger(conn, "polymarket:multi-window-proof", "24h", current=99, previous=50, delta=49, volume=500_000, liquidity=80_000)
        add_ledger(conn, "polymarket:multi-window-proof", "7d", current=99, previous=40, delta=59, volume=500_000, liquidity=80_000)

        default_rows = select_belief_shift_candidates(conn, now=LATEST)
        proof_rows = select_belief_shift_candidates(
            conn,
            now=LATEST,
            assign_public=False,
            allow_near_settled=True,
        )

        self.assertEqual(default_rows, [])
        self.assertEqual([row["window"] for row in proof_rows], ["7d", "24h"])


if __name__ == "__main__":
    unittest.main()
