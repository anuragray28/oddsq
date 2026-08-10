# PMN Full Project Audit: 55/100 to 95+/100

Date: 2026-06-06

Scope: frontend, backend, API product, storage, lifecycle, writing engine, event-first intelligence, social readiness, operator readiness, and investor/customer trust.

This document is intentionally critical. PMN has a strong product idea and a real backend foundation, but the current system still behaves like an advanced prototype in several places. To reach 95+, the project must stop exposing internal pipeline artifacts and become a clean intelligence product: sharp public surface, reliable engine, controlled storage, paid-grade API, and a feedback loop that improves the brain over time.

---

## 1. Executive Verdict

Current conservative rating: 55/100.

Target: 95+/100.

The idea is valuable: PMN watches prediction markets to detect what markets are pricing before the mainstream headline cycle catches up. The current system is no longer just a static mockup. It has event-first logic, Polymarket scanning, Heisenberg long-window verification, article generation, story pages, frontend payloads, API payloads, storage, tests, and a working local website.

The gap is not "do we have code?" The gap is product discipline.

Main weaknesses:

- PMN still publishes too many internal artifacts as public product: raw API fields, repeated surfaces, route names, source health contradictions, overlarge JSON payloads, and story copy that sometimes exposes template logic.
- The backend has a real engine, but lifecycle memory and article identity are not yet strong enough. A story can survive across refreshes, but slug/story/event identity can still drift.
- The writing layer is better than before but not yet premium. Grammar issues like "odds falls" and generic question-style titles still appear.
- The API is useful for internal development but not yet good enough for paid external users. It is too large, too mixed, not clearly paginated, and auth/rate-limit enforcement is not fully wired into the visible static product.
- Storage is not VPS-ready today. `out/raw` is about 2.87 GB and `pmn.db` is about 1.12 GB, which is already too heavy for a 1 GB RAM / 6 GB storage VPS.
- The self-learning loop is mostly infrastructure, not yet active product intelligence. `signal_feedback` and `api_usage` are empty, so ranking is still deterministic/fallback rather than learned from reader/API behavior.

What is good:

- Frontend visual direction is much better than earlier. The homepage template is close enough to preserve.
- Polymarket-only launch is the right call. Kalshi creates source-quality, schema, and UI confusion right now.
- Event-first thinking is the right architecture. Events are the story container; markets are branches/evidence.
- Heisenberg-after-shortlist is the right cost model. Do not call historical APIs for the full universe.
- The asset rail has improved and should stay as a dedicated product surface.
- The second page is now pointed in the right direction: story, source contract, market context, source-backed article context, article sources, and source CTA.

---

## 2. Observed Current State

These are the current facts found during the audit.

### 2.1 Generated Product Outputs

- `data.json` size: about 625 KB.
- `out/frontend/v2/home.json` size: about 1.75 MB.
- `out/frontend/v2/signals.json` size: about 420 KB with 109 signals.
- `out/frontend/v2/live-moves.json` size: 69 bytes with 0 live moves.
- `out/api/v1/signals.json` size: about 5.98 MB with 1,000 signals.
- `out/api/v1/intel-feed.json` size: about 1.85 MB with 1,000 items.
- `out/api/v1/live-moves.json` size: 103 bytes with 0 live moves.
- Generated story pages: 22.

### 2.2 Storage Footprint

- `out`: about 2.93 GB.
- `out/raw`: about 2.87 GB.
- `pmn.db`: about 1.12 GB.
- `stories`: under 1 MB.
- `assets`: about 2.3 MB.
- `pmn` source code: about 1.6 MB.

This means the application code and story pages are light, but generated raw archives and SQLite growth are not launch-ready for the planned small VPS.

### 2.3 Database Counts

Approximate table counts:

- `markets`: 27,762.
- `market_snapshots`: 78,375.
- `signals`: 3,112.
- `stories`: 74.
- `event_thinking_cache`: 346.
- `prediction_logs`: 217.
- `story_variants`: 1,524.
- `feature_store`: 336,373.
- `signal_feedback`: 0.
- `research_cache`: 22.
- `api_usage`: 0.

Important interpretation:

- Feedback infrastructure exists, but real feedback learning is not active yet.
- API usage infrastructure exists, but paid/API behavior is not being measured yet.
- Feature storage is growing fast relative to VPS constraints.
- Old Kalshi rows exist in DB even though public launch should be Polymarket-only.

### 2.4 Source State

- Current intended launch source: Polymarket only.
- `data.json` presents Polymarket as the only real public source.
- DB still contains about 25,154 active Kalshi markets and about 2,608 active Polymarket markets.
- API payload still includes some Kalshi items in static API outputs.
- `assets/source-logos/kalshi.ico` is not actually an icon. It is an HTML/Vercel security checkpoint page saved under `.ico`.

Decision:

For launch, Kalshi should be hidden from public homepage and paid API surfaces unless explicitly marked experimental/internal. It should be reintroduced later after collection, history, event grouping, and logo/source quality are clean.

### 2.5 Current Homepage Behavior

Observed homepage surface:

- Ticker items: about 16 DOM rows because marquee duplication is used.
- Asset rail rows: about 10 DOM rows because scrolling duplication is used, but real asset count is around 5.
- Biggest belief cards: about 16.
- Story links: about 18.
- Source links: about 26.
- Search exists.
- No visible "first read" or "new to us" language in the inspected surface.

Good:

- The approved homepage template is usable.
- Asset rail is now visually closer to the intended role.
- Main page no longer feels like the old terminal-card prototype.

Still weak:

- Ticker copy still has grammar mistakes: examples include "odds slides", "odds jumps", "odds surges", "odds collapses". Since "odds" is plural, this should be "odds slide", "odds jump", "odds surge", "odds collapse".
- Some card titles are still raw or awkward, such as question-style titles and lowercase starts.
- Some generated story titles still say things like "odds rises" or "odds falls".
- Visible homepage sections can repeat the same story/event across different surfaces. Some repetition is acceptable for navigation/ticker, but the public experience must feel intentional, not accidental.

---

## 3. Current Architecture Map

```mermaid
flowchart TD
    A["Polymarket current fetch"] --> B["Normalize and store selected current markets"]
    A --> C["Event Thinking Layer"]
    C --> D["Cheap event/branch shortlist"]
    D --> E["Heisenberg long-window verification"]
    E --> F["Signal detection and movement policy"]
    F --> G["Feature extraction"]
    G --> H["Curation and ranking"]
    H --> I["Reporter/story generation"]
    I --> J["Frontend payloads"]
    I --> K["Story pages"]
    I --> L["Static API payloads"]
    I --> M["Social queue, disabled by default until social launch"]
    J --> N["Homepage"]
    K --> O["Second-page article"]
    L --> P["API user"]
```

This architecture is directionally correct. The main improvement is to tighten every boundary:

- Current fetch should not become permanent raw storage.
- Event thinking should own narrative identity.
- Heisenberg should verify only shortlist candidates.
- Reporter should generate surface-specific copy, not one headline reused everywhere.
- API should be a clean product contract, not the internal object dumped to JSON.
- Feedback should loop into ranking and writing decisions.

---

## 4. Scorecard By Area

| Area | Current | Target | Why |
|---|---:|---:|---|
| Product concept | 85 | 98 | Strong idea with clear edge: market-implied news before headlines. |
| Homepage visual template | 72 | 95 | Much better now, but copy, repetition, assets, and polish still need discipline. |
| Homepage copy intelligence | 45 | 95 | Too many grammar and context failures remain. |
| Event-first backend | 68 | 96 | Right direction, but lifecycle, identity, scoring, and memory need hardening. |
| Heisenberg usage strategy | 72 | 95 | Correct budget idea, needs stronger cache/audit/control and broader event shortlisting. |
| Story pages | 48 | 95 | Structure improving, but second pages need premium editorial synthesis and source reliability. |
| API product | 38 | 95 | Big payloads, mixed source quality, no polished commercial contract yet. |
| Storage/VPS readiness | 30 | 90 | Current raw and DB size are too high for planned VPS. |
| Learning loop | 25 | 95 | Tables and modules exist, but no real feedback data or active model loop yet. |
| Social/media automation | 35 | 90 | Specs exist, but no full generation, review, and post loop. |
| Testing | 70 | 95 | Many tests pass, but product-grade tests for copy, lifecycle, API, and storage are missing. |
| Trust/compliance | 50 | 90 | Needs methodology, disclaimers, source clarity, and API docs. |

Overall: 55/100 today. The project can become 95+ if the next work focuses on product-grade discipline, not just more features.

---

## 5. Frontend Audit As A Viewer

### 5.1 What The Homepage Must Do

The homepage has four jobs:

1. Explain instantly what PMN is.
2. Show the most important market-implied story.
3. Show fast-moving market intelligence without requiring the user to decode raw contracts.
4. Let the user click into a premium article or source market with confidence.

The current homepage partially does this. The visual shape is now acceptable, but the language and data surface logic are still not reliable enough.

### 5.2 Header And Ticker

Purpose:

- The ticker is not a normal headline list.
- It is an alert strip.
- It should be understood in under 2 seconds per item.
- It should exclude asset-pricing items because asset pricing has its own rail.

Current issues:

- Grammar bugs lower trust immediately.
- Some labels still lack the key branch/entity.
- The same event can appear with multiple similar labels.
- It reads like an internal movement feed, not premium intelligence.

Target copy contract:

```text
[Entity/branch] + [event context] + [move verb]
```

Good examples:

- `Colombia first-round odds collapse`
- `Turkey visit odds jump`
- `Steve Hilton primary odds surge`
- `Pizza Hut acquisition odds jump`
- `Maine Senate GOP odds slide`

Bad examples:

- `Election odds fall`
- `Who will advance from California government primary collapse`
- `Which countries will Donald Trump visit in 2026 jump`
- `odds jumps`
- `odds falls`

Required fixes:

- Add a ticker grammar quality gate.
- Ticker copy must be generated from event title plus moved branch, not raw question alone.
- Ban question-start labels: `Who will`, `Will`, `Which countries`, `What will`.
- Ban generic labels: `Election odds`, `Market odds`, `Result odds`.
- Add a hard max label length and a fallback label builder.
- Keep ticker allowed to duplicate homepage stories only as a navigation alert, but never duplicate asset rail items.

### 5.3 Top Story

Purpose:

- This is the main PMN editorial choice.
- It must look like PMN knows what matters, not just what moved.

Current good:

- Top story placement is strong.
- Image slot exists or can be wired.
- The template is visually acceptable.

Current issues:

- The engine can still choose a story that is technically large but narratively unclear.
- Headline quality can still be template-like.
- The story must not say "new" just because PMN found it now.

Target:

- Top story should be selected by combined public relevance, movement strength, volume, branch clarity, and source confidence.
- It should prefer events that a normal intelligent reader understands without knowing Polymarket contract grammar.
- It should never have a raw contract as the visible headline unless the contract itself is naturally clean.

Recommended scoring mix:

```text
top_story_score =
  0.30 * real_world_importance
  0.20 * abs_delta_score
  0.15 * volume_score
  0.10 * liquidity_score
  0.10 * branch_clarity
  0.05 * freshness
  0.05 * multi_branch_event_support
  0.05 * uniqueness_penalty_inverse
```

Important: freshness matters, but it should not overpower relevance. A fresh low-value weird market should not beat a meaningful 7-day or 30-day repricing.

### 5.4 Asset Odds Rail

Purpose:

- Asset rail should be premium market intelligence.
- It is not a dump of every BTC target.
- It should feel like a compact "what markets are pricing for assets" rail.

Current good:

- User likes the current visual direction.
- It is now separate from normal ticker/news.
- It is closer to an asset product.

Current issues:

