# PMN complete cycle / core-logic audit — 2026-07-01

Read-only audit performed by Hermes on the VPS. No product code was changed in this audit pass.

## Executive bottom line

PMN is live, source-grounded, and safe to keep online, but it is not yet a complete, fully trustworthy premium market-intelligence cycle.

What works:
- Static site is up locally and publicly.
- Root production services are in low-token mode (`PMN_HERMES_ENABLED=0`).
- Polymarket source pull and normalization are healthy: 4,200 raw records -> 2,100 active markets.
- Active-market reconciliation is currently healthy: DB active Polymarket count is 2,100 and all active markets were seen on 2026-07-01.
- Public source identity is healthy: active markets have event IDs/slugs, condition IDs, token IDs, and URLs.
- 7d and 30d long-window public candidate coverage is strong enough to publish current rows.
- Automated public QA passes: score 9.5, safe_to_publish=yes.

What is not good enough yet:
- The official 1h/8h/24h short-window evidence path is weak/inconsistent. The full-cycle coverage report says 1h=5.76%, 8h=7.05%, 24h=97.38%; the separate Heisenberg precompute artifact says 1h/8h/24h each have only 44.8% usable Heisenberg coverage and 1,416 provider-error rows.
- The current public site has no 1h, 8h, or 24h Biggest Belief Shifts, despite the DB containing fresh 1h/8h/24h signal rows. This means PMN cannot currently claim it is catching every fresh market move.
- There is a public-selector/artifact mismatch: `out/api/v1/live-moves.json` has 15 live moves, while the newer precomputed Heisenberg artifact has 29 live moves.
- Article/story inventory remains narrow: 47 visible homepage items collapse to 16 unique markets and only 11 unique story URLs; all story files exist, but many visible items are repeated market/window variants or direct market cards.
- Full unit tests are currently failing: 282 tests ran, 2 failures in the belief-shift selector/frontend contract.
- Token accounting is stale/misleading: production env is no-Hermes, but `token_roi_latest.json` still shows historical story_write calls=75 and estimated tokens=118,735.

## Runtime / services

Observed at audit time:
- `pmn-web.service`: active
- `pmn-cycle.timer`: active
- `pmn-cycle.service`: inactive after successful previous run
- `pmn-heisenberg-ingest.timer`: active
- `pmn-heisenberg-ingest.service`: activating during the audit because the scheduled 03:08 UTC run had started
- user-level `pmn-live.service`: inactive
- user-level `pmn-web.service`: inactive
- serving process: `/usr/bin/python3 -m http.server 80 --bind ::`

Effective root cycle env:
- `Environment=PYTHONUNBUFFERED=1 PMN_HERMES_ENABLED=0`

Effective Heisenberg service command:
- `/usr/bin/python3 -m pmn.orchestrator.cli heisenberg-ingest --enqueue --run-due --artifacts --limit 300`
- env also includes `PMN_HERMES_ENABLED=0`

Public IP checked through AWS checkip:
- `3.6.87.128`

HTTP checks:
- local root: HTTP 200
- local homepage JSON: HTTP 200

## Latest full PMN cycle artifact

File checked:
- `/home/ubuntu/pmn/out/jobs/latest_cycle.json`

Latest cycle time:
- `2026-07-01T00:31:10.054445Z`

Component summaries:
- fetch: healthy, fetched 4,200 raw records
- normalize: healthy, normalized 2,100 markets
- market_intel_lifecycle: healthy status but weak short-window coverage
- event_thinking: healthy, events=2,100, packets=250, publishable_packets=250, heisenberg_candidates=27
- detect: healthy, delta_signals=4,669
- detect_heisenberg_long: healthy, checked 250 markets, Heisenberg available=true
- curate: healthy, scored=110,220
- engine: healthy, market_candidates=71, routed=32, publishable=29
- publish_frontend: healthy, stories=36, writer=rule_based
- publish_static_api: healthy
- public_qa: healthy, pass/safe

