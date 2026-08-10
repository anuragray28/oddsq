# PMN Data / Identity / Evidence / Editorial Audit — 2026-07-02

Generated: 2026-07-02T02:38:28Z
Scope requested by owner: audit the loop up to, but not primarily including, surface allocation / UI-UX. Specifically: Gamma fetch and normalization, market/event/branch identity, live price/volume, snapshots, Heisenberg/back-history/local-cache evidence, whether the two data processes are running in a complete loop, timings, intelligence/editorial/story lifecycle, and story removal before frontend push.

## Bottom line

PMN's core data loop is much healthier than it was: Gamma fetch -> normalization -> market identity -> live snapshots -> full-cycle official-window coverage -> story/public QA is working and test-green.

But it is not perfect end-to-end yet. The remaining issues are not basic market identity or snapshot saving. The important remaining issues are:

1. Heisenberg background ingestion works, but it is behind. There are thousands of due pending jobs and one stale running queue row. The background artifact counts are polluted by stale `market_window_state` rows, even though the full website cycle's own coverage ledger is healthy.
2. Full-cycle data truth is good at the last run: 1h/8h/24h were 100% checked across the 2,100 live active markets; 7d/30d were 99.76% checked with only 5 provider-error rows each.
3. Story lifecycle removes stale stories from homepage/API surfaces, but not every old static story HTML file is fully pruned from disk/public URL space. So removal from visible website surfaces is working; hard removal of old public files is not completely clean.
4. Article writing is safe and specific enough to pass deterministic QA, but it is currently rule-based/fallback, not premium Hermes-written prose. Fresh public QA scores it 9.5/10 with a warning that the learning ranker was not used.
5. The cycle is operating in low-token mode: `PMN_HERMES_ENABLED=0`; image generation remains off. Historical token ROI still shows old calls/tokens, but the latest production writer mode is rule-based.

Verdict:
- Safe to keep live: yes.
- Data identity/snapshot/full-cycle evidence up to frontend push: mostly yes.
- Completely perfect / no remaining backend risk: no.
- Highest-value fixes before owner changes surface allocation: clean Heisenberg backlog/state accounting, hard-prune/redirect stale story pages, align story review clocks with the real 4h cycle, and optionally re-enable a bounded premium rewrite/ranker layer only if token budget allows.

## Commands and checks run

Read/inspected:
- `docs/PMN_BACKEND_FLOW_AND_CONNECTIVITY.md`
- `docs/PMN_FRONTEND_FLOW_AND_CONNECTIVITY.md`
- `pmn.local.json`
- `pmn/collectors/polymarket.py`
- `pmn/normalizers/polymarket.py`
- `pmn/sources/polymarket_identity.py`
- `pmn/storage/snapshots.py`
- `pmn/market_intel/heisenberg_ingestion.py`
- `pmn/newsroom/lifecycle.py`
- `pmn/editorial/belief_shifts.py`
- `pmn/orchestrator/runner.py`
- `pmn/orchestrator/jobs_gen2.py`
- `pmn/publish/api_static.py`
- latest cycle / QA / coverage artifacts
- SQLite tables in `pmn-live.db`

Executed:
- `systemctl is-active pmn-web.service pmn-cycle.timer pmn-cycle.service pmn-heisenberg-ingest.timer pmn-heisenberg-ingest.service`
- `systemctl list-timers pmn-cycle.timer pmn-heisenberg-ingest.timer --all --no-pager`
- `systemctl show pmn-cycle.service -p Environment -p ExecStart -p TimeoutStartUSec`
- `systemctl show pmn-heisenberg-ingest.service -p Environment -p ExecStart -p TimeoutStartUSec`
- `curl` checks for homepage and `out/frontend/v2/home.json`
- SQLite audits for markets, identity, snapshots, candles, queue, ledgers, stories
- safe timing test for Gamma fetch + normalize + temp snapshot write
- `python3 -m unittest discover tests -v`
- `python3 -m pmn.orchestrator.cli public-qa`

