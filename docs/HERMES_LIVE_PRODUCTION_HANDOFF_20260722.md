# OddsQ Live Production Handoff

Date: 2026-07-22
Status: live continuous production

## Authoritative state

- Repository: `/home/ubuntu/pmn`
- Current release: `/home/ubuntu/pmn/out/releases/20260722T023141Z`
- Current public pointer: `/home/ubuntu/pmn/out/current`
- Previous rollback release: `/home/ubuntu/pmn/out/releases/20260718T123208Z`
- Latest QA: `/home/ubuntu/pmn/out/releases/20260722T023141Z/operator/public_qa_latest.json`
- Latest operations record: `/home/ubuntu/pmn/out/operator/production_cycle_latest.json`

The July 22 production cycle completed through the exact systemd service path and promoted atomically. It collected 68,941 Polymarket markets, used all active windows (`1h`, `6h`, `24h`, `7d`, `30d`), published 10 provider-backed stories, and passed public QA with score 10.0/10, no risks, and no warnings. The complete active suite is 625 passed, 1 skipped, 1 warning, with 27 subtests passed.

## Runtime contract

The deterministic system owns market discovery, lifecycle, probability, movement, volume, liquidity, timestamps, event identity, sibling context, deduplication, eligibility, and publication safety. Hermes owns editorial selection and concise copy only. The effective writer and independent judge are `openai-codex` with model `gpt-5.6-luna`; fallback is disabled. Never silently use a different provider or claim a Kimi run when the runtime reports Codex/Luna.

## 2026-07-22: Reader-context editorial contract

The writer and independent judge now use `openai-codex / gpt-5.6-terra` with Hermes high reasoning. A readiness request returned `READY` before the configuration change. Every public `headline`, `cardHeadline`, and `tickerLabel` must retain the primary named subject from the exact Polymarket question. A card such as `Leadership change by June 30...` is rejected because it hides `Iran`; the acceptable form names Iran and the specific outcome. The UI applies the same rule defensively: if a stored card drops the named subject, it displays the complete approved headline instead. Window labels are UI context and must not be repeated in public copy. Certain News and New Markets remain plain propositions with no meta-prefixes.

### Terra memory guard

Terra high-reasoning execution must use one editorial candidate per writer or judge request, a 16 KiB prompt cap, and one batch attempt. The production systemd drop-in sets `MemoryHigh=850M` and `MemoryMax=1200M`. If a provider or generation regression exceeds this envelope, the cycle must fail closed, preserve the existing edition, record the reason, and recover on the next hour. Do not raise the limits merely to complete an oversized batch.

The pipeline is:

```text
Polymarket cursor collection
-> normalization and lifecycle checks
-> native 1h/24h/7d/30d evidence
-> official Polymarket CLOB 6h evidence
-> event and sibling packet construction
-> ranking, deduplication, and section allocation
-> Hermes/Luna writing and independent judging
-> factual and public QA
-> atomic edition promotion
-> Telegram queue
-> five-minute paced Telegram dispatch
```

Heisenberg is fully outside the production path. Its service and timer are
inactive, and every production cycle must report `heisenberg_requests=0`.
X and LinkedIn publishing are disabled.

## Public contract

The public product is the homepage plus View All window pages. The old local
intelligence memo and story-detail pages are retired. Do not generate or
require `api/v1/stories.json`, a `stories/` directory, or local story URLs.
The active compatibility route `/8h` redirects to `/6h`.

Telegram is a downstream copy of approved website stories, not a second
editorial filter. Each website-qualified story should be queued after a
successful promotion. Telegram text has exactly two non-empty lines, preserves
the approved website headline on line one, includes verified movement or
probability on line two, ends with `on Polymarket`, contains no URL, and is
paced at least five minutes apart. A missing local OddsQ story URL is valid for
this Telegram-only contract. Source Polymarket URL, numeric fidelity, duplicate
checks, and forbidden-certainty checks remain mandatory.

## Services and operations

```text
sudo systemctl status pmn-cycle.timer
sudo systemctl list-timers pmn-cycle.timer
sudo systemctl status pmn-cycle.service
sudo journalctl -u pmn-cycle.service -n 200 --no-pager
sudo systemctl status oddsq-telegram-dispatch.timer
sudo journalctl -u oddsq-telegram-dispatch.service -n 100 --no-pager
cat /home/ubuntu/pmn/out/operator/production_cycle_latest.json
```

The production timer is enabled and runs hourly. The Telegram dispatcher is
enabled and runs every five minutes. Do not launch a second overlapping cycle.
The service is a oneshot process under user `ubuntu`; the timer survives SSH,
terminal, coding-session, and VPS restarts.

## Failure and rollback

