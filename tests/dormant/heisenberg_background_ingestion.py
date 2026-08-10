from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.storage.db import execute_schema

NOW = datetime(2026, 6, 29, 12, 0, tzinfo=timezone.utc)


def make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    execute_schema(conn)
    return conn


def add_market(
    conn: sqlite3.Connection,
    market_id: str,
    *,
    token_id: str | None = "tok-yes",
    start: datetime | None = None,
    active: int = 1,
    closed: int = 0,
    volume: float = 100_000,
    liquidity: float = 25_000,
) -> None:
    start = start or (NOW - timedelta(days=40))
    conn.execute(
        """
        INSERT INTO markets (
            market_id, source, slug, question, category, url, first_seen_at, last_seen_at,
            status, yes_token_id, market_created_at, market_start_date, active, closed,
            archived, accepting_orders
        ) VALUES (?, 'Polymarket', ?, ?, 'WORLD', ?, ?, ?, 'active', ?, ?, ?, ?, ?, 0, 1)
        """,
        (
            market_id,
            market_id.replace("polymarket:", ""),
            f"Will {market_id} happen?",
            f"https://polymarket.com/event/{market_id.replace('polymarket:', '')}",
            start.isoformat().replace("+00:00", "Z"),
            NOW.isoformat().replace("+00:00", "Z"),
            token_id,
            start.isoformat().replace("+00:00", "Z"),
            start.isoformat().replace("+00:00", "Z"),
            active,
            closed,
        ),
    )
    conn.execute(
        """
        INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, volume_24h, liquidity, observed_at)
        VALUES (?, ?, 'Polymarket', 50, ?, ?, ?)
        """,
        (f"snap-{market_id}", market_id, volume, liquidity, NOW.isoformat().replace("+00:00", "Z")),
    )