Verification output:
- Unit tests: 294/294 passed in 17.398s.
- Fresh public QA: pass, safe_to_publish=yes, score=9.5.
- Local HTTP: homepage 200, home.json 200.

## 1. Runtime / services / low-token posture

Service state observed:
- `pmn-web.service`: active.
- `pmn-cycle.timer`: active, every 4 hours.
- `pmn-cycle.service`: inactive after successful latest run.
- `pmn-heisenberg-ingest.timer`: active.
- `pmn-heisenberg-ingest.service`: inactive after successful latest run.
- user-level `pmn-live.service` and `pmn-web.service`: inactive.

Production env:
- `PMN_HERMES_ENABLED=0` on root cycle service.
- Heisenberg token present according to latest operator report.
- No hidden user service consuming Hermes tokens was active.

Latest cycle timing:
- `pmn-cycle.service` start: 2026-07-02 00:20:12 UTC.
- stop: 2026-07-02 00:32:11 UTC.
- wall time: about 11m59s.
- CPU time: 6m19.328s.

Latest Heisenberg ingest timing:
- 2026-07-02 02:12:31 -> 02:25:59.
- wall time: about 13m28s.
- CPU time: 10m35.962s.
- processed 300 jobs, failed 0.

Interpretation:
- The complete production website cycle is not slow enough to overlap the 4h cycle timer.
- Heisenberg ingest is heavy but bounded by `--limit 300` and runs under a timer.
- It can skip if another PMN job is running, which is good for avoiding DB/logic overlap.

## 2. Gamma API fetch / normalization

Config:
- `sources`: [`polymarket`]
- `max_pages_per_source`: 25
- `store_raw_json`: false
- `archive_raw`: false
- `source_stale_grace_hours`: 0

Latest production cycle:
- fetched raw records: 4,200 total = 2,100 events + 2,100 markets.
- normalized markets: 2,100.
- skipped normalized rows: 0.
- source health: `polymarket` healthy, last_count 2,100, last_success_at `2026-07-02T00:20:37.997694Z`.

Independent safe timing test, without writing production DB:
- events fetched: 2,100.
- markets fetched: 2,100.
- fetch time: 21.052s.
- normalize time: 0.447s.
- temp snapshot write time for 2,100 rows: 0.552s.

Code assessment:
- Collector uses Gamma `/events?closed=false&limit=...&offset=...` and `/markets?active=true&limit=...&offset=...` pagination.
- Normalizer extracts probability from `probability`, then `outcomePrices`, then `lastTradePrice`, then `yes`.
- Volume uses `volume24Hour` / `volume24h` / `volume24hr` before falling back to total `volume`.
- Liquidity uses `liquidity` / `totalLiquidity` / `liquidityClob`.
- Source URL is preserved from identity or derived from event/market slug.

Caveat:
- Raw Gamma payload is not archived or stored in DB because `store_raw_json=false` and `archive_raw=false`. This is intentional low-storage mode and the normalized fields are preserved, but it means forensic replay of the exact raw response is not available from PMN storage.

Verdict: Gamma fetch and normalization are working cleanly for the current cycle.

## 3. Market identity / event branches

Active open Polymarket market count:
- DB active/open Polymarket markets: 2,100.
- Latest normalized Gamma market count: 2,100.
- Stale open active markets older than 24h: 0.
- Active/open markets last seen within 2h of audit run: 2,100.

Identity completeness among active/open markets:
- missing `source_market_id`: 0 / 2,100.
- missing `slug`: 0 / 2,100.
- missing `url`: 0 / 2,100.
- missing `event_id`: 0 / 2,100.
- missing `event_slug`: 0 / 2,100.
- missing `condition_id`: 0 / 2,100.
- missing `yes_token_id`: 0 / 2,100.
- missing `no_token_id`: 0 / 2,100.
- missing `created_at`: 0 / 2,100.
- missing `start_date`: 0 / 2,100.
- missing `end_date`: 176 / 2,100.

Duplicate identity audit:
- duplicate `source_market_id`: none found among active/open markets.
- duplicate `condition_id`: none found among active/open markets.

