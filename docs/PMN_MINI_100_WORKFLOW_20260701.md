# PMN 100-market mini workflow proof — 2026-07-01

Purpose: execute the owner-requested bounded 100-market workflow instead of a full 2,500+ market pass, proving whether Polymarket identity -> Heisenberg token/candle fetch -> official-window compute -> mini public artifacts works.

## Scope

This run used an isolated mini DB/output directory. Production DB/site was not overwritten.

Mini workflow script:
- `/home/ubuntu/pmn/scripts/run_mini_100_workflow.py`

Latest mini output symlink:
- `/home/ubuntu/pmn/out/mini_100_latest`

Concrete latest run:
- `/home/ubuntu/pmn/out/mini_100_20260701_034100`

Mini DB:
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/mini_100.db`

Mini report:
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/mini_100_report.json`

Mini public artifacts:
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/frontend/v2/home.json`
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/frontend/v2/precomputed-home.json`
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/api/v1/live-moves.json`
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/api/v1/signals.json`
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/api/v1/precomputed-live-moves.json`
- `/home/ubuntu/pmn/out/mini_100_20260701_034100/operator/heisenberg_window_coverage_latest.json`

## What ran

Sample selection:
- 100 active Polymarket markets
- tokenized with `yes_token_id`
- non-near-settled by latest snapshot probability
- preferred >=30d old markets
- ranked by latest volume/liquidity

Workflow:
1. Create isolated mini SQLite DB from production schema.
2. Copy only the 100 selected markets, their market tokens, and their market snapshots.
3. Clear mini queue/window/candle state so the run proves fresh workflow behavior.
4. Enqueue 100 markets × 3 jobs:
   - `fetch_recent_candles`
   - `fetch_long_candles`
   - `compute_variations`
5. Run 300 due jobs against Heisenberg/token IDs.
6. Recompute variations after fetches as a safety pass.
7. Write precomputed coverage/live-move artifacts.
8. Build mini homepage/API artifacts using the normal frontend/live-move serializers.

## First mini run finding

Before the code fix, the mini workflow produced:
- sample_size: 100
- enqueue: 300 jobs
- processed: 300
- failed: 1 timeout
- 1h coverage: 27%
- 8h coverage: 27%
- 24h coverage: 27%
- 7d coverage: 99%
- 30d coverage: 98.99%

Root finding:
- Heisenberg recent 1h candles existed for only 27/100 sampled tokens.
- Daily/long candles were mostly available.
- This proved the real short-window gap: the background Heisenberg precompute path was treating missing recent candles as provider_error even though PMN had local Polymarket snapshots available for 1h/8h/24h.

## Code fix made

File changed:
- `/home/ubuntu/pmn/pmn/market_intel/heisenberg_ingestion.py`

Fix:
- `compute_variations()` now falls back to local Polymarket snapshots for short windows (`1h`, `8h`, `24h`) when Heisenberg recent candles are missing.
- Long windows (`7d`, `30d`) still use Heisenberg/daily candles and are not inferred from insufficient local PMN history.
- Fallback provider is recorded as `local_cache`, not hidden as Heisenberg.

Regression test added:
- `/home/ubuntu/pmn/tests/test_heisenberg_background_ingestion.py`
- `test_short_windows_fall_back_to_local_snapshots_when_recent_candles_are_missing`

Stale date fixtures fixed:
- `/home/ubuntu/pmn/tests/test_belief_shift_assignment.py`
- `/home/ubuntu/pmn/tests/test_belief_shifts_selector.py`

Reason:
- Two tests used “by June 30” fixtures and became invalid on July 1 because public-current deadline filtering correctly excluded them. The fixture deadline was moved to December 31.

## Second mini run after fix

Run ID:
- `20260701_034100`

Result:
- workflow_verdict: `working`
- sample_size: 100
- enqueued: 300
- processed: 300
- failed: 0
- job types:
  - fetch_recent_candles: 100
  - fetch_long_candles: 100
  - compute_variations: 100

Candle evidence:
- 1d candles: 1,733 rows, 100 tokens
- 1h candles: 502 rows, 27 tokens

Coverage after fallback:
- 1h:
  - state_rows: 100
  - eligible: 100
  - checked_heisenberg: 27
  - checked_local_cache: 73
  - provider_error: 0
  - coverage_pct: 100.0
  - public_candidates: 0
- 8h:
  - state_rows: 100
  - eligible: 100
  - checked_heisenberg: 27
  - checked_local_cache: 73
  - provider_error: 0
  - coverage_pct: 100.0
  - public_candidates: 2
- 24h:
  - state_rows: 100
  - eligible: 100
  - checked_heisenberg: 27
  - checked_local_cache: 73
  - provider_error: 0
  - coverage_pct: 100.0
  - public_candidates: 2
- 7d:
  - state_rows: 100
  - eligible: 100
  - checked_heisenberg: 100
  - provider_error: 0
  - coverage_pct: 100.0
  - public_candidates: 1
- 30d:
  - state_rows: 100
  - eligible: 99
  - checked_heisenberg: 99
  - skipped_too_young: 1
  - provider_error: 0
  - coverage_pct: 100.0
  - public_candidates: 1

Mini public artifacts:
- public_candidates: 6
- mini `live-moves.json`: 2 rows after public-current/dedupe filters
- mini `signals.json`: 2 rows after public-current/dedupe filters
- mini homepage counts:
  - breaking: 1
  - trending: 0
  - signals: 2
  - assetPredictions: 0
  - windowSections:
    - 1h: 0
    - 8h: 0
    - 24h: 0
    - 7d: 1
    - 30d: 1

Repetition/inventory result:
- visible_items: 6
- unique_visible_markets: 2
- top repeats:
  - `polymarket:fed-rate-hike-in-2026`: 3 appearances
  - `polymarket:will-france-win-the-2026-fifa-world-cup-924`: 3 appearances

Interpretation:
- The bounded 100-market evidence workflow works after the short-window local-cache fallback.
- The mini public inventory is intentionally small because only 6 sampled rows passed movement gates, then public-current/dedupe filters narrowed that to 2 visible public rows.
- The remaining repetition is not a data-fetch failure; it is a frontend/product allocation issue where the same surviving market can appear in multiple mini surfaces. That should be addressed next in the public inventory/dedupe layer.

## Verification

Targeted tests:
- `python3 -m unittest tests.test_belief_shift_assignment tests.test_belief_shifts_selector tests.test_heisenberg_background_ingestion -v`
- result: 23/23 OK

Full test suite:
- `python3 -m unittest discover -s tests -v`
- result: 283/283 OK

Production timers:
- The Heisenberg timer was briefly stopped to avoid overlapping provider calls during the isolated mini run, then restarted.
- `pmn-cycle.timer` remained active.
- `pmn-heisenberg-ingest.timer` was restarted and immediately triggered its due production service.

## Next production step

Run one normal no-Hermes production cycle after the current production Heisenberg service completes, then verify whether full-site 1h/8h/24h coverage improves and whether main `home.json/live-moves.json/signals.json` reflect the better checked coverage.

Do not claim full production public improvement from the mini run alone. The mini run proves the workflow and code path; production still needs a full cycle/publish/QA verification.
