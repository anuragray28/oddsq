#!/usr/bin/env bash
set -euo pipefail

BASE=/home/ubuntu/pmn
LOG="$BASE/logs/heisenberg_refill_finish_supervisor_$(date -u +%Y%m%d_%H%M%S).log"
WORKING_LOG="$BASE/docs/PMN_WORKING_LOG.md"
mkdir -p "$BASE/logs"
exec > >(tee -a "$LOG") 2>&1

REFILL_PID="${1:-}"
if [[ -z "$REFILL_PID" ]]; then
  REFILL_PID="$(pgrep -f 'python3 scripts/run_heisenberg_full_backfill_once.py' | head -n 1 || true)"
fi

now() { date -u +%Y-%m-%dT%H:%M:%SZ; }
append_working_log() {
  local msg="$1"
  {
    echo ""
    echo "### Heisenberg refill supervisor — $(now)"
    echo "$msg"
    echo "- Supervisor log: $LOG"
    if [[ -f "$WORKING_LOG" ]]; then
      echo "- Working log size after append: $(wc -c < "$WORKING_LOG") bytes"
    fi
  } >> "$WORKING_LOG"
}

cd "$BASE"
echo "[$(now)] Supervisor starting. REFILL_PID=${REFILL_PID:-none}"

if [[ -z "$REFILL_PID" ]]; then
  append_working_log "No active refill PID was found; supervisor did not run compute/artifacts."
  exit 2
fi

while kill -0 "$REFILL_PID" 2>/dev/null; do
  python3 - <<'PY'
import sqlite3, json, datetime
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db'); con.row_factory=sqlite3.Row
queue=[dict(r) for r in con.execute("select status, job_type, count(*) n from market_scan_queue where job_type like 'fetch_%' group by status, job_type order by status, job_type")]
candles=[dict(r) for r in con.execute("select interval, count(*) n, count(distinct token_id) tokens, max(observed_at) max_observed_at from price_candles group by interval order by interval")]
errs=[dict(r) for r in con.execute("select substr(coalesce(last_error,''),1,100) err, count(*) n from market_scan_queue where coalesce(last_error,'')!='' group by err order by n desc limit 5")]
print(json.dumps({'ts': datetime.datetime.utcnow().isoformat()+'Z', 'queue': queue, 'candles': candles, 'errors': errs}, default=str))
PY
  sleep 300
done

echo "[$(now)] Refill PID $REFILL_PID exited; verifying queue."

VERIFY_JSON="$(python3 - <<'PY'
import sqlite3, json
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db'); con.row_factory=sqlite3.Row
queue=[dict(r) for r in con.execute("select status, job_type, count(*) n from market_scan_queue group by status, job_type order by status, job_type")]
candles=[dict(r) for r in con.execute("select interval, count(*) n, count(distinct token_id) tokens, min(observed_at) min_observed_at, max(observed_at) max_observed_at from price_candles group by interval order by interval")]
errors=[dict(r) for r in con.execute("select status, job_type, attempts, substr(coalesce(last_error,''),1,160) err, count(*) n from market_scan_queue where coalesce(last_error,'')!='' group by status, job_type, attempts, err order by n desc limit 20")]
remaining=sum(r['n'] for r in queue if r['job_type'].startswith('fetch_') and r['status'] in ('pending','running'))
print(json.dumps({'remaining_fetch': remaining, 'queue': queue, 'candles': candles, 'errors': errors}, indent=2))
PY
)"
echo "$VERIFY_JSON"
REMAINING="$(python3 - <<'PY'
import sqlite3
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db'); con.row_factory=sqlite3.Row
print(sum(r['n'] for r in con.execute("select status, job_type, count(*) n from market_scan_queue group by status, job_type") if r['job_type'].startswith('fetch_') and r['status'] in ('pending','running')))
PY
)"
ERR_COUNT="$(python3 - <<'PY'
import sqlite3
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db')
print(con.execute("select count(*) from market_scan_queue where coalesce(last_error,'')!=''").fetchone()[0])
PY
)"

if [[ "$REMAINING" != "0" || "$ERR_COUNT" != "0" ]]; then
  append_working_log "Refill process exited, but supervisor blocked compute/artifacts because queue verification is not clean.\n\n\`\`\`json\n$VERIFY_JSON\n\`\`\`"
  echo "[$(now)] Not proceeding: remaining=$REMAINING errors=$ERR_COUNT"
  exit 3
fi

append_working_log "Refill queue drained cleanly. Starting compute/artifacts/public-QA/operator-report sequence.\n\n\`\`\`json\n$VERIFY_JSON\n\`\`\`"

echo "[$(now)] Running heisenberg compute/artifacts."
python3 -m pmn.orchestrator.cli heisenberg-ingest --compute --artifacts

echo "[$(now)] Running public QA."
python3 -m pmn.orchestrator.cli public-qa

echo "[$(now)] Running operator report."
python3 -m pmn.orchestrator.cli operator-report

echo "[$(now)] Restarting pmn-cycle.timer."
sudo systemctl reset-failed pmn-cycle.service || true
sudo systemctl start pmn-cycle.timer

FINAL_JSON="$(python3 - <<'PY'
import os, json, time, sqlite3
base='/home/ubuntu/pmn'
con=sqlite3.connect(base+'/pmn-live.db'); con.row_factory=sqlite3.Row
out={}
out['queue']=[dict(r) for r in con.execute("select status, job_type, count(*) n from market_scan_queue group by status, job_type order by status, job_type")]
out['candles']=[dict(r) for r in con.execute("select interval, count(*) n, count(distinct token_id) tokens, min(observed_at) min_observed_at, max(observed_at) max_observed_at from price_candles group by interval order by interval")]
out['artifacts']={}
for rel in ['out/jobs/latest_cycle.json','out/operator/public_qa_latest.json','out/hermes/reports/latest_operator_report.md','out/frontend/v2/home.json']:
    p=os.path.join(base, rel)
    out['artifacts'][rel]={'exists': os.path.exists(p), 'size': os.path.getsize(p) if os.path.exists(p) else None, 'mtime_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(p))) if os.path.exists(p) else None}
print(json.dumps(out, indent=2))
PY
)"
echo "$FINAL_JSON"
append_working_log "Compute/artifacts/public-QA/operator-report completed and `pmn-cycle.timer` was restarted.\n\n\`\`\`json\n$FINAL_JSON\n\`\`\`"

echo "[$(now)] Supervisor finished successfully."