Event/branch linkage:
- event rows with market links: 612.
- multi-branch events: 387.
- largest event branch count: 70.
- average child branches per event: about 4.29.
- large multi-branch examples preserved correctly include presidential run before 2027, World Cup Winner, Democratic Presidential Nominee 2028, etc.

Verdict: market identity and branch linkage are strong. This is not the current blocker.

Remaining nuance:
- 176 active/open markets lack `market_end_date`; this is not currently breaking identity or window checks because created/start dates exist, but it is a completeness gap for deadline/current-market semantics.

## 4. Live price / volume / liquidity and snapshots

Snapshot table:
- total snapshot rows: 1,303,674.
- distinct markets with snapshots: 2,729.
- snapshot span: `2026-06-07T06:28:09Z` to `2026-07-02T00:20:37Z`.
- null probability rows: 0.
- probability out-of-range rows: 0.

Latest exact production snapshot batch:
- minute: `2026-07-02T00:20`.
- rows: 2,100.
- distinct markets: 2,100.
- null probability: 0.
- null volume: 0.
- null liquidity: 0.
- zero volume: 13.
- zero liquidity: 0.

Latest snapshot coverage for active/open markets:
- active/open markets: 2,100.
- missing any snapshot: 0.
- latest snapshot older than 6h: 0.
- latest null probability: 0.
- latest null volume: 0.
- latest null liquidity: 0.

Verdict: live price, live 24h volume, liquidity, and snapshot persistence are working well. Zero-volume rows exist but are few and can be real market conditions; they are not null/malformed data.

## 5. Stale-market reconciliation

Current market state:
- active/open Polymarket markets: 2,100.
- stale inactive Polymarket markets: 629 total in the DB historical universe.
- source stale reconciliation now marks absent markets stale/inactive; latest cycle reported 4 newly stale Polymarket markets.

Important wording issue:
- Some reports use `total_active_markets=2729`, while the true current active/open market count is 2,100. The 2,729 figure includes historical/stale/closed rows that the ledger skips as `closed_or_archived`.

Verdict: stale-market reconciliation is mostly fixed operationally; the reporting label remains confusing and should be cleaned up.

## 6. Heisenberg and local-cache history

Heisenberg is available and returning candles.

Stored candles:
- `1h` candles: 16,852 rows, 1,159 tokens, observed span `2026-06-28T04:00:00Z` to `2026-07-02T02:00:00Z`.
- `1d` candles: 40,101 rows, 2,510 tokens, observed span `2026-05-30T00:00:00Z` to `2026-07-02T00:00:00Z`.
- latest fetched_at for both intervals: `2026-07-02T02:12:39Z`.

Full-cycle official-window coverage from `window_coverage_latest.json`:
- 1h: eligible 2,100, checked 2,100, coverage 100.0%, candidates_found 35. Providers: heisenberg 1,014, local_cache 1,086.
- 8h: eligible 2,100, checked 2,100, coverage 100.0%, candidates_found 20. Providers: heisenberg 1,014, local_cache 1,086.
- 24h: eligible 2,100, checked 2,100, coverage 100.0%, candidates_found 54. Providers: heisenberg 1,014, local_cache 1,086.
- 7d: eligible 2,100, checked 2,095, coverage 99.76%, candidates_found 35. Provider errors: 5.
- 30d: eligible 2,078, checked 2,073, coverage 99.76%, candidates_found 109. Too young: 22. Provider errors: 5.

This means the full production cycle did use the intended two evidence processes:
1. Live current data from Gamma/snapshots.
2. Movement evidence from Heisenberg candles plus local snapshot fallback for short windows.

Local-cache role:
- Short windows use local snapshots when recent Heisenberg candles are missing.
- In the latest cycle, local_cache filled 1,086 markets for 1h/8h/24h and Heisenberg filled 1,014.
- Long windows are still primarily Heisenberg / cached Polymarket long fields, which is correct; 30d should not be inferred from insufficient local-only history.

Verdict for the full cycle: good.

## 7. Heisenberg background ingestion problems

The background Heisenberg worker is not broken, but it is not fully caught up.

