# PMN Runtime Flow + Hermes Future Agent Loops

> CURRENT STATE OVERRIDE - 2026-07-22
>
> The historical notes below describe earlier PMN behavior and must not be used
> as the current production configuration. The live product is OddsQ at
> `https://oddsq.com`. The current release is
> `/home/ubuntu/pmn/out/releases/20260722T023141Z`, served through the atomic
> `/home/ubuntu/pmn/out/current` pointer.
>
> The active windows are `1h`, `6h`, `24h`, `7d`, and `30d`. The production
> cycle uses official Polymarket data only, including official CLOB history for
> the 6h baseline. Heisenberg is retired from the runtime path. The cycle is
> started by `pmn-cycle.timer` every hour and runs
> `/usr/bin/python3 /home/ubuntu/pmn/scripts/production_cycle.py` as `ubuntu`.
> `oddsq-telegram-dispatch.timer` delivers approved Telegram posts every five
> minutes. X and LinkedIn are disabled. The local story-page/intelligence-memo
> surface is removed. Do not restore 15-minute timing, 8h labels, story pages,
> Heisenberg, or social X/LinkedIn without explicit owner approval.

## One-Line Summary
PMN currently runs as a low-cost deterministic VPS newsroom: a `systemd` timer refreshes Polymarket data every 15 minutes, Python decides what qualifies as news, static JSON/story files are published, and the website serves those files. Hermes is installed, but it is not yet the active operator of this loop.

## Related Hermes Documents
- `PMN_HERMES_MASTER_EDITORIAL_OPERATOR_PROMPT.md`: the main Hermes editorial brain prompt for writing, research, curation, image planning, feedback memory, and self-improvement.
- `PMN_HERMES_AUTONOMOUS_NEWSROOM_LOOP.md`: the conservative autonomous monitor loop for health checks, lifecycle checks, and escalation.
- `PMN_VPS_HERMES_DEPLOYMENT_RUNBOOK.md`: the VPS deployment and systemd operator runbook.

## Current Production State

### What Is Running Now
Current VPS:

```text
13.206.207.94
```

Public website:

```text
http://13.206.207.94/
```

Active services:

```text
pmn-web.service
pmn-cycle.timer
```

Current behavior:

```text
pmn-web.service
-> serves /home/ubuntu/pmn as static website on port 80

pmn-cycle.timer
-> triggers pmn-cycle.service every 15 minutes
-> runs python3 -m pmn.orchestrator.cli run-once
```

Important: this current refresh loop does not spend Codex/Hermes tokens.

## Current Cycle Flow

```text
Every 15 minutes
    |
    v
systemd timer starts pmn-cycle.service
    |
    v
python3 -m pmn.orchestrator.cli run-once
    |
    v
Fetch Polymarket current markets/events
    |
    v
Normalize markets into PMN SQLite tables
    |
    v
Build event-first packets
    |
    v
Detect probability moves
    |
    v
Try long-window history layer
    |
    v
Score, rank, dedupe, allocate surfaces
    |
    v
Apply lifecycle memory
    |
    v
Publish homepage JSON, API JSON, and story pages
    |
    v
Save latest cycle state
    |
    v
Website updates automatically
```

## Current Components

### 1. Web Server
File/service:

```text
/etc/systemd/system/pmn-web.service
```

Purpose:

```text
Serve the static PMN site from /home/ubuntu/pmn on port 80.
```

This is intentionally simple for launch. No Next.js, no Node server, no database-backed web request path. The user sees generated files.

### 2. Refresh Timer
File/service:

```text
/etc/systemd/system/pmn-cycle.timer
/etc/systemd/system/pmn-cycle.service
```

Purpose:

```text
Run one backend refresh every 15 minutes.
```

This is better than a forever Python process for the current VPS because each cycle starts fresh, releases memory, and is easy to inspect.

### 3. Runtime Database
Current DB:

```text
/home/ubuntu/pmn/pmn-live.db
```

Purpose:

```text
Small runtime memory:
- market snapshots
- signals
- story lifecycle
- event cache
- model/prediction logs
- API usage tables
```

Not intended:

```text
Do not use the VPS as a full Polymarket warehouse.
Do not keep huge raw JSON archives on the VPS.
Do not deploy the old 1GB+ pmn.db unless explicitly needed.
```

### 4. Current Config
VPS config:

```text
/home/ubuntu/pmn/pmn.local.json
```

Current launch mode:

```json
{
  "sources": ["polymarket"],
  "cycle_interval_seconds": 900,
  "store_raw_json": false,
  "archive_raw": false,
  "publish_frontend": true,
  "publish_api": true,
  "publish_social": false,
  "event_thinking_enabled": true,
  "heisenberg_event_budget": 50,
  "extract_features": false
}
```

Meaning:

```text
Polymarket-only launch.
15-minute refresh.
No raw archive storage.
No social posting yet.
No image generation yet.
No expensive feature extraction by default.
```

## Current Backend Brain

### Stage 1: Fetch
PMN fetches current Polymarket records.

Input:

```text
Polymarket public market/event data
```

Output:

```text
Raw in-memory payload for this cycle
```

Storage:

```text
Raw payload is not permanently archived on VPS.
```

### Stage 2: Normalize
Raw markets are normalized into consistent PMN market rows and snapshots.

Output:

```text
markets
market_snapshots
source_health
```

### Stage 3: Event Thinking
PMN treats an event as the story container and markets as branches.

Example:

```text
Event: Georgia Governor Republican Primary Winner
Branches:
- Burt Jones
- Rick Jackson
- Other candidates
```

This avoids writing disconnected articles from raw market contracts.

### Stage 4: Movement Detection
PMN detects market movement over windows:

```text
1h
3h
4h
12h
24h
3d
7d
10d
15d
21d
30d
```

The public website should prefer real movement, not “new to us” readings.

### Stage 5: Long-Window History
Long-window moves should eventually use Heisenberg.

Current state:

```text
Heisenberg is wired in code.
Heisenberg is not active on VPS yet.
Current cycles report heisenberg_available: false.
```

Important:

```text
Do not call Heisenberg for every market.
Use deterministic filtering first.
Only verify top candidates.
Budget: max 50 calls per 15-minute cycle.
```

### Stage 6: Curation
PMN scores candidates by:

```text
movement size
volume
liquidity
topic importance
freshness
brand fit
dedupe pressure
surface fit
```

Current fix:

```text
Learned fallback ranker is capped/cheap.
It no longer tries expensive feature extraction over thousands of rows.
```

### Stage 7: Allocation
PMN routes signals into surfaces:

```text
lead story
header ticker
biggest belief shifts
asset odds
finance section
API feed
story pages
```

### Stage 8: Lifecycle
PMN should not forget everything after restart.

Story lifecycle tracks:

```text
published_at
last_refreshed_at
last_requalified_at
expires_at
next_review_at
lifecycle_status
lifecycle_action
```

Goal:

```text
If a story still belongs on the site, keep it.
If numbers changed, refresh stats.
If the story materially changed, rewrite/reframe.
If it expired and no longer qualifies, remove it from homepage.
```

### Stage 9: Publish
Generated files:

```text
/home/ubuntu/pmn/data.json
/home/ubuntu/pmn/out/frontend/v2/home.json
/home/ubuntu/pmn/out/api/v1/signals.json
/home/ubuntu/pmn/out/api/v1/stories.json
/home/ubuntu/pmn/out/api/v1/live-moves.json
/home/ubuntu/pmn/stories/*.html
```

The website reads these static files.

### Stage 10: Latest Cycle State
PMN saves:

```text
/home/ubuntu/pmn/out/jobs/latest_cycle.json
```

Hermes should use this as the first health artifact.

## Current Token Usage

### Tokens Used Every 15 Minutes
Current answer:

```text
None from Codex/Hermes.
```

The current cycle is Python-only.

### Tokens Not Yet Active
These are off:

```text
Hermes autonomous editing
Codex agent calls
image generation
social media generation
AI article research
AI story rewriting per cycle
```

## Hermes Future Role

