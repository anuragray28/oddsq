# OddsQ V5 Execution Ledger

This is a live operational record. Update it after every accepted/rejected implementation cycle.

## Goal recheck

OddsQ must become an event-level prediction-market intelligence newsroom whose public numbers are deterministic, whose writing is worth reading, whose frontend remains recognizable, and whose normal VPS operation does not require founder correction.

## 2026-07-15: Phase-zero audit

### Evidence

- No production cycle/lock was active.
- `pmn-cycle.service` last result: timeout after two hours.
- Hourly timer: disabled/inactive.
- Public output: stale since 2026-07-14 06:17 UTC.
- Live database: 4.0 GB, 77,452 markets, 1,718,401 snapshots, no current-state table.
- Baseline suite: 454 passed, 27 subtests passed, one dependency warning.
- Public browser audit: 41 rendered article elements, no console errors, but mechanical/malformed/repeated content and empty 6h placeholders.
- Pre-V5 backup: `/home/ubuntu/pmn/backups/v5_pre_20260714T204500Z`.
- Git rollback ref: `backup/v5-pre-20260714T204500Z`.

### Research decisions

- Polymarket keyset endpoints remain the correct full-discovery path.
- Polymarket CLOB history parameter `market` means outcome token ID.
- Kalshi official markets use cursor pagination and current fixed-point dollar/count fields.
- Tremor is MIT licensed and demonstrates tiered sync/materialized scoring, but its collector code uses an obsolete offset path and must not be copied.

### Component status

| Component | Status | Evidence / next action |
| --- | --- | --- |
| Safety backup | Green | Readable DB copy, source/public/service snapshot, Git ref |
| Polymarket keyset collection | Green | Existing tests and live coverage telemetry |
| Current-state performance | Red | Table absent; archive scans caused timeout |
| Editorial quality | Red | Reader audit found mechanical/malformed copy |
| Event-level dedupe | Red | Same event occupies multiple public cards |
| Public QA | Red | Assigned 9.5 to visibly weak output |
| Atomic publication | Red | Candidate writes precede QA |
| Kalshi | Red | Truncated collector and TLS verification disabled |
| Telegram | Yellow | Existing integration, live path disabled/unverified |
| Visual shell | Yellow | Established design; stale/empty content states weaken it |
| Hourly autonomy | Red | Timer disabled after timeout |

### Accepted change

Phase-zero documents and backup only. No runtime code or public edition changed.

### Next action

Merge the current-state repair into the authoritative live source, correct its known reporter-packet regression, add migration/performance tests, and run the complete suite before any VPS deployment.

## Current production state

- Commit: `a92b71a` plus preserved dirty repairs.
- Active PMN services: none.
- Active timer: none.
- Latest successful public payload generation: 2026-07-14 06:17 UTC.
- Latest production cycle: failed, `editorial_deterministic_copy_present`; a later cycle timed out at systemd level.
- Data freshness: stale.
- Known warnings: current-state table missing, editorial QA invalid, Kalshi not production-ready.
- Rollback: `/home/ubuntu/pmn/backups/v5_pre_20260714T204500Z`.
- Next maintenance action: Milestone 1 current-state migration and shadow-cycle validation.

## 2026-07-16: Rewritten V5 mandate reconciliation and hot-state repair

### Preserved work

- The rewritten mandate was treated as the controlling contract without discarding the completed audit, backup, research, or repairs.
- Added canonical context, target architecture, test matrix, production runbook, interim scorecard, and compact Hermes context/runbook/config.
- Corrected the public requirement from "Unpriced" to neutral New Markets/Newly Listed language.

### Accepted implementation

- Added one-row `market_current_state` with event/current-state indexes.
- Added timestamp-guarded current-state upserts.
- Every market receives current state; only markets above the configured activity floor retain full per-cycle SQLite history.
- Replaced active archive-wide current-state scans in normalization, lifecycle, signal detection, frontend browse, reporter packet, article context, and feature reads.
- Replaced per-candidate full-universe cluster scans with indexed exact-event context and official native movement fields.
- Disabled redundant all-market feature materialization; bounded candidate ranking remains available.
- Added current-state regression coverage, including stale-retry protection and no-history writes.

### Verification

- Reporter/windows/public-surface focused suite: 43 passed.
- Storage/lifecycle/features focused suite: 15 passed.
- Complete active suite: 453 passed, 2 skipped, 27 subtests passed in 27.62 seconds.

### Hermes checkpoint

- Local V5 Hermes brain created at `docs/HERMES_ODDSQ_CONTEXT.md` and `config/hermes/oddsq_context.yaml`.
- V5 documents and built-in memory were synchronized to the VPS and hash-verified.
- The minimal Hermes memory-readiness request reached the configured provider but was rejected because its Codex OAuth token had been invalidated. Durable memory is current; live model readiness remains blocked on reauthentication.

### Accepted publication-safety implementation

- Added isolated output roots under `out/candidates/<cycle_id>`.
- Added structural and JSON validation plus a content-hash manifest.
- Added immutable `out/releases/<cycle_id>` editions.
- Added one atomic `out/current` symlink as the public edition transaction.
- Added pre-migration bootstrap capture, retained-release rollback, and bounded release retention.
- Routed frontend, API, data, story, share-card, and job writers into the candidate tree.
- Changed frontend/API reads to prefer the atomic current edition while retaining legacy fallbacks during migration.
- Added `scripts/manage_releases.py` for status, bootstrap, and rollback.

### Publication-safety verification

- Focused release/production/frontend/article suite: 28 passed, 3 skipped in 1.98 seconds.
- Complete active suite after publication changes: 457 passed, 5 skipped, 27 subtests passed in 21.77 seconds.
- Two legacy API-output override regressions found by the first full run were repaired without weakening candidate isolation; their focused tests pass.
- Three symlink tests are intentionally Linux-only and must pass on the VPS before deployment is accepted.
- No production files, database, timer, or public edition were changed during this local milestone.