Queue state:
- done `compute_variations`: 13,347.
- done `fetch_long_candles`: 7,287.
- done `fetch_recent_candles`: 12,393.
- pending `compute_variations`: 2,434.
- pending `fetch_long_candles`: 2,435.
- pending `fetch_recent_candles`: 2,434.
- stale/running `compute_variations`: 1 row from 2026-06-30.
- recent failed jobs: none material; latest run failed 0.

Latest Heisenberg timer run:
- enqueued 261.
- processed 300.
- failed 0.
- by type: 144 recent, 143 compute, 13 long.

Issue:
- The queue has about 7,303 pending due rows. At 300 jobs per run, the worker is safe but backlogged.
- The worker appears to enqueue new work roughly as fast as it drains in some periods.
- This is safer than overloading Heisenberg, but it means background artifacts are not a full-universe fresh view every timer tick.

Background artifact coverage problem:
- `heisenberg_window_coverage_latest.json` says total_active_markets is 2,100 but state_rows is 2,729 and processed_pct_active is 129.95%.
- That means the background coverage artifact is counting stale `market_window_state` rows that are no longer active/open.
- It also reports older skipped provider_error/no_token rows: e.g. 295 provider_error rows for short windows, 102 no_token rows, even though the latest full-cycle ledger found 0 active missing-token rows and 100% short-window coverage.

Verdict:
- Heisenberg is working and useful.
- The full-cycle evidence ledger is trustworthy.
- The background Heisenberg artifact should not be treated as complete truth until it filters/reconciles `market_window_state` to the current active 2,100-market universe and the backlog/stale running job are cleaned.

## 8. Latest complete ledger / candidate truth

Latest complete lifecycle ledger timestamp inferred: `2026-07-02T00:21:07.231730Z`.

At that complete full-cycle ledger:
- 1h checked rows: 2,100; abs delta >=5: 35; abs delta >=10: 10.
- 8h checked rows: 2,100; abs delta >=5: 35; abs delta >=10: 10.
- 24h checked rows: 2,100; abs delta >=5: 99; abs delta >=10: 54.
- 7d checked rows: 2,095; abs delta >=5: 211; abs delta >=10: 69.
- 30d checked rows: 2,073; abs delta >=5: 496; abs delta >=10: 254.

Important selector fix is present:
- The canonical Biggest Belief Shifts selector ignores newer partial background ledger batches and uses the latest complete lifecycle ledger. Tests cover this.

Verdict: checked-row -> delta-candidate truth is mostly sound.

## 9. Intelligence / event-thinking / curation before frontend

Latest cycle:
- event_thinking enabled: true.
- events processed: 2,100.
- event packets: 250.
- publishable packets: 250.
- Heisenberg candidates from event-thinking: 101.
- routes: homepage_story 192, finance_section 30, asset_rail 10, api_only 18.
- families: politics 146, world 46, finance 30, asset_pricing 10, sports 17, culture 1.
- detect: 4,947 delta signals and 4 new volume signals.
- curate: 118,384 scored, lead 1, hot 3, sharp 5, browse 35,988.
- engine: 71 market candidates, 38 narratives, 38 routed, 33 publishable.

Code/tests show specific event-branch protections:
- branch labels preserved.
- strongest branch is not wrongly claimed for a different branch.
- event/market arrays link markets to events.
- no-slug markets use stable storage-normalized IDs.

Verdict: event-thinking and curation have the right shape and the market-branch identity is protected by tests.

Remaining caveat:
- Fresh public QA warns: `Learning ranker was not used in the latest cycle; ranking is deterministic/fallback.` This is not a data failure, but it means intelligence ranking is not yet using a learned ranker in production.

## 10. Editorial / story writing

Latest cycle publish results:
- writer_mode: `rule_based`.
- story_pages generated: 35.
- stories_persisted: 15.
- variants_generated: 72.
- variants_selected: 6.
- quality_failures: 0.
- story_quality_filtered: 0.
- lifecycle: update_existing 6, carry_forward_memory 9.
- archived_stories this cycle: 0.

Story DB status:
- `published_developing`: 14.
- `published_active`: 1.
- `published_archived`: 88.

