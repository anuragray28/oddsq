"""Safe OddsQ hourly production cycle with edition rollback and Telegram queueing."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.orchestrator.config import get_db_path, load_config
from pmn.orchestrator.jobs import job_publish_social_queue
from pmn.orchestrator.locks import acquire_lock, release_lock
from pmn.orchestrator.runner import RequiredSourceUnavailable, run_once
from pmn.orchestrator.state import save_cycle_result
from pmn.operator.cycle_telemetry import CycleTelemetry, collect_resource_snapshot
from pmn.operator.public_removals import (
    build_public_removal_report,
    validate_public_removal_artifact,
)
from pmn.publish.releases import (
    bootstrap_legacy_release,
    current_release,
    finalize_candidate,
    prepare_candidate,
    prune_candidates,
    prune_validation_databases,
    promote_candidate,
)
from pmn.reporter.editorial_cache import mark_editorial_cycle_status
from pmn.storage.db import connect


PUBLIC_SHELL_PATHS = (
    Path("index.html"),
    Path("about.html"),
    Path("window-1h.html"),
    Path("window-6h.html"),
    Path("window-24h.html"),
    Path("window-7d.html"),
    Path("window-30d.html"),
    Path("assets"),
)
PUBLIC_SHELL_HTML = tuple(path for path in PUBLIC_SHELL_PATHS if path.suffix == ".html")
_LOCAL_STATIC_REFERENCE = re.compile(r"(?:src|href)\s*=\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)


def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def cycle_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def copy_path(source: Path, destination: Path) -> None:
    if not source.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=True)
    else:
        shutil.copy2(source, destination)


def discard_unpromoted_candidate(candidate: Path | None, out_root: Path) -> bool:
    """Delete only an unpromoted path beneath the immutable candidate root."""
    if candidate is None or not candidate.exists():
        return True
    candidate_root = (out_root / "candidates").resolve()
    target = candidate.resolve()
    try:
        target.relative_to(candidate_root)
    except ValueError as exc:
        raise RuntimeError(f"refusing_to_discard_non_candidate_path:{target}") from exc
    shutil.rmtree(target)
    return not target.exists()


def edition_paths() -> tuple[tuple[Path, Path], ...]:
    out = ROOT / "out"
    return (
        (out / "frontend" / "v2", Path("out/frontend/v2")),
        (out / "api" / "v1", Path("out/api/v1")),
        (out / "data.json", Path("out/data.json")),
        (out / "operator" / "public_qa_latest.json", Path("out/operator/public_qa_latest.json")),
        (out / "operator" / "operations_status.json", Path("out/operator/operations_status.json")),
        (out / "jobs" / "latest_cycle.json", Path("out/jobs/latest_cycle.json")),
        (ROOT / "data.json", Path("data.json")),
    )


def _missing_static_references(shell_root: Path) -> list[str]:
    """Return local HTML resources that a static shell references but lacks."""
    root = shell_root.resolve()
    missing: list[str] = []
    for relative_html in PUBLIC_SHELL_HTML:
        html_path = root / relative_html
        if not html_path.is_file():
            missing.append(str(relative_html))
            continue
        content = html_path.read_text(encoding="utf-8", errors="replace")
        for reference in _LOCAL_STATIC_REFERENCE.findall(content):
            local_path = reference.split("?", 1)[0].split("#", 1)[0].strip()
            if not local_path or local_path.startswith(("#", "/", "data:", "mailto:", "javascript:", "http://", "https://", "//")):
                continue
            target = (root / local_path).resolve()
            try:
                target.relative_to(root)
            except ValueError:
                missing.append(f"{relative_html}:{local_path}")
                continue
            if not target.is_file():
                missing.append(f"{relative_html}:{local_path}")
    return sorted(set(missing))


def stage_public_shell(candidate: Path, *, shell_root: Path | None = None) -> None:
    """Copy the complete static shell into the candidate before it is built.

    Nginx serves only ``out/current``.  Keeping HTML, CSS, JavaScript, and
    logos inside the immutable release makes that boundary real and prevents a
    source-tree change from altering an already validated public edition.
    """
    source_root = (shell_root or ROOT).resolve()
    absent_paths = [str(relative) for relative in PUBLIC_SHELL_PATHS if not (source_root / relative).exists()]
    if absent_paths:
        raise RuntimeError("static_shell_missing_paths:" + ",".join(absent_paths))
    missing_references = _missing_static_references(source_root)
    if missing_references:
        raise RuntimeError("static_shell_missing_references:" + ",".join(missing_references))
    for relative in PUBLIC_SHELL_PATHS:
        copy_path(source_root / relative, candidate / relative)


def backup_edition(identifier: str) -> Path:
    backup = ROOT / "backups" / "editions" / identifier
    for source, relative in edition_paths():
        copy_path(source, backup / relative)
    (backup / "MANIFEST.json").write_text(json.dumps({
        "edition_id": identifier,
        "created_at": utc(),
        "paths": [str(relative) for _, relative in edition_paths()],
    }, indent=2), encoding="utf-8")
    editions_root = backup.parent
    older = sorted((path for path in editions_root.iterdir() if path.is_dir()), key=lambda path: path.name, reverse=True)
    for stale in older[3:]:
        shutil.rmtree(stale, ignore_errors=True)
    return backup


def restore_edition(backup: Path) -> None:
    for destination, relative in edition_paths():
        source = backup / relative
        if not source.exists():
            continue
        if destination.is_dir():
            shutil.rmtree(destination)
        elif destination.exists():
            destination.unlink()
        copy_path(source, destination)


def editorial_coverage_passed(results: dict[str, Any]) -> tuple[bool, str]:
    """Require every published story to be provider-written and judge-approved.

    Rejected drafts remain useful operator evidence, but they are omitted from
    the candidate edition rather than replaced with public deterministic copy.
    """
    publish = results.get("publish_frontend") or {}
    if publish.get("status") == "degraded" or publish.get("error"):
        return False, "writer_stage_degraded"
    batch = publish.get("batch_write") or {}
    requested = int(batch.get("requested") or 0)
    covered = int(batch.get("covered") or 0)
    if covered != requested:
        return False, "editorial_candidates_not_fully_covered"
    provenance = batch.get("provenance_counts") or {}
    provenance_total = sum(int(value or 0) for value in provenance.values())
    if provenance_total != covered:
        return False, "editorial_provenance_incomplete"
    deterministic = int(provenance.get("deterministic_raw") or 0)
    provider_backed = provenance_total - deterministic
    public_omitted = int(batch.get("public_omitted") or 0)
    public_provider_backed = int(batch.get("public_provider_backed") or 0)
    public_deterministic = int(
        publish.get("deterministic_stories_published")
        or batch.get("public_deterministic_raw")
        or 0
    )
    if public_deterministic:
        return False, "editorial_deterministic_copy_published"
    if int(batch.get("budget_forced_raw") or 0) > 0 and public_omitted < deterministic:
        return False, "editorial_budget_forced_raw_copy"
    if requested and provider_backed <= 0 and public_omitted < deterministic:
        return False, "editorial_provider_produced_no_accepted_copy"
    if deterministic and public_omitted < deterministic:
        return False, "editorial_rejected_copy_not_fully_omitted"
    # Lifecycle copy-reuse legitimately carries still-valid provider-authored,
    # judge-approved stories from earlier cycles into the public inventory
    # without a fresh batch write. Count them so the consistency check compares
    # like with like; anything beyond fresh + reused provider copy still fails.
    reused_provider_backed = int(publish.get("reused_provider_stories_published") or 0)
    if public_provider_backed > provider_backed + reused_provider_backed:
        return False, "editorial_public_provenance_inconsistent"
    judge = batch.get("editorial_judge") or {}
    if requested and not judge.get("required"):
        return False, "editorial_judge_not_required"
    if requested and not str(judge.get("prompt_version") or "").strip():
        return False, "editorial_judge_prompt_unversioned"
    if requested and int(judge.get("accepted") or 0) != provider_backed:
        return False, "editorial_judge_coverage_incomplete"
    # The current public inventory also contains unexpired provider-authored
    # lifecycle stories from earlier cycles. It must cover this cycle's fresh
    # provider-backed signals, but it is not required to equal that smaller
    # fresh count exactly.
    if int(publish.get("provider_stories_published") or 0) < public_provider_backed:
        return False, "editorial_public_story_count_inconsistent"
    if requested and provider_backed <= 0:
        # A provider/judge outage may reject every fresh draft. The cycle can
        # still publish refreshed special rails, trustworthy lifecycle memory,
        # or an intentionally empty new-story set, provided every unapproved
        # draft was omitted and no deterministic copy reached the public edition.
        return True, "passed_no_new_approved_editorial_copy"
    return True, "passed"


def kimi_passed(results: dict[str, Any]) -> tuple[bool, str]:
    """Backward-compatible alias for the provider-neutral launch gate."""
    return editorial_coverage_passed(results)


@contextmanager
def staged_output_environment(candidate: Path, *, public_source_keys: set[str] | None = None):
    """Route every active publisher into one isolated candidate tree."""
    overrides = {
        "PMN_OUT_DIR": str(candidate),
        "PMN_API_OUT_DIR": str(candidate / "api" / "v1"),
        "PMN_CARDS_DIR": str(candidate / "social" / "cards"),
        "PMN_JOBS_DIR": str(candidate / "jobs"),
        "PMN_PUBLIC_SOURCE_KEYS": ",".join(sorted(public_source_keys or {"polymarket"})),
    }
    previous = {key: os.environ.get(key) for key in overrides}
    os.environ.update(overrides)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def write_record(record: dict[str, Any]) -> None:
    """Compatibility helper backed by fsynced atomic telemetry writes."""
    CycleTelemetry(ROOT / "out" / "operator").record(record)


def cycle_resource_snapshot(
    config: dict[str, Any] | None,
    *,
    duration_seconds: float | None = None,
    starting_snapshot: dict[str, Any] | None = None,
    retention_outcome: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect terminal resource evidence without affecting publication."""
    try:
        active_config = config or load_config()
        state_path = active_config.get("retention_state_path") or (
            ROOT / "out" / "operator" / "retention_state.json"
        )
        # This entrypoint is driven by the hourly systemd timer. A dedicated
        # override supports other deployments without trusting the legacy
        # run-forever interval setting.
        schedule_seconds = float(os.environ.get("PMN_CYCLE_SCHEDULE_SECONDS", "3600"))
        return collect_resource_snapshot(
            db_path=get_db_path(active_config),
            out_dir=ROOT / "out",
            storage_budget_bytes=int(
                active_config.get("storage_db_budget_bytes", 6 * 1024 * 1024 * 1024)
            ),
            cycle_interval_seconds=schedule_seconds,
            cycle_duration_seconds=duration_seconds,
            starting_snapshot=starting_snapshot,
            retention_outcome=retention_outcome,
            retention_state_path=state_path,
        )
    except Exception as exc:
        return {"status": "unavailable", "error_type": type(exc).__name__, "captured_at": utc()}


