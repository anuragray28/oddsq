#!/usr/bin/env python3
"""Drain PMN's Heisenberg candle-fetch backlog once, then compute all windows.

This intentionally processes fetch_recent/fetch_long jobs directly and runs a
single global compute pass at the end. Running thousands of per-market
compute_variations queue jobs is correct but unnecessarily slow because each
compute job must rediscover the active market universe.

Run through the effective PMN environment, e.g.:
  sudo bash -lc 'set -a; . /etc/pmn/pmn.env; set +a; cd /home/ubuntu/pmn; sudo -E -u ubuntu python3 scripts/run_heisenberg_full_backfill_once.py'
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.market_intel.heisenberg_ingestion import (  # noqa: E402
    FETCH_LONG,
    FETCH_RECENT,
    LONG_INTERVAL,
    LONG_RANGE,
    RECENT_INTERVAL,
    RECENT_RANGE,
    compute_variations,
    iso,
    write_precomputed_artifacts,
    _mark_job_failure,
    _upsert_candles,
)
from pmn.history.heisenberg import HeisenbergAPIError, HeisenbergClient, HeisenbergConfig  # noqa: E402
from pmn.orchestrator.config import get_db_path, get_out_dir, load_config  # noqa: E402
from pmn.storage.db import connect, execute_schema  # noqa: E402

BATCH_LIMIT = int(os.environ.get("HEISENBERG_BACKFILL_BATCH_LIMIT", "160"))
WORKERS = int(os.environ.get("HEISENBERG_BACKFILL_WORKERS", "8"))
SLEEP_SECONDS = float(os.environ.get("HEISENBERG_BACKFILL_BATCH_SLEEP", "0.2"))
MAX_BATCHES = int(os.environ.get("HEISENBERG_BACKFILL_MAX_BATCHES", "100"))
FETCH_TYPES = (FETCH_RECENT, FETCH_LONG)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def queue_summary(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        """
        SELECT status, job_type, count(*) AS n
        FROM market_scan_queue
        GROUP BY status, job_type
        ORDER BY status, job_type
        """
    ).fetchall()
    return [dict(r) for r in rows]


def candle_summary(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        """
        SELECT interval, count(*) AS n, count(DISTINCT token_id) AS tokens,
               min(observed_at) AS min_observed_at, max(observed_at) AS max_observed_at
        FROM price_candles
        GROUP BY interval
        ORDER BY interval
        """
    ).fetchall()
    return [dict(r) for r in rows]


def pending_fetch_count(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT count(*) AS n FROM market_scan_queue WHERE status='pending' AND job_type IN (?, ?)",
        FETCH_TYPES,
    ).fetchone()
    return int(row["n"])


def select_fetch_jobs(conn: sqlite3.Connection, *, limit: int, now: datetime) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT * FROM market_scan_queue
        WHERE status='pending' AND job_type IN (?, ?) AND next_due_at <= ?
        ORDER BY priority DESC, next_due_at ASC, id ASC
        LIMIT ?
        """,
        (FETCH_RECENT, FETCH_LONG, iso(now), int(limit)),
    ).fetchall()
    jobs = [dict(r) for r in rows]
    for job in jobs:
        attempts = int(job.get("attempts") or 0) + 1
        job["attempts"] = attempts
        conn.execute(
            "UPDATE market_scan_queue SET status='running', attempts=?, last_run_at=? WHERE id=?",
            (attempts, iso(now), job["id"]),
        )
    conn.commit()
    return jobs


def fetch_one(job: dict[str, Any], config: HeisenbergConfig, now: datetime) -> dict[str, Any]:
    client = HeisenbergClient(config)
    if not client.is_available():
        raise RuntimeError("heisenberg_unavailable:no_token")
    if job["job_type"] == FETCH_RECENT:
        start, end, interval = now - RECENT_RANGE, now, RECENT_INTERVAL
    elif job["job_type"] == FETCH_LONG:
        start, end, interval = now - LONG_RANGE, now, LONG_INTERVAL
    else:
        raise ValueError(f"unknown job_type {job['job_type']}")
    candles = client.fetch_polymarket_candlesticks(
        token_id=str(job["token_id"]),
        start=start,
        end=end,
        interval=interval,
        limit=200,
    )
    return {"job": job, "interval": interval, "candles": candles}