Fresh public QA:
- story_page_risks: none.
- story_page_warnings: none.
- editorial_specificity_score: 10.0.
- premium_public_score: 9.5.

Quality assessment:
- Headlines are generally specific and grounded: they name the subject, direction, old/new probabilities, and window.
- Body copy is safe and source-grounded, but often deterministic/template-like: “The contract turns X into an observable price...” and repeated caveat language.
- That is acceptable for safe publication, but not the final premium PMN editorial voice.

Verdict:
- Story writing is mechanically working and safe.
- It is not yet fully premium because Hermes writer is disabled and the learning ranker is not used.

## 11. Story timeline, review, removal, and stale public pages

DB story lifecycle is working at the data/API surface level:
- 88 stories are archived.
- 15 stories are active/developing and published to the API.
- homepage visible story URLs collapse to 3 unique URLs in the current surface allocation.
- archived stories are not being kept as active API stories.

But hard public-file cleanup is incomplete:
- static `stories/*.html` files on disk: 35.
- active DB story files: 15.
- archived DB story files: 72 historical rows.
- static files matching archived DB rows: 6.
- static files not active DB / not homepage / not API: 18.

Interpretation:
- PMN removes stale stories from the visible homepage/API inventory.
- PMN does not fully delete every old static story HTML page from the public `stories/` directory.
- Some old URLs can still be directly opened if someone has the link.

Story review clock issue:
- all 15 active/developing stories had `next_review_at` earlier than the audit time, because `next_review_at` is set around 15 minutes after refresh while the production cycle timer is 4 hours.
- This does not mean the stories are expired: active stories had `expired=0`.
- But the review clock semantics are misaligned with the real cycle cadence and will appear overdue between cycles.

Verdict:
- Surface-level removal is working.
- Hard file pruning / stale URL policy and review-clock semantics are not completely clean.

## 12. API/static artifact consistency

Current artifact counts:
- home generatedAt: `2026-07-02T00:31:05.217340Z`.
- homepage breaking: 2.
- homepage signals: 5.
- Asset Odds rows: 10.
- market tape rows: 4.
- windowSections: 1 row each for 1h, 8h, 24h, 7d, 30d.
- `live-moves.json`: 6 rows.
- `precomputed-live-moves.json`: 32 rows.
- `intel-feed.json`: 875 rows.
- `stories.json`: 15 rows.

Known/acceptable split:
- `precomputed-live-moves.json` is the broader Heisenberg/background candidate artifact.
- `live-moves.json` is the public canonical selector API.
- They do not need to match exactly.

Potential issue:
- API `stories.json` intentionally normalizes story API rows with `story_url=null` / `hasStory=false`. That may be okay if `stories.json` is a data API and not a page-link API, but it is confusing for a “stories” endpoint and should be clarified before commercial/API use.

Verdict:
- Main public payloads are coherent enough for the current frontend.
- API semantics should be tightened if PMN plans to expose `stories.json` externally.

## 13. Tests and QA

Unit tests:
- 294 tests run.
- 294 passed.
- runtime: 17.398s.

Fresh public QA:
- status: pass.
- safe_to_publish: yes.
- score: 9.5.
- risks: none.
- warnings: learning ranker not used.
- source grounding: 10.0.
- editorial specificity: 10.0.
- dedupe: 10.0.
- asset rail: 10.0.
- frontend contract: pass.

Verdict: engineering regression suite and deterministic public QA are green.

## What is working well

1. Gamma API fetch currently returns the expected 2,100 events and 2,100 markets.
2. Normalization is fast and complete for the current source batch.
3. Active market identity is strong: IDs, slugs, URLs, event IDs, condition IDs, and yes/no token IDs are present.
4. Event branch linkage is strong and tested.
5. Live probabilities/volumes/liquidity are saved with no nulls or out-of-range probability values in the latest batch.
6. Snapshots are complete for all 2,100 active/open markets.
7. Full-cycle official-window ledger is strong: 100% for 1h/8h/24h and 99.76% for 7d/30d.
8. Local cache is correctly filling short-window gaps when Heisenberg recent candles are missing.
9. Heisenberg daily/long candles exist for broad token coverage.
10. Selector now avoids the previous partial-background-ledger trap.
11. Tests and public QA pass.

