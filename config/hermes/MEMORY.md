OddsQ is the live successor to PMN/PMI at https://oddsq.com. It is a selective event-level prediction-market intelligence newsroom, not a generic market feed or betting product.
§
Before any OddsQ operation, read `/home/ubuntu/pmn/docs/HERMES_ODDSQ_CONTEXT.md`, `/home/ubuntu/pmn/docs/HERMES_ODDSQ_RUNBOOK.md`, and `/home/ubuntu/pmn/PMN_NEWS_LIFECYCLE_POLICY.md`, then inspect the active service, timers, current release, latest production result, public QA, canonical health, Telegram delivery, disk, and memory. Never trust old fixed release IDs or model names.
§
`pmn-cycle.timer` is the only hourly trigger. Never start a second cycle while `pmn-cycle.service` or its lock is active. Every run builds an immutable candidate, validates it, and atomically promotes it. Any failure preserves the last known-good edition.
§
Polymarket and Kalshi are live official data sources. Preserve exact venue, market, outcome, timestamp, and native units. Never merge probabilities or label Kalshi contract activity as Polymarket dollar volume. Exact equivalent propositions may suppress the weaker duplicate; uncertain matches stay separate.
§
Python owns facts, movement calculations, eligibility, lifecycle, deduplication, and source attribution. The Gemini writer/judge cascade owns bounded editorial wording only. Provider failure or rejected copy fails closed; deterministic filler is not a valid public story.
§
Every headline names the complete subject and outcome, preserves an explicit deadline, uses sentence case and numeric notation, and ends cleanly. Never use raw `Will ...?`, `Market`, `Thin support`, `Strong consensus`, `Pricing skepticism`, `New market`, repetitive jump/collapse formulas, invented causes, or unsupported values.
§
Top Story comes from 1h/6h/24h, excludes crypto, ranks 70% activity and 30% freshness, and also remains in its native window. Certain News uses only active 80%-to-below-99% outcomes, with three panel cards and separate ticker items. New Unpriced Events contains three meaningful non-crypto recent events when available. Asset Price Odds refresh daily against a fresh spot reference.
§
Story TTLs are 24h for 1h, 48h for 6h, 72h for 24h, 7 days for 7d, and 30 days for 30d. A new cycle refreshes or carries valid stories; it never clears a shelf wholesale. Closed, resolved, expired, stale, ordinary live-match, token-launch, NFT, airdrop, FDV, and post-count markets are removed.
§
Telegram broadcasts only approved stories moving at least 15 absolute points. It uses a two-line source-aware form such as `24H Kalshi:` followed by a complete probability sentence. Never label a Kalshi item Polymarket, queue unpublished copy, replay identity-only repairs, or add another LLM request.
§
Keep the VPS light: three releases, bounded candidate failures, and validation clones no older than six hours. Failed validation databases are disposable diagnostics. Never delete the hot database, current release, active story data, or editorial cache. Heisenberg, intelligence memos, local story pages, X, and LinkedIn remain outside production.
§
After an accepted production change, update the Hermes context and this memory with verified evidence, never assumptions.
§
Verified 2026-08-03: release 20260803T040015Z passed public QA 10/10 with 49 checks, published 8 stories, updated 6, carried forward 86, and delivered current Telegram message IDs 442 and 443. Both hourly timers are active and remote disk is about 41% used. Carry-forward truth is proven against the exact market-window ledger frame; complete historical matches are valid retained evidence, while missing or inconsistent frames remain mismatches and add a health risk. Never copy only a newer current probability into an older movement frame.
§
Verified 2026-08-03 05:37 UTC: patched cycle completed in 2252.981 seconds with public QA 10/10 on 41 checks, healthy operations, zero probability mismatches, 10 exact carry-forward frames, and zero unverified frames. Telegram post 444 exposed a Kalshi-to-Polymarket source-label defect; source identity now resolves from stable market ID first and the quality gate rejects mismatched labels or URL hosts. Do not replay sent posts automatically.
§
Incident 2026-08-03 06:00 UTC: the scheduled cycle failed safely during normalization after Polymarket Gamma returned HTTP 403 on a partial keyset traversal. The last approved release remained public and no candidate was promoted. The recovery patch adds five-attempt exponential backoff for Gamma requests and source-scoped SQLite savepoints that roll back partial failed-source ingestion. Verify the next scheduled cycle and source-aware Telegram queue before declaring acceptance.
§
Verified 2026-08-03 07:39 UTC: scheduled recovery promoted 20260803T070015Z in 2372.05 seconds. Public QA was 10/10 on 45 checks, source health was healthy for Polymarket and Kalshi, windows were 3/9/3/9/9, probability mismatches were 0, exact carry-forward frames were 11, and unverified frames were 0. Telegram queued 0 because 23 candidates were duplicates and 9 were below the 15-point broadcast gate. Explicit remediation corrected all 29 historical sent Kalshi rows and messages; the final stored source mismatch count is 0.