def run_fetch_batch(conn: sqlite3.Connection, *, config: HeisenbergConfig, now: datetime, limit: int) -> dict[str, Any]:
    jobs = select_fetch_jobs(conn, limit=limit, now=now)
    if not jobs:
        return {"processed": 0, "failed": 0, "stored_candles": 0, "by_type": {}}
    processed = 0
    failed = 0
    stored = 0
    by_type: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futures = {ex.submit(fetch_one, job, config, now): job for job in jobs}
        for fut in as_completed(futures):
            job = futures[fut]
            processed += 1
            by_type[job["job_type"]] = by_type.get(job["job_type"], 0) + 1
            try:
                result = fut.result()
                stored += _upsert_candles(
                    conn,
                    market_id=job["market_id"],
                    token_id=job["token_id"],
                    interval=result["interval"],
                    candles=result["candles"],
                    fetched_at=now,
                )
                conn.execute(
                    "UPDATE market_scan_queue SET status='done', finished_at=?, last_error=NULL WHERE id=?",
                    (iso(now), job["id"]),
                )
            except HeisenbergAPIError as exc:
                failed += 1
                _mark_job_failure(conn, job, int(job.get("attempts") or 1), now, str(exc), retry_after=exc.retry_after)
            except Exception as exc:
                failed += 1
                _mark_job_failure(conn, job, int(job.get("attempts") or 1), now, str(exc))
            if processed % 25 == 0:
                conn.commit()
    conn.commit()
    return {"processed": processed, "failed": failed, "stored_candles": stored, "by_type": by_type}


def main() -> int:
    config_dict = load_config()
    db_path = get_db_path(config_dict)
    out_dir = Path(get_out_dir(config_dict))
    hcfg = HeisenbergConfig.from_env()
    conn = connect(db_path)
    execute_schema(conn)
    totals = {"processed": 0, "failed": 0, "stored_candles": 0, "by_type": {}}
    started = iso_now()
    print(json.dumps({"event": "start", "started_at": started, "heisenberg_available": bool(hcfg.api_token), "heisenberg_max_rps": hcfg.max_rps, "workers": WORKERS, "batch_limit": BATCH_LIMIT, "db_path": db_path, "queue": queue_summary(conn), "candles": candle_summary(conn)}, default=str), flush=True)
    try:
        for batch in range(1, MAX_BATCHES + 1):
            before = pending_fetch_count(conn)
            if before <= 0:
                break
            now = datetime.now(timezone.utc)
            result = run_fetch_batch(conn, config=hcfg, now=now, limit=BATCH_LIMIT)
            totals["processed"] += int(result.get("processed") or 0)
            totals["failed"] += int(result.get("failed") or 0)
            totals["stored_candles"] += int(result.get("stored_candles") or 0)
            for k, v in (result.get("by_type") or {}).items():
                totals["by_type"][k] = totals["by_type"].get(k, 0) + int(v)
            after = pending_fetch_count(conn)
            print(json.dumps({"event": "fetch_batch", "batch": batch, "before_pending_fetch": before, "after_pending_fetch": after, "result": result, "queue": queue_summary(conn), "candles": candle_summary(conn)}, default=str), flush=True)
            if int(result.get("processed") or 0) <= 0:
                break
            time.sleep(SLEEP_SECONDS)

        compute_result = compute_variations(conn)
        finished_at = iso_now()
        # A single full compute pass supersedes the per-market compute queue for this backfill.
        conn.execute(
            "UPDATE market_scan_queue SET status='done', finished_at=?, last_error=NULL WHERE status='pending' AND job_type='compute_variations'",
            (finished_at,),
        )
        conn.commit()
        paths = write_precomputed_artifacts(conn, out_dir=out_dir)
        finished = iso_now()
        print(json.dumps({"event": "finish", "started_at": started, "finished_at": finished, "totals": totals, "compute": compute_result, "queue": queue_summary(conn), "candles": candle_summary(conn), "artifacts": paths}, default=str), flush=True)
        return 0 if totals["failed"] == 0 else 2
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
