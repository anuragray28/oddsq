# OddsQ V5 Current-State Audit

Updated: 2026-07-15 IST
Audit source: live VPS `/home/ubuntu/pmn`, public `https://oddsq.com`, and protected local mirror.

## Production checkpoint

- VPS: `3.6.87.128`, application root `/home/ubuntu/pmn`.
- Git: branch `master`, HEAD `a92b71a`, 162 dirty/untracked paths at audit time.
- Running application work: no PMN cycle and no `pmn.lock`; only the Hermes gateway process was alive.
- `pmn-cycle.service`: failed after its two-hour timeout on 2026-07-14.
- `pmn-cycle.timer`: disabled and inactive.
- Heisenberg ingestion timer: disabled and inactive; production flags are false.
- Public payload: last generated 2026-07-14 06:17 UTC and stale at audit time.
- Protected pre-V5 backup: `/home/ubuntu/pmn/backups/v5_pre_20260714T204500Z`.
- Protected Git reference: `backup/v5-pre-20260714T204500Z`.

## What is working

- The public site and official window routes load.
- Polymarket market discovery uses Gamma keyset pagination with repeat-cursor and incomplete-traversal failure checks.
- Native Polymarket movement fields are stored for 1h, 24h, 7d, and 30d.
- The 6h implementation uses the official CLOB price-history endpoint and token identity.
- Heisenberg is outside the normal production path and recent cycle records show zero requests.
- Exact event identity and sibling context exist in the reporting path.
- Candidate rollback code and per-cycle edition backups exist.
- The active VPS test suite passed: 454 tests, 27 subtests, one dependency warning, 20.76 seconds.
- Nginx is active and the public shell renders without browser console errors.

## Data and performance state

- SQLite hot database: approximately 4.0 GB.
- Markets: 77,452.
- Events: 17,226.
- Event-market mappings: 77,349.
- Market tokens: 77,306.
- Historical market snapshots: 1,718,401.
- Signals: 400,174.
- Stories: 577.
- Editorial cache rows: 539.
- `market_current_state`: absent from the live database.
- Snapshot indexes do not include `(market_id, observed_at DESC)`.
- Repeated `GROUP BY market_id / MAX(observed_at)` queries scan the archive in many stages.
- Static API output is approximately 230 MB; frontend output is approximately 12 MB.

The July 14 cycle spent nearly all of its runtime rereading historical snapshots. The local repair tree introduced a one-row-per-market current-state table and selective history retention, but it was not initialized on the VPS before the last timeout.

## Editorial and public-output audit

The public shell is visually established, but the current intelligence output is Red.

Observed examples include:

- generic phrases such as `gains ground in the latest hour`;
- malformed/truncated sports questions;
- several World Cup sibling markets published as separate stories;
- an empty 6h window padded with placeholder cards;
- a Certain News item with incomplete context;
- mechanical top-story language;
- static QA assigning 9.5 despite obvious reader-facing defects.

The current QA validates structure and some numerical constraints, but it does not reliably validate event coherence, natural writing, useful context, category balance, or reader value.

## Polymarket state

- Collector uses official Gamma keyset endpoints.
- Gamma market pages are capped at 100 and traversed by `after_cursor`.
- CLOB `/prices-history` uses an outcome token ID even though its query parameter is named `market`.
- Native 1h/24h/7d/30d coverage is measured.
- Latest 6h coverage fetched 160 candidate histories in about 14 seconds, but only two qualified.
- The main performance defect is local archive access, not Heisenberg.

## Kalshi state

Kalshi is not production-ready and is not an active source.

Current defects:

- collector silently caps events and markets;
- exceptions are swallowed and can resemble natural completion;
- TLS certificate validation is explicitly disabled;
- event hydration is capped at 50 events;
- direct market fallback is capped at three pages;
- no traversal completeness telemetry;
- normalization does not preserve the full series/event/market hierarchy;
- current fixed-point dollar/count fields are only partially handled;
- no canonical cross-venue mapping or disagreement model;
- no production shadow comparison.

## Publication and recovery state

`scripts/production_cycle.py` backs up the current edition and restores it after failure. However, generation still writes into publicly served paths before final QA. A long or killed cycle can therefore expose an unapproved candidate before the wrapper restores the old edition. V5 must generate into a candidate directory and promote one complete edition atomically.

## Telegram state

Telegram code, queue tables, credentials, and systemd artifacts exist. Live delivery is disabled. Previous authentication/channel access was reportedly verified, but V5 has not yet verified event-level message quality, current-edition scoping, retry behavior, duplicate suppression, and exact message IDs through a fresh approved edition.

## Documentation state

The repository contains extensive historical notes, but several status files are stale or contradictory. No V5 audit/ledger existed before this checkpoint. Historical documentation must remain available but be clearly marked when it describes retired 8h, Heisenberg, old providers, or fallback behavior.

## Current component status

| Component | Status | Reason |
| --- | --- | --- |
| Public frontend shell | Yellow | Established design, but content quality and empty states are weak |
| Polymarket discovery | Green | Keyset traversal and failure checks exist |
| Current-state storage | Red | Repair exists locally but table is absent in production |
| 6h evidence | Yellow | Official source works; selection and coverage need production revalidation |
| Event grouping | Red | Sibling context exists, but public output still splits related stories |
| Editorial writing | Red | Mechanical and malformed copy is publicly visible |
| Public QA | Red | Passed visibly weak output |
| Kalshi | Red | Truncated, insecure collector; not production-ready |
| Publication atomicity | Red | Candidate output can touch public paths before QA |
| Hourly autonomy | Red | Timer disabled after a timed-out cycle |
| Telegram | Yellow | Integration exists but final event-level path is unverified and disabled |
| Rollback | Yellow | Backups exist; full edition-level promotion still needs hardening |

