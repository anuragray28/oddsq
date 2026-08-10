# OddsQ V5 Requirements Ledger

This ledger is the authoritative condensed contract. Historical owner prompts remain source evidence; this file prevents later implementation drift.

## Product and preservation

- Preserve OddsQ branding, `oddsq.com`, public routes, established visual identity, and useful frontend structure.
- Improve proven defects only; do not redesign the site to demonstrate activity.
- Treat OddsQ as an event-intelligence newsroom, not a raw market-mover feed.
- Every public item must be useful to a serious reader and better than the raw market question.

## Data truth

- Deterministic code owns identifiers, prices, probability direction, timestamps, movement, volume, liquidity, lifecycle, thresholds, evidence, and deduplication.
- Never treat missing movement as zero.
- Never mix YES and NO token identity.
- Never silently truncate a provider result.
- Never present stale, closed, resolved, expired, or 0/100 settled markets as live intelligence.
- Official venue data is authoritative for core fields.
- Preserve raw provider payloads or compact raw evidence according to retention policy.

## Official windows

- Exactly 1h, 6h, 24h, 7d, and 30d.
- Polymarket native fields: 1h, 24h, 7d, 30d.
- Polymarket official CLOB history: 6h.
- Store target/actual baseline timestamps and identity metadata for calculated evidence.

## Ingestion

- Complete cursor/keyset traversal with cursor/page repetition detection.
- API errors must be distinct from natural completion.
- Idempotent incremental upserts and a one-row current-state ledger.
- Bounded retries, jitter, timeout telemetry, status counts, and provider health.
- Dynamic ultra-hot/hot/warm/cold/dormant monitoring tiers.
- Avoid blind history requests for all markets.
- Continue operating from the VPS without a local machine.

## Venue model

- Support Polymarket and Kalshi simultaneously without losing venue semantics.
- Preserve Kalshi series, event, market, status, rules, fixed-point prices/counts, close/settlement times, and source URLs.
- Canonical real-world events and propositions are separate from venue events and venue markets.
- Cross-venue mappings use exactly six classes: exact equivalent, related proposition, mutually exclusive, confirming context, contradicting context, and unrelated, with confidence and model/rule provenance.
- Title similarity may retrieve candidates but can never prove exact equivalence.
- Retrieval candidates must remain unclassified, non-public, bounded by hard work/output/detail-fetch caps, and unable to self-approve a canonical mapping.
- Activity ranking for retrieval is venue-local; contract counts and dollar values from different venues must never be compared as equivalent units.
- Exact provider-rule hydration is required for review but is not sufficient to establish canonical equivalence without canonical event/proposition evidence.
- Direct price disagreement requires verified proposition, outcome, deadline, rules, settlement source, jurisdiction, outcome side, and observation compatibility.
- Arbitrage language additionally requires verified fees, liquidity, timing, execution, and jurisdiction.
- Surface venue disagreement only for genuinely equivalent propositions.
- Display correct venue logos and links.

## Event intelligence

- Exact venue event identity outranks fuzzy similarity.
- One broader event story can contain several moved branches.
- Siblings may provide context but may not be described as moving without evidence.
- Do not split one Golden Boot race, election field, award field, or price-range distribution into repetitive participant stories.
- Do not overmerge materially different propositions.
- Diversify the homepage so one event does not dominate every surface.

## Curation and writing

- AI is editorial, never the numerical authority.
- Public drafting and review use GPT-5.4-class or stronger; difficult mapping, Top Story adjudication, and final high-stakes review use the strongest available GPT-5.6-class model.
- AI receives a structured event packet with moved branches, siblings, exact evidence, lifecycle, venue, constraints, and source links.
- Headlines must be concise, natural, event-aware, and specific.
- Reject raw betting shorthand, malformed sports props, repetitive movement templates, unsupported causation, and title paraphrases.
- No filler is published when AI is unavailable or rejected.
- Rejected, timed-out, unjudged, or post-context-invalid candidates are omitted from homepage, article, API, and Telegram inventories. Internal deterministic diagnostics may be retained only for operators.
- Never run deterministic copy variants after independent editorial acceptance.
- Accepted headline, card, ticker, subtitle, body, caveat, writer provenance, and judge provenance are immutable through rendering; deterministic downstream work is limited to authoritative metadata, routes, and additive article sections.
- Event-specific caveats may replace repetitive probability boilerplate only after independent acceptance and must identify a real uncertainty boundary such as absent catalyst, unconfirmed cause, context-only sibling evidence, or outcome uncertainty.
- Use versioned, section-specific prompt contracts rather than one generic public-writing prompt.
- Preserve the last approved edition and hold candidates for a later cycle.
- Top Story generally requires a 9/10 editorial score; other public stories require at least 8.5.
- Factual and numerical accuracy must score 10/10.

## Surface responsibilities

- Top Story: strongest fresh consequential event with article/evidence.
- Certain News: high-quality consensus >=90% or <=10%, never settled 0/100 or weak props.
- Consensus-tail markets assigned to Certain News must not repeat in movement-window shelves.
- Public writing receives one strongest representative per exact event, with other qualified event branches and windows supplied as context rather than separate articles.
- Each window targets at most three excellent, topic-diverse event stories; an empty window is valid when no safe and intelligible candidate exists.
- A head-to-head or multi-outcome probability is ineligible when deterministic data cannot identify the named outcome side.
- New Markets / Newly Listed: genuinely new meaningful markets, not low-quality noise. Never label them underpriced, mispriced, opportunities, or bets.
- Window sections: evidence must belong to the named window.
- Asset Odds: aggregate mutually exclusive ranges as a distribution; do not choose a range by naive question parsing.
- Live Sports: only unresolved, upcoming/live, understandable, high-quality events.
- Live tape: concise meaningful certainty/event intelligence, not mechanical snippets.

## Publication

- Generate a complete candidate edition outside public paths.
- Validate data, editorial quality, event duplication, links, assets, and rendered screens.
- Promote all edition paths atomically or by one atomic release pointer.
- A failed cycle must preserve the last known-good edition.
- Promotion requires zero deterministic public stories and at least one provider-written, independently accepted public story when editorial candidates were requested.
- Maintain tested rollback and bounded edition retention.

## Automation and operations

- Hourly production must survive SSH, terminal, and VPS reboots.
- Reliable locking prevents overlap.
- Provider, model, database, publication, Telegram, disk, memory, and freshness health are recorded every cycle.
- Logs are bounded/rotated.
- Failures are visible and recover on the next cycle.
- Heisenberg remains disabled from the active production dependency graph.
- Social X/LinkedIn stays disabled unless separately approved.

## Telegram

- Queue only stories from the exact approved edition.
- Publish the same A-grade event-level story, not every raw move.
- Validate facts, links, formatting, material novelty, and duplication.
- Record message IDs/status; support retry, rate-limit handling, replay, dry-run, and preview.
- Never expose bot credentials.

## Quality governance

- Maintain `docs/ODDSQ_V5_EXECUTION_LEDGER.md`.
- Every major component receives Red, Yellow, or Green with evidence.
- Public screens are reviewed at mobile, tablet, laptop, and desktop viewports.
- Run normal, malformed data, timeout, rate limit, model failure/quota, DB reconnect, restart, stale-data, duplicate, mapping, QA-rejection, and rollback tests.
- Final Green: no Red category, no critical score below 8, numerical accuracy 10, overall readiness >=9, repeated autonomous operation, visual evidence, editorial evidence, and tested rollback.
- Completion language must remain honest and evidence-based.
## 2026-07-16 V16 requirement status

- Provider-backed isolated edition: accepted for artifact QA, not yet promoted.
- Exact editorial-copy survival through cache, API, route, and HTML: Green for 8/8 stories.
- Public deterministic fallback count: Green at zero.
- Telegram exact-edition copy: Green in read-only preview at 8/8; live queue/send remains gated until promotion.
- Rendered desktop/mobile QA, atomic promotion, live verification, endurance, and timer activation: pending.

## 2026-07-16 V17/V18 requirement status

- [x] Provider quota failures preserve the last known-good edition and prohibit fallback-only promotion.
- [x] Full six-hour candidate prefilter evaluation is the default production behavior; V18 audit proved 1,345/1,345 official CLOB evaluations, 100% coverage, zero missing, and zero Heisenberg calls.
- [x] Sports/betting shorthand is excluded from Certain News, certainty ticker, and New Markets; semantic sports detection covers Tour de France even when bad source metadata calls it WORLD.
- [x] Protected service environment, SQLite/MySQL, Polymarket, Telegram bot/channel, provider/model, and disabled-social flags were verified under the actual `ubuntu` service user.
- [x] Active VPS suite is 576 passed plus 27 subtests, with one existing Requests dependency warning.
- [ ] Fresh provider-backed candidate after the V18 fix, rendered QA, atomic promotion, exact-edition Telegram delivery, timer-path run, hourly/reboot/endurance verification, and final Green scorecard remain required.
