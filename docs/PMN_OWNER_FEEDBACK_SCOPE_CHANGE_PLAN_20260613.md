# PMN Owner Feedback Scope Change Plan — Hermes-Aware Newsroom Architecture

Generated: 2026-06-13T08:27:51Z
Repo path: `/home/ubuntu/pmn`
Requested output file: `/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_SCOPE_CHANGE_PLAN_20260613.md`

## 0. Purpose of this document

This file captures the owner’s full feedback on the current PMN runtime walkthrough and turns it into a concrete architecture plan, answer sheet, scope-change register, implementation roadmap, and operating standard.

The owner’s message is treated as product direction, not as a casual comment. The main point is:

PMN must not be a simple scraper or a deterministic static dashboard. PMN must become a serious prediction-market newsroom where Python collects and structures facts, while Hermes/AI acts as editor-in-chief, quality gate, self-review loop, standards keeper, feedback learner, and final public-product reviewer.

This document does not implement code changes yet. It is the planning and requirements file the owner asked for before implementation begins.

## 1. Executive summary

Current PMN already has many strong parts:

- Polymarket-only source ingestion.
- Gamma API event and market collection.
- Normalization into internal market records.
- SQLite snapshot storage.
- Event-thinking layer to group markets into event packets.
- Short-window movement detection.
- Long-window Heisenberg hook.
- Editorial scoring and routing.
- Story lifecycle memory.
- Static homepage/API/story-page publishing.
- Tests around API contracts, lifecycle, movement policy, event thinking, storage, and story generation.

But the owner’s feedback identifies several major gaps:

1. Market/event identity must be preserved much more explicitly.
2. Related markets inside a Polymarket event must remain connected.
3. Long-window history must be real and reliable; Heisenberg is available and should be integrated correctly without over-querying.
4. Window-specific volume and historical volume must be handled properly.
5. AI/Hermes must become an active loop participant, not just a human-operated chat tool or optional report writer.
6. Every pipeline cluster needs a written standard, a self-check, and an AI/Hermes feedback stage where appropriate.
7. Public output must target a 9/10 or 10/10 editorial standard.
8. The system must think from the reader’s point of view: what is important, what is attention-worthy, what deserves to be lead, what is garbage.
9. Taylor Swift wedding-type low-value items, obscure token launches, tiny-volume markets, and irrelevant local contracts should not dominate public surfaces.
10. AI budget must be smart, measured, and learned from. The goal is not “cheap”; the goal is “no wasted tokens.”
11. The learning/testing layer should be the brain of the whole system: continuously checking components, logging decisions, learning from owner feedback, and sending end-of-day reports.
12. Fallback behavior must keep the website alive without hammering broken dependencies.

## 2. Direct answer to the owner’s biggest architecture question

### 2.1 What are `pmn/orchestrator/jobs.py` and `pmn/orchestrator/jobs_gen2.py`?

They are not random wrong files. They are the backend job orchestration files that connect the pipeline stages together.

In plain English:

- `pmn/collectors/polymarket.py` knows how to fetch raw Polymarket data.
- `pmn/normalizers/polymarket.py` knows how to turn raw Polymarket rows into PMN’s internal market shape.
- `pmn/storage/snapshots.py` and `pmn/storage/db.py` know how to save markets/snapshots/signals/stories.
- `pmn/signals/delta.py` and `pmn/signals/triggers.py` know how to detect market movement.
- `pmn/engine/event_thinking.py` knows how to think in event packets rather than isolated market rows.
- `pmn/editorial/*` and `pmn/curation/*` score, route, dedupe, and allocate items.
- `pmn/publish/*` writes homepage JSON, API JSON, and story pages.
- `pmn/orchestrator/jobs.py` and `pmn/orchestrator/jobs_gen2.py` are the connectors that run those components in sequence.

So the orchestrator is the “pipeline conductor.” It is not the data source and not the editor. It starts jobs, passes outputs forward, records stats, and makes the cycle happen.

### 2.2 Is PMN using an old/wrong file?

The current codebase appears to have both an older job layer and a newer Gen2 job layer. The current production cycle is run through:

```text
python3 -m pmn.orchestrator.cli run-once
```

The latest cycle output shows Gen2-style stages such as:

- `event_thinking`
- `detect_heisenberg_long`
- `event_thinking_apply`
- `engine`
- `event_thinking_final_apply`
- `publish_frontend`
- `publish_static_api`

So the answer is: PMN is not just using the old basic scraper path. It has moved into a layered Gen2 pipeline. However, the docs and code naming can be confusing. We should later clean docs so the owner and operators understand:

- which file is current production path,
- which file is legacy support,
- which file owns each stage,
- and what not to edit first.

## 3. Current pipeline as understood from code and latest cycle

Latest checked cycle file:

```text
/home/ubuntu/pmn/out/jobs/latest_cycle.json
```

Latest observed stats in that file:

```text
fetch.polymarket.count = 5000
normalize.total = 2500
event_thinking.events = 2500
event_thinking.packets = 250
event_thinking.publishable_packets = 250
event_thinking.heisenberg_candidates = 1
detect.delta_signals = 544
detect_heisenberg_long.markets_checked = 1
detect_heisenberg_long.heisenberg_available = false
curate.scored = 15817
engine.market_candidates = 181
engine.narratives = 117
engine.publishable = 105
publish_frontend.story_pages = 29
publish_frontend.writer_mode = rule_based
publish_frontend.variants_generated = 24
publish_frontend.variants_selected = 2
publish_frontend.story_generations = 0
publish_frontend.story_rewrites = 2
publish_static_api = generated
```

Important interpretation:

- PMN is fetching a lot of current Polymarket data.
- It is normalizing and storing current market snapshots.
- It is grouping into event packets.
- It is detecting local short-window movement.
- It has Heisenberg long-window code, but current production says Heisenberg is not available.
- It is publishing rule-based/deterministic copy, not Hermes-written copy.
- It is preserving existing story inventory using lifecycle memory.

## 4. High-level future architecture required by owner

The owner’s target architecture is:

```text
Polymarket raw facts
    ↓
Python collectors and normalizers
    ↓
Structured PMN records with event IDs, market IDs, related markets, source links, probabilities, volume, liquidity, windows, history keys
    ↓
Cheap deterministic gates
    ↓
Event packets and movement signals
    ↓
Hermes/AI self-review checkpoint against written standards
    ↓
If not good enough: patch logic, rerank, rewrite, research, or fallback
    ↓
Candidate story packets
    ↓
Research/context selection by topic
    ↓
Hermes/AI writing and quality gate for important public stories
    ↓
Lifecycle memory update
    ↓
Homepage/API/story-page publishing
    ↓
Final Hermes/AI public-surface check
    ↓
Website publish or fallback publish
    ↓
Learning/test/report layer records what happened and what to improve
```