### Next action

Run the complete active suite, execute Linux release tests, then deploy the verified hot-state and atomic-release code to the VPS behind a fresh backup. Bootstrap the current release before switching nginx, and keep the timer disabled until a controlled candidate passes.

## 2026-07-16: VPS hot-state and atomic-release deployment

### Safety evidence

- Timer remained disabled/inactive and no cycle lock or PMN process was active.
- Fresh source/public/test archive: `backups/v5_pre_atomic_20260716T052839Z/source_public_tests.tgz`.
- Fresh database copy: `backups/v5_pre_atomic_20260716T052839Z/pmn-live.db`.
- Source and backup database sizes both equal 3,990,147,072 bytes.
- Read-only backup smoke audit passed with 37 tables and matching core counts: 77,452 markets, 1,718,401 snapshots, 400,174 signals, 577 stories.
- A full `quick_check` exceeded the five-minute operator wrapper; this was recorded rather than falsely reported as complete.

### Deployment and verification

- Reviewed V5 runtime files and matching tests were deployed; database, secrets, uploads, and live output were excluded from the deployment archive.
- Deployment archive SHA-256 was verified before extraction.
- Linux active suite: 462 passed, 1 dependency warning, 27 subtests passed in 22.47 seconds.
- Additive storage migration created `market_current_state` and required indexes; no historical table or row was deleted.
- Initial current-state row count is zero by design and will populate during the first full normalization cycle.
- Existing public files were captured as immutable release `bootstrap_pre_atomic_20260716T052839Z`.
- `out/current` atomically points to that bootstrap release.
- Nginx API alias now reads `out/current/api/v1`; configuration test passed and nginx reloaded cleanly.
- Legacy and current homepage hashes are identical; `/`, `/out/current/frontend/v2/home.json`, and `/api/v1/live-moves.json` all return HTTP 200.

### Current gate

- Public content is intentionally unchanged and still stale; no V5 candidate has been promoted.
- Production timer remains disabled.
- The configured production writer is Codex GPT-5.6 Luna, but Hermes Codex OAuth is invalidated. A real editorial candidate is blocked until reauthentication succeeds.

### Next action

Verify the merged service environment without exposing secrets, restore Hermes model readiness, then run one controlled full candidate cycle. Do not enable the timer before candidate QA, rendered-page audit, Telegram edition identity, and failure-path checks pass.

## 2026-07-16: Provider-attempt hardening and Telegram preflight audit

### Accepted implementation

- Replaced the effective production service and editorial drop-in with the reviewed fallback-disabled versions while keeping `pmn-cycle.timer` disabled.
- Added code-level provider/model identity deduplication so configuration drift cannot invoke the same Hermes provider twice.
- Added regression coverage proving identical primary/fallback identities make one client while distinct providers retain the cascade.

### Verification

- Effective systemd environment uses `PMN_HERMES_FALLBACK_ENABLED=0`.
- No production process or cycle lock was active during installation.
- Local complete suite: 459 passed, 5 skipped, 27 subtests passed.
- VPS complete suite: 464 passed, 1 existing dependency warning, 27 subtests passed in 18.48 seconds.
- Public release remains `bootstrap_pre_atomic_20260716T052839Z`; no public content changed.

### Telegram audit findings

- Dispatcher is disabled and no live message was sent during this audit.
- Credentials are present by variable name, but delivery permission/connectivity remains unverified.
- The dispatcher unit still references the legacy `out/frontend/v2/home.json` rather than the atomic `out/current` edition.
- Failed sends become terminal immediately; bounded retry, rate-limit delay, and manual replay are incomplete.
- Raw request exceptions can include the token-bearing Telegram request URL and must be sanitized before persistence.
- Current copy omits the OddsQ link and useful context required by the controlling V5 Telegram contract.

### Next action

Repair Telegram edition identity, secret-safe errors, bounded retry, manual replay, and V5 copy validation. Keep both production and Telegram timers disabled until dry-run evidence and a real approved candidate exist.

## 2026-07-16: Telegram delivery hardening accepted

### Accepted implementation

- Changed the dispatcher to read the atomic approved edition at `out/current/frontend/v2/home.json`.
- Added secret-safe Telegram transport errors, `429 retry_after` handling, bounded retries, exponential delay, a terminal failure state, and explicit manual replay.
- Added additive delivery-attempt fields and an index to `social_posts`; no existing queue row or status was changed.
- Added an approved-edition identity gate and rejected missing or non-OddsQ story URLs.
- Replaced headline-only copy with a bounded, evidence-derived Telegram package containing the approved headline, venue, probability/movement/window context, volume/liquidity context when supported, and canonical OddsQ story URL.
- Added numeric support checks so percentages not present in the approved evidence cannot pass social QA.
- Kept website publication and Telegram delivery failure states separate: a downstream Telegram failure is recorded but cannot corrupt or roll back a valid atomic website release.

### Verification

- Local focused Telegram suite: 47 passed.
- Local social suite: 78 passed.
- Local complete suite: 464 passed, 5 skipped, 27 subtests passed.
- VPS focused Telegram suite: 47 passed, 1 existing dependency warning.
- VPS complete suite: 469 passed, 1 existing dependency warning, 27 subtests passed in 18.36 seconds.
- Dispatcher unit is installed under user `ubuntu`, uses the atomic current-edition path, allows five attempts, and uses a 300-second retry base.
- Additive live migration succeeded; all 413 existing rows and their prior Telegram states remain intact.
- Read-only Bot API preflight succeeded: `@oddsQReaderBot` authenticates, is an administrator in the configured channel, and can post messages.
- No Telegram message was sent during preflight. The dispatcher timer remains disabled/inactive.

### Remaining gate

