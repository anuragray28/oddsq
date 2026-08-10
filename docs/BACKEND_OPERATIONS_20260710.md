# OddsQ Backend Operations Contract

## Production Loop

- `pmn-cycle.timer` runs one PMN cycle every hour.
- The cycle fetches the active Polymarket market universe, normalizes it, applies official movement gates, verifies shortlisted candidates through Heisenberg, updates story lifecycle memory, and atomically publishes the public payload.
- `pmn-heartbeat.timer` runs every 15 minutes without calling Polymarket, Heisenberg, or an LLM. It verifies that the public payload, component-health report, and cycle timer are current.
- Hermes remains disabled in the systemd production cycle. Deterministic curation, lifecycle, and publication continue without spending AI tokens.

## Homepage Contracts

- Top Story can only use `1h`, `8h`, or `24h` evidence and may not use a question-shaped headline.
- `certainNews` contains at most two liquid, active future contracts at 95%+ or crossing 90%.
- `newMarkets` contains at most three active markets first seen within 14 days that meet the liquidity and volume floor.
- Both special panels link directly to the matched Polymarket event or market and do not contaminate regular movement windows.
- All ordinary public movement rows use the shared `is_public_movement` policy, not duplicated SQL thresholds.

## Event And Writer Contract

- Python owns market selection, market identity, event identity, event branches, thresholds, lifecycle clocks, and surface routing.
- Each selected market keeps its own `signal_id`, `market_id`, `event_id`, and `event_slug`. Event context is attached only to that market's packet; unrelated events are never merged.
- When Hermes is enabled, `HermesWriter.prepare_batch()` makes one bounded request for all qualified packets in the cycle. The response must return one item per `signal_id`; missing or invalid rows use deterministic fallback without another AI request.
- When Hermes is disabled, the same pipeline stays deterministic and has no AI-token cost.
- Deterministic publication does not cap independently qualified articles. AI budgets only protect paid AI calls.
- `1h` stories have a 24-hour lifecycle memory window and are refreshed while active.

## MySQL Cutover

- The live application still runs on SQLite (`pmn-live.db`) because it is the verified production store and its retention loop is active.
- A Lightsail MySQL endpoint was reachable from the VPS on July 10, but the supplied account was rejected with MySQL error `1045` before any schema or data was written.
- No MySQL password has been persisted in the repository or production environment.
- Do not cut over the live publisher until a dedicated application user can authenticate from the PMN instance and a full SQLite-to-MySQL migration is tested against a copy.

## Storage Discipline

- Snapshots: seven days.
- Heisenberg scan ledger: seven days.
- Completed/dead scan queue entries: three days. Pending and running work is retained.
- Hourly rollups: 45 days; daily rollups: 400 days.
- Retention runs at most once every 24 hours and writes `out/operator/retention_state.json`.
- A one-time July 10 cleanup removed 1,309,170 stale snapshots, 1,374,285 scan-ledger rows, and 106,175 terminal queue rows. SQLite was compacted from 2.4 GB to 595 MB.

## Resource Limits

- Polymarket events are embedded in market rows. Production skips the redundant standalone event fetch while retaining event-first grouping.
- Heisenberg event budget: 50 checks per cycle.
- Cached/long-history shortlist: 50 markets per cycle.
- Current target: a complete cycle must finish before the next hourly trigger. The validated July 10 cycle completed in about 3 minutes 15 seconds after the storage and fetch changes.

## Operational Commands

```bash
systemctl status pmn-cycle.timer pmn-heartbeat.timer
sudo systemctl start pmn-cycle.service
sudo systemctl start pmn-heartbeat.service
cat /home/ubuntu/pmn/out/operator/heartbeat_latest.json
cat /home/ubuntu/pmn/out/operator/public_qa_latest.json
```

## Launch Gate

- Run the focused backend suite and the full suite.
- Confirm `public_qa_latest.json` is `safe_to_publish=yes`.
- Confirm `heartbeat_latest.json` is `healthy`.
- Review live homepage, asset rail, Certain News, New Markets, and the five window pages manually.
