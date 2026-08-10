# OddsQ V5 Architecture

## Production flow

```text
Official Polymarket APIs   Official Kalshi APIs   Optional enrichment
          |                        |                       |
          +------------ provider-specific raw ingest -----+
                                   |
                         venue normalization
                                   |
                venue events + venue markets + observations
                                   |
              canonical event graph + canonical propositions
                                   |
             official window evidence + monitoring tier engine
                                   |
              deterministic signals + event-level scoring
                                   |
                    surface-specific candidate selection
                                   |
                         compact evidence packets
                                   |
              section draft -> validators -> independent judge
                                   |
                       complete candidate edition
                                   |
             schema + numerical + duplicate + link + visual QA
                                   |
                atomic promotion of one approved edition
                         |                         |
                      Website                  Telegram
```

## Runtime boundaries

- Collectors never write public copy.
- Normalizers preserve provider semantics and provenance.
- `market_current_state` is the hot one-row-per-market state. Snapshot/history tables are bounded audit and analytical storage.
- Canonical events are not venue events. Venue relationships are typed as exact equivalent, related proposition, mutually exclusive, confirming context, contradicting context, or unrelated, with confidence and auditable provenance.
- Cross-venue retrieval candidates are a separate non-public state. They are bounded by venue-local activity and retrieval caps, have no relationship class, and cannot become public or self-approve a canonical mapping.
- Exact provider rules are hydrated only for a bounded shortlist. Hydration proves provider identity and supplies review evidence; it does not itself establish canonical equivalence.
- Movement evidence stores outcome/token identity and baseline timestamps. Missing evidence is not zero.
- Curation groups at event level before any paid model call.
- The movement ledger remains market/window granular, then exact-event representatives compact sibling and repeated-window evidence before paid writing.
- A bounded per-window shortlist applies lifecycle, intelligibility, consensus-surface separation, and topic diversification; it never fills a weak or ambiguous slot.
- Prompt registry is versioned by surface.
- Editorial output is candidate state until every gate passes.
- Public promotion is separate from generation and has an edition-level rollback.
- Telegram consumes only the exact approved edition.

## Failure contract

- Incomplete pagination: fail the provider cycle.
- Missing/stale CLOB baseline: omit the 6H claim.
- Ambiguous mapping: keep venue-local or reject cross-venue synthesis.
- Excessive candidate memory or latency: keep the provider in shadow mode and outside the hourly dependency graph.
- Model unavailable/rejected: retain internal diagnostics, omit the affected candidate from all public/API/article inventories, and retain the last approved edition if no valid candidate edition remains.
- Judge timeout is independent from writer timeout. A timeout cannot authorize deterministic public copy.
- Independently accepted editorial core fields are immutable. Post-judge deterministic stages may attach source truth and additive article sections but may not replace headline, card, ticker, subtitle, body, caveat, or provenance.
- Story validation accepts substantive event-specific uncertainty language only with independent judge acceptance; it never treats an empty or vague caveat as safe.
- QA failure: retain last approved edition and save diagnostics.
- Telegram failure: keep website publication, queue a bounded retry, and record status.
- Overlap: one lock owner; later timer invocation exits visibly.

Detailed decision rationale and rollback are in `ODDSQ_V5_ARCHITECTURE_DECISIONS.md`.
## Telegram distribution contract

Telegram consumes only the exact promoted story inventory. It does not rewrite or link back to OddsQ. The canonical payload is exactly two non-empty lines: the approved website headline, optionally prefixed by a deterministic emergency badge, followed by verified probability/movement and optional exceptional activity ending `on Polymarket`. The quality gate blocks links, branding, changed headlines, unsupported numbers, extra lines, duplicates, stale edition IDs, and malformed evidence before queueing.
