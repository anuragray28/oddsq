# PMN Owner Feedback Mega Response — Complete Scope, Answers, Loops, Standards, and Change Plan

Created: 2026-06-14T07:37:57Z
Repo: `/home/ubuntu/pmn`
File: `/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_MEGA_RESPONSE_20260614.md`

This document is the direct response to the owner’s long-form audio/transcript feedback about PMN’s complete project loop: what the Python files do, what Hermes does today, what Hermes must do next, how Polymarket scraping works, how normalization/storage/signals/history/scoring/writing/publishing work, what is confusing, what must change, and what must be planned before implementation.

It is written as a product/architecture/implementation constitution for PMN. It is intentionally detailed. The owner’s message is treated as product direction.

---

## 1. The owner’s core message, in one paragraph

PMN cannot be just Python files running scrapers and generating deterministic website text. PMN must become a serious prediction-market newsroom where Python does the raw mechanical work — fetch, normalize, store, compute, compare, publish files — and Hermes/AI acts as the editor-in-chief and quality brain. Every important pipeline cluster must produce compact structured output, compare that output against a written MD standard, let Hermes/AI judge whether it meets PMN’s 9/10 standard, apply fixes or feedback where safe, check again, and only then move to the next stage. The final public website must feel better than a normal market dashboard: important, grounded, source-linked, reader-aware, non-generic, continuously updated, and smart with AI tokens.

---

## 2. Current actual state observed in the repo/latest cycle

This section is grounded in current files and latest cycle output checked while creating this document.

Latest checked cycle:

```text
/home/ubuntu/pmn/out/jobs/latest_cycle.json
cycle_at: 2026-06-14T07:26:33Z
```

Important latest-cycle facts:

```text
fetch.polymarket.count = 5000
normalize.total = 2500
event_thinking.events = 2500
event_thinking.packets = 250
event_thinking.publishable_packets = 250
event_thinking.heisenberg_candidates = 0
event_thinking.heisenberg_budget = 10
detect.delta_signals = 1235
detect_heisenberg_long.enabled = true
detect_heisenberg_long.markets_checked = 10
detect_heisenberg_long.heisenberg_available = true
detect_heisenberg_long.signals = 0
curate.scored = 21118
engine.market_candidates = 119
engine.narratives = 41
engine.publishable = 38
publish_frontend.story_pages = 29
publish_frontend.writer_mode = hermes_cli
publish_frontend.variants_generated = 24
publish_frontend.variants_selected = 2
publish_frontend.story_rewrites = 2
public_qa.status = pass
public_qa.safe_to_publish = yes
public_qa.score = 10.0
public_qa.lead_headline = US-Iran nuclear deal odds jump
public_qa.assetPredictions = 1
snapshot_counts.polymarket = 949862
```

Important code/docs currently visible:

```text
pmn/sources/polymarket_identity.py exists
pmn/storage/movement_evidence.py exists
pmn/operator/public_qa.py exists
pmn/operator/daily_report.py exists
pmn/learning/component_health.py exists
pmn/learning/token_roi.py exists
pmn/learning/standards.py exists
docs/PMN_NEWSROOM_STANDARDS.md exists
docs/PMN_HERMES_SELF_REVIEW_PROTOCOL.md exists
docs/PMN_OWNER_FEEDBACK_MEMORY.md exists
docs/standards/01_source_fetch_standards.md through 16_operator_report_standards.md exist
```

This means some of the owner-requested direction is already partially or recently implemented in the repo. This document still records the full desired architecture and what must be verified next.

---

## 3. Plain-English answer: what are orchestrator jobs?

The owner asked: what are `pmn/orchestrator/jobs.py`, `jobs_gen2.py`, and “job fetch sources”? Are these wrong files, old files, or current files?

Answer:

They are conductor files. They are not the scraper itself, not the normalizer itself, not the writer itself, and not Hermes. They are the files that run the pipeline stages in order.

Think of PMN like a newsroom factory:

```text
Collector = reporter gathering raw material
Normalizer = researcher cleaning names/IDs/facts
Storage = archive/database desk
Signal detector = analyst finding movement
Event thinking = editor grouping related contracts into one story/event
Scoring/curation = assigning editorial priority
Reporter/story layer = article writer
Publisher = homepage/API/story-page export
Operator/QA = final editor and quality desk
```

The orchestrator is the manager that says:

```text
Run fetch.
Then run normalize.
Then save snapshots.
Then detect moves.
Then group events.
Then score.
Then write.
Then publish.
Then save stats.
```

So when a report says:

```text
main file: pmn/orchestrator/jobs.py
function: job_fetch_sources
collector: pmn/collectors/polymarket.py
```

It means:

- `job_fetch_sources` is the orchestration job.
- `pmn/collectors/polymarket.py` is the actual Polymarket fetching code.
- The orchestrator calls the collector and passes its output to the next pipeline stage.

This is not automatically wrong. But PMN should document clearly which orchestrator path is active production and which files are legacy/older support.

---

## 4. Step 1 — Trigger/runtime loop, even though it was not visible

The owner said step one was not visible due to spacing. Step one is the runtime trigger.

Current intended/runtime model:

```text
systemd timer or manual run
    -> python3 -m pmn.orchestrator.cli run-once
    -> one complete PMN cycle
```

The production concept:

```text
Timer starts the cycle.
Cycle fetches data.
Cycle updates DB.
Cycle publishes static website files.
Web server serves latest generated files.
```

