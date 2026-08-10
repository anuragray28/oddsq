# OddsQ V5 Test Matrix

Status values: Pending, Pass, Fail, Blocked. Green requires evidence, not test count.

| Area | Required evidence | Current status |
| --- | --- | --- |
| Polymarket pagination | complete traversal, cursor/page repetition, partial failure | Pass in complete active suite |
| Current state | timestamp guard, no-history write, archive fallback | Pass: local and 533-test Linux suite; additive live schema verified |
| Official windows | 1H/24H/7D/30D native and 6H token history | Pass: focused window suite; live sample audit pending |
| Outcome identity | YES/NO token and baseline identity | Pass in unit tests; live sample audit pending |
| Event context | exact parent event, bounded siblings, no false movement | Pass: exact-event representative, compacted window evidence, reporter packet, and market-scoped no-event regressions; broader adversarial fixtures pending |
| Event dedupe | one event across surfaces, legitimate siblings distinct | Pass: exact-event writing collapse, topic-diverse per-window shortlist, and strict public duplicate regressions |
| Kalshi ingestion | TLS, cursor completeness, fixed-point values, status | Partial Pass: 28 provider tests and one complete 65,379-market/7,357-event official shadow scan pass; all records remain public-ineligible pending dollar-liquidity, memory, and cross-venue gates |
| Cross-venue mapping | six classes, title-only rejection, outcomes/deadline/rules/source/jurisdiction identity, spread/arbitrage gates, persistence/audit | Partial Pass: six-table additive graph, bounded activity-ranked candidate retrieval, exact-detail identity hydration, audit-only persistence, 52 focused tests, and one complete 200-candidate live shadow audit pass; reviewed semantic corpus, lower-memory production design, and public eligibility remain pending |
| Editorial prompts | versioned per surface, schema and limits | Partial Pass: all 10 V5 contracts are file-backed, validated, isolated by batch, and stored with output; live provider sample pending |
| Editorial review | factual/numeric/event/duplicate/naturalness judges | Partial Pass: independent 17-dimension judge, exact factual/numeric floor, one bounded rewrite, final adjudication, cache invalidation, separate 600-second judge timeout, fail-closed omission, post-judge copy immutability, and accepted event-specific caveat validation pass in Linux 561 suite; three rejected candidates retained the bootstrap, fourth isolated adjudication pending |
| Lifecycle | sports expiry, proposition deadline, settled removal, material update | Partial Pass: source-question deadline overrides broad event close, generated text cannot change lifecycle, consensus tails route away from movement shelves; full material-update matrix pending |
| Candidate publication | stage, validate, atomic promote, rollback | Partial Pass: three rejected candidates retained bootstrap; 10 accepted cache objects now pass persistence validation; public routes derive only from accepted editorial provenance and no post-judge deterministic variant may replace approved copy; local 556 and Linux 561 suites pass; real candidate promotion pending |
| Article pages | explicit editorial identity, URL/slug match, generated file, branding, no raw-row fallback | Partial Pass: runtime, API, frontend, file validation, source/article link separation, and regressions pass in Linux 473 suite; real provider-backed rendered candidate pending |
| Telegram | preview, dedupe, retry, replay, approved-edition identity | Partial Pass: atomic edition path, safe errors, bounded retry, `429` delay, terminal queue, manual replay, numeric/link QA, live schema, and read-only channel permissions verified; exact approved-edition preview/send pending fresh article URLs; timer disabled |
| Visual | mobile through desktop, real/empty/error states | Fail: baseline audit only |
| Endurance | repeated cycles and injected failures | Pending |
| Reboot autonomy | service/timer, lock, recovery, last-good edition | Pending |

Every accepted repair must add or strengthen a test where practical and update this matrix.
## 2026-07-16 V16 evidence

- Canonical Telegram packager and legacy entry point emit the same two-line, no-link format.
- QA regressions cover URL rejection, third-line rejection, changed-headline rejection, exceptional activity, urgency prefix, all active windows, current-edition binding, queue deduplication, five-minute scheduling, retry, and replay.
- Local complete suite: 560 passed, 5 skipped, 27 subtests.
- VPS complete suite: 565 passed, one existing Requests dependency warning, 27 subtests.
- Read-only exact-edition preview: 8/8 messages ready, no database mutation, no Telegram send.

## 2026-07-16 V17/V18 evidence

- Active VPS suite: 576 passed, 27 subtests passed, one existing Requests dependency warning.
- V18 six-hour coverage regression suite: 19 passed. It proves uncapped default evaluation, explicit-cap telemetry, and no false `history_unavailable` classification for deliberately unselected candidates.
- V18 special-surface suite: 44 passed. It rejects sports/betting shorthand from Certain News, ticker, and New Markets, including Tour de France incorrectly labelled `WORLD` upstream.
- Read-only full-history audit: 1,345 prefiltered 6H markets selected and evaluated, 1,345 official CLOB successes, zero missing/failed, zero truncation, 100% coverage, 97 qualified 6H moves, zero Heisenberg requests.
- Production environment preflight under the real `ubuntu` service user passed SQLite, MySQL, Polymarket, Telegram bot/channel, provider/model, and disabled-social checks without exposing secrets.
- Provider-quota handling remains fail-closed: the real editorial batch returned HTTP 429, the candidate stayed isolated, and the previous release pointer was retained. A fresh provider-backed candidate is still required for visual QA/promotion/timer gates.
