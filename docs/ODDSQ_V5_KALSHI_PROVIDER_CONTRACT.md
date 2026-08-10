# OddsQ V5 Kalshi Provider Contract

Status: shadow-only, not public-eligible

Last verified against official Kalshi documentation: 2026-07-30

Measured live shadow evidence (2026-07-30): 73,508 open-filter market rows,
8,965 event rows, 119 successful cursor requests, zero retries/rate limits/
failures, and 224.029 seconds. Normalization retained 73,312 rows with 100%
probability coverage and exact event identity on 73,312 rows. The response
contained no positive `liquidity_dollars`, so the provider remains fail-closed
for public routing while dollar activity and liquidity semantics are validated.

## Runtime boundary

- Public REST base: `https://external-api.kalshi.com/trade-api/v2`.
- Public market-data REST calls require no API credentials.
- Ordinary TLS certificate and hostname verification is mandatory.
- The active production source list remains Polymarket-only until the Kalshi
  shadow, cross-venue mapping, volume policy, rendered QA, and endurance gates
  pass. A normalized Kalshi row therefore carries `shadow_only=true` and
  `public_eligible=false`.
- The provider must never return a partial universe as a successful collection.

## Authoritative fields

| OddsQ meaning | Kalshi field / endpoint | Unit | V5 rule |
| --- | --- | --- | --- |
| Market identity | `GET /markets`: `ticker` | opaque string | Preserve exactly; do not derive identity from title. |
| Venue event identity | `event_ticker` | opaque string | Store as `source_event_id`; namespace canonical storage as `kalshi:<event_ticker>`. |
| Series identity | Event `series_ticker` | opaque string | Preserve and use for the documented stable public series URL. |
| Current YES probability | `yes_bid_dollars`, `yes_ask_dollars` | dollars in `[0,1]` | Use valid two-sided midpoint. If unavailable, use `last_price_dollars`, then one valid side. Record the source. |
| 24-hour activity | `volume_24h_fp` | contracts | Never label as traded USD. Generic public USD-like `volume_24h` remains zero until a reviewed conversion policy exists. |
| Liquidity | `liquidity_dollars` | dollars | Deprecated by Kalshi and zero-filled. Never substitute open interest or contract volume. |
| Resting book depth | Current YES and NO bid prices/sizes; then `/markets/orderbooks` for shortlisted markets | dollars | Sum `price_dollars * contract_count` across returned bid levels only. This is a conservative depth metric, not traded volume. |
| Open interest | `open_interest_fp` | contracts | Preserve separately as `open_interest_contracts`. |
| Lifecycle | Market `status` | enum | Preserve raw status and map active/closed/archived/tradable explicitly. |
| Open/close timing | `open_time`, `close_time` | RFC3339 | Preserve as market start/end evidence. |
| Expected/latest expiry | `expected_expiration_time`, `latest_expiration_time` | RFC3339 | Preserve both; deprecated `expiration_time` is not preferred. |
| Rules | `rules_primary`, `rules_secondary` | text | Keep primary rules in the universe projection. Store secondary-rule excerpt, length, and SHA-256; fetch exact market detail before any equivalence decision. |
| Event context | `GET /events`: title, category, settlement sources, mutually exclusive | structured | Join by exact `event_ticker`, never fuzzy title alone. |
| Series context | `GET /series`: title, category, tags, settlement sources, contract URLs | structured | Join by exact `series_ticker`. |
| Public URL | documented `https://kalshi.com/markets/<series_ticker>` | URL | Use the stable series URL until an event/market deep route is verified from official data. Do not fabricate URL slugs. |

## Fixed-point rules

- Fields ending in `_dollars` are fixed-point dollar strings and may use up to
  four decimal places.
- Fields ending in `_fp` are fixed-point contract quantities and may be
  fractional.
- Parse both with decimal arithmetic before converting to a display float.
- Reject prices outside `[0,1]`; do not reinterpret malformed values as cents.
- Legacy integer cent fields remain fixture-compatible but are never preferred
  over current `_dollars` fields.

## Lifecycle mapping

| Kalshi status | Active | Accepting orders | Closed | Archived |
| --- | --- | --- | --- | --- |
| `initialized` | no | no | no | no |
| `active` | yes | yes | no | no |
| `inactive` | no | no | no | no |
| `closed` | no | no | yes | no |
| `determined` | no | no | yes | no |
| `disputed` | no | no | yes | no |
| `amended` | no | no | yes | no |
| `finalized` | no | no | yes | yes |

The live shadow collector requests `status=open`, which maps to active markets.
Direct normalizer tests still cover terminal states so lifecycle drift cannot
silently turn settled markets into live intelligence.

## Completeness and request policy

- Markets: `GET /markets?status=open&mve_filter=exclude`, cursor pagination,
  maximum page size 1,000.
- Events: `GET /events?status=open`, cursor pagination, maximum page size 200,
  without nested market hydration.
- Series identity comes from each event's `series_ticker`. The unpaginated
  `GET /series` collection is not part of the default cycle because a measured
  response exceeded 330 MB RSS on the small VPS. Optional enrichment requests
  only the exact active `GET /series/<ticker>` records under a hard request cap.
- Detect repeated cursors, repeated pages, empty pages with continuation
  cursors, malformed rows, missing stable identities, and page-cap exhaustion.
- Deduplicate markets by ticker and events by event ticker while reporting raw,
  unique, and duplicate counts.
- Project each page to product-required fields before retaining it in memory.
  Large repeated secondary rules retain an evidence fingerprint and bounded
  excerpt; exact rules must be re-fetched on demand for proposition mapping.
- Use sequential conservative pacing by default, bounded exponential retry and
  jitter, and record endpoint request counts, statuses, rate limits, retries,
  failures, and latency.
- A malformed response, incomplete traversal, or exhausted retry budget raises
  `FetchError`; it is not natural completion.

## Multivariate and bundle policy

- Request `mve_filter=exclude` for market traversal.
- Defensively reject rows with `mve_collection_ticker` or
  `mve_selected_legs` if the provider returns one anyway.
- Keep the existing textual parlay/bundle heuristic as a secondary safeguard,
  not as the primary product-identity test.

## Cross-venue safety

- A Kalshi venue event is not automatically the same as a Polymarket event.
- Title similarity alone cannot establish proposition equivalence.
- Future mappings must compare rules, outcomes, deadlines, settlement sources,
  jurisdiction, and lifecycle before assigning one of: exact equivalent,
  related proposition, mutually exclusive, confirming context, contradicting
  context, or unrelated.
- Only exact equivalents may display a venue spread. Non-equivalent
  probabilities must never be averaged and must not be called arbitrage.

### Future public overlap selection

When Kalshi is activated, an exact-equivalent proposition pair may occupy only
one public story surface. This is a venue-selection rule, not a price merge:

1. Require an accepted `exact_equivalent` mapping with rules, outcome,
   deadline, lifecycle, and observation-time evidence verified.
2. Require positive, comparable dollar liquidity from both venues. Kalshi
   contract volume or open interest is never a substitute for dollar liquidity.
3. Select the venue with higher verified dollar liquidity. If tied, select the
   fresher same-window observation; if still tied, retain the existing venue to
   prevent hourly flip-flopping.
4. Keep the selected venue's source URL, source label, logo, probability, and
   evidence intact. Do not average prices, blend volume, or describe the two
   contracts as one market.
5. If any gate is missing, do not collapse or compare the pair. The Kalshi row
   remains shadow-only and cannot displace a Polymarket public card.

## Historical and streaming scope

- Markets settled before Kalshi's current historical cutoff belong to the
  official `/historical` API family; no current shadow cycle needs them to build
  the live universe.
- Current-market candlesticks come from the official batch market-candlestick
  endpoint. `pmn.history.kalshi_candles` is a dormant, tested adapter for
  `1h`, `6h`, `24h`, `7d`, and `30d`: it freezes an observation timestamp,
  requests history only for candidate tickers, compares the same YES outcome,
  records target and actual timestamps, and rejects stale/missing baselines.
  Production orchestration remains disabled until the rest of this activation
  gate is Green; batch requests must stay below both the 100-ticker and
  10,000-candle limits.
- WebSocket data requires authenticated infrastructure and is deferred until
  REST shadow correctness, cross-venue mapping, and endurance are Green.
- No API key is needed or stored for this public REST milestone.

## Activation gate

Kalshi is implemented as a complete shadow collector/normalizer and is one
controlled feature-flag change away from an integration canary, but it is not
yet safe for public routing. Activation requires all of the following:

1. Define and test a dollar-volume rule without treating contract count as USD.
2. Prove a usable order-book-derived depth metric. A nonzero legacy
   `liquidity_dollars` value may be retained as source evidence, but never
   qualifies a Kalshi public candidate or resolves a cross-venue overlap.
3. Add current-market historical evidence for every enabled public window.
4. Require exact proposition mapping before any cross-venue comparison.
5. Apply the same lifecycle, money, editorial, dedupe, headline, Telegram, and
   publication gates already used by Polymarket.
6. Render source-specific Kalshi attribution from the existing source metadata
   and logo without changing the Polymarket card contract.
7. Pass a shadow endurance run and a candidate-only public QA run.
8. Enable Kalshi through an explicit configuration flag only; never by changing
   the default source list.

Until these gates pass, `shadow_only=true`, `public_eligible=false`, and the
active public source allowlist remains Polymarket-only.

## Official references

- `https://docs.kalshi.com/getting_started/quick_start_market_data`
- `https://docs.kalshi.com/api-reference/market/get-markets`
- `https://docs.kalshi.com/api-reference/events/get-events`
- `https://docs.kalshi.com/api-reference/market/get-series-list`
- `https://docs.kalshi.com/getting_started/fixed_point_migration`
- `https://docs.kalshi.com/getting_started/market_lifecycle`
- `https://docs.kalshi.com/getting_started/rate_limits`
- `https://docs.kalshi.com/getting_started/historical_data`
- `https://docs.kalshi.com/api-reference/market/get-market-candlesticks`
- `https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks`