Important owner direction:

- The timer interval can be 15 minutes later when tokens/resources are comfortable.
- For low-token periods, a 4-hour cycle is acceptable.
- But “cheap” is not the product standard; smart token use is the standard.
- PMN should not waste tokens where deterministic logic gives the same result.
- PMN should spend tokens where quality materially improves.

Required runtime policy:

```text
Low-token mode:
- keep static site alive
- run Python/rule fallback
- reduce Hermes calls
- maybe run less frequently

Premium mode:
- use Hermes for top candidates, story rewrites, public QA, research selection
- keep token ROI logging
- still avoid raw-payload model calls
```

---

## 5. Step 2 — Fetch sources / Polymarket collector

Main file:

```text
pmn/collectors/polymarket.py
```

Purpose:

```text
Fetch current Polymarket events and markets from Gamma API.
Return raw payloads.
Do not decide the final story yet.
```

Endpoints:

```text
https://gamma-api.polymarket.com/events
https://gamma-api.polymarket.com/markets
```

Current cycle:

```text
fetch.polymarket.count = 5000
```

Owner feedback:

1. PMN is Polymarket-only right now.
2. Events contain/branch into markets.
3. We must not miss Polymarket markets.
4. We must not lose event-market relationships.
5. Market ID, event ID, event slug, market slug, related markets, and token IDs matter later for AI and story sense-making.
6. Fetching raw data is not enough; the data must be preserved in a story-useful way.

Answer:

The collector’s job should remain raw and deterministic, but the output must be fed into an identity extraction layer immediately after fetch. Raw fetch is fine, but raw fetch alone is not enough.

Required standards for fetch:

```text
- Fetch both events and markets.
- Respect pagination and configured page limits.
- Record source health.
- Do not make editorial choices here.
- Preserve raw payload for this cycle long enough for normalization.
- Pass events and markets together so relationships can be extracted.
```

Required fields we must preserve from Polymarket:

```text
event_id
event_slug
event_title
event_url
market_id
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
category/tags
end date / close date
```

Current repo note:

```text
pmn/sources/polymarket_identity.py now exists and is designed exactly for this identity/provenance extraction role.
```

What to verify next:

```text
- Every normalized market gets event identity when available.
- Related child markets from event payload are connected.
- Market source URLs survive through DB -> homepage -> story page -> API.
- Heisenberg token IDs survive for history lookups.
```

---

## 6. Step 3 — Normalize data

Main files:

```text
pmn/normalizers/polymarket.py
pmn/storage/snapshots.py
pmn/sources/polymarket_identity.py
```

Current basic normalizer role:

```text
Raw Polymarket market/event payload
    -> PMN internal market record
```

Fields owner saw:

```text
question
slug
source_market_id
probability
24h volume
liquidity
URL
updated_at
raw payload
```

Owner feedback:

- Add event ID if available.
- Add market/event relationship clearly.
- Add related market IDs.
- Add data needed later for AI story-building.
- Normalization should not be only a technical clean-up stage; it should preserve story intelligence.

Probability extraction answer:

The Polymarket probability extraction order is:

```text
1. top-level probability field
2. outcomePrices array, usually first entry as YES price
3. lastTradePrice
4. yes field
5. if none works, probability is missing
```

Why this order exists:

```text
Polymarket payloads are not always uniform.
Some markets expose probability directly.
Some expose outcomePrices as stringified JSON.
Some only expose lastTradePrice.
The normalizer tries the most direct field first, then fallbacks.
```

Required normalized record shape:

```json
{
  "source": "Polymarket",
  "market_id": "pmn internal stable id",
  "source_market_id": "polymarket id",
  "condition_id": "condition id",
  "question_id": "question id if present",
  "slug": "market slug",
  "market_slug": "market slug",
  "event_id": "polymarket event id",
  "event_slug": "polymarket event slug",
  "event_title": "event title",
  "related_market_ids": ["..."],
  "yes_token_id": "...",
  "no_token_id": "...",
  "clob_token_ids": ["..."],
  "question": "market question",
  "category": "topic/family",
  "probability": 39.0,
  "volume_24h": 50000,
  "liquidity": 100000,
  "source_url": "https://polymarket.com/event/...",
  "canonical_event_url": "https://polymarket.com/event/...",
  "canonical_market_url": "https://polymarket.com/market/...",
  "updated_at": "...",
  "raw_provenance": {}
}
```

Hermes role at this stage:

Hermes should not read all 2,500 raw records. Hermes should receive a compact QA report:

```text
- How many records had event_id?
- How many had market_id?
- How many had condition_id/token_id?
- How many had source_url?
- Sample rows missing critical fields.
- Whether the missing fields are acceptable or dangerous.
```

If many important rows lack IDs, Hermes should mark normalization incomplete and create a fix prompt/task.

---

## 7. Step 4 — SQLite DB and snapshot storage

Main files:

```text
pmn/storage/db.py
pmn/storage/snapshots.py
pmn/storage/schema.sql
pmn/storage/movement_evidence.py
```

Owner saw `/home/ubuntu/pmn/pmnlib.db`; current repo/runtime uses live DB files such as:

```text
/home/ubuntu/pmn/pmn-live.db
/home/ubuntu/pmn/pmn-live.db-wal
/home/ubuntu/pmn/pmn-live.db-shm
```

