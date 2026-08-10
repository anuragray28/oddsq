# OddsQ Phase 2 Current Status

Updated: 2026-08-01

## Launch gate

**LAUNCHED. PRODUCTION AND TELEGRAM TIMERS ARE ENABLED.**

The effective production writer is `gemini` / `gemini-3.5-flash-lite`, with
bounded `gemini-3.1-flash-lite` fallback. The independent judge uses
`gemini` / `gemini-3.5-flash-lite`. Public deterministic fallback remains
forbidden.

## Current safe state

- Repository: `/home/ubuntu/pmn`; current Git base is `4eb3c65f4c210a4649ba7724246e869b735c2ff0` with audited production changes deployed in the working tree.
- Public website: `out/current` is the only live atomic release pointer; use the latest operator artifact for the exact edition.
- Production service: idle after a successful timer-owned cycle; command is `python3 scripts/production_cycle.py` under user `ubuntu`.
- `pmn-cycle.timer`: enabled and active, with one-hour start cadence based on service activation.
- Telegram dispatcher timer: enabled and active, with five-minute post-dispatch cadence.
- Heisenberg service/timer: inactive and disabled; successful cycles report zero Heisenberg requests.
- Social X/LinkedIn publishing and image generation: disabled.
- Telegram: canonical dispatch is live and paced at one due post per five-minute dispatcher invocation.
- Cycle lock: absent while the production service is idle; no second agent or launch process is alive.
- Current public QA: pass, safe=yes, score 10.0, with no risks or warnings.
- Current operations tracker: healthy with zero public probability mismatches.
- Lightsail MySQL archive and protected environment loading passed through the production service path.
- Public routes `/`, `/1h`, `/6h`, `/24h`, `/7d`, `/30d`, `/about`, and `/api`: HTTP 200; `/8h` redirects to `/6h`.
- Disk: 58 GB volume with approximately 36 GB available at the 2026-07-30 audit point.

## Verified architecture

- Official active windows: `1h`, `6h`, `24h`, `7d`, `30d`.
- Full market discovery uses Polymarket cursor/keyset traversal, not the old offset cap.
- Native Polymarket fields power 1h/24h/7d/30d.
- Official Polymarket CLOB history powers 6h with exact YES-token identity and bounded concurrency.
- Exact market/event/sibling context is built before editorial writing.
- Production writer configuration is the Gemini cascade stated above; verify it from the live process environment during each launch audit.
- Heisenberg is outside the active import/job graph and every attempted launch recorded zero requests.
- `/8h` and `/window-8h.html` return 301 to `/6h`.

## Test result

- Command: `python3 -m pytest -q`
- Result before the final timer-owned validation: **704 passed, 1 skipped, 1 warning, 27 subtests passed**.
- Warning: one pre-existing RequestsDependencyWarning for system urllib3/chardet versions.
- Latest duration: 18.28 seconds; measured peak test RSS remained approximately 66 MB.
- `pytest.ini` now restricts collection to the active `tests/` tree so archived rollback suites under `backups/` cannot shadow deployed tests.

## Launch attempts and defects found

### 20260713T031009Z

- Deterministic cycle and Kimi completed; public QA reported pass and zero Heisenberg requests.
- Manual rendered audit found same-day expired sports/short-duration markets and a stale Telegram backlog item.
- Candidate preserved at:
  `/home/ubuntu/pmn/backups/rejected_editions/rejected_20260713T031009Z_manual_expiry_telegram`
- Public edition restored from:
  `/home/ubuntu/pmn/backups/editions/pre_20260713T031009Z`

Root causes repaired:

- market deadlines were reduced to dates instead of exact UTC timestamps;
- frontend rows discarded `market_end_date` and lifecycle flags;
- QA did not independently reject expired public items;
- Telegram scheduled historical published rows instead of the exact approved edition.

Repairs:

- exact timestamp comparison with a 60-minute publication safety buffer;
- date-only deadlines remain valid through end-of-day UTC;
- lifecycle metadata propagated to all frontend surfaces;
- public QA blocks expired, closed, or imminently expiring rows;
- Telegram is scoped to current-edition signal IDs and supersedes non-current queued rows;
- Telegram send-time validation uses the current edition;
- production cycles queue Telegram only after QA and leave actual delivery to the dispatcher.

Social cleanup backup:

- `/home/ubuntu/pmn/backups/social_queue_pre_cleanup_20260713T041242Z.json`

### 20260713T041806Z

