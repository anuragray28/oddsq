"""Run one cycle or run forever with sleep, handles Ctrl+C, avoids overlap.
"""

import gc
import re
import signal
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from .config import load_config
from .config import get_db_path, get_out_dir
from ..storage.db import init_db
from .jobs import (
    job_fetch_sources,
    job_normalize_and_store,
    job_detect_signals,
    job_curate_signals,
    job_publish_static_api,
    job_publish_social_queue,
    job_health_snapshot,
)
from .jobs_gen2 import (
    job_extract_features,
    job_event_thinking_layer,
    job_market_intel_lifecycle,
    job_apply_event_thinking_decisions,
    job_curate_signals_gen2,
    job_engine_pipeline_gen2,
    job_publish_frontend_gen2,
)
from .locks import acquire_lock, release_lock
from .state import save_cycle_result
from ..operator.public_qa import run_public_qa
from ..operator.daily_report import write_daily_operator_report
from ..operator.loop_memory import write_cycle_loop_memories
from ..operator.operations_tracker import write_operations_status
from ..learning.component_health import evaluate_component_health, write_component_health_report
from ..learning.token_roi import summarize_token_roi, summarize_token_roi_from_db, write_token_roi_report
from .retention import run_retention_if_due
from ..storage.mysql_archive import sync_sqlite_archive_until_caught_up


_shutdown_requested = False


def _sanitized_source_detail(value: Any) -> str:
    detail = re.sub(r"\s+", " ", str(value or "source unavailable")).strip()
    detail = re.sub(
        r"(?i)\b(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*[^\s,;]+",
        r"\1=[redacted]",
        detail,
    )
    detail = re.sub(
        r"(?i)([?&](?:api[_-]?key|token|secret|password|authorization)=)[^&\s]+",
        r"\1[redacted]",
        detail,
    )
    return detail[:500]


class RequiredSourceUnavailable(RuntimeError):
    """Expected required-venue outage with completed stage evidence attached."""

    def __init__(
        self,
        *,
        stage: str,
        source: str,
        reason_code: str,
        detail: Any,
        partial_results: dict[str, Any] | None = None,
    ) -> None:
        self.stage = str(stage)
        self.source = str(source).strip().lower()
        self.reason_code = str(reason_code).strip().lower() or "source_unavailable"
        self.detail = _sanitized_source_detail(detail)
        self.partial_results = partial_results or {}
        super().__init__(
            f"required_source_unavailable:{self.stage}:{self.source}:"
            f"{self.reason_code}:{self.detail}"
        )


def _handle_sigint(signum, frame):
    global _shutdown_requested
    _shutdown_requested = True


signal.signal(signal.SIGINT, _handle_sigint)


def _cycle_gc() -> None:
    """Release large per-stage row buffers on small PMN VPS instances."""
    gc.collect()


def _legacy_stage_skipped(stage: str) -> dict[str, Any]:
    """Return the legacy stage's ordinary result shape with explicit zeros."""
    common: dict[str, Any] = {
        "status": "skipped",
        "reason": "canonical_market_intel_ledger_active",
    }
    if stage == "detect":
        return {**common, "delta_signals": 0, "new_volume_signals": 0}
    if stage == "curate":
        return {
            **common,
            "scored": 0,
            "lead": 0,
            "hot": 0,
            "sharp": 0,
            "browse": 0,
            "ranker_used": None,
        }
    if stage == "engine":
        return {
            **common,
            "market_candidates": 0,
            "narratives": 0,
            "routed": 0,
            "publishable": 0,
            "hero": None,
            "report_plans": 0,
            "eval_metrics": {},
        }
    return {**common, "signals_enriched": 0}


def _stage_memory_snapshot() -> dict[str, Any]:
    """Make optional telemetry incapable of masking a stage result."""
    try:
        from ..operator.cycle_telemetry import process_memory_snapshot

        return process_memory_snapshot()
    except Exception as exc:
        return {
            "status": "unavailable",
            "error_type": type(exc).__name__,
        }


