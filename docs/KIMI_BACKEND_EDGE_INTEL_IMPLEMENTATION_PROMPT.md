# Kimi 2.6 Prompt: PMN Backend Edge Intel Brain

## Role

You are Kimi 2.6 acting as a senior backend engineer and product-minded data architect for PMN.

PMN is a prediction-market intelligence product. It is not a generic dashboard and not a market dump.

The product serves two audiences:

1. Readers who want readable news before traditional headlines fully form.
2. Traders/API customers who want edge from live market repricing, volume, liquidity, narrative shifts, and event probability changes.

Your job is to improve the backend brain without changing the current frontend template.

Do not redesign the frontend in this task.

---

## Product Definition

PMN sells **edge and intel**.

The system should answer:

- What changed?
- How fast did it change?
- How much money moved with it?
- Is the change real or noisy?
- Is this part of an existing narrative?
- Is this a new story, an update, a reversal, or just data?
- Is this useful to a trader, reader, or API customer?

The backend should not ask only:

"What moved the most?"

It should ask:

"What changed in prediction markets in a way that creates fresh, useful, attention-worthy edge?"

Freshness matters because traders care about live edge.

Longer windows also matter because they explain slow belief shifts.

So the backend must support both:

- fast live intel: `5m`, `15m`, `1h`, `3h`, `6h`, `24h`
- narrative belief shifts: `3d`, `7d`, `14d`, `30d`

The key is to route them differently.

The proprietary value of PMN is not the public market data, the website, or the social account.

Those can be copied.

The proprietary value is the engine between data and output:

```text
Prediction market data -> PMN sensing/reporting engine -> useful intel, articles, API edge, social packages
```

This engine must become PMN's moat.

It must sense better, rank better, write better, update better, and learn from outcomes.

Treat this task as building the first serious version of that engine.

---

## Current Backend State

The repo already has:

- SQLite storage with `markets`, `market_snapshots`, `signals`, `stories`, `source_health`, feedback/model tables.
- Snapshot storage in `market_snapshots`.
- Multi-window delta detection in `pmn/signals/delta.py`.
- Trigger detection in `pmn/signals/triggers.py`.
- Curation scoring in `pmn/curation/scoring.py`.
- Editorial policy in `pmn/curation/policy.py` and `curation.json`.
- Lifecycle logic in `pmn/newsroom/lifecycle.py`.
- Gen2 orchestration in `pmn/orchestrator/jobs_gen2.py`.
- Frontend publishing in `pmn/publish/frontend.py`.
- Static story publishing in `pmn/publish/stories.py`.
- Tests in `tests/`.

Recent Codex work also added:

- `docs/PMN_EDITORIAL_BRAIN_V2.md`
- frontend payload now exposes only curated stories, not thousands of raw markets
- public homepage is currently acceptable and should not be redesigned here

Before coding, read:

- `docs/PMN_EDITORIAL_BRAIN_V2.md`
- `docs/PMN_LOW_RESOURCE_AUTONOMOUS_NEWSROOM_IMPLEMENTATION_PLAN.md`
- `pmn/signals/delta.py`
- `pmn/signals/triggers.py`
- `pmn/curation/scoring.py`
- `pmn/curation/policy.py`
- `pmn/newsroom/lifecycle.py`
- `pmn/orchestrator/jobs_gen2.py`
- `pmn/publish/frontend.py`
- `curation.json`

---

## Hard Constraints

1. Do not change the frontend template.
2. Do not add heavy dependencies.
3. Keep the system runnable on a small VPS.
4. Preserve deterministic fallback behavior.
5. Do not make LLM calls inside scoring, delta detection, or curation.
6. Keep AI writing behind lifecycle and budget gates.
7. Do not store huge historical payloads locally.
8. Add tests for every core behavior changed.
9. Preserve existing tests.
10. Avoid broad rewrites when a focused module is enough.

The backend must be cheap, explainable, and reliable.

---

## Core Product Philosophy

PMN has two different outputs:

### Public Newsroom

This needs:

- readable stories
- no repetition
- high attention
- clear narrative
- trustworthy probability framing

### API Edge Product

This needs:

- fresh signals
- structured metadata
- trigger reasons
- confidence scores
- window-level deltas
- severity
- story lifecycle state
- actionable ranking
- low latency