The current preserved bootstrap edition has no canonical story URLs on its public cards, so it is intentionally ineligible for V5 Telegram delivery. Do not enable the dispatcher until a fresh A-grade candidate creates and validates real OddsQ article pages, passes atomic promotion, and succeeds in an operator-approved exact-edition preview.

## 2026-07-16: Canonical article-page contract restored

### Root cause

- A superseded owner-era rule still forced every frontend and API `storyUrl` to `null`.
- Gen2 explicitly pruned all generated story HTML even though editorial records retained `story_url` in SQLite.
- Frontend and public-QA contracts incorrectly classified article routes as obsolete.
- The V5 Telegram link gate correctly exposed the contradiction because an approved OddsQ URL could not exist.

### Accepted implementation

- Explicit AI editorial story records now preserve `story_url`, `storyUrlOk`, and `hasStory` through hydration, API serialization, and frontend rendering.
- Raw market, asset, Certain News, New Market, and supplemental rows do not receive fabricated article routes.
- Gen2 publishes and prunes only the current public editorial story inventory; it no longer creates deterministic fallback pages for raw movement rows.
- A story URL/slug mismatch fails visibly rather than generating a page at the wrong path.
- Top Story and movement-card surfaces now require valid OddsQ article routes, and final frontend/public QA verifies the corresponding files.
- Homepage headlines open their OddsQ article while the dark-blue Polymarket button remains a separate source action.
- Generated article-page branding was updated from legacy PMI/Prediction Market Intel copy to OddsQ.

### Verification

- Focused local article/frontend/public-QA/social suite: 92 passed.
- Focused route and contract regression suite after strict inventory cleanup: 57 passed.
- Local complete suite: 468 passed, 5 skipped, 27 subtests passed in 22.91 seconds.
- VPS focused article/frontend/public-QA/social suite: 94 passed.
- VPS complete suite: 473 passed, 1 existing dependency warning, 27 subtests passed in 18.17 seconds.
- Source backup: `/home/ubuntu/pmn/backups/article_contract_pre_20260716/source.tgz`.
- Public data release and homepage hash remain unchanged; both timers remain disabled/inactive and no cycle lock exists.

### Remaining gate

The preserved bootstrap release predates this contract and correctly remains source-only. A fresh provider-backed candidate must generate substantive article pages, pass rendered-page QA, and expose canonical OddsQ links before either publication or Telegram delivery can be accepted.

## 2026-07-16: Versioned editorial control plane accepted

### Root cause

- The active writer used one broad batch prompt for every story and did not store a section prompt version with public copy.
- Deterministic quality checks existed, but no independent editorial call challenged otherwise valid model output.
- Provider-authored drafts entered editorial cache before independent review, allowing weak copy to become reusable memory.
- The production launch gate verified provider provenance but did not require adjudication coverage.

### Accepted implementation

- Added a file-backed V5 prompt registry for Top Story, window stories, Certain News, New Markets, Live Moves, Asset Odds, Live Sports, cross-venue stories, article updates, and the editorial judge.
- Every active prompt contract declares purpose, reader, eligibility, exclusions, schemas, limits, tone, freshness, lifespan, validation, minimum model class, quality threshold, and immutable version.
- Writer batches are now separated by section contract; one provider request cannot mix different editorial jobs.
- Provider stories retain `editorial_section`, `editorial_prompt_version`, and the applicable quality threshold through story persistence and prediction logs.
- Added an independent judge call with all 17 V5 score dimensions. Factual and numerical accuracy must both score 10/10; normal stories require 8.5/10 and Top Story requires 9/10.
- The judge can accept, request one bounded rewrite, or reject. A rewrite receives the original draft and exact critique, then must pass deterministic validation and a final independent adjudication.
- Judge failure, missing scores, unsupported claims, incomplete coverage, or a second failure rejects the provider draft. Deterministic raw copy remains diagnostic only and makes the edition ineligible for promotion.
- Editorial cache now stores only post-adjudication copy and invalidates entries when either the section prompt or judge prompt version changes.
- The production launch gate now rejects unjudged, unversioned, incompletely judged, or judge-rejected editorial coverage.

### Verification and safety

- Local focused editorial/production suite: 56 passed.
- Local complete suite: 476 passed, 5 skipped, 27 subtests passed in 26.89 seconds.
- VPS focused editorial/production suite: 56 passed with the existing Requests dependency warning.
- VPS complete suite: 481 passed, 1 existing dependency warning, 27 subtests passed in 21.03 seconds.
- Source backup: `/home/ubuntu/pmn/backups/editorial_control_pre_20260716/source.tgz`.
- Deployment archive SHA-256: `6d3392fae31b27a4a35256b5f63cf090f9958707f20966834819bccb870ed6fc`.
- Effective inactive service environment now requires the GPT-5.6 Luna editorial judge. Both timers remain disabled/inactive, no PMN process or lock exists, and the public pointer/hash are unchanged.

### Remaining gate

Hermes Codex OAuth remains invalidated, so no honest live model adjudication or provider-backed candidate can run yet. Restore model authentication, then run one isolated candidate through drafting, deterministic validation, independent judging, rendered article QA, exact-edition Telegram preview, and atomic promotion before enabling either timer.

## 2026-07-16: Official Kalshi provider accepted in fail-closed shadow mode

### Defects found

- The previous collector did not prove cursor completeness, disabled normal TLS verification, and could confuse an API failure with natural pagination completion.
- Fetching the unpaginated all-series response consumed excessive memory, and retaining full market/event payloads made a complete scan unsafe for the VPS.
- `rules_secondary` alone accounted for roughly 652 KB in a representative 1,000-market page.
- Kalshi fixed-point contract volume and dollar liquidity required separate units; using contract counts as dollars would create unsupported public qualification.
- Missing venue categories could fall through to question text instead of a bounded taxonomy label.

### Accepted implementation

