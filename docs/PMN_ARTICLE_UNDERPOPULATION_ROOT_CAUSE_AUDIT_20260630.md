# PMN Article / Public Inventory Underpopulation Root-Cause Audit — 2026-06-30

## Owner question

Why does PMN still have too few visible articles/public rows even after scanning many Polymarket markets and after extensive Heisenberg work? Is the problem in:

1. Polymarket/CLOB identification,
2. Heisenberg API / candle evidence,
3. computation,
4. curation/story lifecycle,
5. website publishing?

This audit is intentionally read-only/lightweight. It did not run a full PMN cycle or a full Heisenberg backfill.

## Evidence inspected

Docs read:

- `docs/PMN_WORKING_LOG.md`
- `docs/PMN_BACKEND_FLOW_AND_CONNECTIVITY.md`
- `docs/PMN_FRONTEND_FLOW_AND_CONNECTIVITY.md`
- `docs/PMN_PIPELINE_CLEANUP_AND_POLYMARKET_FLOW_20260630.md`

Live artifacts inspected:

- `out/jobs/latest_cycle.json`
- `out/frontend/v2/home.json`
- `out/api/v1/live-moves.json`
- `out/api/v1/intel-feed.json`
- `out/api/v1/stories.json`
- `out/operator/public_qa_latest.json`
- `out/operator/window_coverage_latest.json`
- `out/operator/heisenberg_window_coverage_latest.json`
- `out/operator/belief_shift_coverage_latest.json`

SQLite tables inspected:

- `source_health`
- `markets`
- `market_snapshots`
- `market_scan_queue`
- `price_candles`
- `market_window_state`
- `market_window_scan_ledger`
- `coverage_report`
- `signals`
- `stories`
- `ai_decision_log`

Systemd inspected:

- `pmn-cycle.timer`
- `pmn-cycle.service`
- `pmn-heisenberg-ingest.timer`
- `pmn-heisenberg-ingest.service`
- `pmn-web.service`

## Current headline findings

### 1. Polymarket first-layer identification is not the current blocker

Current source and DB evidence:

- `source_health.polymarket` is healthy.
- Latest source success: `2026-06-30T11:15:55.226459Z`.
- Latest source count: `2100`.
- DB market source is stored as `Polymarket`.
- Total historical Polymarket rows: `2675`.
- Active/open rows: `2100`.
- Inactive/stale/closed rows: `575`.
- Active rows missing identity fields:
  - missing `event_id`: `0`
  - missing `event_slug`: `0`
  - missing `condition_id`: `0`
  - missing `yes_token_id`: `0`
  - missing `no_token_id`: `0`
  - missing `url`: `0`
- Latest active snapshot minute bins contain `2100` distinct markets.

Conclusion: the Polymarket Gamma fetch, normalization, CLOB token capture, URL/event identity, and stale-active reconciliation are currently working. The first-layer identity problem that existed earlier is not the main reason the page is underpopulated now.

Important caveat: some artifacts and docs say `source='polymarket'`, but the DB stores source as `Polymarket`. Queries must use case-insensitive/source-key logic (`lower(source) like '%poly%'`) or they will falsely report zero markets.

### 2. Heisenberg is working, but its short-window background queue is capacity-limited and partially stale

Current candle evidence:

- `1d` candles: `39704` rows, `2495` tokens, observed `2026-05-30` through `2026-06-30`, latest fetched `2026-06-30T14:32:48Z`.
- `1h` candles: `12093` rows, `1142` tokens, observed `2026-06-28T04:00Z` through `2026-06-30T14:00Z`, latest fetched `2026-06-30T14:32:48Z`.

Current Heisenberg coverage artifact at `2026-06-30T14:38:41Z`:

- 1h: `checked_heisenberg=1144`, `skipped_provider_error=1421`, coverage `44.6%` of eligible state rows.
- 8h: `checked_heisenberg=1144`, `skipped_provider_error=1421`, coverage `44.6%`.
- 24h: same short-candle limitation in the Heisenberg-only artifact.
- 7d: `checked_heisenberg=2501`, `skipped_provider_error=64`, coverage `97.5%`.
- 30d: `checked_heisenberg=2189`, `skipped_provider_error=41`, coverage `98.16%`.

Queue state at audit time:

- Done jobs:
  - `fetch_recent_candles=4314`
  - `fetch_long_candles=3422`
  - `compute_variations=5238`
- Pending jobs:
  - `fetch_recent_candles=2504`
  - `fetch_long_candles=2458`
  - `compute_variations=2489`
- No job rows had saved `last_error` in the grouped status output.

Systemd unit:

- `pmn-heisenberg-ingest.service` runs:
  - `python3 -m pmn.orchestrator.cli heisenberg-ingest --enqueue --run-due --artifacts --limit 120`
- Timer uses `OnUnitInactiveSec=15min`.
- The latest run succeeded at `2026-06-30T14:38:49Z`.

Conclusion: Heisenberg is not dead. Long-window evidence is mostly available. The short-window Heisenberg-only layer is under-capacity because each cycle only processes 120 pending jobs while thousands are due/pending. That means the background artifact will often show weak 1h/8h coverage. However, the main `run_once` lifecycle currently compensates using local snapshots for many 1h/8h/24h checks.

### 3. Computation is not empty; the public/article layer is narrowing the inventory heavily

Latest full cycle artifact: `out/jobs/latest_cycle.json` at `2026-06-30T11:13:45Z`.

Lifecycle computation in that cycle:

- 1h: eligible `2100`, checked `2100`, candidates_found `19`, coverage `100.0%`.
- 8h: eligible `2100`, checked `2099`, candidates_found `29`, coverage `99.95%`.
- 24h: eligible `2100`, checked `2096`, candidates_found `29`, coverage `99.81%`.
- 7d: eligible `2100`, checked `2094`, candidates_found `66`, coverage `99.71%`.
- 30d: eligible `2080`, checked `2077`, candidates_found `116`, coverage `99.86%`.

Signal/engine counts in the same cycle:

- `detect.delta_signals=5151`.
- `curate.scored=104533`.
- `curate.browse=30568`.
- `engine.market_candidates=63`.
- `engine.narratives=32`.
- `engine.routed=32`.
- `engine.publishable=30`.

But public output from the same cycle:

- Homepage generatedAt: `2026-06-30T11:13:26.955118Z`.
- `breaking=2`.
- `trending=0`.
- `signals=6`.
- `assetPredictions=6`.
- windowSections: `1h=3`, `8h=2`, `24h=1`, `7d=0`, `30d=0`.
- live moves API: `4`.
- intel-feed API: `952`.
- stories API: `15`.

Conclusion: the system has computed many signals and many lifecycle delta candidates, but the final visible/news inventory is being narrowed by public gates, story budgets, near-settled/current-market filters, activity thresholds, assignment/dedupe, and story lifecycle persistence. This is the main underpopulation problem.

### 4. `candidates_found` is not the same as `public article candidates`

For the latest full-cycle ledger timestamp `2026-06-30T11:15:56.601590Z`, the audit broke down why checked rows did or did not become public selector rows.

Owner-window gates currently require both movement size and activity/liquidity:

- 1h: delta >= `5`, volume24h >= `5000`, liquidity >= `500`.
- 8h: delta >= `7`, volume24h >= `15000`, liquidity >= `1500`.
- 24h: delta >= `10`, volume24h >= `25000`, liquidity >= `2500`.
- 7d: delta >= `14`, volume24h >= `50000`, liquidity >= `5000`.
- 30d: delta >= `19`, volume24h >= `100000`, liquidity >= `10000`.

Breakdown at the latest full-cycle timestamp:

- 1h: `2100` checked rows; `2082` below delta; `15` failed activity; only `3` passed selector.
- 8h: `99` checked rows in the sampled Heisenberg set at that exact timestamp; all `99` below delta in the public selector evidence slice.
- 24h: `2096` checked rows; `2066` below delta; `29` failed activity; only `1` passed selector.
- 7d: `2094` checked rows; `2026` below delta; `67` failed activity; `1` near-settled; `0` normal public selector passes.
- 30d: `2077` checked rows; `1963` below delta; `113` failed activity; `1` near-settled; `0` normal public selector passes.

Interpretation: the lifecycle count `candidates_found=116` for 30d means “passed delta threshold,” not “ready to become public article rows.” The public selector additionally applies volume/liquidity/current-market gates, so almost all 30d delta rows are rejected.

This is probably too narrow for the owner’s expectation unless the owner explicitly wants only very high 24h-volume rows. For 7d/30d, using only `volume_24h` is especially restrictive: a valid 30d story can have low current-day volume but high 30d/source-window volume.

### 5. Long-window activity gating likely suppresses legitimate 7d/30d stories

At the latest full-cycle timestamp, many long-window candidates failed because the selector used `volume_24h` rather than `volume_window` / cached 7d/30d volume.

Examples:

- `Fed rate hike in 2026?`
  - 30d delta `22.0`
  - probability `52.5`
  - volume24h `18470`
  - volume_window/source 1mo `1665949`
  - liquidity `227775`
  - Current policy rejects this for 30d because volume24h < `100000`, even though 30d volume is very high.

- `OpenAI IPO before 2027?`
  - 30d delta `50.5`
  - probability `25.5`
  - volume24h `2487`
  - volume_window/source 1mo `138933`
  - liquidity `13901`
  - Current policy rejects this for 30d under volume24h, but it would pass a volume_window-based 30d activity rule.

- `Billionaire one-time wealth tax passes in California election 2026?`
  - 7d delta `14.0`
  - volume24h `4256`
  - volume_window/source 1wk `95081`
  - liquidity `409014`
  - Current policy rejects this for 7d under volume24h, but it would pass a 7d volume_window-based rule.

Counting with volume_window instead of volume24h would not create hundreds of high-quality rows, but it would recover important long-window stories now being suppressed.

### 6. Story/article lifecycle is narrower than signal/live-move lifecycle

Latest cycle publish result:

- `story_pages=30`
- `stories_persisted=15`
- `variants_generated=36`
- `variants_selected=3`
- `story_quality_filtered=1`
- lifecycle:
  - `update_existing=8`
  - `publish_new=1`
  - `carry_forward_memory=7`
- writer mode: `rule_based`
- budget:
  - `story_generations=1`
  - `story_rewrites=2`
  - `max_story_generations=4`
  - `max_story_rewrites=2`
  - six rewrite denials due `cycle_budget_exhausted`.

Current DB stories:

- `published_developing=14`
- `published_active=1`
- `published_archived=83`

Homepage visible/story-link state:

- Homepage has only `3` unique story URLs across lead/breaking/signals/window sections.
- The visible signal rows mostly repeat three markets/windows:
  - Lebanon recognize Israel by June 30.
  - Republican House retirements 24–27 band.
  - Republican House retirements 32–35 band.
- Asset Odds rail has 6 rows but no story URLs.

Conclusion: even when public movement rows exist, PMN is not converting most of them into distinct persisted articles. This is partly intentional budget gating and partly public-surface selection/dedupe. If the owner expects “many articles,” the story lifecycle needs a separate public-article inventory policy, not just a movement detector.

### 7. Website publishing is technically working, but it is faithfully publishing a small/narrow selection

Current website/API artifact state:

- Homepage artifact exists and is fresh from `2026-06-30T11:13:26Z`.
- Public QA passed, score `9.0`, safe_to_publish `yes`.
- Warning: `Public homepage/signal rows below owner activity floor: 2`.
- Warning: deterministic/fallback ranking.
- `live-moves.json` has `4` rows.
- `intel-feed.json` has `952` rows.
- `stories.json` has `15` rows.

