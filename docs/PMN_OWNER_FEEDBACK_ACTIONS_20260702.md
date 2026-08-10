# PMN Owner Feedback Actions — 2026-07-02

This note captures owner feedback about the PMN data/Heisenberg/article loop and the concrete changes made from it.

## Owner direction captured

- Gamma fetch/normalization is working and should remain the base layer: full active Polymarket universe fetch is fast (~21s), with market IDs, slugs, URLs, event links, branch links, and token IDs preserved.
- Event/branch identity is critical. Article writing must understand the event context but write about the exact moving branch, not accidentally use the strongest sibling branch.
- End-date gaps were investigated. Root cause: Gamma often leaves child branch/market `endDate` null while the parent event has the real `endDate`. Example: Michigan Senate branches have null market `endDate`, but parent event `endDate=2026-11-03T00:00:00Z`. The normalizer now falls back to event-level endDate for branch markets.
- Price/volume/liquidity snapshots are good and should remain the live-number base.
- Time-window movement analysis is the core PMN feature; the system should know exactly what moved over 1h/8h/24h/7d/30d.
- Heisenberg historical data is the slowest and most important backlog component. Do not let the public article loop race ahead as if history is complete.
- Future live target: one complete PMN website loop every 1 hour, not 4 hours, but do not auto-run loops now while still hardening and avoiding token/API waste.
- Hermes AI writing should be enabled for manual/final article-writing runs, because AI belongs in the article/reasoning layer after deterministic market selection and evidence preparation.
- Old story files and stale story policy need to be deliberate. Public surfaces should not expose stale/settled/near-resolved markets; old HTML cleanup/export policy should be decided with future data-product needs in mind.
- Add per-stage timing so broken or slow stages can be identified without re-debugging the whole system.
- Clarify API versus story pages: API feeds should expose market/source data and, where a generated story page exists, also expose the story page URL. Story pages are human-readable editorial artifacts; API rows are machine/data-product surfaces.
- Supabase should be considered as a future cloud data/API layer, especially if PMN later sells data access. It should not be adopted blindly as a replacement for the local SQLite evidence engine until capacity/cost/schema implications are clear.

## Changes made now

### 1. Public cycle auto-run paused

The PMN public cycle timer was stopped and disabled so the website/article loop does not auto-run while hardening continues.

- `pmn-cycle.timer`: disabled/inactive.
- `pmn-heisenberg-ingest.timer`: left enabled/active because it is the historical-data backlog worker, not the article-token loop.

### 2. Hermes writing enabled for manual PMN runs, while systemd cycle remains token-safe

Changed `/home/ubuntu/pmn/pmn.local.json`:

- `hermes_enabled: true`
- `story_review_interval_hours: 1`

Verification showed manual PMN config now builds a Hermes CLI writer.

Important safety detail: the systemd service still has `Environment=PMN_HERMES_ENABLED=0`, and the public cycle timer is disabled, so this does not start spending Hermes tokens automatically.

### 3. Article packets now carry event + branch identity to Hermes

Changed:

- `/home/ubuntu/pmn/pmn/reporter/packet.py`
- `/home/ubuntu/pmn/pmn/reporter/hermes_engine.py`
- `/home/ubuntu/pmn/pmn/orchestrator/jobs_gen2.py`

The writer packet now includes:

- market id
- slug
- condition id
- yes/no token ids where available
- event id
- event slug/title/url where available
- branch_market_id
- branch_question

Hermes prompt now includes an explicit branch-context rule:

> Use the event for context, but write about the exact branch_question/branch_market_id. Never say the strongest branch moved if a different branch moved.

### 4. Heisenberg stale running jobs now recover automatically

Changed:

- `/home/ubuntu/pmn/pmn/market_intel/heisenberg_ingestion.py`
- `/home/ubuntu/pmn/tests/test_heisenberg_background_ingestion.py`

`run_due_jobs()` now calls `recover_stale_running_jobs()` before selecting due pending jobs. Jobs stuck in `running` for >2h are returned to `pending` with `last_error='recovered_stale_running_job'`.

A regression test was added and passes.

### 5. Heisenberg coverage report now counts active markets only

Changed:

- `/home/ubuntu/pmn/pmn/market_intel/heisenberg_ingestion.py`
- `/home/ubuntu/pmn/tests/test_heisenberg_background_ingestion.py`

Coverage stats now filter `market_window_state` rows to the current active Polymarket universe. Stale/closed/archived rows no longer inflate state-row counts or public-candidate counts.

A regression test was added and passes.

### 6. Public candidates from precomputed Heisenberg moves are active-market filtered

Changed:

- `/home/ubuntu/pmn/pmn/market_intel/heisenberg_ingestion.py`

`public_candidates()` now filters out closed/archived/inactive markets before writing precomputed live move artifacts.

### 7. Per-stage orchestrator timing added

Changed:

- `/home/ubuntu/pmn/pmn/orchestrator/runner.py`

`run_once()` now returns a `_timing` block with `total_seconds` and per-stage timing for major stages:

- init_db
- fetch
- normalize
- market_intel_lifecycle
- event_thinking
- detect
- detect_heisenberg_long
- event_thinking_apply
- features
- curate
- engine
- event_thinking_final_apply
- publish_frontend
- publish_static_api
- public_qa
- health
- component_health
- token_roi
- daily_operator_report
- loop_memory

