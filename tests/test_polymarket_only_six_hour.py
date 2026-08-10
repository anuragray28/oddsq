from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from pmn.history.polymarket_clob import PolymarketHistoryError, six_hour_move, six_hour_moves


NOW = datetime(2026, 7, 12, 12, 0, tzinfo=timezone.utc)


class PolymarketOnlySixHourTests(unittest.TestCase):
    def _row(self, **extra):
        row = {"market_id": "polymarket:one", "yes_token_id": "yes-token", "probability": 64}
        row.update(extra)
        return row

    @patch("pmn.history.polymarket_clob.fetch_history")
    def test_uses_yes_token_and_nearest_valid_baseline(self, fetch):
        target = NOW - timedelta(hours=6)
        fetch.return_value = [
            {"t": int((target - timedelta(minutes=30)).timestamp()), "p": "0.52"},
            {"t": int((target + timedelta(minutes=5)).timestamp()), "p": "0.55"},
        ]
        move = six_hour_move(self._row(), observed_at=NOW)
        self.assertEqual(move["token_id"], "yes-token")
        self.assertEqual(move["previous_probability"], 55)
        self.assertEqual(move["delta_points"], 9)
        self.assertEqual(move["provider"], "polymarket_clob_history")

    @patch("pmn.history.polymarket_clob.fetch_history", return_value=[])
    def test_missing_baseline_is_not_converted_to_zero(self, _fetch):
        result = six_hour_move(self._row(), observed_at=NOW)
        self.assertTrue(result["unavailable"])
        self.assertEqual(result["reason"], "no_acceptable_six_hour_baseline")

    @patch("pmn.history.polymarket_clob.fetch_history_batch")
    def test_batch_is_bounded_and_keeps_per_market_results(self, fetch):
        def response(tokens, *_args, **_kwargs):
            return {token: [{"t": int((NOW - timedelta(hours=6)).timestamp()), "p": "0.50"}] for token in tokens}
        fetch.side_effect = response
        rows = [self._row(market_id=f"polymarket:{n}", yes_token_id=f"yes-token-{n}") for n in range(5)]
        results, telemetry = six_hour_moves(rows, observed_at=NOW, concurrency=99)
        self.assertEqual(len(results), 5)
        self.assertEqual(telemetry["requests"], 1)
        self.assertEqual(telemetry["concurrency"], 4)
        self.assertEqual(telemetry["batch_max_markets"], 20)

    @patch("pmn.history.polymarket_clob.fetch_history_batch")
    def test_batch_deduplicates_shared_yes_tokens(self, fetch):
        fetch.return_value = {"shared-token": [{"t": int((NOW - timedelta(hours=6)).timestamp()), "p": "0.50"}]}
        rows = [
            self._row(market_id="polymarket:first", yes_token_id="shared-token"),
            self._row(market_id="polymarket:second", yes_token_id="shared-token", probability=70),
        ]
        results, telemetry = six_hour_moves(rows, observed_at=NOW, concurrency=4)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(len(results), 2)
        self.assertEqual(telemetry["requests"], 1)
        self.assertEqual(telemetry["deduplicated_rows"], 1)
        self.assertEqual(results["polymarket:second"]["delta_points"], 20)

    @patch("pmn.history.polymarket_clob.fetch_history_batch")
    def test_request_failure_circuit_marks_unattempted_evidence_unavailable(self, fetch):
        fetch.side_effect = PolymarketHistoryError("upstream timeout")
        rows = [self._row(market_id=f"polymarket:{n}", yes_token_id=f"token-{n}") for n in range(45)]
        results, telemetry = six_hour_moves(
            rows,
            observed_at=NOW,
            concurrency=1,
            retries=0,
            failure_circuit_threshold=2,
        )
        # Each failed 20-token request receives two bounded serial recovery
        # attempts before the failure circuit advances to the next batch.
        self.assertEqual(fetch.call_count, 6)
        self.assertTrue(telemetry["circuit_open"])
        self.assertEqual(telemetry["not_attempted"], 5)
        self.assertEqual(telemetry["batch_error_counts"], {"PolymarketHistoryError: upstream timeout": 2})
        self.assertEqual(results["polymarket:0"]["reason"], "clob_batch_split_recovery_failed")
        self.assertEqual(results["polymarket:44"]["reason"], "clob_circuit_open")

    @patch("pmn.history.polymarket_clob.fetch_history_batch")
    def test_failed_full_batch_recovers_through_smaller_serial_batches(self, fetch):
        target = int((NOW - timedelta(hours=6)).timestamp())

        def response(tokens, *_args, **_kwargs):
            if len(tokens) == 20:
                raise PolymarketHistoryError("upstream timeout")
            return {token: [{"t": target, "p": "0.50"}] for token in tokens}

        fetch.side_effect = response
        rows = [self._row(market_id=f"polymarket:{n}", yes_token_id=f"token-{n}") for n in range(20)]
        results, telemetry = six_hour_moves(rows, observed_at=NOW, concurrency=1, retries=0)
        self.assertEqual(len(results), 20)
        self.assertTrue(all(not row.get("unavailable") for row in results.values()))
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(telemetry["split_recovery_batches"], 1)
        self.assertEqual(telemetry["split_recovery_requests"], 2)
        self.assertEqual(telemetry["split_recovery_tokens_recovered"], 20)
        self.assertEqual(telemetry["failed_or_missing"], 0)

    @patch("pmn.history.polymarket_clob.fetch_history_batch")
    def test_batch_never_exceeds_official_twenty_market_maximum(self, fetch):
        def response(tokens, *_args, **_kwargs):
            return {token: [{"t": int((NOW - timedelta(hours=6)).timestamp()), "p": "0.50"}] for token in tokens}
        fetch.side_effect = response
        rows = [self._row(market_id=f"polymarket:{n}", yes_token_id=f"token-{n}") for n in range(45)]
        results, telemetry = six_hour_moves(rows, observed_at=NOW, concurrency=1)
        self.assertEqual(len(results), 45)
        self.assertEqual(telemetry["requests"], 3)
        self.assertTrue(all(len(call.args[0]) <= 20 for call in fetch.call_args_list))

    def test_active_window_contract_contains_no_heisenberg_dependency(self):
        from pmn.editorial.windows import OFFICIAL_WINDOWS, WINDOWS
        self.assertEqual(OFFICIAL_WINDOWS, ("1h", "6h", "24h", "7d", "30d"))
        self.assertTrue(all("heisenberg" not in WINDOWS[key].provider_preference for key in OFFICIAL_WINDOWS))


if __name__ == "__main__":
    unittest.main()