class FakeClient:
    def __init__(self, *, available: bool = True, fail: bool = False) -> None:
        self.available = available
        self.fail = fail
        self.calls: list[dict] = []

    def is_available(self) -> bool:
        return self.available

    def fetch_polymarket_candlesticks(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise TimeoutError("simulated timeout")
        start = kwargs["start"]
        end = kwargs["end"]
        interval = kwargs["interval"]
        if interval == "1h":
            return [
                {"timestamp": (end - timedelta(hours=24)).isoformat().replace("+00:00", "Z"), "close": 0.40, "volume": 1000},
                {"timestamp": (end - timedelta(hours=8)).isoformat().replace("+00:00", "Z"), "close": 0.45, "volume": 1000},
                {"timestamp": (end - timedelta(hours=1)).isoformat().replace("+00:00", "Z"), "close": 0.48, "volume": 1000},
                {"timestamp": end.isoformat().replace("+00:00", "Z"), "close": 0.55, "volume": 1000},
            ]
        return [
            {"timestamp": (end - timedelta(days=30)).isoformat().replace("+00:00", "Z"), "close": 0.20, "volume": 1000},
            {"timestamp": (end - timedelta(days=7)).isoformat().replace("+00:00", "Z"), "close": 0.35, "volume": 1000},
            {"timestamp": end.isoformat().replace("+00:00", "Z"), "close": 0.55, "volume": 1000},
        ]


class HeisenbergBackgroundIngestionTests(unittest.TestCase):
    def test_schema_contains_two_candle_job_queue_and_window_state_tables(self):
        conn = make_conn()
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("price_candles", tables)
        self.assertIn("market_scan_queue", tables)
        self.assertIn("market_window_state", tables)
        self.assertIn("coverage_report", tables)

    def test_enqueue_uses_two_candle_job_types_not_five_window_jobs(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:full-age", token_id="tok-full")

        result = enqueue_due_jobs(conn, now=NOW)
        jobs = [dict(r) for r in conn.execute("SELECT job_type FROM market_scan_queue ORDER BY job_type")]

        self.assertEqual(result["enqueued"], 3)
        self.assertEqual({j["job_type"] for j in jobs}, {"fetch_recent_candles", "fetch_long_candles", "compute_variations"})
        self.assertNotIn("fetch_1h", {j["job_type"] for j in jobs})
        self.assertNotIn("fetch_30d", {j["job_type"] for j in jobs})

    def test_enqueue_does_not_duplicate_due_pending_jobs(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:pending", token_id="tok-pending")
        first = enqueue_due_jobs(conn, now=NOW)
        second = enqueue_due_jobs(conn, now=NOW + timedelta(minutes=20))
        jobs = [dict(r) for r in conn.execute("SELECT job_type, status FROM market_scan_queue ORDER BY job_type")]

        self.assertEqual(first["enqueued"], 3)
        self.assertEqual(second["enqueued"], 0)
        self.assertEqual(len(jobs), 3)
        self.assertTrue(all(job["status"] == "pending" for job in jobs))

    def test_enqueue_skips_markets_that_cannot_clear_any_owner_money_gate(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:too-small", token_id="tok-small", volume=9_999, liquidity=50_000)

        result = enqueue_due_jobs(conn, now=NOW)

        self.assertEqual(result["markets_seen"], 1)
        self.assertEqual(result["markets_history_eligible"], 0)
        self.assertEqual(result["skipped_not_money_qualified"], 1)
        self.assertEqual(result["enqueued"], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS count FROM market_scan_queue").fetchone()["count"], 0)

    def test_enqueue_removes_existing_pending_work_when_market_falls_below_money_gate(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:activity-dropped", token_id="tok-drop")
        enqueue_due_jobs(conn, now=NOW)
        conn.execute(
            "UPDATE market_snapshots SET volume_24h=1000, liquidity=100 WHERE market_id='polymarket:activity-dropped'"
        )

        result = enqueue_due_jobs(conn, now=NOW + timedelta(minutes=20))

        self.assertEqual(result["obsolete_pending_removed"], 3)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS count FROM market_scan_queue").fetchone()["count"], 0)

    def test_newer_done_job_does_not_hide_older_pending_job(self):
        from pmn.market_intel.heisenberg_ingestion import FETCH_RECENT, enqueue_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:pending-shadow", token_id="tok-shadow")
        old = NOW - timedelta(days=2)
        conn.execute(
            """
            INSERT INTO market_scan_queue (
                market_id, token_id, job_type, next_due_at, priority, status,
                attempts, created_at
            ) VALUES ('polymarket:pending-shadow', 'tok-shadow', ?, ?, 1, 'pending', 0, ?)
            """,
            (FETCH_RECENT, old.isoformat().replace("+00:00", "Z"), old.isoformat().replace("+00:00", "Z")),
        )
        conn.execute(
            """
            INSERT INTO market_scan_queue (
                market_id, token_id, job_type, next_due_at, priority, status,
                attempts, created_at, finished_at
            ) VALUES ('polymarket:pending-shadow', 'tok-shadow', ?, ?, 1, 'done', 0, ?, ?)
            """,
            (
                FETCH_RECENT,
                NOW.isoformat().replace("+00:00", "Z"),
                NOW.isoformat().replace("+00:00", "Z"),
                NOW.isoformat().replace("+00:00", "Z"),
            ),
        )

        enqueue_due_jobs(conn, now=NOW + timedelta(hours=8))
        pending = conn.execute(
            "SELECT COUNT(*) AS count FROM market_scan_queue WHERE job_type=? AND status='pending'",
            (FETCH_RECENT,),
        ).fetchone()["count"]
        self.assertEqual(pending, 1)

    def test_enqueue_removes_pending_jobs_for_inactive_markets(self):
        from pmn.market_intel.heisenberg_ingestion import FETCH_RECENT, enqueue_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:inactive-queue", token_id="tok-inactive", active=0)
        conn.execute(
            """
            INSERT INTO market_scan_queue (
                market_id, token_id, job_type, next_due_at, priority, status,
                attempts, created_at
            ) VALUES ('polymarket:inactive-queue', 'tok-inactive', ?, ?, 1, 'pending', 0, ?)
            """,
            (FETCH_RECENT, NOW.isoformat().replace("+00:00", "Z"), NOW.isoformat().replace("+00:00", "Z")),
        )

        result = enqueue_due_jobs(conn, now=NOW)
        self.assertEqual(result["obsolete_pending_removed"], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) AS count FROM market_scan_queue").fetchone()["count"], 0)

    def test_too_young_market_gets_window_state_skip_without_heisenberg_call(self):
        from pmn.market_intel.heisenberg_ingestion import compute_variations

        conn = make_conn()
        add_market(conn, "polymarket:young", token_id="tok-young", start=NOW - timedelta(hours=2))

        result = compute_variations(conn, now=NOW)
        rows = {r["window"]: dict(r) for r in conn.execute("SELECT * FROM market_window_state WHERE market_id='polymarket:young'")}

        self.assertEqual(result["markets_processed"], 1)
        self.assertEqual(rows["8h"]["skip_reason"], "too_young")
        self.assertEqual(rows["24h"]["skip_reason"], "too_young")
        self.assertEqual(rows["7d"]["skip_reason"], "too_young")
        self.assertEqual(rows["30d"]["skip_reason"], "too_young")

    def test_recent_and_long_candle_jobs_feed_local_variation_computation(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs, run_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:move", token_id="tok-move")
        enqueue_due_jobs(conn, now=NOW)

        result = run_due_jobs(conn, client=FakeClient(), now=NOW, limit=10)
        rows = {r["window"]: dict(r) for r in conn.execute("SELECT * FROM market_window_state WHERE market_id='polymarket:move'")}

        self.assertEqual(result["processed"], 3)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(rows["1h"]["provider"], "heisenberg")
        # The current price is the latest Gamma snapshot (50), while provider
        # candles supply only the historical baseline.
        self.assertAlmostEqual(rows["1h"]["delta_points"], 2.0)
        self.assertAlmostEqual(rows["8h"]["delta_points"], 5.0)
        self.assertAlmostEqual(rows["24h"]["delta_points"], 10.0)
        self.assertAlmostEqual(rows["7d"]["delta_points"], 15.0)
        self.assertAlmostEqual(rows["30d"]["delta_points"], 30.0)
        candle_count = conn.execute("SELECT count(*) c FROM price_candles").fetchone()["c"]
        self.assertEqual(candle_count, 7)

    def test_short_windows_fall_back_to_local_snapshots_when_recent_candles_are_missing(self):
        from pmn.market_intel.heisenberg_ingestion import compute_variations

        conn = make_conn()
        add_market(conn, "polymarket:local-short", token_id="tok-local")
        for hours_back, probability in [(1, 42), (8, 35), (24, 30)]:
            observed = NOW - timedelta(hours=hours_back)
            conn.execute(
                """
                INSERT INTO market_snapshots (snapshot_id, market_id, source, probability, volume_24h, liquidity, observed_at)
                VALUES (?, 'polymarket:local-short', 'Polymarket', ?, 100000, 25000, ?)
                """,
                (f"snap-local-{hours_back}", probability, observed.isoformat().replace("+00:00", "Z")),
            )

        compute_variations(conn, now=NOW)
        rows = {r["window"]: dict(r) for r in conn.execute("SELECT * FROM market_window_state WHERE market_id='polymarket:local-short'")}

        self.assertEqual(rows["1h"]["provider"], "local_cache")
        self.assertEqual(rows["8h"]["provider"], "local_cache")
        self.assertEqual(rows["24h"]["provider"], "local_cache")
        self.assertIsNone(rows["1h"]["skip_reason"])
        self.assertAlmostEqual(rows["1h"]["delta_points"], 8.0)
        self.assertAlmostEqual(rows["8h"]["delta_points"], 15.0)
        self.assertAlmostEqual(rows["24h"]["delta_points"], 20.0)

    def test_orchestrator_lifecycle_refreshes_cached_window_state_before_reporting(self):
        from pmn.orchestrator.jobs_gen2 import job_market_intel_lifecycle

        conn = make_conn()
        add_market(conn, "polymarket:cached-refresh", token_id="tok-refresh")
        now = datetime.now(timezone.utc).replace(microsecond=0)
        old = now - timedelta(hours=12)
        conn.execute(
            "UPDATE market_snapshots SET probability=48, observed_at=? WHERE market_id='polymarket:cached-refresh'",
            (now.isoformat().replace("+00:00", "Z"),),
        )
        for suffix, observed, probability in [
            ("prior", now - timedelta(hours=1), 40.0),
            ("current", now, 48.0),
        ]:
            conn.execute(
                """
                INSERT INTO price_candles (market_id, token_id, provider, interval, observed_at, probability, volume, fetched_at)
                VALUES ('polymarket:cached-refresh', 'tok-refresh', 'heisenberg', '1h', ?, ?, 1000, ?)
                """,
                (observed.isoformat().replace("+00:00", "Z"), probability, now.isoformat().replace("+00:00", "Z")),
            )
        conn.execute(
            """
            INSERT INTO market_window_state (
                market_id, token_id, window, is_eligible, checked_at,
                current_probability, previous_probability, delta_points,
                provider, confidence, is_public_candidate
            ) VALUES ('polymarket:cached-refresh', 'tok-refresh', '1h', 1, ?, 70, 40, 30, 'heisenberg', 'high', 1)
            """,
            (old.isoformat().replace("+00:00", "Z"),),
        )

        with tempfile.TemporaryDirectory() as out_dir:
            result = job_market_intel_lifecycle({"heisenberg_event_budget": 0, "out_dir": out_dir}, conn=conn)

        self.assertEqual(result["windows"]["1h"]["checked"], 1)
        self.assertEqual(result["windows"]["1h"]["skip_reasons"], {})
        self.assertEqual(result["windows"]["1h"]["providers"], {"heisenberg": 1})

    def test_heisenberg_candle_time_rows_are_stored(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs, run_due_jobs

        class CandleTimeClient(FakeClient):
            def fetch_polymarket_candlesticks(self, **kwargs):
                return [
                    {
                        "candle_time": kwargs["end"].isoformat().replace("+00:00", "Z"),
                        "close": "0.5200",
                        "volume": "8.64",
                        "token_id": kwargs["token_id"],
                    }
                ]

        conn = make_conn()
        add_market(conn, "polymarket:candle-time", token_id="tok-candle-time")
        enqueue_due_jobs(conn, now=NOW)
        conn.execute("DELETE FROM market_scan_queue WHERE job_type != 'fetch_recent_candles'")

        result = run_due_jobs(conn, client=CandleTimeClient(), now=NOW, limit=1)
        row = conn.execute("SELECT observed_at, probability, volume FROM price_candles WHERE token_id='tok-candle-time'").fetchone()

        self.assertEqual(result["failed"], 0)
        self.assertIsNotNone(row)
        self.assertEqual(row["observed_at"], NOW.isoformat().replace("+00:00", "Z"))
        self.assertAlmostEqual(row["probability"], 52.0)
        self.assertAlmostEqual(row["volume"], 8.64)

    def test_timeout_failure_uses_backoff_and_dead_after_five_attempts(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs, run_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:fail", token_id="tok-fail")
        enqueue_due_jobs(conn, now=NOW)
        conn.execute("DELETE FROM market_scan_queue WHERE job_type != 'fetch_recent_candles'")
        conn.execute("UPDATE market_scan_queue SET attempts=4")

        result = run_due_jobs(conn, client=FakeClient(fail=True), now=NOW, limit=1)
        row = conn.execute("SELECT status, attempts, last_error FROM market_scan_queue").fetchone()

        self.assertEqual(result["failed"], 1)
        self.assertEqual(row["status"], "dead")
        self.assertEqual(row["attempts"], 5)
        self.assertIn("simulated timeout", row["last_error"])

    def test_429_failure_honors_retry_after_and_does_not_mark_done(self):
        from pmn.history.heisenberg import HeisenbergAPIError
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs, parse_dt, run_due_jobs

        class RateLimitedClient(FakeClient):
            def fetch_polymarket_candlesticks(self, **kwargs):
                raise HeisenbergAPIError("HTTP Error 429: Too Many Requests", status_code=429, retry_after=30)

        conn = make_conn()
        add_market(conn, "polymarket:rate-limited", token_id="tok-rate-limited")
        enqueue_due_jobs(conn, now=NOW)
        conn.execute("DELETE FROM market_scan_queue WHERE job_type != 'fetch_recent_candles'")

        result = run_due_jobs(conn, client=RateLimitedClient(), now=NOW, limit=1)
        row = conn.execute("SELECT status, attempts, last_error, next_due_at FROM market_scan_queue").fetchone()

        self.assertEqual(result["failed"], 1)
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["attempts"], 1)
        self.assertIn("429", row["last_error"])
        self.assertEqual(parse_dt(row["next_due_at"]), NOW + timedelta(seconds=30))

    def test_coverage_report_and_artifacts_are_written_from_window_state(self):
        from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs, run_due_jobs, write_precomputed_artifacts

        conn = make_conn()
        add_market(conn, "polymarket:move", token_id="tok-move")
        enqueue_due_jobs(conn, now=NOW)
        run_due_jobs(conn, client=FakeClient(), now=NOW, limit=10)

        with tempfile.TemporaryDirectory() as tmp:
            paths = write_precomputed_artifacts(conn, out_dir=tmp, now=NOW)
            coverage = json.loads(Path(paths["coverage"]).read_text())
            moves = json.loads(Path(paths["live_moves"]).read_text())

        self.assertEqual(coverage["by_window"]["1h"]["checked_heisenberg"], 1)
        self.assertEqual(coverage["by_window"]["1h"]["state_rows"], 1)
        self.assertEqual(coverage["by_window"]["1h"]["unchecked_markets"], 0)
        self.assertGreaterEqual(coverage["by_window"]["30d"]["public_candidates"], 1)
        self.assertGreaterEqual(len(moves["liveMoves"]), 1)

    def test_coverage_report_ignores_stale_window_state_rows(self):
        from pmn.market_intel.heisenberg_ingestion import compute_variations, write_coverage_report

        conn = make_conn()
        add_market(conn, "polymarket:active", token_id="tok-active")
        add_market(conn, "polymarket:stale", token_id="tok-stale", active=0)
        # Active market gets real computed state; stale market simulates leftover
        # production state from a market no longer active in the Gamma universe.
        compute_variations(conn, now=NOW, market_ids=["polymarket:active"])
        conn.execute(
            """
            INSERT INTO market_window_state (
                market_id, token_id, window, is_eligible, checked_at,
                current_probability, previous_probability, delta_points,
                provider, confidence, is_public_candidate
            ) VALUES ('polymarket:stale', 'tok-stale', '1h', 1, ?, 90, 50, 40, 'heisenberg', 'high', 1)
            """,
            (NOW.isoformat().replace("+00:00", "Z"),),
        )
        report = write_coverage_report(conn, now=NOW)
        self.assertEqual(report["total_active_markets"], 1)
        self.assertEqual(report["by_window"]["1h"]["state_rows"], 1)
        self.assertLessEqual(report["by_window"]["1h"]["processed_pct_active"], 100.0)

    def test_run_due_jobs_recovers_abandoned_running_job(self):
        from pmn.market_intel.heisenberg_ingestion import FETCH_RECENT, run_due_jobs

        conn = make_conn()
        add_market(conn, "polymarket:recover", token_id="tok-recover")
        old = (NOW - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
        conn.execute(
            """
            INSERT INTO market_scan_queue (market_id, token_id, job_type, next_due_at, priority, status, attempts, created_at, last_run_at)
            VALUES ('polymarket:recover', 'tok-recover', ?, ?, 1, 'running', 1, ?, ?)
            """,
            (FETCH_RECENT, old, old, old),
        )
        result = run_due_jobs(conn, client=FakeClient(), now=NOW, limit=1)
        row = conn.execute("SELECT status, last_error FROM market_scan_queue WHERE market_id='polymarket:recover'").fetchone()
        self.assertEqual(result["recovered_stale_running"], 1)
        self.assertEqual(row["status"], "done")


if __name__ == "__main__":
    unittest.main()