This gives a quick breakdown of what is slow or broken in a cycle.

### 8. Story review cadence set to one hour and configurable

Changed:

- `/home/ubuntu/pmn/pmn/newsroom/lifecycle.py`
- `/home/ubuntu/pmn/pmn/orchestrator/config.py`
- `/home/ubuntu/pmn/pmn/orchestrator/jobs_gen2.py`
- `/home/ubuntu/pmn/pmn.local.json`

`next_review_at` is no longer hard-coded to 15 minutes. It now uses `PMN_STORY_REVIEW_INTERVAL_HOURS`, defaulting to 1 hour, and PMN config sets `story_review_interval_hours: 1`.

### 9. Stories API now exposes story page URLs when they exist

Changed:

- `/home/ubuntu/pmn/pmn/publish/api_static.py`

`publish_stories_api()` no longer wipes story URLs. If a story row has `story_url` / `storyUrl`, API output keeps it and marks `hasStory` true when valid.

This clarifies the API-versus-story-page point:

- API rows are data/feed rows and should always include source/market URL.
- If PMN generated a human story page, the API should also expose `storyUrl`.
- Lightweight market rows with no story should stay API-only and use direct Polymarket source URLs.

### 10. Missing branch end dates fixed with parent-event fallback

Changed:

- `/home/ubuntu/pmn/pmn/sources/polymarket_identity.py`
- `/home/ubuntu/pmn/pmn/normalizers/polymarket.py`
- `/home/ubuntu/pmn/tests/test_polymarket_identity.py`

Investigation showed the 176 missing end dates are mostly branch markets where Gamma provides `endDate` on the parent event but leaves the child market `endDate` null. Examples checked live:

- `michigan-senate-election-winner`: parent event `endDate=2026-11-03T00:00:00Z`; child branches null.
- `reya-fdv-above-one-day-after-launch`: parent event and most branches have `2027-01-01T05:00:00Z`, but at least one active branch was null.
- Some events, such as `which-continent-will-win-the-world-cup`, have null event and branch end dates; those remain genuine unknowns unless inferred from question text.

The normalizer now preserves `event_close_date` and sets branch `endDate` from the parent event when the branch lacks its own end date.

Regression test added and full suite passes.

## Verification run

Targeted tests:

```bash
python3 -m unittest tests.test_heisenberg_background_ingestion tests.test_public_current_market_filters tests.test_api_static_v2 tests.test_gen4_lifecycle_budget -v
```

Result: 38 tests passed.

Full test suite:

```bash
python3 -m unittest discover -s tests -v
```

Result: 297 tests passed.

Public QA:

```bash
python3 -m pmn.orchestrator.cli public-qa
```

Result: pass, safe_to_publish=yes, score=9.5, risks=[]; one warning remains: learning ranker was not used in latest cycle.

## Current Heisenberg status observed after changes

After the active background batch finished and the stale-running recovery was applied, live DB status was:

- done: 33,627
- pending: 7,343
- running: 0
- price_candles: 57,081
- market_window_state rows: 13,645

Recent systemd Heisenberg batches processed 300 jobs per run with 0 failures, taking roughly 13–18 minutes wall time depending on fetch mix. This confirms Heisenberg is the slowest component and should be treated separately from the article/frontend loop.

## Supabase opinion

Supabase can be valuable later, but it is not an immediate magic speed fix.

Why not replace local SQLite immediately:

- PMN already has a large local evidence store; Supabase Free currently exposes a small free database quota (pricing docs show Free database size around 500 MB/project and 5 GB egress). PMN local DB/snapshots can exceed that quickly.
- Heisenberg is slow because of external historical candle fetching/rate/API latency. Moving rows to Supabase does not remove that unless PMN first stores its own history continuously.
- Supabase adds network dependency and schema/security/API design work.

Where Supabase can make sense:

- Future paid/public data API.
- Remote read replica for frontend/API consumers.
- User/auth/payment integration later.
- Long-term structured warehouse for market snapshots, candles, window states, and story metadata.

Recommended path:

1. Keep SQLite as the fast local ingest/evidence engine on the VPS.
2. Add a compact export/sync layer later: markets, current snapshots, price_candles, market_window_state, stories, and public feed rows.
3. Test Supabase with a tiny subset first, not the full historical backlog.
4. If quota/cost is acceptable, use it as PMN's external API/data-product layer; do not put the core loop at risk before launch.

## Open follow-ups

- Investigate any remaining active markets with missing end dates after the next manual fetch/normalize; the major root cause is fixed by parent-event endDate fallback, but events with null parent endDate remain genuine unknowns unless inferred from question text.
- Decide old story HTML policy: hard delete, archive folder, or keep but remove from indexes/sitemaps/API. Future data-product logic suggests archiving metadata while keeping public surfaces clean.
- Add a dedicated cycle-duration report artifact from `_timing` after the next manual run.
- Do a controlled manual Hermes-writing cycle only when owner asks, because it will spend tokens.
- Do a 10-hour / 5,000-loop hardening test later only after the loop is token/API-budget gated and Heisenberg backlog rules are finalized.
