# OddsQ Production Handoff - 2026-07-11

Read `docs/OWNER_CORE.md` first. The owner's original words remain the highest-priority source. This file records verified operational changes and does not replace the owner transcript.

## What Hermes Knew Before This Handoff

Hermes's durable memory already knew that:

- PMN is a prediction-market newsroom and Python is the deterministic evidence engine.
- Hermes is the editor-in-chief, curator, engineering reviewer, and public quality gate.
- Stories should be understood at event level, not as isolated market branches.
- Public surfaces require strong headlines, correct source links, durable standards, and 9/10 or better QA.
- Owner feedback and `docs/OWNER_CORE.md` outrank rewritten wrappers.
- Generated images must remain disabled until the owner explicitly enables them.
- The VPS public IP had moved to `3.6.87.128` and raw IP links should not be treated as canonical.
- Telegram social queue infrastructure existed, but live send remained gated.

## What Changed During The Last Five Days

### Editorial provider change - 2026-07-12

- Hermes now uses the Kimi Coding Plan for OddsQ editorial work:
  provider `kimi-coding`, model `kimi-k2.7-code`, medium reasoning effort.
- The Kimi key is stored only in Hermes' private environment file. It must
  never be copied into PMN source code, public artifacts, logs, prompts, or
  reports.
- Every PMN cycle makes one bounded batch request. A provider error must be
  visible in token/operations telemetry and use grounded deterministic copy;
  it must not create hidden per-story retries.
- The launch process remains paused until the first Kimi-backed cycle passes
  source, public QA, and archive checks.

### Product identity and public routing

- The public product is now branded **OddsQ**, while its description remains Prediction Market Intelligence.
- The canonical public domain is `https://oddsq.com`; raw IP and `index.html` URLs are not canonical public links.
- Frontend routing, source links, and story links must preserve clean public URLs.

### Runtime and storage

- The hot operational database remains SQLite at `/home/ubuntu/pmn/pmn-live.db` for predictable cycle latency.
- A Lightsail MySQL 8.4 database is configured as a durable archive. It is an archive, not the hot-path source of truth.
- The production cycle is hourly. Heisenberg ingestion runs separately in background batches to avoid blocking the publisher or exhausting provider limits.
- Social publishing and generated images are not part of the current launch verification. Do not enable either implicitly.

### Canonical truth contract

- The latest Polymarket Gamma snapshot is the canonical current probability, volume, liquidity, active/closed state, and identity source.
- Local snapshots are the preferred baseline for 1h, 8h, and 24h windows when an adequately timed snapshot exists.
- Gamma weekly/monthly fields are preferred for 7d/30d activity and can provide long-window movement where the source exposes it.
- Heisenberg supplies missing historical baselines and verification. It must never overwrite the current Gamma probability with an old final candle.
- A refreshed `checked_at` timestamp does not make old evidence fresh. `evidence_observed_at` and `baseline_observed_at` must be checked independently.

### Incident found on 2026-07-11

- Public cards displayed stale probabilities because old Heisenberg candles were treated as current prices.
- Example: Mitch McConnell resignation displayed 69%, while current Gamma and the latest local snapshot were 49.5%.
- Example: Toy Story 5 displayed 6.5%, while current Gamma and the latest local snapshot were 7.85%.
- Some market-specific Heisenberg candles stopped on 2026-06-29, but their state rows kept receiving new `checked_at` values.
- The Heisenberg queue prioritized high-priority recurring jobs before overdue work, which allowed lower-priority markets to starve.
- Old market rows could retain slug-shaped `source_market_id` values because the upsert did not refresh that column.

### Corrections implemented

- Lifecycle evidence is rejected when its actual evidence timestamp is stale, even when `checked_at` is recent.
- Every movement is rebased to the latest Gamma snapshot before it enters the compatibility ledger.
- The public belief-shift selector independently rebases to the latest snapshot and recomputes the delta as a second safety barrier.
- Heisenberg variation computation uses Gamma/local snapshot as current and Heisenberg only as historical baseline.
- Queue ordering is oldest-due first, then priority, preventing indefinite starvation.
- Market upserts refresh `source_market_id` when better numeric identity arrives.
- The frontend ticker now has two explicit identical sequences for seamless continuous motion and no hover pause.
- Top Story no longer shows the redundant context paragraph or the overlapping conviction trajectory block.

### Continuous operations evidence

