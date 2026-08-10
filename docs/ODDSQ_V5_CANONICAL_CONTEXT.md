# OddsQ V5 Canonical Context

Updated: 2026-07-16 IST
Controlling mandate: `ODDSQ V5 MASTER AUTONOMOUS BACKEND RESEARCH, INTELLIGENCE, CURATION, AUTOMATION, VALIDATION, AND PRODUCTION MANDATE`.

## Mission

OddsQ is an event-level prediction-market intelligence newsroom. It turns official Polymarket and Kalshi data into fewer, stronger, evidence-backed stories. It is not a raw market inventory, a mover feed, a betting-advice product, or an automated content farm.

Priority order: data truth, event understanding, curation quality, public usefulness, autonomous reliability, performance, economy, frontend polish, extensibility.

## Preserved product

- Brand: OddsQ; canonical domain: `oddsq.com`.
- Existing premium shell and primary surfaces: Top Story, Certain News, New Markets, Live Moves, Asset Odds, Live Sports, 1H, 6H, 24H, 7D, 30D, Browse/View All.
- Existing public contracts remain backward-compatible while V5 is built behind them.
- Old 8H behavior is retired; `/8h` must redirect to `/6h`.
- Per-story article pages and a `stories.json` API surface are no longer published; the homepage/API card links directly to the source venue.

## Source-of-truth rules

- Official venue APIs own market identity, status, prices, movement, volume, liquidity, rules, timestamps, and URLs.
- Python owns calculations, lifecycle, thresholds, evidence, duplicate detection, and validation.
- AI owns selection, event angle, natural writing, and editorial review. It never invents or recalculates facts.
- Polymarket uses complete keyset traversal, native 1H/24H/7D/30D fields, and official CLOB token history for 6H.
- Kalshi must preserve series/event/market hierarchy, fixed-point pricing, status, rules, close/settlement times, and cursor pagination.
- Heisenberg is optional historical rollback/enrichment only and remains disabled from the core production path.

## Publication unit

The primary public unit is one coherent real-world event story. Exact equivalents across venues become one cross-venue object. Related propositions remain distinguished. Siblings provide context but cannot be described as moving without their own evidence. No public slot is filled merely to avoid an empty state.

## Editorial floor

- Public generation uses GPT-5.4-class or stronger; difficult mapping, Top Story adjudication, and final high-stakes review use the strongest available GPT-5.6-class model.
- Numerical and factual accuracy: 10/10.
- Public story threshold: 8.5/10; Top Story normally 9/10.
- Weak, duplicated, stale, settled, expired, malformed, generic, or unsupported work is rejected.
- Model failure preserves the previous approved edition; deterministic filler is not a successful production edition.

## Current verified state

- Live VPS source at `/home/ubuntu/pmn`; protected pre-V5 backup at `/home/ubuntu/pmn/backups/v5_pre_20260714T204500Z`.
- Production and Telegram timers remain disabled while launch blockers are repaired; no production process or lock is active.
- The live database remains protected. Timestamp-guarded hot state, selective archive history, indexed exact-event context, and bounded candidate feature work are deployed.
- Atomic candidate/release publication preserves the immutable bootstrap edition `bootstrap_pre_atomic_20260716T052839Z`; the public pointer and homepage hash remain unchanged.
- Per-story article pages and the `stories.json` API surface have been removed; the frontend links directly to source venue URLs, and public QA no longer checks story routes or story HTML.
- Telegram reads only the exact approved atomic edition and has bounded retry, safe errors, terminal replay, and evidence-backed copy/link QA; live sending remains disabled.
- Ten versioned section prompt contracts and an independent 17-dimension editorial judge are deployed. One bounded rewrite is allowed; unjudged, rejected, unversioned, post-context-invalid, or deterministic copy is omitted before every public surface.
- Rejected candidate `isolated_20260716T130526Z` retained the bootstrap after two judge batches timed out. The judge now has a separate 600-second timeout while the writer remains at 300 seconds; public telemetry requires zero deterministic stories and at least one independently accepted provider story.
- Rejected candidate `isolated_20260716T141257Z` retained the bootstrap after eight accepted stories were contaminated by the obsolete post-judge deterministic variant selector and then correctly omitted. That selector is removed from the accepted production path; accepted core copy and provenance are immutable, while deterministic downstream work attaches only source truth and additive article sections.
- Rejected candidate `isolated_20260716T151311Z` retained the bootstrap after 10 independently accepted stories failed the legacy boilerplate-only caveat validator before persistence. The validator now recognizes substantive event-specific uncertainty only for independently accepted stories; vague or unjudged caveats still fail.
- The paid writing funnel now preserves raw market/window evidence but collapses it to one representative per exact event, compacts repeated-window evidence, limits each window to three topic-diverse intelligible candidates, reserves `<=10%`/`>=90%` consensus tails for Certain News, and rejects ambiguous outcome labels.
- The official Kalshi cursor collector and fixed-point normalizer are accepted in fail-closed shadow mode. A complete live scan traversed 65,379 markets and 7,357 events with zero API errors, retries, rate limits, or duplicates. Every record remains public-ineligible until dollar-liquidity, production-memory, and cross-venue mapping gates pass.
- A separate additive canonical real-world event/proposition graph is deployed. Six explicit relationship classes, complete-rules identity, direct-comparison gates, arbitrage gates, versioned prompt v2, provenance, and audit persistence pass tests; no automatic provider mapping or public activation has occurred.
- A bounded cross-venue candidate stage is deployed in shadow mode. It activity-ranks within each venue, caps each source pool at 8,000 records, emits at most 200 review candidates, fetches exact provider rules only for a bounded shortlist, and cannot self-approve or become public. Its complete live audit traversed 57,774 Polymarket and 66,512 Kalshi markets, finished mapping in 11.767 seconds, accepted no unreviewed equivalence, and performed zero database/public/Telegram writes.
- Complete validation: local 618 passed, 1 skipped, 27 subtests; VPS 618 passed, 1 skipped, 27 subtests.
- Public output remains the preserved V23 release at `out/current -> releases/20260718T123208Z` and does not yet qualify for a new Green promotion after the article-page removal.
- Hermes Kimi bridge provider is active for production; the previous GPT-5.6 Luna provider is no longer required.

