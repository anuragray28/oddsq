#!/usr/bin/env python3
from __future__ import annotations
import json, os, sqlite3, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path
REPO_ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(REPO_ROOT))
from pmn.history.heisenberg import HeisenbergClient, HeisenbergConfig

ROOT=Path('/home/ubuntu/pmn')
con=sqlite3.connect(ROOT/'pmn-live.db'); con.row_factory=sqlite3.Row
cur=con.cursor()
tokens=[r['yes_token_id'] for r in cur.execute("""
with latest as (select market_id,max(observed_at) max_obs from market_snapshots group by market_id)
select m.yes_token_id
from markets m join latest l on l.market_id=m.market_id join market_snapshots s on s.market_id=l.market_id and s.observed_at=l.max_obs
where m.yes_token_id is not null and m.yes_token_id!=''
  and not exists(select 1 from price_candles pc where pc.token_id=m.yes_token_id and pc.interval='1d')
order by max(coalesce(s.volume_24h,0),coalesce(s.liquidity,0)) desc
limit 40
""")]
NOW=datetime.now(timezone.utc)
hcfg=HeisenbergConfig.from_env()

def raw_call(token, interval='1d'):
    c=HeisenbergClient(hcfg)
    start=NOW-(timedelta(days=30) if interval=='1d' else timedelta(hours=24))
    r=c.retrieve_parameterized(agent_key='polymarket_candlesticks', params={
        'token_id':str(token), 'interval':interval,
        'start_time':str(int(start.timestamp())), 'end_time':str(int(NOW.timestamp()))
    }, pagination={'limit':200,'offset':0}, formatter_config={'format_type':'raw'})
    rows=r.get('results') or (r.get('data') or {}).get('results') or []
    return {'tail':str(token)[-8:], 'error':r.get('error'), 'top_keys':sorted(r.keys()), 'rows':len(rows) if isinstance(rows,list) else None, 'status_field':r.get('status'), 'error_obj':r.get('error')}

def summarize(results):
    return {
        'n':len(results),
        'errors':sum(1 for x in results if x.get('error')),
        'zero_rows':sum(1 for x in results if not x.get('error') and (x.get('rows') or 0)==0),
        'positive_rows':sum(1 for x in results if (x.get('rows') or 0)>0),
        'examples_zero':[x for x in results if not x.get('error') and (x.get('rows') or 0)==0][:3],
        'examples_error':[x for x in results if x.get('error')][:3],
        'examples_positive':[x for x in results if (x.get('rows') or 0)>0][:3],
    }
print('token_count', len(tokens), 'available', bool(hcfg.api_token))
seq=[]
for t in tokens[:12]:
    seq.append(raw_call(t,'1d'))
    time.sleep(0.05)
print('sequential_12_1d', json.dumps(summarize(seq), indent=2))
for workers in [4,8,16]:
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs=[ex.submit(raw_call,t,'1d') for t in tokens]
        res=[f.result() for f in as_completed(futs)]
    print(f'concurrent_{workers}_40_1d', json.dumps(summarize(res), indent=2))
    time.sleep(1)