Current DB concepts:

```text
markets table = canonical market registry
market_snapshots = each observed market probability/volume/liquidity state
hourly_rollup = compressed hourly history
daily_rollup = compressed daily history
signals = detected movement signals
stories = published story memory
event_thinking_cache = event-packet/lifecycle support
movement_evidence = evidence for windowed movement, where implemented
```

Latest snapshot count:

```text
snapshot_counts.polymarket = 949862
```

Owner question:

How long are we storing data for? How can we know 7d/30d if not storing or not using Heisenberg?

Answer:

There are two types of history:

```text
1. Local PMN history:
   snapshots and rollups that PMN collected itself over time.

2. External Heisenberg history:
   historical Polymarket data that PMN can ask for when local history is incomplete or when long-window authority is required.
```

The correct rule:

```text
For 1h/3h/4h/12h/24h:
- use local snapshots.

For 3d/7d/10d/15d/21d/30d:
- use local only if PMN has enough coverage, OR
- use Heisenberg, OR
- do not claim the move.
```

Important owner instruction:

PMN must never write a 30-day story if it cannot prove the 30-day delta.

Storage change required:

Every movement should have an evidence record:

```json
{
  "market_id": "...",
  "event_id": "...",
  "window": "30d",
  "current_probability": 39,
  "previous_probability": 19,
  "delta_points": 20,
  "volume_24h": 50000,
  "volume_window": 450000,
  "liquidity": 100000,
  "provider": "heisenberg|local",
  "coverage_ratio": 0.92,
  "checked_at": "..."
}
```

---

## 8. Step 5 — Event thinking layer

Main files:

```text
pmn/engine/event_thinking.py
pmn/orchestrator/jobs_gen2.py
```

Purpose:

```text
Do not treat each Polymarket contract as a separate article.
Group related markets into event packets.
```

Owner agreed this is core PMN.

Example:

```text
Event: Georgia Governor Republican primary
    Market: Burt Jones wins
    Market: Rick Jackson wins
    Market: other candidate wins
```

Current latest cycle:

```text
event_thinking.events = 2500
event_thinking.packets = 250
event_thinking.publishable_packets = 250
event_thinking.heisenberg_candidates = 0
families = politics/world/finance/asset_pricing/sports/culture
```

Owner question:

How are Heisenberg candidates found?

Answer:

Heisenberg candidates should not be all markets. They should be the small subset where long-window historical evidence would matter.

Candidate logic should be:

```text
Start with all normalized markets.
Group them into event packets.
Score local movement, activity, topic importance, and story potential.
Only pick candidates where long-window data would change story/ranking.
Limit by budget.
Cache results.
Do not re-query recently checked markets unless necessary.
```

Heisenberg candidate reasons should be explicit:

```text
- possible homepage lead
- high-importance geopolitical/macro/AI/election/crypto event
- strong current short-window movement but missing long-window context
- large related-market event packet
- high volume/liquidity
- owner-priority topic
```

What Hermes should do here:

Hermes should review only compact event packets, not all raw markets. A Hermes packet should contain:

```text
event title
event id/slug
related markets
best market movement
volumes/liquidity
category/family
possible story angle
why it matters
why it may be junk
whether Heisenberg is worth spending on it
```

Hermes can then say:

```text
Use Heisenberg here.
Skip this, low value.
Group these markets into one event.
Do not let this duplicate flood homepage.
This should be a lead candidate.
```

---

## 9. Step 6 — Movement detection

Main files:

```text
pmn/signals/delta.py
pmn/signals/triggers.py
pmn/editorial/movement_policy.py
```

Purpose:

```text
Compare latest probability against prior probability across windows.
Create candidate signals when movement is meaningful.
```

Short windows:

```text
1h, 3h, 4h, 12h, 24h
```

Long windows:

```text
3d, 7d, 10d, 15d, 21d, 30d
```

Current threshold concept:

```text
1h-24h: around 5 points public movement, 10 points strong movement
3d/7d: around 10 points public movement
10d/15d/21d/30d: around 20 points public movement
```

Owner feedback:

- This logic is good.
- But volume must match the window.
- A 30d story should show 30d/window activity, not only 24h volume.
- 24h volume can still be shown as extra freshness context.

Correct evidence model:

```text
If window = 1h:
    use 1h delta and current/recent activity.

If window = 24h:
    use 24h delta and 24h volume.

If window = 30d:
    use 30d delta and 30d/window volume or best historical activity proxy.
    also show 24h volume as current liquidity/freshness, but do not pretend it is 30d volume.
```

Direct answer to owner’s tricky question:

How do we know it changed this much in 30 days without asking Heisenberg for every market?

We do not ask Heisenberg for every market. The correct process is:

```text
1. Use local data to shortlist important candidates.
2. Use scoring/event-thinking to choose maybe 10-50 candidates, not 2,500.
3. Ask Heisenberg only for those candidates/windows.
4. Cache the answer.
5. Publish 30d claims only if evidence exists.
```

If local history already covers a market for 30 days, PMN can calculate locally. If it does not, Heisenberg is needed. If neither is available, no 30d claim.

---

## 10. Step 7 — Heisenberg long-window layer

Main files:

```text
pmn/history/heisenberg.py
pmn/history/heisenberg_moves.py
pmn/history/provider.py
```

Owner feedback:

- Heisenberg is available.
- It should be used.
- It should not be hammered.
- Current earlier report said `heisenberg_available=false`, which was wrong/degraded.
- Need a small test and service environment fix.

Current latest cycle now says:

```text
heisenberg_available = true
markets_checked = 10
heisenberg_budget = 10
signals = 0
```

This is good because it means:

```text
- Heisenberg is now visible to the runtime.
- PMN is not querying all markets.
- PMN is checking a budgeted shortlist.
```

But it still needs continued verification:

```text
- Are the 10 candidates the right 10?
- Are token IDs/condition IDs correct?
- Are no candidates found because there are no long-window moves, or because evidence extraction is incomplete?
- Is movement_evidence_written expected to be 0 or should it write unavailable checks too?
```

Recommended Heisenberg policy:

```text
Budget per cycle: 10 in low-token/low-load mode.
Budget later: 25-50 when needed.
Never query all 2,500.
Cache each market/window result.
Backoff failures.
Prioritize lead candidates and major topics.
```

Heisenberg should be used for:

```text
3d, 7d, 10d, 15d, 21d, 30d movement evidence
historical price/probability candles
window volume/activity if available
resolving token/candlestick history when local DB lacks coverage
```

Heisenberg should not be used for:

```text
random low-volume items
low-value celebrity/culture stories
all branches of the same event
fresh 1h/24h moves already handled locally
duplicate markets already checked recently
```

---

## 11. Step 8 — Scoring and curation

Main files:

```text
pmn/editorial/scoring.py
pmn/editorial/routing.py
pmn/editorial/topics.py
pmn/editorial/dedupe.py
pmn/curation/scoring.py
```

Owner feedback:

This is where PMN needs the “creamy layer” of AI/editorial thinking.

Owner wants:

```text
- not just largest movement
- importance-aware scoring
- duplicate suppression
- topic class awareness
- reader attention awareness
- sports allowed when major
- token launches allowed only when important/volume-backed
- Taylor Swift-type fluff suppressed unless truly huge
- Donald Trump visits Kansas should not beat Iran war/nuclear/macro stories
- Google Trends/social/news attention may help compare 50 possible topics
```

Correct scoring stack:

```text
movement_score = how big/fast the probability moved
activity_score = volume/liquidity/window activity
importance_score = real-world consequence
reader_attention_score = likely broad interest
narrative_score = can we write a good rich story?
freshness_score = is it happening now?
source_context_score = can sources explain it?
dedupe_score = does this duplicate another branch?
brand_fit_score = does this fit serious PMN?
risk_penalty = junk, low volume, celebrity fluff, weird market, stale near-settled odds
```

Lead should not be:

```text
largest delta wins
```

Lead should be:

```text
best story for a serious PMN reader right now
```

Examples owner gave or implied:

Better lead candidates:

```text
US-Iran nuclear deal odds jump
Trump attack/Iran invasion odds move
Ukraine/Russia territory concession odds shift
Fed/rate/inflation moves
OpenAI/Anthropic/Nvidia/AI market shifts
BTC/ETH major downside/upside markets
major election outcome changes
India-Pakistan cricket or Argentina-Portugal football if genuinely huge
```

Bad lead candidates unless extraordinary:

```text
Taylor Swift wedding attendance
Trump visits Kansas in 2026
small local race with low volume
tiny token launch with $2k volume
$60/$100 volume markets
near-settled dead markets
```

Important owner threshold:

If a market has only $2k volume, PMN usually should not publish a full article about it. A serious public article should generally require meaningful backing, possibly around $50,000+ activity depending on category and context.

Recommended rule:

```text
Public homepage/story default minimum:
- normal serious story: >= $15k activity minimum, preferably higher
- premium article/lead: often >= $50k or strong liquidity/major importance exception
- low-value/culture: much higher threshold if allowed at all
```

---

## 12. Step 9 — Engine pipeline Gen2

Main file:

```text
pmn/orchestrator/jobs_gen2.py
```

Owner question:

How is this different from event thinking/scoring? Are we doing the same thing twice?

Answer:

The layers should be separated like this:

```text
Event thinking:
    Groups markets into event packets.

Signal detection:
    Computes probability movement evidence.

Editorial scoring:
    Scores importance/newsworthiness/dedupe/brand fit.

Engine synthesis:
    Merges packets + signals + scores into candidate stories/routes.

Publisher:
    Converts selected candidates into homepage/story/API files.

Hermes:
    Reviews compact outputs, improves important stories, catches bad ranking, checks standards.
```

So Gen2 engine is the assembly layer. It takes evidence from earlier layers and decides what becomes:

```text
homepage
hero/lead
brief
live move
api only
track only
ignore
```

Required improvement:

Make the boundary explicit in docs and code comments so no operator is confused.

---

## 13. Step 10 — Lifecycle memory

Main file:

```text
pmn/newsroom/lifecycle.py
```

Owner feedback:

This is a major PMN feature. PMN must not rebuild from scratch and forget everything.

Lifecycle must know:

```text
- why a story was published
- when it was first published
- when it was last refreshed
- when it should expire
- what window justified it
- whether it still qualifies
- whether direction changed
- whether the headline/article needs updating
- whether it should be removed from homepage
```

Latest cycle:

```text
refresh_existing = 4
update_existing = 5
carry_forward_memory = 20
archived_stories = 0
```

Owner’s key example:

If a story was published because odds were +30 cents, and later it becomes -50 cents, PMN cannot keep the old headline. The headline, article, and context must update.

