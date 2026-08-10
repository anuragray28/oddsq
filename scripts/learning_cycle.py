"""PMN Learning Cycle — run feature extraction, feedback aggregation, training, eval, and reporting.

Usage:
    python scripts/learning_cycle.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pmn.storage.db import connect, default_db_path, utc_now
from pmn.feedback.aggregate import aggregate_all_pending
from pmn.monitoring.drift import detect_drift, write_drift_report


def run_learning_cycle(db_path: str | None = None) -> dict:
    """Run one full learning cycle."""
    conn = connect(db_path or default_db_path())
    results = {}

    # 1. Aggregate feedback
    try:
        agg_count = aggregate_all_pending(conn, limit=500)
        results["feedback_aggregated"] = agg_count
        print(f"[learning] Aggregated feedback for {agg_count} signals")
    except Exception as e:
        results["feedback_aggregated"] = 0
        results["feedback_error"] = str(e)
        print(f"[learning] Feedback aggregation error: {e}")

    # 2. Drift detection
    try:
        drift = detect_drift(conn)
        drift_path = write_drift_report(drift)
        results["drift_report"] = str(drift_path)
        results["drift_alerts"] = len(drift.alerts)
        print(f"[learning] Drift report: {len(drift.alerts)} alerts")
    except Exception as e:
        results["drift_error"] = str(e)
        print(f"[learning] Drift detection error: {e}")

    # 3. Train ranker if data available
    try:
        from pmn.learning.train_ranker import train_ranker_from_feedback
        from pmn.learning.ranker import DEFAULT_RANKER_PATH

        weights = train_ranker_from_feedback(conn, DEFAULT_RANKER_PATH)
        results["ranker_trained"] = weights is not None
        if weights:
            print(f"[learning] Ranker trained with {len(weights)} weights")
    except Exception as e:
        results["ranker_trained"] = False
        results["ranker_error"] = str(e)
        print(f"[learning] Ranker training error: {e}")

    conn.commit()
    conn.close()

    # 4. Write cycle report
    report_path = Path("out/evals/learning_cycle_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "ts": utc_now(),
        "results": results,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[learning] Cycle report: {report_path}")
    return results


if __name__ == "__main__":
    run_learning_cycle()