def main() -> int:
    identifier = cycle_id()
    started = utc()
    start = time.perf_counter()
    telemetry = CycleTelemetry(ROOT / "out" / "operator")
    base_record = {
        "schema_version": 1,
        "cycle_id": identifier,
        "started_at": started,
        "pid": os.getpid(),
        "trigger": "systemd",
        "stage": "preflight",
        "publication": "not_attempted",
        "heisenberg_requests": 0,
    }
    if not acquire_lock(wait_seconds=0, cycle_id=identifier):
        write_record({"cycle_id": identifier, "started_at": started, "status": "skipped", "failure_reason": "cycle_lock_held", "heisenberg_requests": 0})
        return 75

    out_root = ROOT / "out"
    candidate: Path | None = None
    previous_release: Path | None = None
    promoted_release: Path | None = None
    results: dict[str, Any] = {}
    config: dict[str, Any] | None = None
    base_config: dict[str, Any] | None = None
    resource_start: dict[str, Any] = {}
    cache_status_count = 0
    try:
        base_config = load_config()
        resource_start = cycle_resource_snapshot(base_config)
        base_record["resources_start"] = resource_start
        telemetry.start(base_record)
        previous_release = current_release(out_root)
        if previous_release is None:
            # Capture the exact pre-migration public state once. From this
            # point onward rollback is one atomic pointer swap, not a copy-back
            # operation after live files have already been overwritten.
            previous_release = bootstrap_legacy_release(
                ROOT,
                out_root,
                f"bootstrap_{identifier}",
            )
        candidate = prepare_candidate(out_root, identifier)
        # A normal data cycle must inherit the already-validated live shell.
        # Deployments may overlay a release atomically; rebuilding from a
        # partially synced source tree would otherwise discard its assets late
        # in the cycle and fail public QA after expensive collection work.
        stage_public_shell(candidate, shell_root=previous_release or ROOT)
        telemetry.heartbeat({**base_record, "candidate_path": str(candidate)}, "candidate_prepared")

        configured_sources = {str(source).strip().lower() for source in base_config.get("sources", [])}
        public_source_keys = {"polymarket"}
        if base_config.get("kalshi_public_enabled", False) and "kalshi" in configured_sources:
            public_source_keys.add("kalshi")
        with staged_output_environment(candidate, public_source_keys=public_source_keys):
            config = dict(base_config)
            config["out_dir"] = str(candidate)
            # Retention cadence must survive immutable candidate/release swaps.
            config["retention_state_path"] = str(
                ROOT / "out" / "operator" / "retention_state.json"
            )
            config["cycle_id"] = identifier
            config["_cycle_id"] = identifier
            config["_edition_id"] = identifier
            config["publish_social"] = False
            config["social_telegram_live"] = False
            config["heisenberg_enabled"] = False
            config["heisenberg_long_history_enabled"] = False
            results = run_once(config)
            removal_report = build_public_removal_report(
                previous_release,
                candidate,
                cycle_id=identifier,
            )
            results["public_removals"] = {
                key: value
                for key, value in removal_report.items()
                if key != "decisions"
            }
            telemetry.heartbeat({**base_record, "candidate_path": str(candidate)}, "qa")
            qa = results.get("public_qa") or {}
            if qa.get("safe_to_publish") != "yes" or qa.get("status") != "pass":
                raise RuntimeError("public_qa_rejected:" + json.dumps(qa.get("risks") or []))
            heis = results.get("detect_heisenberg_long") or {}
            if int(heis.get("heisenberg_requests") or 0) != 0:
                raise RuntimeError("heisenberg_request_detected")
            writer_ok, writer_reason = editorial_coverage_passed(results)
            if not writer_ok:
                raise RuntimeError(writer_reason)
            save_cycle_result(results)
            manifest = finalize_candidate(
                candidate,
                identifier,
                metadata={
                    "qa_status": qa.get("status"),
                    "safe_to_publish": qa.get("safe_to_publish"),
                    "heisenberg_requests": 0,
                    "timing": results.get("_timing"),
                    "fetch": results.get("fetch"),
                    "public_removals": results.get("public_removals"),
                },
            )
            validate_public_removal_artifact(
                candidate,
                cycle_id=identifier,
                manifest=manifest,
            )

        promoted_release, previous_release = promote_candidate(
            out_root,
            candidate,
            identifier,
        )
        telemetry.heartbeat({**base_record, "candidate_path": str(candidate), "current_release_after": str(promoted_release)}, "promoted")
        results["_publication"] = {
            "edition_id": identifier,
            "status": "published",
            "release": str(promoted_release),
            "previous_release": str(previous_release) if previous_release else None,
        }
        save_cycle_result(results)

        telegram: dict[str, Any] = {"status": "disabled"}
        if os.environ.get("PMN_TELEGRAM_AFTER_PUBLISH", "0").lower() in {"1", "true", "yes"}:
            social_config = dict(config)
            # Queue the exact approved edition, but do not send before the
            # rendered launch audit. The five-minute dispatcher owns delivery.
            social_config["social_telegram_live"] = False
            social_config["social_require_current_edition"] = True
            social_config["social_current_edition_path"] = str(
                out_root / "current" / "frontend" / "v2" / "home.json"
            )
            try:
                conn = connect(get_db_path(config))
                try:
                    telegram = {"status": "queued", **job_publish_social_queue(social_config, conn=conn)}
                    conn.commit()
                finally:
                    conn.close()
            except Exception as exc:
                # Telegram is downstream of an already-approved atomic public
                # release. Record the queue defect for recovery without
                # misclassifying or reverting a valid website publication.
                telegram = {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "recovery": "retry_queue_from_current_approved_edition",
                }

        # Cache copy becomes reusable only after QA, state persistence, and
        # current-edition Telegram queueing all complete successfully.
        cache_conn = connect(get_db_path(config))
        try:
            cache_status_count = mark_editorial_cycle_status(
                cache_conn,
                identifier,
                "approved_edition",
            )
            cache_conn.commit()
        finally:
            cache_conn.close()
        duration_seconds = round(time.perf_counter() - start, 3)
        record = {
            "cycle_id": identifier,
            "started_at": started,
            "ended_at": utc(),
            "duration_seconds": duration_seconds,
            "status": "published",
            "publication": "success",
            "failure_reason": None,
            "edition_id": identifier,
            "release": str(promoted_release),
            "retained_edition": str(previous_release) if previous_release else None,
            "heisenberg_requests": 0,
            "qa": qa,
            "fetch": results.get("fetch"),
            "source_diagnostics": (results.get("normalize") or {}).get("source_diagnostics"),
            "timing": results.get("_timing"),
            "publish": results.get("publish_frontend"),
            "retention": results.get("retention"),
            "resources": cycle_resource_snapshot(
                config,
                duration_seconds=duration_seconds,
                starting_snapshot=resource_start,
                retention_outcome=results.get("retention"),
            ),
            "editorial_cache_approved": cache_status_count,
            "telegram": telegram,
        }
        telemetry.finish(record)
        return 0
    except RequiredSourceUnavailable as exc:
        # Required-source incompleteness is a data-availability outcome, not a
        # valid partial edition and not a structural process failure. Preserve
        # the atomic current pointer and finish successfully without promotion.
        partial_results = getattr(exc, "cycle_results", None)
        if not isinstance(partial_results, dict):
            partial_results = getattr(exc, "partial_results", None)
        results = dict(partial_results) if isinstance(partial_results, dict) else dict(results)
        try:
            retained_release = current_release(out_root) or previous_release
        except Exception:
            retained_release = previous_release

        candidate_path = str(candidate) if candidate else None
        candidate_discarded = False
        candidate_discard_error: str | None = None
        try:
            candidate_discarded = discard_unpromoted_candidate(candidate, out_root)
            if candidate_discarded:
                candidate = None
        except Exception as cleanup_exc:
            candidate_discard_error = f"{type(cleanup_exc).__name__}: {cleanup_exc}"

        duration_seconds = round(time.perf_counter() - start, 3)
        source_stage = str(getattr(exc, "stage", "required_source") or "required_source")
        source_name = str(getattr(exc, "source", "unknown") or "unknown")
        reason_code = str(
            getattr(exc, "reason_code", "required_source_unavailable")
            or "required_source_unavailable"
        )
        detail = str(getattr(exc, "detail", str(exc)) or str(exc))
        source_diagnostics = (results.get("normalize") or {}).get("source_diagnostics")
        results["_publication"] = {
            "edition_id": identifier,
            "status": "completed_degraded",
            "publication": "retained_last_known_good",
            "promotion": "not_attempted",
            "retained_release": str(retained_release) if retained_release else None,
        }
        results["_degraded"] = {
            "reason": "required_source_unavailable",
            "stage": source_stage,
            "source": source_name,
            "reason_code": reason_code,
            "detail": detail,
        }
        cycle_result_path: str | None = None
        cycle_result_save_error: str | None = None
        try:
            # The staged output environment has already unwound here, so this
            # operator diagnostic is written to root out/jobs, never out/current
            # and never the discarded candidate.
            cycle_result_path = str(save_cycle_result(results))
        except Exception as save_exc:
            cycle_result_save_error = f"{type(save_exc).__name__}: {save_exc}"
        record = {
            "cycle_id": identifier,
            "started_at": started,
            "ended_at": utc(),
            "duration_seconds": duration_seconds,
            "status": "completed_degraded",
            "publication": "retained_last_known_good",
            "promotion": "not_attempted",
            "degraded_reason": "required_source_unavailable",
            "failure_reason": None,
            "source": source_name,
            "stage": source_stage,
            "reason_code": reason_code,
            "detail": detail,
            "candidate": candidate_path,
            "candidate_discarded": candidate_discarded,
            "candidate_discard_error": candidate_discard_error,
            "retained_edition": str(retained_release) if retained_release else None,
            "heisenberg_requests": int(
                ((results.get("detect_heisenberg_long") or {}).get("heisenberg_requests") or 0)
            ),
            "fetch": results.get("fetch"),
            "source_diagnostics": source_diagnostics,
            "diagnostics": {
                "stage": source_stage,
                "source": source_name,
                "reason_code": reason_code,
                "detail": detail,
                "source_diagnostics": source_diagnostics,
            },
            "cycle_result_path": cycle_result_path,
            "cycle_result_save_error": cycle_result_save_error,
            "timing": results.get("_timing"),
            "retention": results.get("retention"),
            "resources": cycle_resource_snapshot(
                config or base_config,
                duration_seconds=duration_seconds,
                starting_snapshot=resource_start,
                retention_outcome=results.get("retention"),
            ),
            "telegram": {"status": "not_attempted"},
        }
        telemetry.finish(record, status="completed_degraded")
        return 0
    except Exception as exc:
        if config is not None:
            try:
                cache_conn = connect(get_db_path(config))
                try:
                    cache_status_count = mark_editorial_cycle_status(
                        cache_conn,
                        identifier,
                        "rejected_cycle_recovery_candidate",
                        from_statuses=("cycle_candidate", "approved_edition"),
                    )
                    cache_conn.commit()
                finally:
                    cache_conn.close()
            except Exception:
                pass
        try:
            retained_release = current_release(out_root) or previous_release
        except Exception:
            retained_release = previous_release
        duration_seconds = round(time.perf_counter() - start, 3)
        record = {
            "cycle_id": identifier,
            "started_at": started,
            "ended_at": utc(),
            "duration_seconds": duration_seconds,
            "status": "failed",
            "publication": "retained_last_known_good",
            "failure_reason": str(exc),
            "candidate": str(candidate) if candidate else None,
            "retained_edition": str(retained_release) if retained_release else None,
            "heisenberg_requests": int(((results.get("detect_heisenberg_long") or {}).get("heisenberg_requests") or 0)),
            "editorial_cache_recovery_candidates": cache_status_count,
            "source_diagnostics": (results.get("normalize") or {}).get("source_diagnostics"),
            "retention": results.get("retention"),
            "resources": cycle_resource_snapshot(
                config or base_config,
                duration_seconds=duration_seconds,
                starting_snapshot=resource_start,
                retention_outcome=results.get("retention"),
            ),
            "traceback": traceback.format_exc(limit=8),
        }
        telemetry.finish(record, status="failed")
        return 1
    finally:
        try:
            preserve = (candidate,) if candidate is not None and candidate.exists() else ()
            prune_candidates(out_root, retain=3, preserve=preserve)
            prune_validation_databases(out_root, max_age_hours=6)
        except OSError:
            # Housekeeping cannot change the publication result. A later cycle
            # will retry it while the immutable current release remains valid.
            pass
        release_lock()


if __name__ == "__main__":
    raise SystemExit(main())