- Full Polymarket collection, normalization, lifecycle, event context, movement detection, curation, and Kimi writing ran through `pmn-cycle.service`.
- Cycle failed safely before frontend promotion with:
  `Public surfaces contain expired, closed, or imminently expiring markets: 20`.
- Last known-good public edition was retained from:
  `/home/ubuntu/pmn/backups/editions/pre_20260713T041806Z`
- Zero Heisenberg requests; no Telegram post sent; no timer enabled.

Root cause repaired:

- the read-only Asset Odds Gamma supplement replaced curated asset rows but dropped authoritative `endDate`, `active`, `closed`, `archived`, and `acceptingOrders` fields.
- the supplement now preserves those fields and rejects invalid rows before QA.
- a real Gamma preflight returned 15 asset rows, zero invalid rows, zero missing deadlines.

Kimi evidence from the failed run:

- 86 candidates reached Kimi;
- 71 outputs accepted;
- 5 rejected as generic headline templates;
- 1 rejected for headline surface-length violation;
- 9 failed in the final request;
- no AI output from the failed transaction was promoted as public content.

Observed launch resource peak:

- approximately 984 MB RSS on a VPS with 1.91 GB RAM and 2 GB swap;
- no kernel OOM event;
- at least 726 MB memory remained available during the observed peak.

## Backups and rollback

- Base verified backup: `/home/ubuntu/pmn/backups/phase2_pre_launch_20260712T114724Z`
- Pre-Phase-2 execution backup: `/home/ubuntu/pmn/backups/pre_phase2_execution_20260712T125849Z`
- Pre-expiry/social code backup: `/home/ubuntu/pmn/backups/code_pre_expiry_social_20260713`
- Pre-asset-lifecycle code backup: `/home/ubuntu/pmn/backups/code_pre_asset_lifecycle_20260713`
- Per-cycle edition backups: `/home/ubuntu/pmn/backups/editions/pre_<cycle-id>`
- Rollback instructions: `/home/ubuntu/pmn/backups/pre_phase2_execution_20260712T125849Z/ROLLBACK_COMMANDS.md`

Do not erase the database. Edition rollback must restore the complete path set
listed by `scripts/production_cycle.py::edition_paths`.

## Current operating rule

Do not start manual overlapping cycles. The hourly systemd timer is the canonical
trigger. A successful candidate must pass public QA before the atomic pointer
moves; a failed cycle retains the prior release. Keep Heisenberg out of the
public path, keep Kalshi behind its official evidence and overlap gates, keep
X/LinkedIn disabled, and verify Telegram from the exact promoted edition.

## Useful operator commands

```bash
systemctl status pmn-cycle.service pmn-cycle.timer
systemctl list-timers pmn-cycle.timer oddsq-telegram-dispatch.timer
journalctl -u pmn-cycle.service -n 200 --no-pager
journalctl -u oddsq-telegram-dispatch.service -n 100 --no-pager
cat /home/ubuntu/pmn/out/operator/production_cycle_latest.json
cat /home/ubuntu/pmn/out/operator/public_qa_latest.json
```

## 2026-07-16 V17/V18 checkpoint

- Public release pointer remains `/home/ubuntu/pmn/out/releases/bootstrap_pre_atomic_20260716T052839Z`.
- `isolated_20260716T180406Z` completed deterministic collection and candidate generation, then failed safely at the provider-only launch gate: a full GPT-5.6 Luna editorial request received HTTP 429 usage-limit exhaustion. No candidate promotion, Telegram queue/send, X/LinkedIn action, or timer activation occurred.
- V18 repaired the discovered six-hour coverage cap. A read-only audit at `/home/ubuntu/pmn/out/diagnostics/six_hour_full_v18/operator/window_coverage_latest.json` evaluated all 1,345 eligible 6H markets using official Polymarket CLOB history, with 1,345 successes, zero missing/failed requests, 100% coverage, 97 candidate moves, and zero Heisenberg requests.
- The VPS active suite is now 576 passed plus 27 subtests, with one pre-existing Requests dependency warning. Focused lifecycle and special-surface suites passed 19 and 44 tests respectively.
- A transient systemd preflight ran under `ubuntu` with the real protected environment files. It confirmed SQLite, MySQL, Polymarket, Telegram bot/channel, `openai-codex/gpt-5.6-luna`, and disabled social flags without printing credentials.

### Current launch decision

