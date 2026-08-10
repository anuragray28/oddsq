#!/usr/bin/env python3
"""Run a 100-market PMN mini workflow in an isolated DB/output dir.

This script is intentionally non-production: it copies a 100-market active
Polymarket sample out of pmn-live.db, runs Heisenberg recent/long fetch + local
window compute for that sample, and writes mini public artifacts under
out/mini_100_latest/.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pmn.storage.db import execute_schema
from pmn.market_intel.heisenberg_ingestion import enqueue_due_jobs, run_due_jobs, write_precomputed_artifacts, public_candidates
from pmn.publish.frontend import build_frontend_v2
from pmn.publish.api_static import publish_live_moves_api, publish_signals_api
from pmn.publish.atomic import write_json_atomic

ROOT = Path('/home/ubuntu/pmn')
PROD_DB = ROOT / 'pmn-live.db'
RUN_ID = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
BASE_OUT = ROOT / 'out' / f'mini_100_{RUN_ID}'
LATEST_LINK = ROOT / 'out' / 'mini_100_latest'
MINI_DB = BASE_OUT / 'mini_100.db'
REPORT = BASE_OUT / 'mini_100_report.json'

MARKET_TABLES_OPTIONAL_COPY = [
    'markets',
    'market_tokens',
    'market_snapshots',
]

# Start fresh for this run.
BASE_OUT.mkdir(parents=True, exist_ok=True)
if MINI_DB.exists():
    MINI_DB.unlink()
mini = sqlite3.connect(str(MINI_DB))
mini.row_factory = sqlite3.Row
execute_schema(mini)
prod = sqlite3.connect(f'file:{PROD_DB}?mode=ro', uri=True)
prod.row_factory = sqlite3.Row


def q(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r['name'] for r in conn.execute(f'PRAGMA table_info({table})').fetchall()]


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None

# Pick 100 active, tokenized, non-near-settled, high-activity markets old enough for all official windows.
sample_sql = """
WITH latest AS (
  SELECT market_id, MAX(observed_at) AS max_obs
  FROM market_snapshots
  GROUP BY market_id
), snap AS (
  SELECT s.*
  FROM market_snapshots s
  JOIN latest l ON l.market_id=s.market_id AND l.max_obs=s.observed_at
)
SELECT m.market_id, m.question, m.yes_token_id, m.market_start_date, m.market_created_at, m.first_seen_at,
       s.probability, s.volume_24h, s.liquidity, s.observed_at
FROM markets m
JOIN snap s ON s.market_id=m.market_id
WHERE lower(m.source) LIKE '%poly%'
  AND COALESCE(m.closed,0)=0
  AND COALESCE(m.archived,0)=0
  AND COALESCE(m.active,1)!=0
  AND COALESCE(m.yes_token_id,'')<>''
  AND COALESCE(s.probability,0) > 5
  AND COALESCE(s.probability,0) < 95
  AND datetime(COALESCE(m.market_start_date,m.market_created_at,m.first_seen_at)) <= datetime('now','-30 days')
