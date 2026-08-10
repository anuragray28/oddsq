# OddsQ V5 Architecture Decision Record

## ADR-001: Preserve the product, replace the intelligence core incrementally

- Current: monolithic hourly cycle with several useful repaired modules.
- Problem: full rewrite risks losing frontend contracts and known-good safety work.
- Decision: migrate by bounded stages behind stable payload adapters.
- Alternative rejected: greenfield rewrite.
- Rollback: restore the pre-V5 source archive/edition and Git reference.

## ADR-002: Separate current state from historical observations

- Current: most stages derive latest state by grouping a 1.7M-row archive.
- Decision: `market_current_state` is the hot one-row-per-market ledger; append history is selective and rollups own long-term analytics.
- Invariant: every valid market is evaluated; selective history retention must not remove it from current evaluation.
- Migration: create table/index, backfill from latest snapshot once, then monotonic upsert each cycle.
- Verification: query-plan, row parity, stale-retry test, cycle timing, memory, and archive integrity.

## ADR-003: Venue-specific adapters plus canonical event intelligence

- Current: normalized market rows flatten important venue hierarchy.
- Decision: preserve venue, venue series/event/market/proposition identity, then map into canonical real-world event/proposition entities.
- Mapping classes: exact equivalent, related proposition, mutually exclusive,
  confirming context, contradicting context, and unrelated.
- Rule: only exact mappings support direct price disagreement claims.
- Rollback: run Kalshi in shadow mode without public allocation until parity and mapping gates pass.

## ADR-004: Official venue sources own facts

- Polymarket: Gamma for discovery/metadata, CLOB for orderbook/prices/history, Data API only for relevant analytics.
- Kalshi: official Exchange REST/WS, fixed-point dollar/count fields, events/markets/series/candlesticks.
- Heisenberg: dormant enrichment/rollback code only, disabled from production.
- Rule: provider failures are explicit health failures, never zero activity.

## ADR-005: Dynamic monitoring tiers

- Adopt from Tremor: hot/warm/cold prioritization and materialized current scores.
- Do not copy: Tremor's obsolete offset collector, fixed single-venue assumptions, or weak error termination.
- OddsQ tiers: ultra-hot, hot, warm, cold, dormant based on activity, proximity, volatility, liquidity, editorial relevance, and recent signals.
- Full discovery remains periodic; tiering changes update cadence, not whether a market exists.

## ADR-006: Event story is the public unit

- Current: market signal is often the public unit.
- Decision: one event story owns one or more evidence-backed moved branches and contextual siblings.
- Exact event identity first; canonical mapping second; bounded fuzzy context last.
- Dedupe runs at market, proposition, event-story, surface, and edition scopes.

## ADR-007: AI is a fail-closed editorial service

- Deterministic code supplies immutable facts and permitted claims.
- AI selects angle, importance, section, headline, summary, and body through structured output.
- Rejected/unavailable AI output does not become generic filler.
- Provider adapter records provider/model/reasoning, latency, usage, rejection, and evidence fingerprint.
- Cached copy is reusable only when the evidence fingerprint and lifecycle remain valid.

## ADR-008: Candidate editions and atomic promotion

- Current backup/restore is useful but public paths are mutated during generation.
- Decision: write all candidate artifacts beneath a cycle-scoped staging directory, validate there, then promote one edition pointer/symlink atomically.
- Public Nginx root reads only the current approved release.
- Failure leaves the current release untouched.

## ADR-009: SQLite hot path, MySQL durable archive

- Keep SQLite for low-latency single-VPS current state and cycle transactions.
- Keep managed MySQL as an asynchronous durable archive until a separate measured migration proves otherwise.
- Database CPU is not treated as free application compute.
- No production correctness may depend on archive catch-up.

## ADR-010: Quality gates are semantic and rendered

- Structural JSON checks are necessary but insufficient.
- Editorial gate scores event coherence, factual/numeric accuracy, naturalness, value, duplication, venue clarity, and unsupported claims.
- Visual gate inspects rendered output across required viewports and states.
- The scorecard records evidence and cannot self-assign Green from one successful run.
