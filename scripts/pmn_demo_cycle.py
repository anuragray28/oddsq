"""Run one PMN backend demo cycle and print a compact summary."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pmn.orchestrator.runner import run_once
from pmn.publish.dashboard import publish_dashboard_state
from pmn.storage.db import connect, default_db_path, init_db


def main() -> int:
    init_db(default_db_path()).close()
    results = run_once()
    conn = connect(default_db_path())
    try:
        dashboard_path = publish_dashboard_state(conn)
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ["markets", "market_snapshots", "signals", "stories", "social_posts", "training_examples"]
        }
    finally:
        conn.close()
    summary = {"results": results, "counts": counts, "dashboard": str(dashboard_path)}
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
