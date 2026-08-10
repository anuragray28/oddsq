# PMN Low-Resource Autonomous Newsroom Implementation Plan

Updated: 2026-06-04

## Purpose

This plan is for the real product constraint:

- `1 GB RAM VPS`
- about `6 GB storage`
- low monthly budget
- AI-assisted backend
- strict need to avoid wasted tokens

The product is not "all markets in, all articles out."

The product is:

**A small, sharp, self-running probability newsroom that chooses only meaningful markets, writes strong stories, updates them intelligently, and stays cheap to operate.**

---

## Core Product Principles

These are the rules the backend must obey.

### 1. PMN is a newsroom, not a market dump

We are not trying to publish everything.

We are trying to publish:

- the most meaningful market changes
- the most readable market narratives
- the most commercially useful signals
- the highest-trust stories

If a market is interesting but not worth a story, it should remain data, not become copy.

### 2. AI is expensive, so AI must sit behind gates

The collector, scorer, and lifecycle engine should be deterministic and cheap.

The writer should only run when:

- a story is new and worthy
- a story materially changed
- a lead story requires a higher-quality refresh
- a social package is approved

Everything else should update data without regenerating article text.

### 3. Storage is scarce, so only durable value should be kept

We should not store every possible market forever.

We should store:

- markets currently tracked
- markets that produced signals
- markets tied to published or archived stories
- compressed snapshot history for tracked markets only
- high-value training/eval artifacts

We should aggressively drop:

- low-value inactive markets
- raw payloads after short retention
- dense old snapshots after downsampling
- temporary image/render artifacts

### 4. Story quality matters more than story count

It is better to publish 8 very strong signals a day than 80 mediocre ones.

PMN should be judged by:

- headline quality
- story sharpness
- signal usefulness
- trustworthiness
- update intelligence

not by volume.

### 5. The site must feel alive, not static

The homepage should visibly change because:

- signals change
- stories are promoted/demoted
- follow-ups replace old versions
- active narratives evolve

But it should not feel chaotic or spammy.

The backend should create controlled motion, not churn.

---

## Conservative Backend Rating Goal

Current backend estimated rating: `5.8 / 10`

Target ratings:

- `7.5 / 10` = strong private beta
- `8.0 / 10` = small VPS can run it credibly
- `8.5 / 10` = investor/demo-quality autonomous newsroom

To reach `8.0`, the backend must become:

- lifecycle-aware
- budget-aware
- storage-aware
- story-quality-aware

---

## What "Good Story" Means for PMN

This is crucial.

PMN stories do **not** need to be only about 24h movement.

Valid story windows include:

- `1h` if the move is sharp and liquid
- `24h` if the market repriced meaningfully
- `7d` if the move shows a sustained shift
- `30d` if the move becomes a useful narrative signal

Example:

- "Billie Eilish album odds jump 30 points over a month" can be valid if:
  - it is a real market with enough volume/liquidity
  - the move is meaningful
  - the story is culturally interesting enough
  - the copy is written cleanly

The backend should understand:

- not every short-term move is news
- not every long-term move is stale
- sometimes the story is the acceleration
- sometimes the story is the persistent grind

### Publishable Story Test

A signal should only become an article if it clears all of these:

1. **Meaningful movement**
   - big short move, or strong sustained move, or threshold crossing, or major volume/liquidity anomaly

2. **Narrative clarity**
   - can be explained cleanly in a headline

3. **Reader plausibility**
   - a normal reader can understand why it matters

4. **Market integrity**
   - enough liquidity/volume/trust to avoid junk

5. **Non-duplication**
   - not just a thin variant of a story we already have live

If any of these fail, the market stays in data mode, not article mode.

---

## Product Modes

The backend should think in these modes.

### Mode A: Data-only market

Used when:

- market is tracked
- market is relevant
- no article should be published yet

What happens:

- snapshot stored
- signal maybe scored
- frontend may show it in browse/data sections
- no article generation

### Mode B: Story-worthy signal

Used when:

- movement/story is strong enough to publish

What happens:

- signal promoted
- story packet built
- writer may be called
- story page/homepage entry updated

### Mode C: Developing story

Used when:

- story is already live
- the same narrative keeps changing

What happens:

- lifecycle manager decides whether:
  - data-only refresh is enough
  - article update is needed
  - social package refresh is justified

### Mode D: Cooling story

Used when:

- story is no longer hot but still relevant for browse/archive

What happens:

- removed from hero/trending
- retained in archive/story page
- no more writer calls unless it reactivates

### Mode E: Archived/superseded story

Used when:

- story has ended, gone stale, or been replaced by a newer story

What happens:

- not shown in active homepage story set
- still accessible by URL
- counts for training/history

---

## Required Backend Systems

The product needs seven backend layers.

