#!/usr/bin/env python3
import sqlite3,json,sys,time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime,timezone,timedelta
sys.path.insert(0,'/home/ubuntu/pmn')
from pmn.history.heisenberg import HeisenbergClient, HeisenbergConfig
con=sqlite3.connect('/home/ubuntu/pmn/pmn-live.db'); con.row_factory=sqlite3.Row
cur=con.cursor()
tokens=[r['yes_token_id'] for r in cur.execute("""
with latest as (select market_id,max(observed_at) max_obs from market_snapshots group by market_id)
select m.yes_token_id from markets m join latest l on l.market_id=m.market_id join market_snapshots s on s.market_id=l.market_id and s.observed_at=l.max_obs
where m.yes_token_id is not null and m.yes_token_id!='' and not exists (select 1 from price_candles pc where pc.token_id=m.yes_token_id and pc.interval='1d')
order by max(coalesce(s.volume_24h,0),coalesce(s.liquidity,0)) desc limit 120
""")]
hcfg=HeisenbergConfig.from_env(); now=datetime.now(timezone.utc)
def call(t):
 c=HeisenbergClient(hcfg); r=c.retrieve_parameterized(agent_key='polymarket_candlesticks', params={'token_id':str(t),'interval':'1d','start_time':str(int((now-timedelta(days=30)).timestamp())),'end_time':str(int(now.timestamp()))}, pagination={'limit':200,'offset':0}, formatter_config={'format_type':'raw'})
 rows=r.get('results') or (r.get('data') or {}).get('results') or []
 return {'tail':str(t)[-8:],'error':r.get('error'),'rows':len(rows) if isinstance(rows,list) else None}
res=[]
with ThreadPoolExecutor(max_workers=8) as ex:
 for fut in as_completed([ex.submit(call,t) for t in tokens]):
  res.append(fut.result())
print(json.dumps({'n':len(res),'errors':sum(1 for x in res if x['error']),'positive':sum(1 for x in res if (x['rows'] or 0)>0),'zero':sum(1 for x in res if not x['error'] and (x['rows'] or 0)==0),'error_examples':[x for x in res if x['error']][:8],'zero_examples':[x for x in res if not x['error'] and (x['rows'] or 0)==0][:8]}, indent=2))
