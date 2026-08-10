"""CLI for training data export, labeling, and evaluation.

Commands:
    python -m pmn.training.cli export --task signal_worthiness
    python -m pmn.training.cli make-label-queue --limit 200
    python -m pmn.training.cli eval-baseline
    python -m pmn.training.cli report
"""

import argparse
import json
import sys
from typing import Any

from ..storage.db import connect, default_db_path
from . import baselines, datasets, evals, export, labels, report


def _get_conn():
    return connect(default_db_path())


def cmd_export(args) -> int:
    conn = _get_conn()
    try:
        paths = export.export_all(conn)
        for name, path in paths.items():
            print(f"Exported {name}: {path}")
        return 0
    finally:
        conn.close()


def cmd_make_label_queue(args) -> int:
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT s.*, m.question, m.category
            FROM signals s
            LEFT JOIN markets m ON m.market_id = s.market_id
            WHERE s.status = 'candidate'
            ORDER BY s.detected_at DESC
            LIMIT ?
            """,
            (args.limit,),
        ).fetchall()

        out_path = export._out_dir() / "label_queue.jsonl"
        out_path.parent.mkdir(parents=True, exist_ok=True)

        with open(out_path, "w", encoding="utf-8") as f:
            for row in rows:
                r = dict(row)
                item = {
                    "signal_id": r["signal_id"],
                    "question": r.get("question"),
                    "category": r.get("category"),
                    "delta_points": r.get("delta_points"),
                    "volume_24h": r.get("volume_24h"),
                    "cluster_key": r.get("cluster_key"),
                    "editorial_score": r.get("editorial_score"),
                    "label": labels.make_label(),  # default empty label
                }
                f.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")

        # Also write CSV for easy review
        csv_path = export._out_dir() / "label_review.csv"
        import csv
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["signal_id", "question", "category", "delta_points", "volume_24h", "cluster_key", "editorial_score", "is_publishable", "seriousness", "priority", "notes"])
            writer.writeheader()
            for row in rows:
                r = dict(row)
                writer.writerow({
                    "signal_id": r["signal_id"],
                    "question": r.get("question", ""),
                    "category": r.get("category", ""),
                    "delta_points": r.get("delta_points", ""),
                    "volume_24h": r.get("volume_24h", ""),
                    "cluster_key": r.get("cluster_key", ""),
                    "editorial_score": r.get("editorial_score", ""),
                    "is_publishable": "",
                    "seriousness": "",
                    "priority": "",
                    "notes": "",
                })

        print(f"Label queue: {out_path}")
        print(f"Label CSV: {csv_path}")
        return 0
    finally:
        conn.close()


def cmd_eval_baseline(args) -> int:
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT s.*, m.question, m.category
            FROM signals s
            LEFT JOIN markets m ON m.market_id = s.market_id
            WHERE s.status IN ('candidate', 'curated')
            ORDER BY s.detected_at DESC
            LIMIT 500
            """
        ).fetchall()

        predictions = []
        ground_truth = []
        for row in rows:
            r = dict(row)
            pred = baselines.baseline_classify_publishable(
                r.get("question", ""),
                r.get("delta_points"),
                r.get("volume_24h"),
                r.get("editorial_score"),
            )
            gt = {"is_publishable": r.get("status") == "curated", "seriousness": "serious" if (r.get("editorial_score") or 0) > 50 else "weird"}
            predictions.append(pred)
            ground_truth.append(gt)

        pub_metrics = evals.evaluate_publishable(predictions, ground_truth)
        weird_metrics = evals.evaluate_weird_false_positive(predictions, ground_truth)

        eval_report = report.make_report(
            dataset_name="baseline_curation",
            examples=len(rows),
            metrics={**pub_metrics, **weird_metrics},
        )
        path = report.save_report(eval_report)
        print(f"Eval report saved: {path}")
        print(json.dumps(eval_report, ensure_ascii=False, default=str, indent=2))
        return 0
    finally:
        conn.close()


def cmd_report(args) -> int:
    r = report.load_latest_report()
    if r:
        print(json.dumps(r, ensure_ascii=False, default=str, indent=2))
    else:
        print("No eval report found.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pmn-training", description="PMN training and evaluation CLI")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("export", help="Export training datasets from DB")

    p_label = sub.add_parser("make-label-queue", help="Generate human labeling queue")
    p_label.add_argument("--limit", type=int, default=200)

    sub.add_parser("eval-baseline", help="Run baseline evaluation")
    sub.add_parser("report", help="Show latest eval report")

    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 1

    cmds = {
        "export": cmd_export,
        "make-label-queue": cmd_make_label_queue,
        "eval-baseline": cmd_eval_baseline,
        "report": cmd_report,
    }
    return cmds[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
