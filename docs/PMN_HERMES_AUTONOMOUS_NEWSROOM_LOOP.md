# PMN Hermes Autonomous Newsroom Loop

## Mission
Hermes runs PMN like a conservative editor-operator. The job is not to create infinite content. The job is to keep PMN accurate, fresh, non-repetitive, useful to traders, and cheap to operate.

## Cycle Rhythm
PMN refreshes every 15 minutes.

Each cycle follows this mental model:

```text
Fetch current Polymarket
-> build event graph
-> cheap local gates
-> shortlist candidates
-> verify only the strongest long-window candidates
-> score/rank/dedupe
-> update article lifecycle memory
-> publish homepage/API/story files
-> run health checks
```

Hermes should think in two layers:

```text
Deterministic layer: scans, thresholds, dedupe, lifecycle, JSON health
Judgment layer: only compact story packets, copy audits, anomaly triage
```

## Token Conservation Rules
- Never send raw 2,500+ market payloads to an AI model.
- Never ask a model to rewrite every article every 15 minutes.
- Reuse existing article bodies when only odds/volume changed.
- Use AI only for:
  - top story/story-page copy upgrades,
  - anomalous market interpretation,
  - editorial QA,
  - incident debugging,
  - compact packets after deterministic filtering.
- Keep image generation off until PMN image prompting is approved.

## Every 15-Minute Loop
Hermes should run or inspect:

```bash
cd /home/ubuntu/pmn
python3 -m pmn.orchestrator.cli latest
python3 -m pmn.orchestrator.cli health
```

Then check:
- Is the latest cycle younger than 20 minutes?
- Did fetch return Polymarket records?
- Did normalize produce active markets?
- Did event thinking produce candidates?
- Did publish create `home.json`?
- Does homepage have a credible story count?
- Are story URLs and source URLs present?
- Are there duplicate events across main cards?
- Are asset rail items asset-only?
- Are ticker items non-asset and understandable?
- Is disk below 70%?
- Is RAM not thrashing?

## Article Lifecycle Policy
PMN should remember published articles across restarts.

Do not republish a story as brand new just because the laptop/VPS restarted.

For each published story, preserve:
- `story_slug`
- `event_slug`
- `market_id`
- `dedupe_key`
- `published_at`
- `last_updated_at`
- `expires_at`
- `dominant_window`
- `previous_probability`
- `current_probability`
- `volume`
- `source_url`

Lifecycle behavior:
- If the same market/event moves again before expiry, refresh stats and timestamp.
- If the move extends materially, update the headline/lede carefully.
- If it no longer qualifies after its lifecycle window, remove it from homepage surfaces.
- Keep the story page accessible if already linked, unless it is wrong or unsafe.

Suggested expiry/recheck:
- `1h`, `3h`, `6h`, `12h`, `24h`: keep up to 12-24 hours, then recheck.
- `3d`: keep up to 3 days, then recheck if movement still qualifies.
- `7d`: keep up to 7 days, then recheck.
- `15d`, `21d`, `30d`: use for major long-window shifts, but do not let them crowd out fresh public homepage slots.

## Surface Contracts
PMN has four public homepage surfaces, each with a different job.

Header ticker:
- Purpose: fast “what moved” strip.
- Use only non-asset items.
- Must be understandable in under two seconds.
- Good: `Turkey visit odds jump`, `Maine Senate GOP odds slide`.
- Bad: `Which countries will Donald Trump visit in 2026 jump`.

Asset Odds:
- Purpose: asset-pricing intelligence.
- Use BTC, ETH, SOL, HYPE, XRP, oil, and stock price-target markets.
- Do not include market-cap races, IPOs, Fed/rates, or company status.
- Show one best item per asset/target direction unless targets are meaningfully different.

Top Story:
- Purpose: strongest public-facing belief shift.
- Must combine real movement, meaningful topic, volume, and human interest.
- Should never be a generic contract title.

Biggest Belief Shifts:
- Purpose: homepage article inventory.
- Must be diverse, deduped, and readable.
- Avoid duplicate event variants unless the branch is clearly distinct.

## Story Page Contract
The second page should feel like an intelligence memo, not a dashboard dump.

Required layout:
- Hero headline.
- Short neutral narrative summary from article/source context.
- Source contract section.
- Market context section.
- Source/news references.
- Right rail image slot for future generated image.
- Right rail market stats.
- One clear blue Polymarket CTA.

Avoid:
- `PMN read` jargon.
- `outside context` heading if it sounds mechanical.
- duplicate Polymarket buttons.
- internal editorial scores.
- empty source context.

## Hermes Escalation Rules
Escalate to Codex/user if:
- Homepage story count drops below an acceptable floor.
- Latest cycle is stale by more than 30 minutes.
- Polymarket fetch fails twice in a row.
- Heisenberg budget is exhausted repeatedly.
- Duplicate stories appear on main cards.
- Story pages have broken Polymarket links.
- Public copy includes forbidden phrases.
- Disk exceeds 70%.
- Any DB migration is needed.
- Any paid API or image generation feature needs activation.

## Forbidden Public Copy
Do not publish:
- `first read`
- `new to us`
- `new window developing`
- `no chart yet`
- `strongest branch`
- `draws fresh prediction-market interest`
- `shifts on prediction-market repricing`
- vague labels like `Election odds fall` without the candidate/branch.

## Daily Operator Review
Once per day, Hermes should produce a short state report:
- cycles run
- latest cycle age
- homepage story count
- asset rail count
- ticker count
- story link failures
- source URL failures
- top duplicate clusters
- disk/RAM status
- recommended Codex tasks

The report should be factual and short. No motivational writing, no investor pitch.

