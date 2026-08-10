# PMN Editorial Brain V2

Updated: 2026-06-04

## Purpose

This document defines the next version of PMN's core editorial brain.

The goal is not just to detect market moves.

The goal is to decide:

- which moves are actually worth turning into news
- which window makes the best story
- which topics deserve the homepage
- when an existing story should update instead of repeating
- how PMN stays engaging without turning into junk

This is the most important part of the product.

---

## Core Principle

PMN is not a market dump and not only a finance terminal.

PMN is a media product that turns prediction-market behavior into readable, attention-worthy, non-repetitive news.

That means the ranking brain should optimize for:

1. story quality
2. user attention
3. real-world relevance
4. market credibility
5. freshness and motion
6. non-repetition
7. low token usage

The current system is strongest on move detection.

The next system must become stronger on editorial judgment.

---

## The Main Shift

The current brain is too close to:

`move size + volume + liquidity + freshness + serious-news bonus`

That is useful, but not enough.

The better model is:

`storyworthiness = attention potential + narrative clarity + market conviction + freshness/motion + section fit - duplication - junk risk`

This is a newsroom model, not just a quant model.

---

## What PMN Should Optimize For

### 1. Attention potential

First question:

If a normal smart internet user sees this headline, do they care enough to click?

This is not identical to "is it politics?" and not identical to "is it serious?"

Examples:

- Iran, Trump, Bitcoin, Nvidia, Fed, OpenAI: high baseline attention
- niche local office markets: low baseline attention
- celebrity markets: sometimes low value, sometimes very high attention
- sports: often high attention, but usually not aligned with PMN's core identity

Conclusion:

Do not permanently hard-ban celebrity/culture.
Do not treat every serious market as automatically homepage-worthy.

Instead, create topic classes.

### 2. Narrative clarity

Second question:

Can this move be turned into a clean headline in one line?

A market may have a strong move but still make a bad story if:

- the wording is confusing
- the resolution is too obscure
- the market is too synthetic or overly technical
- the move has no clear narrative frame

If a human cannot quickly understand why the move matters, it should stay data-only.

### 3. Market conviction

Third question:

Is the move backed by enough money and liquidity to be worth trusting?

This is where volume and liquidity matter.

But volume should be interpreted by context:

- `8k` volume may matter in a tiny new niche market
- `8k` volume may mean nothing in a major geopolitical board

So PMN should move from absolute volume scoring to relative volume scoring:

- volume vs this market's own history
- volume vs this topic cluster
- volume vs expected baseline for this source/category

### 4. Motion quality

Freshness is useful, but it is not the whole story.

PMN needs to distinguish:

- sharp shock
- slow grind
- long build
- reversal
- threshold break
- first liquid board

Different motion shapes create different story types.

### 5. Section fit

Not every good market should become the lead story.

Signals should be sorted into the right product surface:

- Hero / lead story
- Main homepage cards
- Briefs
- Live moves strip
- Category desk
- Data-only browse/API

This is how we stop the product from feeling repetitive or dumb.

---

## Topic Classes

PMN should classify markets into editorial classes, not only categories.

### Class A: Core PMN

These are the best fit for the brand.

Examples:

- geopolitics
- macro
- crypto
- AI / major tech
- major elections
- commodities
- major regulation / courts / policy

These get the highest homepage priority.

### Class B: High-attention adjacent

These are not core, but may be commercially strong.

Examples:

- major celebrity
- culture moments
- entertainment drops
- company-specific narrative markets with mass interest

These can appear when they are genuinely strong.

They should not be auto-suppressed, but they should sit behind stronger gates.

### Class C: Low-value noise

Examples:

- local trivia
- meme markets
- thin sports props
- low-liquidity vanity boards
- unclear contract wording

These should remain data-only or be excluded.

### Class D: Sports

Sports is special.

Sports may have attention, but too much sports content can break the PMN identity.

Recommended rule:

- sports can exist
- sports should not dominate the homepage
- sports should live in a capped lane or separate desk

---

## Story Types by Window

The main mistake to avoid:

Do not assume one time window is always best.

Instead, define what each window is good for.

### 5m / 15m / 1h

Best for:

- shock repricing
- breaking moves
- reversals
- threshold breaks with money behind them

Bad for:

- weak noise
- thin markets
- markets with no narrative clarity

Publishing rule:

Only publish if the move is both sharp and explainable.

### 3h / 6h / 24h

Best for:

- clear same-day repricing
- market response to events
- moves that gained real participation

This should be the default news band for PMN.

### 3d / 7d

Best for:

- sustained repositioning
- narrative build
- confidence shifts that become visible over time

These often make better stories than pure 1h moves because they have cleaner signal and less noise.

### 14d / 30d

Best for:

- slow-burn trend stories
- major belief regime shifts
- attention-building markets
- "this market has been quietly repricing for a month"

These should not be treated as stale by default.

They should be treated as a different article type:

- analysis
- longer-form brief
- belief shift story

---

## Recommended Story Selection Logic

Every signal should first be mapped into one of these output modes.

### Mode 1: Ignore

Conditions:

- low clarity
- low conviction
- duplicate variant
- low-value topic

### Mode 2: Track only

Conditions:

- relevant market
- not good enough for copy yet

Output:

- keep snapshots
- keep features
- expose in API or internal monitoring

### Mode 3: Live move

Conditions:

- strong short-term move
- clear enough to show in the tape or live feed
- may not deserve full article yet

Output:

- live strip
- small move row
- maybe no full story

### Mode 4: Brief

Conditions:

- meaningful move
- understandable narrative
- good but not lead-worthy

Output:

- compact homepage article
- category desk item

### Mode 5: Main story

Conditions:

- high attention potential
- high clarity
- high conviction
- strong motion
- no duplication conflict

Output:

- homepage story card
- share package candidate

### Mode 6: Lead / hero

Conditions:

- strongest overall story in current cycle
- high attention and high trust
- likely to convert readers
- no near-identical competing story

Output:

- hero placement
- best writer pass
- social-ready

---

## The New Scoring Model

PMN should move from one score to layered scoring.

### Score A: Attention Score

How likely is this topic to get real human interest?

Signals:

- named entity power: Trump, Iran, Bitcoin, Fed, Nvidia, OpenAI
- major country/company/celebrity weight
- historical click behavior
- cluster-level engagement history

Range:

`0-100`

### Score B: Narrative Score

Can this become a clean story?

Signals:

- headline clarity
- contract wording quality
- event understandability
- obviousness of "why it matters"

Range:

`0-100`

### Score C: Conviction Score

How much should we trust the move?

Signals:

- relative volume
- liquidity
- price persistence
- volume acceleration
- multi-window confirmation

Range:

`0-100`

### Score D: Motion Score

How strong is the move as a market event?

Signals:

- absolute delta
- slope
- threshold crossing
- breakout
- reversal
- long-window accumulation

Range:

`0-100`

### Score E: Freshness / Timeliness Score

How timely is this for the surface where it will appear?

This should be section-dependent.

For example:

- hero values freshness a lot
- 30d belief-shift briefs value it less

### Score F: Duplication Penalty

How much does this repeat something already live?

This should be very strong.

PMN must not repeat itself.

### Score G: Brand Fit Modifier

Does this strengthen PMN as a product?

This is where:

- core PMN topics get a boost
- celebrity/sports can still win if attention is strong enough
- low-value noise gets suppressed

### Final Scores

Use different weighted totals for different surfaces:

- `hero_score`
- `homepage_score`
- `brief_score`
- `live_move_score`
- `api_score`

That is better than one universal editorial score.

---

## A Better Formula

Recommended starting formulas:

### Hero score

```text
hero_score =
0.28 * attention +
0.18 * narrative +
0.18 * conviction +
0.16 * motion +
0.10 * freshness +
0.10 * brand_fit
- duplication_penalty
```

### Brief score

```text
brief_score =
0.22 * attention +
0.20 * narrative +
0.16 * conviction +
0.18 * motion +
0.08 * freshness +
0.16 * brand_fit
- duplication_penalty
```

### Live move score

```text
live_move_score =
0.12 * attention +
0.10 * narrative +
0.22 * conviction +
0.32 * motion +
0.18 * freshness +
0.06 * brand_fit
- duplication_penalty
```

This lets PMN show:

- fast moves in the strip
- stronger narrative stories in cards
- the best combined story in the hero

---

## Multi-Window Promotion Rules

A single market can have many deltas.

PMN should not let those all compete independently.

Instead:

1. build all deltas
2. detect all triggers
3. merge them into one market-event candidate
4. choose the dominant editorial window

### Dominant editorial window rule

For each market, choose the best window by story type:

- if short-window shock with high conviction: choose `1h`
- if steady same-day repricing: choose `24h`
- if slow but meaningful trend: choose `7d`
- if long belief shift: choose `30d`

This means one market usually yields one main story angle, not five.

The other windows remain supporting evidence.

Example:

- `1h`: +3
- `24h`: +9
- `7d`: +16
- `30d`: +28

This should not create four stories.

It should likely create:

- one main article: "odds have climbed steadily over the last month"
- one live note: "up 3 points this hour"

---

## No-Repetition Policy

This must be strict.

### Rule 1: One live homepage story per cluster

If a cluster is already represented, a new market in that cluster needs a very strong reason to replace it.

### Rule 2: One dominant story per market

If the same market keeps moving, update it. Do not duplicate it.

### Rule 3: Replacement requires a higher state

A new signal should only replace an existing one if it adds:

- a threshold crossing
- a reversal
- a materially larger move
- a stronger time-frame story
- a more readable angle

### Rule 4: Page-wide dedupe

The same narrative should not appear:

- in hero
- in the live strip
- in briefs
- in cards

unless each appearance has a truly different job.

---

## Story Lifecycle V2

Each story should move through states:

- `emerging`
- `active`
- `developing`
- `reframed`
- `cooling`
- `archived`

### Emerging

New signal appeared, but not yet proven.

### Active

Current strong story.

### Developing

Same narrative keeps moving; update existing article.

### Reframed

The move changed shape enough that the headline/angle should change.

Example:

- from "odds collapse"
- to "odds rebound"

### Cooling

Still valid, no longer homepage-important.

### Archived

No longer selected and outside retention.

---

## Storage Strategy for Better Windows

The user concern is correct:

If PMN is new, local snapshots alone cannot produce strong `30d` stories immediately.

Recommended solution:

### Local store

Keep:

- active market metadata
- compact live snapshots
- latest feature rows
- story memory
- signal memory

### External history source

Use Heisenberg or equivalent for:

- backfill
- long lookback windows
- replay/training
- rebuilding `30d`, `90d`, `180d` history

### Hybrid rule

Local DB is the live brain.
Heisenberg is the long memory.

PMN should query external history only when needed:

- first time a tracked market appears
- when long windows are missing locally
- for scheduled backfill jobs
- for historical training or replay

This avoids storing everything while still enabling much better long-window articles.

---

## Token and Cost Discipline

The editorial brain should stay mostly deterministic.

Use AI only after the signal wins.

### Cheap path

- ingest
- snapshot
- delta
- trigger
- score
- dedupe
- lifecycle decision

### Expensive path

- full article write
- article rewrite
- social package
- image generation

AI should only run if:

- story enters homepage
- story materially changes
- lead story needs a refresh
- social output is approved

---

## What Should Change in Code

### 1. Replace the single editorial score with layered scores

Files affected:

- `pmn/curation/scoring.py`
- `pmn/learning/features.py`
- `pmn/orchestrator/jobs_gen2.py`

### 2. Add dominant-window selection

Files affected:

- `pmn/signals/triggers.py`
- new module such as `pmn/editorial/window_selector.py`

### 3. Replace rigid serious-vs-weird gating with topic classes

Files affected:

- `pmn/curation/policy.py`
- `curation.json`

### 4. Add cluster-level replacement rules

Files affected:

- `pmn/newsroom/lifecycle.py`
- new module such as `pmn/editorial/replacement.py`

### 5. Add long-history backfill integration

Files affected:

- new collector or integration module for Heisenberg
- new scheduled backfill job
- retention logic

### 6. Separate homepage, brief, and live-move selection

Files affected:

- `pmn/orchestrator/jobs_gen2.py`
- `pmn/publish/frontend.py`

---

## Recommended Order

### Phase 1

Rebuild the scoring model.

### Phase 2

Add dominant-window story selection.

### Phase 3

Add strict no-repetition and replacement rules.

### Phase 4

Integrate Heisenberg for historical backfill.

### Phase 5

Tune story classes and homepage surface rules using live feedback.

---

## Success Criteria

The new editorial brain is working when:

- homepage has zero visible repetition
- short-window noise no longer dominates
- long-window belief shifts can become good stories
- sports and celebrity content are handled intelligently, not blindly banned or blindly promoted
- the lead story feels like real news, not just the biggest delta
- article updates feel like continuation, not duplication
- PMN writes fewer but sharper stories

---

## Final Rule

PMN should not ask:

"What moved the most?"

PMN should ask:

"What changed in prediction markets in a way that produces the best, clearest, most attention-worthy news story right now?"

That is the real editorial brain.