Short version:

Python does the mechanical fact work. Hermes does the newsroom judgment, self-prompting, standards enforcement, and continuous improvement.

## 5. Non-negotiable PMN product identity

PMN must be:

- serious,
- premium,
- prediction-market-native,
- useful before a story becomes obvious in mainstream news,
- neutral but rich,
- reader-first,
- source-grounded,
- volume/liquidity-aware,
- non-repetitive,
- event-aware,
- efficient with AI tokens,
- and constantly improving from owner feedback.

PMN must not become:

- a raw Polymarket dump,
- a generic odds dashboard,
- a template-written content farm,
- a website filled with tiny-volume markets,
- a page where random celebrity contracts outrank geopolitics/macro/AI/war/elections,
- a system that burns tokens without improving output,
- or a system that crashes public pages because one dependency failed.

## 6. Step-by-step feedback and planned scope changes

## 6.1 Step 2 — Fetch sources

### Current understanding

Main file:

```text
pmn/collectors/polymarket.py
```

It calls:

```text
https://gamma-api.polymarket.com/events
https://gamma-api.polymarket.com/markets
```

It paginates using:

```text
PMN_POLYMARKET_PAGE_LIMIT
PMN_POLYMARKET_MAX_PAGES
```

It returns raw payloads only:

```python
{"events": events, "markets": markets}
```

Current cycle fetch count:

```text
5000 Polymarket raw records
```

### Owner feedback

The owner wants to ensure:

1. PMN does not miss Polymarket markets.
2. PMN does not lose event/market relationships.
3. Market ID and event ID must be clearly captured.
4. Related market IDs inside events must be kept.
5. Raw data must be collected in a way that helps later story-making, not just temporary scraping.

### Required change

Create a stronger Polymarket identity extraction layer.

For every fetched event, preserve:

- Polymarket event ID.
- Event slug.
- Event title/question.
- Event URL.
- Event category/tags.
- Event close/end date if present.
- Child market IDs/slugs/condition IDs if present.
- Related markets array if present.
- Raw source fields needed to reconstruct exact Polymarket link.

For every fetched market, preserve:

- Polymarket market ID.
- Condition ID.
- Question ID if available.
- Market slug.
- Event ID.
- Event slug.
- Parent event title.
- Related market IDs.
- CLOB token IDs / yes token / no token if present.
- Exact source URL.
- Gamma API URL or canonical Polymarket event/market URL.

### Why this matters

This enables:

- correct story grouping,
- correct Polymarket CTAs,
- correct event pages vs market pages,
- deduplication across branches,
- event packet writing,
- Heisenberg lookups using the correct IDs/tokens,
- long-window movement calculations,
- and richer story pages.

### Implementation target

Add a new identity/provenance extraction module, likely:

```text
pmn/sources/polymarket_identity.py
```

or extend:

```text
pmn/normalizers/polymarket.py
```

Expected output fields inside PMN records:

```json
{
  "source": "Polymarket",
  "source_market_id": "...",
  "condition_id": "...",
  "market_slug": "...",
  "event_id": "...",
  "event_slug": "...",
  "event_title": "...",
  "related_market_ids": ["..."],
  "clob_token_ids": ["..."],
  "yes_token_id": "...",
  "no_token_id": "...",
  "source_url": "https://polymarket.com/event/..."
}
```

## 6.2 Step 3 — Normalize data

### Current understanding

Main files:

```text
pmn/normalizers/polymarket.py
pmn/storage/snapshots.py
```

Current normalizer extracts:

- question,
- slug,
- source market ID,
- probability,
- 24h volume,
- liquidity,
- URL,
- updated_at,
- raw payload.

Current probability extraction order:

1. top-level `probability`,
2. `outcomePrices` array,
3. `lastTradePrice`,
4. `yes` field.

### Owner feedback

The owner asked:

- If event ID exists, it must be extracted.
- Market/event IDs should not be lost here.
- Data must be normalized into story-useful PMN records, not just basic market rows.
- Window-specific volume matters: 24h volume is not enough for 7d/15d/30d stories.

### Required change

Normalization must become identity-rich and window-aware.

Add fields to internal normalized record:

```text
event_id
event_slug
event_title
market_slug
condition_id
question_id
yes_token_id
no_token_id
clob_token_ids
related_market_ids
source_url
canonical_event_url
canonical_market_url
raw_event_json_reference or compact raw provenance
```

### Database impact

Current `markets` table only has:

```text
market_id, source, source_market_id, slug, question, category, url, first_seen_at, last_seen_at, status, raw_json
```

It does not have first-class columns for:

```text
event_id, event_slug, condition_id, token IDs, related markets
```

Required schema upgrade options:

Option A: add columns to `markets` table:

```sql
ALTER TABLE markets ADD COLUMN event_id TEXT;
ALTER TABLE markets ADD COLUMN event_slug TEXT;
ALTER TABLE markets ADD COLUMN event_title TEXT;
ALTER TABLE markets ADD COLUMN condition_id TEXT;
ALTER TABLE markets ADD COLUMN yes_token_id TEXT;
ALTER TABLE markets ADD COLUMN no_token_id TEXT;
ALTER TABLE markets ADD COLUMN related_market_ids_json TEXT;
```

Option B: add dedicated tables:

```sql
CREATE TABLE events (...);
CREATE TABLE event_markets (...);
CREATE TABLE market_tokens (...);
```

Recommended: use Option B for clean event architecture, plus selected denormalized fields on `markets` for speed.

## 6.3 Step 4 — SQLite snapshot storage

### Current understanding

DB file currently observed from docs/latest runtime may be:

```text
/home/ubuntu/pmn/pmn-live.db
```

The owner saw a reference to:

```text
/home/ubuntu/pmn/pmnlib.db
```

Actual repo has live DB files:

```text
/home/ubuntu/pmn/pmn-live.db
/home/ubuntu/pmn/pmn-live.db-wal
/home/ubuntu/pmn/pmn-live.db-shm
```

Current schema includes:

- markets,
- market_snapshots,
- hourly_rollup,
- daily_rollup,
- source_health,
- topic_clusters,
- signals,
- event_thinking_cache,
- stories,
- social_posts,
- training_examples,
- API tables.

### Owner question

How long are we storing data for?

### Answer

The local DB is storing rolling market snapshots and rollups. Current latest cycle health says:

```text
snapshot_counts.polymarket = 712362
```

That means PMN has substantial local snapshot history. However, current architecture intentionally treats long windows like 7d/15d/21d/30d as requiring Heisenberg for authoritative history. The local DB can support short windows and possibly local long windows only after PMN has enough continuous retained history, but the code currently marks long windows as Heisenberg-required.

### Required change

Make retention policy explicit in docs and code:

- Raw current snapshot retention duration.
- Hourly rollup retention duration.
- Daily rollup retention duration.
- When local history is allowed for 3d/7d/30d.
- When Heisenberg is required.
- What happens if Heisenberg is unavailable.

## 6.4 Step 5 — Event thinking layer

### Current understanding

Main files:

```text
pmn/engine/event_thinking.py
pmn/orchestrator/jobs_gen2.py
```

Purpose:

Instead of treating each market as an isolated article, group related markets into event packets.

Example:

```text
Georgia Governor Republican primary
    ├── Burt Jones market
    ├── Rick Jackson market
    └── other candidate markets
```

Current cycle:

```text
events = 2500
packets = 250
publishable_packets = 250
heisenberg_candidates = 1
families: politics/world/finance/asset_pricing/sports
```

### Owner feedback

The owner likes this direction. Event thinking is core to PMN. But the owner asks how Heisenberg candidates are found, and wants Hermes involved where helpful.

### Required change

Event packets must contain enough context for Hermes/editorial judgment:

```json
{
  "event_id": "...",
  "event_slug": "...",
  "event_title": "...",
  "family": "world|politics|finance|asset_pricing|sports|other",
  "markets": [
    {
      "market_id": "...",
      "condition_id": "...",
      "question": "...",
      "probability": 39,
      "delta_by_window": {"1h": 5, "24h": 12, "7d": null, "30d": null},
      "volume_by_window": {"24h": 50000, "7d": null, "30d": null},
      "liquidity": 100000,
      "source_url": "..."
    }
  ],
  "related_market_ids": ["..."],
  "best_public_angle": "...",
  "why_user_cares": "...",
  "heisenberg_candidate_reason": "..."
}
```

### Heisenberg candidate logic should be explicit

A market/event should become a Heisenberg candidate only when cheap local signals say it might matter. Candidate selection should consider:

- strong current movement,
- high volume/liquidity,
- important topic family,
- event-level branching signal,
- stale but potentially important market with insufficient local history,
- user-priority subjects: geopolitics, macro, AI, major crypto, major elections, war/peace, large companies.

PMN should not ask Heisenberg about all 2,500 markets every cycle.

## 6.5 Step 6 — Movement detection

### Current understanding

Main files:

```text
pmn/signals/delta.py
pmn/signals/triggers.py
pmn/editorial/movement_policy.py
```

Current movement windows include:

```text
1h, 3h, 4h, 12h, 24h
```

Long windows include:

```text
3d, 7d, 10d, 15d, 21d, 30d
```

Current movement gates in `pmn/editorial/movement_policy.py`:

```text
1h-24h: public delta 5 pts, strong delta 10 pts, min activity 15,000
3d/7d: public delta 10 pts, strong delta 15 pts, min activity 15,000
10d/15d: public delta 20 pts, strong delta 25 pts, min activity 15,000
21d/30d: public delta 20 pts, strong delta 30 pts, min activity 15,000
```

### Owner feedback

Owner confirms the concept:

- 1h change of around 5% may matter.
- 24h change has its own threshold.
- 30d change around 20% can become news.
- But volume must match the window. A 30d article should not only show 24h volume.

### Required change

Create a movement-evidence object for every signal:

```json
{
  "window": "30d",
  "current_probability": 39,
  "previous_probability": 19,
  "delta_points": 20,
  "volume_24h": 50000,
  "volume_window": 450000,
  "liquidity_current": 100000,
  "history_provider": "heisenberg|local",
  "history_coverage_pct": 0.93,
  "confidence": 0.86,
  "activity_qualifies": true,
  "threshold_qualifies": true
}
```

For long-window stories:

- show `volume_window` if available,
- also show 24h volume as freshness context,
- do not present 24h volume as if it is 30d volume.

### Direct answer: how can PMN know 30d change without Heisenberg?

There are only three valid ways:

1. PMN has local snapshots covering at least 70%+ of the 30d window for that market.
2. PMN asks Heisenberg for historical candles/trades for that market/token.
3. PMN does not know and must not write a 30d move as fact.

Current code appears to require Heisenberg for long windows, through `HEISENBERG_REQUIRED_WINDOWS`. If Heisenberg is unavailable, the long-window move should not be published as an authoritative 30d move.

## 6.6 Step 7 — Long-window Heisenberg layer

### Current understanding

Main files:

```text
pmn/history/heisenberg.py
pmn/history/heisenberg_moves.py
pmn/history/provider.py
```

Current latest cycle says:

```text
detect_heisenberg_long.enabled = true
markets_checked = 1
provider = heisenberg
heisenberg_available = false
signals = 0
```

### Owner feedback

The owner says Heisenberg is available and working. The owner suspects PMN may be stressing it too hard or not configuring it correctly.

### Direct answer: why does PMN report Heisenberg unavailable?

The code reports Heisenberg unavailable if the runtime process does not see either:

```text
HEISENBERG_API_TOKEN
HEISENBERG_API_KEY
```

So the likely reason is not that Heisenberg does not exist. The likely reason is that the production systemd service environment does not include the token/key, or the service is running in a mode where the key is not loaded.

### Required change

Audit and fix Heisenberg runtime config:

- Check root `pmn-cycle.service` environment.
- Check `.env` or `pmn.local.json` if used.
- Confirm `HEISENBERG_API_TOKEN` is visible to the actual service process.
- Add a safe Heisenberg smoke test that queries one known market/token.
- Log token presence as boolean only, never print token value.

### Heisenberg stress-control plan

PMN should not query every market. It should use a three-stage throttle:

Stage 1 — cheap local shortlist:

```text
2,500 markets → 100-250 event packets
```

Stage 2 — event importance gate:

```text
100-250 packets → 10-50 possible Heisenberg candidates
```

Stage 3 — budgeted Heisenberg calls:

```text
max 10-50 markets per cycle depending on budget
cache results and do not re-query the same market/window too frequently
```

Heisenberg query priority:

1. likely homepage lead candidates,
2. geopolitics/war/macro/AI/elections/major crypto,
3. large delta but missing local history,
4. high liquidity/volume markets,
5. branches inside already-important event packets.

Do not query:

- tiny volume markets,
- low-value celebrity contracts,
- duplicate branches when one branch answers the event-level question,
- stale low-importance markets,
- markets already checked recently unless movement changed.

## 6.7 Step 8 — Scoring and curation

### Current understanding

Main files:

```text
pmn/editorial/scoring.py
pmn/editorial/routing.py
pmn/curation/scoring.py
```

Current scoring dimensions include:

- attention,
- narrative,
- conviction,
- motion,
- freshness,
- brand fit,
- duplication.

Current cycle:

```text
curate.scored = 15817
ranker_used = false
```

### Owner feedback

Owner wants stronger editorial judgment:

- Do not lead with random Donald Trump travel contracts if stronger Iran/war/macro stories exist.
- Do not publish Taylor Swift wedding content unless it truly deserves attention.
- Sports can be included if globally/reader-important, such as India-Pakistan cricket or Argentina-Portugal football.
- Token launches are not automatically bad, but must clear attention/volume/narrative/brand standards.
- Importance must consider user perspective and broad reader demand.
- Google Trends/social buzz/source context could help compare candidates.

### Required change

Create a PMN Importance Score separate from movement score.

Recommended dimensions:

```text
movement_score         = size and speed of probability change
activity_score         = window volume, 24h volume, liquidity
importance_score       = real-world consequence and recognizable subject
reader_attention_score = likely reader interest/search/social demand
narrative_score        = can this support a rich neutral article?
source_context_score   = can external context explain the move?
freshness_score        = is this happening now?
dedupe_score           = is this unique or duplicate branch noise?
brand_fit_score        = does this fit PMN’s serious newsroom identity?
risk_penalty           = low liquidity, weird market, joke contract, celebrity fluff
```

Lead ranking should not be:

```text
largest delta wins
```

Lead ranking should be:

```text
best combination of importance + movement + activity + freshness + narrative + reader demand + trust
```

### Candidate examples

Better lead class:

```text
U.S.-Iran nuclear deal odds jump
Trump attack/Iran invasion odds move
Ukraine territory concession odds shift
Fed/rates/inflation odds move
OpenAI/Anthropic/Nvidia major AI odds move
BTC/ETH major downside/upside move
Major election winner odds swing
```

Worse lead class unless extraordinary:

```text
Trump visits Kansas in 2026
Taylor Swift wedding attendance
tiny token FDV market
obscure local primary with low volume
near-settled 99% market with no real narrative
```

## 6.8 Step 9 — Engine pipeline Gen2

### Current understanding

Main file:

```text
pmn/orchestrator/jobs_gen2.py
```

The engine builds:

- market event candidates,
- narrative candidates,
- API output,
- report plans,
- routes.

### Owner question

What is the difference between this and earlier event thinking/scoring?

### Answer

The pipeline has several layers that overlap in language but should have distinct jobs:

1. Event thinking: groups markets into event packets.
2. Signal detection: finds movement evidence.
3. Editorial scoring: decides importance and quality.
4. Engine synthesis: turns signals + packets into story candidates and route decisions.
5. Publisher: turns selected candidates into public files.

The current architecture may be functionally working, but it needs clearer boundaries and documentation so the same decision is not repeated in confusing ways.

### Required change

Define ownership per layer:

```text
Event layer owns: grouping, event IDs, related markets.
Signal layer owns: probability movement and evidence.
Editorial layer owns: newsworthiness, importance, brand fit.
Engine layer owns: story candidate assembly and route.
Hermes layer owns: judgment, rewrite, QA, exception handling, owner-standard enforcement.
Publisher owns: public JSON/HTML output.
Learning layer owns: feedback and improvement.
```

## 6.9 Step 10 — Lifecycle memory

### Current understanding

Main file:

```text
pmn/newsroom/lifecycle.py
```

Current cycle lifecycle stats:

```text
refresh_existing = 4
update_existing = 5
carry_forward_memory = 20
archived_stories = 0
```

Owner agrees lifecycle memory is a major feature.

### Owner feedback

The system must:

- not rebuild homepage from scratch every cycle,
- remember what was published,
- know why it was published,
- know how long it can stay,
- re-check if it still qualifies,
- update headlines/articles if the market reverses or extends,
- remove stagnant items after their allowed relevance period.

### Required change

Lifecycle memory should store not only story metadata but editorial reasoning:

```json
{
  "story_id": "...",
  "event_id": "...",
  "market_id": "...",
  "published_because": "30d +22 point move with high liquidity",
  "dominant_window": "30d",
  "original_probability": 30,
  "latest_probability": 50,
  "last_direction": "up",
  "current_direction": "down",
  "must_rewrite_if": [
    "direction reverses by >= 8 points",
    "probability crosses major threshold",
    "source context changes",
    "new stronger related market appears"
  ],
  "expires_at": "...",
  "next_review_at": "...",
  "last_ai_review_score": 8.7,
  "owner_feedback_tags": ["too generic", "good lead", "bad source context"]
}
```

### Lifecycle policy by window

Recommended draft:

```text
1h/3h/4h/12h/24h stories:
- Keep 12-24 hours unless still moving.
- Recheck every cycle.
- Rewrite if direction reverses or delta expands materially.

3d/7d stories:
- Keep up to 3-7 days.
- Recheck daily or when movement updates.
- Do not let stale long-window stories crowd out fresh breaking stories.

15d/21d/30d stories:
- Use only for big meaningful belief shifts.
- Keep if still important and supported by recent context.
- Must show long-window evidence and freshness context.
- Remove if stagnant for 7 days or no longer important.
```

## 6.10 Step 11 — Story writing

### Current understanding

Main files:

```text
pmn/reporter/rule_based.py
pmn/reporter/hermes_engine.py
pmn/reporter/article.py
pmn/reporter/quality_gate.py
pmn/reporter/variants.py
pmn/reporter/style_guide.py
```

Current cycle:

```text
writer_mode = rule_based
story_generations = 0
story_rewrites = 2
variants_generated = 24
variants_selected = 2
```

### Owner feedback

The owner is clear: deterministic story generation is not enough. Hermes should talk to outputs of Python files, review them against standards, improve them, and approve only good output.

