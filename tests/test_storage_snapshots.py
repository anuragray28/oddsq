"""Tests for market snapshot normalization."""

from __future__ import annotations

import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.orchestrator.jobs import job_fetch_sources, job_normalize_and_store
from pmn.collectors.http import FetchError
from pmn.storage.db import execute_schema
from pmn.storage.snapshots import (
    fetch_current_market_rows,
    fetch_current_market_rows_for_ids,
    ensure_frontend_rail_indexes,
    iter_current_market_rows,
    iter_frontend_rail_market_rows,
    mark_stale_markets_for_source,
    normalize_storage_record,
    write_market_snapshot,
)

NOW = datetime(2026, 6, 30, 3, 15, tzinfo=timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class TestStorageSnapshots(unittest.TestCase):
    def test_polymarket_fetch_stages_stream_instead_of_full_payload(self):
        config = {"sources": ["polymarket"], "max_pages_per_source": 5}
        with patch("pmn.orchestrator.jobs.polymarket.collect_all") as collect_all:
            result = job_fetch_sources(config)

        self.assertEqual(result["polymarket"], {"status": "ok", "count": 1, "streaming": True})
        self.assertEqual(config["_polymarket_stream_pending"]["max_pages"], 5)
        collect_all.assert_not_called()

    def test_kalshi_fetch_defers_full_payload_until_polymarket_stream_is_released(self):
        config = {"sources": ["polymarket", "kalshi"], "max_pages_per_source": 5}
        with patch("pmn.orchestrator.jobs.kalshi.collect_all") as collect_all:
            result = job_fetch_sources(config)

        self.assertEqual(result["kalshi"], {"status": "ok", "count": 1, "streaming": True})
        self.assertTrue(config["_kalshi_fetch_pending"])
        collect_all.assert_not_called()

    def test_stream_normalize_marks_stale_only_after_complete_traversal(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        write_market_snapshot(conn, {
            "source": "Polymarket", "slug": "old", "question": "Old?", "probability": 50,
            "volume24hr": 100000, "liquidity": 10000,
        }, observed_at=iso(NOW - timedelta(days=3)), store_raw_json=False)

        class IncompleteStream:
            meta = {"complete": False, "market_pages": 1, "market_raw_count": 1, "market_duplicate_count": 0}

            def __iter__(self):
                yield [{
                    "id": "new", "slug": "new", "question": "New?", "probability": 0.55,
                    "volume24hr": 100000, "liquidity": 10000, "active": True,
                }]

        config = {
            "sources": ["polymarket"],
            "_polymarket_stream_pending": {"max_pages": 5},
            "store_raw_json": False,
            "source_stale_grace_hours": 0,
        }
        with patch("pmn.orchestrator.jobs.polymarket.stream_markets", return_value=IncompleteStream()):
            result = job_normalize_and_store(config, conn=conn)

        self.assertEqual(result["source_counts"]["polymarket"], 0)
        self.assertFalse(result["source_counts"]["polymarket_complete"])
        old = conn.execute("SELECT status FROM markets WHERE market_id='polymarket:old'").fetchone()
        self.assertEqual(old["status"], "active")
        self.assertIsNone(conn.execute("SELECT 1 FROM markets WHERE market_id='polymarket:new'").fetchone())
        self.assertEqual(
            result["source_diagnostics"]["polymarket"]["reason_code"],
            "incomplete_traversal",
        )
        quality = result["source_diagnostics"]["polymarket"]["normalization"]
        self.assertEqual(quality["stored"], 0)
        self.assertEqual(quality["stored_before_rollback"], 1)
        self.assertTrue(quality["rolled_back"])

    def test_failed_source_stream_rolls_back_partial_source_rows(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)

        class FailingStream:
            meta = {"complete": False, "market_pages": 1, "market_raw_count": 1, "market_duplicate_count": 0}

            def __iter__(self):
                yield [{
                    "id": "partial", "slug": "partial", "question": "Partial?",
                    "probability": 0.55, "volume24hr": 100000, "liquidity": 10000,
                    "active": True,
                }]
                raise FetchError("transient gateway denial")

        config = {
            "sources": ["polymarket"],
            "_polymarket_stream_pending": {"max_pages": 5},
            "store_raw_json": False,
        }
        with patch("pmn.orchestrator.jobs.polymarket.stream_markets", return_value=FailingStream()):
            result = job_normalize_and_store(config, conn=conn)

        self.assertEqual(result["source_counts"]["polymarket"], 0)
        self.assertIsNone(
            conn.execute("SELECT 1 FROM markets WHERE market_id='polymarket:partial'").fetchone()
        )
        health = conn.execute("SELECT status FROM source_health WHERE source='polymarket'").fetchone()
        self.assertEqual(health["status"], "unhealthy")

    def test_normalization_collapse_rolls_back_complete_required_stream(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)

        class CollapsedStream:
            meta = {"complete": True, "market_pages": 1, "market_raw_count": 100, "market_duplicate_count": 0}

            def __iter__(self):
                valid = [
                    {
                        "id": f"valid-{index}", "slug": f"valid-{index}",
                        "question": f"Valid market {index}?", "probability": 0.55,
                        "volume24hr": 100000, "liquidity": 10000, "active": True,
                    }
                    for index in range(80)
                ]
                malformed = [{"id": f"bad-{index}", "probability": 0.5} for index in range(20)]
                yield [*valid, *malformed]

        config = {
            "sources": ["polymarket"],
            "_polymarket_stream_pending": {"max_pages": 5},
            "store_raw_json": False,
        }
        with patch("pmn.orchestrator.jobs.polymarket.stream_markets", return_value=CollapsedStream()):
            result = job_normalize_and_store(config, conn=conn)

        quality = result["source_diagnostics"]["polymarket"]["normalization"]
        self.assertEqual(result["source_counts"]["polymarket"], 0)
        self.assertEqual(result["source_diagnostics"]["polymarket"]["reason_code"], "normalization_collapse")
        self.assertTrue(quality["collapse"])
        self.assertEqual(quality["skip_ratio"], 0.2)
        self.assertLessEqual(len(quality["samples"]), 20)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM markets").fetchone()[0], 0)

    def test_complete_required_stream_with_zero_rows_is_source_failure(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)

        class EmptyCompleteStream:
            meta = {"complete": True, "market_pages": 1, "market_raw_count": 0, "market_duplicate_count": 0}

            def __iter__(self):
                yield []

        config = {
            "sources": ["polymarket"],
            "_polymarket_stream_pending": {"max_pages": 5},
            "store_raw_json": False,
        }
        with patch("pmn.orchestrator.jobs.polymarket.stream_markets", return_value=EmptyCompleteStream()):
            result = job_normalize_and_store(config, conn=conn)

        self.assertEqual(result["source_counts"]["polymarket"], 0)
        self.assertFalse(result["source_counts"]["polymarket_complete"])
        self.assertEqual(result["source_diagnostics"]["polymarket"]["reason_code"], "zero_complete_rows")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM markets").fetchone()[0], 0)
        health = conn.execute("SELECT status FROM source_health WHERE source='polymarket'").fetchone()
        self.assertEqual(health["status"], "unhealthy")

    def test_sqlite_and_assertion_failures_are_not_downgraded_to_source_outage(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)

        class CompleteStream:
            meta = {"complete": True, "market_pages": 1, "market_raw_count": 1, "market_duplicate_count": 0}

            def __iter__(self):
                yield [{
                    "id": "hard-failure", "slug": "hard-failure", "question": "Hard failure?",
                    "probability": 0.55, "volume24hr": 100000, "liquidity": 10000,
                }]

        config = {
            "sources": ["polymarket"],
            "_polymarket_stream_pending": {"max_pages": 5},
            "store_raw_json": False,
        }
        for failure in (sqlite3.IntegrityError("constraint failure"), AssertionError("programming invariant")):
            with self.subTest(failure=type(failure).__name__), patch(
                "pmn.orchestrator.jobs.polymarket.stream_markets", return_value=CompleteStream()
            ), patch("pmn.orchestrator.jobs.write_market_snapshot", side_effect=failure):
                with self.assertRaises(type(failure)):
                    job_normalize_and_store(config, conn=conn)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM markets").fetchone()[0], 0)

    def test_polymarket_volume24hr_is_persisted(self):
        row = normalize_storage_record({
            "source": "Polymarket",
            "slug": "test-market",
            "question": "Will this market trade?",
            "probability": 42,
            "volume24hr": 417.65,
            "volume1wk": 1768.31,
            "volumeNum": 61611.79,
            "liquidityNum": 6680.28,
        })
        self.assertEqual(row["volume_24h"], 417.65)
        self.assertEqual(row["liquidity"], 6680.28)

    def test_total_volume_fallback_when_no_24h_field(self):
        row = normalize_storage_record({
            "source": "Polymarket",
            "slug": "test-market",
            "question": "Will this market trade?",
            "probability": 42,
            "volumeNum": 11780.15,
            "liquidity": "15057.70",
        })
        self.assertEqual(row["volume_24h"], 11780.15)
        self.assertEqual(row["liquidity"], 15057.70)

    def test_raw_payload_serialization_is_skipped_when_disabled(self):
        row = normalize_storage_record(
            {
                "source": "Polymarket",
                "slug": "no-raw-json",
                "question": "Will raw payload serialization be skipped?",
                "raw": {"large": "payload"},
            },
            store_raw_json=False,
        )
        self.assertIsNone(row["raw_json"])

    def test_pre_normalized_record_is_not_normalized_twice(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        record = normalize_storage_record(
            {
                "source": "Polymarket",
                "slug": "pre-normalized",
                "question": "Will the normalized record be written once?",
                "probability": 54,
                "volume24hr": 120000,
                "liquidity": 30000,
            },
            store_raw_json=False,
        )

        with patch(
            "pmn.storage.snapshots.normalize_storage_record",
            side_effect=AssertionError("record was normalized twice"),
        ):
            write_market_snapshot(
                conn,
                record,
                observed_at=iso(NOW),
                store_raw_json=False,
                store_history=False,
                normalized_record=True,
            )

        current = conn.execute(
            "SELECT probability, volume_24h FROM market_current_state WHERE market_id = ?",
            ("polymarket:pre-normalized",),
        ).fetchone()
        self.assertEqual(dict(current), {"probability": 54.0, "volume_24h": 120000.0})

    def test_current_state_is_written_without_snapshot_history_and_resists_old_retry(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        market = {
            "source": "Polymarket",
            "slug": "current-state-test",
            "question": "Will the current-state test pass?",
            "probability": 61,
            "volume24hr": 120000,
            "liquidity": 24000,
            "active": True,
            "closed": False,
            "archived": False,
        }
        newer = iso(NOW)
        older = iso(NOW - timedelta(hours=1))
        write_market_snapshot(conn, market, observed_at=newer, store_raw_json=False, store_history=False)
        stale = dict(market)
        stale["probability"] = 42
        write_market_snapshot(conn, stale, observed_at=older, store_raw_json=False, store_history=False)

        current = conn.execute(
            "SELECT probability, observed_at FROM market_current_state WHERE market_id = ?",
            ("polymarket:current-state-test",),
        ).fetchone()
        self.assertEqual(dict(current), {"probability": 61.0, "observed_at": newer})
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0], 0)
        rows = fetch_current_market_rows(conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["probability"], 61.0)
        selected = fetch_current_market_rows_for_ids(conn, {"polymarket:current-state-test", "missing"})
        self.assertEqual([row["market_id"] for row in selected], ["polymarket:current-state-test"])
        self.assertEqual([row["market_id"] for row in iter_current_market_rows(conn)], ["polymarket:current-state-test"])

    def test_frontend_rail_query_is_a_safe_activity_superset(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        rows = [
            ("certain", "Polymarket", 90, 25_000, 2_500),
            ("new", "polymarket", 50, 5_000, 5_000),
            ("asset", "Polymarket", 55, 5_000, 500),
            ("low-liquidity", "Polymarket", 55, 50_000, 499),
            ("near-settled", "Polymarket", 99, 50_000, 50_000),
            ("kalshi", "Kalshi", 55, 50_000, 50_000),
        ]
        for slug, source, probability, volume, liquidity in rows:
            write_market_snapshot(conn, {
                "source": source,
                "slug": slug,
                "question": f"Will {slug} qualify?",
                "probability": probability,
                "volume24hr": volume,
                "liquidity": liquidity,
                "active": True,
                "closed": False,
                "archived": False,
            }, observed_at=iso(NOW), store_raw_json=False, store_history=False)

        selected = {row["market_id"] for row in iter_frontend_rail_market_rows(conn)}

        self.assertEqual(selected, {
            "polymarket:certain",
            "polymarket:new",
            "polymarket:asset",
        })
        expected_indexes = {
            "idx_market_current_frontend_values",
        }
        self.assertEqual(ensure_frontend_rail_indexes(conn), expected_indexes)
        self.assertEqual(ensure_frontend_rail_indexes(conn), expected_indexes)
        present = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE '%frontend%'"
            )
        }
        self.assertTrue(expected_indexes.issubset(present))

    def test_frontend_rail_query_falls_back_when_index_creation_is_unavailable(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        write_market_snapshot(conn, {
            "source": "Polymarket",
            "slug": "fallback",
            "question": "Will fallback qualify?",
            "probability": 50,
            "volume24hr": 5_000,
            "liquidity": 500,
            "active": True,
            "closed": False,
            "archived": False,
        }, observed_at=iso(NOW), store_raw_json=False, store_history=False)
        conn.execute("DROP INDEX IF EXISTS idx_market_current_frontend_values")
        conn.set_authorizer(
            lambda action, *_: sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_CREATE_INDEX
            else sqlite3.SQLITE_OK
        )

        selected = list(iter_frontend_rail_market_rows(conn))

        self.assertEqual([row["market_id"] for row in selected], ["polymarket:fallback"])

    def test_event_seed_indexes_are_idempotent_and_match_query_plans(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        execute_schema(conn)
        expected = {
            "idx_market_current_frontend_values",
            "idx_market_current_event_seed_kalshi",
        }
        indexes = {
            row[1]
            for row in conn.execute("PRAGMA index_list(markets)").fetchall()
        } | {
            row[1]
            for row in conn.execute("PRAGMA index_list(market_current_state)").fetchall()
        }
        self.assertTrue(expected.issubset(indexes))

        polymarket_plan = " ".join(
            str(row["detail"])
            for row in conn.execute(
                """
                EXPLAIN QUERY PLAN
                SELECT market_id FROM market_current_state
                     INDEXED BY idx_market_current_frontend_values
                WHERE volume_24h >= 5000 AND liquidity >= 500
                  AND probability > 0 AND probability < 99
                ORDER BY volume_24h DESC, market_id
                LIMIT 20
                """
            )
        )
        kalshi_plan = " ".join(
            str(row["detail"])
            for row in conn.execute(
                """
                EXPLAIN QUERY PLAN
                SELECT market_id FROM market_current_state
                     INDEXED BY idx_market_current_event_seed_kalshi
                WHERE source IN ('Kalshi', 'kalshi')
                  AND MAX(
                    COALESCE(activity_value, volume_24h, 0),
                    COALESCE(top_of_book_depth_dollars, liquidity, 0)
                  ) >= 500
                  AND MAX(
                    COALESCE(activity_value, volume_24h, 0),
                    COALESCE(top_of_book_depth_dollars, liquidity, 0)
                  ) >= ?
                ORDER BY MAX(
                    COALESCE(activity_value, volume_24h, 0),
                    COALESCE(top_of_book_depth_dollars, liquidity, 0)
                ) DESC, market_id
                LIMIT 20
                """,
                (500,),
            )
        )

        self.assertIn("idx_market_current_frontend_values", polymarket_plan)
        self.assertIn("idx_market_current_event_seed_kalshi", kalshi_plan)

        for index in range(200):
            source = "Polymarket" if index < 140 else "Kalshi"
            market_id = f"event-seed-{index}"
            activity = 100_000 if index % 25 == 0 else 100
            conn.execute(
                """
                INSERT INTO markets (
                    market_id, source, question, status, first_seen_at, last_seen_at,
                    active, closed, archived
                ) VALUES (?, ?, 'Seed question?', 'active', ?, ?, 1, 0, 0)
                """,
                (market_id, source, iso(NOW), iso(NOW)),
            )
            conn.execute(
                """
                INSERT INTO market_current_state (
                    market_id, source, volume_24h, liquidity, activity_value,
                    top_of_book_depth_dollars, observed_at
                ) VALUES (?, ?, ?, 100, ?, ?, ?)
                """,
                (market_id, source, activity, activity, activity, iso(NOW)),
            )
        conn.execute("ANALYZE")

        joined_plan = " ".join(
            str(row["detail"])
            for row in conn.execute(
                """
                EXPLAIN QUERY PLAN
                SELECT m.market_id
                FROM market_current_state AS current
                     INDEXED BY idx_market_current_event_seed_kalshi
                INNER JOIN markets AS m ON m.market_id = current.market_id
                WHERE current.source IN ('Kalshi', 'kalshi')
                  AND MAX(
                      COALESCE(current.activity_value, current.volume_24h, 0),
                      COALESCE(current.top_of_book_depth_dollars, current.liquidity, 0)
                  ) >= 500
                  AND MAX(
                      COALESCE(current.activity_value, current.volume_24h, 0),
                      COALESCE(current.top_of_book_depth_dollars, current.liquidity, 0)
                  ) >= ?
                  AND m.source IN (?, ?)
                  AND m.active = 1 AND m.closed = 0 AND m.archived = 0
                ORDER BY MAX(
                    COALESCE(current.activity_value, current.volume_24h, 0),
                    COALESCE(current.top_of_book_depth_dollars, current.liquidity, 0)
                ) DESC, current.market_id
                LIMIT ?
                """,
                (5_000, "kalshi", "Kalshi", 20),
            )
        )
        self.assertIn("idx_market_current_event_seed_kalshi", joined_plan)
        self.assertIn("sqlite_autoindex_markets_1", joined_plan)

    def test_mark_stale_markets_for_source_deactivates_absent_old_markets_only(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        old_seen = iso(NOW - timedelta(days=3))
        recent_seen = iso(NOW - timedelta(hours=2))
        write_market_snapshot(conn, {
            "source": "Polymarket",
            "slug": "old-missing",
            "question": "Old missing market?",
            "probability": 50,
            "volume24hr": 100000,
            "liquidity": 10000,
            "raw": {"active": True, "closed": False, "archived": False},
        }, observed_at=old_seen, store_raw_json=False)
        write_market_snapshot(conn, {
            "source": "Polymarket",
            "slug": "recent-missing",
            "question": "Recent missing market?",
            "probability": 50,
            "volume24hr": 100000,
            "liquidity": 10000,
            "raw": {"active": True, "closed": False, "archived": False},
        }, observed_at=recent_seen, store_raw_json=False)
        write_market_snapshot(conn, {
            "source": "Polymarket",
            "slug": "seen-now",
            "question": "Seen current market?",
            "probability": 50,
            "volume24hr": 100000,
            "liquidity": 10000,
            "raw": {"active": True, "closed": False, "archived": False},
        }, observed_at=old_seen, store_raw_json=False)

        result = mark_stale_markets_for_source(
            conn,
            "Polymarket",
            seen_market_ids={"polymarket:seen-now"},
            seen_at=iso(NOW),
            grace_hours=24,
        )

        self.assertEqual(result["stale_markets"], 1)
        old = conn.execute("SELECT status, active, accepting_orders FROM markets WHERE market_id='polymarket:old-missing'").fetchone()
        recent = conn.execute("SELECT status, active FROM markets WHERE market_id='polymarket:recent-missing'").fetchone()
        seen = conn.execute("SELECT status, active FROM markets WHERE market_id='polymarket:seen-now'").fetchone()
        self.assertEqual(dict(old), {"status": "stale", "active": 0, "accepting_orders": 0})
        self.assertEqual(recent["status"], "active")
        self.assertEqual(seen["status"], "active")

    def test_job_normalize_reconciles_polymarket_records_without_market_id_field(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        execute_schema(conn)
        write_market_snapshot(conn, {
            "source": "Polymarket",
            "slug": "old-missing",
            "question": "Old missing market?",
            "probability": 50,
            "volume24hr": 100000,
            "liquidity": 10000,
            "raw": {"active": True, "closed": False, "archived": False},
        }, observed_at=iso(NOW - timedelta(days=3)), store_raw_json=False)
        payload = {"_meta": {"complete": True, "market_pages": 1}, "markets": [{
            "id": "seen-now",
            "slug": "seen-now",
            "question": "Seen current market?",
            "probability": 0.50,
            "volume24hr": 100000,
            "liquidity": 10000,
            "active": True,
            "closed": False,
            "archived": False,
        }]}

        result = job_normalize_and_store({
            "sources": ["polymarket"],
            "_source_payloads": {"polymarket": payload},
            "store_raw_json": False,
            "source_stale_grace_hours": 0,
        }, conn=conn)

        self.assertEqual(result["source_counts"]["polymarket"], 1)
        self.assertEqual(result["source_counts"].get("polymarket_stale_markets"), 1)
        old = conn.execute("SELECT status, active FROM markets WHERE market_id='polymarket:old-missing'").fetchone()
        seen = conn.execute("SELECT status, active FROM markets WHERE market_id='polymarket:seen-now'").fetchone()
        self.assertEqual(dict(old), {"status": "stale", "active": 0})
        self.assertEqual(seen["status"], "active")


if __name__ == "__main__":
    unittest.main()