Candidate generation and public promotion are separate. A failed cycle must
leave `/home/ubuntu/pmn/out/current` unchanged, record the earliest failure,
and allow the next hourly attempt to recover. To inspect the current pointer:

```text
readlink -f /home/ubuntu/pmn/out/current
```

To pause safely:

```text
sudo systemctl disable --now pmn-cycle.timer
```

To resume safely:

```text
sudo systemctl enable --now pmn-cycle.timer
```

Do not manually copy generated files over `out/current`. Rollback must use the
release pointer mechanism and preserve the current database and diagnostics.
Never expose provider, database, or Telegram credentials in logs, prompts, or
documentation.

## 2026-07-22 headline and lifecycle correction

The public copy contract is now explicit and applies to every hourly cycle:

- Certain News must state the event plainly. Do not emit labels such as
  `Thin support`, `Pricing skepticism`, `Market consensus`, or `Strong
  consensus`. Use the subject, what the market says about it, and a deadline
  when the question has one. For example: `Israel and Indonesia normalize
  relations by end of 2026` or `OpenAI IPO before 2027`.
- New Unpriced Markets must not repeat `New market` or `Unpriced market` in
  each headline. The section label already supplies that context.
- Top Story, window cards, and the live ticker must name the subject and state
  what changed in plain language. Never append `in one hour`, `over six hours`,
  `over 24 hours`, `over seven days`, or `over 30 days`; the surrounding
  section already labels the window. Include a probability comparison when it
  makes the move understandable, and use event context rather than a branch
  name alone.
- A deterministic fallback must still be readable and specific. A bare
  `softens`, `strengthens`, `jumps`, or `falls` headline is not acceptable;
  include the meaningful probability or comparison, for example `Mitch
  McConnell resignation loses support, now at 50%`.

Story retention is lifecycle-based, not “replace everything every hour”. The
active clocks are 1h = 24 hours, 6h = 48 hours, 24h = 72 hours, 7d = 168
hours, and 30d = 720 hours. A story remains public until its authoritative
`expires_at`; if an older record lacks that field, derive it once from its
valid story timestamp and the window TTL. An hourly run may update an existing
story when its evidence changes, may add newly qualified stories, and must
archive only stories whose lifecycle clock is expired or whose market is no
longer valid. A generic age guard must not override a valid future expiry.

The next cycle must inspect the rendered public JSON for forbidden framing
prefixes, redundant timeframe suffixes, branch-only headlines, and stale
records. Keep the public edition unchanged if any of those checks or public QA
fails; record the failure and let the next timer-owned cycle retry.

## 2026-07-22 verification checkpoint

- The first post-fix cycle at `20260722T085912Z` failed safely at public QA
  because the Certain News ticker for a Prime Minister market exceeded the
  compact-copy contract. Its public release was not promoted.
- The repair added an event-aware Prime Minister phrasing rule and bounded the
  certainty ticker to seven words. The focused special-surface/headline suite
  passed 81 tests and 10 subtests; the complete active suite passed 628 tests,
  skipped one test, and passed 27 subtests with one existing Requests warning.
- The next fresh cycle at `20260722T093638Z` completed and published
  successfully. It collected 68,719 Polymarket markets, used zero Heisenberg
  requests, passed public QA at 10.0/10.0 with no risks or warnings, and
  promoted `/home/ubuntu/pmn/out/releases/20260722T093638Z`.
- The verified public payload contains three Certain News rows and three New
  Unpriced Market rows. The public wording audit found zero forbidden framing
  prefixes, zero `New market:` labels, and zero redundant timeframe suffixes.
- The release retained lifecycle state correctly: one existing story was
  refreshed, four updated, six published new, and three carried forward.
- There are now six successful published cycles and fifteen failed cycles in
  the recorded history. Failed cycles retained the last good edition.
- `pmn-cycle.timer` is enabled and active; the next scheduled execution is
  hourly. The Telegram dispatcher timer is enabled and active with the
  five-minute spacing rule. X and LinkedIn remain disabled.

## Final Terra verification — 2026-07-22

- Published release: `20260722T142417Z` after a complete Polymarket-only production cycle.
- Writer and judge: `openai-codex/gpt-5.6-terra`; Hermes reasoning remains high.
- Public cards must retain the named market subject. Do not publish generic labels such as `Leadership change` when the question is about Iran.
- Memory hardening: current-market reads exclude archived `raw_json` blobs; Certain News and New Markets stream/filter candidates rather than materializing the full market universe.
- The current public product has homepage plus View All surfaces only. No intelligence memo/article-detail route may be regenerated.
- Telegram queue is enabled after an approved edition; live delivery remains disabled in this VPS service. Social/X/LinkedIn remain disabled.
- `pmn-cycle.timer` is enabled and active. Do not run overlapping manual cycles.