- The shadow collector now uses the official external API with verified TLS, market/event cursor traversal, repeated-cursor and repeated-page detection, malformed-row rejection, deduplication, page-cap failure, bounded retry/backoff, and per-endpoint telemetry.
- Market requests use a 1,000-row maximum; event requests use a 200-row maximum. The default scan does not call the large all-series endpoint.
- Required fields are projected during collection. Large secondary rules are represented by a bounded excerpt, original length, and SHA-256 fingerprint; exact rules must be fetched before future equivalence decisions.
- The normalizer parses `_dollars` prices and `_fp` quantities with `Decimal`, preserves contract volume separately, uses only `liquidity_dollars` for dollar liquidity, namespaces event identity, and rejects MVE/parlay ambiguity.
- Every Kalshi record remains `shadow_only=true` and `public_eligible=false`. Generic dollar volume remains zero when only contracts are known. Missing dollar liquidity is not fabricated.
- Added a read-only shadow probe and provider-contract regressions. The probe cannot write the database, public edition, or Telegram queue.

### Verification evidence

- Local focused Kalshi suite: 28 passed.
- Local complete suite: 496 passed, 5 skipped, 27 subtests passed in 32.15 seconds.
- VPS focused Kalshi suite: 28 passed.
- VPS complete suite: 501 passed, 1 existing Requests dependency warning, 27 subtests passed in 18.81 seconds.
- Corrected live shadow result: `/home/ubuntu/pmn/out/operator/kalshi_shadow_probe_20260716T084858Z.json`.
- Traversal: 65,379 unique markets across 66 pages and 7,357 unique events across 37 pages; zero duplicate rows and complete traversal reported.
- API telemetry: 103 requests, all HTTP 200; zero retries, failures, and rate limits. Average latency 2,550 ms, p95 4,086 ms, maximum 31,179 ms.
- Normalization: 65,183 accepted records, 196 MVE/parlay rejections, 100% probability coverage, 65,183 event identities, and 65,077 event-context joins.
- Units: 13,252 records have nonzero contract volume; zero records claim generic dollar volume or dollar liquidity without official dollar values.
- Lifecycle: 65,097 normalized active records and 86 closed records observed during the scan; closed records remain closed and public-ineligible.
- Resource use: 4m28s wall time, 578,916 KiB maximum RSS, zero swap operations.
- Source backup: `/home/ubuntu/pmn/backups/kalshi_shadow_pre_20260716T080439Z`.
- Production and Telegram timers remained disabled/inactive. The public pointer and homepage hash were not changed.

### Remaining gate

Kalshi is accepted only as a complete, read-only shadow provider. It cannot enter public ranking until exact lifecycle/orderbook-based dollar liquidity, bounded production memory, and the canonical cross-venue proposition graph pass their own tests and live audit. GPT-5.6 Luna OAuth, provider-backed editorial adjudication, rendered QA, exact-edition Telegram validation, endurance, and launch also remain incomplete.

## 2026-07-16: Canonical cross-venue proposition safety boundary accepted

### Root cause

- The existing `events` and `event_markets` tables preserve venue-owned event hierarchy; they are not canonical real-world entities.
- The cross-venue editorial prompt existed without a persistent proposition graph or deterministic proof behind an equivalence claim.
- The prior three-class language was too coarse for mutually exclusive, confirming, contradicting, and unrelated propositions.
- Title similarity could nominate plausible pairs but could not safely establish matching rules, outcomes, deadlines, settlement source, jurisdiction, or outcome side.

### Accepted implementation

- Added separate additive tables for canonical real-world events, canonical propositions, auditable venue mappings, proposition relationships, and append-only mapping audit records.
- Added six explicit classes: `exact_equivalent`, `related_proposition`, `mutually_exclusive`, `confirming_context`, `contradicting_context`, and `unrelated`.
- Exact equivalence now requires different venues plus matching nonempty canonical event, proposition key, subject, predicate, outcomes, close time, settlement source, jurisdiction, complete rules fingerprint, and outcome side. Material mismatches reject the mapping.
- Full rule fingerprints include primary and secondary rule text. Projected excerpts retain retrieval evidence but can never satisfy the complete-rules gate.
- Title similarity is exposed only as candidate-retrieval metadata and cannot authorize public synthesis.
- Direct probability comparison additionally requires both records to be public-eligible, tradable, numeric, and observation-time compatible.
- Arbitrage wording additionally requires verified rules, timing, fees, liquidity, execution, and jurisdiction. Persisted relationship records default to no arbitrage claim.
- Added immutable cross-venue prompt contract v2. The old v1 file remains for provenance; only v2 is active.
- Existing venue tables, provider collectors, current public edition, and allocation behavior were not changed.

### Verification and migration

- Focused local cross-venue/editorial/provider suite: 53 passed.
- Local complete suite: 515 passed, 5 skipped, 27 subtests passed in 29.01 seconds.
- Focused VPS suite: 53 passed.
- VPS complete suite: 520 passed, 1 existing Requests dependency warning, 27 subtests passed in 22.80 seconds.
- Pre-migration source backup: `/home/ubuntu/pmn/backups/cross_venue_graph_pre_20260716/source.tgz`.
- Pre-migration compressed live database backup: `/home/ubuntu/pmn/backups/cross_venue_graph_pre_20260716/pmn-live.db.zst` (394 MB), with SHA-256 manifests.
- Live migration created five empty additive tables in 0.043 seconds and reported zero foreign-key violations.
- Existing live counts were unchanged: 77,452 markets, 17,226 venue events, 77,349 venue-event links, and 577 stories.
- Production and Telegram timers remained disabled/inactive. No candidate, public edition, or Telegram message was generated.

### Remaining gate