## Current next action

1. Confirm whether the removal of per-story article pages is the intended product direction, given it reverses the 2026-07-16 article-page contract.
2. If confirmed, run a fresh provider-backed candidate and prove independently accepted copy survives unchanged through the homepage and API surfaces without any `stories/` artifacts.
3. Audit the rendered homepage and API at desktop and mobile widths; preserve the current release on any failure.
4. Re-verify the Telegram contract, which previously relied on canonical OddsQ story URLs for the approved-edition link gate.
5. Promote atomically only after all gates pass, then verify hourly/reboot/endurance behavior before enabling timers.

Update this file after every accepted milestone and before any context/session handoff.

## 2026-07-16 V17/V18 correction

- V17 confirmed that a minimal provider readiness response is not evidence that a full editorial batch has usable quota. The real `openai-codex/gpt-5.6-luna` batch returned HTTP 429, so candidate `isolated_20260716T180406Z` failed closed and preserved the immutable bootstrap release.
- V18 removes the legacy six-hour candidate cap. Official Polymarket CLOB history must evaluate the full lifecycle/volume/liquidity prefilter by default. Explicit diagnostic caps must be visible in telemetry and cannot masquerade as missing history.
- The read-only V18 audit evaluated all 1,345 eligible 6H markets successfully, produced 97 valid moves, and made zero Heisenberg requests. This is the active proof for six-hour coverage until a provider-backed candidate runs again.
- The current operational state is intentionally paused: no production timer, no Telegram dispatcher, no social publisher, and no fallback-only promotion. A fresh provider-backed candidate remains the next public launch gate.
## Validated candidate checkpoint: 2026-07-16.16

- Candidate `isolated_20260716T155936Z` is the first complete provider-backed V5 candidate to pass artifact QA: eight independently accepted stories, zero public deterministic stories, eight exact article pages, public QA 10.0, and zero Heisenberg requests. It is not yet public. Telegram is a two-line distribution surface for the exact approved story: line one preserves the website headline, line two carries deterministic evidence and ends `on Polymarket`; URLs, branding, hashtags, and extra lines are forbidden. Rendered browser QA and atomic promotion remain required.

## 2026-07-21 monitored five-cycle stress test

- GPT-5.6 Luna readiness probe returned `READY`; the effective cycle writer and independent judge were set to `openai-codex/gpt-5.6-luna`, with fallback disabled. Heisenberg, X, and LinkedIn remained disabled.
- Five sequential canonical `scripts/production_cycle.py` runs completed from fresh Polymarket collection. All five failed closed at public payload QA because unsupported/thin Certain News/Ticker rows were present in the candidate; no candidate was promoted and `out/current` remained `releases/20260718T123208Z`.
- The recurring blocker was `Anthropic to be acquired before 2027` (Thin support); cycles 1–2 also reported `Avigdor Lieberman to be the next Prime Minister of Israel` (Pricing skepticism). Filters were not weakened.
- Telegram delivery was not attempted because no cycle reached publication; dispatcher evidence remained `sent=0`, `failed=0`, `no due queued posts`. The production timer remains disabled.
- Full details are in `docs/ODDSQ_STRESS_TEST_HANDOFF_20260721.md`. Do not enable hourly production until special-surface QA and the retained-release public-surface contract are independently repaired and verified.
