# OddsQ V5 Final Scorecard

Last verified: 2026-07-18 UTC

| Area | Score | Status | Evidence |
| --- | ---: | --- | --- |
| Product alignment | 10.0 | Green | Event-level intelligence, backend-owned surfaces, no raw-directory fallback |
| Polymarket data | 10.0 | Green | 56,887 markets in final verified cycle; complete cursor traversal enforced |
| Six-hour evidence | 9.8 | Green | Official CLOB history, 1,356 bounded requests in prior proof, identity and baseline gates |
| Event context | 9.8 | Green | Exact market/event/sibling packets and strict unsupported-movement rejection |
| Editorial writing | 9.3 | Green | Nine provider-backed public stories, independent judge, zero deterministic public copy |
| Numerical accuracy | 10.0 | Green | Public QA source grounding 10/10 and zero public probability mismatches |
| Homepage curation | 9.6 | Green | Backend-owned lead, Certain News, New Markets, diversified window rails |
| Timeframe pages | 10.0 | Green | Complete 1h/6h/24h/7d/30d inventories; `/8h` redirects to `/6h` |
| Desktop frontend | 9.7 | Green | No overflow, broken assets, empty links, or console warnings |
| Mobile frontend | 9.6 | Green | 390x844 rendered audit passed without horizontal overflow |
| Story pages | 10.0 | Green | Nine unique routes return 200; representative article and source action verified |
| Public QA | 10.0 | Green | Safe=yes, score 10.0, no risks or warnings |
| Recovery | 10.0 | Green | Atomic releases plus successful rollback and restoration proof |
| Telegram | 10.0 | Green | Message ID 10 delivered; immediate retry blocked by five-minute gate |
| VPS autonomy | 9.8 | Green | Persistent production and Telegram timers; canonical systemd service path |
| Observability | 9.5 | Green | Per-cycle status, timing, QA, queue, and release telemetry |
| Heisenberg retirement | 10.0 | Green | No active unit and zero production requests |
| Kalshi safety | 9.0 | Green | Shadow-only, namespaced, excluded from unverified public comparisons |
| Test coverage | 10.0 | Green | 618 passed, 1 skipped, 27 subtests; final focused public-surface set 90/90 |
| Launch readiness | 9.8 | Green | Verified release live, rollback proven, timers enabled, no P0/P1 blocker |

Overall readiness: **9.8/10 — Green**.

Non-blocking maintenance:

- Resolve the system Python `requests` dependency-version warning during a controlled maintenance window.
- Keep disk usage below the operational threshold by retaining only required releases and backups.
- Promote Kalshi beyond shadow mode only after proposition, outcome, deadline, and resolution-rule equivalence is proven.
