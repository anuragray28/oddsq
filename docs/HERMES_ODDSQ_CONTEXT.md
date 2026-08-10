# Hermes OddsQ Production Context

Version: 2026-08-02.1

OddsQ is an event-level prediction-market intelligence newsroom at
`https://oddsq.com`. It turns verified Polymarket and Kalshi movements into a
small, readable public edition. It is not a market inventory, betting product,
generic mover feed, or content farm.

## Live Ownership

- `/usr/bin/python3 /home/ubuntu/pmn/scripts/production_cycle.py` is the only
  hourly production entry point.
- `pmn-cycle.timer` is the only recurring trigger. Never start another cycle
  while `pmn-cycle.service` or the production lock is active.
- `oddsq-telegram-dispatch.timer` delivers one due approved post every five
  minutes. Telegram is downstream of publication and cannot roll back a valid
  website edition.
- The effective service environment uses the Gemini provider cascade. Read the
  live process environment and latest telemetry rather than restoring an old
  model name from historical notes.
- Heisenberg, intelligence memos, local story-detail pages, X, and LinkedIn are
  outside the live server path.

## Deterministic Truth Contract

Python, not an LLM, owns source identity, market and outcome identity,
probability orientation, timestamps, window baselines, direction, volume,
liquidity/depth, lifecycle, deduplication, and publication eligibility.

- Polymarket uses native 1h/24h/7d/30d movement and official same-token CLOB
  history for 6h.
- Kalshi uses official fixed-point prices and same-market history for all
  supported windows. Contract volume and dollar book depth remain different
  units and are never relabeled as Polymarket dollar liquidity.
- Equivalent cross-venue propositions are never averaged or merged. Exact
  deterministic identity can suppress the weaker duplicate; otherwise each
  venue remains a separate market with its own source, URL, values, and logo.
- Closed, resolved, expired, stale, malformed, ordinary live-match, token
  launch, NFT, airdrop, FDV, and personal post-count markets cannot reach any
  public surface.

## Editorial Contract

Every headline must make sense without opening the source market.

- Name the complete subject and exact outcome.
- Preserve an explicit source deadline in the headline.
- Use sentence case, digits for dates and quantities, and `$` for USD values.
- State the repricing naturally. Do not append the already visible movement
  window or leave a dangling word such as `over`, `by`, or `during`.
- Never start with `Market`, `Markets`, or a raw `Will ...?` question.
- Never use `Thin support`, `Strong consensus`, `Pricing skepticism`, `New
  market`, `First read`, repeated jump/collapse templates, invented causality,
  or unsupported numbers.
- One useful runner-up is the maximum supporting competitor context.
- Copy that fails deterministic facts or independent editorial review is
  repaired within the bounded budget or omitted. It is never replaced by weak
  filler.

Active prompt contracts are under `prompts/v5/<section>/v1.json`. Change the
contract version whenever its instructions change so stale editorial cache rows
cannot silently reuse obsolete copy.

## Public Surfaces

- Top Story comes only from 1h, 6h, or 24h, excludes crypto, and remains present
  in its native window. Its rank is 70% venue-native activity and 30% freshness.
  Prefer a move of at least 20 points and strong activity; when no candidate
  clears the preferred gate, use the strongest valid 24h story rather than an
  empty hero.
- Certain News contains active, unresolved, premium non-live-sports contracts
  from 80% through below 99%, preferring deadlines within 60 days and widening
  only to 90 days. The panel contains exactly the best three when available;
  the ticker may contain up to 15 additional, nonduplicated items.
- New Unpriced Events contains three meaningful non-crypto events when
  available, preferring listings from the last 24 hours and widening to 72
  hours only to fill a genuine gap. Labels are complete event propositions and
  never display probability.
- Asset Price Odds are Polymarket-derived, refreshed daily, tied to a fresh spot
  reference, and show direction relative to that reference.
- Home and View All pages expose the same canonical window objects. A lead is
  not a second story, and the same exact market/window cannot appear twice in a
  window.

## Lifecycle

Stories survive hourly refreshes until their evidence or lifecycle says they
should change. A fresh run must not replace the whole page.

- 1h stories: 24-hour normal TTL.
- 6h stories: 48-hour normal TTL.
- 24h stories: 72-hour normal TTL.
- 7d stories: 7-day normal TTL.
- 30d stories: 30-day normal TTL.

Within its TTL, refresh a story's values and rewrite only when the new evidence
materially changes the angle. Remove it immediately when its contract closes,
resolves, passes its real-world deadline, becomes stale, or fails safety. At TTL
expiry, retain it only when fresh evidence independently qualifies again.
Identity is exact venue + market + outcome + movement window.

## Telegram