Keep `pmn-cycle.timer` and `oddsq-telegram-dispatch.timer` disabled. Do not publish the V17 deterministic diagnostic candidate. Resume from a fresh provider-backed candidate only after the configured editorial provider has enough capacity for the real batch, then complete rendered QA, atomic promotion, exact-edition Telegram validation, and the timer-path verification sequence.

## 2026-07-18 V5 launch closure

- Final cadence hardening commit: `228be9b3` (launch closure sequence began at `e40b4e96`).
- Verified production release: `/home/ubuntu/pmn/out/releases/20260718T123208Z`.
- Previous recoverable release: `/home/ubuntu/pmn/out/releases/20260718T115420Z`.
- Complete active suite: 618 passed, 1 skipped, 1 dependency warning, 27 subtests.
- Final focused public-surface suite: 90 passed.
- The verified cycle collected 56,887 Polymarket markets, published nine provider-backed and judge-approved stories, used zero deterministic public copy, and made zero Heisenberg requests.
- Public QA passed at 10/10 with no risks or warnings.
- Homepage, all five timeframe pages, `/8h` redirect, desktop, mobile, nine story links, and a representative story page passed rendered/runtime verification.
- Edition rollback was executed to `20260718T115420Z` and restored to `20260718T123208Z`.
- Telegram message ID 10 was delivered through the canonical dispatcher; an immediate second invocation sent zero because the five-minute minimum spacing had not elapsed.
- `pmn-cycle.timer` and `oddsq-telegram-dispatch.timer` are enabled and survive reboot. The production timer invoked `pmn-cycle.service` at 2026-07-18 11:54:20 UTC through the exact autonomous path.
- Final cadence hardening uses one hour from production activation and five minutes after Telegram-dispatch inactivity; no calendar catch-up can queue an early production burst.
- The final social queue has zero `needs_repair` rows; repaired rows restore both delivery and approval state.
- Heisenberg is inactive and outside production. Kalshi remains shadow-only. X and LinkedIn remain disabled.
- No preview unit, port 8080 process, second agent, or launch-blocking P0/P1 issue remains.

The live system is now timer-owned. Operators should use `docs/ODDSQ_V5_PRODUCTION_RUNBOOK.md`; do not manually edit generated JSON or run overlapping cycles.

## 2026-07-26 infrastructure repair and production verification

- Repaired the hourly service environment to load the existing protected Hermes Google credential file. No credential was copied into code or documentation.
- Replaced the hourly SQLite `PRAGMA quick_check` gate with a constant-time read-only schema/core-table readiness check. Full integrity verification remains part of explicit database maintenance and compaction, not every production run.
- Compacted `pmn-live.db` from 4.50 GB to 1.72 GB after a verified off-server backup. Retention removed stale unreferenced signals; published stories and editorial cache rows were preserved. Redundant pre-repair backups were removed only after verification, leaving 19 GB free on the VPS.
- Added machine-readable cycle telemetry, stale-lock-safe ownership checks, and systemd preflight/abort hooks. The service now has a 1.4 GB high-memory threshold and a 1.6 GB hard maximum on the 2 GB VPS. This completed the full provider-backed canary without OOM or a stuck swap state.
- Fixed a lifecycle editorial-gate regression: valid retained provider-authored stories no longer fail comparison against the smaller current-cycle fresh signal set. Focused production/editorial tests passed: 37 passed, 1 existing dependency warning. The full active suite previously passed: 642 passed, 1 skipped, 1 warning, 27 subtests.
- Verified production cycle `20260726T074026Z` completed successfully in 1341.779 seconds, atomically promoted `/home/ubuntu/pmn/out/releases/20260726T074026Z`, passed public QA at 10/10, and recorded zero Heisenberg requests.
- Homepage and the public API endpoints `/api/v1/signals.json`, `/api/v1/live-moves.json`, `/api/v1/intel-feed.json`, and `/data.json` returned HTTP 200 through nginx. The retired detail-page surface remains absent by design.
- `pmn-cycle.timer` is enabled and active with `OnCalendar=hourly`, `Persistent=true`; next execution is 2026-07-26 09:00:00 UTC. `oddsq-telegram-dispatch.timer` is enabled and active. The dispatcher delivered queued current-edition Telegram posts successfully, with zero failures. X and LinkedIn remain disabled.
- Heisenberg ingest timer remains disabled and inactive. The old Heisenberg queue is historical only and does not affect current production health.

### Current operator decision

The site is running continuously through `pmn-cycle.timer`. Do not start manual overlapping cycles. To pause safely: `sudo systemctl disable --now pmn-cycle.timer`. To restart safely: `sudo systemctl restart pmn-cycle.timer`. To inspect the latest outcome: `cat /home/ubuntu/pmn/out/operator/production_cycle_latest.json` and `journalctl -u pmn-cycle.service -n 200 --no-pager`.

## 2026-08-01 Telegram and window UX update

- Production cycle `20260801T060002Z` completed successfully in 2240.985 seconds and atomically promoted `/home/ubuntu/pmn/out/releases/20260801T060002Z`; public HTTPS returned HTTP 200 and Heisenberg requests remained zero.
- Telegram distribution now has an explicit 15 percentage-point absolute movement floor. This applies only to Telegram: website qualification and lifecycle retention are unchanged. Existing queued rows below the floor are withheld instead of being sent.
- New Telegram copy is a short two-line factual contract: `24H POLYMARKET` followed by the market question and the exact verified probability pair. It uses no extra provider request.
- The standalone five-minute dispatcher now treats normal SQLite writer contention as a successful defer to its next interval rather than a failed service. Focused social tests passed 48/48 on the VPS.
- Homepage continuation headers now repeat their exact window label. The View All source layout uses an adaptive card grid, a tighter window hero, and one clear explanatory card rather than artificial filler. These static assets will be included by the next atomic hourly edition; do not edit `out/current` in place.
- Code backup before this update: `/home/ubuntu/pmn/backups/telegram-ux-20260801T0640Z`.

## 2026-08-01 Kalshi shadow validation

- Kalshi remains **shadow-only**. `PMN_KALSHI_SHADOW_ENABLED` and
  `PMN_KALSHI_PUBLIC_ENABLED` both default to `false`; normal hourly production
  continues to collect and publish Polymarket only.
- Two isolated, lock-aware validation cycles completed without public output,
  Telegram output, or a change to the live edition. The latest run collected
  82,569 raw records, normalized 73,342 active Kalshi markets, and refreshed
  904 markets with verified resting-bid depth from ten official order-book
  requests (zero order-book failures).
- Official Kalshi candle evidence was verified as follows: 678 / 899 for 1h,
  515 / 892 for 6h, 261 / 544 for 24h, 177 / 205 for 7d, and 156 / 174 for
  30d. Rejections were retained as missing or stale evidence; no price was
  guessed or merged with Polymarket.
- Kalshi contract activity is represented as `contracts_24h` and order-book
  liquidity as `resting_bid_dollars`. These are source-specific metrics and
  are never rendered as Polymarket dollar volume. The source-aware frontend
  contract is prepared but dormant.
- Kalshi public activation is intentionally blocked. There are no approved
  exact proposition/outcome/deadline mappings, no comparable cross-venue
  liquidity metric for selecting a "superior" venue, and no completed Kalshi
  event-context/editorial/public-QA path. Therefore `PUBLIC_LAUNCH_SOURCE_KEYS`
  remains `{"polymarket"}` and no Kalshi signal or story can reach the website.
- Focused provider, history, lifecycle, storage, cross-venue, and frontend
  guardrail suites passed: **87 passed, 1 existing dependency warning, 2
  subtests passed**. The normal 16:00 UTC Polymarket cycle also completed and
  atomically promoted release `20260801T160002Z` with zero Heisenberg requests.
- The current release QA is the `qa` object embedded in
  `out/operator/production_cycle_latest.json`. Do not use the legacy
  root-level `out/operator/public_qa_latest.json` as a current launch gate;
  it still contains a historical July failure and is not refreshed by the
  present publication path.

## 2026-08-01 Kalshi production activation

- Kalshi is now live alongside Polymarket. The active service drop-in is
  `/etc/systemd/system/pmn-cycle.service.d/kalshi-public.conf`, which sets
  only `PMN_SOURCES=polymarket,kalshi`, `PMN_KALSHI_SHADOW_ENABLED=1`, and
  `PMN_KALSHI_PUBLIC_ENABLED=1`.
- Two independently cloned, non-promoting candidates passed before activation:
  `kalshi-validation-20260801T195246Z` and
  `kalshi-validation-20260801T203642Z`. Both passed public QA at 10/10,
  rendered source-aware Kalshi cards, recorded zero Heisenberg requests, and
  left the prior live edition unchanged.
- The validation gate requires official Kalshi candle evidence, the exact
  Kalshi market/outcome identity, `contracts_24h`, `resting_bid_dollars`, an
  official Kalshi market URL, and the source-specific public contract. It
  never compares Kalshi contracts to Polymarket USD metrics.
