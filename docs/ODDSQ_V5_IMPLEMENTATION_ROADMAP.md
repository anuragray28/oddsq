# OddsQ V5 Implementation Roadmap

## Milestone 0: Safety and authoritative audit

- [x] Inspect live process, lock, systemd, output, database, Nginx, Git, and backups.
- [x] Create protected pre-V5 source/database/public/service backup.
- [x] Run active baseline test suite.
- [x] Audit rendered public content.
- [x] Review official Polymarket/Kalshi documentation and Tremor code/license.
- [x] Create V5 audit, requirements, gaps, ADR, roadmap, and execution ledger.

Exit: exact starting state and rollback are documented.

## Milestone 1: Restore bounded Polymarket production

- Merge and correct the current-state repair into the live source.
- Backfill `market_current_state` safely.
- Replace archive-wide latest-state queries on active paths.
- Retain selective audit history and build rollups.
- Fix reporter-packet regression and strict AI publication tests.
- Add query-plan/performance regression tests.
- Reduce generated API payloads to current public inventory.

Exit: a complete Polymarket shadow cycle finishes within the service budget without touching public output.

## Milestone 2: Event-story and editorial Green gates

- Introduce explicit event-story/branch evidence structures.
- Enforce event-aware dedupe/diversification before AI.
- Build owner-approved editorial regression corpus.
- Replace mechanical fallback publication with fail-closed candidate retention.
- Score every candidate and store rejection reasons.
- Repair Top Story, Certain News, ticker, windows, Asset Odds, and sports selection semantics.

Exit: representative output is numerically exact, event-coherent, natural, useful, and no public QA false-positive remains.

## Milestone 3: Atomic editions and operational safety

- Generate cycle-scoped candidate edition.
- Validate links/assets/payloads/rendered screens in staging.
- Atomically promote one release pointer.
- Test killed cycle, QA rejection, provider failure, and rollback.
- Bound logs, editions, archives, and stale-lock diagnostics.

Exit: failures cannot modify the current public edition.

## Milestone 4: Kalshi official shadow ingestion

- Replace collector with verified TLS, complete cursor traversal, explicit failures, telemetry, retries, and incremental updates.
- Preserve series/event/market hierarchy and fixed-point fields.
- Add Kalshi history/candlestick support.
- Build canonical mapping tables and exact/related/contextual rules.
- Run shadow comparisons; no public Kalshi cards yet.

Exit: repeated complete Kalshi cycles with measured coverage and no silent truncation.

## Milestone 5: Cross-venue intelligence

- Promote only high-confidence exact mappings.
- Surface venue attribution and exact disagreement safely.
- Add event-level related/contextual signals without fake equivalence.
- Add cross-venue tests, source logos, and payload compatibility.

Exit: verified multi-venue candidate edition passes editorial/data/visual QA.

## Milestone 6: Telegram approved-edition delivery

- Queue only approved A-grade event stories.
- Enforce material-update dedupe, link validation, message format, retry, replay, and message-ID logging.
- Verify dry-run, preview, one controlled real send, and no X/LinkedIn publication.

Exit: current-edition Telegram delivery is Green.

## Milestone 7: Endurance, launch, and Green governance

- Run repeated production-like cycles.
- Inject timeout, 429, malformed rows, model/quota failure, DB reconnect, worker restart, stale data, duplicate mapping, QA rejection, and rollback.
- Render all required surfaces across required viewports.
- Complete independent audit and scorecard.
- Enable persistent hourly services only when launch blockers are closed.

Exit: no Red category, repeated autonomous operation, next timer visible, last-known-good retained on failure, and exact operations documented.

