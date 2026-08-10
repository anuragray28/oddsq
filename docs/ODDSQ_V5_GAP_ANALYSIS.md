# OddsQ V5 Gap Analysis

## Launch-blocking

1. **Archive-wide current-state queries**: production timed out after two hours; `market_current_state` is absent on the VPS.
2. **Weak editorial output**: malformed/mechanical stories are publicly visible.
3. **QA false positive**: current public QA passed content the reader audit rated Red.
4. **Non-atomic candidate generation**: unapproved files are written to public paths before final promotion.
5. **No successful current production cycle**: hourly timer is disabled.
6. **Provider/model mismatch**: deployed service uses Luna while stale docs claim Kimi; V5 must use an explicit tested provider configuration and fail closed.
7. **Event-level dedupe failure**: related participant/branch markets can occupy several public cards.

## Critical

1. Kalshi collector disables TLS verification, truncates traversal, and swallows failures.
2. No canonical cross-venue event/proposition/mapping model.
3. Asset Odds range selection can misrepresent the distribution.
4. Public payload/API artifacts are excessively large.
5. Telegram final approved-edition path is disabled and not recently validated.
6. Stale/contradictory operator documents can mislead the next agent.

## High

1. No dynamic monitoring-tier persistence or scheduler.
2. No formal event-story object owning multiple moved branches.
3. No calibrated A-grade editorial score persisted with rejection reasons.
4. No rendered visual QA integrated into the launch gate.
5. No cross-venue exact-match disagreement signal.
6. Current HTTP helper does not expose status/latency/retry metrics or honor provider-specific throttling.
7. Rollups are empty despite a multi-gigabyte snapshot archive.

## Medium

1. Frontend placeholders make empty windows look broken rather than intentionally curated.
2. Source badges are single-venue-oriented.
3. About/methodology pages do not yet explain multi-venue/event-level intelligence.
4. No maintained editorial regression corpus tied to owner-approved examples.
5. No independent mapping review workflow for low-confidence canonical matches.

## Low / optional

1. WebSocket ingestion after REST shadow mode is stable.
2. Lightweight local classifier experiments for event mapping or quality filtering.
3. Wallet/social enrichment after the official-data core is Green.
4. Event pages and comparative venue charts after payload contracts are stable.
5. Event-level share cards after Telegram text delivery is proven.