Only published stories moving at least 15 absolute points are broadcast. The
message is two lines, deterministic, source-aware, and generated without an
extra LLM call:

```text
24H Kalshi:
Chances of <complete outcome> fell from 86% to 34%.
```

Use `Polymarket` or `Kalshi` from the approved story's source. Never hard-code
Polymarket for a Kalshi item, add duplicate source labels, replay an identity-only
migration, or queue unpublished copy.

## Publication and Health

Every cycle builds an immutable candidate outside public paths, validates it,
and atomically switches `out/current` only after a 10/10 public pass. Failure
retains the last known-good release.

`out/current/operator/current_health.json` is the canonical release health
artifact. Probability drift compares only a current-state row that is at least
as new as the card's own evidence; newer public evidence is reported separately
and is not a false mismatch.

### Verified production checkpoint: 2026-08-03

- Release `20260803T040015Z` is live after a normal scheduled cycle.
- Public QA passed `10.0/10.0` with `49` items checked, no risks, and
  `safe_to_publish=yes`.
- The frontend contract passed with `11` DOM IDs checked. The removed category
  filter is no longer treated as a required public element.
- The release retained the existing inventory while publishing `8` new stories
  and updating `6`; `86` stories were carried forward by lifecycle memory.
- Polymarket and Kalshi were both collected and normalized. The live release
  contains the Kalshi source badge and source-aware venue treatment.
- Telegram dispatch delivered current Polymarket posts as message IDs `442` and
  `443`; the dispatcher timer and hourly cycle timer are active. The subsequent
  `05:00` run exposed one Kalshi post with a Polymarket header (message `444`);
  the source-attribution patch now resolves venue from stable identity and adds
  a quality-gate rejection for mismatched source labels or URL hosts.
- Remote disk usage after bounded cleanup is approximately `41%` with about
  `35 GB` free. Validation clones, stale candidates, and obsolete code copies
  were pruned without touching the hot database, active stories, or current
  release.

### Carry-forward evidence review

The carry-forward check now proves each older visible frame against the exact
`market_window_scan_ledger` row: venue-normalized market ID, window, evidence
timestamp, current probability, previous probability, and delta must all match.
An exact match is classified as valid retained evidence and counted separately
from live-state drift. A missing or inconsistent complete frame remains a
mismatch and adds `public_evidence_unverified` to health risks. Never repair a
retained card by replacing only `current_probability`; that creates an invented
movement frame. A card is refreshed or rewritten only when a complete replacement
window frame exists.

### Source attribution contract

Social evidence must resolve venue in this order: stable market ID prefix,
explicit story source, then source URL host. A Kalshi market must never produce
Polymarket Telegram text, evidence metadata, or a Polymarket URL validation
result. The queue remains one-way and does not replay an already sent post merely
because a historical message was corrected.

### Gamma failure recovery: 2026-08-03

The scheduled `06:00 UTC` cycle reached normalization but Polymarket Gamma
returned HTTP 403 after a partial keyset traversal. The public release stayed
on the last known-good `05:00 UTC` edition and no publication was attempted.
The recovery patch adds bounded five-attempt exponential backoff to Gamma
requests and source-scoped SQLite savepoints so a failed traversal rolls back
partial rows without touching successful sibling sources or public state.
The next scheduled cycle is the acceptance test; never run a manual overlap.

The `07:00 UTC` acceptance cycle completed in `2372.05s` and promoted
`20260803T070015Z`. Public QA passed `10/10` on `45` checks, source health was
healthy for both venues, the current release contained `3/9/3/9/9` cards for
the `1h/6h/24h/7d/30d` windows, and probability reconciliation reported zero
mismatches with 11 exact carry-forward frames. The Telegram queue correctly
sent zero new items because 23 candidates were duplicates and 9 were below
the 15-point gate. A one-time explicit remediation also corrected all 29
historical Kalshi Telegram/evidence labels; future queue output is protected by
the source-aware quality gate.

## Storage and Resource Budget

- `pmn-live.db` is the hot SQLite database. The managed MySQL database is a
  durable archive, not a replacement for the hourly hot path.
- Keep three immutable releases and bounded candidate diagnostics.
- Failed validation database clones are disposable diagnostics and must be
  pruned automatically after six hours. Retain one only when explicitly needed
  for an active investigation.
- Never keep full rejected scan universes merely for convenience; official APIs
  remain the source for future rescans.
- Stay below the systemd memory limit, preserve swap headroom, and fail closed
  rather than start overlapping work.

Before operating OddsQ, read this file, `PMN_NEWS_LIFECYCLE_POLICY.md`, and the
latest production, QA, health, and Telegram delivery artifacts. After an
accepted production change, update this context and `config/hermes/MEMORY.md`.