The API customer is not paying for a pretty headline.

They are paying because PMN tells them:

- this market just moved
- this move is unusual
- this move is backed by volume/liquidity
- this move fits an existing narrative
- this move is worth watching now

---

## What Needs To Be Built

Implement a stronger backend edge-intel brain in phases.

The engine should be designed as four cooperating subsystems:

1. `Sense`: detect what changed and why it may matter.
2. `Synthesize`: combine market movement, topic context, source behavior, historical trends, and narrative memory.
3. `Report`: turn selected signals into clean, non-repetitive, high-quality article/API/social outputs.
4. `Learn`: improve the above using feedback, historical replay, editorial labels, and performance metrics.

These are the core business assets.

---

# Phase 1: Layered Edge Scoring

Replace the current single editorial score approach with a layered scoring model.

Do not delete the existing `editorial_score` field. Keep it for compatibility.

Add a richer score object into `decision_json` and/or signal metadata.

Each signal should get:

- `attention_score`
- `narrative_score`
- `conviction_score`
- `motion_score`
- `freshness_score`
- `brand_fit_score`
- `duplication_penalty`
- `edge_score`
- `hero_score`
- `homepage_score`
- `brief_score`
- `live_move_score`
- `api_score`

## Score Definitions

### Attention Score

Measures how much a real user may care.

Inputs:

- named entities
- topic class
- market category
- cluster type
- current narrative relevance
- source volume as proxy for crowd attention

Important:

Do not blindly ban celebrity/culture. Some culture markets can be attention-worthy.

Do not blindly boost all serious topics. Some serious markets are boring.

### Narrative Score

Measures whether a clean article can be written.

Inputs:

- question clarity
- headline rewrite quality
- avoids malformed grammar
- not too obscure
- understandable outcome
- can explain "why it matters"

### Conviction Score

Measures whether the move is reliable.

Inputs:

- volume
- liquidity
- relative volume if available
- multi-window confirmation
- price persistence
- not near settled

### Motion Score

Measures the strength and shape of the change.

Inputs:

- absolute delta
- window
- velocity
- threshold crossing
- reversal
- breakout
- sustained grind
- long-window trend

### Freshness Score

Measures usefulness now.

Freshness must matter more for:

- `live_move_score`
- `api_score`
- `hero_score`

Freshness should matter less for:

- `brief_score`
- long-window belief-shift analysis

### Brand Fit Score

Measures how well the story fits PMN.

Core PMN topics:

- geopolitics
- macro
- crypto
- major elections
- AI / major tech
- commodities
- regulation / courts / policy

Adjacent high-attention topics:

- major celebrity
- entertainment
- sports
- culture

These can appear only when they clear stronger attention/volume/narrative gates.

### Duplication Penalty

Very important.

Penalize:

- same market already live
- same cluster already live
- same narrative already in hero/cards/briefs
- same topic repeated too many times

PMN must not visibly repeat itself.

## Final Score Formulas

Use configurable formulas, but start with:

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

```text
homepage_score =
0.24 * attention +
0.20 * narrative +
0.18 * conviction +
0.16 * motion +
0.10 * freshness +
0.12 * brand_fit
- duplication_penalty
```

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

```text
api_score =
0.16 * attention +
0.10 * narrative +
0.26 * conviction +
0.26 * motion +
0.18 * freshness +
0.04 * brand_fit
- duplication_penalty
```

`editorial_score` should become a compatibility alias, preferably mapped to `homepage_score`.

## Suggested Files

Add:

- `pmn/editorial/__init__.py`
- `pmn/editorial/scoring.py`
- `pmn/editorial/topics.py`
- `pmn/editorial/dedupe.py`

Modify:

- `pmn/curation/scoring.py`
- `pmn/orchestrator/jobs_gen2.py`
- `curation.json`

Keep existing public functions stable where possible.

---

# Phase 1B: Engine Architecture and Proprietary Signal Model

Add a clear engine layer that separates PMN's proprietary intelligence from raw collection.

Suggested package:

- `pmn/engine/__init__.py`
- `pmn/engine/sense.py`
- `pmn/engine/synthesize.py`
- `pmn/engine/report_plan.py`
- `pmn/engine/learn.py`
- `pmn/engine/types.py`

Do not overcomplicate with heavy frameworks.

Use plain Python dataclasses or typed dictionaries.

