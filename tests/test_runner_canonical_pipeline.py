from __future__ import annotations

import os
import unittest
from unittest import mock

from pmn.orchestrator.config import load_config
from pmn.orchestrator.runner import (
    _legacy_stage_skipped,
    _require_market_intel_lifecycle_success,
    _required_sources,
    _validate_pipeline_config,
)


class TestCanonicalPipelineRuntime(unittest.TestCase):
    def test_kalshi_systemd_switches_are_real_config_overrides(self):
        with mock.patch.dict(
            os.environ,
            {
                "PMN_SOURCES": "polymarket,kalshi",
                "PMN_KALSHI_SHADOW_ENABLED": "1",
                "PMN_KALSHI_PUBLIC_ENABLED": "1",
                "PMN_LEGACY_SIGNAL_PIPELINE_ENABLED": "0",
            },
            clear=True,
        ):
            config = load_config()

        self.assertEqual(config["sources"], ["polymarket", "kalshi"])
        self.assertTrue(config["kalshi_shadow_enabled"])
        self.assertTrue(config["kalshi_public_enabled"])
        self.assertFalse(config["legacy_signal_pipeline_enabled"])

    def test_all_configured_sources_are_required_by_default(self):
        config = {
            "sources": ["polymarket", "kalshi"],
            "required_sources": None,
            "require_all_configured_sources": True,
        }
        self.assertEqual(_required_sources(config), ["polymarket", "kalshi"])

    def test_explicit_required_source_override_is_preserved(self):
        config = {
            "sources": ["polymarket", "kalshi"],
            "required_sources": ["polymarket"],
            "require_all_configured_sources": True,
        }
        self.assertEqual(_required_sources(config), ["polymarket"])

    def test_skipped_legacy_stages_keep_result_contracts(self):
        detect = _legacy_stage_skipped("detect")
        curate = _legacy_stage_skipped("curate")
        engine = _legacy_stage_skipped("engine")

        self.assertEqual(detect["delta_signals"], 0)
        self.assertEqual(curate["scored"], 0)
        self.assertIsNone(curate["ranker_used"])
        self.assertEqual(engine["routed"], 0)
        self.assertEqual(engine["eval_metrics"], {})
        self.assertEqual({detect["status"], curate["status"], engine["status"]}, {"skipped"})

    def test_canonical_lifecycle_gate_rejects_empty_or_failed_results(self):
        _require_market_intel_lifecycle_success({"status": "ok", "total_active_markets": 10})
        with self.assertRaisesRegex(RuntimeError, "no_active_markets_checked"):
            _require_market_intel_lifecycle_success({"status": "ok", "total_active_markets": 0})
        with self.assertRaisesRegex(RuntimeError, "status_not_ok"):
            _require_market_intel_lifecycle_success({"status": "degraded"})

    def test_pipeline_config_rejects_no_signal_path(self):
        with self.assertRaisesRegex(RuntimeError, "no_signal_pipeline_enabled"):
            _validate_pipeline_config({
                "sources": ["polymarket"],
                "market_intel_lifecycle_enabled": False,
                "legacy_signal_pipeline_enabled": False,
            })

    def test_pipeline_config_accepts_canonical_or_legacy_path(self):
        _validate_pipeline_config({
            "sources": ["polymarket"],
            "market_intel_lifecycle_enabled": True,
            "legacy_signal_pipeline_enabled": False,
        })
        _validate_pipeline_config({
            "sources": ["polymarket"],
            "market_intel_lifecycle_enabled": False,
            "legacy_signal_pipeline_enabled": True,
        })

    def test_kalshi_public_config_requires_source_and_shadow_lifecycle(self):
        with self.assertRaisesRegex(RuntimeError, "kalshi_public_requires_kalshi_source"):
            _validate_pipeline_config({
                "sources": ["polymarket"],
                "market_intel_lifecycle_enabled": True,
                "kalshi_public_enabled": True,
                "kalshi_shadow_enabled": True,
            })
        with self.assertRaisesRegex(RuntimeError, "kalshi_public_requires_shadow_lifecycle"):
            _validate_pipeline_config({
                "sources": ["polymarket", "kalshi"],
                "market_intel_lifecycle_enabled": True,
                "kalshi_public_enabled": True,
                "kalshi_shadow_enabled": False,
            })


if __name__ == "__main__":
    unittest.main()