Conclusion: website publishing is not the main mechanical failure. It is publishing the small row set the backend gives it. Public QA is also not sufficient as a breadth gate; it passes because the exposed rows are grounded and safe, not because all owner-qualified inventory is exposed.

### 8. Important new bug/risk: background Heisenberg ledger timestamps can confuse the canonical selector

The canonical selector `select_belief_shift_candidates()` currently selects only rows with the maximum `market_window_scan_ledger.checked_at` timestamp.

Recent ledger timestamps show two different kinds of writes:

- Full lifecycle run at `2026-06-30T11:15:56.601590Z`: `13375` rows across `2675` markets.
- Background Heisenberg compute batches after that:
  - `2026-06-30T11:17:36Z`: `320` rows / `64` markets.
  - `2026-06-30T11:38:48Z`: `240` rows / `48` markets.
  - `2026-06-30T14:32:48Z`: `250` rows / `50` markets.

Because the selector uses only `max(checked_at)`, after a background batch it may select from only the last 50-market batch rather than the last complete 2675-market lifecycle pass.

At the latest background timestamp `2026-06-30T14:32:48Z`:

- `allow_near_settled=False`: selector returns `0` rows.
- `allow_near_settled=True`: selector returns `2` rows, both near-settled Vucic 7d/30d rows that frontend public filters reject.

At the full lifecycle timestamp `2026-06-30T11:15:56Z`:

- `allow_near_settled=False`: selector returns `4` rows.
- `allow_near_settled=True`: selector returns `6` rows, but 2 are near-settled.

This is a real architecture bug/risk: partial background batch writes and full lifecycle writes are mixed in the same ledger table without a run type / cycle id / complete-run marker. A future publish path that calls the selector after background ingestion could see an artificially tiny public set.

### 9. Scheduler overlap/db-lock is still visible in systemd status

Current systemd status shows:

- `pmn-cycle.service` failed at `2026-06-30T11:18:04Z` with `sqlite3.OperationalError: database is locked`.
- `pmn-heisenberg-ingest.service` is currently succeeding and runs every cool-down interval.
- The code now has a shared CLI lock in `pmn/orchestrator/cli.py` for both `run-once` and `heisenberg-ingest`, but the earlier failed systemd status remains and the lock behavior still needs explicit verification.

Interpretation: the root overlap bug was found and patched, but the unit state still shows the old failure. Future service behavior should be verified before claiming the scheduler is fully stable.

## Root-cause answer by layer

### Polymarket/CLOB identification

Status: mostly healthy.

Evidence: 2100 active/open markets, all active rows have event/slug/condition/yes/no-token/url identity; source health is green.

Not the current main underpopulation cause.

### Heisenberg API / evidence

Status: partially healthy.

Long-window candle storage is mostly strong. Short-window Heisenberg-only coverage is weak because the timer processes only 120 due jobs while thousands are pending/due.

This matters for freshness and background truth, but the latest full cycle still used local snapshots enough to check most 1h/8h/24h rows.

### Computation

Status: computation is producing many rows.

Evidence: 5151 delta signals, 104533 scored signals, lifecycle delta candidates across all official windows.

Not empty, but `candidates_found` is currently too loose as a public/article promise because it counts delta-only candidates before activity/current/public filters.

### Curation / public selector / story lifecycle

Status: primary underpopulation cause.

Reasons:

1. Public selector applies strict volume/liquidity/current-market gates after lifecycle delta candidates.
2. 7d/30d currently use `volume_24h` for activity gate instead of window/source-period volume, suppressing some legitimate long-window stories.
3. Near-settled filters remove major long-window moves; this may be correct product taste, but it means high delta counts do not become articles.
4. Story lifecycle budget is very narrow: latest cycle published 1 new story and rewrote 2; six rewrites were denied by budget.
5. Homepage currently repeats only three unique story URLs across visible movement rows; Asset Odds has no story URLs.
6. Partial background ledger timestamps can make the canonical selector see only a 40–60 market batch instead of the full lifecycle run.

