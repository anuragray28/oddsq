# OddsQ Production Correctness Rebuild - 2026-07-12

## Purpose

This is the launch record for the production rebuild. It captures the fixes
required before OddsQ can return to an hourly autonomous cycle. The owner's
raw instructions in `docs/OWNER_CORE.md` remain the primary source of truth.

## Launch Contract

- Source of current market truth: Polymarket Gamma.
- Current product scope: Polymarket only.
- Editorial provider: Hermes with Kimi Coding Plan, model `kimi-k2.7-code`.
- Reasoning effort: medium.
- Editorial cadence: one bounded Kimi batch in each hourly PMN cycle.
- Heisenberg: disabled in the active production dependency graph. The old
  implementation and historical cache are retained only for rollback.
- Social publishing: disabled.
- Image generation: disabled.
- Public cards: source CTA only. No local memo/article routes.
- Automation: remains paused until this report records a verified first cycle.

## Root Causes Found

### Incomplete market universe

The old Gamma collector used offset pagination and stopped at 2,100 records
when Gamma rejected a later offset. The failure was treated as a complete
fetch, which starved every downstream window and made the website appear to
have no legitimate candidates.

The repaired collector uses keyset pagination, requires an explicit complete
feed result before stale reconciliation, retains event/market identity, and
supports the current active universe size.

### Stale historical evidence presented as current

Some old Heisenberg candles were being refreshed by check time rather than by
their actual evidence time. This allowed old probabilities to appear current.

The repair rebases every public candidate to the latest Gamma snapshot,
rejects stale evidence timestamps, preserves Heisenberg as a historical
baseline only, and uses a due-first queue at one request per second.

### Editorial writing was overwritten after generation

Three separate layers could turn a meaningful writer headline back into a
mechanical sentence such as `odds jump from X to Y`:

1. the deterministic fallback used narrow templates;
2. the article-context pass overwrote a valid writer headline;
3. frontend hydration required a visible probability pair before preserving
   a headline.

The corrected contract keeps a validated 7-16 word editorial headline,
places probability, delta, volume, and liquidity in the rendered metrics and
subtitle, and only falls back when the AI response fails a strict evidence
and surface check.

### Archive could fall behind the hot database

The MySQL archive copied a fixed small batch even when a full Polymarket scan
created far more rows. SQLite retention could then remove data before the
archive had caught up.

The repair archives only owner-eligible high-value snapshot rows, catches up
in bounded batches, and refuses hot-store pruning unless archive catch-up is
confirmed.

## Current Editorial Flow

```mermaid
flowchart LR
    A[Polymarket Gamma\ncurrent market/event truth] --> B[Normalize + SQLite snapshots]
    B --> C[Movement evidence\nGamma native 1h/24h/7d/30d + CLOB 6h]
    C --> D[Event packet\nexact branch + sibling context]
    D --> E[Kimi batch curation\nheadline, card, ticker, briefing]
    E --> F[Evidence + editorial quality gate]
    F -->|pass| G[Public payload\nhomepage, windows, ticker, asset rail]
    F -->|provider/error fallback| R[Deterministic grounded copy]
    R --> F
    G --> Q[Public QA + operations tracker]
    Q --> M[SQLite hot state + MySQL archive]
```

## Kimi Editorial Gate

Kimi receives one compact batch of independently selected event packets. Each
packet includes only the exact moved branch, its event identity, a bounded
list of sibling branches for context, and the exact movement evidence.

Kimi output is rejected unless it:

- returns valid structured JSON;
- has a declarative 8-16 word headline;
- names a subject and outcome instead of a bare `odds surge/collapse`;
- does not invent a cause, source, or certainty;
- preserves current probability, prior probability, delta, relevant-window
  volume, and liquidity in the subtitle/body;
- satisfies the public quality gate.

Provider failure does not take the website down. The deterministic writer
produces a bounded, evidence-preserving headline such as:

`Mitch McConnell resignation outlook weakens after a 24-hour repricing`

The raw probability movement remains displayed in the card metrics and
subtitle, where it is readable without making the headline repetitive.

## Release Checks

Before enabling timers, all of the following must pass:

1. Full keyset Polymarket fetch is complete, not truncated.
2. Every public row has current Gamma probability and a valid Polymarket URL.
3. Window candidates use relevant-window volume and owner liquidity gates.
4. Kimi batch succeeds or the explicit deterministic fallback is recorded.
5. No obsolete local story routes are present in public payloads.
6. Public QA has no risks and scores at least 9/10.
7. Operations tracker records fetch completeness, evidence age, candidate
   counts, provider usage, Kimi outcome, archive state, and error state.
8. MySQL archive reports caught up before any hot-store pruning.
9. Frontend shows fixed 3-primary plus 5-continuation cards for each official
   window when that many qualifying markets exist.
10. Nginx, database, timers, and disk headroom are healthy.

## Verification Status

- Local full automated suite: passed, with Windows-only POSIX permission
  checks intentionally skipped.
- Kimi provider authentication: verified on the VPS with a minimal response.
- Production code deployment: pending at time of this document creation.
- First Kimi-backed production cycle: pending.
- Hourly timers: intentionally paused until the first cycle and public QA
  complete successfully.

## Operational Artifacts

- Machine status: `out/operator/operations_status.json`
- Append-only history: `out/operator/operations_history.jsonl`
- Public QA: `out/operator/public_qa_latest.json`
- Latest cycle: `out/jobs/latest_cycle.json`
- Human status: `docs/ODDSQ_OPERATIONS_STATUS.md`
- Owner and operator context: `docs/OWNER_CORE.md` and
  `docs/HERMES_PRODUCTION_HANDOFF_20260711.md`

## Post-Release Update

After the first controlled Kimi-backed cycle, append:

- fetch count and complete-page proof;
- candidate counts by official window;
- accepted/fallback Kimi count and token telemetry;
- public QA score and risks/warnings;
- MySQL archive catch-up result;
- frontend and source-link verification;
- the exact time hourly automation was enabled.

## Polymarket-only and Six-hour Conversion - 2026-07-12

- Active public windows are `1h`, `6h`, `24h`, `7d`, and `30d`.
- Gamma is the source of current probability, native 1h/24h/7d/30d movement,
  volume, liquidity, market state, market identity, event identity, and sibling
  context.
- The exact 6h baseline is sourced from the official Polymarket CLOB
  `prices-history` endpoint using the moved market's YES token. The cycle fixes
  a single observation timestamp, seeks the closest point to `now - 6h` within
  45 minutes, and records the actual baseline timestamp and error.
- CLOB requests are limited to money-qualified candidates, capped at 160 per
  cycle and four concurrent requests. Missing history is a recorded rejection,
  never a zero move.
- The `market_window_state_pre_6h` table is retained by the additive SQLite
  migration as a rollback backup. Existing production data is not deleted.
- After stable launch, dormant Heisenberg modules, background queue tables, and
  legacy tests may be removed in a separately reviewed cleanup release.
