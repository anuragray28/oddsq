#!/usr/bin/env bash
set -euo pipefail

BASE=/home/ubuntu/pmn
LOG_DIR="$BASE/logs"
WORKING_LOG="$BASE/docs/PMN_WORKING_LOG.md"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/heisenberg_resume_finish_$(date -u +%Y%m%d_%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1

now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

append_working_log() {
  local msg="$1"
  {
    echo ""
    echo "### Heisenberg durable resume supervisor — $(now)"
    echo "$msg"
    echo "- Resume/supervisor log: $LOG"
    if [[ -f "$WORKING_LOG" ]]; then
      echo "- Working log size before append footer: $(wc -c < "$WORKING_LOG") bytes"
    fi
  } >> "$WORKING_LOG"
}

snapshot_json() {
  python3 - <<'PY'
import json, sqlite3, time, os
base='/home/ubuntu/pmn'
con=sqlite3.connect(base+'/pmn-live.db'); con.row_factory=sqlite3.Row
queue=[dict(r) for r in con.execute("select status, job_type, count(*) n from market_scan_queue group by status, job_type order by status, job_type")]
out={
  'queue': queue,
  'remaining_fetch': sum(r['n'] for r in queue if r['job_type'].startswith('fetch_') and r['status'] in ('pending','running')),
  'errors': [dict(r) for r in con.execute("select status, job_type, attempts, substr(coalesce(last_error,''),1,240) err, count(*) n from market_scan_queue where coalesce(last_error,'')!='' group by status, job_type, attempts, err order by n desc limit 20")],
  'candles': [dict(r) for r in con.execute("select interval, count(*) n, count(distinct token_id) tokens, min(observed_at) min_observed_at, max(observed_at) max_observed_at, max(fetched_at) max_fetched_at from price_candles group by interval order by interval")],
  'artifacts': {},
}
for rel in ['out/operator/heisenberg_window_coverage_latest.json','out/api/v1/precomputed-live-moves.json','out/frontend/v2/precomputed-home.json','out/operator/public_qa_latest.json','out/hermes/reports/latest_operator_report.md','out/frontend/v2/home.json']:
    p=os.path.join(base, rel)
    out['artifacts'][rel]={'exists': os.path.exists(p), 'size': os.path.getsize(p) if os.path.exists(p) else None, 'mtime_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(p))) if os.path.exists(p) else None}
print(json.dumps(out, indent=2, default=str))
PY
}

cd "$BASE"
echo "[$(now)] Durable Heisenberg resume supervisor starting."
echo "[$(now)] Log path: $LOG"

echo "[$(now)] Preflight snapshot:"
PRE_JSON="$(snapshot_json)"
echo "$PRE_JSON"
append_working_log "Owner asked to resume the interrupted Heisenberg refill and explain next lifecycle steps. Started durable systemd-run wrapper at 1 rps; no queue reset was performed. Preflight snapshot:\n\n\`\`\`json\n$PRE_JSON\n\`\`\`"

# Prevent the normal production cycle from competing with this controlled refill.
systemctl stop pmn-cycle.service || true
systemctl stop pmn-cycle.timer || true

set +e
bash -lc 'set -a; source /etc/pmn/pmn.env; export HEISENBERG_MAX_RPS=1; export HEISENBERG_BACKFILL_BATCH_LIMIT=40; export HEISENBERG_BACKFILL_WORKERS=2; set +a; cd /home/ubuntu/pmn; sudo -E -u ubuntu python3 scripts/run_heisenberg_full_backfill_once.py'
REFILL_STATUS=$?
set -e

echo "[$(now)] Refill command exited with status=$REFILL_STATUS. Verifying queue."
VERIFY_JSON="$(snapshot_json)"
echo "$VERIFY_JSON"

REMAINING="$(python3 - <<'PY'
import sqlite3
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db'); con.row_factory=sqlite3.Row
queue=[dict(r) for r in con.execute("select status, job_type, count(*) n from market_scan_queue group by status, job_type")]
print(sum(r['n'] for r in queue if r['job_type'].startswith('fetch_') and r['status'] in ('pending','running')))
PY
)"
ERR_COUNT="$(python3 - <<'PY'
import sqlite3
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db')
print(con.execute("select count(*) from market_scan_queue where coalesce(last_error,'')!=''").fetchone()[0])
PY
)"

if [[ "$REFILL_STATUS" != "0" || "$REMAINING" != "0" || "$ERR_COUNT" != "0" ]]; then
  append_working_log "Durable refill stopped before a clean finish, so compute/public-QA/operator-report/timer restart were intentionally blocked. status=$REFILL_STATUS remaining_fetch=$REMAINING error_rows=$ERR_COUNT. Verification snapshot:\n\n\`\`\`json\n$VERIFY_JSON\n\`\`\`"
  echo "[$(now)] Blocked downstream steps: status=$REFILL_STATUS remaining=$REMAINING errors=$ERR_COUNT"
  exit 3
fi

append_working_log "Durable refill drained cleanly. Running compute/artifacts/public-QA/operator-report/timer restart. Verification snapshot before downstream steps:\n\n\`\`\`json\n$VERIFY_JSON\n\`\`\`"

echo "[$(now)] Running heisenberg compute/artifacts."
bash -lc 'set -a; source /etc/pmn/pmn.env; set +a; cd /home/ubuntu/pmn; sudo -E -u ubuntu python3 -m pmn.orchestrator.cli heisenberg-ingest --compute --artifacts'

echo "[$(now)] Running public QA."
bash -lc 'set -a; source /etc/pmn/pmn.env; set +a; cd /home/ubuntu/pmn; sudo -E -u ubuntu python3 -m pmn.orchestrator.cli public-qa'

echo "[$(now)] Running operator report."
bash -lc 'set -a; source /etc/pmn/pmn.env; set +a; cd /home/ubuntu/pmn; sudo -E -u ubuntu python3 -m pmn.orchestrator.cli operator-report'

echo "[$(now)] Restarting pmn-cycle.timer."
systemctl reset-failed pmn-cycle.service || true
systemctl start pmn-cycle.timer

FINAL_JSON="$(snapshot_json)"
echo "$FINAL_JSON"
append_working_log "Durable refill + downstream compute/artifacts/public-QA/operator-report completed and pmn-cycle.timer was restarted. Final snapshot:\n\n\`\`\`json\n$FINAL_JSON\n\`\`\`"

echo "[$(now)] Durable Heisenberg resume supervisor finished successfully."
