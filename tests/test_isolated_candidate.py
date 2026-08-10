from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import isolated_candidate


def _accepted_results() -> dict:
    return {
        "public_qa": {"status": "pass", "safe_to_publish": "yes", "risks": []},
        "detect_heisenberg_long": {"heisenberg_requests": 0},
        "publish_frontend": {
            "status": "ok",
            "batch_write": {
                "requested": 1,
                "covered": 1,
                "provenance_counts": {"openai-codex:gpt-5.6-luna": 1},
                "budget_forced_raw": 0,
                "public_omitted": 0,
                "public_provider_backed": 1,
                "public_deterministic_raw": 0,
                "editorial_judge": {
                    "required": True,
                    "prompt_version": "judge-v1",
                    "accepted": 1,
                    "rejected": 0,
                },
            },
            "provider_stories_published": 1,
            "deterministic_stories_published": 0,
        },
        "fetch": {"count": 1},
        "_timing": {"total_seconds": 1},
    }


def test_isolated_candidate_validates_without_promoting_or_telegram():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        current = root / "out" / "releases" / "existing"
        current.mkdir(parents=True)
        candidate = root / "out" / "candidates" / "isolated_test"
        candidate.mkdir(parents=True)
        results = _accepted_results()

        def finalize(path, identifier, metadata=None):
            assert Path(path) == candidate
            assert metadata["mode"] == "isolated_candidate_no_promotion"
            return {"status": "validated_candidate"}

        with (
            patch.object(isolated_candidate, "ROOT", root),
            patch.object(isolated_candidate, "candidate_id", return_value="isolated_test"),
            patch.object(isolated_candidate, "acquire_lock", return_value=True),
            patch.object(isolated_candidate, "release_lock") as release_lock,
            patch.object(isolated_candidate, "current_release", return_value=current) as current_release,
            patch.object(isolated_candidate, "prepare_candidate", return_value=candidate),
            patch.object(isolated_candidate, "load_config", return_value={}),
            patch.object(isolated_candidate, "run_once", return_value=results),
            patch.object(isolated_candidate, "finalize_candidate", side_effect=finalize),
        ):
            assert isolated_candidate.main() == 0

        record = json.loads((root / "out" / "operator" / "isolated_candidate_latest.json").read_text())
        assert record["status"] == "validated_candidate"
        assert record["publication"] == "not_attempted"
        assert record["telegram"] == "not_attempted"
        assert current_release.call_count == 2
        release_lock.assert_called_once()


def test_isolated_candidate_rejects_failed_qa_and_retains_current():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        current = root / "out" / "releases" / "existing"
        current.mkdir(parents=True)
        candidate = root / "out" / "candidates" / "isolated_test"
        candidate.mkdir(parents=True)
        results = _accepted_results()
        results["public_qa"] = {"status": "fail", "safe_to_publish": "no", "risks": ["bad"]}

        with (
            patch.object(isolated_candidate, "ROOT", root),
            patch.object(isolated_candidate, "candidate_id", return_value="isolated_test"),
            patch.object(isolated_candidate, "acquire_lock", return_value=True),
            patch.object(isolated_candidate, "release_lock"),
            patch.object(isolated_candidate, "current_release", return_value=current),
            patch.object(isolated_candidate, "prepare_candidate", return_value=candidate),
            patch.object(isolated_candidate, "load_config", return_value={}),
            patch.object(isolated_candidate, "run_once", return_value=results),
            patch.object(isolated_candidate, "finalize_candidate") as finalize,
        ):
            assert isolated_candidate.main() == 1

        record = json.loads((root / "out" / "operator" / "isolated_candidate_latest.json").read_text())
        assert record["status"] == "failed"
        assert record["publication"] == "retained_last_known_good"
        assert record["telegram"] == "not_attempted"
        assert "public_qa_rejected" in record["failure_reason"]
        finalize.assert_not_called()


def test_isolated_candidate_skips_when_cycle_lock_is_held():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with (
            patch.object(isolated_candidate, "ROOT", root),
            patch.object(isolated_candidate, "candidate_id", return_value="isolated_test"),
            patch.object(isolated_candidate, "acquire_lock", return_value=False),
            patch.object(isolated_candidate, "release_lock") as release_lock,
        ):
            assert isolated_candidate.main() == 75
        record = json.loads((root / "out" / "operator" / "isolated_candidate_latest.json").read_text())
        assert record["failure_reason"] == "cycle_lock_held"
        release_lock.assert_not_called()
