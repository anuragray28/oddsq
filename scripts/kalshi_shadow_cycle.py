"""Run one locked, no-public-output Kalshi validation cycle.

Use this only between normal PMN timer runs. It shares the production database
and lock but cannot publish a release, signal, story, Telegram item, or API.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.market_intel.kalshi_lifecycle import run_kalshi_market_intel_lifecycle
from pmn.orchestrator.config import get_db_path, get_out_dir, load_config
from pmn.orchestrator.jobs import job_fetch_sources, job_normalize_and_store
from pmn.orchestrator.locks import acquire_lock, release_lock
from pmn.storage.db import init_db


def utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def main() -> int:
    if not acquire_lock():
        print(json.dumps({"status": "skipped", "reason": "production_lock_held"}))
        return 75
    try:
        config = load_config()
        config.update({
            "sources": ["kalshi"],
            "required_sources": ["kalshi"],
            "kalshi_shadow_enabled": True,
            "publish_frontend": False,
            "publish_api": False,
            "publish_social": False,
            "event_thinking_enabled": False,
        })
        result = {"started_at": utc(), "mode": "kalshi_shadow_only"}
        result["fetch"] = job_fetch_sources(config)
        if result["fetch"].get("kalshi", {}).get("status") != "ok":
            result.update({"status": "failed", "reason": "kalshi_fetch_failed", "finished_at": utc()})
            print(json.dumps(result, sort_keys=True))
            return 1
        conn = init_db(get_db_path(config))
        try:
            result["normalize"] = job_normalize_and_store(config, conn)
            if int((result["normalize"].get("source_counts") or {}).get("kalshi") or 0) <= 0:
                result.update({"status": "failed", "reason": "kalshi_normalize_failed"})
                return 1
            result["lifecycle"] = run_kalshi_market_intel_lifecycle(
                conn,
                min_book_depth_dollars=float(config["kalshi_min_book_depth_dollars"]),
                min_contract_volume_24h=float(config["kalshi_min_contract_volume_24h"]),
                max_candidates_per_window=int(config["kalshi_max_candidates_per_window"]),
            )
            conn.commit()
            result["status"] = "ok"
        finally:
            conn.close()
        result["finished_at"] = utc()
        path = get_out_dir(config) / "operator" / "kalshi_shadow_latest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps(result, sort_keys=True))
        return 0
    finally:
        release_lock()


if __name__ == "__main__":
    raise SystemExit(main())
