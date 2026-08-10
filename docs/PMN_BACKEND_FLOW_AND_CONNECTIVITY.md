# PMN Backend Flow and Connectivity

Last updated: 2026-07-04T03:08Z
Owner intent: this is a living backend memory file. Update it whenever PMN backend flow, tables, scheduler behavior, Heisenberg usage, curation, publishing, or QA wiring changes. Do not rely on Hermes context-window memory for this architecture.

## 0. What this doc preserves

PMN has moved from a simple fetch -> signal -> page publisher into a full market-intel pipeline:

1. collect current Polymarket state,
2. preserve market metadata and snapshots,
3. maintain a checked-or-skipped official-window ledger,
4. use Heisenberg as a background candle/evidence layer rather than a synchronous website call,
5. compute movement evidence for 1h / 8h / 24h / 7d / 30d,
6. select public market-intel rows through deterministic editorial gates,
7. write article/story pages and static API/frontend payloads,
8. run deterministic public QA/operator reports.

The key pattern to remember: backend evidence is the source of truth; frontend is a static reader of published artifacts. The website should not call Heisenberg or infer truth on its own.

### 2026-07-01 mini-100 workflow proof and short-window fallback

Owner asked to stop proving the full universe first and instead run a bounded 100-market workflow from Polymarket identity through Heisenberg/window computation into mini public artifacts.

Mini proof report:
- `/home/ubuntu/pmn/docs/PMN_MINI_100_WORKFLOW_20260701.md`

Mini runner:
- `/home/ubuntu/pmn/scripts/run_mini_100_workflow.py`

Latest mini output:
- `/home/ubuntu/pmn/out/mini_100_latest`

Important backend lesson:
- In the first mini run, Heisenberg daily/long candles worked well, but recent 1h candles existed for only 27/100 sampled tokens. Treating missing recent Heisenberg candles as final `provider_error` caused weak 1h/8h/24h coverage even though PMN had local Polymarket snapshots.
- `pmn.market_intel.heisenberg_ingestion.compute_variations()` now falls back to local Polymarket snapshots for short windows (`1h`, `8h`, `24h`) when recent Heisenberg candles are missing.
- Long windows (`7d`, `30d`) still require Heisenberg/daily candles or another explicit long-window provider; do not infer 30d from insufficient local history.
- Fallback rows are recorded with provider `local_cache`, not mislabeled as Heisenberg.

Verified mini-100 result after the fix:
- enqueued 300 jobs for 100 markets
- processed 300
- failed 0
- 1h/8h/24h coverage reached 100% through 27 Heisenberg recent-token checks plus 73 local-cache fallback checks
- 7d/30d coverage reached 100%/100% eligible handling through Heisenberg/daily candles
- mini workflow verdict: `working`
- full test suite after the change: 283/283 OK

Production implication:
- The bounded mini run proved the fallback mechanics. The production full-cycle fix now refreshes cached window state before writing the lifecycle ledger; see the next section.

### 2026-07-01 production stale-precomputed fix

A full no-Hermes production cycle initially showed only 6.81% `1h`/`8h` coverage because many rows in `market_window_state` were older than the short-window TTL and were counted as `stale_precomputed_state` skips.

Root cause and backend rule:
- `pmn-heisenberg-ingest.service` drains a bounded due queue (`--limit 300`) and may not compute every market/window before a full website cycle.
- `job_market_intel_lifecycle()` now runs `pmn.market_intel.heisenberg_ingestion.compute_variations(conn)` before `run_market_intel_lifecycle()`. This recomputes all locally/cached official windows from stored Heisenberg candles plus local PMN snapshots before the coverage ledger is written.
- `run_market_intel_lifecycle()` also no longer treats `stale_precomputed_state` as a permanent terminal skip when direct Heisenberg budget/provider availability exists; it may refresh that stale row. Other provider errors/skips are still preserved to avoid unbounded synchronous API calls.

Verified production cycle after the fix:
- `/home/ubuntu/pmn/out/jobs/fix_1h8h_cycle_20260701_060459.log`
- cached-state refresh inside cycle: 2,095 markets, 10,475 states written
- `1h`: 2,095/2,095 checked, 100.0% coverage, providers `heisenberg=1059`, `local_cache=1036`, candidates_found 32
- `8h`: 2,095/2,095 checked, 100.0% coverage, providers `heisenberg=1059`, `local_cache=1036`, candidates_found 25
- `24h`: 2,095/2,095 checked, 100.0% coverage
- `7d`: 2,095/2,095 checked, 100.0% coverage
- `30d`: 2,075/2,075 checked, 100.0% coverage
- full tests after the change: 285/285 OK
- public QA after full cycle: pass, `safe_to_publish=yes`, score 9.5

