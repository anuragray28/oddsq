from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import os

from scripts import production_cycle
from pmn.orchestrator.jobs_gen2 import (
    _hydrate_public_signal_row,
    _merge_exact_event_identity,
    _merge_public_story_inventory,
)


class ProductionCycleSafetyTests(unittest.TestCase):
    def test_public_inventory_keeps_active_memory_and_prefers_current_market_row(self):
        current = [{"signal_id": "new-a", "market_id": "market-a", "probability": 61}]
        active = [
            {"signal_id": "old-a", "market_id": "market-a", "probability": 45},
            {"signal_id": "old-b", "market_id": "market-b", "probability": 72},
        ]

        merged = _merge_public_story_inventory(current, active)

        self.assertEqual([row["market_id"] for row in merged], ["market-a", "market-b"])
        self.assertEqual(merged[0]["signal_id"], "new-a")

    def test_story_copy_never_replaces_current_signal_evidence(self):
        current = {
            "signal_id": "signal-current",
            "market_id": "market-current",
            "current_probability": 61.0,
            "previous_probability": 48.0,
            "delta_points": 13.0,
            "window": "1h",
            "volume_window": 250_000,
            "liquidity": 80_000,
            "observed_at": "2026-07-23T03:00:00Z",
            "route": "homepage",
        }
        memory = {
            "headline": "Provider-approved contextual headline",
            "tickerLabel": "Contextual ticker",
            "current_probability": 44.0,
            "previous_probability": 60.0,
            "delta_points": -16.0,
            "window": "30d",
            "volume_window": 1,
            "liquidity": 1,
            "observed_at": "2026-07-22T03:00:00Z",
            "lifecycle_action": "refresh_existing",
        }

        hydrated = _hydrate_public_signal_row(current, memory)

        self.assertEqual(hydrated["headline"], memory["headline"])
        self.assertEqual(hydrated["lifecycle_action"], "refresh_existing")
        for key in (
            "current_probability",
            "previous_probability",
            "delta_points",
            "window",
            "volume_window",
            "liquidity",
            "observed_at",
        ):
            self.assertEqual(hydrated[key], current[key])

    def test_event_identity_is_restored_without_replacing_live_facts(self):
        current = {
            "market_id": "market-current",
            "probability": 61.0,
            "event_id": None,
        }
        memory = {
            "market_id": "market-current",
            "probability": 45.0,
            "event_id": "event-1",
            "event_slug": "exact-event",
            "event_title": "Exact event",
        }

        hydrated = _merge_exact_event_identity(current, memory)

        self.assertEqual(hydrated["probability"], 61.0)
        self.assertEqual(hydrated["event_id"], "event-1")
        self.assertEqual(hydrated["event_slug"], "exact-event")
        self.assertEqual(hydrated["event_title"], "Exact event")

    def test_staged_output_environment_is_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / "candidate"
            original = os.environ.get("PMN_OUT_DIR")
            with production_cycle.staged_output_environment(candidate):
                self.assertEqual(os.environ["PMN_OUT_DIR"], str(candidate))
                self.assertEqual(os.environ["PMN_API_OUT_DIR"], str(candidate / "api" / "v1"))
                # OddsQ no longer uses a per-candidate stories directory.
                self.assertNotIn("PMN_STORIES_DIR", os.environ)
            self.assertEqual(os.environ.get("PMN_OUT_DIR"), original)

    def test_edition_backup_restores_last_known_good_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "out" / "frontend" / "v2" / "home.json"
            home.parent.mkdir(parents=True)
            home.write_text("GOOD", encoding="utf-8")
            with patch.object(production_cycle, "ROOT", root):
                backup = production_cycle.backup_edition("pre_test")
                home.write_text("BROKEN", encoding="utf-8")
                production_cycle.restore_edition(backup)
            self.assertEqual(home.read_text(encoding="utf-8"), "GOOD")

    def test_edition_backup_restores_qa_operations_and_cycle_pointers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tracked = {
                root / "out" / "operator" / "public_qa_latest.json": "GOOD_QA",
                root / "out" / "operator" / "operations_status.json": "GOOD_OPS",
                root / "out" / "jobs" / "latest_cycle.json": "GOOD_CYCLE",
            }
            for path, value in tracked.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(value, encoding="utf-8")
            with patch.object(production_cycle, "ROOT", root):
                backup = production_cycle.backup_edition("pre_state_test")
                for path in tracked:
                    path.write_text("REJECTED_CANDIDATE", encoding="utf-8")
                production_cycle.restore_edition(backup)
            for path, value in tracked.items():
                self.assertEqual(path.read_text(encoding="utf-8"), value)

    def test_fallback_only_writer_is_not_launch_eligible(self):
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "rule_based",
                "batch_write": {
                    "requested": 2,
                    "covered": 2,
                    "provenance_counts": {"deterministic_raw": 2},
                },
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_provider_produced_no_accepted_copy")

    def test_budget_forced_raw_copy_is_not_launch_eligible(self):
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "hermes_cli",
                "batch_write": {
                    "requested": 4,
                    "covered": 4,
                    "budget_forced_raw": 1,
                    "provenance_counts": {
                        "kimi_primary": 3,
                        "deterministic_raw": 1,
                    },
                },
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_budget_forced_raw_copy")

    def test_every_editorial_candidate_must_be_covered(self):
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "provider_cascade",
                "batch_write": {
                    "requested": 6,
                    "covered": 5,
                    "provenance_counts": {"kimi_primary": 5},
                },
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_candidates_not_fully_covered")

    def test_provider_copy_without_independent_judge_is_not_launch_eligible(self):
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "hermes_cli",
                "batch_write": {
                    "requested": 2,
                    "covered": 2,
                    "provenance_counts": {"kimi_primary": 2, "deterministic_raw": 0},
                    "public_provider_backed": 2,
                    "public_deterministic_raw": 0,
                    "editorial_judge": {"required": False, "accepted": 0},
                },
                "provider_stories_published": 2,
                "deterministic_stories_published": 0,
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_judge_not_required")

    def test_complete_versioned_judge_coverage_is_launch_eligible(self):
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "hermes_cli",
                "batch_write": {
                    "requested": 2,
                    "covered": 2,
                    "provenance_counts": {"kimi_primary": 2, "deterministic_raw": 0},
                    "public_provider_backed": 2,
                    "public_deterministic_raw": 0,
                    "editorial_judge": {
                        "required": True,
                        "prompt_version": "oddsq-v5-editorial-judge-20260716.1",
                        "accepted": 2,
                        "rejected": 0,
                    },
                },
                "provider_stories_published": 2,
                "deterministic_stories_published": 0,
            }
        })
        self.assertTrue(ok)
        self.assertEqual(reason, "passed")

    def test_lifecycle_copy_reuse_is_provenance_consistent(self):
        # V22 regression: 10 fresh bridge-written stories plus 5 provider-authored
        # stories carried forward by lifecycle copy-reuse must pass the gate.
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "hermes_cli",
                "batch_write": {
                    "requested": 10,
                    "covered": 10,
                    "provenance_counts": {"kimi_primary": 10, "deterministic_raw": 0},
                    "public_provider_backed": 15,
                    "public_deterministic_raw": 0,
                    "editorial_judge": {
                        "required": True,
                        "prompt_version": "oddsq-v5-editorial-judge-20260716.1",
                        "accepted": 10,
                        "rejected": 0,
                    },
                },
                "provider_stories_published": 15,
                "deterministic_stories_published": 0,
                "reused_provider_stories_published": 5,
            }
        })
        self.assertTrue(ok, reason)

    def test_fresh_public_signals_can_be_a_subset_of_retained_provider_inventory(self):
        # The current cycle may route four fresh signals while twelve valid,
        # provider-authored lifecycle stories remain publicly retained.
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "hermes_cli",
                "batch_write": {
                    "requested": 4,
                    "covered": 4,
                    "provenance_counts": {"gemini_primary": 4, "deterministic_raw": 0},
                    "public_provider_backed": 4,
                    "public_deterministic_raw": 0,
                    "editorial_judge": {
                        "required": True,
                        "prompt_version": "oddsq-v5-editorial-judge-20260716.1",
                        "accepted": 4,
                        "rejected": 0,
                    },
                },
                "provider_stories_published": 12,
                "deterministic_stories_published": 0,
                "reused_provider_stories_published": 8,
            }
        })
        self.assertTrue(ok, reason)

    def test_unexplained_public_story_still_fails_provenance(self):
        # One public story beyond fresh + reused provider copy must still fail.
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "hermes_cli",
                "batch_write": {
                    "requested": 10,
                    "covered": 10,
                    "provenance_counts": {"kimi_primary": 10, "deterministic_raw": 0},
                    "public_provider_backed": 16,
                    "public_deterministic_raw": 0,
                    "editorial_judge": {
                        "required": True,
                        "prompt_version": "oddsq-v5-editorial-judge-20260716.1",
                        "accepted": 10,
                        "rejected": 0,
                    },
                },
                "provider_stories_published": 16,
                "deterministic_stories_published": 0,
                "reused_provider_stories_published": 5,
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_public_provenance_inconsistent")

    def test_rejected_draft_is_launch_eligible_only_when_omitted_from_public(self):
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "provider_cascade",
                "batch_write": {
                    "requested": 3,
                    "covered": 3,
                    "provenance_counts": {"kimi_primary": 2, "deterministic_raw": 1},
                    "public_omitted": 1,
                    "public_provider_backed": 2,
                    "public_deterministic_raw": 0,
                    "editorial_judge": {
                        "required": True,
                        "prompt_version": "oddsq-v5-editorial-judge-20260716.1",
                        "accepted": 2,
                        "rejected": 1,
                    },
                },
                "provider_stories_published": 2,
                "deterministic_stories_published": 0,
            }
        })
        self.assertTrue(ok)
        self.assertEqual(reason, "passed")

    def test_deterministic_story_on_public_surface_is_never_launch_eligible(self):
        ok, reason = production_cycle.editorial_coverage_passed({
            "publish_frontend": {
                "writer_mode": "provider_cascade",
                "batch_write": {
                    "requested": 2,
                    "covered": 2,
                    "provenance_counts": {"kimi_primary": 1, "deterministic_raw": 1},
                    "public_omitted": 0,
                    "public_provider_backed": 1,
                    "public_deterministic_raw": 1,
                },
                "provider_stories_published": 1,
                "deterministic_stories_published": 1,
            }
        })
        self.assertFalse(ok)
        self.assertEqual(reason, "editorial_deterministic_copy_published")


if __name__ == "__main__":
    unittest.main()