Cycle-level health was still marked degraded because Hermes writer is disabled/unavailable and deterministic fallback copy was used. That is expected for low-token production, but it means public copy is not Hermes-premium copy.

## Source / active-market identity

DB checked:
- `/home/ubuntu/pmn/pmn-live.db`

Source health:
- source: polymarket
- last_success_at: `2026-07-01T00:20:01.390651Z`
- last_count: 2,100
- status: healthy

Markets table:
- total markets: 2,677
- active/open Polymarket markets: 2,100
- all active markets last seen on 2026-07-01
- stale active markets before latest day: 0

Missing identity fields among active markets:
- event_id: 0 missing
- event_slug: 0 missing
- condition_id: 0 missing
- yes_token_id: 0 missing
- no_token_id: 0 missing
- url: 0 missing

Conclusion: market identity and active-source reconciliation are currently good. The old stale-active-market denominator bug is not the main current blocker.

## Snapshot/history coverage

`market_snapshots`:
- rows: 1,288,974
- markets: 2,677
- span: `2026-06-07T06:28:09.749313Z` to `2026-07-01T00:20:01.380627Z`

Recent snapshot bins show recurring 2,100-market pulls at 4-hour cadence, with some duplicate 4,200 rows in earlier runs.

Implication:
- Local history is enough for many 24h/7d checks.
- Local history does not yet span a full 30 days from PMN snapshots alone, so 30d still depends on Heisenberg or Polymarket cached fields.

## Official-window coverage

Full-cycle coverage artifact:
- `/home/ubuntu/pmn/out/operator/window_coverage_latest.json`

Latest cycle coverage:
- 1h: eligible=2,100, checked=121, coverage=5.76%, candidates_found=0
- 8h: eligible=2,100, checked=148, coverage=7.05%, candidates_found=0
- 24h: eligible=2,100, checked=2,045, coverage=97.38%, candidates_found=29
- 7d: eligible=2,100, checked=2,089, coverage=99.48%, candidates_found=59
- 30d: eligible=2,079, checked=2,076, coverage=99.86%, candidates_found=120

Largest short-window skip reasons:
- 1h stale_precomputed_state=1,954
- 8h stale_precomputed_state=1,927
- 1h/8h provider_error=15 in the full-cycle report

Separate Heisenberg precompute artifact:
- `/home/ubuntu/pmn/out/operator/heisenberg_window_coverage_latest.json`

Heisenberg precompute coverage:
- 1h: total_eligible=2,565, checked_heisenberg=1,149, coverage=44.8%, skipped_provider_error=1,416, public_candidates=0
- 8h: total_eligible=2,565, checked_heisenberg=1,149, coverage=44.8%, skipped_provider_error=1,416, public_candidates=0
- 24h: total_eligible=2,565, checked_heisenberg=1,149, coverage=44.8%, skipped_provider_error=1,416, public_candidates=1
- 7d: total_eligible=2,565, checked_heisenberg=2,501, coverage=97.5%, skipped_provider_error=64, public_candidates=14
- 30d: total_eligible=2,230, checked_heisenberg=2,189, coverage=98.16%, skipped_provider_error=41, public_candidates=14

Important interpretation:
- PMN can make useful 7d/30d pages right now.
- PMN cannot honestly claim complete fresh 1h/8h/24h Heisenberg coverage yet.
- There is an inconsistency between the full-cycle coverage file and the Heisenberg precompute coverage file. The full cycle sees 24h as mostly covered via local history; Heisenberg precompute sees 24h as only 44.8% covered. The product needs clearer provider/coverage semantics.

## Heisenberg queue / ingestion

`market_scan_queue` status:
- done compute_variations: 8,112 rows, 7,504 due_now
- done fetch_recent_candles: 7,099 rows, 6,484 due_now
- done fetch_long_candles: 4,623 rows, 4,346 due_now
- pending compute_variations: 2,395 rows, 2,380 due_now
- pending fetch_recent_candles: 2,395 rows, 2,379 due_now
- pending fetch_long_candles: 2,385 rows, 2,379 due_now
- one stale running compute_variations row from 2026-06-30T15:45
- last_error rows: none