## What is not perfect yet

P0 / high priority:
1. Clean Heisenberg background queue and accounting.
   - 7,303 due pending jobs remain.
   - one stale `running` compute row remains.
   - background coverage counts stale window state rows, producing impossible-looking processed percentages above 100%.

2. Filter/reconcile `market_window_state` to current active markets when writing `heisenberg_window_coverage_latest.json`.
   - This is a reporting/product-trust issue because the full lifecycle ledger is healthier than the background artifact suggests.

3. Decide hard stale-story-page policy.
   - If archived stories should disappear publicly, prune old HTML or render an archived/redirect page.
   - Right now visible surfaces are cleaned, but old static URLs remain.

P1 / important but not blocking:
4. Align story review clocks with the actual 4h cycle timer or create a small story-review job.
   - Current 15-minute `next_review_at` makes all active stories look overdue between 4h cycles.

5. Add stage timing instrumentation inside `run_once`.
   - We know full cycle time and safe isolated fetch/normalize/write timings, but not exact per-stage production timings in `latest_cycle.json`.

6. Clarify `stories.json` API semantics.
   - It currently exposes `story_url=null`; that may be intentional for API-only story objects, but the naming is confusing.

7. Premium editorial improvement.
   - Current rule-based copy is safe and specific; it is not yet full premium PMN voice.
   - Use bounded Hermes rewrites only on top public items if token budget allows.

## Final answer to owner question

Are we finding the right market event branches?
- Yes, mostly. Active market identity and event branch linkage are strong; tests specifically protect branch correctness.

Is market identity done well?
- Yes. For 2,100 active/open Polymarket markets, no missing source IDs, slugs, URLs, event IDs, condition IDs, or yes/no token IDs were found. Only 176 lack end dates.

Are live price and volume done well?
- Yes. Latest batch has 2,100/2,100 active markets snapshotted, no null probability/volume/liquidity, no out-of-range probabilities, and only 13 zero-volume rows.

Is Gamma fetch/normalization cleanly saved?
- Yes for normalized data. Raw payload replay is intentionally not saved because raw archive/storage is off.

Are snapshots right?
- Yes. Snapshot coverage is current and complete for active markets.

Is Heisenberg working completely?
- It is working, but not perfectly. Full-cycle use is good; background ingestion is safe but backlogged and its coverage artifact overcounts stale state.

Are we getting what we want from Heisenberg and local cache?
- In the full production cycle, yes: Heisenberg + local_cache produced full short-window coverage and near-full long-window coverage. Background freshness still needs cleanup.

Are the two data processes in a complete loop?
- The full website loop is complete: Gamma live data -> snapshots -> Heisenberg/local movement evidence -> lifecycle ledger -> candidates -> stories/API/QA. But the background Heisenberg queue is not fully drained, so it should be treated as an incremental evidence feeder, not a fully complete fresh universe every timer tick.

How long are they taking?
- Isolated Gamma fetch: about 21.052s.
- Normalize 2,100 markets: about 0.447s.
- Temp snapshot write for 2,100 records: about 0.552s.
- Full PMN cycle: about 11m59s wall, 6m19 CPU.
- Latest Heisenberg ingest tick: about 13m28s wall, 10m36 CPU for 300 jobs.

Are intelligence/editorial/story lifecycle working before frontend allocation?
- Mechanically yes: event-thinking, curation, story lifecycle, QA, and tests are green. Editorial quality is safe but still fallback/rule-based, not final premium voice.

Is story/timeline/removal working completely?
- Timeline/story status works for surfaces/API. Hard deletion/pruning of old public static HTML is incomplete, and review clocks are too short relative to the 4h cycle.

Overall:
- Up to frontend push, the core PMN backend is good and largely trustworthy now.
- It is not yet “perfect”; the remaining cleanup is Heisenberg background truth/accounting, stale static story pages, review-clock semantics, and premium editorial/ranker activation.
