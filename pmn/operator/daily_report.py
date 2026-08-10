from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..learning.component_health import evaluate_component_health, write_component_health_report
from ..learning.token_roi import summarize_token_roi, write_token_roi_report
from ..orchestrator.config import get_out_dir


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _load_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _latest_cycle(out_dir: Path) -> dict[str, Any]:
    return _load_json(out_dir / "jobs" / "latest_cycle.json", {})


def build_daily_operator_report(
    *,
    out_dir: str | Path | None = None,
    cycle_results: dict[str, Any] | None = None,
    public_qa: dict[str, Any] | None = None,
    token_roi: dict[str, Any] | None = None,
    component_health: dict[str, Any] | None = None,
) -> str:
    base = Path(out_dir) if out_dir is not None else get_out_dir()
    cycle = _latest_cycle(base)
    results = cycle_results if cycle_results is not None else cycle.get("results", {}) if isinstance(cycle, dict) else {}
    qa = public_qa if public_qa is not None else _load_json(base / "operator" / "public_qa_latest.json", {})
    health = component_health if component_health is not None else evaluate_component_health(results)
    roi = token_roi if token_roi is not None else _load_json(base / "operator" / "token_roi_latest.json", summarize_token_roi([]))

    lead = qa.get("lead_headline") or _safe_get(_load_json(base / "frontend" / "v2" / "home.json", {}), ["lead", "headline"])
    fetch = results.get("fetch", {}) if isinstance(results, dict) else {}
    normalize = results.get("normalize", {}) if isinstance(results, dict) else {}
    event = results.get("event_thinking", {}) if isinstance(results, dict) else {}
    heis = results.get("detect_heisenberg_long", {}) if isinstance(results, dict) else {}
    publish = results.get("publish_frontend", {}) if isinstance(results, dict) else {}

    lines = [
        "# PMN Daily Operator Report",
        "",
        f"Generated: {_utc_now()}",
        f"Latest cycle: {'current run (not yet saved)' if cycle_results is not None else (cycle.get('cycle_at') if isinstance(cycle, dict) else 'unknown')}",
        "",
        "## Executive status",
        f"- status: {health.get('overall_status', 'unknown')}",
        f"- safe_to_publish: {qa.get('safe_to_publish', 'unknown')}",
        f"- public_quality_score: {qa.get('score', 'unknown')}",
        f"- current_lead: {lead or 'none'}",
        "",
        "## Cycle summary",
        f"- fetch_count: {fetch.get('count', fetch.get('polymarket', 'unknown')) if isinstance(fetch, dict) else 'unknown'}",
        f"- normalize_total: {normalize.get('total', normalize.get('stored', 'unknown')) if isinstance(normalize, dict) else 'unknown'}",
        f"- event_packets: {event.get('packets', 'unknown') if isinstance(event, dict) else 'unknown'}",
        f"- heisenberg_available: {heis.get('heisenberg_available', 'unknown') if isinstance(heis, dict) else 'unknown'}",
        f"- heisenberg_markets_checked: {heis.get('markets_checked', 'unknown') if isinstance(heis, dict) else 'unknown'}",
        f"- writer_mode: {publish.get('writer_mode', 'unknown') if isinstance(publish, dict) else 'unknown'}",
        "",
        "## Public QA",
        f"- safe_to_publish: {qa.get('safe_to_publish', 'unknown')}",
        f"- items_checked: {qa.get('items_checked', 0)}",
        "- risks:",
    ]
    lines.extend([f"  - {risk}" for risk in qa.get("risks", [])] or ["  - none"])
    lines.append("- warnings:")
    lines.extend([f"  - {warning}" for warning in qa.get("warnings", [])] or ["  - none"])
    lines.extend([
        "",
        "## Component health",
        f"- overall_status: {health.get('overall_status', 'unknown')}",
        f"- failed_components: {', '.join(health.get('failed_components') or []) or 'none'}",
        f"- degraded_components: {', '.join(health.get('degraded_components') or []) or 'none'}",
        "- risks:",
    ])
    lines.extend([f"  - {risk}" for risk in health.get("risks", [])] or ["  - none"])
    lines.extend([
        "",
        "## Token ROI",
        f"- calls: {roi.get('calls', 0)}",
        f"- total_tokens_estimated: {roi.get('total_tokens_estimated', 0)}",
        f"- accepted_decisions: {roi.get('accepted_decisions', 0)}",
        f"- average_score_lift: {roi.get('average_score_lift', 0)}",
        "- lessons:",
    ])
    lines.extend([f"  - {lesson}" for lesson in roi.get("lessons", [])] or ["  - none"])
    runtime = health.get("runtime_config") or {}
    lines.extend([
        "",
        "## Runtime/service/config",
        f"- PMN_HERMES_ENABLED: {runtime.get('PMN_HERMES_ENABLED')}",
        f"- PMN_OUT_DIR: {runtime.get('PMN_OUT_DIR')}",
        f"- PMN_DB_PATH: {runtime.get('PMN_DB_PATH')}",
        f"- HEISENBERG_API_TOKEN_present: {runtime.get('HEISENBERG_API_TOKEN_present')}",
        f"- HEISENBERG_API_KEY_present: {runtime.get('HEISENBERG_API_KEY_present')}",
        f"- systemd: {json.dumps(runtime.get('systemd') or {}, ensure_ascii=False)}",
        "",
        "## Recommended next actions",
    ])
    if qa.get("safe_to_publish") == "no":
        lines.append("- Keep static site alive but block premium/public confidence until QA risks are fixed.")
    if isinstance(heis, dict) and heis.get("enabled", True) and not heis.get("heisenberg_available"):
        lines.append("- Add HEISENBERG_API_TOKEN or HEISENBERG_API_KEY to the actual production cycle service environment.")
    if publish.get("writer_mode") == "rule_based" if isinstance(publish, dict) else False:
        lines.append("- Hermes loop remains in fallback mode; enable only compact top-candidate QA/rewrite when token budget allows.")
    if not lines[-1].startswith("-"):
        lines.append("- none")
    lines.append("")
    return "\n".join(lines)