def _required_sources(config: dict[str, Any]) -> list[str]:
    """Resolve the source set that must complete before atomic promotion."""
    configured_sources = [
        str(source).strip().lower()
        for source in config.get("sources", ["polymarket"])
        if str(source).strip()
    ]
    configured_required_sources = config.get("required_sources")
    if configured_required_sources is None:
        configured_required_sources = (
            configured_sources
            if config.get("require_all_configured_sources", True)
            else ["polymarket"]
        )
    return [
        str(source).strip().lower()
        for source in configured_required_sources
        if str(source).strip()
    ]


def _require_source_stage_success(
    result: dict[str, Any],
    required_sources: list[str],
    *,
    stage: str,
) -> None:
    """Stop before downstream work when a required source is incomplete."""
    if stage == "fetch":
        for source in required_sources:
            source_result = result.get(source) or {}
            if source_result.get("status") != "ok" or int(source_result.get("count") or 0) <= 0:
                detail = source_result.get("error") or "no records returned"
                reason_code = source_result.get("reason_code") or (
                    "zero_rows" if source_result.get("status") == "ok" else "fetch_error"
                )
                raise RequiredSourceUnavailable(
                    stage=stage,
                    source=source,
                    reason_code=str(reason_code),
                    detail=detail,
                )
        return

    source_counts = result.get("source_counts") or {}
    source_errors = result.get("source_errors") or {}
    source_diagnostics = result.get("source_diagnostics") or {}
    for source in required_sources:
        diagnostic = source_diagnostics.get(source) or {}
        count = int(source_counts.get(source) or 0)
        complete = source_counts.get(f"{source}_complete")
        source_error = source_errors.get(source)
        if source_error or count <= 0 or (source in {"polymarket", "kalshi"} and complete is not True):
            reason_code = diagnostic.get("reason_code")
            if not reason_code:
                if source in {"polymarket", "kalshi"} and complete is not True:
                    reason_code = "incomplete_traversal"
                elif count <= 0:
                    reason_code = "zero_complete_rows"
                else:
                    reason_code = "normalize_source_error"
            raise RequiredSourceUnavailable(
                stage=stage,
                source=source,
                reason_code=str(reason_code),
                detail=source_error or diagnostic.get("error") or "no complete rows stored",
            )


def _attach_partial_results(
    exc: RequiredSourceUnavailable,
    results: dict[str, Any],
    *,
    cycle_start: float,
    config: dict[str, Any],
) -> None:
    results.setdefault("_timing", {}).setdefault("stages", {})
    results["_timing"]["total_seconds"] = round(time.perf_counter() - cycle_start, 3)
    results["_cycle_id"] = config.get("_cycle_id") or config.get("cycle_id")
    results["_edition_id"] = config.get("_edition_id") or results["_cycle_id"]
    exc.partial_results = results


def _require_market_intel_lifecycle_success(result: dict[str, Any]) -> None:
    """Block publication when the canonical evidence ledger is not usable."""
    lifecycle_status = str(result.get("status") or "").lower()
    if lifecycle_status not in {"ok", "degraded_cached"}:
        raise RuntimeError(
            f"market_intel_lifecycle_failed:{result.get('error') or result.get('reason') or 'status_not_ok'}"
        )
    if int(result.get("total_active_markets") or 0) <= 0:
        raise RuntimeError("market_intel_lifecycle_failed:no_active_markets_checked")
    # A lifecycle stage that hit its internal runtime budget reports an
    # incomplete scan. Continuing is only honest when a previous healthy cycle
    # left cached ledger evidence behind; otherwise there is nothing to publish
    # against and the cycle must fail rather than ship a thin feed.
    if lifecycle_status == "ok" and not bool(result.get("scan_complete", True)):
        raise RuntimeError("market_intel_lifecycle_failed:ok_status_with_incomplete_scan")
    if lifecycle_status == "degraded_cached":
        reason = str(result.get("degraded_reason") or lifecycle_status or "scan_incomplete")
        cached_ledger_rows = int(result.get("cached_ledger_rows") or 0)
        cached_ledger = result.get("cached_ledger") or {}
        if bool(result.get("scan_complete", True)) or cached_ledger_rows <= 0 or not cached_ledger.get("usable"):
            raise RuntimeError(f"market_intel_lifecycle_failed:{reason}_without_recent_cached_ledger")
        runtime = result.get("runtime") or {}
        print(
            "[cycle] market_intel_lifecycle degraded:"
            f"{reason} cached_ledger_rows={cached_ledger_rows} "
            f"processed={runtime.get('markets_processed')} "
            f"unprocessed={runtime.get('markets_unprocessed')} "
            f"elapsed_seconds={runtime.get('elapsed_seconds')}"
        )