Last completed Heisenberg run before the audit:
- started 02:39:40 UTC
- completed 02:53:52 UTC
- enqueued=233
- processed=300
- failed=0
- by_type: compute_variations=133, fetch_recent_candles=134, fetch_long_candles=33

Audit-time note:
- A new Heisenberg run started at 03:08:58 UTC and was still activating during final status checks.

Interpretation:
- The durable timer exists and is working.
- The backlog is large but draining in bounded 300-job batches.
- Because many jobs remain due/pending, the short-window layer is still not fully caught up.

## Market window state / candidate tiers

`market_window_state` current candidate tiers:
- 1h: eligible=2,565, checked_no_skip=1,149, delta20=0, public_candidate=0
- 8h: eligible=2,565, checked_no_skip=1,149, delta20=1, public_candidate=0
- 24h: eligible=2,565, checked_no_skip=1,149, delta20=3, public_candidate=1
- 7d: eligible=2,565, checked_no_skip=2,501, delta20=53, public_candidate=14
- 30d: eligible=2,230, checked_no_skip=2,189, delta20=124, public_candidate=14

Interpretation:
- Long-window candidates exist and are being found.
- Short-window checked coverage is not complete enough to prove absence of moves.
- The public product currently reflects long-window stories far more than fresh short-window intelligence.

## Public artifacts and website surfaces

Homepage JSON:
- `/home/ubuntu/pmn/out/frontend/v2/home.json`
- generatedAt: `2026-07-01T00:30:18.415537Z`

Homepage counts:
- breaking: 9
- trending: 1
- signals: 13
- assetPredictions: 10
- firstReadings: 0
- windowSections:
  - 1h: 0
  - 8h: 0
  - 24h: 0
  - 7d: 2
  - 30d: 11

Static API counts:
- `live-moves.json`: 15 liveMoves
- `signals.json`: 15 signals
- `intel-feed.json`: 855 signals
- `stories.json`: 16 stories

Precomputed Heisenberg artifacts:
- `precomputed-live-moves.json`: 29 liveMoves
- `precomputed-home.json`: 29 liveMoves-style rows

Public artifact mismatch:
- Main public API exposes 15 live moves.
- Precomputed Heisenberg artifact exposes 29 live moves.
- This is a cycle-integration problem: the Heisenberg incremental output is not automatically reflected in the main public homepage/API until the next full cycle/publish path consumes it correctly.

## Public item/story contract

Visible homepage inventory from JSON:
- visible items counted across lead/breaking/trending/signals/assets/windowSections: 47
- unique markets: 16
- unique story URLs: 11
- missing sourceUrl: 0
- missing story files: 0
- visible items without storyUrl: 10, all from Asset Odds/direct market rows

Duplicate/repeated visible markets:
- Phil Weiser Colorado governor primary: 5 appearances
- Hyperliquid $100: 5 appearances
- Michael Bennet Colorado governor primary: 5 appearances
- BTC $55K downside: 4 appearances
- ETH $1,500 downside: 4 appearances
- BTC $100K: 4 appearances

Interpretation:
- Source-link grounding is currently strong.
- Story file publishing is not broken.
- But the public surface is repetitive: too many visible rows are the same market/event appearing across sections/windows.
- PMN still needs a clearer distinction between “article pages” and “direct market signal cards.”

## Rendered homepage audit

Browser-verified local homepage:
- URL: `http://127.0.0.1/`
- title: `PMN | Probability news before the headline`
- console messages: 0
- JS errors: 0
- visible article cards: 14
- visible links: 60

Visible product observations:
- The page renders cleanly and is readable.
- The top story is a Bitcoin 30d downside-market move with a large generated-style hero image.
- Asset Odds is populated and compact enough to read.
- Biggest Belief Shifts visibly shows `NO MOVE` for 1h, 8h, and 24h, with 7d and 30d as the only populated windows.
- Ticker duplicates rows as part of the loop; visually this is expected for a marquee but still reads repetitive.
- The page looks mechanically polished, but the editorial mix is overly long-window/crypto/politics dominated and lacks fresh 1h/8h/24h intelligence.