The graph is a validated storage and relationship boundary, not an automatic production mapper. Kalshi remains shadow-only. Real mapping requires exact provider-rule retrieval, deterministic candidate construction, reviewed mapping provenance, bounded production memory, and a live adversarial audit before any cross-venue public comparison. GPT-5.6 Luna OAuth and all downstream candidate/rendered/Telegram/endurance gates remain incomplete.

## 2026-07-16: Bounded cross-venue mapping-candidate stage accepted

### Defects found

- The first live probe failed immediately outside the repository working directory because the operator script did not establish the project import path.
- The corrected probe completed both provider collections but spent more than 17 minutes in CPU-bound retrieval scoring because the output, posting-list, and per-market caps did not limit how many low-value source records entered matching work.
- Full compact Polymarket and Kalshi payloads still create a material memory peak on the current VPS, so this capability is not safe for the hourly production path yet.

### Accepted implementation

- Added a retrieval-only candidate stage with meaningful-token indexing, deadline/category metadata, deterministic ordering, hard per-market and global candidate caps, bounded posting lists, and no inferred relationship class.
- Added activity-ranked source pools capped at 8,000 records per venue. Activity is ranked only within a venue; Kalshi contract counts are never compared with Polymarket dollar values.
- Added a hard intermediate work-candidate cap before the final 200-candidate review set.
- Added exact provider-detail hydration for shortlisted Polymarket markets and Kalshi market/event rules, with strict identity checks and a maximum live detail sample of five in the audit.
- Added an additive `cross_venue_mapping_candidates` table. Candidate rows are non-public, cannot self-approve, and every persistence action is audited. Canonical approval still requires an explicit canonical mapping.
- Added an import/check mode and regression proving the operator script runs outside the repository working directory.
- The read-only probe performs no database, public-edition, or Telegram writes.

### Verification and live evidence

- Local focused candidate/graph/provider suite: 52 passed.
- Local complete suite: 528 passed, 5 skipped, 27 subtests passed in 164.40 seconds.
- VPS focused candidate/graph/provider suite: 52 passed.
- VPS complete suite: 533 passed, 1 existing Requests dependency warning, 27 subtests passed in 24.20 seconds.
- Six-table live graph migration remains additive and empty; existing production row counts were not changed.
- Accepted live probe: `/home/ubuntu/pmn/out/operator/cross_venue_shadow_probe_20260716T095818Z.json`.
- Complete traversal: 57,774 Polymarket markets across 578 pages and 66,512 Kalshi markets across 67 pages plus 37 event pages.
- Kalshi telemetry: 104 successful HTTP 200 requests, zero failures, retries, and rate limits.
- Retrieval: 200 review-only candidates from source pools capped at 8,000 records per venue; mapping completed in 11.767 seconds.
- Exact detail audit: five requested, five succeeded, zero failures, and zero unreviewed exact-equivalence approvals.
- Safety: zero database writes, zero publication writes, zero Telegram writes, and all six graph/candidate tables remained empty.
- Resources: 13m31s total wall time, 664,404 KiB maximum RSS, and zero process swap operations.
- Production and Telegram timers remained disabled/inactive; the public pointer remained `bootstrap_pre_atomic_20260716T052839Z`.

### Remaining gate

The candidate stage is accepted as a bounded shadow audit, not production cross-venue synthesis. Kalshi still requires a lower-memory streaming design, verified dollar liquidity, reviewed canonical mappings, and an adversarial semantic corpus before public eligibility. Hermes GPT-5.6 Luna OAuth must be restored before one isolated provider-backed editorial candidate, rendered QA, exact-edition Telegram preview/send, endurance, and timer activation.

## 2026-07-16: GPT-5.6 Luna provider readiness restored

- `/home/ubuntu/.local/bin/hermes doctor` reports OpenAI Codex authentication logged in.
- The inactive `pmn-cycle.service` environment requires `PMN_EDITORIAL_JUDGE_PROVIDER=openai-codex`, `PMN_EDITORIAL_JUDGE_MODEL=gpt-5.6-luna`, and `PMN_EDITORIAL_JUDGE_ENABLED=1`.
- A minimal explicit provider request returned exactly `ODDSQ_PROVIDER_READY` with exit status zero.
- No production cycle, candidate edition, public promotion, or Telegram send occurred during readiness verification.
- Both timers remained disabled/inactive and the public pointer remained `bootstrap_pre_atomic_20260716T052839Z`.

### Remaining gate

Run one isolated provider-backed candidate through section drafting, deterministic validation, independent adjudication, rendered page/link QA, and exact-edition Telegram preview. Preserve the bootstrap on any failure and do not enable timers until the full Green sequence passes.

## 2026-07-16: exact-event editorial funnel and bounded window shortlist accepted

- Preserved the complete market/window movement ledger as deterministic evidence while separating it from the paid public-writing funnel.
- Added exact-event representative selection before any provider call. Exact Polymarket event ID is preferred, then event slug; rows without event identity remain market-scoped and are never fuzzy-merged.
- Compacted repeated qualifying windows for one market into one branch carrying `qualified_windows` and `movement_evidence`; sibling branches remain context and are not falsely described as moving.
- Added a bounded shortlist of at most three strong event candidates per active window, with event-aware topic diversification and no weak filler.
- Replaced substring topic matching with token-boundary matching. `gold` no longer misclassifies Golden Ball or Golden Glove sports markets. Trump and Ethereum now have explicit topic clusters for same-window diversification.
- Rejected ambiguous head-to-head contracts whose probability cannot be attached to a named outcome, unlabeled Up/Down contracts, and low-value social-post-count novelty.
- Reserved active consensus tails at `<=10%` or `>=90%` for Certain News, preventing the same market from occupying both Certain News and a movement shelf.
- Fixed question-specific textual expiry so an expired proposition date cannot inherit a later broad event close date. Generated headlines cannot override the source contract's authoritative deadline.

### Live evidence and verification

