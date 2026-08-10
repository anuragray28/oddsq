"""Reproduce the public-frontend duplicate from the existing DB."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pmn.orchestrator.config import load_config, get_db_path, get_out_dir
from pmn.storage.db import connect, init_db
from pmn.editorial.belief_shifts import select_belief_shift_candidates
from pmn.editorial.allocator import allocate_sections
from pmn.publish.frontend import prepare_frontend_v2_payload
from pmn.operator.public_qa import evaluate_home_payload, _surface_items, _item_key

config = load_config()
conn = connect(get_db_path(config))

candidates = select_belief_shift_candidates(conn, assign_public=True, allow_near_settled=True)
print(f"Belief shift candidates: {len(candidates)}")
windows = {}
for c in candidates:
    windows.setdefault(c.get("window"), 0)
    windows[c.get("window")] += 1
print("By window:", windows)

allocated = allocate_sections(list(candidates))
allocated["live_moves"] = list(candidates)
allocated["api"] = list(candidates)
allocated["browse"] = list(candidates)
allocated["hero"] = []
allocated["homepage"] = []
allocated["brief"] = []
allocated["asset_rail"] = list(candidates)
allocated["finance_section"] = list(candidates)

market_rows = conn.execute(
    "SELECT m.*, s.probability, s.volume_24h, s.liquidity, s.observed_at "
    "FROM markets m INNER JOIN (SELECT market_id, MAX(observed_at) AS max_obs FROM market_snapshots GROUP BY market_id) latest ON m.market_id = latest.market_id "
    "LEFT JOIN market_snapshots s ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs"
).fetchall()
all_markets = []
for mr in market_rows:
    mdict = dict(mr)
    snap = {
        "probability": mdict.pop("probability", None),
        "volume_24h": mdict.pop("volume_24h", None),
        "liquidity": mdict.pop("liquidity", None),
        "observed_at": mdict.pop("observed_at", None),
    }
    all_markets.append((mdict, snap))

conn.close()

payload = prepare_frontend_v2_payload(
    [dict(c) for c in candidates],
    source_health=[],
    all_markets=all_markets,
    allocated={k: [dict(r) for r in v] for k, v in allocated.items()},
)

qa = evaluate_home_payload(payload)
print("QA STATUS:", qa.get("status"), "safe_to_publish:", qa.get("safe_to_publish"))
print("QA RISKS:", qa.get("risks"))
print("QA WARNINGS:", qa.get("warnings"))

seen = {}
for surface, item in _surface_items(payload):
    key = _item_key(item)
    if key and key in seen and surface in {"breaking", "trending"}:
        first_surface, first_item = seen[key]
        print("DUPLICATE DETECTED:")
        print("  surface:", surface)
        for label, it in [("first", first_item), ("second", item)]:
            print(f"  {label}:")
            print(f"    slug: {it.get('slug')}")
            print(f"    marketId: {it.get('marketId')}")
            print(f"    signalId: {it.get('signalId')}")
            print(f"    surfaceDedupeKey: {it.get('surfaceDedupeKey')}")
            print(f"    headline: {it.get('headline')}")
            print(f"    window: {it.get('window')}")
            print(f"    sourceUrl: {it.get('sourceUrl')}")
            print(f"    eventSlug: {it.get('eventSlug')}")
    if key:
        seen[key] = (surface, item)

out_path = ROOT / "out" / "diagnostic_home_fast.json"
out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
print("Wrote payload to", out_path)
