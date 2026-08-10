"""Tests for storage retention and VPS discipline."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.orchestrator.retention import (
    MAX_RETENTION_SECONDS_TOTAL,
    _retention_time_budget_seconds,
    cleanup_raw_archive,
    cleanup_snapshots,
    cleanup_hourly_rollups,
    cleanup_daily_rollups,
    cleanup_completed_scan_queue,
    cleanup_cold_markets,
    cleanup_inactive_signals,
    cleanup_market_tombstones,
    cleanup_market_window_scan_ledger,
    cleanup_movement_evidence,
    compact_signal_decision_json,
    run_retention,
    run_retention_if_due,
    storage_doctor,
)
from pmn.orchestrator.config import load_config
from pmn.storage.db import init_db
from scripts.record_retention_exit import record_exit


class TestRetention(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.conn = init_db(self.db_path)
        # Seed old and new snapshots
        for i in range(10):
            self.conn.execute(
                "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                (f"m{i}", "Poly", "Q?", "active", "2026-01-01T00:00:00Z", "2026-06-04T00:00:00Z"),
            )
            self.conn.execute(
                "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, observed_at) VALUES (?, ?, ?, ?, ?)",
                (f"snap_old_{i}", f"m{i}", "Poly", 50.0, "2026-05-01T00:00:00Z"),
            )
            self.conn.execute(
                "INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, observed_at) VALUES (?, ?, ?, ?, ?)",
                (f"snap_new_{i}", f"m{i}", "Poly", 55.0, "2026-06-04T00:00:00Z"),
            )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        os.close(self.db_fd)
        os.unlink(self.db_path)

    def test_cleanup_snapshots_deletes_old(self):
        result = cleanup_snapshots(self.conn, retention_days=7, dry_run=False)
        self.assertGreaterEqual(result["deleted_rows"], 10)
        remaining = self.conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0]
        self.assertEqual(remaining, 10)

    def test_cleanup_snapshots_dry_run(self):
        result = cleanup_snapshots(self.conn, retention_days=7, dry_run=True)
        self.assertGreaterEqual(result["deleted_rows"], 10)
        remaining = self.conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0]
        self.assertEqual(remaining, 20)

    def test_cleanup_snapshots_obeys_row_budget(self):
        result = cleanup_snapshots(
            self.conn,
            retention_days=7,
            dry_run=False,
            max_rows=3,
            batch_rows=2,
            max_seconds=60,
        )
        self.assertEqual(result["deleted_rows"], 3)
        self.assertTrue(result["row_limit_reached"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0], 17)

    def test_cleanup_obeys_expired_global_time_budget(self):
        result = cleanup_snapshots(
            self.conn,
            retention_days=7,
            dry_run=False,
            deadline_monotonic=0.0,
        )
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "global_time_budget_exhausted")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0], 20)

    def test_cleanup_raw_archive_disabled_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw" / "poly" / "2026-05-01"
            raw.mkdir(parents=True)
            (raw / "events.json").write_text("{}")
            result = cleanup_raw_archive(retention_days=7, dry_run=False, archive_dir=Path(tmp) / "raw")
            self.assertGreaterEqual(result["deleted"], 1)

    def test_cleanup_raw_archive_deletes_only_oldest_buckets_needed_for_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "raw" / "poly"
            today = datetime.now(timezone.utc).date()
            for age in (2, 1, 0):
                bucket = root / (today - timedelta(days=age)).isoformat()
                bucket.mkdir(parents=True)
                (bucket / "events.json").write_bytes(b"x" * 10)
            result = cleanup_raw_archive(
                retention_days=365,
                dry_run=False,
                archive_dir=Path(tmp) / "raw",
                max_bytes=20,
            )
            self.assertEqual(result["deleted"], 1)
            self.assertEqual(result["bytes_after"], 20)
            self.assertEqual(len(list(root.glob("*/events.json"))), 2)

    def test_storage_doctor_runs(self):
        doctor = storage_doctor()
        self.assertIn("estimated_daily_snapshot_mb", doctor)
        self.assertIn("recommendations", doctor)

    def test_idle_retention_runs_snapshot_plus_one_rotating_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "retention_state.json"
            result = run_retention({
                "db_path": self.db_path,
                "out_dir": tmp,
                "retention_state_path": str(state_path),
                "retention_cold_market_prune_enabled": True,
                "retention_max_rows_per_table": 10,
                "retention_batch_rows": 5,
                "retention_max_seconds_per_table": 5,
                "retention_max_seconds_total": 10,
                "retention_require_mysql_archive": False,
            }, dry_run=False)

        self.assertIn("snapshots", result)
        self.assertIn("cold_markets", result)
        self.assertNotIn("scan_ledger", result)
        self.assertNotIn("signal_decision_compaction", result)
        self.assertNotIn("inactive_signals", result)
        self.assertEqual(result["cold_markets"]["dry_run"], False)
        self.assertEqual(result["retention_control"]["attempted_tasks"], 2)
        self.assertEqual(result["retention_control"]["selected_task"], "cold_markets")
        self.assertEqual(result["retention_control"]["next_rotation_index"], 1)

    def test_known_cold_backlog_alternates_with_regular_rotation(self):
        common = {
            "db_path": self.db_path,
            "retention_max_rows_per_table": 10,
            "retention_batch_rows": 5,
            "retention_max_seconds_per_table": 5,
            "retention_max_seconds_total": 10,
            "retention_require_mysql_archive": False,
            "_retention_known_backlog": ["cold_markets"],
        }
        regular = run_retention({
            **common,
            "_retention_rotation_index": 1,
            "_retention_priority_turn": False,
        }, dry_run=True)
        priority = run_retention({
            **common,
            "_retention_rotation_index": regular["retention_control"]["next_rotation_index"],
            "_retention_priority_turn": regular["retention_control"]["next_priority_turn"],
        }, dry_run=True)

        self.assertEqual(regular["retention_control"]["selected_task"], "scan_ledger")
        self.assertTrue(regular["retention_control"]["next_priority_turn"])
        self.assertEqual(priority["retention_control"]["selected_task"], "cold_markets")
        self.assertFalse(priority["retention_control"]["next_priority_turn"])

    def test_idle_retention_unit_has_cycle_and_lock_guards(self):
        service = (REPO_ROOT / "systemd" / "pmn-retention.service").read_text(encoding="utf-8")
        timer = (REPO_ROOT / "systemd" / "pmn-retention.timer").read_text(encoding="utf-8")
        self.assertIn("EnvironmentFile=-/etc/pmn/pmn.env", service)
        self.assertIn("EnvironmentFile=-/etc/pmn/mysql.env", service)
        self.assertIn("ExecCondition=", service)
        self.assertIn("pmn-cycle.service", service)
        self.assertIn("ActiveState", service)
        self.assertIn("flock -n", service)
        self.assertIn("record_retention_exit.py", service)
        self.assertIn("OnUnitInactiveSec=2min", timer)
        self.assertIn("RandomizedDelaySec=15s", timer)

    def test_cycle_preflight_retention_gate_is_bounded_and_fail_open(self):
        gate = (REPO_ROOT / "ops" / "systemd" / "pmn-cycle-retention-gate.conf").read_text(encoding="utf-8")
        runner = (REPO_ROOT / "scripts" / "run_retention.py").read_text(encoding="utf-8")

        self.assertIn("ExecStartPre=-", gate)
        self.assertIn("flock -n", gate)
        self.assertIn("--pre-cycle", gate)
        self.assertIn('parser.add_argument(\n        "--pre-cycle"', runner)
        self.assertIn("pre_cycle_retention_error", runner)

    def test_retention_total_budget_is_hard_capped_at_45_seconds(self):
        self.assertEqual(MAX_RETENTION_SECONDS_TOTAL, 45.0)
        self.assertEqual(
            _retention_time_budget_seconds({"retention_max_seconds_total": 600}),
            45.0,
        )
        self.assertEqual(
            _retention_time_budget_seconds({"retention_max_seconds_total": 12}),
            12.0,
        )

    def test_skipped_retention_still_reports_storage_and_deferral_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "retention_state.json"
            state_path.write_text(json.dumps({
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "consecutive_deferrals": 0,
                "total_deferrals": 2,
            }))
            result = run_retention_if_due({
                "retention_enabled": True,
                "retention_interval_hours": 24,
                "retention_state_path": str(state_path),
                "db_path": self.db_path,
                "storage_db_budget_bytes": 6 * 1024 * 1024 * 1024,
            })

            self.assertEqual(result["status"], "skipped")
            self.assertEqual(result["total_deferrals"], 2)
            self.assertEqual(result["storage_metrics"]["status"], "ok")
            self.assertGreater(result["storage_metrics"]["page_count"], 0)

    def test_skipped_idle_check_refreshes_last_success_age_without_postponing_due_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "retention_state.json"
            completed_at = datetime.now(timezone.utc) - timedelta(hours=2)
            state_path.write_text(json.dumps({
                "completed_at": completed_at.isoformat(),
                "next_rotation_index": 4,
            }))

            result = run_retention_if_due({
                "retention_enabled": True,
                "retention_interval_hours": 24,
                "retention_state_path": str(state_path),
                "db_path": self.db_path,
            })
            persisted = json.loads(state_path.read_text(encoding="utf-8"))

            self.assertEqual(result["status"], "skipped")
            self.assertGreaterEqual(result["last_success_age_hours"], 1.99)
            self.assertLess(result["last_success_age_hours"], 2.1)
            self.assertEqual(persisted["completed_at"], completed_at.isoformat())
            self.assertEqual(persisted["next_rotation_index"], 4)
            self.assertEqual(
                persisted["last_success_age_hours"],
                result["last_success_age_hours"],
            )
            self.assertIn("last_success_age_observed_at", persisted)

    def test_config_defaults_vps_safe(self):
        cfg = load_config()
        self.assertFalse(cfg.get("store_raw_json"))
        self.assertFalse(cfg.get("archive_raw"))

    def test_cleanup_scan_ledger_preserves_recent_evidence(self):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(days=10)).isoformat().replace("+00:00", "Z")
        fresh = now.isoformat().replace("+00:00", "Z")
        for scan_id, checked_at in (("old", old), ("fresh", fresh)):
            self.conn.execute(
                "INSERT INTO market_window_scan_ledger (scan_id, market_id, window, eligible, checked_at, result_status) VALUES (?, ?, ?, ?, ?, ?)",
                (scan_id, "m0", "7d", 1, checked_at, "checked"),
            )
        self.conn.commit()
        result = cleanup_market_window_scan_ledger(self.conn, retention_days=7, dry_run=False)
        self.assertEqual(result["deleted_rows"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_window_scan_ledger").fetchone()[0], 1)

    def test_cleanup_scan_ledger_preserves_future_scheduled_checks(self):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(days=10)).isoformat().replace("+00:00", "Z")
        future = (now + timedelta(days=2)).isoformat().replace("+00:00", "Z")
        self.conn.execute(
            "INSERT INTO market_window_scan_ledger "
            "(scan_id, market_id, run_type, window, eligible, checked_at, next_check_at, result_status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("future-check", "m0", "lifecycle", "30d", 1, old, future, "checked"),
        )
        self.conn.commit()

        result = cleanup_market_window_scan_ledger(
            self.conn,
            success_hours=48,
            failure_days=7,
            dry_run=False,
        )

        self.assertEqual(result["deleted_rows"], 0)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM market_window_scan_ledger WHERE scan_id='future-check'"
            ).fetchone()[0],
            1,
        )

    def test_movement_evidence_compacts_then_deletes_archived_hot_copy(self):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(days=8)).isoformat().replace("+00:00", "Z")
        compact = (now - timedelta(days=2)).isoformat().replace("+00:00", "Z")
        fresh = now.isoformat().replace("+00:00", "Z")
        for evidence_id, checked_at in (("old", old), ("compact", compact), ("fresh", fresh)):
            self.conn.execute(
                "INSERT INTO movement_evidence "
                "(evidence_id, market_id, window, checked_at, raw_json) VALUES (?, ?, ?, ?, ?)",
                (evidence_id, "m0", "24h", checked_at, '{"large":"packet"}'),
            )
        self.conn.commit()

        result = cleanup_movement_evidence(
            self.conn,
            retention_days=7,
            raw_json_hours=24,
            dry_run=False,
            max_rows=20,
        )

        self.assertEqual(result["deleted_rows"], 1)
        self.assertEqual(result["compacted_rows"], 1)
        rows = dict(self.conn.execute("SELECT evidence_id, raw_json FROM movement_evidence"))
        self.assertIsNone(rows["compact"])
        self.assertEqual(rows["fresh"], '{"large":"packet"}')

    def test_tombstone_audit_trail_is_bounded(self):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(days=31)).isoformat().replace("+00:00", "Z")
        fresh = now.isoformat().replace("+00:00", "Z")
        for market_id, tombstoned_at in (("old-tomb", old), ("fresh-tomb", fresh)):
            self.conn.execute(
                "INSERT INTO market_tombstones "
                "(market_id, source, last_seen_at, tombstoned_at, reason) VALUES (?, ?, ?, ?, ?)",
                (market_id, "Poly", old, tombstoned_at, "test"),
            )
        self.conn.commit()

        result = cleanup_market_tombstones(self.conn, retention_days=30, dry_run=False)

        self.assertEqual(result["deleted_rows"], 1)
        remaining = {row[0] for row in self.conn.execute("SELECT market_id FROM market_tombstones")}
        self.assertEqual(remaining, {"fresh-tomb"})

    def test_retention_stops_before_sqlite_work_when_cycle_becomes_active(self):
        result = run_retention({
            "db_path": self.db_path,
            "retention_max_seconds_total": 10,
            "_retention_should_stop": lambda: True,
        }, dry_run=False)

        self.assertEqual(result["sqlite_prune"]["status"], "skipped")
        self.assertEqual(result["sqlite_prune"]["reason"], "production_cycle_active")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0], 20)

    def test_required_archive_disabled_defers_sqlite_pruning(self):
        result = run_retention({
            "db_path": self.db_path,
            "retention_require_mysql_archive": True,
        }, dry_run=False)

        self.assertEqual(result["sqlite_prune"]["status"], "skipped")
        self.assertEqual(result["sqlite_prune"]["reason"], "managed_mysql_archive_disabled")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0], 20)

    def test_abnormal_retention_exit_is_persisted_without_touching_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "retention_state.json"
            state_path.write_text(
                json.dumps({"completed_at": datetime.now(timezone.utc).isoformat()}),
                encoding="utf-8",
            )
            result = record_exit(
                service_result="timeout",
                exit_code="killed",
                exit_status="9",
                config={"retention_state_path": str(state_path), "out_dir": tmp},
            )
            state = json.loads(state_path.read_text(encoding="utf-8"))

        self.assertEqual(result["status"], "recorded")
        self.assertEqual(state["consecutive_process_failures"], 1)
        self.assertEqual(state["last_process_failure"]["service_result"], "timeout")

    def test_cleanup_completed_queue_never_removes_pending_work(self):
        old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat().replace("+00:00", "Z")
        for token, status in (("done-token", "done"), ("pending-token", "pending")):
            self.conn.execute(
                "INSERT INTO market_scan_queue (market_id, token_id, job_type, next_due_at, status, created_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("m0", token, "fetch_recent_candles", old, status, old, old if status == "done" else None),
            )
        self.conn.commit()
        result = cleanup_completed_scan_queue(self.conn, retention_days=3, dry_run=False)
        self.assertEqual(result["deleted_rows"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_scan_queue WHERE status='pending'").fetchone()[0], 1)

    def test_cleanup_signals_preserves_story_references_but_removes_stale_candidates(self):
        old = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat().replace("+00:00", "Z")
        for signal_id in ("referenced", "orphan"):
            self.conn.execute(
                "INSERT INTO signals (signal_id, market_id, trigger_type, detected_at, status) VALUES (?, ?, ?, ?, ?)",
                (signal_id, "m0", "price_move", old, "candidate"),
            )
        self.conn.execute(
            "INSERT INTO stories (story_id, signal_id, market_id, headline) VALUES (?, ?, ?, ?)",
            ("story-referenced", "referenced", "m0", "Kept"),
        )
        self.conn.commit()
        result = cleanup_inactive_signals(self.conn, retention_days=30, dry_run=False)
        self.assertEqual(result["deleted_rows"], 1)
        remaining = [row[0] for row in self.conn.execute("SELECT signal_id FROM signals ORDER BY signal_id")]
        self.assertEqual(remaining, ["referenced"])

    def test_signal_decision_compaction_preserves_durable_references(self):
        old = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat().replace("+00:00", "Z")
        for signal_id in ("compact", "keep"):
            self.conn.execute(
                "INSERT INTO signals (signal_id, market_id, trigger_type, detected_at, status, decision_json) VALUES (?, ?, ?, ?, ?, ?)",
                (signal_id, "m0", "price_move", old, "candidate", '{"large":"diagnostic"}'),
            )
        self.conn.execute(
            "INSERT INTO training_examples (example_id, market_id, signal_id, input_json, created_at) VALUES (?, ?, ?, ?, ?)",
            ("example-keep", "m0", "keep", "{}", old),
        )
        self.conn.commit()

        result = compact_signal_decision_json(self.conn, retention_hours=48, dry_run=False)

        self.assertEqual(result["compacted_rows"], 1)
        values = dict(self.conn.execute("SELECT signal_id, decision_json FROM signals"))
        self.assertIsNone(values["compact"])
        self.assertEqual(values["keep"], '{"large":"diagnostic"}')

    def test_scan_ledger_uses_short_success_and_longer_failure_retention(self):
        now = datetime.now(timezone.utc)
        old_success = (now - timedelta(days=3)).isoformat().replace("+00:00", "Z")
        retained_failure = (now - timedelta(days=3)).isoformat().replace("+00:00", "Z")
        expired_failure = (now - timedelta(days=8)).isoformat().replace("+00:00", "Z")
        for scan_id, market_id, checked_at, result_status in (
            ("success-old", "ledger-success", old_success, "checked"),
            ("failure-kept", "ledger-failure-kept", retained_failure, "provider_error"),
            ("failure-old", "ledger-failure-old", expired_failure, "provider_error"),
            ("public-old", "ledger-public", old_success, "checked"),
        ):
            self.conn.execute(
                "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                (market_id, "Poly", "Q?", "closed", old_success, old_success),
            )
            self.conn.execute(
                "INSERT INTO market_window_scan_ledger (scan_id, market_id, run_type, window, eligible, checked_at, result_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (scan_id, market_id, "lifecycle", "7d", 1, checked_at, result_status),
            )
        self.conn.execute(
            "INSERT INTO stories (story_id, market_id, headline, status) VALUES (?, ?, ?, ?)",
            ("story-public", "ledger-public", "Keep", "published"),
        )
        self.conn.commit()

        result = cleanup_market_window_scan_ledger(
            self.conn,
            success_hours=48,
            failure_days=7,
            dry_run=False,
        )

        self.assertEqual(result["deleted_rows"], 2)
        remaining = {row[0] for row in self.conn.execute("SELECT scan_id FROM market_window_scan_ledger")}
        self.assertTrue({"failure-kept", "public-old"}.issubset(remaining))
        self.assertFalse({"success-old", "failure-old"}.intersection(remaining))

    def test_scan_ledger_does_not_expand_story_protection_to_event_siblings(self):
        old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat().replace("+00:00", "Z")
        for market_id in ("ledger-public", "ledger-sibling"):
            self.conn.execute(
                "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at, event_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (market_id, "Poly", "Closed?", "closed", old, old, "ledger-event"),
            )
            self.conn.execute(
                "INSERT INTO event_markets (event_id, market_id, source, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                ("ledger-event", market_id, "Poly", old, old),
            )
            self.conn.execute(
                "INSERT INTO market_window_scan_ledger (scan_id, market_id, run_type, window, eligible, checked_at, result_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (f"scan-{market_id}", market_id, "lifecycle", "7d", 1, old, "checked"),
            )
        self.conn.execute(
            "INSERT INTO stories (story_id, market_id, headline, status) VALUES (?, ?, ?, ?)",
            ("ledger-story", "ledger-public", "Keep", "published"),
        )
        self.conn.commit()

        result = cleanup_market_window_scan_ledger(
            self.conn,
            success_hours=48,
            failure_days=7,
            dry_run=False,
        )

        self.assertEqual(result["deleted_rows"], 1)
        remaining = {row[0] for row in self.conn.execute("SELECT scan_id FROM market_window_scan_ledger")}
        self.assertIn("scan-ledger-public", remaining)
        self.assertNotIn("scan-ledger-sibling", remaining)

    def test_cold_market_pruning_tombstones_before_child_cache_cleanup(self):
        old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat().replace("+00:00", "Z")
        market_id = "expired-market"
        self.conn.execute(
            "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at, active, closed) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (market_id, "Kalshi", "Expired?", "closed", old, old, 0, 1),
        )
        self.conn.execute(
            "INSERT INTO market_snapshots (snapshot_id, market_id, source, observed_at) VALUES (?, ?, ?, ?)",
            ("expired-snapshot", market_id, "Kalshi", old),
        )
        self.conn.execute(
            "INSERT INTO market_current_state (market_id, source, observed_at) VALUES (?, ?, ?)",
            (market_id, "Kalshi", old),
        )
        self.conn.execute(
            "INSERT INTO market_scan_state (market_id, updated_at) VALUES (?, ?)",
            (market_id, old),
        )
        self.conn.execute(
            "INSERT INTO market_tokens (market_id, updated_at) VALUES (?, ?)",
            (market_id, old),
        )
        self.conn.execute(
            "INSERT INTO market_window_scan_ledger (scan_id, market_id, window, eligible, checked_at, result_status) VALUES (?, ?, ?, ?, ?, ?)",
            ("expired-ledger", market_id, "7d", 1, old, "checked"),
        )
        self.conn.execute(
            "INSERT INTO market_scan_queue (market_id, token_id, job_type, next_due_at, status, created_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (market_id, "token", "fetch_recent_candles", old, "done", old, old),
        )
        self.conn.execute(
            "INSERT INTO signals (signal_id, market_id, trigger_type, detected_at, status) VALUES (?, ?, ?, ?, ?)",
            ("expired-signal", market_id, "price_move", old, "candidate"),
        )
        self.conn.commit()

        result = cleanup_cold_markets(self.conn, retention_days=30, dry_run=False)

        self.assertGreaterEqual(result["deleted_rows"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM markets WHERE market_id=?", (market_id,)).fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_tombstones WHERE market_id=?", (market_id,)).fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM market_snapshots WHERE market_id=?", (market_id,)).fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM signals WHERE market_id=?", (market_id,)).fetchone()[0], 0)

    def test_cold_market_pruning_preserves_story_and_event_sibling_context(self):
        old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat().replace("+00:00", "Z")
        for market_id in ("published-market", "sibling-market"):
            self.conn.execute(
                "INSERT INTO markets (market_id, source, question, status, first_seen_at, last_seen_at, active, closed, event_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (market_id, "Poly", "Closed?", "closed", old, old, 0, 1, "event-1"),
            )
            self.conn.execute(
                "INSERT INTO event_markets (event_id, market_id, source, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                ("event-1", market_id, "Poly", old, old),
            )
        self.conn.execute(
            "INSERT INTO stories (story_id, market_id, headline, status) VALUES (?, ?, ?, ?)",
            ("published-story", "published-market", "Kept story", "published"),
        )
        self.conn.commit()

        result = cleanup_cold_markets(self.conn, retention_days=30, dry_run=False)

        self.assertEqual(result["deleted_rows"], 0)
        remaining = {row[0] for row in self.conn.execute("SELECT market_id FROM markets WHERE market_id IN ('published-market', 'sibling-market')")}
        self.assertEqual(remaining, {"published-market", "sibling-market"})


if __name__ == "__main__":
    unittest.main()