Remaining backend/product distinction:
- Backend official-window coverage is now green for the cycle. Public surface allocation still exposed only four `1h` rows on the homepage in that run, so the next issue is public inventory/diversity/allocation rather than raw coverage.


### 2026-07-04 frontend-only dashboard redesign note

The perfect-dashboard mockup pass did not change backend collection, lifecycle, Heisenberg, story generation, source-link construction, or static API publishing. Backend remains the source of truth; the frontend now only normalizes additional presentation aliases (`sportsMatches`/`assetOdds`) onto the existing published supplement shapes. Treat this as a render-contract compatibility addition, not a backend pipeline change.

### 2026-07-03 Polymarket supplement rule for Asset Odds and Live Sports

The homepage first-row supplement is owned by `pmn/publish/polymarket_supplement.py` and is read-only relative to PMN storage/state. It may fetch public Polymarket pages/API endpoints to build presentation rails, but must not mutate scraper state or lifecycle ledgers.

Asset Odds backend contract:
- Use Finance/Crypto July 2026 monthly asset-price events, not generic current snapshot filler and not broad valuation/IPO/status markets.
- Read sibling markets in the whole event before producing the row.
- Publish one row per asset with `asset`, `assetRange`, `assetContext`, source URL, representative probability/window fields for contract compatibility, and a stable `surfaceDedupeKey`.
- `assetRange` should be an event-level interpretation such as `Priced $60–$65 by July 2026`, derived from adjacent target branches around the pricing boundary or nearest meaningful pair. Do not expose raw branch labels like “WTI below $65 64%” as the first-screen copy.
- Keep owner-priority ordering: WTI, Gold, Silver, S&P 500, NatGas, BTC, ETH, SOL, XRP, DOGE, then equities/crypto equities.
- Frontend asset logo mapping should resolve to local PNGs where possible; do not rely on external hotlinked logo URLs at render time.

Live Sports supplement contract:
- Backend still publishes up to six upcoming World Cup Polymarket events when available so downstream pages/APIs retain inventory.
- The current homepage frontend uses only the first three visible sports rows and renders them as compact match modules with league/time, two-team odds, optional Draw odds, and a team-colored probability bar.
- Each sports row must carry up to three candidates, including Draw when the market has it, so the frontend can decide whether to show Draw copy without inventing odds.
- The 2026-07-03 screenshot-preserving UI change was frontend-only; it did not change Polymarket supplement fetching, storage, lifecycle ledgers, or backend curation gates.

Verification for supplement/frontend edits remains: compileall, `node --check assets/app.js`, JSON validation, targeted frontend regression tests, `frontend-contract`, `public-qa`, and browser visual QA.

## 1. Primary runtime entrypoints

Main single-cycle command:

```bash
cd /home/ubuntu/pmn
python3 -m pmn.orchestrator.cli run-once
```

Main CLI file:

- `pmn/orchestrator/cli.py`

CLI commands currently wired:

- `run-once` -> one full cycle, then saves `out/jobs/latest_cycle.json`.
- `run-forever` -> repeated cycle loop with overlap lock.
- `heisenberg-ingest` -> background Heisenberg queue worker / artifacts.
- `health` -> current health snapshot.
- `latest` -> latest saved cycle result.
- `public-qa` -> deterministic public QA gate.
- `operator-report` -> daily/operator report writer.
- `retention-dry-run` -> cleanup preview/apply.

Phase-1 frontend/autopilot guardrail added on 2026-07-01:

- `frontend-contract` -> validates the static frontend/API/artifact contract without running a cycle.
- Implementation: `pmn/publish/frontend_contract.py`.
- Public QA now runs this contract automatically in production mode and merges any risks into `safe_to_publish`.
- This protects the VPS/autopublish flow against frontend structure edits that remove required DOM mounts, break `home.json`/API root keys, drop official windows, point to missing story files, or stop `assets/app.js` from fetching the canonical payload.

Verified after wiring:

```bash
python3 -m pmn.orchestrator.cli frontend-contract
# status=pass, safe_for_frontend_change=true, risks=0

python3 -m pmn.orchestrator.cli public-qa
# status=pass, safe_to_publish=yes, score=9.0, frontend_contract_risks=0
```

Systemd wrapper created for post-Heisenberg refresh:

- `/home/ubuntu/pmn/scripts/run_full_refresh_after_heisenberg.sh`

That wrapper takes a backup, runs the full `run-once`, then downstream QA/reporting steps as scripted. Use systemd for long/bounded jobs so they survive shell/session loss.

