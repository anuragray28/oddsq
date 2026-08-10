# PMN Backend Autonomy Audit

Updated: 2026-06-04

## Purpose

This document rates the current PMN backend as if it were expected to run on a VPS, refresh continuously, keep the newsroom live without manual babysitting, and stay conservative on AI/token spend.

This is intentionally strict. The benchmark is not "good prototype." The benchmark is:

- Can it run mostly on its own?
- Can it avoid wasting tokens?
- Can it manage article lifecycles intelligently?
- Can it stay trustworthy while markets keep moving?

---

## Executive Rating

Conservative overall backend rating: **5.8 / 10**

This is a good foundation, but not yet a fully autonomous newsroom backend.

What it already does well:

- Collects and stores market data.
- Detects movement across multiple windows.
- Curates signals into ranked sets.
- Publishes structured outputs to website/API/story artifacts.
- Has early learning/reporter infrastructure.
- Has deterministic fallbacks.

What prevents a higher score:

- No true article lifecycle manager.
- No token-budgeting layer.
- No dirty-update system; too much can rerun every cycle.
- No clear update-vs-new-story decision logic.
- No real homepage expiry/demotion/archive policy.
- No frontend telemetry connected yet.
- No image generation pipeline.
- No historical replay loop for 2-year data.
- SQLite lock risk under concurrent jobs.

---

## Scorecard

### 1. Data Collection and Storage: 7.0 / 10

Strong points:

- Multi-source collector shape exists.
- Snapshots are persisted.
- Source health tracking exists.
- Feature store and model/event tables exist.

Weak points:

- SQLite lock behavior is still a real operational concern.
- No explicit concurrency strategy for multiple background workers.
- No "single writer" discipline yet.
- Retention exists for raw archives/logs/snapshots, but not for story lifecycle.

Verdict:

Good for local alpha and early VPS use, but not yet hardened.

### 2. Signal Detection Engine: 7.2 / 10

Strong points:

- Expanded windows exist: `5m`, `15m`, `1h`, `3h`, `6h`, `24h`, `3d`, `7d`, `14d`, `30d`.
- Trigger taxonomy is meaningfully richer than before.
- Severity, confidence, and reason codes exist.
- Trend, volume, and cluster features exist.

Weak points:

- Still mostly market-move detection, not full newsroom event detection.
- No explicit "story continuation" or "story reversal" state machine.
- Cluster logic is useful but still early.
- No strong event memory layer for "we already covered this exact narrative."

Verdict:

Very good signal backbone for a small product. Not yet enough to power a live newsroom by itself.

### 3. Curation and Ranking: 6.4 / 10

Strong points:

- Deterministic scoring exists.
- Hybrid ranker path exists.
- Cluster diversification exists.
- Serious-topic filtering is present.

Weak points:

- Ranking is still too close to score-and-publish, not full editorial decisioning.
- No section-level cooldown logic.
- No "same cluster already on homepage" decay memory across cycles beyond current ranking.
- No explicit per-story freshness windows.
- No audience-value feedback loop connected to live frontend yet.

Verdict:

Promising, but still closer to "smart ranking" than "editorial desk."

### 4. Story Generation and Reporting: 5.8 / 10

Strong points:

- Deterministic reporter exists.
- Hermes/reporter packet, quality gate, and variants exist.
- Fallback path is present.

Weak points:

- Main publishing path is not yet fully lifecycle-aware.
- Reporter variants are not yet the unquestioned primary production path.
- Update-vs-new-story logic is missing.
- Writer can generate copy, but newsroom memory is weak.
- No live token-control policy around when the AI writer is allowed to fire.

Verdict:

Technically present, operationally unfinished.

### 5. Article Lifecycle Management: 3.2 / 10

This is the biggest backend gap.

Missing capabilities:

- How long a story should stay live.
- When a story should be updated instead of replaced.
- When a reversal should supersede the original article.
- When a story should move from hero -> trending -> browse -> archive.
- When a stale story should disappear from the homepage.
- How to avoid multiple near-duplicate articles on the same market/narrative.

Example problem:

If a market drops from `92%` to `75%`, then later falls to `60%`, then rebounds to `95%`, the backend should not blindly produce three unrelated outputs. It should understand:

- same story continuing
- reversal
- supersession
- homepage urgency
- archive timing

Today, that logic is not fully built.

Verdict:

This is the next major backend system that must be built.

### 6. Learning and Feedback Loop: 4.9 / 10

Strong points:

- Gen 1 feedback tables exist.
- Learning scripts exist.
- Model registry/champion/challenger/bandit structure exists.