ORDER BY COALESCE(s.volume_24h,0) DESC, COALESCE(s.liquidity,0) DESC
LIMIT 100
"""
sample = q(prod, sample_sql)
if len(sample) < 100:
    fallback_sql = """
    WITH latest AS (
      SELECT market_id, MAX(observed_at) AS max_obs
      FROM market_snapshots
      GROUP BY market_id
    ), snap AS (
      SELECT s.*
      FROM market_snapshots s
      JOIN latest l ON l.market_id=s.market_id AND l.max_obs=s.observed_at
    )
    SELECT m.market_id, m.question, m.yes_token_id, m.market_start_date, m.market_created_at, m.first_seen_at,
           s.probability, s.volume_24h, s.liquidity, s.observed_at
    FROM markets m
    JOIN snap s ON s.market_id=m.market_id
    WHERE lower(m.source) LIKE '%poly%'
      AND COALESCE(m.closed,0)=0
      AND COALESCE(m.archived,0)=0
      AND COALESCE(m.active,1)!=0
      AND COALESCE(m.yes_token_id,'')<>''
      AND m.market_id NOT IN (%s)
    ORDER BY COALESCE(s.volume_24h,0) DESC, COALESCE(s.liquidity,0) DESC
    LIMIT ?
    """ % (','.join('?' for _ in sample) or "''")
    ids_existing = [r['market_id'] for r in sample]
    sample.extend(q(prod, fallback_sql, tuple(ids_existing + [100-len(sample)])))

sample = sample[:100]
sample_ids = [r['market_id'] for r in sample]
if len(sample_ids) != 100:
    raise SystemExit(f'Could only select {len(sample_ids)} markets')

# Copy selected market rows.
for table in MARKET_TABLES_OPTIONAL_COPY:
    if not table_exists(prod, table) or not table_exists(mini, table):
        continue
    cols = columns(prod, table)
    if 'market_id' not in cols:
        continue
    dest_cols = [c for c in cols if c in columns(mini, table)]
    ph = ','.join('?' for _ in sample_ids)
    rows = q(prod, f"SELECT {','.join(dest_cols)} FROM {table} WHERE market_id IN ({ph})", tuple(sample_ids))
    if not rows:
        continue
    col_sql = ','.join(dest_cols)
    val_sql = ','.join('?' for _ in dest_cols)
    mini.executemany(
        f"INSERT OR REPLACE INTO {table} ({col_sql}) VALUES ({val_sql})",
        [[r.get(c) for c in dest_cols] for r in rows],
    )

# Copy source health but mark sample count.
if table_exists(mini, 'source_health') and table_exists(prod, 'source_health'):
    sh_cols = columns(mini, 'source_health')
    rows = q(prod, f"SELECT {','.join(sh_cols)} FROM source_health")
    for row in rows:
        if 'last_count' in row:
            row['last_count'] = len(sample_ids)
        mini.execute(
            f"INSERT OR REPLACE INTO source_health ({','.join(sh_cols)}) VALUES ({','.join('?' for _ in sh_cols)})",
            [row.get(c) for c in sh_cols],
        )

# Ensure this mini run proves fresh Heisenberg flow rather than inheriting production candle state.
for t in ['market_scan_queue', 'market_window_state', 'market_window_scan_ledger', 'coverage_report', 'price_candles']:
    if table_exists(mini, t):
        mini.execute(f'DELETE FROM {t}')
mini.commit()

# Run the mini Heisenberg workflow: enqueue 100 markets × recent/long/compute = up to 300 jobs.
enqueue_result = enqueue_due_jobs(mini)
run_due_result = run_due_jobs(mini, limit=300, out_dir=BASE_OUT)
# Safety: compute all sample markets one more time after all fetches in case queue ordering left any compute before a fetch.
from pmn.market_intel.heisenberg_ingestion import compute_variations
compute_result = compute_variations(mini)
artifacts = write_precomputed_artifacts(mini, out_dir=BASE_OUT)

moves = public_candidates(mini)
# Build a mini homepage/API using the same frontend/live-move serialization path.
frontend_payload = build_frontend_v2(
    moves,
    source_health=q(mini, 'SELECT * FROM source_health') if table_exists(mini, 'source_health') else None,
    allocated={
        'hero': moves[:1],
        'homepage': moves[1:12],
        'live_moves': moves,
        'brief': [],
        'browse': moves,
        'api': moves,
        'asset_rail': moves,
        'finance_section': moves,
    },
)
frontend_dir = BASE_OUT / 'frontend' / 'v2'
api_dir = BASE_OUT / 'api' / 'v1'
frontend_dir.mkdir(parents=True, exist_ok=True)
api_dir.mkdir(parents=True, exist_ok=True)
write_json_atomic(frontend_dir / 'home.json', frontend_payload)
publish_live_moves_api(moves, out_dir=api_dir, assign_public=True, allow_near_settled=False)
publish_signals_api(moves, out_dir=api_dir, allow_near_settled=False)

# Summaries.
def one(sql: str) -> dict[str, Any]:
    rows = q(mini, sql)
    return rows[0] if rows else {}

def by_window(sql: str) -> dict[str, Any]:
    return {r['window']: {k:v for k,v in r.items() if k != 'window'} for r in q(mini, sql)}

coverage = json.loads((BASE_OUT / 'operator' / 'heisenberg_window_coverage_latest.json').read_text())
live_payload = json.loads((api_dir / 'live-moves.json').read_text())
signals_payload = json.loads((api_dir / 'signals.json').read_text())
mini_home_counts = {
    'breaking': len(frontend_payload.get('breaking') or []),
    'trending': len(frontend_payload.get('trending') or []),
    'signals': len(frontend_payload.get('signals') or []),
    'assetPredictions': len(frontend_payload.get('assetPredictions') or []),
    'windowSections': {k: len(v or []) for k, v in (frontend_payload.get('windowSections') or {}).items()},
}
visible = []
for key in ['lead','breaking','trending','signals','assetPredictions']:
    val = frontend_payload.get(key)
    if isinstance(val, dict):
        visible.append(val)
    elif isinstance(val, list):
        visible.extend([x for x in val if isinstance(x, dict)])
for arr in (frontend_payload.get('windowSections') or {}).values():
    visible.extend([x for x in arr if isinstance(x, dict)])
market_counts = {}
for x in visible:
    mid = x.get('marketId') or x.get('market_id') or x.get('sourceUrl')
    if mid:
        market_counts[mid] = market_counts.get(mid, 0) + 1

report = {
    'run_id': RUN_ID,
    'generated_at': datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),
    'sample_size': len(sample_ids),
    'sample_selection': 'active Polymarket, tokenized, non-near-settled, prefer >=30d age, ranked by volume/liquidity',
    'mini_db': str(MINI_DB),
    'mini_out': str(BASE_OUT),
    'sample_markets_first_10': sample[:10],
    'enqueue': enqueue_result,
    'run_due': run_due_result,
    'compute_after_fetch': compute_result,
    'artifacts': artifacts,
    'coverage_by_window': coverage.get('by_window') or coverage.get('windows'),
    'state_summary': by_window("""
        SELECT window,
               count(*) AS state_rows,
               sum(CASE WHEN is_eligible=1 THEN 1 ELSE 0 END) AS eligible,
               sum(CASE WHEN provider='heisenberg' AND skip_reason IS NULL THEN 1 ELSE 0 END) AS checked_heisenberg,
               sum(CASE WHEN skip_reason='provider_error' THEN 1 ELSE 0 END) AS provider_error,
               sum(CASE WHEN is_public_candidate=1 THEN 1 ELSE 0 END) AS public_candidates
        FROM market_window_state GROUP BY window ORDER BY window
    """),
    'candle_summary': q(mini, "SELECT interval, count(*) rows, count(distinct token_id) tokens, min(observed_at) min_observed, max(observed_at) max_observed FROM price_candles GROUP BY interval ORDER BY interval"),
    'public_candidates': len(moves),
    'mini_home_counts': mini_home_counts,
    'mini_api_counts': {
        'liveMoves': len(live_payload.get('liveMoves') or []),
        'signals': len(signals_payload.get('signals') or []),
    },
    'visible_items': len(visible),
    'unique_visible_markets': len(market_counts),
    'visible_market_repeat_top10': sorted(market_counts.items(), key=lambda kv: kv[1], reverse=True)[:10],
    'workflow_verdict': None,
}
# A mini workflow is structurally working if recent and long candles were fetched, all five windows have state rows,
# and artifacts/home/API were written. Public candidates can be zero if the 100-market sample did not move enough.
windows = report['state_summary']
ok = (
    report['sample_size'] == 100
    and report['run_due'].get('processed', 0) > 0
    and report['run_due'].get('failed', 0) == 0
    and set(windows) >= {'1h','6h','24h','7d','30d'}
    and all((windows[w].get('state_rows') or 0) >= 90 for w in ['1h','6h','24h','7d','30d'])
    and (BASE_OUT / 'frontend' / 'v2' / 'home.json').exists()
    and (BASE_OUT / 'api' / 'v1' / 'live-moves.json').exists()
)
report['workflow_verdict'] = 'working' if ok else 'degraded'
write_json_atomic(REPORT, report)

# Update stable symlink/copy pointer.
try:
    if LATEST_LINK.exists() or LATEST_LINK.is_symlink():
        if LATEST_LINK.is_symlink() or LATEST_LINK.is_file():
            LATEST_LINK.unlink()
        else:
            shutil.rmtree(LATEST_LINK)
    LATEST_LINK.symlink_to(BASE_OUT, target_is_directory=True)
except Exception:
    pass

print(json.dumps(report, ensure_ascii=False, indent=2, default=str))

prod.close()
mini.close()