## 2. Full `run_once` order

The canonical cycle is in:

- `pmn/orchestrator/runner.py::run_once`

Current order:

1. `init_db(get_db_path(config))`
2. `job_fetch_sources(config)`
3. `job_normalize_and_store(config)`
4. `job_market_intel_lifecycle(config)` if `market_intel_lifecycle_enabled`
5. `job_event_thinking_layer(config)` if `event_thinking_enabled`
6. `job_detect_signals(config)`
7. `job_detect_heisenberg_long_window_signals(config)` if `heisenberg_long_history_enabled`
8. `job_apply_event_thinking_decisions(config)`
9. `job_extract_features(config)` if `extract_features`
10. `job_curate_signals_gen2(config)`
11. `job_engine_pipeline_gen2(config)` if `engine_pipeline`
12. `job_apply_event_thinking_decisions(config)` again as final enrichment pass
13. `job_publish_frontend_gen2(config)` if `publish_frontend`
14. `job_publish_static_api(config)` if `publish_api`
15. `job_publish_social_queue(config)` only if `publish_social`; active path is now `pmn.social.pipeline.run_social_telegram_cycle`, which takes every website-qualified story from `stories`, builds compact evidence, reuses the website headline for Telegram copy, runs QA/repair/dedupe only, schedules with a hard 300-second gap, and sends at most one due Telegram post only when `social_telegram_live` / `PMN_SOCIAL_TELEGRAM_LIVE` is enabled.
16. `run_public_qa(get_out_dir(config))`
17. `job_health_snapshot(config)`
18. `evaluate_component_health` + `write_component_health_report`
19. `summarize_token_roi_from_db` + `write_token_roi_report`
20. `write_daily_operator_report`
21. `write_cycle_loop_memories`
22. CLI `run-once` saves results via `save_cycle_result(results)`.

Important: this order means frontend/API artifacts are only trustworthy after the publish and QA phases complete. A completed Heisenberg queue alone is not a completed website refresh.

## 3. Source collection and normalization

Files:

- `pmn/orchestrator/jobs.py::job_fetch_sources`
- `pmn/orchestrator/jobs.py::job_normalize_and_store`
- `pmn/collectors/polymarket.py`
- `pmn/normalizers/polymarket.py`
- `pmn/storage/snapshots.py`

Flow:

1. Fetch source payloads from configured `sources`.
2. Store fetched payloads in `config['_source_payloads']` for reuse inside the same cycle.
3. Normalize markets/events/tokens into first-class records.
4. Write to SQLite via `write_market_snapshot`.
5. Record source success/failure in `source_health`.

Launch/public rule: PMN public launch surfaces are Polymarket-only unless owner changes that. Backend may still contain Kalshi/Galaxy legacy capabilities, but public filters should block them.

Critical normalized fields that must survive even when `store_raw_json=false`:

- `market_created_at`
- `market_start_date`
- `market_end_date`
- `active`
- `closed`
- `archived`
- `accepting_orders`
- `yes_token_id` / token ids
- cached source fields such as 1w/1m price change and volume

Those fields are needed for age gating and long-window eligibility. Losing them creates false uncertainty later.

## 4. Database source-of-truth map

Schema file:

- `pmn/storage/schema.sql`

Core live-market tables:

- `markets` — canonical market identity, source URL/slug, active/closed/archive metadata.
- `events` — event-level identity.
- `event_markets` — event-to-market joins.
- `market_tokens` — yes/no/clob token identity.
- `market_snapshots` — current and historical local probability/volume/liquidity snapshots.
- `source_health` — source fetch state.

Signal/story tables:

- `signals` — detected market moves and routing/curation state.
- `movement_evidence` — provider/window evidence for movement checks.
- `stories` — published/story-memory lifecycle rows and story JSON.
- `ai_decision_log` — AI/rule decision instrumentation and token/decision audit trail.

Market-intel lifecycle tables:

- `market_scan_state` — per-market persistent lifecycle state, first/last checks, next 30d check, skip reason, scan priority.
- `market_window_scan_ledger` — per-market/per-window checked-or-skipped proof for official windows.
- `coverage_report` — summarized coverage telemetry.

Heisenberg background tables:

- `market_scan_queue` — due/running/done/error jobs for candle fetch and variation compute.
- `price_candles` — stored Heisenberg candles by market/token/interval/time.
- `market_window_state` — latest computed 1h/8h/24h/7d/30d state per market/window.

Commercial/API tables:

- `api_keys`
- `api_usage`
- `webhook_subscriptions`
- `webhook_deliveries`

## 5. Official-window contract

Owner-approved public windows:

- `1h`
- `8h`
- `24h`
- `7d`
- `30d`

Core files:

- `pmn/editorial/windows.py`
- `pmn/editorial/movement_policy.py`
- `pmn/signals/delta.py`
- `pmn/signals/triggers.py`
- `pmn/market_intel/lifecycle.py`
- `pmn/market_intel/heisenberg_ingestion.py`

Connectivity rule:

- If a new official window is added or changed, it must be changed consistently in movement policy, history provider offsets, delta/triggers, lifecycle ledger, Heisenberg compute, selector, frontend payload, API payload, and public QA.

Age gating:

- A market is eligible for a window only after it has been observable/open for that long.
- Prefer Polymarket `market_start_date` / `market_created_at` over PMN `first_seen_at` where available.
- Too-young markets must be explicitly skipped with a reason, not silently ignored.

## 6. Market-intel lifecycle ledger

File:

- `pmn/market_intel/lifecycle.py`

Job wrapper:

- `pmn/orchestrator/jobs_gen2.py::job_market_intel_lifecycle`

Purpose:

- Write checked-or-skipped proof for each active Polymarket market and official window.
- Avoid pretending a curated shortlist equals complete coverage.
- Surface provider, eligibility reason, skip reason, current/previous probability, delta, and next check timing.

Outputs:

- DB: `market_scan_state`
- DB: `market_window_scan_ledger`
- JSON: `out/operator/window_coverage_latest.json`

Interpretation:

- `checked` means PMN has evidence for that market/window.
- `skipped` is acceptable only if the skip reason is honest: too young, no token, provider unavailable, not due, insufficient local history, etc.
- Coverage reports are owner/operator truth; public homepage counts are not a substitute for coverage.

## 7. Heisenberg background-ingestion architecture

Files:

- `pmn/market_intel/heisenberg_ingestion.py`
- `pmn/history/heisenberg.py`
- `pmn/history/provider.py`
- `scripts/run_heisenberg_full_backfill_once.py`

Core design:

- Heisenberg API calls are queued/background work.
- Website generation should not synchronously call Heisenberg for every market/window.
- Queue is per token and candle type, not per official window.

Queue job types:

- `fetch_recent_candles` — 1h interval, last 24h; feeds 1h/8h/24h.
- `fetch_long_candles` — 1d interval, last 30d; feeds 7d/30d.
- `compute_variations` — local compute from stored candles; no Heisenberg API call.

Main commands:

```bash
python3 -m pmn.orchestrator.cli heisenberg-ingest --enqueue
python3 -m pmn.orchestrator.cli heisenberg-ingest --run-due --limit 100
python3 -m pmn.orchestrator.cli heisenberg-ingest --compute --artifacts
```

Tables/artifacts:

- `market_scan_queue` — queue state.
- `price_candles` — stored candles.
- `market_window_state` — latest computed movement state.
- `coverage_report` — coverage summary.
- `out/operator/heisenberg_window_coverage_latest.json`
- `out/frontend/v2/precomputed-home.json`
- `out/api/v1/precomputed-live-moves.json`

Operational lesson:

- For large backfills, drain fetch jobs conservatively, then run one global compute/artifact pass.
- Do not run thousands of queued `compute_variations` jobs one-by-one if a global compute is available.
- Preserve 429/provider errors. Do not mark rate-limited/failed API responses as empty no-candle truth.
- Routine hourly/4h production should be incremental due work, not full-universe refills.

## 8. Event-thinking and deterministic engine layer

Files:

- `pmn/orchestrator/jobs_gen2.py::job_event_thinking_layer`
- `pmn/engine/event_thinking.py`
- `pmn/orchestrator/jobs_gen2.py::job_engine_pipeline_gen2`
- `pmn/engine/sense.py`
- `pmn/engine/synthesize.py`
- `pmn/editorial/scoring.py`
- `pmn/editorial/routing.py`
- `pmn/engine/report_plan.py`

Pattern:

1. Build event packets from current Polymarket data.
2. Shortlist Heisenberg candidates within a bounded budget.
3. Persist/cache event decisions.
4. Build market-event candidates from `signals`.
5. Synthesize narratives by cluster/event.
6. Score candidates with editorial/market features.
7. Route to product surfaces: hero, homepage, live move, asset rail, track-only, ignore, etc.
8. Persist route/scores/window metadata back into `signals.decision_json`.

Important: `job_engine_pipeline_gen2` is deterministic/no-LLM. It prepares structured product routing and report plans.

## 9. Signal detection and Heisenberg long-window signal detection

Local detection:

- `pmn/orchestrator/jobs.py::job_detect_signals`
- `pmn/signals/triggers.py::detect_and_upsert_signals`