def write_daily_operator_report(
    *,
    out_dir: str | Path | None = None,
    cycle_results: dict[str, Any] | None = None,
    public_qa: dict[str, Any] | None = None,
) -> dict[str, Path]:
    base = Path(out_dir) if out_dir is not None else get_out_dir()
    provided_cycle_results = cycle_results is not None
    results = cycle_results if provided_cycle_results else (_latest_cycle(base).get("results", {}) or {})
    health = evaluate_component_health(results)
    write_component_health_report(health, base)
    roi = _load_json(base / "operator" / "token_roi_latest.json", summarize_token_roi([]))
    write_token_roi_report(roi, base)
    report = build_daily_operator_report(
        out_dir=base,
        cycle_results=results if provided_cycle_results else None,
        public_qa=public_qa,
        token_roi=roi,
        component_health=health,
    )
    dest = base / "operator" / "reports"
    dest.mkdir(parents=True, exist_ok=True)
    stamp = _utc_now().replace(":", "").replace("-", "").replace(".", "")
    latest = dest / "latest_daily_operator_report.md"
    timestamped = dest / f"daily_operator_report_{stamp}.md"
    latest.write_text(report, encoding="utf-8")
    timestamped.write_text(report, encoding="utf-8")

    # Compatibility path used by existing Hermes/operator tooling.
    hermes_dest = base / "hermes" / "reports"
    hermes_dest.mkdir(parents=True, exist_ok=True)
    hermes_latest = hermes_dest / "latest_operator_report.md"
    hermes_timestamped = hermes_dest / f"operator_report_{stamp}.md"
    hermes_latest.write_text(report, encoding="utf-8")
    hermes_timestamped.write_text(report, encoding="utf-8")
    return {
        "latest_path": latest,
        "timestamped_path": timestamped,
        "hermes_latest_path": hermes_latest,
        "hermes_timestamped_path": hermes_timestamped,
    }


def _safe_get(obj: Any, path: list[str]) -> Any:
    cur = obj
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur
