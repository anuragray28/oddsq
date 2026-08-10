# OddsQ V5 Requirement Completion Matrix

Last verified: 2026-07-18 UTC

## Data and intelligence

- [x] Complete Polymarket cursor traversal is required and reported per cycle.
- [x] Official windows are exactly 1h, 6h, 24h, 7d, and 30d.
- [x] Six-hour evidence uses official Polymarket CLOB history with bounded concurrency and identity checks.
- [x] Missing movement is never converted to zero.
- [x] Expired, closed, resolved, archived, malformed, and stale markets are rejected.
- [x] Exact event identity precedes fuzzy similarity; sibling context cannot claim unsupported movement.
- [x] Heisenberg is absent from the production dependency graph and every successful cycle reports zero requests.
- [x] Kalshi remains namespaced and shadow-only.

## Editorial and public output

- [x] GPT-5.6 Luna is the protected primary writer and independent judge through Hermes.
- [x] Public stories must be provider-authored and judge-approved; deterministic public filler is forbidden.
- [x] Accepted headlines survive persistence, API generation, and rendering without downstream overwrite.
- [x] Certain News and New Markets are backend-owned curated surfaces.
- [x] Homepage rails do not reconstruct curation from raw signals.
- [x] Dedicated timeframe pages restore the backend lead for its exact window and show complete curated inventory.
- [x] Duplicate QA stays strict while legitimate sibling markets remain distinct.
- [x] Final verified release passed public QA at 10/10 with no risks or warnings.

## Frontend and routes

- [x] Homepage, About, 1h, 6h, 24h, 7d, and 30d routes load successfully.
- [x] `/8h` redirects to `/6h`.
- [x] All timeframe shells use one current cache-busted `window.js` contract.
- [x] Desktop and 390px mobile audits found no horizontal overflow, broken images, empty links, or console warnings.
- [x] Nine unique approved story URLs returned HTTP 200; representative story rendering passed.
- [x] OddsQ branding and the existing premium frontend design are preserved.

## Publication and recovery

- [x] Candidate generation and public promotion are separate.
- [x] Public QA gates atomic promotion.
- [x] Failed candidates retain the last known-good release.
- [x] Full release rollback was executed from `20260718T123208Z` to `20260718T115420Z` and back.
- [x] Source/database/public backups exist, including `pre_final_qa_20260718T0955Z`, `pre_final_inventory_contract_20260718T1055Z`, and `pre_timeframe_cache_bust_20260718T1145Z`.

## Telegram and social

- [x] Telegram copy is exactly two nonempty lines and ends with `on Polymarket`.
- [x] Queueing is restricted to the exact published edition.
- [x] Controlled production send succeeded with Telegram message ID 10.
- [x] Immediate repeat invocation sent zero and reported minimum spacing not elapsed.
- [x] Telegram timer is enabled only after production validation.
- [x] X and LinkedIn remain disabled.

## Reliability and operations

- [x] Complete active suite passes: 618 passed, 1 skipped, 1 dependency warning, 27 subtests.
- [x] Focused final regression set passes: 90 passed.
- [x] Production cycle runs as `ubuntu` through `pmn-cycle.service` with protected environment files.
- [x] Final end-to-end cycle published `20260718T123208Z` in 1,793.305 seconds.
- [x] Production and Telegram timers are enabled and persistent across reboot, SSH closure, and coding-session closure.
- [x] The timer-to-service production path was observed at 2026-07-18 11:54:20 UTC.
- [x] Production cadence runs one hour from the previous cycle activation; Telegram waits five minutes after dispatch, preventing queued bursts.
- [x] No preview service, port 8080 process, second agent, or active Heisenberg unit remains.
- [x] Operations records, logs, lock, immutable releases, and rollback commands are available to operators.

## Governance

- [x] Hermes handoff, production status, runbook, requirement matrix, and scorecard are current.
- [x] Secrets are confined to protected environment files and are not recorded here.
- [x] No P0 or P1 launch blocker remains.