## Engine Pipeline

The engine should process data like this:

```text
Raw markets
-> normalized snapshots
-> deltas
-> triggers
-> market-event candidates
-> synthesized narrative candidates
-> routed outputs
-> article/API/social plans
-> feedback/replay learning
```

## Important Concepts

### Market Event Candidate

Represents one market that changed.

Contains:

- market identity
- source
- question
- current probability
- all window deltas
- dominant window
- trigger types
- volume/liquidity
- source trust
- topic class
- score layers
- freshness label

### Narrative Candidate

Represents one story/intel angle.

This can merge several related markets.

Example:

- three Iran markets move
- PMN should not publish three repetitive stories
- PMN should synthesize one narrative candidate around Iran risk

Contains:

- cluster key
- lead market
- supporting markets
- narrative angle
- strongest evidence
- counter-signals
- route recommendation
- report plan

### Report Plan

Before writing an article, build a structured plan.

Contains:

- story type
- headline angle
- lede facts
- probability facts
- supporting windows
- why it matters
- caveats
- what not to say
- rewrite/update decision
- target output: article, brief, API, social, live move

The writer should not invent the structure from scratch.

The engine should hand the writer a strong packet.

---

# Phase 1C: The Synthesizer

Build a synthesizer that turns multiple raw signals into one clean editorial/intel decision.

Suggested file:

- `pmn/engine/synthesize.py`

## What It Must Do

1. Group related signals by market and cluster.
2. Merge multiple windows into one dominant story angle.
3. Identify supporting evidence and conflicting evidence.
4. Decide if the signal is:
   - fresh edge
   - sustained belief shift
   - reversal
   - noise
   - duplicate
   - API-only
5. Produce a structured `NarrativeCandidate`.

## Synthesizer Rules

### Rule 1: One market, one dominant public story

If the same market has `1h`, `24h`, `7d`, and `30d` signals, choose one public angle.

Keep other windows as context.

### Rule 2: One cluster, one homepage narrative

If five Iran markets move, pick the best one as the lead market and use the others as supporting context.

Do not publish five Iran cards.

### Rule 3: Fresh edge can be API-only

Some signals are useful to traders but too niche for homepage.

Do not throw these away.

Route them to API-only.

### Rule 4: Long-window moves can become better stories

If a one-month move is strong, high-attention, and readable, it can become a strong article.

But it should be framed as:

- sustained belief shift
- slow repricing
- month-long build

not breaking news.

### Rule 5: Attention alone is not enough

Celebrity/culture markets can pass if they have:

- high attention
- real volume
- clean story
- meaningful movement

But they should not overwhelm core PMN topics.

---

# Phase 1D: Reporter Intelligence Layer

The reporter should not just template headlines.

It should use a structured report plan and quality gates.

Suggested files:

- `pmn/reporter/planner.py`
- `pmn/reporter/editor.py`
- `pmn/reporter/quality_gate.py` existing can be expanded
- `pmn/reporter/style_memory.py`

## Report Planner

Given a `NarrativeCandidate`, produce:

- headline intent
- subtitle intent
- article type
- evidence bullets
- what changed
- why now
- why it matters
- probability movement summary
- risk/caveat
- forbidden phrases

Article types:

- breaking move
- live repricing
- sustained belief shift
- reversal
- threshold crossing
- first liquid board
- API edge alert
- social post

## Headline Quality Rules

A headline should:

- be short enough for a card
- avoid raw market-question grammar
- include the important entity
- include the change only if useful
- read like news, not a generated sentence

Bad:

```text
The Republicans winning the Tennessee governor race in 2026 odds falls 17 points to 75%
```

Better:

```text
Tennessee GOP odds fall from 92% to 75%
```

Better for public article:

```text
Tennessee GOP race reprices after sharp odds collapse
```

Better for API:

```text
TN-GOV GOP: -17 pts in 1h, now 75%
```

## No Repeated Voice

Avoid repeated phrases like:

- traders price
- live editorial signal
- PMN surfaced this
- market-implied probability is not certainty

The caveat is necessary, but not every sentence should sound like a disclaimer.

## Quality Gate

Before any story reaches frontend/API/social output, check:

- headline length
- grammar
- duplicate wording
- repeated phrase count
- whether it explains what changed
- whether the article type matches the window
- whether the same market/cluster is already live
- whether the source facts are present

