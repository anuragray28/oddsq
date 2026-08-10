from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pmn.operator.cycle_telemetry import (
    _retention_snapshot,
    _storage_growth_snapshot,
    collect_resource_snapshot,
    sqlite_storage_snapshot,
)


class CycleResourceTelemetryTests(unittest.TestCase):
    def test_sqlite_snapshot_reports_pages_files_and_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE sample (value TEXT)")
            conn.executemany("INSERT INTO sample VALUES (?)", [("x" * 1000,) for _ in range(20)])
            conn.commit()
            conn.close()

            report = sqlite_storage_snapshot(db_path, storage_budget_bytes=1024 * 1024)

            self.assertEqual(report["status"], "ok")
            self.assertGreater(report["db_bytes"], 0)
            self.assertGreater(report["page_count"], 0)
            self.assertGreater(report["page_size"], 0)
            self.assertIsNotNone(report["reusable_ratio"])
            self.assertIsNotNone(report["storage_budget_ratio"])

    def test_cycle_snapshot_calculates_swap_delta_and_headroom(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            sqlite3.connect(db_path).close()
            start = collect_resource_snapshot(db_path=db_path, out_dir=tmp)
            report = collect_resource_snapshot(
                db_path=db_path,
                out_dir=tmp,
                cycle_interval_seconds=3600,
                cycle_duration_seconds=2400,
                starting_snapshot=start,
                retention_outcome={"status": "skipped", "next_due_at": "2026-08-06T18:47:33Z"},
            )

            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["cycle"]["headroom_seconds"], 1200.0)
            self.assertFalse(report["cycle"]["over_interval"])
            self.assertEqual(report["retention"]["status"], "skipped")
            self.assertIn("peak_rss_bytes", report["process"])

    def test_storage_growth_snapshot_projects_daily_slope_without_acting(self):
        gib = 1024 ** 3
        report = _storage_growth_snapshot(
            {
                "db_bytes": 2 * gib,
                "wal_bytes": 0,
                "storage_budget_bytes": 6 * gib,
            },
            {"sqlite": {"db_bytes": 2 * gib - 16 * 1024 ** 2, "wal_bytes": 0}},
            duration_seconds=3600,
        )

        self.assertEqual(report["growth_bytes"], 16 * 1024 ** 2)
        self.assertEqual(report["projected_24h_bytes"], 384 * 1024 ** 2)
        self.assertEqual(report["growth_status"], "warn")
        self.assertGreater(report["projected_days_to_budget"], 10)

    def test_resource_snapshot_recomputes_retention_age_from_completed_at(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            sqlite3.connect(db_path).close()
            state_path = Path(tmp) / "retention_state.json"
            completed_at = datetime.now(timezone.utc) - timedelta(hours=2)
            state_path.write_text(json.dumps({
                "completed_at": completed_at.isoformat().replace("+00:00", "Z"),
                "last_success_age_hours": 0.0,
            }), encoding="utf-8")

            report = collect_resource_snapshot(
                db_path=db_path,
                out_dir=tmp,
                retention_state_path=state_path,
            )

            self.assertGreaterEqual(report["retention"]["last_success_age_hours"], 1.99)
            self.assertLess(report["retention"]["last_success_age_hours"], 2.1)

    def test_retention_age_is_timezone_safe_and_clamps_future_clock_skew(self):
        observed_at = datetime(2026, 8, 8, 12, 0, tzinfo=timezone.utc)
        offset_completion = "2026-08-08T12:30:00+05:30"
        snapshot = _retention_snapshot(
            {"completed_at": offset_completion, "last_success_age_hours": 0.0},
            None,
            now=observed_at,
        )
        future = _retention_snapshot(
            {"completed_at": "2026-08-08T13:00:00Z", "last_success_age_hours": 9.0},
            None,
            now=observed_at,
        )

        self.assertEqual(snapshot["last_success_age_hours"], 5.0)
        self.assertEqual(future["last_success_age_hours"], 0.0)

    def test_retention_age_falls_back_to_stored_value_without_completion_time(self):
        snapshot = _retention_snapshot(
            {"last_success_age_hours": 7.25},
            None,
            now=datetime(2026, 8, 8, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(snapshot["last_success_age_hours"], 7.25)


if __name__ == "__main__":
    unittest.main()