The owner wants:

- self-prompting,
- self-review,
- AI standards checks,
- rewrite loops,
- final approval gates,
- and files documenting standards for each loop.

### Required change

Build a Hermes editorial loop around story writing:

```text
Python creates compact story packet
    ↓
Hermes reads packet + standard MD
    ↓
Hermes decides: publish / rewrite / research / reject / fallback
    ↓
If rewrite: Hermes writes headline, lede, memo sections
    ↓
Quality gate checks source grounding, specificity, tone, no hallucination
    ↓
If score >= 9/10: publish
    ↓
If score < 9/10: try one more rewrite or fallback to safe factual stub
```

### Public writing standard

Every story must answer:

1. What market moved?
2. Which event/outcome does it price?
3. Which direction did odds move?
4. How big was the move and over what window?
5. What is the volume/liquidity context?
6. Why might a reader care?
7. What is not known?
8. Where can the reader verify on Polymarket?

### Forbidden public copy

Avoid:

- `reprices on prediction markets`,
- `draws fresh prediction-market interest`,
- `PMN is flagging`,
- `new to us`,
- `first read`,
- vague headlines without subject/outcome,
- copied market question as headline when a better human headline exists,
- generic paragraphs that could apply to any market.

## 6.11 Step 12 — Research context layer

### Current understanding

Main areas:

```text
pmn/research/cache.py
news/RSS/GDELT/Google News integrations if enabled later
Hermes tools if manually or programmatically used
```

### Owner feedback

Research must be smart and topic-aware. For a politics story, PMN should know which sources are likely useful. For an Iran story, it should know to check geopolitical/national-security/international outlets. For asset stories, it should check market/finance/crypto sources.

The owner does not want shallow article context or bullshit writing.

### Required change

Create topic-specific research playbooks.

Example:

```text
Geopolitics / war / Iran / Israel / Ukraine:
- Reuters
- AP
- BBC
- Al Jazeera
- Axios
- Financial Times if available
- official statements where possible
- Google News/GDELT topic search

Macro / Fed / rates / inflation:
- Reuters
- Bloomberg-like sources if available
- CNBC/MarketWatch as secondary
- Fed calendar / FOMC statements

AI / tech / IPO / Nvidia / OpenAI / Anthropic:
- Reuters
- The Information if accessible
- official company blog
- SEC filings if public company
- credible tech/business coverage

Crypto / BTC / ETH / tokens:
- CoinDesk
- The Block if accessible
- Cointelegraph as lower confidence
- exchange/liquidity context
- Polymarket source first

Sports:
- only major/global games or high-attention events
- official schedules/league sources
- ESPN/Cricbuzz/FIFA/ICC-type sources where relevant
```

### Research loop

```text
Story packet says topic = geopolitics, subject = Iran nuclear deal
    ↓
Hermes chooses research source set
    ↓
Fetch 5-10 relevant fresh articles/sources
    ↓
Summarize factual context only
    ↓
Reject weak/unrelated sources
    ↓
Write neutral article grounded in market move + source context
    ↓
Quality gate checks no unsupported causality
```

### Key rule

If external research was not actually checked, public copy must not pretend it was.

## 6.12 Step 13 — Frontend publishing

### Current understanding

Main files:

```text
pmn/publish/frontend.py
pmn/publish/stories.py
pmn/publish/api_static.py
pmn/publish/atomic.py
```

Current homepage payload includes surfaces such as:

- lead,
- breaking,
- trending,
- asset predictions,
- market tape/signals.

### Owner feedback

The frontend is where PMN becomes a public product. This is the final gateway. AI must check the result before public deployment. The final output should be better than industry standard.

Owner also raised:

- Asset prediction section is underpopulated.
- There should be more than one asset if Polymarket has relevant assets/stocks/crypto/oil/gold.
- Lead story must be replaceable when a stronger story appears.
- Category distribution must make sense.
- Top story should not stay top just because it was already there.

### Required change

Add final public-surface QA before publish:

```text
homepage candidate payload
    ↓
Hermes/public-surface checker
    ↓
checks lead, breaking, trending, asset rail, ticker, story links, category balance, duplicate clusters, source URLs, headline quality
    ↓
if pass: publish
if fail: rerank/rewrite/fallback before publish
```

### Homepage QA checklist

Lead:

- Is this the most important public story right now?
- Is there a fresher/more consequential story that should replace it?
- Does it have enough volume/liquidity?
- Does it have a human-readable headline?
- Does story page support it?

Trending/biggest shifts:

- Are items diverse?
- Are duplicate branches suppressed?
- Are low-value items excluded?
- Do all items have source URLs?

Asset predictions:

- Are assets actually asset-price/risk markets?
- Does rail include BTC/ETH/SOL/oil/gold/stocks when available?
- Is it not filled with IPO/acquisition/company-status markets?

Ticker:

- Is each item understandable in under two seconds?
- Are labels short and specific?

Story pages:

- Does every public card link to a good second page?
- Does every Polymarket CTA point to the correct event/market?

## 6.13 Step 14 — Static API publishing

### Owner feedback

The owner does not want to focus on API publishing right now, but AI should eventually be a gateway there too.

### Required change for later

For now do not redesign API. But add API contract checks:

- required fields present,
- source URLs present,
- event/market IDs included,
- no unsafe nulls for public payloads,
- schema remains stable.

## 6.14 Step 15 — Social layer

### Owner feedback

Social is not active now. Do not spend major effort yet.

### Required action

Keep social off unless owner asks. Do not generate or post social content automatically.

## 6.15 Step 16 — Testing, evaluation, learning layer

### Current understanding

There are many tests under:

```text
/home/ubuntu/pmn/tests
```

They cover:

- lifecycle,
- API contracts,
- frontend URLs,
- research cache,
- event thinking,
- storage snapshots,
- movement policy,
- history windows,
- Heisenberg client/moves,
- curation scoring,
- reporter generation,
- public surface regressions.

### Owner feedback

This should become the father/brain of the system. It should:

- learn from feedback,
- maintain standards,
- check every component,
- avoid crashing the whole site,
- use fallback instead of hammering failures,
- measure whether AI token usage actually changed output quality,
- send the owner end-of-day updates.

### Required change

Create a PMN Learning and Standards Brain.

Suggested files:

```text
docs/PMN_NEWSROOM_STANDARDS.md
docs/PMN_LOOP_STANDARDS.md
docs/PMN_HERMES_SELF_REVIEW_PROTOCOL.md
docs/PMN_OWNER_FEEDBACK_MEMORY.md
pmn/learning/standards.py
pmn/learning/operator_report.py
pmn/learning/token_roi.py
pmn/learning/component_health.py
```

### Component health behavior

If a component fails:

```text
First failure:
- record failure
- use fallback
- do not crash site

Repeated failure:
- increase backoff
- alert Hermes/operator
- do not retry 10 times per millisecond

Recovery:
- smoke test dependency
- restore normal loop
```

### Token ROI behavior

For every AI call, log:

```json
{
  "call_type": "headline_rewrite|story_write|qa|research_selection",
  "input_packet_id": "...",
  "tokens_estimated": 1234,
  "before_score": 7.1,
  "after_score": 9.0,
  "published": true,
  "would_deterministic_have_sufficed": false,
  "lesson": "AI useful for lead rewrite"
}
```

The system should learn:

- where AI improves output,
- where deterministic logic is enough,
- which prompts are wasteful,
- where to skip model calls next time.

## 6.16 Step 17 — Repo component map

Current repo is a real app, not just scaffold.

Key directories:

```text
pmn/collectors        source fetchers
pmn/normalizers       raw source -> PMN record
pmn/storage           SQLite schema, DB helpers, snapshots
pmn/signals           movement detection
pmn/history           local/Heisenberg history
pmn/engine            event thinking, synthesis, sense/report planning
pmn/editorial         topic/routing/scoring/window/dedupe policy
pmn/curation          scoring/clustering/policy
pmn/reporter          article packets, rule writer, Hermes writer, variants, quality gate
pmn/newsroom          lifecycle memory
pmn/research          research cache/context
pmn/publish           frontend/API/stories/social queue/dashboard
pmn/learning          ranker, bandit, feedback attribution, model registry
pmn/social            future social layer
tests                 regression and unit tests
docs                  architecture/runbook/operator docs
out                   generated runtime outputs
stories               generated story HTML pages
```

Required doc cleanup:

- Mark legacy files vs active production files.
- Add an owner-readable runtime map.
- Add “where Hermes is active now” vs “where Hermes should be active later.”
- Add a source-to-publish sequence diagram.

## 6.17 Step 18/19 — Hermes loops

### Current understanding

Hermes is installed and operator docs exist, but latest production cycle says:

```text
writer_mode = rule_based
PMN_HERMES_ENABLED likely disabled in production cycle
```

So Hermes is not currently acting as the active automatic editor on every cycle.

### Owner feedback

Hermes should not simply run PY files. Hermes should talk to the outputs of PY clusters, compare against standards, give feedback, apply changes, check again, and only move forward when standards are met.

### Required architecture

Hermes loops should exist at these checkpoints:

1. Source/identity QA loop.
2. Normalization completeness QA loop.
3. Event packet QA loop.
4. Movement evidence QA loop.
5. Heisenberg/history QA loop.
6. Curation/ranking QA loop.
7. Research-source selection loop.
8. Story-writing/rewrite loop.
9. Story-page QA loop.
10. Homepage/final surface QA loop.
11. Learning/reporting loop.

### Important implementation detail

Hermes should not receive raw 2,500-market payloads. Python should compress each stage into compact packets, metrics, and exceptions. Hermes should receive:

- top candidates,
- ambiguous cases,
- QA failures,
- before/after summaries,
- standard file excerpts,
- exact proposed actions.

This is how PMN stays smart with tokens.

## 7. Required standards files by loop

Owner asked for an MD file at every loop/step containing standards and protocols. Proposed docs:

```text
docs/standards/01_source_fetch_standards.md
docs/standards/02_normalization_identity_standards.md
docs/standards/03_storage_history_standards.md
docs/standards/04_event_thinking_standards.md
docs/standards/05_movement_detection_standards.md
docs/standards/06_heisenberg_long_window_standards.md
docs/standards/07_editorial_scoring_standards.md
docs/standards/08_engine_candidate_standards.md
docs/standards/09_lifecycle_memory_standards.md
docs/standards/10_story_writing_standards.md
docs/standards/11_research_context_standards.md
docs/standards/12_frontend_publication_standards.md
docs/standards/13_api_publication_standards.md
docs/standards/14_social_layer_standards.md
docs/standards/15_testing_learning_standards.md
docs/standards/16_operator_report_standards.md
```

Each standard file should contain:

```text
Purpose
Inputs
Outputs
Required fields
Forbidden outputs
Quality score rubric
Fallback behavior
When to call Hermes
When not to call Hermes
Owner feedback incorporated
Tests that protect the standard
Examples of good/bad output
```

## 8. Core data model changes required

## 8.1 Event tables

Add:

```sql
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_event_id TEXT,
    event_slug TEXT,
    title TEXT,
    category TEXT,
    url TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    status TEXT DEFAULT 'active',
    raw_json TEXT
);
```

Add:

```sql
CREATE TABLE IF NOT EXISTS event_markets (
    event_id TEXT NOT NULL,
    market_id TEXT NOT NULL,
    source TEXT NOT NULL,
    relationship_type TEXT DEFAULT 'child',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (event_id, market_id)
);
```

Add:

```sql
CREATE TABLE IF NOT EXISTS market_tokens (
    market_id TEXT PRIMARY KEY,
    condition_id TEXT,
    question_id TEXT,
    yes_token_id TEXT,
    no_token_id TEXT,
    clob_token_ids_json TEXT,
    updated_at TEXT NOT NULL
);
```

## 8.2 Historical movement fields

Add a history evidence table:

```sql
CREATE TABLE IF NOT EXISTS movement_evidence (
    evidence_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    event_id TEXT,
    window TEXT NOT NULL,
    current_probability REAL,
    previous_probability REAL,
    delta_points REAL,
    volume_24h REAL,
    volume_window REAL,
    liquidity REAL,
    provider TEXT,
    coverage_ratio REAL,
    checked_at TEXT NOT NULL,
    raw_json TEXT
);
```

## 8.3 AI decision log

Add:

```sql
CREATE TABLE IF NOT EXISTS ai_decision_log (
    decision_id TEXT PRIMARY KEY,
    cycle_id TEXT,
    stage TEXT NOT NULL,
    packet_id TEXT,
    action TEXT,
    before_score REAL,
    after_score REAL,
    tokens_estimated INTEGER,
    accepted INTEGER,
    reason TEXT,
    created_at TEXT NOT NULL,
    decision_json TEXT
);
```

## 9. Heisenberg plan in detail

### 9.1 Goal

Use Heisenberg for long-window history without overloading it.

### 9.2 What to query

Query only compact candidate list:

```text
Top N event packets after local scoring
+ high-importance no-history candidates
+ owner-priority topics
+ possible lead contenders
```

### 9.3 What not to query

Do not query:

- every active market,
- every branch in a duplicated event,
- tiny-volume markets,
- low-value celebrity markets,
- recently queried markets unless a new local signal says re-query.

### 9.4 Cache policy

For each market/window/provider:

```text
1h-24h: local only
3d: Heisenberg cache TTL 6-12h
7d: Heisenberg cache TTL 12-24h
15d/21d/30d: Heisenberg cache TTL 24h unless candidate becomes lead-level
```

### 9.5 Failure policy

If Heisenberg unavailable:

- do not publish fake 30d move,
- use local short-window evidence only,
- mark long-window intelligence degraded in operator report,
- back off until next scheduled check,
- keep website alive.

## 10. AI/Hermes role by pipeline stage

| Stage | Python role | Hermes/AI role | AI required? |
|---|---|---|---|
| Fetch | Pull Polymarket payloads | Check source health anomalies | No, unless failure/anomaly |
| Normalize | Extract fields | QA field completeness and link correctness samples | Sometimes |
| Store | Save snapshots/rollups | Check DB health summary | No |
| Event thinking | Group markets | Judge event packet quality and missing relationships | Sometimes |
| Movement | Compute deltas | Judge if evidence supports public story | Sometimes |
| Heisenberg | Fetch history | Decide candidate priority and sanity-check long-window evidence | Sometimes |
| Scoring | Rank by rules/features | Override bad rule outcomes and learn owner taste | Yes for top candidates |
| Research | Fetch source context | Choose sources, summarize, reject weak context | Yes for important stories |
| Writing | Build packet/fallback | Write/rewrite premium copy | Yes for public top stories |
| Lifecycle | Track expiry/rewrite | Decide rewrite/remove when story changes direction | Sometimes |
| Frontend | Build JSON/HTML | Final public QA | Yes for public gate |
| API | Write JSON | Schema/contract anomaly audit | Usually no |
| Learning | Log metrics/tests | Generate lessons and owner reports | Yes for summaries |

## 11. Public quality score rubric

Every homepage lead/story page should score at least 9/10 before premium publish.

Scoring:

```text
+1 source URL correct
+1 market/event IDs preserved
+1 movement math correct
+1 window and volume context correct
+1 headline specific and readable
+1 story explains why reader cares
+1 story is neutral and source-grounded
+1 not duplicated/stale/low-value
+1 page/link/API fields complete
+1 PMN brand fit and attention-worthy
```

Fail conditions:

- wrong Polymarket link,
- unsupported causality,
- no event/market provenance,
- fake 30d movement,
- low-volume junk as lead,
- generic AI-ish article,
- duplicate cards across surfaces,
- “No article context available” public scaffolding,
- Taylor Swift-type fluff unless deliberately selected for major attention.

## 12. Fallback architecture

PMN must degrade gracefully.

### 12.1 Source fetch failure

```text
Use last good payload/stories
Mark source health degraded
Do not wipe homepage
Retry next cycle with backoff
```

### 12.2 Heisenberg failure

```text
Skip long-window claims
Use local short-window signals
Report degradation
Do not hammer API
```

### 12.3 Hermes/AI token exhaustion

```text
Use deterministic safe copy
Keep existing good stories
No mass rewrite
Mark AI gate skipped due budget
Queue top candidates for later review
```

### 12.4 Research failure

```text
Write only market-context story
Do not pretend external context was checked
```

### 12.5 Frontend publish failure

```text
Keep last atomic good files
Do not deploy partial broken JSON
Alert operator report
```

## 13. Owner’s specific questions answered

### Q1. Are `pmn/orchestrator/jobs.py` and related orchestrator files wrong?

No. They are orchestration/conductor files. But docs should clarify active vs legacy paths.

### Q2. Are we Polymarket-only now?

Yes for current launch direction. PMN should remain Polymarket-only unless owner changes it.

### Q3. Are markets branched inside events?

Yes conceptually. PMN must preserve this explicitly with event_id/event_slug/related_market_ids.

### Q4. Are we currently storing event IDs?

The current normalizer shown extracts slug/source_market_id/question/probability/volume/liquidity/url/raw, but does not expose event_id as a first-class normalized field. Some event data may exist in raw JSON, but PMN should not rely on buried raw fields. We need first-class fields/tables.

### Q5. How do we know 30d movement without Heisenberg?

Only if local snapshots cover the window. Otherwise we need Heisenberg. If neither is available, PMN must not claim 30d movement.

### Q6. Are we querying Heisenberg for all markets?

Current latest cycle says only 1 market checked. The intended architecture should query only shortlisted candidates, never all markets.

### Q7. Why does latest cycle say Heisenberg unavailable if owner has Heisenberg?

Likely because the actual systemd production process lacks `HEISENBERG_API_TOKEN` or `HEISENBERG_API_KEY` in its environment. Need service-level config audit.

### Q8. Should 30d stories use 24h volume?

They may show 24h volume as freshness context, but they should not use only 24h volume as the activity basis for a 30d move. Need window volume or historical activity proxy from Heisenberg/local rollups.

### Q9. Should Hermes be involved in scoring/curation?

Yes, especially for top candidates, lead selection, duplicate/low-value suppression, and owner-standard enforcement.

### Q10. Should sports be excluded?

No. Sports should be allowed if major and reader-relevant. The system should penalize low-value sports but not globally important sports.

### Q11. Should AI decide final homepage lead?

AI should act as final quality gate and override obvious deterministic failures, but should be constrained by facts, scores, source links, movement evidence, and standards files.

### Q12. Should deterministic rule-based story generation remain?

Yes as fallback and low-budget mode. But premium public output should be Hermes-reviewed and, for important stories, Hermes-written or Hermes-upgraded.

### Q13. Should every loop have an MD standard?

Yes. Create standards files per loop and use them as the reference for self-review and tests.

### Q14. Should daily reporting exist?

Yes. One end-of-day report should summarize cycles, public quality, failures, token use, Heisenberg state, top stories, removed stories, rewritten stories, and recommended changes.

### Q15. Should API/social be prioritized now?

