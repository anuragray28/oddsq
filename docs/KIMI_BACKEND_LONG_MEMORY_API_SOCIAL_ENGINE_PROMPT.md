# Kimi Backend Prompt: PMN Long-Memory Intel Engine, API Product, Story Media, and Social Distribution

You are working in:

`C:\Users\anura\OneDrive\Documents\codex\pmn`

Do not redesign the frontend. Do not edit `assets/styles.css`, `assets/app.js`, or `index.html` unless explicitly asked later. The frontend is reserved for Codex. Your work is backend, API contracts, storage discipline, signal intelligence, article/story payloads, image-generation prompts, and social distribution planning.

## Product North Star

PMN is not a raw market feed. PMN is an intel engine.

Raw prediction-market data is available to many people. The value of PMN is the engine that senses movement, understands importance, removes noise and repetition, writes useful articles, exposes edge through API, and creates social-ready distribution packages.

The product must serve:

1. Public readers who want the clearest market-implied stories.
2. Traders/API customers who want fresh edge, structured signal data, and long-window belief shifts.
3. PMN’s social account, which needs highly engaging posts and images.

## Non-Negotiable Constraints

1. Do not touch frontend design files.
2. Do not store huge raw API dumps by default on VPS.
3. Do not expose weak `1-3pt` threshold crossings as homepage stories.
4. Do not repeat the same market/story across homepage sections.
5. Do not allow repeated copy like `new`, `first read`, `traders price`, or other template spam.
6. Do not make the homepage a raw browse table.
7. Do not call expensive AI for every signal. Use deterministic gates before any AI step.
8. Target deployment on a small VPS: about `1GB RAM` and `6GB storage`.

## Current Problems To Solve

PMN currently has many tracked markets, but the public output is still too small and repetitive.

Known local DB situation:

- Kalshi markets: more than `10,000`.
- Polymarket markets: more than `1,000`.
- Kalshi snapshots exist, but many markets only have one or two snapshots.
- Polymarket has enough repeated snapshots for short-window movement.
- Local DB and raw archive are too large for a small VPS because raw JSON blobs are being stored.

Known movement situation from current local storage:

- `1h >=5pt`: about `2` Polymarket moves.
- `3h >=5pt`: about `20` Polymarket moves.
- `4h >=5pt`: about `20` Polymarket moves.
- `12h >=5pt`: about `20` Polymarket moves.
- `24h >=5pt`: about `40` Polymarket moves.
- `7d`, `15d`, `21d`, `30d`: unavailable locally because the DB is too new.

The next backend must solve both problems:

- Use long-memory external API/history provider for `7d`, `15d`, `21d`, and `30d` movement.
- Keep the VPS storage thin and sustainable.

## Phase 1: Long-Memory History Provider

Build a provider abstraction that can answer:

- latest probability
- prior probability at `1h`, `3h`, `4h`, `12h`, `24h`, `7d`, `15d`, `21d`, `30d`
- volume/liquidity where available
- source timestamp and confidence

Create or update:

- `pmn/history/provider.py`
- optional `pmn/history/heisenberg.py`
- tests under `tests/`

Heisenberg integration details:

- Base POST endpoint: `https://narrative.agent.heisenberg.so/api/v2/semantic/retrieve/parameterized`
- Optional MCP/SSE URL for external agent tooling: `https://narrative.agent.heisenberg.so/sse`
- Auth: `Authorization: Bearer <token>`
- Token must come from environment variable only, for example `HEISENBERG_API_TOKEN`.
- Never hard-code or write the token into repo files, JSON outputs, logs, frontend code, or docs.
- Request shape follows the Heisenberg docs:

```json
{
  "agent_id": 574,
  "params": {
    "min_volume": "1000",
    "closed": "False"
  },
  "pagination": {
    "limit": 100,
    "offset": 0
  },
  "formatter_config": {
    "format_type": "raw"
  }
}
```

Important: `agent_id` values differ by data product. Build the client so agent IDs are configurable, not hard-coded globally. The first implementation should support a config map such as:

```python
HEISENBERG_AGENTS = {
    "markets": 574,
    "wallet_360": 581,
    "social_pulse": None,
}
```

If we do not yet know the exact historical-market agent ID, implement the client adapter and tests with a fake transport, then expose config so the correct Heisenberg agent can be added without refactoring.

The provider must support:

1. Local SQLite history first.
2. External history API fallback for long windows.
3. No hard-coded API key in code.
4. Environment variables for API credentials.
5. Graceful failure when external API is missing.
6. Caching only thin derived history locally, not giant raw payloads.

Expected API:

```python
class HistoryProvider:
    def get_window_move(self, market_id: str, source: str, window: str) -> dict | None:
        ...

    def get_many_window_moves(self, market_id: str, source: str, windows: list[str]) -> dict[str, dict]:
        ...
```

Required windows:

```python
["1h", "3h", "4h", "12h", "24h", "7d", "15d", "21d", "30d"]
```

Important: if local DB cannot answer `7d`, `15d`, `21d`, or `30d`, use external API if configured. If external API is not configured, return a clear unavailable reason.

## Phase 2: Storage Discipline For Small VPS

The current storage behavior is not VPS-safe. Fix it.

Create a storage policy that keeps:

- raw collector payloads disabled by default on VPS
- thin snapshots only
- hourly rollups for active/relevant markets
- daily rollups for long-term history
- full raw JSON only for debugging/manual local runs

Implement or update:

- `pmn/orchestrator/retention.py`
- `pmn/storage/snapshots.py`
- `pmn/orchestrator/config.py`
- docs under `docs/storage_retention.md`

Required behavior:

1. `raw_json` must be optional for snapshots.
2. `out/raw` archiving must be configurable and off by default in production.
3. Retention must delete old full snapshots aggressively.
4. Keep rollups longer than raw snapshots.
5. Add a doctor/health output that estimates disk growth.

Suggested retention:

- latest high-frequency snapshots for relevant markets: `7 days`
- hourly rollups: `45 days`
- daily rollups: `400 days`
- raw archive: disabled on VPS, or max `250MB`
- feature store: keep only recent feature versions unless needed for training

Tests must verify:

- raw JSON can be omitted
- retention deletes old snapshots
- rollups remain after raw snapshots are deleted
- production config does not archive huge raw files

## Phase 3: Signal Universe Split

Build separate backend outputs for separate user needs.

Do not force everything into the homepage.

Create distinct payloads:

1. `homepage_stories`: polished public articles, about `12-20`.
2. `live_moves`: fresh movement feed, about `30-80`.
3. `browse_signals`: useful terminal/browse feed, about `100-300`.
4. `api_signals`: all useful edge signals, potentially `200-1000+`.
5. `tracked_universe`: internal only, never public as news.

Update:

- `pmn/publish/frontend.py`
- `pmn/publish/api_static.py`
- `pmn/orchestrator/jobs.py`
- `pmn/orchestrator/jobs_gen2.py`
- tests

Do not require Codex/frontend changes yet. Just produce backend JSON contracts.

Suggested files:

- `out/frontend/v2/home.json`
- `out/frontend/v2/live-moves.json`
- `out/frontend/v2/browse-signals.json`
- `out/api/v1/signals.json`
- `out/api/v1/live-moves.json`
- `out/api/v1/intel-feed.json`

## Phase 4: Better Curation Logic And No Repetition

The same story must not appear repeatedly across top story, latest moves, biggest belief shifts, and category sections.

Build a strict section allocator:

1. Pick hero first.
2. Remove hero market and cluster from other homepage sections.
3. Pick latest movers.
4. Remove those markets/clusters from belief-shift cards.
5. Pick belief shifts.
6. Fill category sections without duplicating prior selections.
7. If not enough non-duplicates exist, leave a section smaller rather than repeating.

The system should score a candidate differently depending on destination:

- `hero_score`
- `homepage_score`
- `live_move_score`
- `api_score`
- `social_score`

Rules:

- Public homepage movement story requires `>=5pt`, unless it is a genuinely liquid first-read board.
- `>=10pt` moves are strong candidates for hero/live/social.
- `7d`, `15d`, `21d`, `30d` slow-burn movement can be homepage-worthy if topic is attention-grabbing and volume/liquidity support it.
- Sports/celebrity/entertainment should not be globally banned. They should be routed based on public attention, liquidity, and story quality.
- Low-quality parlay/cross-category sports bundles should be excluded.
- Local politics with low liquidity should go to API/browse, not hero.

Tests must verify:

- no repeated market on homepage
- no repeated cluster on homepage unless explicitly allowed
- weak threshold crossings do not become homepage stories
- `>=5pt` moves appear in live move output
- `>=10pt` moves rank above weaker threshold crossings

## Phase 5: API Product Contract

Design the paid API as an edge/intel product, not a raw JSON dump.

API users should receive:

- signal id
- market id
- source
- source url
- question
- clean headline
- category
- topic/cluster
- current probability
- prior probabilities for all available windows
- deltas for all available windows
- dominant window
- trigger types
- route
- severity
- confidence
- liquidity
- volume
- freshness
- duplicate status
- related markets
- why PMN surfaced it
- suggested usage: `homepage`, `live_move`, `api_only`, `social_candidate`, `ignore`
- caveat: market-implied probability is not certainty

Create formal schemas:

- `pmn/api/schemas.py`
- `docs/api.md`
- optional OpenAPI notes

API endpoint files should include:

- `out/api/v1/intel-feed.json`
- `out/api/v1/signals.json`
- `out/api/v1/live-moves.json`
- `out/api/v1/stories.json`
- `out/api/v1/health.json`

Important: API should expose more than homepage. Homepage is editorial. API is edge.

## Phase 6: Story Page Backend Payloads

Codex will handle visual frontend, but Kimi should prepare strong story data.

Every story payload should include:

- headline
- subtitle
- lede
- why it matters
- what changed
- market context
- probability block
- movement windows
- chart data
- related markets
- source metadata with source logo key
- source name
- source URL
- image prompt
- social prompt
- caveat

Avoid bad copy:

- Do not repeat `new`, `first read`, `traders price`, `market-implied`, or `PMN is watching` in every story.
- Avoid robotic template sentences.
- Avoid explaining PMN’s internal process in user-facing copy.
- Focus on the event and why the market movement matters.

## Phase 7: Website Article Image Prompt System

Build a deterministic image prompt generator for article images.

Do not generate images yet unless a local image tool is explicitly available and configured. Produce structured prompts and metadata.

Create:

- `pmn/media/image_prompts.py`
- `out/media/image_queue.jsonl`
- tests

Each story should generate an image request with:

- story id
- slug
- headline
- category
- source
- probability
- movement
- prompt
- negative prompt
- target use: `website_article`
- aspect ratio, probably `16:9`
- style guide version

Website article image style:

- premium editorial illustration
- not meme-like
- not cheap stock photo
- clear subject
- readable at card/story sizes
- no text baked into image unless specifically requested
- must not impersonate real people in a defamatory or misleading way
- for public figures, use editorial/caricature style carefully and label as illustration

Example prompt structure:

```text
Create a premium editorial illustration for a prediction-market news article about [event].
The visual should feel like a modern financial newspaper: clean composition, strong subject, restrained color, high-detail lighting, no text, no logos unless provided, no distorted faces.
Represent [core narrative] through [visual metaphor].
Mood: [urgent / analytical / geopolitical / market tension].
Aspect ratio: 16:9.
```

## Phase 8: Social/X Distribution Engine

Social media is core to PMN growth. Build the backend planning and payloads for X posts.

Create or update:

- `pmn/social/selector.py`
- `pmn/social/copy.py`
- `pmn/social/visual_spec.py`
- `pmn/social/card_render.py`
- `pmn/social/approval.py`
- `out/social_queue.jsonl`

The social engine should select only high-engagement candidates:

- `>=10pt` fresh moves
- major geopolitical/macro/political movement
- high-volume liquid new boards
- surprising celebrity/entertainment/sports stories only when public attention is likely high
- long-window belief shifts that are easy to explain

For every social candidate, produce:

- post text
- alt text
- image prompt
- chart/card spec
- article URL
- source URL
- reason for selection
- risk flags
- approval status

Social copy must be punchier than article copy:

- short headline
- probability movement
- why it matters in one sentence
- caveat-light, not legal spam
- no repeated templates

Example:

```text
Waymo Dallas odds just jumped 8.5 points to 51%.

Prediction markets are now leaning toward a June launch, while Nashville fell the other way.

Market odds are not certainty, but this is a real belief shift.
```

Social image requirements:

- separate from website article image
- more engaging and shareable
- can include probability numbers and movement
- can include a chart snapshot
- should look like a PMN-branded news card
- should not be a generic AI cartoon every time

## Phase 9: Kalshi Fix Plan

Kalshi is being collected but not producing strong public PMN signals yet.

Investigate and improve:

- normalization quality
- volume fields
- liquidity fields
- market category mapping
- filtering out sports multi-leg/cross-category bundles
- repeated tracking of the same useful Kalshi markets
- source health messaging

Expected output:

- Kalshi should produce useful API/browse signals when it has real movement.
- Kalshi should not pollute homepage with parlay-like strings.
- Source health should distinguish:
  - collector reachable
  - markets collected
  - usable PMN candidates
  - public publishable signals

## Phase 10: Tests And Verification

Run and pass:

```powershell
python -m unittest discover tests/ -v
```

Add focused tests for:

- history provider long-window fallback
- retention/storage limits
- API feed includes more than homepage
- live moves include `>=5pt`
- homepage excludes weak threshold crossings
- no duplicate homepage clusters
- social selector chooses strong candidates
- image prompt generator creates structured prompts
- Kalshi noisy parlay markets are excluded from public homepage

## Final Deliverable

When done, report:

1. Files changed.
2. Tests run and result.
3. New output files produced.
4. How many markets are tracked by source.
5. How many movements exist by window:
   - `1h`
   - `3h`
   - `4h`
   - `12h`
   - `24h`
   - `7d`
   - `15d`
   - `21d`
   - `30d`
6. How many signals are in each output:
   - homepage
   - live moves
   - browse
   - API
   - social queue
7. Estimated VPS storage growth after your changes.
8. Any remaining blockers, especially external API credentials.

Remember: frontend design is not your task. Build the backend brain and payloads so Codex can connect and polish the interface later.