- Latest database-backed funnel: 121 raw eligible market/window rows -> 67 exact-event representatives -> 12 public-writing candidates.
- Shortlist allocation: 1H=3, 6H=0, 24H=3, 7D=3, 30D=3.
- The only surviving 6H event was an esports head-to-head whose 47.5% outcome side was not identifiable; it was correctly rejected instead of fabricated.
- The corrected shortlist contains distinct politics, crypto, macro, geopolitical, and sports topics. Duplicate Trump topics in 24H are suppressed.
- Local complete suite: 548 passed, 5 skipped, 27 subtests.
- VPS complete suite: 553 passed, 1 existing Requests dependency warning, 27 subtests.
- Public pointer remains `bootstrap_pre_atomic_20260716T052839Z`; production and Telegram timers remain disabled/inactive; no public promotion or Telegram send occurred.

### Remaining gate

Run a fresh isolated provider-backed candidate from this bounded event shortlist. Audit every accepted/rejected draft, rendered page, link, section allocation, and exact-edition Telegram preview. Preserve the bootstrap on any failure.

## 2026-07-16: rejected isolated candidate and fail-closed editorial omission boundary

- Isolated candidate `isolated_20260716T130526Z` completed the core cycle in 2,128.908 seconds and failed safely with `editorial_deterministic_copy_present`.
- The public pointer remained `bootstrap_pre_atomic_20260716T052839Z`; no Telegram delivery occurred and all production timers remained disabled.
- The writer produced real batches. Two independent judge batches hit the previous 300-second timeout, while one judge batch accepted two drafts and promoted two more after one bounded rewrite. Four provider-backed stories survived; eight unresolved candidates became internal `deterministic_raw` diagnostics.
- Root cause: rejected or timed-out drafts were converted to factual diagnostics inside the writer, then allowed to enter public routing before the outer candidate gate rejected the entire edition.
- Added `prepared_public_story()` as the production boundary. Rejected, unjudged, and deterministic drafts are now omitted before variants, article generation, frontend allocation, and every split API.
- Carry-forward memory and post-context copy are rechecked for accepted judge provenance. A later safety rewrite to deterministic copy is omitted rather than published.
- Public telemetry now records omitted candidates/reasons, provider-backed public candidates, provider stories published, and deterministic stories published. Launch requires zero public deterministic stories and at least one provider-backed public story.
- The independent judge now has a separate 600-second timeout; writer timeout remains 300 seconds, tools remain disabled, and maximum turns remains one.
- Verification: local 550 passed, 5 skipped, 27 subtests; VPS 555 passed, 1 existing Requests dependency warning, 27 subtests.
- Backup: `/home/ubuntu/pmn/backups/editorial_fail_closed_pre_v13_20260716`.

### Remaining gate

Run a fresh isolated candidate from zero. Its accepted output must contain only provider-written, independently accepted stories across homepage, article, API, and Telegram-preview inventories. Preserve the bootstrap on any failure.

## 2026-07-16: second rejected candidate exposed post-judge deterministic overwrite

- Isolated candidate `isolated_20260716T141257Z` completed in 2,481.298 seconds and failed safely with `editorial_no_provider_story_reached_public_inventory`.
- Complete deterministic processing and public QA ran, but zero stories/articles entered the candidate. The bootstrap remained public, Telegram was not attempted, and Heisenberg requests remained zero.
- Provider telemetry recorded eight independently accepted stories and four internal deterministic diagnostics. The separate judge timeout allowed multiple critique and final-adjudication batches to complete; a bounded rewrite path was exercised.
- Root cause: after independent acceptance, the legacy variant layer replaced approved subtitle/body copy with generic deterministic variants. The downstream safety check correctly flagged that text, converted the stories to deterministic diagnostics, and the public boundary omitted them all.
- A second mismatch amplified the defect: legacy safety limits allowed only 4-5 ticker words and smaller card/headline bounds, while the active V5 contract allows 5-6 ticker words, 7-17 card words, 110 card characters, and 115 headline characters.
- Removed deterministic variant selection from the provider-approved production path. Accepted headline, card, ticker, subtitle, body, caveat, writer provenance, and judge provenance now remain immutable; deterministic code attaches only authoritative IDs, probabilities, movement, lifecycle, category, source, and URLs.
- The article-context pass no longer replaces independently accepted headline/subtitle/body. Deterministic article sections remain additive fields.
- Added regressions for active surface limits, six-word tickers, materialization provenance, AI copy preservation, and post-judge immutability.
- Verification: local 553 passed, 5 skipped, 27 subtests; VPS 558 passed, 1 existing Requests dependency warning, 27 subtests.
- Backup: `/home/ubuntu/pmn/backups/post_judge_copy_integrity_pre_v14_20260716`.

### Remaining gate

Run a third fresh isolated candidate. Verify accepted stories survive unchanged into public signals, story pages, APIs, and Telegram preview. Preserve the bootstrap on any failure.

## 2026-07-16: third rejected candidate exposed obsolete caveat validation

- Isolated candidate `isolated_20260716T151311Z` completed in 2,188.641 seconds and failed safely with `editorial_no_provider_story_reached_public_inventory`.
- The candidate retained the bootstrap, did not attempt Telegram, made zero Heisenberg requests, and released the cycle lock.
- The provider/judge cascade produced 10 independently accepted V5 stories and two internal deterministic diagnostics. Accepted copy passed active surface limits and the post-judge deterministic rewrite predicate.
- Root cause: `validate_story()` still required boilerplate such as `market-implied probability is not certainty`. V5 prompts and the independent judge correctly accepted more specific caveats such as no identified catalyst, no confirmed cause, or no confirmation that the event will occur. Every accepted story failed before the `story_generation` persistence boundary.
- Updated validation to accept a substantive event-specific uncertainty caveat only when `editorial_judge_status=accepted`. Unjudged copy still requires the established explicit probability disclaimer, and short/vague caveats still fail.
- Replayed all 10 accepted cache objects through the corrected production validator successfully.
- Added regressions for accepted event-specific caveats, unjudged rejection, and vague accepted-caveat rejection.
- Verification: local 556 passed, 5 skipped, 27 subtests; VPS 561 passed, 1 existing Requests dependency warning, 27 subtests.
- Backup: `/home/ubuntu/pmn/backups/editorial_caveat_validation_pre_v15_20260716`.

