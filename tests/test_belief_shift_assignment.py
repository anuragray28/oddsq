from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.publish.api_static import publish_live_moves_api
from pmn.publish.frontend import build_frontend_v2
from tests.test_belief_shifts_selector import LATEST, add_ledger, add_market, make_conn


class TestBeliefShiftAssignment(unittest.TestCase):
    def test_same_market_qualifying_multiple_windows_returns_one_public_row(self):
        from pmn.editorial.belief_shift_assignment import assign_public_belief_shifts

        rows = [
            {
                "market_id": "polymarket:multi-window",
                "marketId": "polymarket:multi-window",
                "window": "1h",
                "delta_points": 6.0,
                "deltaPoints": 6.0,
                "editorial_score": 80.0,
                "coverage_confidence": 1.0,
                "detected_at": LATEST,
            },
            {
                "market_id": "polymarket:multi-window",
                "marketId": "polymarket:multi-window",
                "window": "24h",
                "delta_points": 25.0,
                "deltaPoints": 25.0,
                "editorial_score": 80.0,
                "coverage_confidence": 1.0,
                "detected_at": LATEST,
            },
        ]

        assigned = assign_public_belief_shifts(rows)

        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0]["market_id"], "polymarket:multi-window")
        self.assertEqual(assigned[0]["primary_display_window"], "24h")
        self.assertEqual(assigned[0]["window"], "24h")
        self.assertEqual(assigned[0]["also_qualified_windows"], ["1h", "24h"])
        self.assertEqual(assigned[0]["suppressed_duplicate_windows"], ["1h"])

    def test_fresh_1h_can_win_when_longer_window_is_only_slightly_stronger(self):
        from pmn.editorial.belief_shift_assignment import assign_public_belief_shifts

        rows = [
            {
                "market_id": "polymarket:fresh-edge",
                "window": "1h",
                "delta_points": 9.0,
                "editorial_score": 80.0,
                "coverage_confidence": 1.0,
                "detected_at": LATEST,
            },
            {
                "market_id": "polymarket:fresh-edge",
                "window": "24h",
                "delta_points": 11.0,
                "editorial_score": 80.0,
                "coverage_confidence": 1.0,
                "detected_at": LATEST,
            },
        ]

        assigned = assign_public_belief_shifts(rows)

        self.assertEqual(len(assigned), 1)
        self.assertEqual(assigned[0]["primary_display_window"], "1h")
        self.assertEqual(assigned[0]["suppressed_duplicate_windows"], ["24h"])

    def test_selector_frontend_and_live_moves_api_use_assigned_rows(self):
        from pmn.editorial.belief_shifts import select_belief_shift_candidates

        conn = make_conn()
        add_market(conn, "polymarket:multi-window", question="Will Lebanon recognize Israel by December 31?")
        add_ledger(conn, "polymarket:multi-window", "7d", current=59, previous=3, delta=56, volume=500_000, liquidity=80_000)
        add_ledger(conn, "polymarket:multi-window", "30d", provider="polymarket_cached_fields", current=59, previous=4, delta=55, volume=500_000, liquidity=80_000)

        rows = select_belief_shift_candidates(conn, now=LATEST)
        # This test exercises one-window assignment, not historical expiry.
        # Keep its fixed selector evidence inside an explicit current lifecycle.
        for row in rows:
            observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            row.update({
                "detected_at": observed_at,
                "updated_at": observed_at,
                "observed_at": observed_at,
                "evidence_observed_at": observed_at,
                "expires_at": (
                    datetime.now(timezone.utc) + timedelta(days=1)
                ).isoformat().replace("+00:00", "Z"),
            })
        payload = build_frontend_v2(
            rows,
            allocated={"hero": [], "homepage": [], "live_moves": rows, "brief": [], "browse": rows, "api": rows},
        )
        with tempfile.TemporaryDirectory() as tmp:
            live_path = publish_live_moves_api(rows, out_dir=tmp)
            live_payload = json.loads(live_path.read_text())

        window_counts = {key: len(value) for key, value in payload["windowSections"].items()}
        self.assertEqual(len(rows), 1)
        self.assertEqual(sum(window_counts.values()), 1)
        self.assertEqual(len(live_payload["liveMoves"]), 1)
        row = rows[0]
        self.assertEqual(row["primary_display_window"], row["window"])
        self.assertEqual(row["also_qualified_windows"], ["7d", "30d"])
        self.assertEqual(row["suppressed_duplicate_windows"], ["30d"])


if __name__ == "__main__":
    unittest.main()
