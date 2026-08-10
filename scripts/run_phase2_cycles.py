"""OddsQ Phase 2: five end-to-end cycles with metrics.

Run 1-4 call run_once() directly; Run 5 uses the systemd pmn-cycle.service path.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("PMN_HERMES_ENABLED", "1")
os.environ.setdefault("PMN_HERMES_PROVIDER", "kimi-coding")
os.environ.setdefault("PMN_HERMES_MODEL", "kimi-k2.7-code")
os.environ.setdefault("PMN_HERMES_MAX_TURNS", "1")
os.environ.setdefault("PMN_HERMES_TIMEOUT_SECONDS", "300")
os.environ.setdefault("PMN_PUBLISH_SOCIAL", "0")
os.environ.setdefault("PMN_SOCIAL_TELEGRAM_LIVE", "0")

sys.path.insert(0, str(ROOT))
from pmn.orchestrator.runner import run_once
from pmn.orchestrator.config import load_config, get_out_dir


def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def extract_metrics(run_number: int, results: dict, source: str) -> dict:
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
            "candidates": win.get("candidates", 0),
        }

    return {
        "run": run_number,
        "source": source,
        "started_at": utc(),
        "total_seconds": total,
        "stage_timings": stages,
        "market_counts": {
            "fetched": fetch.get("markets_fetched", fetch.get("count", 0)),
            "normalized": normalize.get("markets_inserted", normalize.get("count", 0)),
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
        },
        "qa": {
            "status": public_qa.get("status", "unknown"),
            "safe_to_publish": public_qa.get("safe_to_publish", "unknown"),
            "score": public_qa.get("score", 0),
        },
        "heisenberg": {
            "enabled": detect_heisenberg.get("enabled", False),
            "requests": detect_heisenberg.get("heisenberg_requests", 0),
            "markets_checked": detect_heisenberg.get("markets_checked", 0),
            "signals": detect_heisenberg.get("signals", 0),
        },
    }


def wait_for_service(service: str, timeout: int = 3600) -> bool:
    start = time.time()
    while time.time() - start < timeout:
        try:
            out = subprocess.check_output(["systemctl", "is-active", service], text=True, stderr=subprocess.STDOUT).strip()
        except subprocess.CalledProcessError as e:
            out = e.output.strip()
        if out in ("inactive", "failed"):
            return True
        time.sleep(10)
    return False


def main() -> int:
    out_dir = get_out_dir(load_config()) / "operator"
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_file = out_dir / "phase2_metrics.jsonl"
    summary = {"runs": []}

    for run in range(1, 5):
        log_path = out_dir / f"phase2_run_{run}.json"
        print(f"[Run {run}] starting at {utc()}")
        try:
            results = run_once()
        except Exception as e:
            print(f"[Run {run}] FAILED: {e}")
            return 1
        log_path.write_text(json.dumps(results, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
        metrics = extract_metrics(run, results, "direct")
        summary["runs"].append(metrics)
        with open(metrics_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(metrics, ensure_ascii=False, default=str) + "\n")
        print(f"[Run {run}] complete: {metrics['total_seconds']}s, QA={metrics['qa']['status']}, heisenberg_requests={metrics['heisenberg']['requests']}")

    # Run 5 via systemd
    print("[Run 5] starting via systemd pmn-cycle.service")
    subprocess.run(["systemctl", "start", "pmn-cycle.service"], check=True)
    if not wait_for_service("pmn-cycle.service"):
        print("[Run 5] FAILED: service did not finish within timeout")
        return 1
    # Load latest cycle result and operations status written by the service
    latest_path = get_out_dir(load_config()) / "jobs" / "latest_cycle.json"
    ops_path = out_dir / "operations_status.json"
    latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
    ops = json.loads(ops_path.read_text(encoding="utf-8")) if ops_path.exists() else {}
    results = latest.get("results", {})
    run5_log = out_dir / "phase2_run_5.json"
    run5_log.write_text(json.dumps({"results": results, "operations_status": ops}, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
    metrics = extract_metrics(5, results, "systemd_pmn-cycle.service")
    summary["runs"].append(metrics)
    with open(metrics_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(metrics, ensure_ascii=False, default=str) + "\n")
    print(f"[Run 5] complete: {metrics['total_seconds']}s, QA={metrics['qa']['status']}, heisenberg_requests={metrics['heisenberg']['requests']}")

    summary["completed_at"] = utc()
    (out_dir / "phase2_summary.json").write_text(json.dumps(summary, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
    print("All five runs complete. Summary:", out_dir / "phase2_summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
