"""Fail fast after an editorial-provider outage, before expensive collection."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.orchestrator.config import load_config
from pmn.reporter.hermes_engine import (
    _provider_failure_kind,
    build_hermes_cli_client,
)

LATEST_CYCLE = ROOT / "out" / "operator" / "production_cycle_latest.json"
LATEST_READINESS = ROOT / "out" / "operator" / "provider_readiness_latest.json"


def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def provider_preflight_required(latest: dict[str, Any]) -> bool:
    """Retry cheaply only while the last full cycle is provider-blocked."""
    reason = str(latest.get("failure_reason") or "").lower()
    return str(latest.get("status") or "").lower() == "failed" and (
        "editorial_provider" in reason
        or "provider_unavailable" in reason
        or "quota_exhausted" in reason
        or "usage limit" in reason
    )


def _write_atomic(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _enabled(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _readiness_timeout_seconds() -> int:
    """Use the production writer bound unless an explicit probe bound is set.

    A 90-second probe was shorter than the configured Gemini writer allowance
    and blocked every future cycle before the fallback provider could run.
    """
    raw = (
        os.environ.get("PMN_PROVIDER_READINESS_TIMEOUT_SECONDS")
        or os.environ.get("PMN_HERMES_TIMEOUT_SECONDS")
        or "300"
    )
    try:
        return max(30, min(int(raw), 600))
    except (TypeError, ValueError):
        return 300


def _provider_candidates(provider: str, model: str) -> list[tuple[str, str]]:
    """Return the primary and an actually distinct configured fallback."""
    candidates = [(provider, model)]
    if not _enabled(os.environ.get("PMN_HERMES_FALLBACK_ENABLED", "1")):
        return candidates
    fallback = (
        str(os.environ.get("PMN_HERMES_FALLBACK_PROVIDER") or provider).strip(),
        str(os.environ.get("PMN_HERMES_FALLBACK_MODEL") or model).strip(),
    )
    if fallback != candidates[0]:
        candidates.append(fallback)
    return candidates


def run_readiness(
    *,
    latest_cycle: Path = LATEST_CYCLE,
    output: Path = LATEST_READINESS,
    client_factory: Callable[..., Callable[[str], str] | None] = build_hermes_cli_client,
) -> int:
    latest = _read_json(latest_cycle)
    provider = str(os.environ.get("PMN_HERMES_PROVIDER") or "")
    model = str(os.environ.get("PMN_HERMES_MODEL") or "")
    checked_at = utc()

    if not provider_preflight_required(latest):
        _write_atomic(output, {
            "status": "not_required",
            "checked_at": checked_at,
            "provider": provider,
            "model": model,
            "last_cycle_status": latest.get("status"),
        })
        return 0

    config = load_config()
    timeout_seconds = _readiness_timeout_seconds()
    failures: list[dict[str, str]] = []
    for candidate_provider, candidate_model in _provider_candidates(provider, model):
        client = client_factory(
            config,
            provider_override=candidate_provider,
            model_override=candidate_model,
            timeout_override=timeout_seconds,
        )
        if client is None:
            failures.append({"provider": candidate_provider, "model": candidate_model, "kind": "provider_unavailable"})
            continue
        try:
            response = str(client(
                "OddsQ production provider readiness check. Reply with exactly READY "
                "and no other text."
            )).strip()
        except Exception as exc:
            kind, _ = _provider_failure_kind(exc)
            failures.append({"provider": candidate_provider, "model": candidate_model, "kind": kind})
            continue
        # Hermes quiet mode may emit a safe session identifier around model text.
        if re.search(r"(?im)^\s*READY\s*$", response):
            _write_atomic(output, {
                "status": "passed",
                "checked_at": checked_at,
                "provider": candidate_provider,
                "model": candidate_model,
                "timeout_seconds": timeout_seconds,
                "fallback_used": bool(failures),
            })
            print("[provider-readiness] passed", flush=True)
            return 0
        failures.append({"provider": candidate_provider, "model": candidate_model, "kind": "unexpected_response"})

    failure_kind = failures[-1]["kind"] if failures else "provider_unavailable"
    _write_atomic(output, {
        "status": "failed",
        "checked_at": checked_at,
        "provider": provider,
        "model": model,
        "timeout_seconds": timeout_seconds,
        "failure_kind": failure_kind,
        "attempts": failures,
    })
    print(f"[provider-readiness] blocked: {failure_kind}", flush=True)
    return 78


if __name__ == "__main__":
    raise SystemExit(run_readiness())