- It can show multiple BTC branches, making it feel repetitive.
- It may not show enough asset diversity.
- It needs event-level grouping so one asset gets one best row unless separate targets are meaningfully different.

Target:

- One row per asset/direction/time-window priority unless multiple targets are truly different.
- Use only asset-pricing markets: BTC, ETH, SOL, XRP, HYPE, oil, stock price targets.
- Exclude market-cap races, IPOs, Fed, acquisitions, company status, valuation races. Those belong in finance.

Ranking:

1. Less than or equal to 7-day moves first.
2. Fill with 15d/21d/30d only if the rail would otherwise look empty.
3. Sort by absolute delta, then volume, then liquidity.
4. Deduplicate by `asset:symbol:direction:target`.
5. If several BTC downside contracts move, show the one with the strongest combination of movement, volume, and clarity.

Target row examples:

- `BTC downside risk` / `Below $55K` / `54% -> 77%` / `7d` / `+23 pts`
- `ETH upside target` / `To $3.5K` / `43% -> 14%` / `30d` / `-29 pts`
- `Oil spike risk` / `To $140` / `2% -> 5%` / `7d` / `+3 pts`

### 5.5 Biggest Belief Shifts

Purpose:

- This is the main story grid.
- It should show articles worth opening.
- It should not be a dashboard dump.

Current issues:

- Some cards still have raw or awkward titles.
- Some related markets can repeat across sections.
- Window/category filters are useful but can hide the fact that total visible stories are low.

Target:

- Cards should have complete subject, branch, movement, and why a reader should care.
- If card headline cannot be made clear, route to API-only or reject.
- The grid should use the best 24 to 48 stories, not just a handful, but only if they meet clarity and volume thresholds.
- All visible cards must have valid local story pages.

### 5.6 Story Pages

Purpose:

- The second page is the trust page.
- It is where PMN proves this is not a random movement scrape.
- It should read like a compact intelligence memo.

Current good:

- Story pages exist.
- Article sources are being shown.
- Market/source CTA exists.
- Structure is improving.

Current issues:

- External context can be missing or generic.
- Some page layout has empty vertical space.
- Polymarket link behavior has been unreliable.
- Article copy can still be template-driven.
- Social card elements and internal PMN sections can clutter the page.
- The image area should be planned even before image generation is live.

Target story page structure:

1. Header with PMN brand and one blue "Open on Polymarket" button.
2. Story title.
3. Compact odds move strip: previous probability, current probability, delta, window, volume.
4. Main image or image placeholder, sized strongly in the right rail or top feature area.
5. Neutral 5 to 6 line article synthesis based on real article sources and market movement.
6. Source contract section: what exactly the market asked.
7. Market context section: how to read the move and what time window matters.
8. Article sources section: linked external sources.
9. Related markets only if they add value.
10. Footer disclaimer: market-implied probability is not certainty and not trading advice.

Remove or hide from the reader-facing second page:

- `PMN Read` as a label.
- Duplicate Polymarket buttons.
- Social card developer links.
- Internal labels such as threshold crossing if they do not help the reader.
- Empty "outside context" labels.

Writing target:

The second page should not claim causality unless sourced. It should say:

```text
The market repriced after visible trading pushed the contract from X to Y over Z. Recent coverage around [topic] has focused on [source-backed context]. PMN reads the move as a pricing signal around [event], not proof that the outcome will happen. The useful part is the size and timing of the repricing relative to visible volume.
```

### 5.7 Fonts And Visual Polish

Current direction:

- User wants Apple-like premium typography.
- The latest font shift is better but still needs a final pass.

Target:

- Use one primary sans stack across the website.
- Use a high-quality system-style stack to mimic premium Apple feel without copying proprietary fonts:

```css
font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Segoe UI", sans-serif;
```

Note:

- `SF Pro` will work on Apple devices if available but will fall back elsewhere.
- For Windows, `Segoe UI` is acceptable.
- Avoid loading three Google font families unless there is a strong brand reason.

### 5.8 Accessibility And Mobile

Required before launch:

- All clickable elements should be at least 44px high on mobile.
- Story cards should have visible focus states.
- Ticker and asset marquee should pause on hover/focus.
- Auto-moving content should respect reduced-motion settings.
- No essential information should only be color-coded.
- External source links should have accessible labels.

---

## 6. Backend Audit As Product Engine

### 6.1 What The Backend Must Become

PMN backend is not just a fetcher. It is the business.

The backend must do five things better than anyone else:

1. Sense: detect meaningful market repricing across windows.
2. Understand: interpret event and branch structure.
3. Curate: choose what matters to readers and API customers.
4. Write: turn market movement into readable intelligence.
5. Learn: improve ranking and writing from engagement and outcomes.

### 6.2 Current Backend Strengths

- Event-first thinking layer exists.
- Movement windows exist or are planned across: 1h, 3h, 4h, 6h, 12h, 24h, 3d, 7d, 10d, 15d, 21d, 30d.
- Heisenberg long-window verification exists.
- Polymarket-only launch is supported in config.
- Budget controls exist for story generation.
- Research cache exists.
- Article packet fields exist.
- Tests have expanded.

This is a good foundation.

### 6.3 Critical Backend Gaps

#### Gap 1: Story lifecycle identity can drift

Observed issue:

- A DB story row had a New Hampshire slug while the story JSON inside had a Maine Senate headline/slug.

Why this matters:

- This can produce wrong URLs, 404s, and broken reader trust.
- A story about one event should never silently become another event because a cluster key matched too broadly.

Required fix:

- Story identity must be anchored to canonical event identity plus moved branch identity.
- `cluster_key` can help dedupe but must not be allowed to replace `event_slug + market_id` identity.
- If a new candidate is related but not the same event/branch, create a new story or reject as duplicate. Do not mutate an old story into a different one.

Acceptance:

- No story row can have a different `slug` outside and inside `story_json`.
- No story page URL can open a story whose headline references a different state/entity/market than the slug.
- Add a test for cluster collision: New Hampshire Senate and Maine Senate must not update each other.

#### Gap 2: Raw storage is not VPS-ready

Observed:

- `out/raw` is about 2.87 GB.
- `pmn.db` is about 1.12 GB.
- Feature rows exceed 336k.

Required fix:

- Purge existing raw archives for launch mode.
- Disable raw archive permanently by default.
- Add a retention job that actually prunes snapshots and feature rows, not just raw archives/job logs.
- Store compact aggregates, not full repeated snapshots.

VPS target:

- `out` under 300 MB in normal operation.
- `pmn.db` under 500 MB.
- Raw archive: 0 MB unless manually enabled in debug mode.
- Feature store: bounded by retention and aggregation.

#### Gap 3: Kalshi must be put on launch hold cleanly

Observed:

- DB and static API still contain Kalshi traces.
- Kalshi logo file is invalid.
- Kalshi source health appears contradictory across payloads.

Required fix:

- Add `launch_source_policy = polymarket_only`.
- Public homepage: no Kalshi.
- Public API: no Kalshi unless endpoint explicitly says experimental.
- Source health should not show Kalshi as active if it is intentionally disabled.
- Move old Kalshi rows to dormant state or exclude them by source policy at query layer.

#### Gap 4: Writing quality gates are not strict enough

Observed:

- "odds falls", "odds rises", "odds jumps" appear.
- Some story titles start with lowercase.
- Some titles are raw contract fragments.

Required fix:

Add a copy QA layer that rejects or rewrites:

- `odds falls`, `odds rises`, `odds jumps`, `odds slides`, `odds surges`, `odds collapses`.
- Headline starts with `will`, `who will`, `which`, `what will`.
- Lowercase first character unless asset ticker.
- Generic phrases like `draws prediction-market interest`.
- Missing branch/entity in multi-branch event.
- Headline length too long for surface.

Acceptance:

- Zero grammar failures in homepage payload.
- Zero grammar failures in story page titles.
- Zero generic ticker labels.

#### Gap 5: Research is present but not yet a premium article brain

Current:

- Research cache exists.
- Research source fetch exists or is stubbed/fallback.
- Second pages can show article sources.

Gap:

- The page needs a 5 to 6 line neutral synthesis from sources.
- The synthesis should use source commonality, not just list links.
- It should never hallucinate why odds moved.

Required design:

```text
Research fetch -> source dedupe -> source relevance scoring -> compact source bullets -> article synthesis -> citation/source list
```

Article synthesis must distinguish:

- What the market did.
- What external news is saying.
- What PMN can infer safely.
- What PMN cannot know.

#### Gap 6: Learning loop exists but is not alive

Observed:

- `signal_feedback`: 0.
- `api_usage`: 0.
- Ranker fallback is likely deterministic because there is no feedback.

Required fix:

- Add frontend telemetry for story impressions, clicks, dwell time, source clicks, ticker clicks, asset clicks.
- Add API usage telemetry when API is served by FastAPI.
- Add a daily learning job that updates ranking weights from actual behavior.
- Add editor labels manually for top stories during early launch.

Self-learning should not mean uncontrolled AI rewriting everything. It should mean:

- Learn which topics users click.
- Learn which windows matter.
- Learn which headline variants work.
- Learn which API signals customers use.
- Learn which false positives should be demoted.

---

## 7. Backend Target Flow

This is the desired production flow.

```mermaid
flowchart TD
    A["Every 15 minutes"] --> B["Fetch current Polymarket events and markets"]
    B --> C["Build transient event graph in memory"]
    C --> D["Cheap local gate: open, active, volume, clarity, source quality"]
    D --> E["Event shortlist"]
    E --> F["Check tiny cache: already checked or published?"]
    F --> G["Heisenberg verification for long windows, max 50 calls"]
    G --> H["Movement policy: 1h to 30d thresholds"]
    H --> I["Event/branch scoring"]
    I --> J["Lifecycle manager"]
    J --> K["Update existing story if same event/branch"]
    J --> L["Create new story if new qualified event/branch"]
    J --> M["Expire story if window TTL is over and requalification fails"]
    K --> N["Reporter and article synthesis"]
    L --> N
    M --> O["Archive/hide from public"]
    N --> P["Homepage payload"]
    N --> Q["Story page"]
    N --> R["API feed"]
    N --> S["Social queue, disabled/review-only until social launch"]
```

### 7.1 Lifecycle Rules

The user expectation is correct: turning off the laptop should not erase product memory. Restarting should load last deployment memory and only re-evaluate items due for review.

Required lifecycle model:

Each story should store:

- `story_id`.
- `story_slug`.
- `canonical_event_id`.
- `canonical_event_slug`.
- `market_id`.
- `branch_label`.
- `dedupe_key`.
- `first_published_at`, which never changes after first publication.
- `published_at`, kept only for backward compatibility or first-publish time.
- `last_seen_at`.
- `last_refreshed_at`.
- `last_requalified_at`.
- `last_rewritten_at`.
- `expires_at`.
- `next_review_at`.
- `last_qualified_window`.
- `last_qualified_delta`.
- `last_probability`.
- `last_volume`.
- `status`: `published`, `updated`, `expired`, `api_only`, `archived`.

Review logic:

- Every 15 minutes, scan for new qualified candidates.
- Existing stories stay visible until their review clock.
- If a story is not due for review, update lightweight stats only if current data is available.
- If due for review, re-check whether the event/branch still qualifies.
- If it moved further in either direction, update the story stats and maybe headline.
- If it no longer qualifies, expire it or move to archive/API-only.

Recommended TTL:

| Window | Public TTL | Requalification |
|---|---:|---|
| 1h | 12h | Must still have 5+ point move from relevant baseline or new move since publish. |
| 3h | 12h | Same as 1h, or 6+ point threshold if homepage is crowded. |
| 4h | 12h | Same as 3h. |
| 6h | 18h | Must still be meaningful or have follow-on movement. |
| 12h | 24h | Must still hold narrative relevance. |
| 24h | 36h | Keep if move and volume remain meaningful. |
| 3d | 72h | Recheck at 72h; expire if move no longer qualifies. |
| 7d | 7d | Recheck weekly; keep only if still a major repricing or still high relevance. |
| 10d | 7d public display, then archive unless requalified | Use as a mid-window belief shift, not stale homepage filler. |
| 15d | 7d public display, then archive unless requalified | Long-window stories should not stay for 15 more days automatically. |
| 21d | 7d public display, then archive unless requalified | Use as context, not stale homepage filler. |
| 30d | 7d public display, then archive unless requalified | Major monthly repricing can appear but should be reviewed weekly. |

Why not keep 30d stories for 30 days?

- The move happened over a 30-day lookback, but the article itself becomes stale quickly.
- Long-window stories are best as "major repricing" features, not permanent homepage slots.

### 7.2 Movement Thresholds

Recommended public thresholds:

| Window | Minimum move | Strong move | Notes |
|---|---:|---:|---|
| 1h | 5 pts | 10 pts | Needs volume and clarity. |
| 3h | 5 pts | 10 pts | Can be homepage if important. |
| 4h | 5 pts | 10 pts | Same as 3h. |
| 6h | 5 pts | 10 pts | Useful for fresh shifts. |
| 12h | 5 pts | 10 pts | Main daily movement layer. |
| 24h | 5 pts | 10 pts | Core homepage signal. |
| 3d | 10 pts | 15 pts | Short-term trend. |
| 7d | 10 pts | 15 pts | Weekly intelligence. |
| 10d | 20 pts | 25 pts | Major mid-window repricing only. |
| 15d | 20 pts | 25 pts | Major repricing only. |
| 21d | 20 pts | 30 pts | Major repricing only. |
| 30d | 20 pts | 30 pts | Major repricing only. |

Volume gate:

- Default public gate: $50K activity.
- Exception gate: $15K only for globally important topics with very clear market structure.
- API-only can include lower-volume niche signals if clearly labeled and useful.

### 7.3 Event-First Scoring

Scoring should be event-aware, not raw-market-first.

Candidate score:

```text
signal_score =
  movement_strength
  + volume_strength
  + liquidity_strength
  + event_importance
  + branch_clarity
  + source_confidence
  + freshness_or_window_value
  + multi_branch_confirmation
  - duplicate_penalty
  - weirdness_penalty
  - ambiguity_penalty
```

Important:

- "Interesting to the public" is different from "large move".
- A celebrity/culture market can qualify if volume and public attention are real.
- Sports should not be automatically rejected, but should be routed lower unless event importance or volume is exceptional.
- Asset and finance must be separated.

---

## 8. API Audit As A Paying Developer

### 8.1 Current API Problems

The API currently has real value but does not feel like a paid product.

Observed:

- `out/api/v1/signals.json` is about 6 MB.
- It exposes about 1,000 signals.
- It includes internal fields, duplicated naming styles, and `edge` wrappers.
- It includes some Kalshi items despite Polymarket-only launch.
- `live-moves.json` is empty.
- Static API docs expose raw JSON links.
- Auth and rate limit modules exist but are not obviously enforced in public static JSON.
- API usage table is empty.

### 8.2 What API Customers Actually Want

API users do not want a raw newsroom dump. They want edge.

Core API use cases:

1. Fresh movement feed for trading alerts.
2. Long-window repricing feed for research.
3. Asset-pricing feed.
4. Event intelligence feed.
5. Story/article feed for media consumers.
6. Webhooks for large movements.
7. Source-market link and exact evidence for every item.

### 8.3 API v1 Contract

Create a clean paid API contract separate from internal frontend payloads.

Recommended endpoints:

```text
GET /api/v1/signals
GET /api/v1/signals/{id}
GET /api/v1/events
GET /api/v1/events/{event_id}
GET /api/v1/moves/live
GET /api/v1/moves/long-window
GET /api/v1/assets
GET /api/v1/stories
GET /api/v1/health
POST /api/v1/webhooks
```

Query parameters:

```text
source=polymarket
window=1h|3h|4h|6h|12h|24h|3d|7d|15d|21d|30d
category=politics|world|finance|crypto|asset_pricing|culture|sports
min_delta=5
min_volume=50000
route=homepage_story|api_only|asset_rail|finance_section|top_ticker
limit=50
cursor=...
```

Naming note:

- Public UI may call the top strip `ticker` or `live moves`.
- Backend/API may use `top_ticker` as an internal route, but API docs should expose one stable public term, preferably `ticker` or `live_moves`, not both.

Signal object should be slim:

```json
{
  "id": "string",
  "eventId": "string",
  "marketId": "string",
  "source": "polymarket",
  "category": "politics",
  "window": "24h",
  "label": "Pizza Hut acquisition odds jump",
  "headline": "Pizza Hut acquisition odds jump after visible repricing",
  "probability": 0.54,
  "previousProbability": 0.42,
  "deltaPoints": 12,
  "volume": 620000,
  "liquidity": 110000,
  "confidence": 0.76,
  "importanceScore": 82.4,
  "sourceUrl": "https://polymarket.com/...",
  "storyUrl": "https://pmn.example/stories/...",
  "publishedAt": "2026-06-06T04:00:00Z",
  "updatedAt": "2026-06-06T04:15:00Z"
}
```

Avoid:

- Duplicated snake_case and camelCase.
- Internal route/debug fields unless `debug=true`.
- 1,000 items by default.
- Kalshi items in Polymarket-only launch API.
- Empty live endpoints without explanation.

### 8.4 API Acceptance Criteria

Before charging:

- API response under 500 KB by default.
- Pagination works.
- Auth works.
- Rate limits work.
- Usage logging works.
- OpenAPI spec exists.
- Examples exist in Python and JavaScript.
- `live-moves` is either populated or renamed/hidden.
- All items include exact `sourceUrl`.
- No broken source URLs.
- No story URL returns 404.
- Public API has stable field names.

---

## 9. Storage And VPS Plan

### 9.1 Current Problem

The planned VPS is small: around 1 GB RAM and 6 GB storage.

Current PMN generated state is too heavy:

- Raw archive alone is about 2.87 GB.
- SQLite DB is about 1.12 GB.
- Together, this is too close to the storage limit before logs, OS, dependencies, and growth.

### 9.2 Launch Storage Policy

Do not store the full market universe.

Store:

- Tiny lifecycle memory.
- Current selected market state.
- Compact story metadata.
- Compact signal rows.
- Heisenberg cache keys/results.
- Research cache.
- Feedback events.
- API usage logs.

Do not store:

- Full raw Polymarket payloads.
- Full Kalshi universe.
- Repeated raw snapshots for every market forever.
- Full Heisenberg responses beyond compact verified windows.

### 9.3 Retention Targets

Recommended:

- Raw archives: disabled, delete after 24h if debug mode enabled.
- Market snapshots: keep 3 to 7 days raw max.
- Feature store: keep 7 to 14 days, aggregate old features.
- Story variants: keep only active/champion plus last N test variants.
- Research cache: 24h to 7d depending on topic.
- API usage logs: aggregate daily, purge raw after 30 days.

### 9.4 Required Maintenance Commands

Add scripts:

```text
scripts/cleanup_raw_archives.py
scripts/prune_sqlite.py
scripts/vacuum_db.py
scripts/storage_report.py
scripts/retention_cycle.py
```

Acceptance:

- `python scripts/storage_report.py` shows:
  - DB size.
  - raw archive size.
  - row counts by table.
  - estimated days until full.
- Retention cycle can run safely every day.
- SQLite VACUUM is scheduled only when safe.

---

## 10. Writing Engine And Editorial Brain

### 10.1 Current Writing Problem

PMN has a strong data engine but writing still sometimes feels like:

- Contract text turned into sentence.
- Template headline with numbers.
- Internal explanation instead of reader explanation.
- Generic "prediction market interest" language.

The writing layer must become a separate product engine.

### 10.2 Surface-Specific Copy Contracts

Every signal should have separate fields:

- `tickerLabel`
- `tickerContext`
- `assetLabel`
- `assetContext`
- `cardHeadline`
- `cardDek`
- `storyHeadline`
- `storyLede`
- `articleSynthesis`
- `sourceContract`
- `marketContext`
- `socialHeadline`
- `apiLabel`

Do not reuse one headline everywhere.

### 10.3 Grammar And Meaning Gate

Add a final copy validation function:

```text
validate_public_copy(item, surface)
```

It should check:

- Grammar.
- Entity presence.
- Branch presence.
- No raw question phrasing.
- No generic wording.
- Surface length.
- No unsupported causality.
- No internal PMN process language.
- No repeated phrase across too many cards.

If validation fails:

- Try deterministic rewrite.
- If still failing, send to premium model only if high-value.
- If still failing, route API-only or reject.

### 10.4 Premium Model Usage

The premium model should not run on every refresh for every market.

Use premium model only for:

- Top 3 to 5 homepage candidates.
- Any story selected for social posting.
- New, reframed, or top-ranked story pages requiring article synthesis. Do not resynthesize every story page every 15 minutes.
- Rewrite failures on high-importance signals.
- Daily editorial calibration.

Everything else should be deterministic/rule-based.

This protects budget while preserving quality.

### 10.5 Article Synthesis Engine

The second page article should be built from:

- Market move evidence.
- Source contract.
- Related event branches.
- External article sources.
- Safe synthesis.

Prompt structure for premium model:

```text
You are writing a neutral PMN intelligence memo.
Do not claim the market moved because of a source unless the source explicitly supports timing.
Write 5 to 6 lines.
Mention the exact probability move and window.
Mention visible volume.
Summarize common external context from sources.
End with a market-implied probability caveat in plain language.
No hype. No trading advice. No internal PMN process language.
```

---

## 11. Heisenberg Strategy

### 11.1 Correct Role

Heisenberg is not the first scan. It is the historical verification layer.

Correct order:

```text
Polymarket current universe
-> event graph
-> cheap shortlist
-> Heisenberg for selected candidates
-> verified long-window movement
-> scoring
```

Do not:

- Query Heisenberg for every market.
- Store full Heisenberg responses forever.
- Use Heisenberg to fix poor event thinking after the fact.

### 11.2 Budget

Current locked budget:

- Max 50 Heisenberg calls per 15-minute cycle.

Recommended launch allocation:

- 20 calls reserved for published/lifecycle stories needing recheck.
- 20 calls for new candidate shortlist.
- 5 calls for asset rail.
- 5 calls for emergency/major event exceptions.

These buckets share the same 50-call ceiling. They are not separate budgets.

### 11.3 Cache

Cache key:

```text
source:event_slug:market_id:window
```

Cache fields:

- `last_checked_at`.
- `previous_probability`.
- `current_probability`.
- `delta_points`.
- `window`.
- `confidence`.
- `expires_at`.

TTL:

- 1h/3h/4h: 15 to 30 minutes.
- 12h/24h: 30 to 60 minutes.
- 3d/7d: 2 to 6 hours.
- 15d/21d/30d: 6 to 12 hours.

---

## 12. Self-Learning Engine

### 12.1 What Exists

Infrastructure exists:

- `story_events`.
- `signal_feedback`.
- `model_versions`.
- `prediction_logs`.
- `story_variants`.
- `feature_store`.
- `editor_labels`.
- Learning/ranker modules.
- Bandit/variant concepts.

But the loop is not active enough because feedback tables are empty.

### 12.2 What Needs To Happen

Learning flow:

```mermaid
flowchart TD
    A["Reader sees story"] --> B["Impression event"]
    B --> C["Click or no click"]
    C --> D["Dwell time"]
    D --> E["Source click"]
    E --> F["Share or return"]
    F --> G["Feedback score"]
    G --> H["Ranker training"]
    H --> I["New scoring weights"]
    I --> J["Champion/challenger test"]
    J --> K["Better homepage and API ranking"]
```

For API:

```mermaid
flowchart TD
    A["API customer requests feed"] --> B["Usage log"]
    B --> C["Endpoint and filters"]
    C --> D["Signal clicked or pulled repeatedly"]
    D --> E["Customer engagement score"]
    E --> F["API-specific ranker"]
```

### 12.3 Feedback Features

Track:

- Story impression.
- Story card click.
- Ticker click.
- Asset rail click.
- Story dwell time.
- Source market click.
- External article source click.
- Return visit.
- Copy variant shown.
- Surface shown.
- Window.
- Category.
- Market volume.
- Move size.
- Whether story later remained true/relevant.

### 12.4 Early Manual Labels

Before enough users:

- Manually label top stories each day:
  - `great`.
  - `good`.
  - `okay`.
  - `bad`.
  - `unclear`.
  - `duplicate`.
  - `unimportant`.
  - `bad writing`.

This gives the ranker a seed before traffic.

---

## 13. Social And Image Engine

### 13.1 Why It Matters

Social is the distribution engine. PMN can have a great backend, but if the social post is boring or confusing, nobody enters the funnel.

### 13.2 Required Social Pipeline

Launch-state clarification:

- The pipeline below is the future social system, not the default 15-minute launch runner.
- Until social is explicitly activated, social queueing, image prompt queueing, image generation, and live X posting should stay disabled or review-only.

```text
Top event story
-> social candidate scoring
-> premium model social rewrite
-> image prompt packet
-> image generation
-> visual QA
-> post draft
-> source/story link
-> publish or hold
-> engagement feedback
```

### 13.3 Image Generation

Current launch state:

- Image generation stays off.
- Image prompt queue stays off unless manually enabled for testing.
- Static/fallback article images are acceptable until the image prompt system is designed.

When image generation is later activated, generate images only for:

- Top story.
- Social posts.
- Maybe top 3 story pages.

Do not generate images for every signal.

Image prompt packet should include:

- Event topic.
- Public figure/company/asset if relevant.
- Mood.
- Do not imply certainty.
- No copyrighted logos unless allowed or represented as abstract context.
- PMN visual style.
- Space for headline overlay if needed.

### 13.4 Story Page Image Slot

Even before image generation is active:

- Keep a strong image placeholder.
- Use the same visual slot on homepage lead and second page. For now this can be a static/fallback image; later it can be the generated article image.
- Do not let placeholder create empty ugly space.

---

## 14. Trust, Legal, And Credibility

### 14.1 Needed Pages

Add or improve:

- About PMN.
- Methodology.
- API docs.
- Editorial standards.
- Contact.
- Disclaimer.
- Privacy/telemetry notice.

### 14.2 Language Standard

PMN must never say:

- "This will happen."
- "Insiders know."
- "Guaranteed."
- "Because of this article, odds moved."

PMN can say:

- "The market implies..."
- "Visible trading repriced..."
- "External coverage has focused on..."
- "This is a signal of market attention, not proof."

### 14.3 Source Transparency

Every story should show:

- Source market.
- Exact contract.
- Current probability.
- Previous probability.
- Time window.
- Volume.
- External article sources if used.

---

## 15. Priority Roadmap

### Phase 0: Freeze And Cleanup

Goal: stop the product from leaking obvious broken states.

Tasks:

- Remove or hide Kalshi from all launch public surfaces.
- Fix or remove invalid Kalshi logo file.
- Purge `out/raw` archives or move them to non-launch backup.
- Add storage report script.
- Ensure source health is consistent across `data.json`, frontend, and API.
- Ensure all Polymarket buttons use valid event/market URLs.
- Ensure no generated story page returns 404.

Acceptance:

- Homepage is Polymarket-only.
- Static API is Polymarket-only unless endpoint is explicitly experimental.
- Storage footprint is under 1 GB after cleanup.
- All source CTAs work.

### Phase 1: Copy Quality Gate

Goal: eliminate trust-killing writing mistakes.

Tasks:

- Add public copy validator.
- Ban `odds falls/rises/jumps/slides/surges/collapses`.
- Ban raw question headlines on public homepage.
- Add branch/entity-required validation.
- Validate story page titles too, not just homepage labels.
- Add test fixtures for all known bad examples.

Acceptance:

- Zero grammar failures in generated payloads.
- Zero generic "Election odds fall" labels.
- Every ticker item makes sense in under 2 seconds.

### Phase 2: Lifecycle Identity Hardening

Goal: make story memory reliable across laptop restarts and VPS cycles.

Tasks:

- Add canonical story identity table/fields.
- Separate `cluster_key` dedupe from `event_slug + market_id` identity.
- Prevent cross-event story mutation.
- Add review clocks and expiry clocks.
- Load last deployment memory on startup.
- Update existing articles only if same canonical event/branch.

Acceptance:

- Restart does not reshuffle all articles.
- Stories inside their TTL remain visible.
- Expired stories are removed only after requalification fails.
- No slug/story JSON mismatch.

### Phase 3: Event-First Brain V2

Goal: make PMN select better stories from events, not raw markets.

Tasks:

- Build transient event graph every cycle.
- Keep only tiny event/story cache.
- Improve event classification.
- Improve branch labeling.
- Improve event importance scoring.
- Add explicit asset vs finance separation.
- Add duplicate suppression at event and branch level.

Acceptance:

- Asset rail has no market-cap/IPOs/Fed items.
- Finance section gets finance items.
- Same event does not appear twice in visible story grid unless branches are clearly different and valuable.
- Event packet quality is test-covered.

### Phase 4: Second Page Premium Article

Goal: turn story pages into intelligence memos.

Tasks:

- Finalize second-page layout.
- Add image slot.
- Use one blue Polymarket CTA.
- Write 5 to 6 line neutral synthesis from external sources.
- Keep source contract and market context only.
- Remove PMN Read/social-card/internal labels.
- Add article source relevance scoring.

Acceptance:

- Every biggest-belief story has a valid story page.
- Every story page has article sources or gracefully says no external source was used.
- Article synthesis is neutral and readable.
- No duplicate Polymarket buttons.
- Image placeholder looks intentional.

### Phase 5: API Product V1

Goal: make the API sellable.

Tasks:

- Create slim API schema.
- Add pagination.
- Add filters.
- Split feeds by use case.
- Hide internal fields by default.
- Wire auth/rate limits to actual served API if using FastAPI.
- Log usage.
- Create OpenAPI spec and docs.

Acceptance:

- Default response under 500 KB.
- `GET /signals?window=24h&min_delta=5` works.
- API usage logs populate.
- Auth and rate limits are verified by tests.

### Phase 6: Storage And VPS Hardening

Goal: run safely on small VPS.

Tasks:

- Disable raw archives.
- Add retention job.
- Prune feature store.
- Vacuum DB safely.
- Add disk/RAM monitor.
- Add backup strategy for tiny memory only.

Acceptance:

- Runs under 1 GB RAM.
- Keeps disk under 60 percent of 6 GB VPS.
- Survives restart.
- Does not corrupt SQLite.

### Phase 7: Learning Loop Activation

Goal: make the brain improve from real behavior.

Tasks:

- Add frontend telemetry JS.
- Add API usage telemetry.
- Add feedback aggregation job.
- Seed editor labels.
- Train ranker once daily.
- Add champion/challenger story headline variants.

Acceptance:

- `signal_feedback` is no longer empty after traffic.
- Ranker uses feedback when enough data exists.
- Dashboard shows what improved and what got demoted.

### Phase 8: Social/Image Automation

Goal: turn PMN into a distribution machine.

Launch-state clarification: this phase is post-launch or review-only. It should not turn on automatic image generation or live social posting until Phase 0-7 reliability is stable.

Tasks:

- Select top social candidates.
- Generate image prompt packets after the image prompt system is approved.
- Generate images for top story/social only after image generation is explicitly enabled.
- Produce X post drafts.
- Add review/hold mode.
- Track social engagement back into feedback.

Acceptance:

- One-click or scheduled post flow works.
- Social image exists for top story.
- Engagement is measured.

### Phase 9: Kalshi Reintroduction

Goal: add Kalshi only when it improves the product.

Tasks:

- Fix Kalshi collector reliability.
- Build Kalshi event grouping.
- Validate market URLs.
- Fix logo.
- Add source-specific tests.
- Keep Kalshi in experimental API first, then homepage later.

Acceptance:

- Kalshi signals are as clean as Polymarket signals.
- No broken source badges.
- No source-health contradiction.

---

## 16. Specific Bugs And Risks To Fix

P0 bugs:

- Invalid Kalshi logo file saved as `.ico`.
- Story lifecycle can mismatch slug and story JSON.
- Static API includes Kalshi despite launch policy.
- API payload is too large and internal.
- `live-moves` endpoint is empty while docs imply it is useful.
- Grammar: `odds falls/rises/jumps/slides/surges/collapses`.
- Raw archives are too large for VPS.

P1 risks:

- Research context may be empty or generic.
- Article source synthesis can become hallucinated if not constrained.
- Asset rail may repeat same asset too many times.
- Homepage may show too few visible articles because allocator is too strict or because filters hide many.
- Ranking cannot learn because no feedback data flows in.

P2 polish:

- Improve search experience.
- Improve mobile image/story page layout.
- Add loading skeletons.
- Add API docs with copyable examples.
- Add "why PMN" methodology clarity.

---

## 17. Test Plan Required For 95+

### 17.1 Backend Tests

Add tests for:

- Polymarket event -> branches packet.
- Market with `events[]` links to event title/slug.
- `groupItemTitle` becomes branch label.
- Multi-branch event uses moved branch, not strongest branch.
- Kalshi hidden under launch policy.
- Event lifecycle survives restart.
- Cluster collision does not mutate one story into another.
- Long-window Heisenberg budget never exceeds 50.
- Recently checked event/market is skipped.
- Low-volume candidate does not call Heisenberg.
- 30d/21d/15d stories expire/review weekly, not after full lookback period.

### 17.2 Copy Tests

Add tests for:

- No `odds falls/rises/jumps/slides/surges/collapses`.
- No raw `Will...` or `Who will...` public headlines.
- No lowercase-leading story titles unless asset ticker.
- Ticker label length.
- Asset label length.
- Branch/entity presence.
- Story article synthesis does not claim unsupported causality.
- External sources are listed if used.

### 17.3 Frontend Tests

Add tests for:

- Every homepage story link returns 200.
- Every Polymarket source link starts with `https://polymarket.com/`.
- Asset rail has no duplicate asset/direction unless target differs.
- Ticker excludes assets.
- Visible story grid has no duplicate event.
- Reduced-motion setting pauses marquees.
- Mobile layout does not overflow.

### 17.4 API Tests

Add tests for:

- Auth required on paid endpoints.
- Rate limit blocks excessive calls.
- Pagination works.
- Filters work.
- Response schema is stable.
- Default response size is below target.
- No internal-only fields without `debug=true`.
- No Kalshi in launch API.

### 17.5 Storage Tests

Add tests for:

- Raw archive disabled by default.
- Retention prunes expected rows.
- Storage report works.
- DB vacuum/maintenance command does not corrupt DB.
- Pipeline can run after simulated restart.

---

## 18. Kimi vs Codex Task Split

Kimi is useful for labor-heavy backend implementation and test scaffolding. Codex should own final review, frontend polish, product judgment, and high-risk architecture decisions.

### Good Kimi Tasks

- Add tests for lifecycle, copy QA, API schema, storage retention.
- Implement retention scripts.
- Implement API pagination/filtering.
- Add story identity fields and migrations.
- Add event-first packet tests.
- Add source policy filters.
- Add storage reports.

### Codex Should Own

- Final frontend changes.
- Final second-page visual layout.
- Copy standard and validation rules.
- Event/story identity design review.
- API contract review.
- Bug verification.
- Localhost/browser QA.
- Any work involving user-facing writing quality.

### User Decisions Needed Later

- Final PMN public tagline.
- Whether API is static-file-first or FastAPI-first at launch.
- Whether social posting should be fully automatic or review-first.
- Which external research provider to use long-term.
- Whether to self-host fonts/assets.

---

## 19. Definition Of 95+

PMN becomes 95+ when the following are true:

Viewer:

- A new visitor understands PMN in 10 seconds.
- The ticker makes sense without decoding Polymarket grammar.
- The top story feels important.
- Asset rail feels like real asset intelligence.
- Story pages read like premium intelligence memos.
- No obvious grammar or broken-link bugs.

API user:

- Can request fresh signals by window/category/source.
- Can trust every source URL and story URL.
- Gets compact, typed, documented responses.
- Can build alerts from the API in under 10 minutes.
- Sees why PMN offers edge beyond raw Polymarket.

Backend operator:

- Pipeline runs every 15 minutes.
- Restart preserves memory.
- Storage stays bounded.
- Heisenberg calls stay under budget.
- Premium AI only runs where it matters.
- Logs and health reveal failures clearly.

Founder/investor:

- Product shows a clear moat: event-first thinking, long-window verification, curation, writing, feedback learning.
- Demo does not rely on excuses.
- Backend is not just data collection; it is a synthesizer.
- Social and API have credible monetization paths.

---

## 20. Immediate Next 10 Actions

1. Purge or archive outside-launch `out/raw` files and add a storage report.
2. Enforce Polymarket-only source policy across homepage and static API.
3. Fix story lifecycle identity so story slug, DB row, and story JSON cannot disagree.
4. Add grammar/copy validator for all public surfaces.
5. Fix ticker verbs and generic labels.
6. Make asset rail one best row per asset/direction unless target differs meaningfully.
7. Finalize second-page layout and article synthesis.
8. Slim API schema and add pagination/filtering.
9. Add frontend/API telemetry to activate learning.
10. Add restart test proving old valid stories remain visible until review/expiry.

If these 10 are completed cleanly, PMN should move from roughly 55/100 to around 75-80/100. The remaining climb to 95+ comes from API productization, active learning, social automation, premium writing, and operational hardening.

---

## 21. Hermes Always-On Autonomy Audit

Additional scan focus: can PMN run under Hermes, refresh every 15 minutes, update/renew/remove articles correctly, keep image generation off for now, and survive weeks or months without manual babysitting?

Short answer: not yet. The core loop exists, and the architecture is close, but it is not production-autonomous yet. It can run cycles. It cannot yet be trusted to run for months on a small VPS without process supervision, retention scheduling, stronger lifecycle timestamps, queue limits, source-policy filtering, and daily budget controls.

Current autonomy rating: 60/100.

Target autonomy rating before VPS launch: 90+/100.

### 21.1 What Is Already Good

These parts are real and useful:

- `pmn/orchestrator/runner.py` has `run_forever()`.
- Default refresh interval is `900` seconds, which matches the 15-minute plan.
- The runner uses a lock file to avoid overlapping cycles.
- The runner catches cycle errors and continues into the next cycle.
- `pmn/newsroom/lifecycle.py` exists and separates new story, update, refresh, cool, and archive decisions.
- `CycleBudget` exists and defaults image generation to `0`.
- `HermesWriter` is currently called with `llm_client=None`, so copy is deterministic and no Hermes/LLM tokens are spent in the current story generation path.
- `pmn/media/image_prompts.py` only creates image prompts/queue data; it does not generate images.
- X posting is safe by default. `pmn/social/x_client.py` forces dry-run unless `PMN_ENABLE_X_POSTING=1`.
- Latest observed cycle budget showed `image_generations: 0`.

This means PMN is not accidentally generating images right now, which is the correct decision until image prompts and social posting are separately designed.

### 21.2 What Is Not Ready For Months-Long Hermes Operation

#### P0: Process supervision is missing

`run_forever()` is a Python loop. That is not enough for a VPS.

If the process dies, the code does not restart itself. Hermes or the VPS must run PMN under a supervisor.

Required:

- Use `systemd`, `supervisord`, `pm2`, Docker restart policy, or a Hermes-native process supervisor.
- Auto-restart on crash.
- Write logs to rotating files.
- Expose last successful cycle time.
- Alert if no successful cycle in 30 minutes.

Acceptance:

- Kill the process manually.
- Supervisor restarts it.
- New cycle starts within 60 seconds.
- `out/jobs/latest_cycle.json` updates after the next cycle.

#### P0: Latest saved cycle can become stale while localhost still serves old files

Observed:

- Latest saved pipeline cycle was `2026-06-05T11:06:20Z`.
- A health command produced fresh output on `2026-06-06`, but the saved cycle file had not updated.

Meaning:

- Localhost can serve the last generated static files even when the 15-minute backend loop is not actually running.
- A viewer may think the site is live when it is only serving the previous build.

Required:

- Homepage should show backend freshness from `latest_cycle.json`, not only static payload generation time.
- If last successful publish is older than 30 minutes, show an internal ops warning and optionally hide "live" language.
- Dashboard should show `last_cycle_at`, `last_success_at`, `last_publish_at`, and `cycle_age_minutes`.

Acceptance:

- If orchestrator stops for 45 minutes, dashboard shows stale state.
- Public homepage does not pretend data is live if publish age is stale.

#### P0: Lock stale time is too short for long cycles

Current:

- Lock stale time is 600 seconds, or 10 minutes.
- Refresh interval is 900 seconds, or 15 minutes.

Risk:

- If a cycle legitimately runs longer than 10 minutes, another process can treat the lock as stale and start a second cycle.
- This can create overlapping DB writes and corrupted/contradictory publish outputs.

Required:

- Make lock stale time at least 2x the configured interval, or add heartbeat updates to the lock file.
- Lock file should include PID, start time, last heartbeat, and command.
- If PID is alive, do not delete lock just because mtime is old.

Recommended:

```text
lock_stale_seconds = max(1800, cycle_interval_seconds * 2)
```

Better:

```text
cycle starts -> write lock
each major job -> touch lock heartbeat
new process checks PID + heartbeat
only remove if PID dead or heartbeat older than hard timeout
```

#### P0: Retention is not part of the always-on loop

Current:

- `run_forever()` does not run retention.
- `run_retention()` currently calls raw archive cleanup and job log cleanup.
- Snapshot and rollup cleanup functions exist, but they are not called from `run_retention()`.
- Current dry-run reported about `3.01 GB` of raw archives could be deleted.

Risk:

- On a 6 GB VPS, PMN can fill disk and fail.
- SQLite can grow until writes fail.
- Generated API/frontend files can keep expanding if not bounded.

Required:

- Add scheduled retention inside the runner or a separate daily cron.
- Include snapshot cleanup, hourly rollup cleanup, daily rollup cleanup, feature-store cleanup, social queue cleanup, and story variant cleanup.
- Add a hard disk guard: if free disk < 20 percent, skip nonessential jobs and run emergency cleanup.

Recommended runner behavior:

```text
Every 15 minutes:
  run normal PMN cycle

Every 6 hours:
  run light retention
  prune old social queue rows
  prune stale research cache

Every 24 hours:
  run full retention
  VACUUM if safe
  write storage report
```

Acceptance:

- `out/raw` remains near 0 MB in launch mode.
- DB stays under agreed size.
- VPS never fills because of raw payloads.

#### P0: Story expiry clocks can be distorted by `published_at` rewrites

Current risk in `job_publish_frontend_gen2()`:

- The DB upsert writes `published_at = utc_now()` every time a story is persisted.
- Lifecycle age often reads from `published_at` or `created_at`.
- This can reset the apparent age of an existing story every cycle.

Why it matters:

- A 1h story that should expire/review after 12h may keep looking newly published if `published_at` is refreshed every cycle.
- Archive logic using `published_at` can fail to age stories correctly.
- User expectation is clear: stories should have memory, but they should not become immortal because a refresh touched them.

Required fix:

Separate timestamps:

- `first_published_at`: never changes.
- `last_refreshed_at`: updates every data refresh.
- `last_requalified_at`: updates only when story meets its movement gate again.
- `last_rewritten_at`: updates only when copy changes.
- `last_seen_at`: updates when source market/event is still present.
- `expires_at`: explicit next expiry/review boundary.
- `next_review_at`: explicit next lifecycle decision time.

Rules:

- Never overwrite `first_published_at`.
- Use `first_published_at` or `last_requalified_at` for TTL/expiry decisions.
- Use `last_refreshed_at` only for "numbers updated" display.
- Use `last_rewritten_at` for token budget decisions.

Acceptance:

- Run 10 cycles. `first_published_at` stays fixed.
- `last_refreshed_at` changes.
- A story expires when its original/requalified window expires.
- Refreshing stats does not reset shelf life.

#### P0: Existing story matching still allows broad cluster risk

Current:

- `find_existing_story()` matches by `market_id` first, then `cluster_key`.

Risk:

- `cluster_key` can be too broad.
- A story can update into a different but related event if cluster identity is not strict enough.

Required:

- Match existing stories by canonical identity:
  - exact `market_id`, or
  - exact `event_slug + branch_label`, or
  - exact `dedupe_key`.
- Use `cluster_key` only for duplicate suppression, not story mutation.
- If cluster match exists but canonical event differs, do not update old story. Either publish new, route lower, or reject duplicate.

Acceptance:

- New Hampshire Senate cannot update into Maine Senate.
- One branch in a multi-branch event cannot overwrite another branch story unless explicitly intended.

### 21.3 Article Renewal Logic: Desired Behavior

Hermes/autonomous PMN should treat articles like living newsroom objects, not disposable files.

Each cycle should do this:

```mermaid
flowchart TD
    A["15-minute refresh starts"] --> B["Fetch current Polymarket state"]
    B --> C["Build event/branch candidates"]
    C --> D["Check existing story memory"]
    D --> E{"Same event and branch already published?"}
    E -->|No| F["If qualified, publish new story"]
    E -->|Yes| G{"Material move since last story?"}
    G -->|Yes| H["Update/rewrite story under budget"]
    G -->|No| I{"Still inside TTL?"}
    I -->|Yes| J["Refresh numbers only, reuse copy"]
    I -->|No| K{"Requalifies under movement gate?"}
    K -->|Yes| L["Keep story active, refresh stats"]
    K -->|No| M["Cool/archive story"]
```

Important:

- A story should not disappear just because the laptop restarted.
- A story should not remain forever just because the app refreshed it.
- A story should not be rewritten by Hermes every 15 minutes.
- A story should only spend expensive tokens when the story is new, materially changed, reframed, or selected for premium/social.

### 21.4 Image Generation Status

Current:

- Image generation is effectively off.
- `CycleBudget.max_image_generations` defaults to `0`.
- Existing image code produces prompts/metadata, not actual generated images.
- Story pages use deterministic/static illustration fallbacks.

This is good for now.

Required launch policy until image work begins:

```json
{
  "max_image_generations_per_cycle": 0,
  "image_generation_enabled": false,
  "image_prompt_queue_enabled": false
}
```

Why also turn off prompt queue?

- If PMN queues image prompts every cycle before the image engine is designed, it creates stale work and confusion.
- The project should keep image slots/placeholders visually ready, but not produce image jobs until prompts/social style are finalized.

Future image policy:

- Lead story only.
- Social-approved story only.
- After image generation is explicitly activated, max 1 to 3 generated images per day at the start.
- Never regenerate an image unless:
  - story is new and selected as lead/social,
  - no existing image exists,
  - story is reframed materially,
  - image is older than a defined window and story is still top ranked.

### 21.5 Social Queue Status

Current:

- Real X posting is safe by default.
- `PMN_ENABLE_X_POSTING=1` is required for actual posting.
- But `publish_social` defaults to `True`.
- Observed DB: `social_posts` had 55 pending rows.
- Observed `out/social_queue.jsonl` had 242 lines.

Risk:

- Even if nothing posts, the system can keep queuing social drafts repeatedly.
- Queue files can grow.
- Pending posts can become stale.
- Later, if posting is enabled without cleanup, old drafts could become dangerous or embarrassing.

Required for now:

- Set `publish_social=False` in launch/local config until social plan is finalized.
- Or keep social queue enabled only in dry-run review mode with strict dedupe.
- Add max queue length.
- Add max pending age.
- Add one draft per canonical story/event.
- Add "do not queue if story already has pending social draft".

Acceptance:

- Running 10 cycles does not create 10 duplicate social drafts for the same event.
- Pending social drafts older than 48h are archived/rejected automatically.
- Enabling X posting cannot accidentally post old stale drafts.

### 21.6 Hermes Token And Cost Safety

Current:

- Hermes/LLM is off in main publish path.
- Per-cycle budget exists:
  - 4 story generations.
  - 2 story rewrites.
  - 0 images.

Hidden risk:

- The budget is per-cycle only.
- If Hermes is enabled later and PMN runs every 15 minutes, 4 new generations plus 2 rewrites per cycle can become huge.
- 96 cycles/day * 6 potential text calls/cycle = up to 576 expensive calls/day if all gates allow it.

Required:

- Add persistent daily budget.
- Add monthly budget.
- Add provider-level budget.
- Add story-level cooldown.
- Add "same story cannot be rewritten more than once every X hours unless emergency."

Recommended limits for low-budget launch:

```text
Hermes article generations per day: 5 to 10
Hermes article rewrites per day: 5
Hermes research syntheses per day: 10 to 20
Image generations per day: 0 for now
Social drafts per day: 0 for now, later 3 to 8
```

Budget states:

- `normal`: spend within daily limit.
- `conserve`: only lead story and major movement.
- `lockdown`: no AI calls, deterministic updates only.

Acceptance:

- If daily token budget is reached, PMN still runs deterministic refreshes.
- Existing stories still update numbers.
- No image generation occurs.
- No story rewrite storm happens during volatile market periods.

### 21.7 Source Policy For Long-Running Launch

Current:

- Config defaults to `sources: ["polymarket"]`.
- But DB still contains Kalshi and Galaxy history.
- Health output still shows `galaxy`, `kalshi`, and `polymarket`.
- Latest cycle features processed 24,755 markets, not just the current 2,500 Polymarket set.

Risk:

- Old dormant sources still cost CPU and DB scans.
- Public/API outputs can accidentally include disabled sources.
- Health display can confuse operator and user.

Required:

- Enforce enabled-source policy at every query boundary:
  - features,
  - signals,
  - all_markets frontend browse,
  - API publish,
  - health,
  - dashboard.
- Mark disabled sources as `disabled_by_policy`, not healthy/unhealthy.
- Add a cleanup or dormant migration for old Kalshi rows.

Acceptance:

- With `sources=["polymarket"]`, no Kalshi/Galaxy rows appear in public payloads.
- Feature extraction does not process disabled-source markets.
- Health only shows enabled sources plus a separate disabled-source panel.

### 21.8 API And Frontend Payload Growth

Current risk:

- Static API can publish 1,000 signals.
- Frontend can include large all-market browse structures.
- Latest cycle reported `markets_in_frontend: 24755`, which is too high for a lean VPS/public frontend.

Required:

- Public homepage payload should not include all tracked markets.
- Keep browse/API separate.
- Cap frontend payload by product need.
- Use paginated API for large lists.
- Keep default API response small.

Recommended:

```text
homepage home.json: target under 500 KB
frontend signals.json: target under 1 MB
api signals default: 50 to 100 items
api detail: one item by id
api browse: paginated
```

### 21.9 Failure Handling

Current:

- `run_forever()` prints exceptions.
- It saves cycle result only after a successful `run_once()`.
- Failed cycle details may not be persisted in `latest_cycle.json`.

Required:

- Persist failed cycle envelopes too.
- Track job-level status.
- Continue partial publish only if safe.
- If fetch fails, reuse previous frontend payload and mark stale.
- If story publish fails, do not delete old story pages.
- If DB locked, retry with backoff before returning degraded.

Failure policy:

```text
Fetch failure:
  keep old site, mark source stale

Heisenberg failure:
  continue with local/short-window signals, mark long-window unavailable

Research failure:
  publish story without external context, do not hallucinate

DB lock:
  retry, then degraded cycle, no destructive publish

Disk low:
  skip API heavy publish, run retention, alert
```

### 21.10 Minimum Hermes Deployment Checklist

Before running PMN for weeks/months:

- Add supervisor config.
- Add persistent daily/monthly AI budget.
- Keep image generation disabled.
- Disable social queue or dedupe/limit it.
- Fix story timestamp model.
- Fix canonical identity matching.
- Enforce Polymarket-only source policy in all queries.
- Run retention automatically.
- Purge raw archives.
- Add storage guard.
- Add stale-cycle warning.
- Add failed-cycle persistence.
- Add dashboard status for:
  - last cycle,
  - last successful publish,
  - cycle duration,
  - Heisenberg calls,
  - AI calls,
  - image calls,
  - stories created,
  - stories updated,
  - stories archived,
  - disk usage,
  - DB size,
  - queue lengths.

### 21.11 Autonomy Acceptance Tests

Add these tests before trusting Hermes:

1. Restart memory test:
   - Run cycle.
   - Stop process.
   - Start process.
   - Valid unexpired stories remain visible.

2. TTL expiry test:
   - Create 1h story.
   - Simulate 13h later.
   - If no requalification, it cools/archives.
   - Refreshing stats does not reset first-published TTL.

3. Material update test:
   - Existing story moves 5+ or crosses key threshold.
   - Story updates or reframes.
   - Budget is charged only once.

4. No rewrite storm test:
   - 20 stories materially move.
   - Daily/per-cycle budget caps rewrites.
   - Remaining stories refresh numbers only.

5. Image-off test:
   - Run 10 cycles.
   - Image generations remain 0.
   - No image queue grows unless explicitly enabled.

6. Social-off test:
   - Run 10 cycles with launch config.
   - No new social drafts are queued.

7. Retention test:
   - Seed raw archive and old snapshots.
   - Run retention.
   - Files/rows are pruned.
   - DB remains valid.

8. Lock test:
   - Start a long cycle.
   - Attempt second runner.
   - Second runner does not start.

9. Failure reuse test:
   - Simulate Polymarket fetch failure.
   - Old frontend remains served.
   - Health marks source stale.

10. Source-policy test:
   - DB contains Kalshi rows.
   - Config says Polymarket-only.
   - Public/API outputs contain zero Kalshi rows.

### 21.12 Updated Autonomy Roadmap

P0 before Hermes always-on:

- Fix timestamps: add `first_published_at`, `last_refreshed_at`, `last_requalified_at`, `last_rewritten_at`, `expires_at`, `next_review_at`.
- Stop overwriting `published_at` on every refresh.
- Replace cluster-based story mutation with canonical event/branch identity.
- Add persistent daily/monthly AI budget.
- Set image generation and image queue disabled by default.
- Disable or dedupe social queue.
- Enforce source policy everywhere.
- Run retention automatically.
- Add process supervisor.

P1 after first stable VPS run:

- Add dashboard autonomy panel.
- Add stale-cycle public/internal warnings.
- Add disk and DB size monitoring.
- Add job-level duration timing.
- Add failed-cycle persistence.
- Add Heisenberg budget audit log.

P2 after launch:

- Turn on image prompt queue for lead story only.
- Turn on social queue in review mode only.
- Add generated images after visual prompt system is approved.
- Add social posting only after approval workflow is clean.

### 21.13 Final Autonomy Verdict

PMN is close to being able to run every 15 minutes, but it should not yet be left alone for months.

It is safe in one important way: it is not currently spending image tokens, and the main story writer is deterministic because Hermes is off.

It is unsafe in operational ways:

- No external supervisor.
- Retention not scheduled in the runner.
- Raw archive bloat already exists.
- Story age can be distorted by `published_at` refresh.
- Social queue can grow even with posting disabled.
- Old disabled-source data can leak into processing.
- Per-cycle budgets do not protect against daily/monthly spend if Hermes is enabled later.

The next autonomy push should not be more frontend. It should be:

```text
stable clock + stable memory + stable source policy + stable budget + stable retention
```

Once those are locked, Hermes can safely act as the premium brain on top of a deterministic machine instead of becoming an expensive process that constantly rewrites and requeues everything.

---

## 22. Moat, Story Maker, And Full UI/UX Deep Audit

Additional scan focus: the core business moat, the story-making engine, homepage section UX, second-page UX, API/provider usefulness, and how all of these should improve together.

This section is more product-strategic than the previous autonomy section. The question here is:

```text
Does PMN feel like a proprietary intelligence engine, or does it still feel like raw market data arranged into a website?
```

Current answer: PMN has the bones of a moat, but the moat is not fully protected at the product boundary. The backend sees useful signals. The frontend sometimes displays them as if it is still guessing. The story-maker can create useful memos, but publishing contracts are not strict enough. A paid API/provider user would see value, but also see too many product-quality leaks.

### 22.1 The Real Moat

PMN's moat is not:

- Fetching Polymarket.
- Building a nice homepage.
- Posting to X.
- Showing probability deltas.
- Calling Heisenberg.
- Using Hermes.

All of those can be copied.

The moat is this:

```text
Prediction market movement
-> event/branch understanding
-> time-window verification
-> importance scoring
-> deduped newsroom judgment
-> source-aware article synthesis
-> API edge object
-> feedback loop that improves ranking and writing
```

If PMN gets that right, the website is not just a dashboard. It becomes a prediction-market intelligence desk.

### 22.2 Current Moat Maturity

| Moat Layer | Current State | Rating | What Must Improve |
|---|---:|---:|---|
| Market scanning | Polymarket scan works, Kalshi should stay off | 75 | Enforce source policy everywhere and avoid disabled source leakage. |
| Event thinking | Event-first layer exists | 70 | Identity and branch correctness need stronger guarantees. |
| Historical movement | Heisenberg/local hybrid exists | 70 | Needs verified cache visibility and better long-window audit trails. |
| Story selection | Scores/routes exist | 62 | Public relevance and storyability need stronger weighting. |
| Deduplication | Exists but still leaks repeats and identity collisions | 55 | Move from cluster-only to canonical event/branch identity. |
| Writing engine | Deterministic sections exist | 55 | Needs grammar gate, richer synthesis, and no frontend-invented labels. |
| Article pages | Memo structure exists | 52 | Many story URLs are missing; existing pages need sharper source synthesis. |
| API edge | Static API exists | 40 | Needs commercial schema, filters, working URLs, and explainability. |
| Learning loop | Tables/modules exist | 25 | No real feedback yet. |

Conservative moat score today: 58/100.

Target moat score: 95+/100.

### 22.3 Critical Product Contract Break: Story Links

Observed during scan:

- `home.json` had 149 story-intended URLs.
- 126 of those local story files were missing.
- The lead/top story link `stories/will-pizza-hut-be-acquired-before-2027-514-731.html` returned a server error page.

This is a P0.

Why it matters:

- The homepage is promising a story page that does not exist.
- A normal user clicking the lead story gets a broken product.
- A provider/API user receiving a `storyUrl` cannot trust PMN links.
- This makes the engine look unserious even if the backend signal was good.

Required invariant:

```text
If item.storyUrl is present in any public payload, the file/route must exist and return 200.
```

If a story file is not generated:

- Homepage cards should not link to the missing story.
- The item should either link directly to Polymarket or be excluded from story surfaces.
- API should expose `storyUrl: null` and `hasStory: false`.

Acceptance:

- Run a prepublish link audit before writing `home.json`.
- Fail or degrade publish if any homepage story URL is missing.
- Ticker and asset rail can link directly to Polymarket.
- Biggest Belief Shifts must only link to generated PMN story pages.

### 22.4 Core Engine Audit

Current engine chain:

```text
fetch sources
-> normalize/store
-> event thinking
-> detect deltas
-> Heisenberg long-window signals
-> apply event decisions
-> extract features
-> curate
-> engine pipeline
-> final event thinking apply
-> publish frontend/API/stories
-> optional social queue only when social review mode is enabled
```

This is directionally good.

Core weaknesses:

- Too much final meaning is still built at frontend publish/render time.
- Event classification leaks: some finance/crypto/company stories show as `WORLD`.
- Some public items are below the $50K default volume standard.
- Event fields can be missing on important public items, meaning the item is not benefiting from the full event-first brain.
- API still exposes 20 Kalshi rows even though launch mode should be Polymarket-only.
- Story URL generation and story file generation are not using the same final item set.

Target engine principle:

```text
The backend must publish meaning. The frontend must render meaning.
```

The frontend should not be responsible for deciding whether a label is "Turkey visit odds jump" or "Which countries will Donald Trump visit in 2026." That should be decided by the intelligence engine.

### 22.5 The New Moat Brain: Intelligence Object

Every candidate that survives cheap filtering should become an `IntelligenceObject`.

Suggested schema:

```json
{
  "id": "pmn_signal_id",
  "source": "polymarket",
  "canonicalEventId": "event_slug",
  "canonicalBranchId": "market_id",
  "dedupeKey": "politics:california-governor:steve-hilton-primary",
  "family": "politics",
  "surfacePlan": ["ticker", "homepage_story", "api"],
  "movement": {
    "window": "24h",
    "previousProbability": 52,
    "currentProbability": 92,
    "deltaPoints": 39,
    "verifiedBy": "heisenberg|local|source_field"
  },
  "money": {
    "volume": 376000,
    "liquidity": 50000,
    "volumeQuality": "material"
  },
  "meaning": {
    "eventLabel": "California governor primary",
    "branchLabel": "Steve Hilton",
    "plainEnglish": "Steve Hilton's odds of advancing in the California governor primary surged.",
    "whyReaderCares": "The move signals Republican-side pricing is consolidating around one candidate."
  },
  "scores": {
    "motion": 94,
    "volume": 72,
    "importance": 78,
    "clarity": 92,
    "storyability": 84,
    "apiEdge": 81,
    "publicScore": 86
  },
  "quality": {
    "hasGeneratedStory": true,
    "sourceUrlOk": true,
    "storyUrlOk": true,
    "copyValid": true,
    "researchContext": "available|missing|not_needed"
  }
}
```

This object becomes the single contract used by:

- Homepage.
- Ticker.
- Asset rail.
- Story page.
- API.
- Social queue, only after review-mode social is enabled.
- Dashboard.

### 22.6 Scoring Upgrade: From Movement Score To Business Edge Score

Current scoring rewards movement, volume, liquidity, freshness, topic class, narrative, and duplicates. That is useful, but not enough.

The business should score for "edge":

```text
Edge = important movement + usable context + reliable source + actionability + reader/API value
```

Recommended scoring layers:

1. `motion_score`: how large and fast the repricing was.
2. `money_score`: volume/liquidity quality.
3. `importance_score`: real-world significance of topic/entity.
4. `clarity_score`: whether branch/event can be explained in simple words.
5. `storyability_score`: whether the market can become a good public article.
6. `api_edge_score`: whether an API user could use it as a trade/research signal.
7. `freshness_score`: whether this is current enough.
8. `long_window_value`: whether 7d/10d/15d/21d/30d move gives useful slow-burn intel.
9. `source_confidence`: whether source URL/history/probability math is clean.
10. `dedupe_penalty`: whether it repeats another story.
11. `public_trust_penalty`: low volume, weird wording, missing story URL, broken source URL.

Recommended final routing:

```text
hero_score =
  importance * 0.25
  + motion * 0.20
  + money * 0.15
  + storyability * 0.15
  + clarity * 0.10
  + freshness * 0.05
  + source_confidence * 0.05
  - duplicate_penalty * 0.05

api_score =
  motion * 0.25
  + money * 0.20
  + freshness * 0.15
  + source_confidence * 0.15
  + clarity * 0.10
  + importance * 0.10
  + long_window_value * 0.05

storyability_score =
  clarity * 0.30
  + external_context_available * 0.20
  + importance * 0.20
  + money * 0.15
  + non_duplicate * 0.15
```

### 22.7 Backend Classification Improvements

Observed category leaks:

- Zcash shown as `WORLD`.
- Paramount/Warner acquisition shown as `WORLD`.
- Alphabet/NVIDIA market-cap lead can be mixed into wrong surface/category.
- OpenAI IPO appears in several forms, sometimes as question-style copy.

Required category families:

- `asset_pricing`: BTC/ETH/SOL/XRP/HYPE/oil/stock price targets only.
- `finance`: IPO, market cap, acquisition, FDV, valuation, company outcome, Fed/rates.
- `politics`: elections, nominations, candidates, party control.
- `world`: geopolitics, war, diplomacy, leaders, country-level events.
- `culture`: celebrity/media/entertainment when volume justifies it.
- `sports`: sports only if meaningful volume or major event.
- `weird`: route down or reject.

Acceptance:

- Crypto price target cannot show as `WORLD`.
- Company acquisition cannot show as `WORLD`.
- Market-cap race cannot show in asset rail.
- IPO valuation cannot show as asset rail.
- A generic `misc:` cluster should not reach hero without a human-readable family.

### 22.8 Frontend Page 1 UX Audit

Page 1 is now visually acceptable, but it needs product-contract hardening.

#### Header

Good:

- Clean PMN identity.
- Simple navigation.

Improve:

- Add a reliable backend freshness indicator:
  - `Updated 8m ago`.
  - If stale: `Backend stale - last update 46m ago`.
- Avoid any "live" wording unless the 15-minute cycle is actually healthy.

#### Moving ticker under header

Current:

- Visually useful.
- Direct Polymarket links are correct for this section.
- Copy still has grammar bugs: `odds slides`, `odds jumps`, `odds surges`, `odds collapses`.

Improve:

- Use plural-safe verbs:
  - `odds slide`.
  - `odds jump`.
  - `odds surge`.
  - `odds collapse`.
- Or change noun:
  - `probability slides`.
  - `pricing jumps`.
- Keep labels under 5 to 7 words before numbers.
- Ban raw contract/question labels.
- Ticker should use backend-provided `tickerLabelFinal`, not frontend fallback generation.

#### Lead story

Current P0:

- Lead story link can 404.

Improve:

- Only choose lead from items with generated story file.
- If no generated story exists, link the CTA to Polymarket and change button text to `Open Market`.
- Add prepublish test for lead story URL.
- Lead should never have blank article fields.

#### Asset odds rail

Current:

- Better and user-approved visually.
- Shows one row per asset in current sample.

Improve:

- Keep one best row per asset/direction.
- Use only <=7d unless fallback is needed.
- Clearly label fallback long-window items.
- Add asset diversity target:
  - BTC max 1 row.
  - ETH max 1 row.
  - SOL/XRP/HYPE/OIL/STOCK targets fill remaining.
- If fewer than 4 assets, show a compact empty state:
  - `No additional asset repricings cleared PMN thresholds this cycle.`
- Keep direct Polymarket links, not story pages.

#### Biggest Belief Shifts

Current:

- Looks like the primary story grid.
- But some items have low volume, awkward headline, missing story URL, or wrong category.

Improve:

- This section must only show items that have:
  - valid generated PMN story page,
  - valid source URL,
  - public copy QA pass,
  - category QA pass,
  - movement gate pass,
  - volume gate or explicit global-importance exception.
- Public cards under $50K should require `importance_exception=true` and a visible internal reason in dashboard.
- Cards should not show raw questions.

#### Filters and browse

Improve:

- Filter counts should be based on visible valid story items, not all backend signals.
- If a filter has fewer than 2 items, consider hiding it or showing count clearly.
- API/browse mode can expose more signals, but the public story grid should stay premium.

### 22.9 Frontend Page 2 UX Audit

The second page should feel like an intelligence memo, not a generated template.

Observed good:

- Memo structure is cleaner than before.
- Article sources appear on existing pages.
- Source button exists.
- Probability proof strip exists.
- Market context exists.

Observed problems:

- Some homepage story links 404.
- Existing story page can repeat the same sentence in `MARKET CONTEXT`.
- Generic fallback image appears for political stories.
- Article synthesis is useful but still generic in places.
- Source contract text has punctuation issues like `"question."` plus source contract repeated.
- There are duplicate Polymarket logos/buttons in some layouts.
- Story page uses source list but not enough citation linking inside the brief.

Target Page 2 layout:

```text
Topbar:
  PMN Intelligence Memo
  Open on Polymarket button

Hero:
  Headline
  Lede
  Odds proof strip

Main:
  News brief, 5 to 6 lines
  Source contract
  Market context

Right rail:
  Article image/placeholder
  Current odds card
  Source button
  Article sources

Footer:
  Caveat and methodology link
```

Required Page 2 contract:

- Every page has one story image slot.
- Every page has one primary Polymarket button.
- Every page has `NEWS BRIEF`.
- Every page has `SOURCE CONTRACT`.
- Every page has `MARKET CONTEXT`.
- Article sources appear only if relevant sources exist.
- No empty source sections.
- No duplicate market-context sentences.
- No internal labels like `PMN Read`.
- No generated page if article packet is incomplete unless it is an explicit minimal-market page.

### 22.10 Story Maker V2

Current story maker:

- `build_article_sections()` is deterministic.
- It produces lede, what moved, why it matters, market context, external context, PMN read, related markets, source links.
- Good for cost control.
- Not yet good enough as the final premium article brain.

Required V2 pipeline:

```text
Signal
-> Evidence Packet
-> Research Packet
-> Story Intent
-> Copy Plan
-> Article Draft
-> Quality Gate
-> Link/File Gate
-> Publish
```

#### Evidence Packet

Must include:

- exact source contract,
- current odds,
- previous odds,
- window,
- delta,
- volume,
- liquidity optional,
- source URL,
- event/branch identity,
- related branches,
- reason this was selected.

#### Research Packet

Must include:

- 3 to 5 source articles if available,
- source titles,
- publisher,
- dates,
- relevance score,
- one-sentence source summary,
- duplicate source suppression.

#### Story Intent

Must answer:

- Is this a fast move, long-window belief shift, reversal, threshold crossing, or liquidity event?
- Is it public homepage, API-only, asset rail, finance section, or social candidate?
- What should the reader learn?
- What should PMN avoid claiming?

#### Copy Plan

Separate fields:

- `homepageHeadline`.
- `homepageDek`.
- `tickerLabel`.
- `assetLabel`.
- `storyHeadline`.
- `storyLede`.
- `newsBrief`.
- `marketContext`.
- `apiLabel`.
- `socialCopy`.

The key rule:

```text
Never let the frontend invent final public meaning.
```

### 22.11 Story Maker Quality Gate

The current `QualityGate` bans some bad phrases and unsupported causality, but it does not catch enough public-writing failures.

Add checks for:

- `odds falls`.
- `odds rises`.
- `odds jumps`.
- `odds slides`.
- `odds surges`.
- `odds collapses`.
- `Trump endorse` instead of `Trump endorsement` or `Trump endorsing`.
- lowercase headline starts.
- question-mark headlines on story cards unless intentionally an explainer.
- generic contract fragments.
- duplicate market-context sentences.
- missing article sources when `researchBrief` claims article context.
- missing story file for any `storyUrl`.
- wrong category family.
- low-volume public story without exception.

Quality gate should run on:

- homepage payload,
- story pages,
- API payload,
- social drafts,
- story DB rows.

### 22.12 API/Provider View Of The Moat

An API customer wants edge, not a pretty website.

Current provider risks:

- Static API still includes Kalshi rows.
- API categories are polluted, with most items classified as `World`.
- API returns many `storyUrl` values even when files are missing.
- API has too many internal fields and too little product explanation.
- Provider cannot easily see why PMN ranked a signal.

Provider-grade API should expose:

- `canonicalEventId`.
- `canonicalBranchId`.
- `window`.
- `deltaPoints`.
- `volume`.
- `sourceUrl`.
- `movementVerifiedBy`.
- `importanceScore`.
- `apiEdgeScore`.
- `route`.
- `whyThisMatters`.
- `riskFlags`.
- `storyUrl` only if valid.
- `hasStory`.
- `qualityFlags`.

Example provider object:

```json
{
  "id": "sig_x",
  "source": "polymarket",
  "family": "politics",
  "label": "Steve Hilton primary odds surge",
  "window": "24h",
  "previousProbability": 52,
  "currentProbability": 92,
  "deltaPoints": 39,
  "volume": 376000,
  "movementVerifiedBy": "local_snapshot",
  "apiEdgeScore": 86,
  "publicScore": 82,
  "whyThisMatters": "Republican-side pricing is consolidating around Hilton in the California governor primary.",
  "sourceUrl": "https://polymarket.com/event/...",
  "hasStory": true,
  "storyUrl": "https://pmn.example/stories/...",
  "riskFlags": []
}
```

Provider acceptance:

- No broken URLs.
- No disabled-source rows.
- No category garbage.
- Pagination.
- Filters.
- Webhooks for major moves.
- Explainability.

### 22.13 User View Of The Moat

A normal reader does not care about PMN's internal engine. They care whether the site feels intelligent.

Reader asks:

- What happened?
- Why should I care?
- Is this real money or a tiny weird market?
- What is the exact market asking?
- What is the broader context?
- Can I trust the source link?

PMN should answer those in this order:

1. Plain-English headline.
2. Odds move.
3. Window.
4. Volume.
5. Context.
6. Source contract.
7. Source links.

If an item cannot answer those, it should not be a public story.

### 22.14 Frontend Rendering Responsibility

Current frontend still contains too much business logic:

- Ticker label generation.
- Asset label inference.
- Category behavior.
- Story URL fallback.
- Signal summary fallback.
- Image fallback by keyword.

Some fallback is okay. But for a premium product, final public copy should come from backend contracts.

Target:

Frontend responsibilities:

- Render sections.
- Animate ticker/asset rail.
- Filter stories.
- Show loading/stale/error states.
- Ensure accessibility.

Backend responsibilities:

- Decide route.
- Decide label.
- Decide category.
- Decide story URL.
- Decide if story exists.
- Decide whether item is public.
- Decide source URL.
- Validate copy.

### 22.15 Publication Invariants

Before every publish, run these checks:

```text
Homepage:
  lead exists
  lead storyUrl returns 200 or CTA is sourceUrl
  no missing story pages in Biggest Belief Shifts
  no duplicate visible event in story grid
  ticker excludes asset rail items
  asset rail contains only asset pricing
  all source URLs valid format
  all categories valid
  all public copy passes grammar gate

Story pages:
  every story file exists
  one primary source button
  source URL present
  news brief present
  market context present
  no repeated sentence
  article sources consistent with research claims

API:
  no disabled sources
  no missing storyUrl unless hasStory=false
  default response below size limit
  schema valid
```

If a check fails:

- Do not publish broken new payload.
- Keep the previous good payload.
- Mark cycle degraded in dashboard.

### 22.16 Specific Immediate Improvements

P0:

- Fix story URL generation mismatch.
- Only render PMN story links for generated story files.
- Fix `published_at` renewal clock issue from Section 21.
- Stop frontend from generating grammar-broken ticker labels.
- Enforce Polymarket-only in public/API outputs.
- Fix category classification for finance/crypto/company items.
- Add public copy grammar gate.

P1:

- Move final ticker/asset/card/story copy fields fully into backend.
- Add `hasStory`, `storyUrlOk`, `sourceUrlOk`, and `qualityFlags`.
- Add page-two duplicate sentence detector.
- Add source research relevance score.
- Add provider-grade API object.
- Add dashboard "why selected" trace for every public item.

P2:

- Add story-level charts/history when enough real data exists.
- Add image generation slots later, but keep off now.
- Add social-ready story package only after story quality is stable.
- Add active learning from clicks/dwell/API usage.

### 22.17 Moat Roadmap From 58 To 95

Stage 1: Correctness moat.

- No broken links.
- No wrong category.
- No duplicate story mutation.
- No bad grammar.
- No missing story files.

Stage 2: Intelligence moat.

- Strong event/branch identity.
- Heisenberg-verified long windows.
- Public vs API scoring.
- Storyability scoring.
- Better source research.

Stage 3: Writing moat.

- Surface-specific copy.
- Strong story-page synthesis.
- Quality gates on every public field.
- No template feel.

Stage 4: Provider moat.

- Clean API.
- Explainable scores.
- Webhooks.
- Stable IDs.
- Usage analytics.

Stage 5: Learning moat.

- Reader feedback.
- API feedback.
- Social engagement.
- Outcome tracking.
- Ranker improves over time.

At 95+, PMN should feel like:

```text
Bloomberg-style event judgment
+ prediction-market edge
+ Axios-like clarity
+ API-grade data discipline
+ automated newsroom memory
```

The codebase is not far from this direction. The key is to stop accepting "almost correct" public contracts. In a product built around edge and trust, every public object must be valid, explainable, and clickable.

## 23. Consistency Rules And Implementation Precedence

This section resolves collisions between older ideas in this audit and newer product decisions. If any earlier section conflicts with this section, implement this section first.

### 23.1 Launch Source Policy

Launch source policy:

- Public homepage uses Polymarket only.
- Public API uses Polymarket only unless an endpoint is explicitly marked experimental.
- Kalshi remains on hold for launch.
- Old Kalshi/Galaxy rows may remain in local DB history, but they must not leak into public homepage, public API, source health, or launch screenshots.
- Kalshi reintroduction belongs to a later phase after collector reliability, event grouping, and source branding are clean.

Implementation rule:

- Apply source policy at query/allocation/publish layers, not only in frontend rendering.

### 23.2 Official Movement Windows

Official scan windows:

- `1h`
- `3h`
- `4h`
- `6h`
- `12h`
- `24h`
- `3d`
- `7d`
- `10d`
- `15d`
- `21d`
- `30d`

Implementation rule:

- Any scoring, lifecycle, API, dashboard, or docs field that says only `7d/30d` should be treated as shorthand for the full long-window family: `7d/10d/15d/21d/30d`.

### 23.3 Story Lifecycle Clocks

Canonical lifecycle fields:

- `first_published_at`: immutable first-publication time.
- `last_refreshed_at`: latest stats refresh.
- `last_requalified_at`: latest time the story still cleared its movement threshold.
- `last_rewritten_at`: latest time article text was regenerated.
- `expires_at`: planned public expiry.
- `next_review_at`: next re-evaluation time.

Implementation rule:

- Do not use mutable `published_at` for expiry.
- `published_at` can exist for backward compatibility, but expiry decisions must use `first_published_at`, `last_requalified_at`, `expires_at`, and `next_review_at`.

### 23.4 Fifteen-Minute Refresh Model

Every 15-minute refresh should do deterministic work first:

- Fetch current Polymarket state.
- Build event graph.
- Apply cheap filters.
- Verify limited candidates.
- Update stats for already-published active stories.
- Add new stories only when they beat threshold and dedupe rules.
- Remove/archive stories whose lifecycle expired or no longer qualifies.

Implementation rule:

- Do not rewrite every story every 15 minutes.
- Do not regenerate images every 15 minutes.
- Do not run premium AI on the full universe.
- Premium AI should run only on compact shortlisted packets, new top stories, reframed stories, or scheduled rewrite jobs.

### 23.5 Heisenberg Budget

Heisenberg is historical verification, not the first scanner.

Hard launch ceiling:

- Max `50` Heisenberg calls per 15-minute cycle total.

Implementation rule:

- Bucket allocations share the same 50-call ceiling.
- They are not separate budgets.
- Cache recent Heisenberg checks.
- Query Heisenberg after cheap candidate selection, not before.

### 23.6 Image Generation And Social

Current launch state:

- Image generation is off.
- Image prompt queue is off unless explicitly enabled.
- X/social posting is off.
- Social queue may exist only in disabled or review-only mode.
- Static or fallback image slots are acceptable for now.

Implementation rule:

- Any earlier social/image pipeline description is future-state unless it explicitly says review-only.
- No automatic image generation or live social posting should run in the 15-minute production loop until manually activated.

### 23.7 Frontend vs Backend Ownership

Backend owns meaning:

- `tickerLabel`
- `tickerContext`
- `assetLabel`
- `assetContext`
- `cardHeadline`
- `storyHeadline`
- `storyLede`
- `sourceUrl`
- `storyUrl`
- `hasStory`
- `qualityFlags`

Frontend owns presentation:

- Layout.
- Spacing.
- Typography.
- Fallback display when a backend field is missing.
- Click behavior based on backend-provided URLs.

Implementation rule:

- Frontend should not invent public meaning from raw questions except as a last-resort fallback.
- Kimi should not redesign approved frontend visual layout unless specifically asked.

### 23.8 URL And Click Contracts

Header ticker and asset rail:

- Prefer direct Polymarket source links.
- They do not need full PMN story pages.

Top story and Biggest Belief Shifts:

- Prefer PMN story pages.
- Story pages must include a working Polymarket CTA.

Implementation rule:

- Never publish a `storyUrl` unless the generated file exists or the route is guaranteed to return 200.
- If no story page exists, set `hasStory=false` and use `sourceUrl`.

### 23.9 Public API Naming

Public API should use stable public names:

- Prefer `ticker` or `live_moves`.
- Prefer `asset_rail`.
- Prefer `homepage_story`.
- Prefer `briefing` or `belief_shifts`.
- Prefer `api_only`.

Implementation rule:

- `top_ticker` can remain an internal route name, but public docs should not expose both `top_ticker` and `ticker` as separate concepts.

### 23.10 Volume Thresholds And Exceptions

Default public threshold:

- `$50K` minimum event/market activity for normal homepage candidates.

Allowed exceptions:

- Globally important politics/world/market events can pass lower volume only with `importance_exception=true` and a clear reason.
- API-only edge signals may have lower volume if explicitly labeled lower-confidence or niche.

Implementation rule:

- Low-volume exceptions must be traceable in the dashboard/API.
- Do not silently publish low-volume items as normal homepage stories.

### 23.11 Storage Policy

Launch storage policy:

- No permanent full Polymarket universe archive.
- No permanent full Heisenberg response archive.
- Keep compact lifecycle memory, dedupe cache, API-call cache, story history, and generated payloads.

Implementation rule:

- Retention cleanup is required for snapshots, feature rows, story variants, telemetry, social queue, and debug artifacts.

### 23.12 The One-Sentence Product Rule

When implementation choices conflict, follow this product rule:

```text
PMN should publish clear, non-duplicated, event-aware prediction-market intelligence that feels useful to traders and readable to normal users, while keeping AI/API costs controlled enough to run unattended.
```
