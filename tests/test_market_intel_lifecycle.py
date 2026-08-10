import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from pmn.editorial.movement_policy import WINDOW_GATES, is_public_movement
from pmn.history.provider import WINDOW_OFFSETS
from pmn.newsroom.lifecycle import archive_stale_stories
from pmn.market_intel.kalshi_lifecycle import _latest_rows as _latest_kalshi_rows
from pmn.signals.delta import compute_all_deltas
from pmn.storage.db import init_db
from pmn.storage.snapshots import write_market_snapshot


NOW = datetime(2026, 6, 21, 12, 0, tzinfo=timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class MarketIntelLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "pmn.db"
        self.conn = init_db(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _record(self, market_id="poly:m1", raw=None, **overrides):
        raw = raw or {}
        item = {
            "source": "Polymarket",
            "slug": market_id.split(":", 1)[1],
            "question": "Will this test market resolve Yes?",
            "category": "World",
            "url": "https://polymarket.com/event/test-market",
            "probability": overrides.pop("probability", 60),
            "volume24h": overrides.pop("volume24h", 100_000),
            "liquidity": overrides.pop("liquidity", 50_000),
            "raw": raw,
        }
        item.update(overrides)
        return item

    def test_schema_has_market_scan_state_and_window_ledger(self):
        tables = {row["name"] for row in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("market_scan_state", tables)
        self.assertIn("market_window_scan_ledger", tables)

        state_cols = {row["name"] for row in self.conn.execute("PRAGMA table_info(market_scan_state)")}
        self.assertIn("first_history_scan_at", state_cols)
        self.assertIn("last_checked_30d_at", state_cols)
        self.assertIn("next_checked_30d_at", state_cols)

        ledger_cols = {row["name"] for row in self.conn.execute("PRAGMA table_info(market_window_scan_ledger)")}
        for col in ("window", "eligible", "provider", "result_status", "skip_reason", "next_check_at"):
            self.assertIn(col, ledger_cols)

    def test_kalshi_hot_working_set_uses_normalized_current_state(self):
        observed_at = iso(NOW)
        self.conn.execute(
            """
            INSERT INTO markets (
                market_id, source, source_market_id, slug, question, category,
                first_seen_at, last_seen_at, status, raw_json, market_created_at,
                market_start_date, active, closed, archived, accepting_orders
            ) VALUES (?, 'Kalshi', ?, ?, ?, 'POLITICS', ?, ?, 'active', ?, ?, ?, 1, 0, 0, 1)
            """,
            (
                "kalshi:TEST-26",
                "TEST-26",
                "test-26",
                "Will the test contract resolve Yes?",
                observed_at,
                observed_at,
                json.dumps({"volume_24h_fp": 999999, "_oddsq_kalshi": {"top_of_book_depth_dollars": 999999}}),
                observed_at,
                observed_at,
            ),
        )
        self.conn.execute(
            """
            INSERT INTO market_current_state (
                market_id, source, probability, volume_24h, liquidity,
                activity_value, activity_unit, top_of_book_depth_dollars,
                liquidity_method, updated_at, observed_at, raw_json
            ) VALUES (?, 'Kalshi', 61, 800, 2500, 800, 'contracts', 2500,
                      'top_of_book_bid_notional', ?, ?, '{}')
            """,
            ("kalshi:TEST-26", observed_at, observed_at),
        )
        self.conn.commit()

        rows = _latest_kalshi_rows(self.conn)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ticker"], "TEST-26")
        self.assertEqual(rows[0]["current_probability"], 0.61)
        self.assertEqual(rows[0]["contracts_24h"], 800)
        self.assertEqual(rows[0]["snapshot_depth"], 2500)
        self.assertNotIn("raw_json", rows[0])

    def test_storage_keeps_market_lifecycle_metadata_without_raw_json(self):
        write_market_snapshot(
            self.conn,
            self._record(
                raw={
                    "createdAt": "2026-05-01T00:00:00Z",
                    "startDate": "2026-05-02T00:00:00Z",
                    "endDate": "2026-12-31T00:00:00Z",
                    "closed": False,
                    "archived": False,
                    "active": True,
                    "acceptingOrders": True,
                    "oneWeekPriceChange": 0.12,
                    "oneMonthPriceChange": -0.23,
                    "oneHourPriceChange": 0.06,
                    "oneDayPriceChange": -0.11,
                    "volume1wk": 123456,
                    "volume1mo": 234567,
                }
            ),
            observed_at=iso(NOW),
            store_raw_json=False,
        )
        row = self.conn.execute("SELECT * FROM markets WHERE market_id = 'polymarket:m1'").fetchone()
        self.assertIsNone(row["raw_json"])
        self.assertEqual(row["market_created_at"], "2026-05-01T00:00:00Z")
        self.assertEqual(row["market_start_date"], "2026-05-02T00:00:00Z")
        self.assertEqual(row["market_end_date"], "2026-12-31T00:00:00Z")
        self.assertEqual(row["active"], 1)
        self.assertEqual(row["closed"], 0)
        self.assertEqual(row["archived"], 0)
        self.assertAlmostEqual(row["source_one_week_price_change"], 0.12)
        self.assertAlmostEqual(row["source_one_month_price_change"], -0.23)
        self.assertAlmostEqual(row["source_one_hour_price_change"], 0.06)
        self.assertAlmostEqual(row["source_one_day_price_change"], -0.11)
        self.assertEqual(row["source_volume_1wk"], 123456)
        self.assertEqual(row["source_volume_1mo"], 234567)

    def test_lifecycle_cursor_excludes_retained_raw_json(self):
        from pmn.market_intel.lifecycle import _iter_latest_market_rows

        write_market_snapshot(
            self.conn,
            self._record(
                raw={
                    "active": True,
                    "yesTokenId": "yes-1",
                    "unused_blob": "x" * 100_000,
                }
            ),
            observed_at=iso(NOW),
            store_raw_json=True,
        )

        [row] = list(_iter_latest_market_rows(self.conn))
        self.assertNotIn("raw_json", row)
        self.assertEqual(row["market_id"], "polymarket:m1")

    def test_official_6h_window_is_detectable_and_public(self):
        self.assertIn("6h", WINDOW_OFFSETS)
        self.assertIn("6h", WINDOW_GATES)
        write_market_snapshot(self.conn, self._record(probability=40), observed_at=iso(NOW - timedelta(hours=6)), store_raw_json=False)
        write_market_snapshot(self.conn, self._record(probability=48), observed_at=iso(NOW), store_raw_json=False)
        deltas = compute_all_deltas(self.conn, windows=["6h"])
        self.assertEqual(len(deltas), 1)
        self.assertEqual(deltas[0]["delta_points"], 8)
        self.assertTrue(is_public_movement(deltas[0]))

    def test_owner_liquidity_floors_are_enforced_by_official_window(self):
        expected = {
            "1h": (10_000, 1_000),
            "6h": (15_000, 1_500),
            "24h": (25_000, 2_500),
            "7d": (50_000, 5_000),
            "30d": (100_000, 10_000),
        }
        for window, (volume, liquidity) in expected.items():
            self.assertEqual(WINDOW_GATES[window].min_volume, volume, window)
            self.assertEqual(WINDOW_GATES[window].min_liquidity, liquidity, window)

    def test_market_lifecycle_records_checked_or_skipped_for_official_windows(self):
        from pmn.market_intel.lifecycle import OFFICIAL_WINDOWS, run_market_intel_lifecycle

        write_market_snapshot(
            self.conn,
            self._record(
                raw={
                    "createdAt": iso(NOW - timedelta(days=40)),
                    "startDate": iso(NOW - timedelta(days=40)),
                    "oneWeekPriceChange": 0.15,
                    "oneMonthPriceChange": 0.25,
                    "oneHourPriceChange": 0.06,
                    "oneDayPriceChange": 0.12,
                    "volume1wk": 200_000,
                    "volume1mo": 300_000,
                    "closed": False,
                    "archived": False,
                    "active": True,
                },
                probability=70,
            ),
            observed_at=iso(NOW),
            store_raw_json=False,
        )
        write_market_snapshot(
            self.conn,
            self._record("poly:young", raw={"createdAt": iso(NOW - timedelta(hours=2)), "startDate": iso(NOW - timedelta(hours=2))}),
            observed_at=iso(NOW),
            store_raw_json=False,
        )
        report = run_market_intel_lifecycle(self.conn, now=NOW, heisenberg_budget=0)
        self.assertEqual(set(report["windows"].keys()), set(OFFICIAL_WINDOWS))
        rows = self.conn.execute("SELECT market_id, window, result_status, provider, skip_reason FROM market_window_scan_ledger").fetchall()
        by_key = {(r["market_id"], r["window"]): dict(r) for r in rows}
        self.assertEqual(by_key[("polymarket:m1", "1h")]["provider"], "polymarket_cached_fields")
        self.assertEqual(by_key[("polymarket:m1", "24h")]["provider"], "polymarket_cached_fields")
        self.assertEqual(by_key[("polymarket:m1", "7d")]["provider"], "polymarket_cached_fields")
        self.assertEqual(by_key[("polymarket:m1", "30d")]["provider"], "polymarket_cached_fields")
        self.assertEqual(report["windows"]["7d"]["checked"], 1)
        self.assertEqual(report["windows"]["30d"]["checked"], 1)
        self.assertEqual(by_key[("polymarket:young", "30d")]["result_status"], "skipped")
        self.assertEqual(by_key[("polymarket:young", "30d")]["skip_reason"], "too_young")

    def test_lifecycle_ledger_updates_in_place_across_cycles(self):
        from pmn.market_intel.lifecycle import run_market_intel_lifecycle

        write_market_snapshot(
            self.conn,
            self._record(
                raw={
                    "createdAt": iso(NOW - timedelta(days=40)),
                    "startDate": iso(NOW - timedelta(days=40)),
                    "oneHourPriceChange": 0.06,
                    "oneDayPriceChange": 0.12,
                    "oneWeekPriceChange": 0.15,
                    "oneMonthPriceChange": 0.25,
                },
                probability=70,
            ),
            observed_at=iso(NOW),
            store_raw_json=False,
        )
        run_market_intel_lifecycle(self.conn, now=NOW, six_hour_max_candidates=1)
        first_count = self.conn.execute(
            "SELECT COUNT(*) FROM market_window_scan_ledger WHERE run_type='lifecycle'"
        ).fetchone()[0]
        later = NOW + timedelta(hours=1)
        run_market_intel_lifecycle(self.conn, now=later, six_hour_max_candidates=1)
        rows = self.conn.execute(
            "SELECT first_checked_at, checked_at FROM market_window_scan_ledger WHERE run_type='lifecycle'"
        ).fetchall()

        self.assertEqual(len(rows), first_count)
        self.assertTrue(rows)
        self.assertTrue(all(row["checked_at"] == iso(later) for row in rows))
        self.assertTrue(all(row["first_checked_at"] == iso(NOW) for row in rows))

    def test_lifecycle_report_has_zero_heisenberg_requests(self):
        from pmn.market_intel.lifecycle import run_market_intel_lifecycle

        write_market_snapshot(
            self.conn,
            self._record(
                raw={
                    "createdAt": iso(NOW - timedelta(days=40)),
                    "startDate": iso(NOW - timedelta(days=40)),
                    "closed": False,
                    "archived": False,
                    "active": True,
                },
                probability=70,
                volume24h=200_000,
                liquidity=80_000,
            ),
            observed_at=iso(NOW),
            store_raw_json=False,
        )
        report = run_market_intel_lifecycle(self.conn, now=NOW, heisenberg_budget=0)
        self.assertFalse(report.get("heisenberg_enabled", True))
        self.assertEqual(report.get("heisenberg_requests", -1), 0)
        self.assertEqual(report.get("history_provider"), "polymarket_native_plus_clob_six_hour")

    def test_six_hour_default_evaluates_every_prefiltered_market(self):
        from pmn.market_intel.lifecycle import run_market_intel_lifecycle

        rows = [
            {
                "market_id": f"polymarket:market-{index}",
                "source": "Polymarket",
                "yes_token_id": f"yes-{index}",
                "probability": 60.0,
                "volume_24h": 100_000.0,
                "liquidity": 50_000.0,
                "market_start_date": iso(NOW - timedelta(days=2)),
                "market_created_at": iso(NOW - timedelta(days=2)),
                "first_seen_at": iso(NOW - timedelta(days=2)),
                "active": 1,
                "closed": 0,
                "archived": 0,
                "status": "active",
            }
            for index in range(161)
        ]
        captured = []

        def fake_six_hour_moves(candidates, **_kwargs):
            captured.extend(candidates)
            return {
                row["market_id"]: {
                    "provider": "polymarket_clob_history",
                    "current_probability": 60.0,
                    "previous_probability": 50.0,
                    "delta_points": 10.0,
                    "volume_window": 100_000.0,
                }
                for row in candidates
            }, {"requests": len(candidates), "failed_or_missing": 0, "concurrency": 4}

        with (
            patch("pmn.market_intel.lifecycle._latest_market_rows", return_value=rows),
            patch("pmn.market_intel.lifecycle.six_hour_moves", side_effect=fake_six_hour_moves),
            patch("pmn.market_intel.lifecycle._insert_ledger"),
            patch("pmn.market_intel.lifecycle._upsert_scan_state"),
        ):
            report = run_market_intel_lifecycle(self.conn, now=NOW)

        self.assertEqual(len(captured), 161)
        self.assertEqual(report["six_hour"]["prefiltered_candidates"], 161)
        self.assertEqual(report["six_hour"]["selected_candidates"], 161)
        self.assertEqual(report["six_hour"]["truncated_candidates"], 0)
        self.assertTrue(report["six_hour"]["selection_complete"])
        self.assertEqual(report["windows"]["6h"]["checked"], 161)

    def test_explicit_six_hour_diagnostic_cap_is_visible_not_missing_history(self):
        from pmn.market_intel.lifecycle import run_market_intel_lifecycle

        rows = [
            {
                "market_id": f"polymarket:market-{index}",
                "source": "Polymarket",
                "yes_token_id": f"yes-{index}",
                "probability": 60.0,
                "volume_24h": 100_000.0,
                "liquidity": 50_000.0,
                "market_start_date": iso(NOW - timedelta(days=2)),
                "market_created_at": iso(NOW - timedelta(days=2)),
                "first_seen_at": iso(NOW - timedelta(days=2)),
                "active": 1,
                "closed": 0,
                "archived": 0,
                "status": "active",
            }
            for index in range(3)
        ]

        def fake_six_hour_moves(candidates, **_kwargs):
            return {
                row["market_id"]: {
                    "provider": "polymarket_clob_history",
                    "current_probability": 60.0,
                    "previous_probability": 50.0,
                    "delta_points": 10.0,
                    "volume_window": 100_000.0,
                }
                for row in candidates
            }, {"requests": len(candidates), "failed_or_missing": 0, "concurrency": 1}

        with (
            patch("pmn.market_intel.lifecycle._latest_market_rows", return_value=rows),
            patch("pmn.market_intel.lifecycle.six_hour_moves", side_effect=fake_six_hour_moves),
            patch("pmn.market_intel.lifecycle._insert_ledger") as ledger,
            patch("pmn.market_intel.lifecycle._upsert_scan_state"),
        ):
            report = run_market_intel_lifecycle(
                self.conn,
                now=NOW,
                six_hour_max_candidates=2,
            )

        self.assertEqual(report["six_hour"]["selected_candidates"], 2)
        self.assertEqual(report["six_hour"]["truncated_candidates"], 1)
        self.assertFalse(report["six_hour"]["selection_complete"])
        six_hour_skips = [
            call.kwargs.get("skip_reason")
            for call in ledger.call_args_list
            if call.kwargs.get("window") == "6h" and call.kwargs.get("result_status") == "skipped"
        ]
        self.assertEqual(six_hour_skips, ["six_hour_not_evaluated_by_explicit_cap"])
        self.assertNotIn("six_hour_history_unavailable", six_hour_skips)

    def test_six_hour_history_stops_between_bounded_waves_at_deadline(self):
        from pmn.market_intel.lifecycle import _bounded_six_hour_moves

        rows = [
            {"market_id": f"polymarket:m-{index}", "yes_token_id": f"yes-{index}"}
            for index in range(45)
        ]
        clock = [0.0]

        def fake_six_hour_moves(candidates, **_kwargs):
            clock[0] = 101.0
            return {
                row["market_id"]: {
                    "provider": "polymarket_clob_history",
                    "current_probability": 60.0,
                    "previous_probability": 50.0,
                    "delta_points": 10.0,
                }
                for row in candidates
            }, {
                "requests": 1, "unique_tokens": len(candidates), "deduplicated_rows": 0,
                "batches": 1, "failed_or_missing": 0, "not_attempted": 0,
            }

        with (
            patch("pmn.market_intel.lifecycle.time.monotonic", side_effect=lambda: clock[0]),
            patch("pmn.market_intel.lifecycle.six_hour_moves", side_effect=fake_six_hour_moves),
        ):
            moves, telemetry = _bounded_six_hour_moves(
                rows,
                observed_at=NOW,
                concurrency=1,
                request_timeout_seconds=12,
                retries=1,
                failure_circuit_threshold=8,
                deadline_monotonic=100.0,
            )

        self.assertEqual(telemetry["waves"], 1)
        self.assertTrue(telemetry["deadline_exhausted"])
        self.assertEqual(telemetry["not_attempted"], 25)
        self.assertEqual(moves["polymarket:m-20"]["reason"], "six_hour_runtime_budget_exhausted")


if __name__ == "__main__":
    unittest.main()
