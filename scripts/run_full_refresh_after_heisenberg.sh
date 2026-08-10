#!/usr/bin/env bash
set -euo pipefail

BASE=/home/ubuntu/pmn
LOG_DIR="$BASE/logs"
WORKING_LOG="$BASE/docs/PMN_WORKING_LOG.md"
mkdir -p "$LOG_DIR" "$BASE/backups"
LOG="$LOG_DIR/full_refresh_after_heisenberg_$(date -u +%Y%m%d_%H%M%S).log"
echo "$LOG" > /tmp/pmn_full_refresh_log.txt
exec > >(tee -a "$LOG") 2>&1

now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

append_working_log() {
  local msg="$1"
  {
    echo ""
    echo "### Full PMN refresh after Heisenberg — $(now)"
    echo "$msg"
    echo "- Full-refresh log: $LOG"
    if [[ -f "$WORKING_LOG" ]]; then
      echo "- Working log size before append footer: $(wc -c < "$WORKING_LOG") bytes"
    fi
  } >> "$WORKING_LOG"
}

on_exit() {
  local status=$?
  if [[ "$status" != "0" ]]; then
    echo "[$(now)] Full refresh failed with status=$status; production remains paused for operator review."
    systemctl stop pmn-cycle.timer || true
    systemctl stop pmn-cycle.service || true
    append_working_log "Durable full refresh after Heisenberg failed with status=$status. Production remained paused by design. Inspect the log and resolve the issue before restoring any timer."
  fi
}
trap on_exit EXIT
trap 'echo "[$(now)] Received TERM/INT"; exit 143' TERM INT

run_pmn() {
  local label="$1"
  shift
  echo "[$(now)] START: $label"
  local start_ts
  start_ts=$(date +%s)
  sudo bash -lc '
    set -euo pipefail
    set -a
    source /etc/pmn/pmn.env
    set +a
    export PYTHONUNBUFFERED=1
    export PMN_HERMES_ENABLED="${PMN_FULL_REFRESH_HERMES_ENABLED:-${PMN_HERMES_ENABLED:-1}}"
    export PMN_HERMES_PROVIDER="${PMN_FULL_REFRESH_HERMES_PROVIDER:-${PMN_HERMES_PROVIDER:-kimi-coding}}"
    export PMN_HERMES_MODEL="${PMN_FULL_REFRESH_HERMES_MODEL:-${PMN_HERMES_MODEL:-kimi-k2.7-code}}"
    export PMN_HERMES_TIMEOUT_SECONDS="${PMN_FULL_REFRESH_HERMES_TIMEOUT_SECONDS:-45}"
    export PMN_RESEARCH_FETCH_ENABLED="${PMN_FULL_REFRESH_RESEARCH_FETCH_ENABLED:-0}"
    export PMN_RESEARCH_FETCH="${PMN_FULL_REFRESH_RESEARCH_FETCH_ENABLED:-0}"
    export PMN_RESEARCH_MAX_FETCHES_PER_CYCLE="${PMN_FULL_REFRESH_RESEARCH_MAX_FETCHES:-0}"
    export PMN_RESEARCH_MAX_FETCHES="${PMN_FULL_REFRESH_RESEARCH_MAX_FETCHES:-0}"
    export PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0
    export PMN_IMAGE_PROMPT_QUEUE_ENABLED=false
    if [[ -n "${PMN_FULL_REFRESH_SOURCES:-}" ]]; then
      export PMN_SOURCES="$PMN_FULL_REFRESH_SOURCES"
    else
      unset PMN_SOURCES
    fi
    cd /home/ubuntu/pmn
    sudo -E -u ubuntu /usr/bin/python3 -u "$@"
  ' bash "$@"
  local status=$?
  local end_ts elapsed
  end_ts=$(date +%s)
  elapsed=$((end_ts - start_ts))
  echo "[$(now)] END: $label status=$status elapsed=${elapsed}s"
  return "$status"
}