- `out/operator/operations_status.json` is the latest machine-readable state.
- `out/operator/operations_history.jsonl` is append-only cycle and heartbeat history.
- `docs/ODDSQ_OPERATIONS_STATUS.md` is the latest human-readable status.
- The tracker records source freshness, per-window evidence age and candidate counts, public row counts, queue backlog/age, stage errors, QA, MySQL archive result, timing, and public-vs-latest-snapshot drift.
- Any public probability drift above 0.5 points is a production risk and must be investigated before claiming healthy operation.

## Mandatory Hermes Operating Rules

1. Read `docs/OWNER_CORE.md`, this handoff, and `docs/ODDSQ_OPERATIONS_STATUS.md` before production editorial or engineering work.
2. Never describe old Heisenberg evidence as current merely because a job ran recently.
3. Never publish expired, closed, archived, or stale-market stories.
4. Preserve market ID, event ID, token ID, canonical market URL, and canonical event URL through the entire pipeline.
5. Use event siblings to explain the event, but do not claim a sibling moved unless movement evidence exists for that sibling.
6. Headlines should communicate subject, outcome, direction, and relevant context in no more than 15-16 words for story cards; ticker text should be meaningful in roughly 4-7 words.
7. Do not use repetitive generic `odds surge` / `odds collapse` wording when a clearer event-specific sentence is possible.
8. Do not weaken owner movement, volume, liquidity, or lifecycle gates silently. Record any proposed policy change for owner review.
9. Do not enable image generation or social posting during this launch verification.
10. Do not declare the system healthy when the operations tracker reports probability drift, stale source data, queue starvation, dead jobs, stage errors, or rejected public QA.

## Launch Verification Sequence

1. Fetch and normalize the full configured active Polymarket universe.
2. Confirm latest snapshot age and market/event/token identity.
3. Run lifecycle using local current truth and historical baselines.
4. Confirm candidate counts and rejection reasons for every official window.
5. Build event packets, curate, write, and publish.
6. Run deterministic public QA.
7. Compare every displayed probability with the latest snapshot.
8. Verify story/source URL parity and frontend rendering.
9. Confirm MySQL archive result.
10. Read the operations status. Restore autonomous timers only when there are no critical risks.

## Final V5 production memory — 2026-07-18

This section supersedes older launch-paused and Heisenberg-dependent statements above.

- Production data is Polymarket-only for 1h, 6h, 24h, 7d, and 30d. Heisenberg is retired, inactive, and must remain outside the dependency graph.
- The primary editorial runtime is Hermes with `openai-codex / gpt-5.6-luna`; the writer and independent judge must both pass. Public deterministic fallback is forbidden.
- Kalshi is namespaced and shadow-only until exact proposition, outcome, deadline, and resolution-rule equivalence is proven.
- Final cadence hardening commit is `228be9b3`; the launch closure sequence began at `e40b4e96`.
- The verified release is `20260718T123208Z`; its recoverable predecessor is `20260718T115420Z`.
- Final tests: 618 passed, 1 skipped, 1 dependency warning, 27 subtests; focused public-surface tests: 90 passed.
- Public QA: pass, safe=yes, score 10.0, no risks or warnings.
- Nine public stories were provider-authored and judge-approved; zero deterministic public stories were published.
- Backend-owned lead, Certain News, New Markets, and window rails must never be rebuilt from raw browser signals.
- Dedicated timeframe pages include the lead when it belongs to that exact window and use one cache-busted `window.js` version.
- Rollback was proven in both directions between the final and prior release.
- Telegram exact-edition dispatch was proven with message ID 10; immediate repeat was blocked by the five-minute cadence.
- Production and Telegram timers are enabled and survive reboot. The production timer path was observed invoking the service at 2026-07-18 11:54:20 UTC.
- Production schedules one hour from service activation; Telegram schedules five minutes after dispatcher inactivity. Do not restore calendar-based cadence.
- Telegram social QA permits a literal 50% majority benchmark only when its direction agrees with the verified current probability; unsupported percentages remain blocked.
- X, LinkedIn, and image generation remain disabled.

Read `docs/ODDSQ_V5_PRODUCTION_RUNBOOK.md`, `docs/ODDSQ_V5_REQUIREMENT_COMPLETION_MATRIX.md`, and `docs/ODDSQ_V5_FINAL_SCORECARD.md` before changing production behavior.