Hermes should not replace the deterministic backend. Hermes should sit above it as an operator/editor.

Future architecture:

```text
systemd refresh loop
    |
    v
PMN deterministic backend
    |
    v
generated state + health files
    |
    v
Hermes monitor loop
    |
    v
only if needed:
    - ask Codex
    - create investigation note
    - run safe repair command
    - request user approval
```

## Hermes Loop 1: Health Monitor

### Purpose
Keep the system alive.

### Frequency
Every 15 minutes, after PMN cycle finishes.

### Inputs

```text
/home/ubuntu/pmn/out/jobs/latest_cycle.json
systemctl status pmn-web.service
systemctl status pmn-cycle.timer
http://127.0.0.1/
/home/ubuntu/pmn/out/frontend/v2/home.json
df -h /
free -h
```

### Checks

```text
Is latest cycle younger than 20 minutes?
Did fetch return Polymarket records?
Did normalize produce markets?
Did publish_frontend succeed?
Does home.json exist?
Does homepage have a lead story?
Does homepage have enough cards?
Is web service active?
Is timer active?
Is disk below 70%?
Is RAM not exhausted?
```

### Safe Actions
Hermes may do:

```text
restart pmn-web.service if web server is down
run one PMN cycle if timer missed one cycle
write an incident note
summarize the problem for Codex
```

### Must Escalate
Hermes must not silently:

```text
delete DBs
change scoring logic
change lifecycle rules
turn on paid APIs
turn on image generation
turn on social posting
edit core frontend design
```

### Hermes Prompt

```text
You are Hermes operating PMN.

Run the PMN health monitor loop.

Check:
- latest cycle age
- pmn-web.service
- pmn-cycle.timer
- generated homepage JSON
- story count
- disk and memory

Do not modify code.
Do not call paid AI APIs.
Do not delete files.

If everything is healthy, write a short status note.
If something is broken, classify severity:
- P0 site down
- P1 cycle stale or homepage empty
- P2 degraded source/story quality
- P3 cleanup/polish

Only perform safe service restarts.
Escalate code/data/scoring problems to Codex with exact evidence.
```

## Hermes Loop 2: Editorial QA Monitor

### Purpose
Catch bad public copy before it hurts trust.

### Frequency
Every 1 hour, or after every 4 PMN cycles.

### Inputs

```text
out/frontend/v2/home.json
stories/*.html
out/api/v1/signals.json
```

### Checks
Forbidden copy:

```text
first read
new to us
new window developing
no chart yet
strongest branch
draws fresh prediction-market interest
shifts on prediction-market repricing
Election odds fall
Which countries...
Who will...
```

Quality checks:

```text
Ticker labels understandable in under 2 seconds.
Asset rail contains only asset price contracts.
Main cards do not duplicate the same event.
Story pages have one working Polymarket CTA.
Headlines include the actual branch/person/asset.
No internal scores shown to public users.
```

### Safe Actions
Hermes may do:

```text
write QA report
flag bad story slugs
suggest exact copy fixes
ask Codex to patch label builder
```

### Must Escalate
Hermes must escalate before:

```text
changing copy-generation code
rewriting story logic
editing frontend layout
```

### Hermes Prompt

```text
You are Hermes doing PMN Editorial QA.

Inspect the current public payload and story pages.
Find only user-facing copy problems.

Report:
- bad label
- where it appears
- why it fails
- suggested replacement
- likely backend field responsible

Do not edit files.
Do not rewrite the whole product.
Focus on high-impact trust/readability issues.
```

## Hermes Loop 3: Source + Heisenberg Budget Monitor

### Purpose
Use Heisenberg intelligently without exhausting API limits.

### Frequency
Every 15 minutes for counters, daily for review.

### Inputs

```text
latest_cycle.json
event_thinking.heisenberg_candidates
detect_heisenberg_long.markets_checked
detect_heisenberg_long.heisenberg_available
detect_heisenberg_long.signals
```

### Checks

```text
Is Heisenberg available?
How many candidates were shortlisted?
How many calls were used?
Did long-window detection produce signals?
Was budget exceeded?
Are we querying too many weak markets?
```