Rendered story-page audit:
- Tested top story page for the BTC $55K 30d market.
- Story page loaded locally with no console errors.
- Open on Polymarket button exists.
- The story copy is grounded, but it is deterministic/template-like: “The source contract is the evidence base...” and “PMN is not treating the Polymarket price as a forecast carved in stone...”
- This is publishable fallback copy, not premium Hermes editorial prose.

Template phrase checks across story HTML found zero occurrences of known-bad phrases:
- `The useful outside context comes from`: 0
- `Recent coverage from`: 0
- `No article context available`: 0
- `Attached to the memo`: 0
- `reprices on prediction markets`: 0
- `draws fresh prediction-market interest`: 0

## Tests / regression status

Command run:
- `python3 -m unittest discover -s tests -v`

Result:
- 282 tests ran
- 280 passed
- 2 failed

Failures:
1. `test_selector_frontend_and_live_moves_api_use_assigned_rows`
   - expected one public window row
   - got zero
2. `test_homepage_and_api_dedupe_repeated_market_window_rows`
   - expected one visible homepage/API row
   - got zero

Root cause observed during reproduction:
- `select_belief_shift_candidates()` returns the expected row for the test fixture.
- `build_frontend_v2()` then filters it out and returns no lead/breaking/windowSections rows.
- The test fixture question is “Will Lebanon recognize Israel by June 30?” and the market filter infers a June 30 deadline using the real current date. Since the real date is July 1, the frontend treats the row as past-deadline even though the test passes `now=LATEST` as June 28.

Interpretation:
- This is not a live production crash, but it is a real regression in deterministic testability/public-surface contracts.
- Date/deadline filtering needs injected `today`/`now` semantics or fixture dates that do not become stale.
- Until tests are green again, PMN should not be considered fully healthy from an engineering standpoint.

## Token / Hermes / learning reality

Production env:
- Root cycle service: `PMN_HERMES_ENABLED=0`
- Heisenberg service: `PMN_HERMES_ENABLED=0`
- user-level PMN services: inactive

Latest cycle writer mode:
- `writer=rule_based`

Token ROI artifact:
- `/home/ubuntu/pmn/out/operator/token_roi_latest.json`
- calls: 75
- estimated tokens: 118,735
- stage: story_write

Interpretation:
- Current production cycle is low-token/no-Hermes.
- Token ROI artifact still contains historical AI-decision rows and can mislead the owner into thinking the latest no-Hermes cycle spent tokens.
- Learning/token ROI instrumentation is still not clean enough: it records old spend but does not clearly separate latest-cycle spend from historical ledger spend.

## Core-logic audit against owner goal

Owner goal: PMN should become premium prediction-market intelligence, not just a static market-data dashboard.

Passes:
- PMN fetches real Polymarket data.
- PMN stores real snapshots and market identity.
- PMN computes movement windows and coverage artifacts.
- PMN publishes a working static site/API.
- PMN links to correct Polymarket source URLs.
- PMN has story pages and public QA.
- PMN now has a durable Heisenberg timer rather than a fragile shell-only backfill.

Partial / weak:
- Short-window market-intel truth is incomplete. Empty 1h/8h/24h public boards are not proof that no fresh moves exist.
- The pipeline has parallel public artifacts: full-cycle `home.json/live-moves.json` versus Heisenberg `precomputed-*` artifacts. The product needs one canonical public handoff.
- Story pages are safe but fallback-templated; they explain the contract, not always the broader event-level why.
- Public inventory is narrow/repetitive relative to the amount of detected signal data.
- Public QA passes while still allowing owner-relevant warnings: homepage/signal rows below activity floor.
- Tests currently fail, so the codebase has a live regression in the selector/frontend contract.
- Learning/ranker/token ROI is present as artifacts but not yet a trustworthy production learning loop.

