"""Read-only audit of the canonical current-evidence public payload."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Support both ``python -m scripts.hard_infra_audit`` and direct invocation.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pmn.editorial.allocator import allocate_sections
from pmn.editorial.belief_shifts import belief_shift_window_sections, select_belief_shift_candidates
from pmn.operator.public_qa import evaluate_home_payload
from pmn.orchestrator.config import get_db_path, load_config
from pmn.publish.frontend import prepare_frontend_v2_payload
from pmn.storage.db import connect, execute_schema


def main() -> None:
    config = load_config()
    conn = connect(get_db_path(config))
    execute_schema(conn)
    candidates = select_belief_shift_candidates(conn, assign_public=False, allow_near_settled=True)
    allocated = allocate_sections(candidates)
    for key in ("live_moves", "api", "browse", "asset_rail", "finance_section"):
        allocated[key] = list(candidates)
    for key in ("hero", "homepage", "brief"):
        allocated[key] = []

    market_rows = conn.execute(
        "SELECT m.*, s.probability, s.volume_24h, s.liquidity, s.observed_at "
        "FROM markets m INNER JOIN (SELECT market_id, MAX(observed_at) AS max_obs "
        "FROM market_snapshots GROUP BY market_id) latest ON m.market_id = latest.market_id "
        "LEFT JOIN market_snapshots s ON s.market_id = latest.market_id AND s.observed_at = latest.max_obs"
    ).fetchall()
    all_markets = []
    for row in market_rows:
        market = dict(row)
        snapshot = {key: market.pop(key, None) for key in ("probability", "volume_24h", "liquidity", "observed_at")}
        all_markets.append((market, snapshot))
    payload = prepare_frontend_v2_payload(candidates, all_markets=all_markets, allocated=allocated)
    qa = evaluate_home_payload(payload)
    windows = belief_shift_window_sections(candidates)
    report = {
        "candidate_count": len(candidates),
        "window_counts": {key: len(value) for key, value in windows.items()},
        "home_window_counts": {key: len(value) for key, value in (payload.get("windowSections") or {}).items()},
        "lead": (payload.get("lead") or {}).get("cardHeadline"),
        "asset_count": len(payload.get("assetPredictions") or []),
        "qa": qa,
        "top_by_window": {
            key: [
                {
                    "market_id": row.get("market_id"),
                    "liquidity": row.get("liquidity"),
                    "relevant_volume": row.get("relevantVolume"),
                    "delta": row.get("delta_points"),
                    "question": row.get("question"),
                }
                for row in value[:3]
            ]
            for key, value in windows.items()
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    conn.close()


if __name__ == "__main__":
    main()