API should remain stable but not be a major focus. Social stays off until owner asks.

## 14. Implementation roadmap

### Phase 1 — Documentation and standards foundation

Create:

```text
docs/standards/...
docs/PMN_NEWSROOM_STANDARDS.md
docs/PMN_HERMES_SELF_REVIEW_PROTOCOL.md
```

Clarify active pipeline files and current production runtime.

### Phase 2 — Polymarket identity completeness

Implement event/market ID extraction:

- event ID,
- event slug,
- market ID,
- condition ID,
- token IDs,
- related markets,
- canonical URLs.

Add tests with sample Gamma payloads.

### Phase 3 — DB schema upgrade

Add events/event_markets/market_tokens/movement_evidence/ai_decision_log tables.

Migrate safely without destroying existing live DB.

### Phase 4 — Heisenberg configuration and smoke tests

- Fix service env.
- Add safe one-market smoke test.
- Confirm `heisenberg_available = true` in latest cycle.
- Add cache and backoff.

### Phase 5 — Window-specific movement evidence

- Add `volume_window`.
- Add provider/coverage fields.
- Prevent fake long-window claims.
- Update frontend/story copy to label windows correctly.

### Phase 6 — Editorial scoring v2

- Add PMN importance score.
- Add low-value penalties.
- Add reader-attention heuristics.
- Add major sports exception logic.
- Add lead override QA.

### Phase 7 — Hermes story loop

- Feed compact top story packets to Hermes.
- Use standards files.
- Write/rewrite only important stories within budget.
- Keep deterministic fallback.

### Phase 8 — Research context routing

- Topic-specific source selection.
- Cache external context.
- Reject weak/unrelated articles.
- No pretending when research absent.

### Phase 9 — Final public QA gate

- Lead QA.
- Story-page QA.
- Asset rail QA.
- Link/source QA.
- Duplicate QA.
- Atomic publish only after pass or safe fallback.

### Phase 10 — Learning/report brain

- Component health.
- Token ROI.
- Owner feedback memory.
- Daily report.
- Tests for every standard.

## 15. Detailed loop diagram

```text
[systemd timer or manual run]
        |
        v
[Fetch Polymarket events/markets]
        |
        |-- source health check
        |-- no raw hallucination
        v
[Normalize + identity extraction]
        |
        |-- event_id / market_id / token_id completeness check
        |-- URL correctness check
        v
[SQLite save + rollups]
        |
        |-- snapshot count
        |-- retention check
        v
[Event packet builder]
        |
        |-- group related markets
        |-- compute event-level angle
        v
[Movement detector]
        |
        |-- short windows from local DB
        |-- candidate long windows
        v
[Heisenberg candidate gate]
        |
        |-- query only shortlisted high-value candidates
        |-- cache/backoff
        v
[Movement evidence table]
        |
        |-- provider, coverage, volume_window
        v
[Editorial scoring]
        |
        |-- importance + movement + activity + narrative + dedupe
        v
[Hermes curation checkpoint]
        |
        |-- reject junk lead
        |-- rerank if deterministic selection fails owner standards
        v
[Research context selection]
        |
        |-- topic-specific source plan
        |-- cache sources
        v
[Story packet]
        |
        |-- market evidence + source context + event graph
        v
[Hermes writing/rewrite]
        |
        |-- 9/10 public quality target
        |-- no unsupported claims
        v
[Lifecycle memory]
        |
        |-- carry/update/refresh/remove
        v
[Frontend/API/story publish candidate]
        |
        |-- final Hermes public surface gate
        v
[Atomic publish]
        |
        v
[Learning log + daily owner report]
```

## 16. Tests to add

### Identity tests

- Polymarket event payload with multiple markets preserves event_id and related markets.
- Market payload with condition_id/token IDs preserves them.
- Source URL remains correct through homepage and story page.

### Long-window tests

- 30d claim rejected when no local history and Heisenberg unavailable.
- Heisenberg history accepted only when coverage >= threshold.
- 30d story includes window volume if available.
- 24h volume is not mislabeled as 30d volume.

### Curation tests

- Low-volume celebrity item cannot be lead over high-importance geopolitics item.
- Major sports item can appear if volume/importance high enough.
- Duplicate event branches do not flood homepage.
- Asset rail excludes IPO timing and includes true price/asset markets.

### Hermes-loop tests

- AI gate can reject generic headline.
- AI gate logs decision and token use.
- If AI unavailable, deterministic fallback keeps site live.

### Lifecycle tests

- Story updates when probability direction reverses.
- Stagnant story expires.
- Existing story carries forward without becoming “new.”

### Frontend tests

- Lead has source URL, market ID, event ID.
- Story page has matching Polymarket CTA.
- Payload has required fields.
- No forbidden public copy.

## 17. Operator reports required

Daily report should include:

```text
Date/time
Cycles run
Latest cycle age
Fetch count
Normalize count
Event packet count
Signal count
Heisenberg available yes/no
Heisenberg calls used
Long-window candidates found
Stories published/refreshed/updated/removed
Lead story and why it won
Stories rejected and why
Public quality score summary
Broken links/source risks
Token use and token ROI notes
Fallbacks triggered
Recommended code/data/prompt changes
Owner feedback items still open
```

## 18. Immediate next actions recommended after owner approval

1. Create standards files.
2. Audit Heisenberg environment in actual systemd service.
3. Add event/market identity extraction tests.
4. Add DB migration for event/market/token identity.
5. Add long-window evidence guard to prevent unsupported 30d claims.
6. Add lead-ranking public quality test against low-value items.
7. Add final homepage QA report before publish.
8. Enable Hermes only for compact top-candidate QA/rewrite, not all markets.
9. Add token ROI logging.
10. Produce first daily owner report from real cycle output.

## 19. Final product rule

The owner’s standard is not “does the code run?”

The standard is:

```text
Would a serious reader open PMN and immediately feel that it found meaningful market intelligence before mainstream news packaged it?
```

If not, the loop must learn, rerank, rewrite, research, or fall back until it gets closer.

## 20. Final implementation principle

Do not let Python and Hermes compete.

Use Python for:

- fetching,
- normalization,
- IDs,
- snapshots,
- deltas,
- cache,
- DB,
- deterministic fallback,
- tests.

Use Hermes for:

- judgment,
- curation,
- standards enforcement,
- story quality,
- research selection,
- self-review,
- owner feedback learning,
- final public gate.

This is the PMN architecture direction from this owner feedback.