### Future Rule
Heisenberg should be called only after this gate:

```text
Polymarket current scan
-> event packet
-> volume/activity gate
-> topic importance gate
-> movement suspicion
-> dedupe check
-> Heisenberg verification
```

### Hermes Prompt

```text
You are Hermes monitoring PMN's Heisenberg usage.

Read latest_cycle.json.
Check whether Heisenberg is available and whether long-window verification is producing value.

Do not increase budget.
Do not add tokens.
Do not change credentials.

If unavailable, report only.
If available but wasteful, suggest tighter gates.
If available and useful, summarize long-window story value.
```

## Hermes Loop 4: Story Lifecycle Monitor

### Purpose
Make sure PMN behaves like a living newsroom, not a random refresh generator.

### Frequency
Every 1 hour.

### Inputs

```text
stories table
home.json
latest_cycle.json
story lifecycle fields
```

### Checks

```text
Are still-valid stories carried forward?
Are expired stories removed from homepage?
Are materially changed stories updated?
Are stale stories still appearing?
Are duplicate branches crowding the page?
```

### Story Lifecycle Logic

```text
If same story still qualifies:
    refresh numbers

If same story materially extends/reverses:
    update headline/lede

If story is inside TTL but not requalified:
    carry forward cautiously

If story is past TTL and does not requalify:
    archive from homepage

If a new stronger event appears:
    publish new story
```

### Hermes Prompt

```text
You are Hermes reviewing PMN story lifecycle.

Inspect current stories and latest homepage payload.
Answer:
- Which stories were carried forward?
- Which were refreshed?
- Which were newly published?
- Which were archived?
- Are any stale stories still public?
- Are any repeated events crowding the homepage?

Do not edit code.
Escalate lifecycle rule bugs to Codex with exact story IDs and timestamps.
```

## Hermes Loop 5: API Product Monitor

### Purpose
Make sure the API feed is valuable for future paying users.

### Frequency
Daily.

### Inputs

```text
out/api/v1/signals.json
out/api/v1/intel-feed.json
out/api/v1/live-moves.json
out/api/v1/stories.json
```

### Checks

```text
Does API include more than homepage?
Are fields consistent?
Are source URLs present?
Are market IDs stable?
Are probabilities valid 0-100?
Are windows clear?
Are routes clear?
Are duplicate events explainable?
```

### Hermes Prompt

```text
You are Hermes reviewing PMN API product quality.

Inspect API JSON files.
Think like a trader/developer paying for edge.

Report:
- missing fields
- confusing fields
- duplicate or stale signals
- strongest API-only signals
- schema improvements

Do not break backward compatibility.
Do not edit code unless explicitly assigned.
```

## Hermes Loop 6: Image + Social Future Loop

Current state:

```text
OFF.
```

Future purpose:

```text
Pick only the best social-worthy PMN stories.
Create image prompt packet.
Generate image.
Write X post.
Queue for approval or posting.
```

Future flow:

```text
top PMN stories
-> social-worthiness score
-> image prompt packet
-> generated image
-> X copy
-> approval queue
-> post
-> feedback capture
```

Important:

```text
Do not turn this on until image prompting is approved.
Do not auto-post until user explicitly approves.
```

### Hermes Prompt

```text
You are Hermes preparing PMN social candidates.

Image generation and posting are OFF.

Select up to 3 stories that would make strong social posts.
For each, produce:
- social headline
- why it is social-worthy
- image concept
- risk/caveat
- proposed X post under 240 characters

Do not generate images.
Do not post.
Do not call paid APIs.
```

## Complete Future Self-Prompting Loop

This is the future “agent brain” loop once Hermes is connected properly.

```text
1. Observe
   Read latest cycle, homepage JSON, API JSON, service state.

2. Diagnose
   Decide whether PMN is healthy, degraded, or broken.

3. Classify
   Health issue, source issue, copy issue, lifecycle issue, API issue, frontend issue, cost issue.

4. Decide
   Can Hermes safely act, or should it escalate?

5. Act
   Safe actions only:
   - restart service
   - rerun cycle
   - write report
   - create compact prompt for Codex

6. Verify
   Recheck the exact output affected.

7. Record
   Write a short note with timestamp, action, result, and next step.

8. Learn
   Feed recurring issues into future development tasks.
```

