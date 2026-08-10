"""OddsQ Phase 2 launch run: one complete Polymarket-only cycle with metrics."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("PMN_HERMES_ENABLED", "1")
os.environ.setdefault("PMN_HERMES_PROVIDER", "kimi-coding")
os.environ.setdefault("PMN_HERMES_MODEL", "kimi-k2.7-code")
os.environ.setdefault("PMN_HERMES_MAX_TURNS", "1")
os.environ.setdefault("PMN_HERMES_TIMEOUT_SECONDS", "300")
os.environ.setdefault("PMN_PUBLISH_SOCIAL", "0")
os.environ.setdefault("PMN_SOCIAL_TELEGRAM_LIVE", "0")
os.environ.setdefault("PYTHONUNBUFFERED", "1")

from pmn.orchestrator.runner import run_once
from pmn.orchestrator.config import load_config, get_out_dir


def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def extract_metrics(results: dict) -> dict:
    timing = results.get("_timing", {}) or {}
    stages = timing.get("stages", {})
    total = timing.get("total_seconds", 0)

    fetch = results.get("fetch", {}) or {}
    normalize = results.get("normalize", {}) or {}
    lifecycle = results.get("market_intel_lifecycle", {}) or {}
    detect = results.get("detect", {}) or {}
    detect_heisenberg = results.get("detect_heisenberg_long", {}) or {}
    curate = results.get("curate", {}) or {}
    engine = results.get("engine", {}) or {}
    publish = results.get("publish_frontend", {}) or {}
    public_qa = results.get("public_qa", {}) or {}
    health = results.get("health", {}) or {}
    six_hour = lifecycle.get("six_hour", {}) or {}
    windows = lifecycle.get("windows", {}) or {}
    native_coverage = {}
    for w in ("1h", "6h", "24h", "7d", "30d"):
        win = windows.get(w, {}) or {}
        native_coverage[w] = {
            "checked": win.get("checked", 0),
            "skipped": win.get("skipped", 0),
            "candidates": win.get("candidates_found", 0),
        }

    return {
        "run": "launch_phase2",
        "started_at": utc(),
        "total_seconds": total,
        "stage_timings": stages,
        "market_counts": {
            "fetched": fetch.get("polymarket", {}).get("count", fetch.get("count", 0)),
            "normalized": normalize.get("total", normalize.get("count", 0)),
            "active": health.get("active_markets", 0),
            "total_snapshots": health.get("total_snapshots", 0),
        },
        "six_hour": {
            "requests": six_hour.get("requests", 0),
            "failed_or_missing": six_hour.get("failed_or_missing", 0),
            "concurrency": six_hour.get("concurrency", 0),
            "elapsed_seconds": six_hour.get("elapsed_seconds", 0),
        },
        "native_field_coverage": native_coverage,
        "candidate_funnel": {
            "scored": curate.get("scored", 0),
            "lead": curate.get("lead", 0),
            "hot": curate.get("hot", 0),
            "sharp": curate.get("sharp", 0),
            "browse": curate.get("browse", 0),
            "engine_routed": engine.get("routed", 0),
            "engine_publishable": engine.get("publishable", 0),
        },
        "kimi_writer": {
            "writer_mode": publish.get("writer_mode", "unknown"),
            "variants_generated": publish.get("variants_generated", 0),
            "variants_selected": publish.get("variants_selected", 0),
            "quality_failures": publish.get("quality_failures", 0),
            "story_quality_filtered": publish.get("story_quality_filtered", 0),
            "stories_persisted": publish.get("stories_persisted", 0),
            "article_pages": publish.get("story_pages", 0),
            "lifecycle": publish.get("lifecycle", {}),
            "batch_write": publish.get("batch_write", {}),
            "budget": publish.get("budget", {}),
        },
        "qa": {
            "status": public_qa.get("status", "unknown"),
            "safe_to_publish": public_qa.get("safe_to_publish", "unknown"),
            "score": public_qa.get("score", 0),
            "risks": public_qa.get("risks", []),
            "warnings": public_qa.get("warnings", []),
            "surface_counts": public_qa.get("surface_counts", {}),
            "surface_scores": public_qa.get("surface_scores", {}),
        },
        "heisenberg": {
            "enabled": detect_heisenberg.get("enabled", False),
            "requests": detect_heisenberg.get("heisenberg_requests", 0),
            "markets_checked": detect_heisenberg.get("markets_checked", 0),
            "signals": detect_heisenberg.get("signals", 0),
        },
    }


def main() -> int:
    out_dir = get_out_dir(load_config()) / "operator"
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "phase2_launch_results.json"
    metrics_path = out_dir / "phase2_launch_metrics.json"

    print(f"[Launch] starting at {utc()}")
    start = time.time()
    results = run_once()
    elapsed = time.time() - start
    print(f"[Launch] complete in {elapsed:.1f}s")

    metrics = extract_metrics(results)
    results_path.write_text(json.dumps(results, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
    print(f"[Launch] results: {results_path}")
    print(f"[Launch] metrics: {metrics_path}")
    print(f"[Launch] QA: {metrics['qa']['status']} safe_to_publish={metrics['qa']['safe_to_publish']}")
    print(f"[Launch] Heisenberg requests: {metrics['heisenberg']['requests']}")
    return 0 if metrics["qa"].get("safe_to_publish") == "yes" else 1


if __name__ == "__main__":
    raise SystemExit(main())
