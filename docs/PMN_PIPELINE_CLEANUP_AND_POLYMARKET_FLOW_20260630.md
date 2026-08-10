# PMN Pipeline Cleanup and Polymarket Flow Plan — 2026-06-30

## Goal

Remove irrelevant legacy subsystems from the live PMN cycle, keep the working product pipeline small and explicit, and make the first backend layer — Polymarket event/market/CLOB-token ingestion — as well understood and auditable as the Heisenberg layer.

Owner direction:

- The product is now a Polymarket prediction-market intelligence/news site.
- The live pipeline should not keep unused image-generation/social/commercial/training leftovers in the cycle.
- The workflow should be classified and documented like the backend/frontend flow docs.
- The Polymarket first step must be treated as a first-class source-of-truth layer, not a vague fetch step.

## Current live pipeline classification

### A. Core live path — keep and protect

These files are currently connected to the live PMN product path:

1. Polymarket collection and identity preservation
   - `pmn/collectors/polymarket.py`
   - `pmn/normalizers/polymarket.py`
   - `pmn/sources/polymarket_identity.py`
   - `pmn/storage/snapshots.py`
   - `pmn/storage/schema.sql`

2. Heisenberg/background window state
   - `pmn/market_intel/heisenberg_ingestion.py`
   - `pmn/history/heisenberg.py`
   - `pmn/history/provider.py`
   - `pmn/history/heisenberg_moves.py`
   - `pmn/market_intel/lifecycle.py`

3. Movement and event intelligence
   - `pmn/editorial/windows.py`
   - `pmn/editorial/movement_policy.py`
   - `pmn/editorial/belief_shifts.py`
   - `pmn/editorial/belief_shift_assignment.py`
   - `pmn/signals/delta.py`
   - `pmn/signals/triggers.py`
   - `pmn/engine/event_thinking.py`
   - `pmn/engine/sense.py`
   - `pmn/engine/synthesize.py`
   - `pmn/engine/report_plan.py`

4. Story/public publishing
   - `pmn/newsroom/lifecycle.py`
   - `pmn/reporter/*`
   - `pmn/publish/frontend.py`
   - `pmn/publish/api_static.py`
   - `pmn/publish/stories.py`
   - `pmn/operator/public_qa.py`

5. Orchestration and operator reporting
   - `pmn/orchestrator/runner.py`
   - `pmn/orchestrator/jobs.py`
   - `pmn/orchestrator/jobs_gen2.py`
   - `pmn/orchestrator/cli.py`
   - `pmn/learning/component_health.py`
   - `pmn/learning/token_roi.py`
   - `pmn/operator/daily_report.py`
   - `pmn/operator/loop_memory.py`

6. Frontend/static site
   - `index.html`
   - `assets/app.js`
   - `assets/styles.css`
   - `out/frontend/v2/home.json`
   - `out/api/v1/*.json`
   - `stories/*.html`

### B. Keep but not as generated-image pipeline

These are not AI image-generation files; they are source/attribution helpers and should remain only if story pages use sourced/licensed images:

- `pmn/media/source_images.py`
- `pmn/media/manual_images.py`
- `data/manual_story_images.json`
- `tests/test_source_images.py`

Rule: these should never call an image-generation provider. They are allowed only for attributed source images/manual owner overrides.

### C. Removed in this cleanup pass

Generated-image cycle support was removed from the code path and filesystem:

- Deleted `pmn/media/generate_images.py`.
- Deleted `pmn/media/image_prompts.py`.
- Deleted `tests/test_image_prompts.py`.
- Deleted `tools/send_local_image_job.py`.
- Removed `write_image_queue` import and queue-writing branch from `job_publish_frontend_gen2`.
- Removed `image_queue_path` / `image_generation` fields from publish results.
- Removed image-generation budget fields/methods from `CycleBudget`.
- Removed `image_prompt_queue_enabled` and `max_image_generations_per_cycle` config defaults/env overrides and removed them from `pmn.local.json`.
- Removed systemd image-off environment lines/drop-in because there is no longer a generated-image cycle to switch off.
- Deleted stale generated-image output artifacts: `out/pmn_windows_image_worker.zip` and `out/media/image_queue.jsonl`.

Backup before deletion:

- `/home/ubuntu/pmn/backups/cleanup-20260630T105658Z/`

### D. Quarantine / next deletion candidates — inspect before deleting

These appear disconnected from the current public PMN launch path or are legacy/future-product surfaces. Do not delete in bulk without a backup and tests, because some are still imported by dashboards/tests or could be useful later.

1. Social/posting stack — currently disabled and not part of launch
   - `pmn/social/*`
   - `pmn/publish/social_queue.py`
   - social-card output artifacts under `out/social/`

2. Commercial/API-key/webhook stack — not part of current static public product
   - `pmn/commercial/*`
   - dynamic `pmn/api/*` dashboard/middleware pieces

3. Training/evaluation/learning experiments — not part of normal cycle except selected reporting/ranker files
   - `pmn/training/*`
   - `pmn/feedback/*`
   - `pmn/monitoring/*`
   - unused learning experiments such as bandit/champion-challenger/model-registry should be classified one by one.

4. Non-Polymarket source collectors — launch source is Polymarket-only
   - `pmn/collectors/kalshi.py`
   - `pmn/collectors/galaxy.py`
   - `pmn/normalizers/kalshi.py`
   - `pmn/normalizers/galaxy.py`