### Website publishing

Status: mechanically working.

The website and static APIs are writing the artifacts they are given. Public QA passes for safety/grounding but does not prove sufficient breadth.

## Recommended fix plan, in order

### Phase 1 — Fix measurement semantics before changing thresholds

1. Split lifecycle counts into explicit tiers:
   - checked rows,
   - delta-threshold rows,
   - activity-qualified rows,
   - current/not-near-settled rows,
   - public selector rows,
   - story-eligible rows,
   - stories persisted,
   - homepage rows.
2. Update `window_coverage_latest.json` and public QA/reporting so `candidates_found` cannot be mistaken for “articles PMN should show.”
3. Add an owner breadth warning when lifecycle delta candidates are high but public selector rows are tiny.

### Phase 2 — Fix the partial-ledger selector bug

1. Add a `run_id` / `cycle_id` / `run_type` / `is_complete_full_scan` marker to `market_window_scan_ledger`, or add a separate latest-complete coverage artifact/table.
2. Make `select_belief_shift_candidates()` read the latest complete full lifecycle scan, not simply `max(checked_at)`.
3. Keep background Heisenberg partial compute updates in `market_window_state`, but do not let their partial ledger timestamps define the public selector universe.
4. Add a regression test: after a full 2100-market ledger write and then a 50-market background ledger write, the selector must still use the full run for public inventory.

### Phase 3 — Repair long-window public activity gating

1. For 7d and 30d rows, evaluate activity using `volume_window` / source 1w or 1mo volume where available, not only `volume_24h`.
2. Keep liquidity as a separate quality guard.
3. Re-run the selector on existing data and compare before/after counts before publishing.
4. Add tests using examples like Fed rate hike / OpenAI IPO / California wealth tax where long-window movement + window volume is meaningful despite low 24h volume.

### Phase 4 — Decide article inventory policy separate from signal inventory

1. Define what “article” means for PMN:
   - every public movement row gets a story URL?
   - only top N per window get full pages?
   - Asset Odds rows get story pages or remain source-link rails?
2. If owner wants more articles, increase/broaden the deterministic story-page layer first, not Hermes token usage.
3. Preserve low-token mode: use rule-based story pages and upgrade with Hermes only for top-quality lead/rewrite candidates.
4. Add a public QA breadth gate: visible homepage should not collapse to 3 unique story URLs when official-window candidates exist across many markets.

### Phase 5 — Tune Heisenberg background throughput safely

1. Do not run a full expensive backfill blindly.
2. Increase/reshape the background worker only after checking provider pressure:
   - process more jobs per service run, or
   - split fetch_recent / fetch_long / compute into separate paced services, or
   - run compute globally after fetch batches.
3. Track backlog drain time as an artifact: due pending jobs, processed per run, estimated time to freshness.
4. Preserve retry/backoff and API errors.

### Phase 6 — Verify scheduler lock and clear stale failed unit state

1. Explicitly test that `run-once` and `heisenberg-ingest` do not overlap.
2. Reset the stale failed `pmn-cycle.service` state only after confirming the lock works.
3. Consider systemd-level mutual exclusion (`Conflicts=` or lock wrapper) if the Python lock is not enough.

## Bottom line

PMN is not underpopulated because Polymarket identity is broken. It is also not simply because Heisenberg is broken.

The main current issue is a curation/public-inventory architecture issue:

- computation finds many delta moves,
- but public/article eligibility is much narrower,
- long-window activity is probably using the wrong volume measure,
- story generation/persistence is budgeted to a tiny subset,
- and the canonical selector can be confused by partial background ledger timestamps.

Fix the selector/run-boundary and long-window activity gate first. Then define the owner-facing article inventory contract and only then increase story production.
