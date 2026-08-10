#!/usr/bin/env python3
from __future__ import annotations

import json, os, sqlite3, sys, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO_ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(REPO_ROOT))
from pmn.history.heisenberg import HeisenbergClient, HeisenbergConfig

ROOT=Path('/home/ubuntu/pmn')
DB=ROOT/'pmn-live.db'
NOW=datetime.now(timezone.utc)

def fetch_json(url, timeout=20, headers=None):
    try:
        req=urllib.request.Request(url, headers=headers or {'User-Agent':'PMN-debug/1.0'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {'status': r.status, 'data': json.loads(r.read().decode('utf-8') or 'null')}
    except Exception as e:
        return {'error': str(e)}

def h_candles(client, token, interval, days=None, hours=None):
    start=NOW-(timedelta(days=days) if days else timedelta(hours=hours))
    rows=client.fetch_polymarket_candlesticks(token_id=str(token), start=start, end=NOW, interval=interval, limit=200)
    return rows

def gamma_by_slug(slug):
    q=urllib.parse.urlencode({'slug': slug, 'limit': 2})
    return fetch_json('https://gamma-api.polymarket.com/markets?'+q)

def clob_history(token):
    q=urllib.parse.urlencode({'market': str(token), 'interval':'max', 'fidelity':'1440'})
    return fetch_json('https://clob.polymarket.com/prices-history?'+q)

con=sqlite3.connect(DB); con.row_factory=sqlite3.Row
cur=con.cursor()
# sample high activity long zero-candle jobs
samples=[]
for row in cur.execute('''
with latest as (select market_id, max(observed_at) max_obs from market_snapshots group by market_id)
select m.market_id,m.slug,m.question,m.url,m.yes_token_id,m.no_token_id,m.clob_token_ids_json,
       m.market_start_date,m.market_created_at,m.first_seen_at,m.active,m.closed,m.archived,m.status,
       s.volume_24h,s.liquidity,
       case when exists(select 1 from price_candles pc where pc.token_id=m.yes_token_id and pc.interval='1d') then 1 else 0 end has_1d,
       case when exists(select 1 from price_candles pc where pc.token_id=m.yes_token_id and pc.interval='1h') then 1 else 0 end has_1h
from markets m
join latest l on l.market_id=m.market_id
join market_snapshots s on s.market_id=l.market_id and s.observed_at=l.max_obs
where lower(m.source) like '%poly%' and coalesce(m.closed,0)=0 and coalesce(m.archived,0)=0 and coalesce(m.active,1)!=0
  and m.yes_token_id is not null and m.yes_token_id!=''
  and not exists(select 1 from price_candles pc where pc.token_id=m.yes_token_id and pc.interval='1d')
order by max(coalesce(s.volume_24h,0),coalesce(s.liquidity,0)) desc
limit 6
'''):
    samples.append(('zero_1d_high_activity', dict(row)))
for row in cur.execute('''
with latest as (select market_id, max(observed_at) max_obs from market_snapshots group by market_id)
select m.market_id,m.slug,m.question,m.url,m.yes_token_id,m.no_token_id,m.clob_token_ids_json,
       m.market_start_date,m.market_created_at,m.first_seen_at,m.active,m.closed,m.archived,m.status,
       s.volume_24h,s.liquidity,
       1 has_1d,
       case when exists(select 1 from price_candles pc where pc.token_id=m.yes_token_id and pc.interval='1h') then 1 else 0 end has_1h
from markets m
join latest l on l.market_id=m.market_id
join market_snapshots s on s.market_id=l.market_id and s.observed_at=l.max_obs
where exists(select 1 from price_candles pc where pc.token_id=m.yes_token_id and pc.interval='1d')
order by max(coalesce(s.volume_24h,0),coalesce(s.liquidity,0)) desc
limit 3
'''):
    samples.append(('working_1d_high_activity', dict(row)))

client=HeisenbergClient(HeisenbergConfig.from_env())
print('heisenberg_available', client.is_available())
summary=[]
for label,m in samples:
    yes=m.get('yes_token_id'); no=m.get('no_token_id')
    clob=[]
    try: clob=json.loads(m.get('clob_token_ids_json') or '[]')
    except Exception: pass
    tokens=[]
    for name,t in [('yes',yes),('no',no)]+[(f'clob{i}',t) for i,t in enumerate(clob)]:
        if t and (name,t) not in tokens:
            tokens.append((name,str(t)))
    rec={'label':label,'market_id':m['market_id'],'slug':m['slug'],'question':m['question'],'volume_24h':m['volume_24h'],'liquidity':m['liquidity'],'has_1d_in_db':m['has_1d'],'has_1h_in_db':m['has_1h'],'tokens':[(n, t[:10]+'…'+t[-8:]) for n,t in tokens]}
    gamma=gamma_by_slug(m['slug'])
    gd=gamma.get('data')
    if isinstance(gd,list) and gd:
        gm=gd[0]
        rec['gamma']={'count':len(gd),'active':gm.get('active'),'closed':gm.get('closed'),'archived':gm.get('archived'),'volume24hr':gm.get('volume24hr'),'liquidity':gm.get('liquidity'),'clobTokenIds':gm.get('clobTokenIds')}
    else:
        rec['gamma']={'error':gamma.get('error'),'status':gamma.get('status'),'type':type(gd).__name__,'count':len(gd) if isinstance(gd,list) else None}
    rec['heisenberg_token_tests']=[]
    for name,t in tokens[:3]:
        rows1d=h_candles(client,t,'1d',days=30)
        rows1h=h_candles(client,t,'1h',hours=24)
        rec['heisenberg_token_tests'].append({'token_name':name,'token_tail':t[-8:],'rows_1d':len(rows1d),'rows_1h':len(rows1h),'sample_1d_keys':sorted(rows1d[0].keys()) if rows1d else [],'sample_1h_keys':sorted(rows1h[0].keys()) if rows1h else []})
        # only call clob for first token to limit network
        if name=='yes':
            ch=clob_history(t)
            hd=ch.get('data') or {}
            hist=hd.get('history') if isinstance(hd,dict) else None
            rec['clob_yes_history']={'error':ch.get('error'),'status':ch.get('status'),'history_len':len(hist) if isinstance(hist,list) else None,'data_keys':sorted(hd.keys()) if isinstance(hd,dict) else None}
    summary.append(rec)
print(json.dumps(summary, indent=2, default=str))