Important: these are not yet deleted because `orchestrator/jobs.py` still has source-switch branches and tests reference some historical behavior. The safe next step is to remove one subsystem at a time with tests.

## Polymarket first-layer workflow

PMN currently uses Polymarket Gamma endpoints for market/event metadata and CLOB token identity, then uses those CLOB token IDs for Heisenberg candle/window work.

### Step 1 — Fetch Polymarket events and markets

File:

- `pmn/collectors/polymarket.py`

Endpoints currently used:

- `https://gamma-api.polymarket.com/events?closed=false&limit=...&offset=...`
- `https://gamma-api.polymarket.com/markets?active=true&limit=...&offset=...`

Current sample fetch evidence:

- 1-page sample returned 5 events and 5 markets.
- Market payload includes core CLOB/provenance fields: `id`, `slug`, `conditionId`, `questionID`, `clobTokenIds`, `outcomePrices`, `active`, `closed`, `archived`, `acceptingOrders`, `volume24hr`, `volume`, `liquidity`, `endDate`, `startDate`, `createdAt`, `oneWeekPriceChange`, `oneMonthPriceChange`.
- Event payload includes event-level grouping fields: `id`, `slug`, `title`, `markets`, `volume24hr`, `liquidity`, `startDate`, `endDate`, `active`, `closed`, `archived`.

### Step 2 — Normalize and preserve identity

Files:

- `pmn/normalizers/polymarket.py`
- `pmn/sources/polymarket_identity.py`
- `pmn/storage/snapshots.py`

Current normalized record preserves:

- `source_market_id`
- `slug` / `market_slug`
- `event_id`
- `event_slug`
- `condition_id`
- `question_id`
- `yes_token_id`
- `no_token_id`
- `clob_token_ids`
- `source_url`
- `probability`
- `volume24h`
- `liquidity`
- market created/start/end dates
- active/closed/archived/accepting-orders flags
- cached one-week/one-month price-change fields

Production DB identity completeness after the latest cycle:

- Active markets: 2100.
- Active markets missing `event_id`: 0.
- Active markets missing `event_slug`: 0.
- Active markets missing `condition_id`: 0.
- Active markets missing `yes_token_id`: 0.
- Active markets missing `no_token_id`: 0.
- Active markets missing `url`: 0.

### Step 3 — Store current snapshot and reconcile active set

File:

- `pmn/storage/snapshots.py`

Tables:

- `markets`
- `events`
- `event_markets`
- `market_tokens`
- `market_snapshots`
- `source_health`

Current rule:

- Every successful Polymarket full pull writes/updates market rows and a fresh snapshot.
- Markets absent from a fresh successful pull are marked inactive/stale after the configured grace window.
- Reconciliation must compare canonical storage `market_id` values, not assume raw normalized records contain a literal `market_id` key.

### Step 4 — Use CLOB token IDs for Heisenberg

Files:

- `pmn/market_intel/heisenberg_ingestion.py`
- `pmn/history/heisenberg.py`
- `pmn/history/provider.py`
- `pmn/market_intel/lifecycle.py`

Rule:

- Polymarket gives the market/event identity and CLOB token IDs.
- Heisenberg provides candle/history evidence for those token IDs.
- PMN stores Heisenberg candles/window state locally and the main cycle consumes cached/background state.
- The public website should never call Heisenberg directly and should never infer movement truth from frontend code.

## Target clean workflow

1. Fetch Polymarket events/markets.
2. Normalize event/market/CLOB-token identity.
3. Store markets and snapshots.
4. Reconcile stale active markets.
5. Run incremental Heisenberg ingestion for due token/window evidence.
6. Build official-window lifecycle ledger: 1h, 8h, 24h, 7d, 30d.
7. Detect movement candidates from local snapshots + background Heisenberg state + cached Polymarket fields.
8. Apply event thinking and deterministic editorial routing.
9. Select one public display assignment per market/event where needed, preserving supporting windows as evidence.
10. Build story/public rows.
11. Publish static homepage/API/story pages.
12. Run public QA, component health, token ROI, daily report, and loop memory.
13. Render-verify homepage and story links after material changes.

## Cleanup implementation policy

For every future cleanup slice:

1. Name the subsystem and whether it is `core`, `source-image/manual-only`, `disabled`, `quarantine`, or `delete`.
2. Back up files before deleting.
3. Remove code imports first, then config/env, then tests, then stale output artifacts.
4. Run targeted tests.
5. Run the full test suite if code was deleted from package modules.
6. Run a no-Hermes/images-absent cycle only when the deletion touches the live cycle.
7. Update:
   - `docs/PMN_WORKING_LOG.md`
   - `docs/PMN_BACKEND_FLOW_AND_CONNECTIVITY.md`
   - `docs/PMN_FRONTEND_FLOW_AND_CONNECTIVITY.md` if public payload/render behavior changed.

## Immediate next cleanup candidates

Recommended order:

1. Finish generated-image removal verification with full tests and public QA.
2. Remove or quarantine social posting modules from live imports/config, while keeping any story text/card helpers only if they are actually used.
3. Remove Kalshi/Galaxy fetch branches from the normal live collector path unless owner explicitly wants multi-source expansion.
4. Split dynamic commercial/API dashboard code from the static PMN product or archive it.
5. Audit training/feedback/monitoring modules and keep only the pieces that feed current public QA/ranking/reporting.

Do not jump directly to mass deletion. The goal is a smaller correct product, not a broken clean-looking tree.