Required lifecycle decision logic:

```text
If same event keeps moving same direction:
    update stats and maybe strengthen headline.

If same event reverses direction materially:
    rewrite headline and story.

If story stagnates:
    remove from homepage after allowed period.

If story remains important but no new movement:
    keep story page accessible but reduce homepage priority.

If stronger related story appears:
    replace lead and move old story down.
```

Recommended lifecycle storage fields:

```text
published_because
dominant_window
original_probability
latest_probability
last_direction
current_direction
expires_at
next_review_at
last_requalified_at
last_rewritten_at
last_ai_review_score
owner_feedback_tags
```

---

## 14. Step 11 — Story writing and Hermes role

Main files:

```text
pmn/reporter/rule_based.py
pmn/reporter/hermes_engine.py
pmn/reporter/article.py
pmn/reporter/quality_gate.py
pmn/reporter/variants.py
pmn/reporter/style_guide.py
```

Owner feedback:

This is one of the most important parts.

The owner does not want normal Python template writing to be the final newsroom voice. Python can structure data and create fallback copy, but Hermes/AI must review, improve, and approve important public output.

Current latest cycle:

```text
writer_mode = hermes_cli
story_rewrites = 2
variants_generated = 24
variants_selected = 2
budget denials exist due cycle_budget_exhausted
```

This indicates Hermes writing/rewrite is now active in some form, but the owner’s desired loop is broader and stricter.

Owner-required writing loop:

```text
Python cluster runs.
It outputs compact story packet.
Hermes reads packet + standards MD.
Hermes judges if output is 9/10.
If not, Hermes gives feedback/rewrite.
System applies feedback where safe.
Hermes checks again.
Only then story moves to final publish gate.
```

Story writing must be:

```text
neutral
rich
specific
source-grounded
non-generic
reader-aware
market-evidence-backed
```

A story should answer:

```text
What moved?
What outcome is priced?
How much did it move?
Over what window?
What volume/liquidity supports it?
Why does it matter?
What does the market not prove?
Where can the reader verify it?
```

Forbidden/generic public copy:

```text
reprices on prediction markets
draws fresh prediction-market interest
PMN is flagging
new to us
first read
shifts on prediction-market repricing
empty “market-implied probability is not certainty” boilerplate everywhere
No article context available
Attached to the memo
```

Fallback rule:

If tokens are exhausted, PMN may publish deterministic safe copy. But it must be clearly treated as fallback quality, not the final premium target.

---

## 15. Step 12 — Research context layer

Owner feedback:

This is very important. Research must not be shallow. If PMN is writing about Trump/Iran, Hermes should think which sources can actually cover that: geopolitics, national security, international news, official statements, etc. PMN must not attach random or weak context.

Required research loop:

```text
Story packet identifies topic/family/subject.
Hermes selects source plan.
System fetches a small set of relevant sources.
Hermes reads/summarizes only useful items.
Weak/unrelated sources are rejected.
Article uses neutral factual context.
Quality gate checks no unsupported causality.
```

Topic source playbooks:

```text
Geopolitics / war / Iran / Israel / Ukraine:
- Reuters/AP/BBC/Al Jazeera/Axios/FT-like sources where available
- official government statements
- GDELT/Google News for breadth

Macro / Fed / rates:
- Fed/FOMC sources
- Reuters/CNBC/MarketWatch-like coverage
- official economic calendars/data

AI / tech / IPO:
- official company statements
- SEC filings where relevant
- Reuters/business/tech sources
- credible AI/tech outlets

Crypto/assets:
- Polymarket first
- CoinDesk/The Block-style sources where available
- market context and liquidity

Sports:
- only if major attention
- official league/schedule sources
- ESPN/Cricbuzz/FIFA/ICC-type sources depending topic
```

Hard rule:

If research was not actually checked, PMN must not pretend it has outside article context. It should write only market-context copy.

---

## 16. Step 13 — Frontend publishing / final public product

Main files:

```text
pmn/publish/frontend.py
pmn/publish/stories.py
pmn/publish/api_static.py
pmn/publish/atomic.py
pmn/operator/public_qa.py
```

Owner feedback:

This is where PMN becomes a public product. This final gateway must be 10/10. AI must check everything before final deployment.

Current latest public QA:

```text
status = pass
safe_to_publish = yes
score = 10.0
items_checked = 82
lead_headline = US-Iran nuclear deal odds jump
breaking = 12
trending = 9
assetPredictions = 1
signals = 59
```

Good:

```text
- public QA exists
- lead headline is strong/important
- source/link/evidence checks pass in current QA
```

Remaining owner concern:

```text
assetPredictions = 1
```

Owner is right that asset predictions should usually have more than one item if relevant Polymarket asset markets exist.

Asset rail rules:

Include:

```text
BTC/ETH/SOL/XRP/HYPE price targets
oil/gold price targets
major stock price targets
major asset downside/upside risk
```

Exclude:

```text
IPO timing
acquisition odds
company status not tied to asset price
Fed/rates as asset rail
random finance narratives that are not asset-price intelligence
```

Final homepage QA must check:

```text
lead quality
lead replaceability if stronger story appears
breaking/trending diversity
duplicate events
asset rail population and purity
ticker readability
source URLs
story URLs
event IDs
market IDs
public copy quality
long-window evidence labels
```

Owner’s lead replacement point:

If US-Iran nuclear deal is lead now, but a stronger current-month Iran attack/war/major election story moves sharply, PMN should replace lead and move the older story down. Lifecycle should preserve the older story, but ranking should choose the stronger current lead.

---

## 17. Step 14 — Static API publishing

Main files:

```text
pmn/publish/api_static.py
out/api/v1/*.json
```

Owner feedback:

Do not focus deeply on API right now. It is fine for now, but AI can later be a gateway.

Current plan:

```text
Do not redesign API now.
Keep API stable.
Add contract checks.
Ensure event/market/source fields are present.
Prevent broken public payload fields.
```

API should eventually include:

```text
eventId
eventSlug
marketId
marketSlug
conditionId
sourceUrl
storyUrl
window
probability
previousProbability
deltaPoints
volume24h
volumeWindow when relevant
historyProvider when relevant
```

---

## 18. Step 15 — Social layer

Main files:

```text
pmn/social/*
pmn/publish/social_queue.py
```

Owner feedback:

Social is not the focus right now. Do not spend major effort. Tokens are a concern.

Required policy:

```text
publish_social = false unless owner explicitly enables it.
No social posting automatically.
No image generation automatically.
Social copy can be planned later after core website quality is strong.
```

---

## 19. Step 16 — Testing, evaluation, learning layer

Owner feedback:

This is the father/brain of the system.

It should:

```text
learn from feedback
store standards
check every component
avoid crashing the whole site
fallback on failures
avoid hammering broken APIs
measure token ROI
send owner updates
```

Current repo includes:

```text
pmn/learning/component_health.py
pmn/learning/token_roi.py
pmn/learning/standards.py
pmn/operator/daily_report.py
docs/PMN_OWNER_FEEDBACK_MEMORY.md
docs/PMN_HERMES_SELF_REVIEW_PROTOCOL.md
docs/standards/*.md
```

This matches the owner direction but must be verified operationally.

Required component-health behavior:

```text
If a dependency fails once:
    record failure
    use fallback
    do not crash site

If it fails repeatedly:
    back off
    alert operator/Hermes
    do not retry rapidly

If it recovers:
    smoke test
    restore normal use
```

Required token ROI behavior:

For each AI/Hermes call, record:

```text
stage
packet/story id
before quality score
after quality score
tokens/cost estimate
was output published?
would deterministic fallback have been same?
lesson learned
```

Owner’s crucial token point:

The goal is not “cheap deterministic launch mode” forever. The goal is smart token use. Even if PMN has more money/tokens later, it should still avoid waste. The learning layer should detect when AI calls did not improve the result and reduce those calls next time.

---

## 20. Step 17 — Repo component map

Owner saw the repo is a mix of live product files, planning docs, ops, generation, frontend, scripts, assets, tests.

Clean component map:

```text
pmn/collectors
    raw source fetchers; Polymarket Gamma API lives here

pmn/sources
    identity/provenance extraction, especially Polymarket event/market IDs

pmn/normalizers
    raw source rows -> PMN internal market records

pmn/storage
    SQLite schema, snapshots, rollups, movement evidence, DB helpers

pmn/history
    local history + Heisenberg history provider

pmn/signals
    probability movement detection and trigger classification

pmn/engine
    event thinking, synthesis, report planning, sense layer

pmn/editorial
    topic classification, movement policy, routing, scoring, dedupe

pmn/curation
    scoring and clustering support

pmn/reporter
    article packets, rule-based fallback, Hermes writer, variants, quality gate

pmn/research
    source/research context cache

pmn/newsroom
    story lifecycle memory

pmn/publish
    frontend JSON, story HTML, static API, atomic publish, social queue

pmn/operator
    public QA and daily operator reports

pmn/learning
    component health, token ROI, standards, feedback/ranker learning

pmn/social
    future social engine, currently off

tests
    unit/regression tests

docs
    architecture, standards, owner prompts, runbooks

out
    generated runtime outputs

stories
    generated story pages
```

Required doc improvement:

Add an owner-readable “active path vs older path” map so nobody confuses active Gen2 production with older scaffold names.

---

## 21. Step 18/19 — Hermes loops and operator scaffold

Owner feedback:

The owner does not want Hermes to be a passive chat tool. Hermes must be at the end of important loops and sometimes at the start, deciding what to check next, what standard applies, and whether output passes.

Required Hermes checkpoints:

```text
1. Fetch/source health checkpoint
2. Normalization identity completeness checkpoint
3. Storage/history sufficiency checkpoint
4. Event packet checkpoint
5. Movement evidence checkpoint
6. Heisenberg candidate checkpoint
7. Editorial ranking checkpoint
8. Research-source selection checkpoint
9. Story writing/rewrite checkpoint
10. Story-page QA checkpoint
11. Frontend public-surface checkpoint
12. Learning/token ROI/daily report checkpoint
```

Important token rule:

Hermes should not receive raw 2,500-market payloads. Python must create compact packets and exception summaries.

Correct packet style:

```json
{
  "cycle_id": "...",
  "stage": "curation_finalists",
  "top_candidates": [
    {
      "event": "US-Iran nuclear deal before 2027",
      "market_id": "...",
      "event_id": "...",
      "probability": 39,
      "delta": 12,
      "window": "24h",
      "volume": 90000,
      "why_python_ranked_it": "high movement + world topic + high activity",
      "risks": []
    }
  ],
  "standard_file": "docs/standards/07_editorial_scoring_standards.md",
  "decision_needed": "approve lead / rerank / reject low-value"
}
```