## Agent Prompt Template For Codex Fixes

When Hermes needs Codex, it should create prompts like this:

```text
Codex task: Fix PMN issue found by Hermes.

Context:
- VPS path: /home/ubuntu/pmn
- Public site: http://13.206.207.94/
- Latest cycle file: /home/ubuntu/pmn/out/jobs/latest_cycle.json
- Issue type: [health/copy/lifecycle/API/frontend/source]

Evidence:
- exact file
- exact JSON field or story slug
- observed output
- expected output

Constraints:
- Do not turn on paid APIs.
- Do not enable image generation.
- Do not enable social posting.
- Do not delete runtime DB.
- Keep Polymarket-only launch mode.
- Keep 15-minute timer.

Task:
1. Inspect relevant code.
2. Make the smallest correct fix.
3. Run targeted tests.
4. Run full test suite if backend behavior changed.
5. Run one PMN cycle if needed.
6. Verify public output.
7. Summarize changes and risks.
```

## Agent Prompt Template For Kimi/Labor Coding

Use this only for large mechanical backend tasks.

```text
Kimi task: Implement a bounded PMN backend improvement.

You are not allowed to redesign frontend visuals.
You are not allowed to change public product strategy.
You are not allowed to enable paid APIs or social posting.

Work scope:
[specific files/modules]

Goal:
[specific behavior]

Acceptance tests:
[list tests]

Rules:
- Keep Polymarket-only launch mode.
- Keep VPS low-resource mode.
- Keep raw archive disabled.
- No first-read/new-to-us public copy.
- No duplicate homepage stories.
- Do not break existing JSON contracts.

Deliver:
- files changed
- tests run
- before/after behavior
- risks
```

## What Hermes Should Never Do Alone

```text
Do not change secrets.
Do not commit real tokens into files.
Do not delete pmn-live.db.
Do not enable X posting.
Do not enable image generation.
Do not rewrite the frontend design.
Do not increase Heisenberg budget.
Do not query Heisenberg for the whole market universe.
Do not switch Kalshi back on for launch.
Do not modify lifecycle rules without Codex review.
```

## What Hermes Can Do Alone

```text
Check services.
Restart web service.
Run one PMN cycle.
Inspect latest cycle.
Inspect generated JSON.
Inspect story pages.
Check disk/RAM.
Write reports.
Prepare Codex prompts.
Prepare social candidates without posting.
Prepare image concepts without generating.
```

## Daily PMN Operator Report Format

Hermes should write:

```text
# PMN Daily Operator Report - YYYY-MM-DD

## Runtime
- Web service:
- Cycle timer:
- Latest cycle age:
- Last cycle duration:
- Disk:
- RAM:

## Data
- Polymarket records fetched:
- Normalized markets:
- Event packets:
- Movement signals:
- Heisenberg available:
- Heisenberg checks:

## Public Site
- Lead story:
- Signals:
- Breaking:
- Trending:
- Asset predictions:
- Story pages:

## Problems
- P0:
- P1:
- P2:
- P3:

## Recommended Codex Tasks
1.
2.
3.
```

## Current Next Steps

### Immediate
```text
1. Keep PMN running on VPS with systemd.
2. Do not connect Hermes to token-spending loops yet.
3. Configure Heisenberg token only when ready.
4. Add a Hermes health monitor that reads PMN state but does not edit code.
```

### Near Future
```text
1. Build story-page quality improvements.
2. Improve external article context.
3. Improve public API schema and docs.
4. Add safer story lifecycle reporting.
5. Add social/image queue while keeping posting off.
```

### Later
```text
1. Connect Hermes to Codex token account.
2. Give Hermes the health/editorial/API prompts above.
3. Let Hermes generate compact Codex tasks only when needed.
4. Turn on image generation only after prompt style is finalized.
5. Turn on social posting only after approval workflow is built.
```