Failing or missing cycle pieces:
1. Fresh official-window completeness for 1h and 8h.
2. Clear provider semantics between local lifecycle coverage and Heisenberg precompute coverage.
3. Canonical promotion from incremental Heisenberg artifacts into the main public homepage/API.
4. Public inventory breadth and duplicate suppression by event/market across homepage sections.
5. Deterministic test stability around date/deadline filters.
6. Latest-cycle token accounting clarity.
7. Premium editorial layer while staying low-token; current fallback copy is safe but not top-tier.

## Prioritized next tasks

P0 — make engineering green again
- Fix the two failing belief-shift tests by making deadline/current-market filtering deterministic under test (`today`/`now` injection) or updating stale fixtures.
- Rerun full unit suite until 282/282 passes again.

P1 — repair official short-window truth
- Investigate why 1h/8h have large provider_error/stale_precomputed_state counts.
- Reconcile `window_coverage_latest.json` and `heisenberg_window_coverage_latest.json` into one honest coverage story.
- Do not let the public UI imply “no 1h/8h moves” unless checked coverage is high enough to support that claim.

P2 — unify public selector/artifacts
- Decide whether main `home.json/live-moves.json` should consume the latest Heisenberg precomputed candidates immediately or only at full-cycle publish.
- Remove or label mismatch between `live-moves.json` count 15 and `precomputed-live-moves.json` count 29.
- Keep one canonical selector for homepage windowSections, live-moves API, signals API, and precomputed artifacts.

P3 — broaden public inventory without lowering standards
- Break current counts into tiers: checked rows -> delta rows -> activity-qualified -> public selector -> story eligible -> story persisted -> homepage visible.
- Reduce repeated event/market appearances across lead/breaking/signals/window boards/asset rail.
- Decide product contract: every visible move gets a story page, or direct market cards are clearly labeled as signal cards.

P4 — improve story/editorial quality
- Current story copy is safe and grounded but deterministic.
- Add a low-token premium rewrite path only for the few public lead/story pages, or improve deterministic copy to be less templated.
- Keep image generation off unless explicitly re-enabled.

P5 — clean latest-cycle accounting
- Split token ROI into latest-cycle spend versus historical cumulative spend.
- Publicly report `writer_mode=rule_based` and latest-cycle model calls=0 when production is no-Hermes.

## Files checked / evidence

Primary artifacts:
- `/home/ubuntu/pmn/out/jobs/latest_cycle.json`
- `/home/ubuntu/pmn/out/operator/public_qa_latest.json`
- `/home/ubuntu/pmn/out/operator/window_coverage_latest.json`
- `/home/ubuntu/pmn/out/operator/heisenberg_window_coverage_latest.json`
- `/home/ubuntu/pmn/out/operator/token_roi_latest.json`
- `/home/ubuntu/pmn/out/frontend/v2/home.json`
- `/home/ubuntu/pmn/out/api/v1/live-moves.json`
- `/home/ubuntu/pmn/out/api/v1/precomputed-live-moves.json`
- `/home/ubuntu/pmn/out/api/v1/signals.json`
- `/home/ubuntu/pmn/out/api/v1/intel-feed.json`
- `/home/ubuntu/pmn/out/api/v1/stories.json`
- `/home/ubuntu/pmn/pmn-live.db`

Code/test files inspected:
- `/home/ubuntu/pmn/pmn/editorial/belief_shifts.py`
- `/home/ubuntu/pmn/pmn/publish/frontend.py`
- `/home/ubuntu/pmn/pmn/publish/api_static.py`
- `/home/ubuntu/pmn/pmn/publish/market_filters.py`
- `/home/ubuntu/pmn/tests/test_belief_shift_assignment.py`
- `/home/ubuntu/pmn/tests/test_belief_shifts_selector.py`

Commands/actions performed:
- systemd status/timer/env checks
- local/public HTTP checks
- SQLite read-only counts and coverage queries
- public JSON artifact inspection
- rendered local homepage browser inspection
- rendered top story page browser inspection
- full unittest run

No code was changed during this audit.