Hermes output should be structured:

```json
{
  "decision": "approve|reject|rewrite|rerank|fallback",
  "score": 9.4,
  "reasons": ["..."],
  "required_changes": ["..."],
  "safe_to_publish": true
}
```

---

## 22. Standards MD files per loop

Owner explicitly asked for an MD standard/protocol at every loop.

Current repo already shows these files exist:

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

Each standard should contain:

```text
purpose
inputs
outputs
required fields
quality rubric
forbidden outputs
when to call Hermes
when not to call Hermes
fallback behavior
tests protecting the standard
examples of pass/fail
owner feedback incorporated
```

The standards should not be dead docs. The runtime should reference them in QA reports and Hermes prompts.

---

## 23. Owner questions answered directly

### Q1. Are markets branches inside events?

Yes. PMN must treat event as parent/context and markets as branches/contracts. That relationship must be preserved with event IDs and related market IDs.

### Q2. Is `polymarket.py` the primary resource?

Yes, for source fetching. But it should remain a raw collector. Identity/provenance extraction and normalization should happen immediately after.

### Q3. Are we missing event IDs now?

Earlier normalizer looked too basic. Current repo now has `pmn/sources/polymarket_identity.py`, which is the correct direction. Next verification is whether all payloads and public outputs actually carry those IDs.

### Q4. Do we need Hermes in normalization?

Not for every row. We need deterministic extraction plus Hermes review of compact missing-field/anomaly summaries.

### Q5. Do we need a smart engine at normalization stage?

Not a heavy AI engine. The movement/newsworthiness engine belongs after storage/signals. But identity completeness QA belongs at normalization.

### Q6. How do 30d changes work?

Use local snapshots only if coverage exists; otherwise use Heisenberg; otherwise do not claim 30d.

### Q7. Are we asking Heisenberg for all markets?

No, and we should never do that. Latest cycle checked 10 markets. That is the right style: budgeted shortlist.

### Q8. Why did Heisenberg previously say unavailable?

Likely the runtime environment lacked `HEISENBERG_API_TOKEN`/`HEISENBERG_API_KEY`. Latest cycle now says `heisenberg_available=true`, so this may have been fixed.

### Q9. Why are Heisenberg candidates 0?

Possibilities:

```text
- no current candidates met the long-window threshold
- candidate selection is too strict
- candidate selection is not choosing the right markets
- history lookup works but returns no qualifying deltas
- movement_evidence writing only writes positive candidates, not checked negatives
```

This needs review.

### Q10. Should ranking be based only on 24h volume?

No. Window-specific activity should matter. 24h volume can be freshness context, but long-window stories need long-window evidence/activity where possible.

### Q11. Should Taylor Swift wedding-type stories appear?

Usually no. Only if massive attention/activity makes it genuinely PMN-worthy. Default should heavily penalize low-value celebrity/culture items.

### Q12. Are sports allowed?

Yes, if major and attention-worthy. Big global cricket/football can be valid. Low-attention sports clutter should be penalized.

### Q13. Is deterministic scoring enough?

Not for final public product. Deterministic scoring should shortlist. Hermes/AI should review important finalists and final public surfaces.

### Q14. Should Hermes write all stories?

No. Hermes should write/rewrite important public stories within budget. Deterministic safe fallback remains for low-value/low-token cases.

### Q15. What is the public quality target?

9/10 minimum for important public output; final homepage gate should target 10/10.

### Q16. Should the website crash if one component fails?

No. Fallback and backoff are mandatory.

### Q17. Should PMN report to owner daily?

Yes. One concise but complete daily owner report should summarize health, quality, tokens, failures, rewrites, removed stories, and next actions.

### Q18. Should social be active?

No, not now. Keep social off until owner asks.

### Q19. Should API be redesigned now?

No. Keep stable, add field/schema QA, revisit later.

### Q20. What is PMN in plain English?

PMN is a prediction-market intelligence newsroom. It watches market belief shifts and turns them into serious, source-grounded, reader-useful intelligence before mainstream news fully packages the story.

---

## 24. Implementation and verification roadmap

### Phase A — Verify what is already implemented

Run/read:

```text
latest_cycle.json
home.json
public_qa_latest.json
daily reports
DB schema
sample public story JSON
```

Confirm:

```text
event IDs are present in DB and payloads
market IDs are present in DB and payloads
source URLs are correct
Heisenberg available true
movement evidence records are written correctly
Hermes writer mode actually improves copy
public QA is strict enough
asset rail is underpopulated and why
```

### Phase B — Strengthen identity and event graph

```text
- verify `polymarket_identity.py` integration into normalizer
- add tests with event payload containing multiple markets
- add tests with condition IDs/token IDs
- ensure related markets survive into event packets
```

### Phase C — Strengthen long-window evidence

```text
- verify Heisenberg candidate selection
- store checked negative evidence or reason for no signal
- add window volume where available
- prevent long-window public copy without provider/coverage evidence
```

### Phase D — Strengthen ranking and asset rail

```text
- add importance score
- add reader attention score
- add low-value/culture penalties
- allow major sports exceptions
- improve asset rail source pool and purity
- test that low-value celebrity/local markets cannot beat geopolitics/macro/AI leads
```

