from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from ..orchestrator.config import get_out_dir


CRITICAL_STAGES = (
    "fetch",
    "normalize",
    "market_intel_lifecycle",
    "publish_frontend",
    "publish_static_api",
    "public_qa",
)


def evaluate_component_health(results: dict[str, Any] | None) -> dict[str, Any]:
    results = results or {}
    degraded: list[str] = []
    failed: list[str] = []
    risks: list[str] = []
    components: dict[str, dict[str, Any]] = {}

    for stage, value in results.items():
        row = value if isinstance(value, dict) else {"value": value}
        status = str(row.get("status") or "healthy").lower()
        error = row.get("error") or row.get("last_error")
        if error or status in {"degraded", "failed", "fail", "error", "offline"}:
            if status in {"failed", "fail", "error"}:
                failed.append(stage)
            else:
                degraded.append(stage)
        components[stage] = {
            "status": "failed" if stage in failed else "degraded" if stage in degraded else "healthy",
            "error": str(error) if error else None,
            "summary": _stage_summary(stage, row),
        }

    for stage in CRITICAL_STAGES:
        if stage not in results:
            degraded.append(stage)
            components[stage] = {"status": "missing", "error": None, "summary": "Stage did not run or was not reported."}

    heis = results.get("detect_heisenberg_long") or {}
    if isinstance(heis, dict) and heis.get("enabled", True) and not heis.get("heisenberg_available"):
        risks.append("Heisenberg long-window history unavailable to this runtime; 7d/15d/21d/30d intelligence is degraded.")
    pub = results.get("publish_frontend") or {}
    if isinstance(pub, dict) and pub.get("writer_mode") == "rule_based":
        risks.append("Hermes writer is disabled or unavailable; public copy used deterministic fallback.")

    overall = "failed" if failed else "degraded" if degraded or risks else "healthy"
    return {
        "overall_status": overall,
        "failed_components": sorted(set(failed)),
        "degraded_components": sorted(set(degraded)),
        "risks": risks,
        "components": components,
        "runtime_config": runtime_config_snapshot(),
    }


def write_component_health_report(health: dict[str, Any], out_dir: str | Path | None = None) -> Path:
    base = Path(out_dir) if out_dir is not None else get_out_dir()
    dest = base / "operator" / "component_health_latest.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(health, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return dest


def runtime_config_snapshot() -> dict[str, Any]:
    """Report booleans only for secret-bearing runtime config."""
    return {
        "PMN_HERMES_ENABLED": os.environ.get("PMN_HERMES_ENABLED"),
        "PMN_OUT_DIR": os.environ.get("PMN_OUT_DIR"),
        "PMN_DB_PATH": os.environ.get("PMN_DB_PATH"),
        "HEISENBERG_API_TOKEN_present": bool(os.environ.get("HEISENBERG_API_TOKEN")),
        "HEISENBERG_API_KEY_present": bool(os.environ.get("HEISENBERG_API_KEY")),
        "systemd": _systemd_snapshot(),
    }


def _stage_summary(stage: str, row: dict[str, Any]) -> str:
    if stage == "fetch":
        return f"Fetched {row.get('count', row.get('polymarket', row.get('events', 'unknown')))} raw records."
    if stage == "normalize":
        return f"Normalized {row.get('total', row.get('stored', 'unknown'))} markets."
    if stage == "market_intel_lifecycle":
        return (
            f"Checked canonical public windows for "
            f"{row.get('total_active_markets', 'unknown')} active markets."
        )
    if stage == "detect_heisenberg_long":
        return f"Checked {row.get('markets_checked', 0)} markets; Heisenberg available={bool(row.get('heisenberg_available'))}."
    if stage == "publish_frontend":
        return f"Published frontend={row.get('frontend_v2')} stories={row.get('story_pages', 0)} writer={row.get('writer_mode')}."
    return ", ".join(f"{k}={v}" for k, v in list(row.items())[:5])


def _systemd_snapshot() -> dict[str, Any]:
    """Best-effort local service status without failing tests or non-systemd dev."""
    services = ["pmn-cycle.timer", "pmn-cycle.service", "pmn-web.service"]
    out: dict[str, Any] = {}
    for svc in services:
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", svc],
                text=True,
                capture_output=True,
                timeout=2,
                check=False,
            )
            out[svc] = proc.stdout.strip() or proc.stderr.strip() or "unknown"
        except Exception:
            out[svc] = "unknown"
    return out