- Cross-venue matching is a safety block, not a merger or a venue-ranking
  shortcut. In the two passing candidates it blocked four and six ambiguous
  Kalshi candidates respectively; no probability, volume, liquidity, or
  history value is merged or fabricated across venues.
- Production release `20260801T211759Z` passed and was atomically promoted in
  1849.724 seconds. The first two timer-owned combined releases also passed:
  `20260801T215444Z` in 1768.057 seconds and `20260801T222417Z` in 1824.101
  seconds. The current pointer is
  `/home/ubuntu/pmn/out/releases/20260801T222417Z`; its embedded public QA is
  `pass`, `safe=yes`, score `10.0`, with no risks.
- Current rendered release evidence includes eleven Kalshi cards with
  `assets/source-logos/kalshi.ico`, official `https://kalshi.com/markets/...`
  links, `kalshi_batch_candles`, `contracts_24h`, and
  `resting_bid_dollars`. Polymarket cards retain their own source URLs and
  units.
- The frontend contract now allows only official Polymarket or Kalshi URLs and
  rejects a declared source key whose URL points to the other venue. Focused
  live VPS coverage passed: **144 passed, 1 existing Requests dependency
  warning, 2 subtests passed**.
- HTTPS `https://oddsq.com/` returned HTTP 200 with the expected security
  headers. The live frontend payload returned the promoted edition and its
  Kalshi card count through nginx.
- `pmn-cycle.timer` is enabled and active with `OnCalendar=hourly` and
  `Persistent=true`; it fired normally at `23:00:01 UTC` after the historical
  catch-up runs drained. `oddsq-telegram-dispatch.timer` remains enabled and
  active; it delivered the promoted Kalshi story at `21:49:30 UTC` with zero
  failures. X and LinkedIn remain disabled.
- Heisenberg service and timer remain disabled. All validation and production
  runs in this activation recorded `heisenberg_requests=0`.

### Operator rollback

1. Stop the hourly timer: `sudo systemctl stop pmn-cycle.timer`.
2. Remove `kalshi-public.conf`, then run `sudo systemctl daemon-reload`.
3. Restore the prior complete edition using the existing edition rollback
   procedure in `backups/pre_phase2_execution_20260712T125849Z/ROLLBACK_COMMANDS.md`.
4. Start `pmn-cycle.timer` only after the restored edition passes its embedded
   release QA. The pre-integration code backup is
   `/home/ubuntu/pmn/backups/kalshi-combined-20260801T172600Z`.

### 2026-08-02 Kalshi Public-Surface Repair

- Repair releases `20260802T040002Z` and `20260802T050001Z` passed embedded
  public QA (`10.0`, `safe_to_publish=yes`) and were atomically promoted. The
  current edition is `20260802T050001Z`; `20260802T040002Z` remains retained
  as its complete edition rollback target.
- Public lifecycle restoration now loads the latest checked evidence per
  `(market_id, window)`, not one global scan timestamp. This restored valid
  Polymarket long-window cards after Kalshi's later scan stage; the current
  30-day shelf contains nine Polymarket and one Kalshi card.
- Public eligibility is source-neutral. Ordinary in-play, completed, and
  game-level sports contracts are excluded for both venues. Long-horizon award
  and tournament futures remain eligible when they are still current.
- Kalshi now uses the official dark-green wordmark on its mint field at
  `/assets/source-logos/kalshi.svg`; source-aware cards and the top-story CTA
  use the correct venue label. Asset ranges now say, for example, `by August
  end 2026`.
- New Unpriced Events uses a 24-hour primary / 72-hour fallback discovery
  window with non-crypto, lifetime, liquidity, and source-native activity
  checks. The current release has three liquid events; it never fabricates a
  filler card.
- Telegram delivery was verified end-to-end. The enabled five-minute dispatcher
  sent two current-edition, 15+-point posts at `05:32` and `05:37 UTC` with
  zero failures. Telegram copy is now source-aware (`POLYMARKET` or `KALSHI`).
- `pmn-cycle.timer` and `oddsq-telegram-dispatch.timer` are enabled and active;
  Heisenberg remains disabled and the repair cycles recorded
  `heisenberg_requests=0`.
- The repository remains materially dirty from pre-existing historical backup
  deletions and user edits. Those unrelated changes were not reset, reverted,
  or cleaned. A focused code rollback bundle is at
  `/home/ubuntu/pmn/backups/code/20260802T0358Z-kalshi-public-repair/`.