snapshot_json() {
  python3 - <<'PY'
import json, os, sqlite3, time
base='/home/ubuntu/pmn'
con=sqlite3.connect(base+'/pmn-live.db'); con.row_factory=sqlite3.Row
out={}
out['queue']=[dict(r) for r in con.execute("select status, job_type, count(*) n from market_scan_queue group by status, job_type order by status, job_type")]
out['queue_errors']=[dict(r) for r in con.execute("select status, job_type, substr(coalesce(last_error,''),1,180) err, count(*) n from market_scan_queue where coalesce(last_error,'')!='' group by status, job_type, err order by n desc limit 20")]
out['candles']=[dict(r) for r in con.execute("select interval, count(*) n, count(distinct token_id) tokens, max(fetched_at) max_fetched_at from price_candles group by interval order by interval")]
for table in ['stories','signals','market_window_state']:
    try:
        out[table+'_count']=con.execute(f'select count(*) from {table}').fetchone()[0]
    except Exception as exc:
        out[table+'_count']=f'unavailable:{exc}'
out['artifacts']={}
for rel in ['out/jobs/latest_cycle.json','out/operator/heisenberg_window_coverage_latest.json','out/operator/window_coverage_latest.json','out/operator/belief_shift_coverage_latest.json','out/operator/public_qa_latest.json','out/operator/component_health_latest.json','out/operator/token_roi_latest.json','out/hermes/reports/latest_operator_report.md','out/frontend/v2/home.json','out/api/v1/live-moves.json','out/api/v1/intel-feed.json','out/api/v1/stories.json','out/api/v1/precomputed-live-moves.json','out/frontend/v2/precomputed-home.json']:
    p=os.path.join(base, rel)
    out['artifacts'][rel]={'exists': os.path.exists(p), 'size': os.path.getsize(p) if os.path.exists(p) else None, 'mtime_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(p))) if os.path.exists(p) else None}
print(json.dumps(out, indent=2, default=str))
PY
}

cd "$BASE"
echo "[$(now)] Full PMN refresh after Heisenberg starting."
echo "[$(now)] Log path: $LOG"

BACKUP="$BASE/backups/full_refresh_after_heisenberg_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP/out"
cp -a pmn-live.db "$BACKUP/pmn-live.db"
cp -a out/operator "$BACKUP/out/operator" 2>/dev/null || true
cp -a out/frontend "$BACKUP/out/frontend" 2>/dev/null || true
cp -a out/api "$BACKUP/out/api" 2>/dev/null || true
echo "[$(now)] Backup: $BACKUP"

PRE_JSON="$(snapshot_json)"
echo "[$(now)] Pre-refresh snapshot:"
echo "$PRE_JSON"
append_working_log "Owner asked to complete the post-Heisenberg workflow reliably. Started durable full-refresh wrapper. Backup: $BACKUP. Pre-refresh snapshot:\n\n\`\`\`json\n$PRE_JSON\n\`\`\`"

# Avoid overlap with the scheduled cycle while this manual full refresh runs.
systemctl stop pmn-cycle.timer || true
systemctl stop pmn-cycle.service || true

run_pmn "PMN full cycle/run-once" -m pmn.orchestrator.cli run-once
run_pmn "Heisenberg compute/artifacts" -m pmn.orchestrator.cli heisenberg-ingest --compute --artifacts
run_pmn "Public QA" -m pmn.orchestrator.cli public-qa
run_pmn "Operator report" -m pmn.orchestrator.cli operator-report

FINAL_JSON="$(snapshot_json)"
echo "[$(now)] Final snapshot:"
echo "$FINAL_JSON"

systemctl reset-failed pmn-cycle.service || true
systemctl start pmn-cycle.timer

echo "[$(now)] Timer status after restart: $(systemctl is-active pmn-cycle.timer || true)"
append_working_log "Durable full refresh after Heisenberg completed: run-once, Heisenberg compute/artifacts, public QA, operator report, and timer restart. Final snapshot:\n\n\`\`\`json\n$FINAL_JSON\n\`\`\`"

echo "[$(now)] Full PMN refresh after Heisenberg finished successfully."