Heisenberg long-window scan:

- `pmn/orchestrator/jobs_gen2.py::job_detect_heisenberg_long_window_signals`
- `pmn/history/heisenberg_moves.py`
- `pmn/history/provider.py`

Connectivity:

- Local snapshots handle short/current comparisons when history exists.
- Cached Polymarket fields and Heisenberg handle long windows when local history is too short.
- `select_due_long_window_markets` feeds due 7d/30d checks from lifecycle state.
- Any low candidate count after a backfill is not proof of no moves until usable candle/provider coverage is checked.

## 10. Curation and allocation

Files:

- `pmn/orchestrator/jobs_gen2.py::job_curate_signals_gen2`
- `pmn/editorial/allocator.py`
- `pmn/editorial/belief_shifts.py`
- `pmn/editorial/belief_shift_assignment.py`
- `pmn/editorial/movement_policy.py`

Current pattern:

1. Curate candidate/curated `signals`.
2. Rank with hybrid/rule features.
3. Engine writes `decision_json` with route, scores, dominant/supporting windows, topic class.
4. `allocate_sections` splits rows into surfaces.
5. Canonical Biggest Belief Shifts selector can override live/API/browse allocation so homepage and live-moves API agree.

Important public rule:

- Public display should not be a random dump of historical signals.
- Biggest Belief Shifts should use the canonical current-cycle selector and owner official-window policy.
- Homepage/API should share a selector; do not let frontend sanitizer and API publisher drift apart.

## 11. Story lifecycle and writing

Files:

- `pmn/orchestrator/jobs_gen2.py::job_publish_frontend_gen2`
- `pmn/newsroom/lifecycle.py`
- `pmn/reporter/packet.py`
- `pmn/reporter/hermes_engine.py`
- `pmn/reporter/variants.py`
- `pmn/reporter/quality_gate.py`
- `pmn/reporter/article.py`
- `pmn/publish/stories.py`

Flow inside `job_publish_frontend_gen2`:

1. Load curated signals joined to markets.
2. Apply public movement/current-market filters.
3. Apply story lifecycle decision: publish new, update existing, reframe, reuse existing, track, archive, etc.
4. Respect story-generation budget.
5. Build reporter packets.
6. Generate variants through writer. If Hermes is disabled/unavailable, deterministic rule-based writer still publishes.
7. Select best variant with quality gate.
8. Apply story clocks.
9. Carry forward still-valid memory stories.
10. Archive stale stories through review clocks.
11. Build deterministic article sections.
12. Apply article-context editorial pass.
13. Filter low-quality story pages.

Image/source-media rule:

- Generated-image cycle support has been removed from PMN. The live cycle no longer writes image prompt queues or carries image-generation budget fields.
- Source/open-license/manual image helpers are separate from generated images and may remain only when they preserve attribution/relevance evidence.

## 12. Publishing outputs

Files:

- `pmn/publish/frontend.py`
- `pmn/publish/api_static.py`
- `pmn/publish/stories.py`
- `pmn/publish/atomic.py`

Main output artifacts:

- `data.json` — legacy compatibility payload.
- `out/frontend/v2/home.json` — canonical homepage static payload.
- `out/frontend/v2/precomputed-home.json` — Heisenberg/background precompute artifact.
- `out/api/v1/signals.json`
- `out/api/v1/intel-feed.json`
- `out/api/v1/live-moves.json`
- `out/api/v1/stories.json`
- `out/api/v1/health.json`
- `stories/*.html` — static second-page story memos.
- `out/social/cards/*.svg` — social card assets.

Story-page safety pattern:

- If a public homepage/API row exposes `storyUrl`, a matching `stories/*.html` page must exist.
- `_public_story_pages(stories, public_rows)` intentionally creates fallback story-page rows for visible public URLs so pruning does not create 404s.
- Public QA checks this; missing story pages are publish-blocking risks.

## 13. QA, health, reports, and loop memory

Files:

- `pmn/operator/public_qa.py`
- `pmn/operator/daily_report.py`
- `pmn/learning/component_health.py`
- `pmn/learning/token_roi.py`
- `pmn/operator/loop_memory.py`

Artifacts:

- `out/operator/public_qa_latest.json`
- `out/operator/component_health_latest.json`
- `out/operator/token_roi_latest.json`
- `out/operator/reports/latest_daily_operator_report.md`
- `out/hermes/reports/latest_operator_report.md`
- `docs/pmn_loop_memory/stage_*.md`

QA gates include:

- Polymarket source URL shape.
- Story URL shape and rendered story-page existence.
- Forbidden/generic public copy.
- Owner 9/10 component threshold.
- Asset rail underpopulation / public surface risks.
- Story page required sections: News Brief, Source Contract, Market Context.

Remember: automated QA can pass while visible frontend polish still has problems. Browser/rendered verification remains separate.

## 14. Backups and safe full refresh pattern

Before big production refreshes:

1. Verify no competing `pmn-cycle.service`/manual cycle is already running.
2. Back up `pmn-live.db` and public artifacts.
3. Start long work under systemd/tmux-like durability.
4. Capture logs under `/home/ubuntu/pmn/logs/`.
5. Run one full cycle.
6. Run public QA and operator report.
7. Verify homepage/API/story artifacts refreshed.
8. Update `docs/PMN_WORKING_LOG.md`.

Current helper:

- `/home/ubuntu/pmn/scripts/run_full_refresh_after_heisenberg.sh`

## 15. What should never be forgotten

- The backend now has two distinct coverage layers: lifecycle ledger and Heisenberg candle-backed state.
- A drained Heisenberg queue is not the same as a completed public website refresh.
- A public homepage count is not proof of complete market/window coverage.
- The website must consume artifacts; it must not invent movement truth.
- Official windows are 1h, 8h, 24h, 7d, 30d.
- Every skipped market/window needs an explicit reason.
- Homepage, Biggest Belief Shifts, live-moves API, and intel feed must not use contradictory selectors.
- Story pages must exist for every exposed `storyUrl`.
- PMN should keep public launch Polymarket-only until explicitly changed.
- Generated images and social posting remain off unless explicitly re-enabled.

## 16. Current product workflow classification

The live PMN product should now be understood as this explicit flow:

1. Polymarket Gamma events/markets fetch.
2. Polymarket identity normalization: event id/slug, market id/slug, condition id, question id, CLOB yes/no token ids, canonical URLs, active/closed/archive flags.
3. SQLite storage: `markets`, `events`, `event_markets`, `market_tokens`, `market_snapshots`, `source_health`.
4. Active-market reconciliation: absent current Polymarket markets become inactive/stale and do not inflate the scan denominator.
5. Background Heisenberg ingestion from Polymarket CLOB token ids.
6. Official-window lifecycle ledger for 1h, 8h, 24h, 7d, 30d.
7. Movement detection and event thinking.
8. Deterministic routing/selection for public surfaces.
9. Static frontend/API/story publish.
10. Public QA, component health, token ROI, operator report, loop memory.

The durable cleanup plan for irrelevant modules is:

- `docs/PMN_PIPELINE_CLEANUP_AND_POLYMARKET_FLOW_20260630.md`

Generated-image cleanup completed in that pass:

- Removed `pmn/media/generate_images.py`.
- Removed `pmn/media/image_prompts.py`.
- Removed `tests/test_image_prompts.py`.
- Removed `tools/send_local_image_job.py`.
- Removed image queue writing from `job_publish_frontend_gen2`.
- Removed image generation budget/config/env fields from the live cycle.
- Removed stale output artifacts `out/pmn_windows_image_worker.zip` and `out/media/image_queue.jsonl`.
- Removed obsolete systemd image-off env/drop-in because generated-image support is no longer present in the cycle.

Keep vs remove rule:

- Keep `pmn/media/source_images.py` and `pmn/media/manual_images.py` only as attributed source/manual-image helpers, not generated-image providers.
- Treat social, commercial API, training, monitoring, feedback, and non-Polymarket collectors as quarantine candidates until each has a backup, dependency audit, targeted tests, and explicit removal patch.

## 17. Update checklist for future backend changes

Whenever backend code changes, update this doc if any answer changes:

- What command runs the cycle?
- What phases run, and in what order?
- Which DB tables are source of truth?
- Which job writes each artifact?
- Which selector feeds homepage/API/live moves?
- How does a market/window become checked, skipped, or public?
- Is Heisenberg background/incremental or synchronous/full-universe?
- Which QA gates prove publish safety?
- Which generated artifacts should a future Hermes session inspect first?

Verification commands after backend changes:

```bash
cd /home/ubuntu/pmn
python3 -m unittest discover tests -v
python3 -m pmn.orchestrator.cli run-once
python3 -m pmn.orchestrator.cli public-qa
python3 -m pmn.orchestrator.cli operator-report
```

If a full cycle is too long or blocked, report exactly which subset ran and do not claim full completion.

---

## 18. 2026-06-30 operational update: active-market reconciliation and Heisenberg cool-down timer

Stale-market reconciliation fix:

- `job_normalize_and_store` must reconcile stale Polymarket markets against the canonical storage `market_id`, not only against a raw normalized record field called `market_id`.
- Polymarket normalized records may arrive with `source_market_id` and `slug` but no direct `market_id`; reconciliation now uses the storage normalizer path before marking absent markets inactive.
- Verified production state after the fix: the DB still has 2675 historical market rows, but only 2100 are active/open and 575 are inactive/stale. Latest Polymarket normalization total is 2100.
- Regression test: `tests.test_storage_snapshots.TestStorageSnapshots.test_job_normalize_reconciles_polymarket_records_without_market_id_field`.

Heisenberg background timer update:

- The background ingestion timer is intentionally a cool-down timer now: `/etc/systemd/system/pmn-heisenberg-ingest.timer` uses `OnUnitInactiveSec=15min`.
- Reason: the old five-minute cadence could become effectively continuous because a normal ingestion run can last several minutes. The cool-down interval starts after the service finishes.
- Latest verified service run before the clean cycle: `markets_seen=2100`, `enqueued=119`, `skipped_no_token=0`, `processed=120`, `failed=0`.
- The timer writes `out/operator/heisenberg_window_coverage_latest.json`, `out/api/v1/precomputed-live-moves.json`, and `out/frontend/v2/precomputed-home.json`.

Full-cycle verification checkpoint:

- Command: `PMN_HERMES_ENABLED=0 PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0 PMN_IMAGE_PROMPT_QUEUE_ENABLED=false PYTHONUNBUFFERED=1 python3 -m pmn.orchestrator.cli run-once`.
- Completed successfully at `2026-06-30T10:27:51Z` and saved `out/jobs/latest_cycle.json`.
- Lifecycle coverage after active-market cleanup: 1h 100.0%, 8h 99.95%, 24h 99.81%, 7d 100.0%, 30d 100.0% over the active/eligible market set.
- Public QA in-cycle: pass, safe_to_publish=yes, score=10.0. Explicit post-cycle QA: pass, safe_to_publish=yes, score=9.5 with only deterministic-ranker warning.

Reliability update:

- The VPS has a 2GB swapfile active and persisted in `/etc/fstab` to reduce OOM risk during full-universe cycles.
- `run_once` now performs explicit GC between major stages. This does not replace architectural optimization, but it made the full no-Hermes/images-off verification cycle complete on the 2GB host.

Important interpretation caveat:

- `out/operator/window_coverage_latest.json` may say `heisenberg_available=false` during a no-Hermes/low-token full cycle because the cycle consumes background/local cached window state instead of making synchronous Heisenberg API calls. For background ingestion health, inspect `heisenberg_window_coverage_latest.json` and the `pmn-heisenberg-ingest.service` journal.
- `heisenberg_window_coverage_latest.json` can still include stale state-row denominators from old inactive markets until old `market_window_state` rows are pruned/reconciled. Trust lifecycle active-market coverage for current public-cycle eligibility, and treat stale Heisenberg-state denominators as a cleanup item.


## 2026-06-30 resume fix: systemd env, API overwrite, and continuous timers

- Production root environment is now explicitly low-token in `/etc/pmn/pmn.env`: `PMN_HERMES_ENABLED=0`. This matters because `EnvironmentFile=/etc/pmn/pmn.env` can override or effectively defeat service drop-in expectations if the file still says `1`; verify the effective running process, not only `systemctl cat`.
- `pmn-cycle.service` runs `/usr/bin/python3 -m pmn.orchestrator.cli run-once` every 4 hours via `pmn-cycle.timer`; latest verified successful systemd run completed at 2026-06-30T16:34:26Z.
- `pmn-heisenberg-ingest.service` runs `/usr/bin/python3 -m pmn.orchestrator.cli heisenberg-ingest --enqueue --run-due --artifacts --limit 300` via `pmn-heisenberg-ingest.timer` every 15 minutes after service inactivity. The queue is intentionally drained in bounded batches rather than all at once.
- Important runner ordering pitfall fixed: `runner.py::run_once` calls `job_publish_frontend_gen2` and then legacy `job_publish_static_api`. The latter must also use the canonical Biggest Belief Shifts selector, otherwise it overwrites the canonical API files written during frontend publishing. `pmn/orchestrator/jobs.py::job_publish_static_api` now uses `select_belief_shift_candidates(..., assign_public=False, allow_near_settled=True)` for `signals.json` and `live-moves.json`, falling back to old signal rows only if the canonical selector is empty.
- Regression coverage: `tests.test_belief_shifts_selector.TestBeliefShiftSelector.test_legacy_static_api_job_preserves_canonical_belief_shift_live_moves`.
- Latest verification: full test suite 282/282 passed; public QA pass/safe_to_publish yes; `out/api/v1/live-moves.json` has 26 `liveMoves`; `out/api/v1/signals.json` has 26 `signals`; public HTTP on `http://3.6.87.128/` returned 200 for homepage and live-moves API JSON.

