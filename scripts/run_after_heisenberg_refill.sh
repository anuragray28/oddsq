#!/usr/bin/env bash
set -euo pipefail
cd /home/ubuntu/pmn
LOG_DIR=/home/ubuntu/pmn/out/operator
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/heisenberg_refill_followup_$(date -u +%Y%m%dT%H%M%SZ).log"
{
  echo "followup_started_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "waiting_for_heisenberg_refill"
  while ps -eo cmd | grep -F 'python3 scripts/run_heisenberg_full_backfill_once.py' | grep -v grep >/dev/null; do
    sleep 30
  done
  echo "refill_process_finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "queue_summary_after_refill"
  python3 - <<'PY'
import sqlite3, json
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db'); con.row_factory=sqlite3.Row
print(json.dumps([dict(r) for r in con.execute('select status, job_type, count(*) n from market_scan_queue group by status, job_type order by status, job_type')], indent=2))
print(json.dumps([dict(r) for r in con.execute('select interval, count(*) rows, count(distinct token_id) tokens, max(fetched_at) max_fetched from price_candles group by interval')], indent=2))
PY
  echo "running_compute_artifacts"
  python3 -m pmn.orchestrator.cli heisenberg-ingest --compute --artifacts
  echo "running_public_qa"
  python3 -m pmn.orchestrator.cli public-qa
  echo "running_operator_report"
  python3 -m pmn.orchestrator.cli operator-report || true
  echo "restarting_timer"
  sudo systemctl start pmn-cycle.timer
  systemctl status pmn-cycle.timer --no-pager -l | sed -n '1,14p'
  echo "followup_finished_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} 2>&1 | tee "$LOG"
