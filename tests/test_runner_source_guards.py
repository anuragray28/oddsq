from __future__ import annotations

import pytest
from unittest.mock import Mock, patch

from pmn.orchestrator.runner import (
    RequiredSourceUnavailable,
    _require_source_stage_success,
    run_once,
)


def test_required_polymarket_fetch_must_succeed() -> None:
    with pytest.raises(RequiredSourceUnavailable) as caught:
        _require_source_stage_success(
            {
                "polymarket": {
                    "status": "error",
                    "error": "traversal incomplete after 750 pages",
                }
            },
            ["polymarket"],
            stage="fetch",
        )
    assert caught.value.stage == "fetch"
    assert caught.value.source == "polymarket"
    assert caught.value.reason_code == "fetch_error"


def test_required_polymarket_fetch_accepts_complete_rows() -> None:
    _require_source_stage_success(
        {"polymarket": {"status": "ok", "count": 74_327}},
        ["polymarket"],
        stage="fetch",
    )


def test_required_polymarket_normalize_must_be_complete() -> None:
    with pytest.raises(RequiredSourceUnavailable) as caught:
        _require_source_stage_success(
            {
                "source_counts": {
                    "polymarket": 74_327,
                    "polymarket_complete": False,
                }
            },
            ["polymarket"],
            stage="normalize",
        )
    assert caught.value.reason_code == "incomplete_traversal"


def test_required_polymarket_normalize_accepts_complete_rows() -> None:
    _require_source_stage_success(
        {
            "source_counts": {
                "polymarket": 74_327,
                "polymarket_complete": True,
            }
        },
        ["polymarket"],
        stage="normalize",
    )


def test_required_source_error_sanitizes_detail() -> None:
    with pytest.raises(RequiredSourceUnavailable) as caught:
        _require_source_stage_success(
            {
                "polymarket": {
                    "status": "error",
                    "reason_code": "http_403",
                    "error": "request failed token=private-value",
                }
            },
            ["polymarket"],
            stage="fetch",
        )
    assert caught.value.reason_code == "http_403"
    assert "private-value" not in caught.value.detail
    assert "[redacted]" in caught.value.detail


def test_run_once_attaches_completed_stage_results_to_required_source_error() -> None:
    db = Mock()
    config = {
        "sources": ["polymarket"],
        "market_intel_lifecycle_enabled": True,
        "legacy_signal_pipeline_enabled": False,
        "cycle_id": "cycle-test",
    }
    with (
        patch("pmn.orchestrator.runner.init_db", return_value=db),
        patch(
            "pmn.orchestrator.runner.job_fetch_sources",
            return_value={"polymarket": {"status": "error", "reason_code": "http_503", "error": "upstream unavailable"}},
        ),
        pytest.raises(RequiredSourceUnavailable) as caught,
    ):
        run_once(config)

    partial = caught.value.partial_results
    assert partial["fetch"]["polymarket"]["reason_code"] == "http_503"
    assert "fetch" in partial["_timing"]["stages"]
    assert partial["_cycle_id"] == "cycle-test"