def _validate_pipeline_config(config: dict[str, Any]) -> None:
    """Reject configurations that cannot produce a canonical public feed."""
    canonical_enabled = bool(config.get("market_intel_lifecycle_enabled", True))
    legacy_enabled = bool(config.get("legacy_signal_pipeline_enabled", False))
    if not canonical_enabled and not legacy_enabled:
        raise RuntimeError("invalid_pipeline_config:no_signal_pipeline_enabled")
    configured_sources = {
        str(source).strip().lower()
        for source in config.get("sources", [])
        if str(source).strip()
    }
    if config.get("kalshi_public_enabled", False):
        if "kalshi" not in configured_sources:
            raise RuntimeError("invalid_pipeline_config:kalshi_public_requires_kalshi_source")
        if not config.get("kalshi_shadow_enabled", False):
            raise RuntimeError("invalid_pipeline_config:kalshi_public_requires_shadow_lifecycle")


@contextmanager
def _timed_stage(results: dict[str, Any], stage: str):
    """Record per-stage wall time without changing stage result contracts."""
    start = time.perf_counter()
    try:
        yield
    finally:
        timing = results.setdefault("_timing", {"stages": {}, "total_seconds": 0.0})
        timing["stages"][stage] = round(time.perf_counter() - start, 3)
        timing.setdefault("stage_memory", {})[stage] = _stage_memory_snapshot()


def run_once(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run a single orchestrator cycle."""
    cycle_start = time.perf_counter()
    config = config or load_config()
    _validate_pipeline_config(config)
    results = {"_timing": {"stages": {}, "total_seconds": 0.0}}
    print(f"[cycle] start at {datetime.now(timezone.utc).isoformat()}")
    with _timed_stage(results, "init_db"):
        init_db(get_db_path(config)).close()

    # Phase 4: Fetch + normalize
    print("[cycle] stage fetch")
    with _timed_stage(results, "fetch"):
        results["fetch"] = job_fetch_sources(config)
    required_sources = _required_sources(config)
    try:
        _require_source_stage_success(results["fetch"], required_sources, stage="fetch")
    except RequiredSourceUnavailable as exc:
        _attach_partial_results(exc, results, cycle_start=cycle_start, config=config)
        raise
    _cycle_gc()
    print("[cycle] stage normalize")
    with _timed_stage(results, "normalize"):
        results["normalize"] = job_normalize_and_store(config)
    try:
        _require_source_stage_success(results["normalize"], required_sources, stage="normalize")
    except RequiredSourceUnavailable as exc:
        _attach_partial_results(exc, results, cycle_start=cycle_start, config=config)
        raise
    _cycle_gc()

    # Phase 4a: official market-intel lifecycle coverage ledger.
    if config.get("market_intel_lifecycle_enabled", True):
        print("[cycle] stage market_intel_lifecycle")
        with _timed_stage(results, "market_intel_lifecycle"):
            results["market_intel_lifecycle"] = job_market_intel_lifecycle(config)
        _require_market_intel_lifecycle_success(results["market_intel_lifecycle"])
        _cycle_gc()

    # Phase 1.5: Build event-first candidate packets before expensive history.
    if config.get("event_thinking_enabled", True):
        print("[cycle] stage event_thinking")
        with _timed_stage(results, "event_thinking"):
            results["event_thinking"] = job_event_thinking_layer(config)
        _cycle_gc()

    # Phase 2: Detect signals
    legacy_signal_pipeline = bool(config.get("legacy_signal_pipeline_enabled", False))
    print(f"[cycle] legacy signal pipeline enabled={legacy_signal_pipeline}")
    print("[cycle] stage detect")
    with _timed_stage(results, "detect"):
        results["detect"] = (
            job_detect_signals(config)
            if legacy_signal_pipeline
            else _legacy_stage_skipped("detect")
        )
    _cycle_gc()

    # Dormant rollback integration only. Normal production uses Polymarket
    # native fields plus the CLOB six-hour baseline and never calls Heisenberg.
    # The gate is double-checked here; the import is also removed from run_once.
    heisenberg_enabled = config.get("heisenberg_enabled", False) and config.get("heisenberg_long_history_enabled", False)
    if heisenberg_enabled:
        from .jobs_gen2 import job_detect_heisenberg_long_window_signals
        with _timed_stage(results, "detect_heisenberg_long"):
            results["detect_heisenberg_long"] = job_detect_heisenberg_long_window_signals(config)
        _cycle_gc()
    else:
        results["detect_heisenberg_long"] = {"enabled": False, "heisenberg_requests": 0}

    if config.get("event_thinking_enabled", True) and legacy_signal_pipeline:
        print("[cycle] stage event_thinking_apply")
        with _timed_stage(results, "event_thinking_apply"):
            results["event_thinking_apply"] = job_apply_event_thinking_decisions(config)
        _cycle_gc()
    else:
        results["event_thinking_apply"] = _legacy_stage_skipped("event_thinking_apply")

    # Phase 2b: Extract features for all active markets
    if config.get("extract_features", True):
        print("[cycle] stage features")
        with _timed_stage(results, "features"):
            results["features"] = job_extract_features(config)
        _cycle_gc()

    # Phase 2c: Curate with Gen 2 hybrid ranker
    print("[cycle] stage curate")
    with _timed_stage(results, "curate"):
        results["curate"] = (
            job_curate_signals_gen2(config)
            if legacy_signal_pipeline
            else _legacy_stage_skipped("curate")
        )
    _cycle_gc()

    # Phase 2d: Enrich curated/candidate signals with the edge-intel engine.
    if config.get("engine_pipeline", True) and legacy_signal_pipeline:
        print("[cycle] stage engine")
        with _timed_stage(results, "engine"):
            results["engine"] = job_engine_pipeline_gen2(config)
        _cycle_gc()
    else:
        results["engine"] = _legacy_stage_skipped("engine")

    if config.get("event_thinking_enabled", True) and legacy_signal_pipeline:
        print("[cycle] stage event_thinking_final_apply")
        with _timed_stage(results, "event_thinking_final_apply"):
            results["event_thinking_final_apply"] = job_apply_event_thinking_decisions(config)
        _cycle_gc()
    else:
        results["event_thinking_final_apply"] = _legacy_stage_skipped("event_thinking_final_apply")

    # Phase 3: Publish
    print("[cycle] stage publish_frontend")
    if config.get("publish_frontend", True):
        with _timed_stage(results, "publish_frontend"):
            results["publish_frontend"] = job_publish_frontend_gen2(config)
        _cycle_gc()
    if config.get("publish_api", True):
        print("[cycle] stage publish_static_api")
        with _timed_stage(results, "publish_static_api"):
            results["publish_static_api"] = job_publish_static_api(config)
        _cycle_gc()
    if config.get("publish_social", False):
        print("[cycle] stage publish_social")
        with _timed_stage(results, "publish_social"):
            results["publish_social"] = job_publish_social_queue(config)
        _cycle_gc()

    # Phase 5: Public QA and health/reporting. Public QA is deterministic and
    # runs after publish so the operator sees the exact public payload.
    print("[cycle] stage public_qa")
    if config.get("public_qa_enabled", True):
        try:
            with _timed_stage(results, "public_qa"):
                results["public_qa"] = run_public_qa(get_out_dir(config))
        except Exception as e:
            results["public_qa"] = {"status": "fail", "safe_to_publish": "no", "error": str(e)}

    print("[cycle] stage health")
    with _timed_stage(results, "health"):
        results["health"] = job_health_snapshot(config)
    # Managed MySQL is an optional durable archive. It never replaces the
    # SQLite hot path until a separate, tested full-database migration exists.
    print("[cycle] stage mysql_archive")
    with _timed_stage(results, "mysql_archive"):
        archive_conn = init_db(get_db_path(config))
        try:
            results["mysql_archive"] = sync_sqlite_archive_until_caught_up(archive_conn)
        finally:
            archive_conn.close()
    if config.get("component_health_report_enabled", True):
        print("[cycle] stage component_health")
        with _timed_stage(results, "component_health"):
            component_health = evaluate_component_health(results)
            write_component_health_report(component_health, get_out_dir(config))
        results["component_health"] = component_health
    print("[cycle] stage retention")
    with _timed_stage(results, "retention"):
        # Expensive SQLite pruning is an idle-only systemd job. Publishing must
        # never wait for retention or contend with its writer lock on the VPS.
        if config.get("retention_run_in_cycle", False):
            results["retention"] = run_retention_if_due(config, dry_run=False)
        else:
            results["retention"] = {
                "status": "delegated",
                "reason": "external_idle_retention_service",
            }
    if config.get("token_roi_report_enabled", True):
        print("[cycle] stage token_roi")
        with _timed_stage(results, "token_roi"):
            try:
                conn = init_db(get_db_path(config))
                try:
                    roi = summarize_token_roi_from_db(
                        conn,
                        cycle_id=config.get("cycle_id") or config.get("_cycle_id"),
                    )
                finally:
                    conn.close()
            except Exception:
                roi = summarize_token_roi([])
            write_token_roi_report(roi, get_out_dir(config))
        results["token_roi"] = roi
    if config.get("daily_operator_report_enabled", True):
        try:
            print("[cycle] stage daily_operator_report")
            with _timed_stage(results, "daily_operator_report"):
                written = write_daily_operator_report(
                    out_dir=get_out_dir(config),
                    cycle_results=results,
                    public_qa=results.get("public_qa"),
                )
            results["daily_operator_report"] = {k: str(v) for k, v in written.items()}
        except Exception as e:
            results["daily_operator_report"] = {"status": "degraded", "error": str(e)}
    try:
        print("[cycle] stage loop_memory")
        with _timed_stage(results, "loop_memory"):
            results["loop_memory"] = write_cycle_loop_memories(results, config)
    except Exception as e:
        results["loop_memory"] = {"status": "degraded", "error": str(e)}

    results["_timing"]["total_seconds"] = round(time.perf_counter() - cycle_start, 3)
    # Keep edition identity beside the candidate health artifact. This is
    # metadata only; it does not alter ranking, curation, or publication.
    results["_cycle_id"] = config.get("_cycle_id") or config.get("cycle_id")
    results["_edition_id"] = config.get("_edition_id") or results["_cycle_id"]
    print(f"[cycle] total seconds {results['_timing']['total_seconds']}")
    try:
        print("[cycle] stage operations_tracker")
        tracker_conn = init_db(get_db_path(config))
        try:
            results["operations_tracker"] = write_operations_status(
                tracker_conn,
                get_out_dir(config),
                cycle_results=results,
                heisenberg_enabled=heisenberg_enabled,
            )
        finally:
            tracker_conn.close()
    except Exception as e:
        results["operations_tracker"] = {"status": "degraded", "error": str(e)}
    return results


def run_forever(config: dict[str, Any] | None = None) -> None:
    """Run cycles forever with configured interval."""
    config = config or load_config()
    interval = config.get("cycle_interval_seconds", 300)

    print(f"PMN orchestrator starting. Interval: {interval}s. Press Ctrl+C to stop.")

    while not _shutdown_requested:
        cycle_start = time.time()
        try:
            if not acquire_lock():
                print("Another cycle is running. Skipping.")
                time.sleep(interval)
                continue

            results = run_once(config)
            save_cycle_result(results)
            print(f"Cycle complete: {results.get('curate', {})}")
        except Exception as e:
            print(f"Cycle failed: {e}")
        finally:
            release_lock()

        elapsed = time.time() - cycle_start
        sleep_for = max(0, interval - elapsed)
        if sleep_for > 0 and not _shutdown_requested:
            time.sleep(sleep_for)

    print("Shutdown requested. Exiting.")