Weak points:

- Frontend telemetry is not yet connected, so the loop is mostly empty in practice.
- No real feedback-rich training dataset from live readers yet.
- No historical replay pipeline yet.
- No strict production policy for when models can replace prior models.

Verdict:

Architecture exists, but live learning is not yet real.

### 7. Monitoring and Safety: 6.6 / 10

Strong points:

- Drift detection exists.
- Source health exists.
- Quality gate exists.
- Deterministic fallback strategy exists.

Weak points:

- DB lock handling is not mature.
- No global run budget manager.
- No dead-letter queue or failed-job retry coordinator.
- No strong operator dashboard for lifecycle state.

Verdict:

Good skeleton, not yet battle-ready.

### 8. Token/Cost Efficiency: 4.5 / 10

This is the most important product constraint after correctness.

Current risk:

If AI writing, updating, social generation, and future image generation are allowed to rerun every refresh cycle, token spend will become wasteful fast.

Why the current score is low:

- No hard token budget manager exists.
- No "dirty signal only" gating exists at the newsroom level.
- No content hash / rewrite cooldown layer exists.
- No per-story AI cooldown policy exists.
- No generation-budget policy exists for images.

Verdict:

The backend can become efficient, but today it is not yet explicitly optimized around a strict AI budget.

### 9. Autonomous VPS Readiness: 5.6 / 10

Strong points:

- Modular enough to run as jobs.
- Static outputs fit a low-cost deployment path.
- Deterministic fallback is good for reliability.

Weak points:

- Not yet truly self-managing.
- Story lifecycle is incomplete.
- DB locking needs attention.
- Token rules are not enforced.
- No image-generation policy.

Verdict:

It can run, but not yet in the "trust it fully unattended" sense.

---

## Product Truth: Is the Backend Doing Everything We Need?

No.

It is doing a lot of the right things, but it is not yet doing everything required for PMN to function as a self-running prediction-market newsroom.

The biggest missing product behaviors are:

1. Article lifetime logic
2. Update-vs-new-story logic
3. Supersession and reversal logic
4. Token budgeting and conservative AI gating
5. Image generation workflow
6. Real feedback loop from live readers
7. Historical replay and backtesting

---

## What the Backend Must Do to Feel "Complete"

The backend should become a newsroom engine with these states:

- `candidate_signal`
- `curated_signal`
- `story_draft`
- `story_published`
- `story_updating`
- `story_developing`
- `story_cooling`
- `story_superseded`
- `story_archived`

The current system mostly has:

- signal candidate/curated
- story draft/published

That is not enough.

---

## Required Lifecycle Logic

We need a new module:

`pmn/newsroom/lifecycle.py`

Its job should be to make article-level decisions every cycle without using the LLM unless necessary.

### A. Story TTL Rules

Suggested initial conservative TTL:

- `critical` signal: hero/homepage for up to `24h`
- `high` signal: homepage/trending for up to `12h`
- `medium` signal: homepage/browse for up to `6h`
- `low` signal: browse only for `2-4h`

TTL should be extended only if:

- the story receives a material new move
- the cluster remains active
- engagement remains high
- the story is still among top-ranked active narratives

### B. Update vs New Story Rules

Suggested rule:

Update the existing story if all are true:

- same `market_id` or same `cluster_key`
- last published story is within the active TTL
- new move is material
- narrative has not fundamentally changed

Publish a new story if any are true:

- reversal is major
- threshold crossing changes interpretation
- same cluster but new lead market takes over
- time gap is large enough that it is now a separate chapter

### C. Material Update Thresholds

Only trigger AI rewrite if one of these is true:

- `abs(delta since published) >= 5 points`
- crossed a key threshold: `10 / 25 / 50 / 75 / 90`
- signal severity increased
- cluster leader changed
- source volume/liquidity jumped materially
- article is lead story and enough time has passed for scheduled refresh

Otherwise:

- update data in structured payload only
- do not rerun writer
- do not regenerate image

### D. Supersession Rules

If the same cluster has a newer, stronger, more current narrative:

- old article becomes `superseded`
- it remains accessible by URL
- it drops from homepage/trending
- new article becomes canonical

### E. Cooling and Archive Rules

If no material move occurs for a period:

- mark `cooling`
- demote to browse/archive

Suggested archive triggers:

- no material move for `6-12h` depending on severity
- source stale
- story displaced by stronger cluster item
- market near-settled and no new relevance

---

## Token-Optimized Operating Model

The backend must be designed around the fact that AI is expensive relative to your budget.

The safe rule is:

**Most refresh cycles should not call the writer or image generator at all.**

### Recommended Production Cadence

#### Every 5 minutes

Run deterministic only:

- fetch
- normalize
- snapshot store
- source health
- delta detection
- feature extraction for dirty markets only

No LLM.
No image generation.

#### Every 10-15 minutes

Run:

- curation
- lifecycle manager
- publish structured data updates

Still deterministic by default.

#### AI write only on qualifying events

Call the writer only if:

- new article is approved for publish
- active story needs a material update
- lead story rotation requires rewritten copy

Otherwise:

- reuse existing story copy
- refresh only the data values in payloads

#### Image generation only on high-value outputs

Do not generate images every cycle.

Generate images only for:

- homepage lead story on first publish
- major update of lead story if social post is needed
- top `1-3` X/social packages per day

Everything else:

- use template cards
- use source logo + chart only

### Budget Policy

Suggested conservative production rules:

- Max AI-written story generations per hour: `2-4`
- Max image generations per day: `3-8`
- Max social packages per day: `5-10`
- Max full story rewrites per story per 24h: `2`

Anything beyond that should require:

- higher severity
- manual approval
- or strong engagement justification

---

## What Should Be Deterministic vs AI-Driven

### Deterministic, always

- fetch/store snapshots
- signal detection
- feature extraction
- cluster logic
- basic scoring
- lifecycle eligibility checks
- stale/archive checks
- homepage eligibility
- payload updates
- source health
- retention

### AI-driven, only when justified

- headline writing
- subtitle/lede writing
- social copy
- long-form article refresh
- illustration/image prompt generation

### AI should never be in the hot loop for every market

This is the biggest cost principle.

PMN should be:

- deterministic by default
- AI-augmented only on ranked, approved, meaningful deltas

---

## Image Generation Policy

Current backend gap:

There is no fully defined article-image pipeline.

We should add:

- `pmn/publish/images.py`
- `pmn/social/image_jobs.py`
- `out/social/images/`

Each story can have:

- `image_status`
- `image_prompt`
- `image_path`
- `image_version`
- `image_last_generated_at`

### Conservative image strategy

For the website:

- only lead story gets a generated image
- others use clean source/logo/chart composition

For social:

- generate image only for approved outbound posts
- do not regenerate if the same story is only slightly updated

### Image generation trigger

Generate only if:

- story is new and rank >= lead/social threshold
- no existing usable image
- update is large enough to justify a new image

---

## Immediate Backend Priorities

If we want PMN to become truly self-running, these are the next backend priorities in order:

### Priority 1: Story Lifecycle Manager

Create:

- `pmn/newsroom/lifecycle.py`
- story state machine
- TTL, demotion, archive, supersession, update-vs-new rules

Expected impact:

- Biggest jump in backend maturity
- Makes homepage behavior sane
- Prevents story churn and duplication

### Priority 2: Dirty-Update / Budget Gate

Create:

- `pmn/orchestrator/budget.py`
- `pmn/orchestrator/dirty_set.py`

Expected behavior:

- Only changed markets/clusters get expensive processing
- AI calls are explicitly budgeted
- No rewrite if the story materially did not change

### Priority 3: Frontend Telemetry

Connect:

- page views
- source clicks
- dwell time
- shares

Expected impact:

- Makes learning loop real
- Allows ranking and TTL to improve based on actual reader value

### Priority 4: Historical Replay

Create:

- `scripts/replay_historical_engine.py`

Expected impact:

- Lets PMN train and evaluate with the two-year archive
- Makes signal/curation/writer decisions measurable

### Priority 5: Image Pipeline

Create conservative story/social image workflow with strict budget and caching.

---

## Recommended Target Rating

Where the backend should get before calling it "strong":

- `7.5 / 10`: private beta quality
- `8.5 / 10`: strong investor-demo and early VPS autonomy quality
- `9.0+ / 10`: genuinely robust autonomous newsroom backend

To get from current `5.8` to `7.5`, the must-haves are:

1. story lifecycle manager
2. dirty-update/token budget gate
3. telemetry connection
4. historical replay
5. conservative image workflow

---

## Final Judgment

Current PMN backend is:

- more than a prototype
- less than a self-running newsroom

It is a **solid engine foundation**, but not yet a fully autonomous product brain.

The single biggest missing concept is:

**newsroom lifecycle intelligence**

Once PMN knows when to:

- keep a story live
- update a story
- replace a story
- cool a story
- archive a story
- and do all of that without unnecessary AI calls

then the backend becomes much closer to the product we actually want.