Reject or downgrade weak copy.

---

# Phase 1E: Self-Improving Learning System

This is essential.

PMN's engine must get better over time.

The learning system should not start as a giant deep-learning project.

Start with practical, low-cost, measurable learning.

Suggested files:

- `pmn/learning/engine_feedback.py`
- `pmn/learning/replay.py`
- `pmn/learning/ranker.py` existing can be expanded
- `pmn/learning/editorial_labels.py`
- `pmn/learning/evaluation.py`
- `pmn/learning/model_registry.py` existing if present

## Learning Sources

Use:

- frontend views
- article clicks
- dwell time
- share clicks
- API signal pulls
- webhook subscriptions
- social post performance
- manual editor labels
- historical replay outcomes

## What The Engine Should Learn

### Learn ranking

Which signals became useful?

Signals of usefulness:

- readers clicked
- traders/API users pulled it
- story got social engagement
- later news validated the market move
- probability continued moving after PMN alert
- story was not quickly reversed/noisy

### Learn topic attention

Which entities/topics produce attention?

Examples:

- Iran may matter often
- obscure local races may not
- some celebrity markets may matter if volume is large enough

### Learn headline performance

Which headlines get clicks without being clickbait?

Track:

- headline template family
- entity
- window
- direction
- article type
- click-through
- dwell time

### Learn false positives

Which signals were noisy?

Examples:

- large move with no follow-through
- low-liquidity market manipulation
- repeated cluster spam
- confusing market nobody cared about

### Learn output routing

Some items should become API-only, some homepage, some social.

The engine should learn which route performed best.

---

# Phase 1F: Historical Replay Training

Use historical data to train/evaluate the engine before live feedback is large.

Suggested file:

- `scripts/replay_history.py`

## Replay Goal

Given historical Polymarket/Kalshi/Heisenberg data:

1. simulate PMN cycles over time
2. generate signals
3. score and route them
4. evaluate whether later price action/news made them useful
5. create training labels

## Replay Labels

A signal can be labeled:

- `valuable_edge`
- `good_public_story`
- `api_only`
- `noise`
- `duplicate`
- `late`
- `low_attention`
- `bad_copy`

## Auto-Labels

Create weak labels automatically.

Examples:

- if probability continued moving in same direction after alert: possible `valuable_edge`
- if market reversed quickly with low liquidity: possible `noise`
- if social/article engagement high: possible `good_public_story`
- if same cluster already published: possible `duplicate`

## Human Labels

Add a small CLI/script for manual labels.

Suggested:

- `scripts/label_signals.py`

Allow editor to label:

- story quality
- attention value
- narrative clarity
- whether it should have been homepage/API/social

This becomes the training data.

---

# Phase 1G: Models To Use

Do not start with an expensive neural model.

Start with:

1. deterministic scoring
2. logistic regression or lightweight gradient boosting if available
3. bandit/champion-challenger routing
4. LLM only for writing/planning when gated

## Recommended Progression

### Gen 1

Rules only.

### Gen 2

Rules plus learned weights from feedback.

### Gen 3

Champion/challenger rankers.

### Gen 4

Route-level learning:

- homepage vs API-only
- brief vs live move
- social vs no-social

### Gen 5

Reporter style learning:

- headline families
- article structures
- social-image prompts

## Important

The model should improve PMN's decisions.

It should not create unexplainable random behavior.

Every score should still be inspectable.

---

# Phase 1H: Engine Evaluation Metrics

Add evaluation reports so we know if the engine is improving.

Suggested file:

- `pmn/learning/evaluation.py`

Metrics:

- signal precision
- signal recall on replay
- duplicate rate
- article click-through
- dwell time
- API pull rate
- social engagement
- false positive rate
- stale signal rate
- rewrite rate
- token cost per useful story
- API edge usefulness proxy

## Edge Usefulness Proxy

For each signal:

- did the market continue moving after detection?
- did volume increase after detection?
- did related markets confirm the move?
- did it cross another threshold?
- did the story/API item receive engagement?

Use this as a low-cost proxy until real customer feedback exists.

---

# Phase 1I: Hermes Agent Role

Hermes should not be the raw brain.

Hermes should be an agent that helps with:

- report writing
- headline variants
- social packages
- image prompt creation
- periodic engine audits
- learning/evaluation reports

The deterministic engine should decide when Hermes is allowed to run.

Hermes should receive structured packets, not raw market chaos.

Packet should include:

- selected narrative candidate
- score breakdown
- article type
- dominant window
- supporting windows
- source facts
- style instructions
- forbidden phrases
- previous related stories
- target output

This prevents Hermes from hallucinating and keeps token usage controlled.

---

# Phase 1J: Proprietary Engine Deliverables

At the end of this phase, the repo should contain:

- a clear `pmn/engine/` package
- layered scoring
- synthesis from raw signals to narrative candidates
- report planning
- learning hooks
- replay/evaluation plan or implementation
- stronger quality gate
- API edge metadata
- tests

Plain English explanation required:

```text
PMN's engine now turns raw market movement into structured edge by detecting movement, merging related signals, scoring attention/narrative/conviction/motion/freshness, routing outputs by usefulness, and learning from feedback/replay.
```

---

# Phase 2: Dominant Window Selection

Right now one market can create many signals from many windows.

That can create repetition and bad story selection.

Build a module that groups signals by market and chooses one dominant editorial angle.

Suggested file:

- `pmn/editorial/window_selector.py`

## Desired Behavior

For each market:

1. collect all active candidate signals across windows
2. compute all score layers
3. choose dominant editorial window
4. keep supporting windows as metadata
5. publish at most one main story angle per market

## Window Roles

### `5m`, `15m`, `1h`

Role:

- live shock
- fast repricing
- reversal
- threshold break

Best output:

- live move
- API alert
- hero only if extremely strong

### `3h`, `6h`, `24h`

Role:

- same-day news repricing
- standard PMN article

Best output:

- homepage card
- brief
- API signal

### `3d`, `7d`

Role:

- sustained trend
- narrative build

Best output:

- belief-shift story
- brief
- category story

### `14d`, `30d`

Role:

- slow belief regime shift
- long-window analysis

Best output:

- analysis brief
- feature-style article
- API context signal

## Examples

If a market is:

- `1h`: +2
- `24h`: +5
- `7d`: +16
- `30d`: +29

Then dominant story should likely be a long belief-shift story, not a weak one-hour move.

If a market is:

- `1h`: -17
- `24h`: -18
- `7d`: -2
- `30d`: +8

Then dominant story should likely be a live collapse/reversal story.

---

# Phase 3: Section Routing

Do not use one ranked list for everything.

Build section-specific routing.

Suggested file:

- `pmn/editorial/routing.py`

Each selected market-event candidate should be routed to one of:

- `ignore`
- `track_only`
- `live_move`
- `brief`
- `homepage`
- `hero`
- `api_only`

## Rules

### Hero

Needs:

- high attention
- high narrative clarity
- strong conviction
- current relevance
- no duplication

### Homepage

Needs:

- clear story
- strong enough score
- decent attention
- not repeated

### Brief

Can be:

- slower trend
- lower urgency
- still readable and useful

### Live Move

Can be:

- fresh
- sharp
- maybe not full-article worthy

### API Only

Can be:

- useful trading signal
- too technical or too niche for public homepage

This is important. API customers may care about things the public homepage should not show.

---

# Phase 4: Freshness and Edge Policy

Freshness matters because PMN sells edge.

But freshness should be interpreted based on surface.

## Live/API Freshness

For live/API signals:

- fresh minutes/hours matter heavily
- stale signals should lose rank quickly
- newly detected reversals should get priority

## Public Story Freshness

For public story cards:

- freshness matters
- but a strong `7d` or `30d` belief shift should not be killed only because it is not a one-hour shock

## Suggested Freshness Labels

Add structured freshness labels:

- `breaking_now`
- `fresh`
- `developing`
- `slow_burn`
- `aging`
- `stale`

Use these labels in signal metadata and API output.

---

# Phase 5: Story Lifecycle V2

Current lifecycle exists but should become more editorially aware.

Modify:

- `pmn/newsroom/lifecycle.py`

Add these lifecycle states:

- `emerging`
- `active`
- `developing`
- `reframed`
- `cooling`
- `archived`

## Key Rules

### Same market moves again

Update existing story.

Do not duplicate.

### Same cluster produces stronger story

Replace or reframe if stronger.