### 2026-07-02 owner feedback execution: manual Hermes writing, Heisenberg accounting, timing

Owner reviewed the full data/identity/evidence audit and gave updated backend direction:

- Future live website cycle target is 1 hour, but public/article auto-looping should stay off until explicitly requested for controlled test runs.
- Heisenberg historical candle ingestion is the slowest component and should remain a background backlog worker separate from article/frontend publication.
- Article writing should use deterministic market/event/branch evidence first, then Hermes AI only for the writing/reasoning layer.
- Event context is useful, but branch identity is critical: the article must describe the exact moving branch, not the strongest sibling branch in the same event.
- Per-stage timings are required so operators can see which stage broke or slowed down without re-debugging the whole stack.
- Story review cadence should align to the future 1-hour loop, not a hard-coded 15-minute review clock.
- APIs should preserve source/market URLs and expose story page URLs when a story page exists.
- Supabase is a future data/API-product candidate, not an immediate replacement for local SQLite evidence storage.

Backend changes:

- `pmn-cycle.timer` was stopped/disabled; `pmn-heisenberg-ingest.timer` remains active.
- Manual config now has `hermes_enabled=true`; systemd services still set `PMN_HERMES_ENABLED=0` so scheduled/background work stays token-safe.
- Reporter packets and Hermes prompts now include market id/slug/condition id/tokens plus event id/slug/title/url and exact `branch_market_id` / `branch_question`.
- Hermes prompt includes a branch-context rule: use the event for context but write about the exact branch that moved.
- `run_once()` now returns `results['_timing']` with per-stage seconds and total seconds.
- `market_intel.heisenberg_ingestion.run_due_jobs()` recovers stale `running` queue jobs older than 2 hours back to `pending` before selecting due jobs.
- Heisenberg coverage reports now count only current active Polymarket markets; stale/closed/archived/inactive `market_window_state` rows no longer inflate coverage or public candidates.
- Stories API keeps `storyUrl` / `hasStory=true` for rows with valid generated story pages.
- `story_review_interval_hours` config defaults to 1 hour and feeds `PMN_STORY_REVIEW_INTERVAL_HOURS` into story lifecycle code.

Verification:

- Targeted tests: 38/38 OK.
- Full tests: 296/296 OK.
- Public QA: pass, `safe_to_publish=yes`, score 9.5, risks=[].

Detailed report: `/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_ACTIONS_20260702.md`.


---

## 2026-07-03T03:54:12Z — Backend note: homepage Polymarket supplement is read-only

A read-only publisher supplement was added at `pmn/publish/polymarket_supplement.py` for owner-requested homepage rails. It calls public Polymarket/Gamma read endpoints during `publish_frontend_v2` and augments only the emitted frontend payload (`out/frontend/v2/home.json`) with `assetPredictions` and `sportsEvents` when the public reads succeed. It intentionally does not alter PMN tables, market snapshots, movement evidence, signal scoring, Heisenberg lifecycle, or stored backend logs. If public Polymarket reads fail, publisher keeps the existing curated PMN payload rather than breaking the backend publish path.


## 2026-07-03T08:32:41Z — Read-only Polymarket supplement now computes Asset Odds repricing context

- `pmn/publish/polymarket_supplement.py` remains read-only and still does not modify DB/state/ledgers, but its homepage rail payload is now smarter: it reads all sibling markets inside each configured monthly Finance/Crypto event, computes branch movement from Polymarket cached `oneDayPriceChange` / `oneHourPriceChange` / `oneWeekPriceChange`, sets `previousProbability`, `deltaPoints`, and the movement `window`, and emits an event-level `assetContext` range read.
- Asset rail order is intentionally asset-blocked rather than raw movement-sorted so WTI/commodities/major crypto reads are visible first, matching owner direction.
- Verification: compile OK, JSON refresh OK, frontend-contract pass, public-QA pass (`safe_to_publish=yes`, `asset_rail_score=10.0`).


## 2026-07-04 03:31:04Z — frontend-only dashboard pixel repair
- No backend payload fields or source URL semantics were changed. The frontend now normalizes legacy sports rows by ignoring draw for the Live Sports panel and normalizes old/real asset prediction rows into the Asset Odds rail shape.
- If a window section has fewer than three public homepage cards, the frontend uses display-only `DEMO_FALLBACK_CARDS` for layout continuity; these are not backend facts and do not replace generated article/source payloads.