### Phase E — Strengthen Hermes loops

```text
- make compact packets per stage
- reference standards MD in prompts
- log Hermes decisions
- log token ROI
- allow one or two rewrite loops for top stories
- preserve deterministic fallback
```

### Phase F — Strengthen research

```text
- topic-specific source playbooks
- source relevance checks
- no fake context
- research cache
- source citations/links where public design supports them
```

### Phase G — Strengthen owner reports

```text
- daily report with health/quality/token/learning sections
- unresolved owner feedback checklist
- exact Codex/Hermes tasks for next cycle
```

---

## 25. Required tests

Add/verify tests for:

```text
1. event ID extraction
2. market ID extraction
3. related markets extraction
4. condition/token IDs extraction
5. source URL preservation
6. Heisenberg availability config
7. Heisenberg budget enforcement
8. long-window claim blocked without evidence
9. window volume not confused with 24h volume
10. low-value celebrity suppressed
11. major sports allowed when important
12. asset rail purity
13. asset rail population
14. lead replacement when stronger story appears
15. lifecycle reversal rewrite
16. stagnant story removal
17. public QA catches missing event ID
18. public QA catches generic copy
19. Hermes decision logging
20. token ROI logging
21. fallback on AI unavailable
22. fallback on Heisenberg unavailable
23. no rapid retry hammering
24. daily report written
```

---

## 26. Final PMN architecture diagram

```text
Timer / manual run
    |
    v
Fetch Polymarket events + markets
    |
    v
Extract identity/provenance
(event_id, market_id, condition_id, token_id, related markets, URLs)
    |
    v
Normalize into PMN records
    |
    v
Store markets + snapshots + rollups
    |
    v
Build event packets
    |
    v
Detect local short-window movement
    |
    v
Choose Heisenberg candidates, budgeted and cached
    |
    v
Fetch long-window history only for shortlisted important markets
    |
    v
Write movement evidence
    |
    v
Score by movement + activity + importance + attention + narrative + freshness + dedupe + brand fit
    |
    v
Hermes curation checkpoint against standards
    |
    v
Research source selection for important stories
    |
    v
Story packet creation
    |
    v
Hermes write/rewrite/QA loop for premium stories
    |
    v
Lifecycle memory: carry, update, rewrite, expire, remove
    |
    v
Frontend/API/story page candidate output
    |
    v
Public QA final gate
    |
    v
Atomic publish or fallback to last safe output
    |
    v
Learning logs + token ROI + component health + daily owner report
```

---

## 27. Final instruction summary for Codex/Hermes after owner approval

When implementation begins, do not randomly rewrite the whole project. Work in controlled phases:

```text
1. Verify latest runtime state.
2. Confirm identity fields flow end-to-end.
3. Confirm Heisenberg is available and budgeted.
4. Confirm long-window evidence is real.
5. Improve scoring/ranking with owner taste.
6. Improve asset rail.
7. Improve Hermes story/research loops.
8. Improve final public QA.
9. Add/extend tests.
10. Run one full cycle and inspect generated output.
```

Do not claim success until:

```text
- tests pass
- latest cycle completes
- public QA passes
- generated home.json/story pages contain required fields
- Heisenberg behavior is verified
- owner-facing report is written
```

---

## 28. The product constitution from the owner’s message

PMN’s real standard is not “the scraper ran.”

PMN’s real standard is:

```text
A serious reader opens PMN and immediately sees meaningful prediction-market intelligence that feels important, grounded, timely, non-generic, and professionally curated.
```

Python gives PMN eyes and memory.

Hermes gives PMN judgment.

The website is only ready when both are working together.

---

## 29. File references

Related planning/standards files already present or relevant:

```text
/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_SCOPE_CHANGE_PLAN_20260613.md
/home/ubuntu/pmn/docs/PMN_NEWSROOM_STANDARDS.md
/home/ubuntu/pmn/docs/PMN_HERMES_SELF_REVIEW_PROTOCOL.md
/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_MEMORY.md
/home/ubuntu/pmn/docs/standards/01_source_fetch_standards.md
/home/ubuntu/pmn/docs/standards/02_normalization_identity_standards.md
/home/ubuntu/pmn/docs/standards/03_storage_history_standards.md
/home/ubuntu/pmn/docs/standards/04_event_thinking_standards.md
/home/ubuntu/pmn/docs/standards/05_movement_detection_standards.md
/home/ubuntu/pmn/docs/standards/06_heisenberg_long_window_standards.md
/home/ubuntu/pmn/docs/standards/07_editorial_scoring_standards.md
/home/ubuntu/pmn/docs/standards/08_engine_candidate_standards.md
/home/ubuntu/pmn/docs/standards/09_lifecycle_memory_standards.md
/home/ubuntu/pmn/docs/standards/10_story_writing_standards.md
/home/ubuntu/pmn/docs/standards/11_research_context_standards.md
/home/ubuntu/pmn/docs/standards/12_frontend_publication_standards.md
/home/ubuntu/pmn/docs/standards/13_api_publication_standards.md
/home/ubuntu/pmn/docs/standards/14_social_layer_standards.md
/home/ubuntu/pmn/docs/standards/15_testing_learning_standards.md
/home/ubuntu/pmn/docs/standards/16_operator_report_standards.md
```

This document is the direct mega-response to the owner’s latest repeated full feedback message and should be used as the master checklist before the next implementation pass.