Do not show both unless they are genuinely different narratives.

### Reversal

If odds move opposite direction after publication, mark as `reframed`.

Example:

- old headline: "odds collapse"
- new event: odds rebound strongly

The story should be updated or reframed, not duplicated.

### Threshold crossing

If a story crosses `10`, `25`, `50`, `75`, or `90`, update.

### Material update

If probability changes by configurable amount after publication, update.

Default:

- public story update: `5` points
- API alert update: `3` points
- social update: `8` points

---

# Phase 6: Heisenberg Historical Backfill Plan

Do not implement real Heisenberg API calls unless the API key and docs are already present.

But do build the interface and adapter shape.

Suggested files:

- `pmn/collectors/heisenberg.py`
- `pmn/history/backfill.py`
- `pmn/history/provider.py`

## Goal

Use Heisenberg as long memory.

Local DB should remain the live brain.

Heisenberg should provide:

- historical snapshots
- long-window backfill
- 30d/90d trend reconstruction
- replay/training support

## Local Storage Strategy

Keep local:

- current active snapshots
- signals
- stories
- compact recent history
- downsampled older history

Do not keep huge raw payloads forever.

## Backfill Rules

Query Heisenberg when:

- a market first becomes tracked
- local history is missing for long windows
- a market enters candidate or curated state
- scheduled nightly backfill runs

Do not query Heisenberg for every market every cycle.

## Interface

Create a provider interface like:

```python
class HistoryProvider:
    def fetch_market_history(self, source: str, market_id: str, start: str, end: str) -> list[dict]:
        ...
```

Add a `LocalHistoryProvider` and a placeholder `HeisenbergHistoryProvider`.

The Heisenberg provider can be configured but should fail gracefully if no API key exists.

Environment variable:

```text
HEISENBERG_API_KEY
```

---

# Phase 7: API Edge Output

PMN API customers need structured edge, not just article text.

Update static API publishing if needed.

Suggested files:

- `pmn/publish/api_static.py`
- `pmn/api/repository.py`

Each signal output should include:

- `signal_id`
- `market_id`
- `source`
- `question`
- `url`
- `current_probability`
- `previous_probability`
- `delta_points`
- `dominant_window`
- `supporting_windows`
- `trigger_type`
- `reason_codes`
- `severity`
- `confidence`
- `attention_score`
- `narrative_score`
- `conviction_score`
- `motion_score`
- `freshness_score`
- `edge_score`
- `api_score`
- `route`
- `lifecycle_status`
- `cluster_key`
- `cluster_label`
- `is_duplicate_suppressed`
- `detected_at`

API users should be able to understand:

- why this signal exists
- how fresh it is
- whether it is actionable
- what changed
- whether PMN considers it homepage-worthy or API-only

---

# Phase 8: Tests

Add tests for:

1. Long-window trend can beat short-window noise.
2. Fresh one-hour shock can beat a slow stale trend.
3. Same market with multiple windows produces one dominant candidate.
4. Same cluster does not repeat on homepage.
5. Celebrity/culture market is not always banned if high attention and high volume.
6. Sports does not dominate homepage.
7. API-only signal can exist without public homepage story.
8. Reversal updates/reframes existing story.
9. Threshold crossing updates existing story.
10. Heisenberg provider gracefully no-ops without API key.

Run:

```powershell
python -m unittest discover tests/ -v
```

All existing tests must still pass.

---

## Implementation Discipline

Do not overbuild.

Do not create a giant AI system.

Do not call LLMs in the curation path.

Do not change the frontend template.

The correct approach is:

- deterministic scoring
- structured routing
- careful lifecycle updates
- clear API metadata
- optional history provider
- tests

Keep changes explainable.

---

## Desired Final Output From You

When finished, report:

- files changed
- new modules added
- tests added
- tests passing/failing
- exact scoring/routing behavior implemented
- any Heisenberg work left pending because API docs/key were not available

Also provide a short explanation in plain English:

"How PMN now decides what becomes a story vs live move vs API-only signal."

---

## Final Product Rule

PMN sells fresh edge and readable intel.

A good backend decision is not:

"This market moved."

A good backend decision is:

"This market moved in a way that is fresh, trustworthy, attention-worthy, non-duplicative, and useful to someone trying to understand what prediction markets know before the broader news cycle catches up."