### Remaining gate

Run a fourth fresh isolated candidate. Verify accepted stories persist, retain exact editorial copy/provenance, generate complete article/API/frontend inventories, and produce a safe exact-edition Telegram preview. Preserve the bootstrap on any failure.

## 2026-07-16: fourth isolated candidate validated and Telegram contract corrected

- Isolated candidate `isolated_20260716T155936Z` completed successfully in 1,915.939 seconds; core pipeline time was 1,904.611 seconds.
- Collection returned 55,878 Polymarket markets. Public QA passed at 10.0 with 42 items checked, eight stories, eight article pages, 145 live moves, 145 signals, 116 intel rows, and zero risks or warnings.
- The writer requested 12 event packets. Eight GPT-5.6 Luna stories were independently accepted and persisted; four rejected drafts remained internal deterministic diagnostics. Public deterministic story count was zero.
- All eight accepted cache objects exactly match public API core fields and rendered HTML headlines. Signal IDs, routes, market links, windows, movement arithmetic, probabilities, writer provenance, and judge provenance passed audit.
- Heisenberg requests were zero. Publication and Telegram were not attempted; the bootstrap remained public and both timers remained disabled.
- Read-only Telegram preview exposed an obsolete four-line format containing an OddsQ URL. The active and legacy packagers now share a strict two-line contract with no URL or branding. Quality gates reject changed headlines, links, missing `on Polymarket`, and any line count other than two.
- All eight candidate Telegram messages pass QA at 10.0 without queue writes or delivery.
- Verification: local 560 passed, 5 skipped, 27 subtests; VPS 565 passed, one existing Requests dependency warning, 27 subtests.
- Rollback backup: `/home/ubuntu/pmn/backups/telegram_contract_pre_v16_20260716`.

### Remaining gate

Render and inspect the candidate at desktop and mobile widths. If Green, promote it atomically, verify the live site, bind the Telegram queue to that exact promoted edition, and activate production only through the documented controlled sequence.

## 2026-07-16: V17 provider-quota rejection and V18 complete six-hour evidence audit

- Isolated candidate `isolated_20260716T180406Z` completed the deterministic Polymarket pipeline without touching the public release pointer. It collected 56,893 active markets and retained `bootstrap_pre_atomic_20260716T052839Z` after the editorial gate correctly failed closed.
- The failure was external provider quota exhaustion, not a deterministic or publication failure. Hermes request dumps recorded HTTP 429 from `openai-codex/gpt-5.6-luna` during the real editorial batch. The former one-token readiness probe had succeeded, so it is not sufficient evidence of production editorial capacity.
- Candidate publication was blocked with `editorial_provider_produced_no_accepted_copy`; no deterministic diagnostic copy, Telegram message, social post, or partial edition was published. Public QA on the isolated diagnostic artifacts scored 10.0, but those artifacts are explicitly not promotable because they contain no accepted provider copy.
- The V17 audit exposed a real six-hour coverage defect: 1,345 money/lifecycle-eligible markets were found, but an obsolete hidden cap evaluated only 160 and incorrectly classified the rest as unavailable.
- V18 removes the default cap. Six-hour CLOB history now evaluates all prefiltered candidates by default with bounded concurrency four. An explicit positive diagnostic cap remains allowed only when telemetry marks the truncation and never labels skipped rows as unavailable.
- Read-only V18 evidence: `/home/ubuntu/pmn/out/diagnostics/six_hour_full_v18/operator/window_coverage_latest.json`. It evaluated all 1,345 prefiltered candidates through official Polymarket CLOB history: 1,345 requests, zero failed or missing, zero truncation, 100% coverage, 97 movement candidates, and zero Heisenberg requests in 117.704 seconds.
- New Markets now semantically rejects cycling/Tour de France content even when upstream category metadata incorrectly says `WORLD`. Certain News, the certainty ticker, and New Markets all reject sports/betting shorthand and settled/near-settled items.
- Current VPS active suite after V18: 576 passed, 27 subtests passed, one pre-existing Requests dependency warning. Focused lifecycle suite: 19 passed. Focused special-surface suite: 44 passed.
- A transient `oddsq-env-preflight-v18` service ran under `ubuntu` with the exact protected production environment files. It verified nonempty required configuration without exposing values, read-only SQLite and MySQL connectivity, Polymarket HTTP 200, Telegram bot authentication and channel reachability, provider `openai-codex`, model `gpt-5.6-luna`, and social flags disabled.

### Remaining gate

Do not promote the diagnostic candidate or enable either timer while the editorial provider is quota-blocked. When GPT-5.6 Luna has sufficient quota, run one fresh provider-backed candidate from zero, inspect the rendered edition at all required widths, promote atomically only if every gate is Green, queue Telegram only from that promoted edition, then validate the exact systemd path before enabling hourly operation.

## 2026-07-18 V23 launch execution record