### 1. Market Intake Layer

Goal:

Collect only useful market data while avoiding overfetch.

Rules:

- Do not keep every market forever.
- Do not fetch more detail than we need.
- Do not keep thick history for low-value markets.

#### Recommended fetch strategy

Every refresh:

1. Fetch market index/list data from enabled sources.
2. Apply fast pre-filtering:
   - source allowed
   - market active
   - not resolved
   - category not banned
   - title not junk
3. Score rough relevance before durable storage:
   - volume
   - liquidity
   - category
   - keyword priority
   - whether already tracked
4. Only keep full tracking for:
   - already tracked markets
   - currently live story markets
   - markets above minimum quality threshold

#### Market buckets

- `tracked_hot`
- `tracked_warm`
- `tracked_cold`
- `ignored`

Rules:

- `hot`: full snapshots every cycle
- `warm`: snapshots every few cycles
- `cold`: coarse snapshots only
- `ignored`: not stored beyond temporary filter pass

This is how we save both RAM and storage.

---

### 2. Snapshot Storage Layer

Goal:

Keep enough history for real signal detection without filling the disk.

#### Recommended retention policy

For `tracked_hot` markets:

- keep `5m` resolution for `48h`
- keep `1h` resolution for `30d`
- keep `1d` resolution for `180d`

For `tracked_warm` markets:

- keep `15m` resolution for `24h`
- keep `2h` resolution for `14d`
- keep `1d` resolution for `90d`

For `tracked_cold` markets:

- keep only coarse daily snapshots for `30-60d`

#### Downsampling rule

Never keep dense history forever.

Add a compaction job:

- recent data = dense
- older data = merged/downsampled

This is mandatory on a 6 GB disk.

---

### 3. Signal Engine

Goal:

Transform raw market updates into publishable or non-publishable signals.

#### Signal types that matter

- sharp short-term repricing
- sustained weekly/monthly drift
- reversal
- threshold crossing
- volume anomaly
- liquidity surge
- new serious market with strong participation
- cluster-wide confirmation

#### Important product rule

Not every signal becomes a story.

Signal engine output should classify:

- `data_only`
- `watch`
- `article_candidate`
- `article_update_candidate`
- `social_candidate`

This is a big product distinction.

---

### 4. Newsroom Lifecycle Layer

This is the most important missing backend system.

Create:

- `pmn/newsroom/lifecycle.py`

Responsibilities:

- story TTL
- update-vs-new-story decision
- cooling/archive logic
- supersession logic
- homepage slot eligibility

#### Story states

- `draft`
- `published_active`
- `published_developing`
- `published_cooling`
- `published_superseded`
- `published_archived`

#### Key decisions every cycle

For each active story:

1. Is the underlying market/cluster still relevant?
2. Has the signal materially changed?
3. Should the story text be updated?
4. Should only data fields be refreshed?
5. Should the story be demoted?
6. Should a new story replace it?
7. Should the story leave the homepage?

#### Suggested first lifecycle policy

Hero/lead:

- max `24h`
- refresh copy only on material change

Trending:

- max `12h`
- data-only refresh allowed

Browse:

- max `24-72h`
- no rewrite unless reactivated

Archive:

- durable page remains
- not shown in live desks

---

### 5. Writer and Story Quality Layer

Goal:

Make article output sharp enough that PMN feels like a real media product.

#### Writing philosophy

Each story must explain:

1. what changed
2. over what time period
3. why the market is worth watching
4. what kind of signal this is
5. how certain/uncertain the market is

It should avoid:

- robotic repetition
- generic “traders price” spam
- empty buzzwords
- overexplaining PMN's internal process

#### Story structure

Each article should include:

- headline
- subtitle
- concise lede
- 1 short body section explaining the move
- 1 short "why it matters" section
- 1 short "what to watch next" section
- probability/volume/liquidity stats
- source link
- caveat

#### Story quality tiers

- `Tier 1`: homepage lead
- `Tier 2`: strong article
- `Tier 3`: browse/update item
- `Tier 4`: data-only, no article

Only `Tier 1` and `Tier 2` should spend real writing tokens regularly.

---

### 6. Token Budget Layer

Goal:

Keep AI calls rare, intentional, and measurable.

Create:

- `pmn/orchestrator/budget.py`

Track:

- AI writes per hour/day
- image generations per day
- story rewrites per story/day
- social generations per day

#### Hard budget rules

If budget is tight, default to:

- deterministic path
- existing story reuse
- data-only refresh

#### Suggested token policy

Per 5-minute cycle:

- `0` AI calls by default

Per hour:

- max `2-3` full story generations
- max `2` story rewrites

Per day:

- max `5-10` image generations
- max `5-10` social AI packages

These numbers can be tuned, but the architecture must support them.

#### Dirty-set rule

Before any AI call:

Check whether the story is "dirty" enough to justify cost.

Story dirty triggers:

- new story
- delta since publish >= threshold
- threshold crossed
- cluster leader changed
- severe reversal
- homepage lead status changed

If no dirty trigger:

- do not call AI

---

### 7. Image Generation Layer

Goal:

Add article/social visuals without destroying budget.

#### Product rule

Generated images are a luxury layer, not a default layer.

#### Recommended usage

Generate custom images only for:

- lead story
- major social posts
- exceptional stories

For everything else:

- use source-branded chart cards
- use deterministic SVG/HTML card generation

This will save a lot of money and disk.

#### Storage rule

Keep:

- only currently active lead/social images
- small compressed outputs
- purge stale image artifacts on schedule

---

## How the Site Should Feel Alive

This is not only backend logic. It is product behavior.

The site should feel alive because:

- signals reorder
- story badges change
- timestamps update
- leader story changes
- related narratives evolve
- cooling stories fade out

It should not feel alive because:

- the same copy is rewritten every cycle
- cards randomly jump around
- too many stories appear/disappear
- layout is unstable

Backend rule:

**promote controlled change, avoid noisy churn**

---

## Minimal Resource Architecture for a 1 GB VPS

This should be the first serious deployment shape.

### Services

One process can be enough initially:

- orchestrator loop
- SQLite
- static file publisher
- lightweight HTTP server or nginx serving static output

No need for:

- Redis
- heavy worker cluster
- vector DB
- large queues

### Memory principles

- never hold full market universe in memory longer than needed
- stream/filter where possible
- keep only ranked subsets in active processing
- avoid large in-memory raw payload archives

### Disk principles

- store compact JSON and SQLite only
- archive raw source data briefly
- aggressively clean temp assets
- downsample snapshots

### AI principles

- no AI in fetch loop
- no AI on low-priority markets
- no AI rewrite on minor updates

---

## Recommended Refresh Architecture

### Every 5 minutes

Run cheap pipeline:

- fetch source summaries
- pre-filter
- update tracked markets
- write compact snapshots
- detect signals
- compute cheap features

No AI.

### Every 10-15 minutes

Run newsroom control:

- curation
- lifecycle state updates
- homepage/API payload refresh
- data-only story stat updates

Usually still no AI.

### Event-triggered only

Run writer if:

- article candidate promoted
- active story materially changed
- lead story needs rewrite

### Daily/periodic jobs

- snapshot compaction
- retention cleanup
- training export
- feedback aggregation
- drift detection
- image cleanup

---

## Complete Implementation Roadmap

### Phase 1: Product Rules and Lifecycle

Build:

- `pmn/newsroom/lifecycle.py`
- story TTL policy
- update/new/supersede/archive decisions
- active story memory

Success means:

- stories no longer behave like one-off batch outputs
- homepage becomes controlled and alive

### Phase 2: Dirty Set + Budget Gate

Build:

- `pmn/orchestrator/budget.py`
- `pmn/orchestrator/dirty_set.py`
- writer/image call gating

Success means:

- most cycles cost zero AI tokens
- only material changes trigger expensive work

### Phase 3: Tracking Tiers + Snapshot Compaction

Build:

- `hot/warm/cold/ignored` market tiers
- compact history job
- storage caps

Success means:

- system fits comfortably on tiny VPS storage

### Phase 4: Story Quality System

Build:

- story quality tiers
- stricter writer gate
- better "why it matters" and "what to watch next"
- lead-story premium path

Success means:

- article quality becomes visibly better

### Phase 5: Frontend Telemetry

Build:

- real event logging from website
- views, dwell, source clicks, shares

Success means:

- backend can learn what readers value

### Phase 6: Historical Replay

Build:

- replay engine for 2-year dataset
- offline evaluation of signal/story rules

Success means:

- PMN can improve with evidence instead of guesswork

### Phase 7: Conservative Image Workflow

Build:

- template-first visuals
- generated images only for premium outputs

Success means:

- strong social/lead visuals without budget blow-up

---

## Final Product Standard

The backend is good enough only when:

1. It can run on a small VPS for long periods.
2. Most cycles use zero AI tokens.
3. Stories stay fresh without constant rewrites.
4. Article quality is clearly above template spam.
5. Homepage changes intelligently, not chaotically.
6. Storage remains bounded and compact.
7. The system can explain why each story is live.

That is the real standard.

---

## Final Recommendation

The next implementation step should be:

**build the lifecycle manager and token budget gate before doing more frontend work**

Why:

- this is the product brain
- this controls cost
- this controls story quality churn
- this determines whether PMN behaves like a newsroom or a feed

Once those two layers exist, the rest of the system becomes much easier to refine cleanly.