- 01:39Z Image link-rot fix: 2 dead curated Wikimedia files replaced with verified-live ones; 5 registry regression tests; suite 590 passed + 27 subtests; commit 971bae16.
- 01:48Z DB story_json image fields repaired via fixed apply_source_image (byte-consistent); pre-repair row backed up under out/backups/.
- 01:48Z V23 candidate artifacts re-materialized (81 field replacements across 8 files, zero stale remnants, JSON revalidated); MANIFEST re-finalized (252 files / 219 JSON).
- 01:49Z DB backup out/backups/pmn-live_pre_promote_20260718T014804Z.db.
- 01:50Z promote_candidate: out/current -> releases/isolated_20260717T201803Z; bootstrap_pre_atomic_20260716T052839Z retained as rollback.
- 01:52Z Live verification: homepage 200, health.json generated_at 2026-07-17T20:39:47Z, fed story 200 with repaired image, assets 200, /8h->/6h redirect 200.
- 01:55Z Rollback drill: flip to bootstrap then restore V23 via rollback_release; both atomic swaps verified live. (Drill probe 404 was bootstrap's missing health.json path, not a flip failure.)
- 02:27Z Post-promotion screenshots (desktop+mobile) via public https://oddsq.com.
- 02:52Z Telegram: 18 stale 2026-07-14 queued posts superseded_by_current_edition (fail-closed gate live-proven); 11 V23 stories queued by run-cycle with contract texts.
- 02:55Z First controlled Telegram delivery: post telegram_story_..._iran-full-airspace-closure..._6h, message_id 9, sent_to_telegram 02:55:55Z; immediate retry -> min-gap skip, no duplicate.
- 03:04Z pmn-cycle.service switched to Kimi bridge via /etc/pmn/kimi_bridge_prod.env (old Luna override backed up as ai-curation.conf.pre_kimi_bridge_20260718); V24 production cycle started manually; overlap attempt refused via out/pmn.lock.
- 03:54Z V24 production cycle FAILED SAFE: operator error at the bridge, not a code defect. Judge parser requires factual_accuracy=10.0 AND numerical_accuracy=10.0 AND empty unsupported_claims for accept; my verdicts scored 9.1-9.3, so all 3 fresh stories were auto-rejected (factual_accuracy_below_10/unsupported_claim) and the gate refused with editorial_provider_produced_no_accepted_copy. Live V23 edition untouched; candidate 20260718T030418Z preserved (9 reuse-carried stories, QA 10.0). Bridge discipline corrected for V25: exact-verified numbers => 10.0; any imperfection => rewrite verdict, notes in critique[] only.

## 2026-07-18: Per-story article pages and stories.json surface removed

### Accepted implementation

- Removed the per-story article-page surface from the production pipeline:
  - `pmn/publish/frontend.py` no longer emits `storyUrl`, `storyUrlOk`, or `hasStory`.
  - `pmn/publish/api_static.py` no longer normalizes story URLs; `publish_stories_api` returns `None` and writes no files.
  - `pmn/publish/stories.py` makes `publish_story_page` and `publish_all_story_pages` no-ops.
  - `pmn/reporter/article.py` makes `build_article_sections` and `apply_article_context_editorial_pass` no-ops.
  - `pmn/orchestrator/jobs_gen2.py` and `pmn/orchestrator/jobs.py` no longer build article sections or publish story pages or `stories.json`.
  - `scripts/production_cycle.py` no longer backs up or promotes `stories/`.
  - `pmn/publish/frontend_contract.py` no longer requires story routes.
  - `pmn/operator/public_qa.py` no longer evaluates story HTML, story payload, or story/signal consistency, and no longer scores `story_urls`.
  - `ops/nginx/oddsq.conf` no longer serves `/stories/`.
- Updated all affected tests to assert the new no-story-page contract.

### Verification and safety

- Local/VPS complete suite: 618 passed, 1 skipped, 27 subtests passed, 1 pre-existing Requests dependency warning.
- Both `pmn-cycle.timer` and `oddsq-telegram-dispatch.timer` remain inactive; no production cycle or Telegram send occurred during the code change.
- The live public pointer remains `out/current -> releases/20260718T123208Z`; that release still contains a `stories/` directory and `stories.json` produced by the previous code, but nginx will no longer serve `/stories/` and the next promoted candidate will not generate them.

### Conflict note

This stage reverses the 2026-07-16 "Canonical article-page contract restored" ledger entry, which required explicit AI editorial stories to preserve canonical OddsQ article routes and required public QA to verify the corresponding files. The canonical context and this ledger are updated to reflect the new contract, but the product owner should confirm whether this reversal is intentional or whether article pages should be restored with a different implementation.

### Next action

Do not enable timers or promote a new release until the owner confirms the article-page reversal. If confirmed, the next provider-backed candidate must prove it can generate a Green homepage/API edition without any `stories/` artifacts, and the Telegram contract must be re-verified because its approved-edition link gate previously relied on canonical OddsQ story URLs.

## 2026-07-21: monitored five-iteration GPT-5.6 Luna stress test

- Readiness: one minimal `openai-codex/gpt-5.6-luna` request returned `READY`; effective systemd writer/judge configuration used that provider/model with fallback disabled.
- Sequential cycle IDs: `20260721T183057Z`, `20260721T191608Z`, `20260721T195840Z`, `20260721T204053Z`, `20260721T211842Z`.
- Durations: 2628.309s, 2500.047s, 2463.841s, 2205.375s, and 2594.535s. All five reached the full deterministic and editorial path and failed closed at `public_payload_qa_failed`.
- Cycle 1–2 rejected four special-surface samples, including thin support for Anthropic and pricing skepticism for Avigdor Lieberman. Cycles 3–5 rejected the remaining Anthropic thin-support row in Certain News and Certain Ticker. No filter was weakened and no code defect was patched.
- Every cycle retained `out/releases/20260718T123208Z`; no partial candidate, public article update, homepage/View All update, or Telegram queue delivery was promoted. Heisenberg requests were zero in every cycle.
- Telegram dispatcher logs during the run show `sent: 0`, `failed: 0`, `skipped: no due queued posts`; this is expected because all five cycles failed before queueing a successful edition.
- Full per-cycle evidence and final blockers: `docs/ODDSQ_STRESS_TEST_HANDOFF_20260721.md`.

