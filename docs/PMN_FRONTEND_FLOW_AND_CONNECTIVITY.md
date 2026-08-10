# PMN Frontend Flow and Connectivity

Last updated: 2026-07-04T03:08Z
Owner intent: this is a living frontend memory file. Update it whenever PMN public surfaces, homepage sections, story pages, static payload shapes, render logic, link behavior, CSS layout, or browser QA expectations change. Do not rely on Hermes context-window memory for this architecture.

## 0. What this doc preserves

PMN frontend is now a static newsroom reader over backend-produced evidence and editorial artifacts. It should not decide market truth; it should render the exact market-intel rows the backend has already selected, checked, filtered, and written.

The current public product is centered on:

- top story / lead card,
- Asset Odds rail,
- Biggest Belief Shifts official-window board,
- market ticker,
- static second-page story memos,
- static API mirrors.

The key connectivity rule: `out/frontend/v2/home.json` is the canonical homepage contract. `assets/app.js` renders that contract. `stories/*.html` renders page-2 memos. `out/api/v1/*.json` exposes matching static API surfaces.

### 2026-07-01 frontend state after production 1h/8h coverage fix

After the backend stale-precomputed fix and a verified no-Hermes/no-image full cycle, the frontend is confirmed to read the refreshed official-window state from `out/frontend/v2/home.json` rather than stale precomputed coverage.

Verified artifact/render facts from `/home/ubuntu/pmn/out/jobs/fix_1h8h_cycle_20260701_060459.log` and browser QA:
- Homepage lead: `Supreme Court vacancy in 2026 odds jump from 36% to 47% over 1h`.
- `out/frontend/v2/home.json` surface counts: breaking 3, trending 0, assetPredictions 10, signals 4.
- `windowSections`: `1h=4`, `8h=0`, `24h=0`, `7d=0`, `30d=0`.
- API counts: `live-moves.json=4`, `signals.json=4`, `intel-feed.json=860`, `stories.json=16`.
- Homepage story URLs checked from JSON: 4 unique, missing local story files: 0.
- Browser render verified at `http://127.0.0.1/`: top story, ticker, Asset Odds, and Biggest Belief Shifts 1h column render.
- Browser render verified at `http://127.0.0.1/stories/supreme-court-vacancy-in-2026.html`: page has h1, News Brief, Source Contract, Market Context, and Open on Polymarket CTA.
- Browser console after clearing prior external Polymarket noise: no PMN JS errors.

Frontend/product caveat:
- Backend coverage is now 100% across official windows for the verified cycle, but frontend-visible window inventory is narrow: only the 1h column has visible rows. The next frontend/public-allocation task is to surface/diversify qualified 8h/24h/7d/30d candidates when they exist, without lowering owner movement/activity floors.
- Story pages render and pass QA, but deterministic fallback copy can still feel generic; this is a premium editorial polish issue rather than a link/connectivity failure.

### 2026-07-01 frontend contract guardrail for safe layout changes

Phase-1 VPS/frontend hardening added a static contract validator so future `index.html` / `assets/app.js` / payload layout changes cannot silently break the data flow.

New guardrail files and commands:
- `pmn/publish/frontend_contract.py` — validates the frontend v2 payload, static API root keys, critical DOM mount IDs, asset references, official windows, story-file existence, and `assets/app.js` fetch/window expectations.
- `tests/test_frontend_contract_guardrails.py` — regression tests proving missing critical mount IDs fail, complete static trees pass, and public QA merges frontend-contract risks.
- `python3 -m pmn.orchestrator.cli frontend-contract` — quick no-cycle contract check for frontend edits.
- `python3 -m pmn.orchestrator.cli public-qa` — now includes a `frontend_contract` block and will fail publish-safety if production frontend/API/static contract risks exist.

Critical static shell IDs currently protected:
- `#marketTape`
- `#leadStory`
- `#breakingRail`
- `#breakingGrid`

Optional but watched controls:
- `#marketSearch`
- `#searchResults`
- `#themeToggle`

Production contract verification at 2026-07-01T15:02Z:
- `frontend-contract`: pass, `safe_for_frontend_change=true`, risks 0.
- API rows seen by contract: `live-moves=7`, `signals=7`, `intel-feed=866`, `stories=15`.
- Story files checked from homepage/story URLs: 5.
- Static DOM IDs parsed: 12.
- Fresh public QA after wiring the contract: pass, `safe_to_publish=yes`, score 9.0, frontend-contract risks 0.

Frontend edit rule going forward:
- If you change layout/IDs, either keep those protected IDs or deliberately update `frontend_contract.py`, `assets/app.js`, and tests in the same commit. Do not rename/remove a mount point and rely on visual inspection alone.


### 2026-07-03 owner refined screenshot-preserving homepage rule

The later owner correction supersedes the earlier six-cube sports detail while preserving the same page architecture and product identity:

- Header/site favicon still use the dark-integrated uploaded PMN/PMI logo: `assets/logos/pmn-cosmic-logo-dark-20260703.png`.
- First row remains Top Story | Live Sports | Asset Odds, but it is tightened from the prior 220px pass to roughly 184px desktop height so the 1H / 8H / 24H / 7D / 30D board starts higher and has more usable vertical space.
- Top Story is text-first, no thumbnail image, with `TOP STORY`, category pill, the underlying market question as the headline, a supporting movement sentence, current/change/before/volume/last-updated stats, and an icon-only official Polymarket button.
- Live Sports now renders **three** compact vertically stacked match modules, not six square cubes. Each module shows league/time, Team A vs Team B, both team odds, optional Draw odds, and a team-colored split probability bar. Do not use team/club logos or crowded table layouts.
- Asset Odds stays on the right with about four visible rows, right-aligned price range/date copy, local asset/logo identity, and a small sparkline whose green/up or red/down direction reflects whether pricing momentum is moving toward the upper or lower expected range. The rail is scrollable for 20+ assets; do not duplicate rows for animation.
- Official-window cards (1h, 8h, 24h, 7d, 30d) must visibly reserve three readable story slots per column. Sparse windows use truthful placeholder rows rather than fake markets, and real rows include category/window tags, headline, YES/NO odds, volume/time metadata, and a subtle Polymarket source icon.
- Category filters are low-height rounded pills: All Markets, Politics, Crypto, Macroeconomics, Tech, Sports, Business, Entertainment, Reset.
- Visual browser QA remains mandatory after changes; public QA can pass while spacing/clipping still looks bad.

Readability correction added after the screenshot-preserving pass:
- Do not optimize the dashboard for a no-scroll screenshot at the cost of unreadable text. A small amount of vertical scrolling is acceptable and preferred.
- Global body text target is 15px / 1.4. Important text should not be below about 12px.
- Live Sports rows keep exactly three matches, but rows must be large enough that league/time, teams, percentages, Draw copy, and probability bars are all visible without clipping.
- Asset Odds should show four complete visible rows; range/date text is enlarged and sparklines use a thicker stroke.
- Official-window cards are deliberate article cards: ~126px rows, 14px / 1.4 headlines clamped to three lines with `min-height:58px`, brighter placeholder/secondary text, 12px metadata, and larger 27px probability values.
- Footer margin should be minimal; do not preserve black bottom gap as a design requirement.

Production-polish correction added after owner nitpick:
- Polymarket source/action buttons must be dark ghost buttons, not blue blocks. Use `assets/logos/polymarket-icon-white.png` inside a subdued black/gold outline button for lead and story cards.
- Live Sports should feel like a premium HUD module: no repeated `Sports Market`; use meaningful competition labels (`FIFA World Cup` etc.), three centered outcome lanes (Team A / Draw / Team B), draw in white, team-color accents muted, and a three-segment probability bar.
- Gold should be reserved for section identity, active states, and premium highlights; use neutral/dark borders for lower-priority panel structure.
- Header readability improved: larger brand text/nav, stronger search affordance, larger social icon hit targets.
- Responsive rules now matter: keep five columns only for wide screens; at 1024–1279 use three article columns, at 768–1023 use two columns with Top Story full-width above sports/assets, and below 768 use a one-column stack with horizontally scrollable filters.
- Browser visual QA must check both clipping and semantic labels: the sports text should show actual competition labels and PM icon src should be `polymarket-icon-white.png`.

Final production-readiness refinement added at 2026-07-03T15:48Z:
- Page flow must be natural document flow: `body` scrolls vertically, `main` remains `overflow:visible`, and columns/footer are not clipped by viewport-height wrappers. Browser QA target: third story row -> column footer -> site footer -> about 20px bottom padding.
- Top Story remains image-free but uses a premium dark gradient, tag/headline/support/metrics hierarchy, and a larger lower-right icon-only Polymarket ghost button. Do not reintroduce a thumbnail or a text CTA.
- Time-window rows now use `story-entry`/`story-headline` structure: exactly three direct `.market-card` children per column, each with a bottom-right 36px Polymarket source icon and enough reserved bottom padding for YES/NO, volume, and age metadata.
- Asset Odds row icons are transparent `asset-icon` images/text, not nested circular badges. The asset list is the only internal scroller, exactly 176px tall with 44px rows so four complete rows show and the fifth is hidden below the scroll boundary.
- Asset Odds sparklines remain semantically directional via `assetTrendDirection`: green/up means pricing toward upper range, red/down means pricing toward lower range, flat/white means limited directional movement.
- Live Sports remains exactly three stacked matches, with visible first/last borders, muted team colors, white draw, and one three-segment probability bar per match.
- Acceptance evidence from local browser QA at 1280px: sports=3, visible asset rows=4, each official window column has exactly 3 direct story cards, every column footer follows the third card, `body overflow-y=auto`, `main overflow=visible`, footer bottom gap=20px, console errors=0.

### 2026-07-04 perfect dashboard mockup pass

Owner provided a detailed “PMN Dashboard Perfect Redesign” prompt against the latest generated mockup. This was a frontend presentation pass only; backend data flow, source URLs, story pages, and `out/frontend/v2/home.json` loading remain intact.

Frontend contract additions now supported by `assets/app.js`:
- `sportsMatches` maps to the existing internal sports renderer alongside legacy `sportsEvents`.
- `assetOdds` maps to the existing internal Asset Odds rail alongside legacy `assetPredictions`.
- Sports rows accept `competition`, `kickoffLabel`, `matchLabel`, `teamA`, `teamB`, `teamAProbability`, `teamBProbability`, and `sourceUrl`. If legacy candidates include Draw, the public Live Sports module ignores Draw and renders a two-team conditional view only.
- Asset rows accept `symbol`, `assetName`, `rangeLabel`, `dateLabel`, `confidence`, `direction`, and `sourceUrl`, while still supporting legacy `assetRange` / `assetContext` / `probability`.

Rendered product rules after this pass:
- Header uses `assets/logos/pmn-cosmic-logo-20260703.png`, a centered active-market search, HOME/API/ABOUT, and X/LinkedIn/Telegram icon buttons.
- Top row stays Top Story | Live Sports | Asset Odds with equal panel height.
- Live Sports is exactly three compact match modules, two team compartments only, no visible Draw, and one two-color confidence bar per match.
- Asset Odds shows four complete visible rows at a time with asset icon, asset name, right-aligned range/date, confidence, and directional sparkline; rail scrolls internally for overflow.
- Polymarket action icons are consistently blue source buttons per the 2026-07-04 owner prompt, overriding the prior ghost-button rule for this dashboard direction.
- Official-window columns render exactly three card slots per column; sparse windows use short polished empty-state cards, not fake live markets or messy placeholder copy.

Verification evidence:
- `node --check assets/app.js` passed.
- Targeted public-surface/frontend-contract unit tests passed 23/23.
- `python3 -m pmn.orchestrator.cli frontend-contract` passed with risks 0.
- `python3 -m pmn.orchestrator.cli public-qa` passed, `safe_to_publish=yes`, score 9.5.
- Browser QA at local root: console errors 0, sports rows 3, no Draw text, four fully visible Asset Odds rows, five columns aligned with 3 direct cards each, footer present without large bottom void.

Current renderer touchpoints:
- `assets/app.js`: `renderLeadV2`, `renderCompactSports`, `renderCompactPriceTargets`, `renderWindowColumnsV2`, `assetTrendDirection`, `sparklineHtml`, `teamColor`.
- `assets/styles.css`: owner prompt refinement and visual-QA tightening blocks appended on 2026-07-03.
- `index.html`: logo/favicon references, top-row section headers, and protected mount IDs.

## 1. Static frontend file map

Root/site files:

- `index.html` — main PMN homepage shell.
- `assets/app.js` — browser data loading, normalization, rendering, interaction logic.
- `assets/styles.css` — public layout/theme/section/card styling.
- `stories/*.html` — generated story pages.
- `about.html`, `api.html` — static supporting pages.

Backend frontend publisher:

- `pmn/publish/frontend.py` — builds `out/frontend/v2/home.json` and legacy `data.json`.
- `pmn/publish/stories.py` — builds static story HTML pages and social cards.
- `pmn/publish/api_static.py` — builds public static API JSON.
- `pmn/publish/atomic.py` — atomic writes so readers do not see half-written JSON/HTML.

Public output directories:

- `out/frontend/v2/`
- `out/api/v1/`
- `stories/`
- `out/social/cards/`

## 2. Browser load flow

Main runtime is in:

- `assets/app.js`

Current flow:

1. `boot()` runs on page load.
2. `bindTheme()` applies saved/query theme.
3. `loadData()` fetches the payload.
4. `normalizePayload(raw)` maps v2 or legacy payload into a common render shape.
5. `render(data)` hydrates `STATE` and calls rendering functions.
6. If loading fails, `boot()` displays a load error in the lead card.

Payload fetch order in `loadData()`:

1. `/out/frontend/v2/home.json`
2. `out/frontend/v2/home.json`
3. fallback `/data.json`
4. fallback `data.json`

Every fetch appends `?ts=${Date.now()}` and uses `cache: 'no-store'` to reduce stale-cache confusion.

## 3. Canonical homepage payload contract

Canonical file:

- `out/frontend/v2/home.json`

Built by:

- `pmn/publish/frontend.py::build_frontend_v2`
- written by `publish_frontend_v2`
- called by `pmn/orchestrator/jobs_gen2.py::job_publish_frontend_gen2`

Current v2 fields consumed by frontend:

- `version` — should be `2`.
- `generatedAt` — generation timestamp.
- `mode` — usually `static`.
- `status` — usually `healthy`.
- `lead` — top story object.
- `breaking` — current live/biggest-move cards outside lead.
- `trending` — homepage story/card rows.
- `firstReadings` — first-read rows; should not be used as low-quality filler on public launch.
- `categoryDesks` — grouped category sections where present.
- `hotTopics` — topic cluster metadata.
- `windowSections` — official-window rows for Biggest Belief Shifts.
- `assetPredictions` — Asset Odds rail rows.
- `financeSection` — broader finance/macro section rows.
- `marketTape` — ticker/source/status rows.
- `sourceHealth` — source health/status rows.
- `signals` — canonical public signal rows for search/fallback/board use.
- `caveat` — public caveat copy.
- `_allocated` — debug/inspection allocation buckets, not primary UI copy.

Important: `windowSections` keys should be exactly owner official windows:

- `1h`
- `8h`
- `24h`
- `7d`
- `30d`

## 4. Static API contracts

Files and JSON root keys:

- `out/api/v1/live-moves.json` -> `liveMoves`
- `out/api/v1/intel-feed.json` -> `signals`
- `out/api/v1/stories.json` -> `stories`
- `out/api/v1/signals.json` -> `signals`
- `out/api/v1/health.json` -> health/source status payload

Built by:

- `pmn/publish/api_static.py`

Public contract warning:

- Do not count generic `items`, `moves`, or `data` keys for these current files.
- `live-moves.json` must not drift to zero while homepage Biggest Belief Shifts shows rows.
- Homepage and live-moves API should share the canonical selector from backend, not two different selector implementations.

## 5. Story page contract

Story HTML directory:

- `stories/*.html`

Built by:

- `pmn/publish/stories.py::publish_all_story_pages`

A public row can expose:

- `storyUrl` / `story_url` — page-2 PMN memo.
- `sourceUrl` / `source_url` — direct Polymarket source/event/market link.

Rules:

- If `hasStory === true`, `storyUrl` must point to an existing rendered `stories/*.html` page.
- Every story page should include a readable h1/headline, News Brief, Source Contract, Market Context, source/Polymarket CTA, and no scaffolding language.
- If a row has no story page, it can still be a direct signal card, but UI copy must not imply it is a full article.
- Public QA should fail on missing story HTML for exposed story URLs.

Backend safeguard:

- `jobs_gen2.py::_public_story_pages(stories, public_rows)` creates fallback story page rows for public `storyUrl` values so pruning does not produce 404s.

## 6. Core render functions in `assets/app.js`

Data helpers:

- `fetchJson(path)` — fetches JSON with no-store/cache-bust.
- `fetchFirstJson(paths)` — tries paths in order.
- `loadData()` — preferred v2 payload then legacy fallback.
- `normalizePayload(raw)` — normalizes v2/legacy shape.
- `flattenWindowSections(sections)` — flattens official-window rows.
- `uniqueItems(items)` / `itemKey(item)` — dedupe helpers.
- `safeHref(value)` — only allows `http(s)://`, `stories/`, and `#` hrefs.
- `safeAsset(value)` — restricts image/asset paths.

Main render functions:

- `renderMarketTape(data)` — moving ticker under header.
- `renderLead(item)` — top story card.
- `renderRail(items)` — Asset Odds rail.
- `renderTopicTabs(items)` — topic/filter chips when DOM exists.
- `renderWindowTabs(items)` — window chips when DOM exists.
- `renderGrid(selector, items, limit)` — general card grid fallback.
- `renderWindowColumns(sections)` — Biggest Belief Shifts official-window columns.
- `renderMini(selector, items, limit)` — compact category/minilist renderer.
- `renderSourceFilters()` — source filter UI when DOM exists.
- `renderBrowse(rows)` — browse list when DOM exists.
- `renderMainGrids()` — chooses `windowSections` rendering if rows exist.
- `renderWindowShelves(sections)` — alternate window shelves when DOM exists.
- `renderCategories(items)` — category mini-lists when DOM exists.
- `render(data)` — master render method.
- `boot()` — startup wrapper.

Current homepage DOM ids in `index.html`:

- `marketTape`
- `leadStory`
- `breakingRail`
- `breakingGrid`
- `marketSearch`
- `searchResults`
- `themeToggle`

Some renderer functions are defensive and no-op if their DOM node is not present. This is intentional for shared app.js across older/newer layouts.

## 7. Homepage section connectivity

### Lead / top story

DOM:

- `#leadStory`

Source fields:

- `data.lead`, or fallback best row from breaking/trending/signals/window sections.

Backend source:

- `allocate_sections(...)["hero"]`
- `build_frontend_v2(...).lead`

Requirements:

- Specific headline, not question-shaped if possible.
- Direct source link preserved.
- If story exists, `storyUrl` should open page-2 memo.

### Asset Odds rail

DOM:

- `#breakingRail`

Frontend call:

- `renderRail((data.assetPredictions || []).length ? data.assetPredictions : flattenWindowSections(data.windowSections).filter(isAssetItem))`

Backend source:

- `build_frontend_v2(...).assetPredictions`
- derived by `_asset_predictions(all_items)` in `pmn/publish/frontend.py`

Requirements:

- Must be real asset/macro-finance movement intelligence, not generic/current filler.
- Official-window movement rows should be preferred.
- Do not fill with IPO timing, acquisitions, FDV/airdrop, gas fees, random politics, or status races unless owner changes asset definition.
- If rail underpopulated, report honestly rather than stuffing weak rows.

### Biggest Belief Shifts

DOM:

- `#breakingGrid`

Frontend call:

- `renderMainGrids()` -> if `windowSections` has rows, `renderWindowColumns(sections)`.

Backend source:

- `build_frontend_v2(...).windowSections`
- canonical selector via `select_belief_shift_candidates(conn)` where available.

Current design:

- Five columns: 1h, 8h, 24h, 7d, 30d.
- Internally scrollable columns.
- Compact cards show odds, move, volume/strength, and direct Polymarket button.
- Age labels were removed from this section to avoid stale/confusing public wording.

Requirements:

- Rows must be official-window movement rows.
- Do not call stale historical rows “moved in the last hour” unless `detected_at`/coverage proves freshness.
- Homepage and live-moves API should agree on the canonical movement set.

### Market ticker

DOM:

- `#marketTape`

Frontend call:

- `renderMarketTape(data)`

Source:

- mostly `breaking`, `trending`, `firstReadings`, and `signals`, excluding duplicates and reserved asset rail rows.

Requirements:

- Compact labels should be readable and not duplicate obvious rows excessively.
- No `undefined`, `[object Object]`, or generic repeated phrases.

### Search/theme

DOM:

- `#marketSearch`
- `#searchResults`
- `#themeToggle`

State:

- `STATE.all`, `STATE.browse`, `STATE.filtered`, `STATE.activeTopic`, `STATE.activeWindow`, `STATE.activeSource`.

Requirements:

- Search should use normalized item text and safe links.
- Theme uses `document.body.dataset.theme`, query `?theme=`, and `localStorage`.

## 8. Frontend payload item fields to preserve

The frontend is tolerant of snake_case/camelCase aliases, but publishers should preserve canonical public names:

Identity:

- `signalId` / `signal_id`
- `storyId` / `story_id`
- `marketId` / `market_id`
- `eventId` / `event_id`
- `slug`
- `marketSlug`
- `eventSlug`
- `surfaceDedupeKey`

Text:

- `headline`
- `cardHeadline`
- `storyHeadline`
- `storyLede`
- `question`
- `marketQuestion`
- `sourceContract`
- `signalLine`
- `whyItMatters`
- `marketContext`

Movement:

- `probability`
- `currentProbability`
- `previousProbability`
- `deltaPoints`
- `window`
- `triggerType`
- `coverage_status`
- `provider` / `history_provider`

Money/activity:

- `volumeRaw`
- `volume24h`
- `liquidityRaw`
- `liquidity`

Links:

- `sourceUrl`
- `storyUrl`
- `url`
- `hasStory`

Routing:

- `route`
- `eventRoute`
- `topicClass`
- `assetLabel`
- `assetContext`

Public source rules:

- Polymarket URLs should be real `https://polymarket.com/event/...` or `https://polymarket.com/market/...` links.
- Do not derive links from titles when backend has source fields.
- Every CTA must use `safeHref`-compatible URLs.

## 9. Backend-to-frontend publisher connectivity

`jobs_gen2.py::job_publish_frontend_gen2` connects backend to frontend:

1. Loads curated routed signals.
2. Builds/reuses story copy.
3. Applies article-context pass.
4. Hydrates public rows with story/article copy, except canonical checked live-move rows preserve movement truth.
5. Builds `hydrated_allocated` section buckets.
6. Sets `public_frontend_signals = hydrated_allocated.get("live_moves") or hydrated_signals`.
7. Writes legacy `data.json`.
8. Writes `out/frontend/v2/home.json` via `publish_frontend_v2`.
9. Builds story pages for all visible `storyUrl` values.
10. Writes static API files.
11. Writes `belief_shift_coverage_latest.json` comparing homepage/API counts.

Important cleanup rule:

- Generated-image prompt queue writing has been removed from the PMN cycle. Frontend/story pages may still render attributed source/manual images when present, but the website pipeline should not expect `image_queue_path` or generated-image output fields.

Important hydration rule:

- For checked live_move rows, do not let older story-memory rows overwrite current movement truth. That is currently guarded in `_hydrate_public_row`.

## 10. CSS/layout connectivity

Main stylesheet:

- `assets/styles.css`

Key layout areas:

- `.site-header`, `.masthead`, `.market-tape`
- `.top-story`, `.lead-story`, `.live-feed-card`, `.live-feed-list`
- `.belief-section`, `.belief-grid`, `.belief-column-host`
- Biggest Belief Shift card classes used by JS renderer.
- Story page classes generated in `pmn/publish/stories.py` may use inline/embedded styling or shared assets depending on generation.

Current visible design memory:

- Homepage is wide static newsroom style.
- Biggest Belief Shifts columns are compact and scrollable.
- Asset Odds rail is beside the lead on the first screen.
- Light/dark theme variables live in CSS `:root` and `body[data-theme="dark"]`.

When changing layout:

- Verify at desktop and mobile widths.
- Check rendered card counts, not just JSON counts.
- Check direct Polymarket buttons and story links.
- Check JS console errors.

## 11. Public QA and browser verification contract

Automated QA:

```bash
cd /home/ubuntu/pmn
python3 -m pmn.orchestrator.cli public-qa
```

QA file:

- `out/operator/public_qa_latest.json`

QA implementation:

- `pmn/operator/public_qa.py`

Automated QA checks include:

- public copy/generic forbidden phrases,
- Polymarket source URL validity,
- story URL validity,
- rendered story page existence/content risks,
- owner component scoring threshold,
- story/page-2 sections,
- asset rail risks and public surface risks.

Browser verification still required for frontend work:

- Load homepage through local or public HTTP.
- Inspect rendered lead, Asset Odds, Biggest Belief Shifts columns, ticker.
- Verify console has no JS errors.
- Count rendered official-window cards and Polymarket buttons when changing that section.
- Click/open sample `storyUrl` and `sourceUrl`.
- Confirm no visible `undefined`, `[object Object]`, repeated junk, empty columns without explanation, or stale/confusing labels.

Useful browser/public checks:

```bash
curl -I http://127.0.0.1/
curl -I http://3.110.83.112/
python3 -m pmn.orchestrator.cli public-qa
```

If public IP fails, verify current EC2 public IP before assuming site is down.

## 12. Common frontend failure modes to prevent

- `home.json` updated but browser still showing old cached output. Use cache-bust and public HTTP checks.
- Homepage shows rows but API `liveMoves` is zero because selectors drifted.
- `windowSections['1h']` interpreted as “last wall-clock hour” when rows are stale historical 1h signals.
- Asset Odds filled with generic current-pricing rows instead of qualifying official-window movement rows.
- Public cards expose `storyUrl` that has no corresponding `stories/*.html` page.
- Story page headline is still a question.
- Story page leaks scaffolding: “No linked article context,” “attached to this memo,” “The useful outside context comes from...”
- Polymarket buttons use invented or title-derived links.
- Source URL works but event/market identity fields are missing from payload; mark as metadata-completeness risk when doing trust audit.
- JS renders `[object Object]`, `undefined`, duplicate ticker loops, or repeated carousel/rail rows.
- Public QA passes but visual layout is still under PMN premium standard.

## 13. Update checklist for future frontend changes

Whenever frontend behavior changes, update this doc if any answer changes:

- Which JSON file does the browser fetch first?
- Which payload fields power each visible section?
- Which backend selector feeds Biggest Belief Shifts and live-moves API?
- Does Asset Odds still avoid current/generic filler?
- Are story pages generated for every exposed `storyUrl`?
- Which DOM ids/classes are required by `assets/app.js`?
- Which CSS layout rules define the changed section?
- Which public QA/browser checks prove the change is live?

Minimum verification after frontend changes:

```bash
cd /home/ubuntu/pmn
node --check assets/app.js
python3 -m unittest tests.test_public_hard_reset tests.test_frontend_urls tests.test_api_static_v2 -v
python3 -m pmn.orchestrator.cli public-qa
```

---

## 14. 2026-06-30 rendered/public artifact checkpoint

Latest verified homepage artifact:

- `out/frontend/v2/home.json` generatedAt=`2026-06-30T10:27:29.794924Z`.
- Lead: `Will Lebanon recognize Israel by June 30 odds collapse from 45% to 17% over 1h`.
- Top-level counts: breaking=0, trending=0, signals=3, assetPredictions=6, marketTape=4.
- Official-window board counts: 1h=1, 8h=1, 24h=0, 7d=1, 30d=0.
- Asset Odds rail is populated from real qualifying owner-window asset candidates: `assetCoverage.qualifyingAssetCandidates=6`.

Latest verified static API artifact counts:

- `out/api/v1/live-moves.json`: `liveMoves=4`.
- `out/api/v1/intel-feed.json`: `signals=949`.
- `out/api/v1/stories.json`: `stories=15`.

Rendered browser verification:

- Local HTTP load through `http://localhost/` succeeded with page title `PMN | Probability news before the headline`.
- Rendered sections observed: ticker, lead story, Asset Odds rail, Biggest Belief Shifts official-window board, methodology/footer.
- Visible Asset Odds examples included HYPE and SOL target/risk rows with real windows and point moves.
- Visible Biggest Belief Shifts columns showed 1h=1 move, 8h=1 move, 24h=no move, 7d=1 move, 30d=no move.
- Browser console had zero JS messages/errors.
- `node --check assets/app.js` passed.

Public QA/link verification:

- Full-cycle public QA: pass, safe_to_publish=yes, score=10.0, no risks/warnings.
- Explicit post-cycle public QA: pass, safe_to_publish=yes, score=9.5, no risks; only warning was deterministic/fallback ranking because the learning ranker was not used.
- Exposed story URL check found `missing_story_urls=0`.
- Checked top-level source surfaces contained 10 Polymarket source links.

Current composition caveat:

- Latest public surface is compact rather than broad: no separate `breaking` or `trending` rows, but lead + signals/window board + Asset Odds + ticker + API are populated and QA-passing.
- Empty official-window columns are allowed only when no qualifying public row exists for that window. Do not backfill them with stale/generic rows.
- Public raw-IP browser navigation to `http://3.6.87.128/` was blocked by the browser client; use local HTTP or verify the current public IP before diagnosing public availability.

If the change affects generated payloads, also run a publish/full cycle or a safe publish path before claiming the live site changed.


## 2026-06-30 static API alignment after resume

- Homepage contract remains `out/frontend/v2/home.json`; current verified generatedAt is `2026-06-30T16:34:05.027186Z`.
- Public API contracts after the overwrite fix:
  - `out/api/v1/live-moves.json` -> key `liveMoves`, currently 26 canonical Biggest Belief Shifts rows.
  - `out/api/v1/signals.json` -> key `signals`, currently 26 canonical Biggest Belief Shifts rows.
  - `out/api/v1/intel-feed.json` remains the broader edge/intel feed and may contain many more rows.
  - `out/api/v1/stories.json` -> key `stories`, current article/story inventory.
- Do not assume the API files are safe just because `job_publish_frontend_gen2` wrote good data: the later `job_publish_static_api` step can overwrite API outputs. It now shares the canonical selector, and tests cover this exact regression.
- Latest public surface counts: breaking=15, signals=22, assetPredictions=11, windowSections={'1h': 3, '8h': 3, '24h': 0, '7d': 4, '30d': 12}.
- Latest public QA: status=pass, safe_to_publish=yes, score=9.0, story/page risks empty. Warnings remain about public row count below owner activity floor and deterministic/fallback ranking.

### 2026-07-02 API/story-page contract clarification

Owner asked what it means to clarify API versus story pages.

The frontend/API rule is now:

- `out/frontend/v2/home.json` remains the canonical homepage contract for the static frontend.
- `stories/*.html` are human-readable editorial artifacts for selected rows with generated story pages.
- `out/api/v1/*.json` are machine/data-product surfaces. They should expose source/market URLs for every public row and should also expose `storyUrl` when a real PMN story page exists.
- API-only rows without a generated story page should not pretend to have one; they should stay direct-source market rows.

Code change made:

- `pmn/publish/api_static.py` now preserves `storyUrl`, `storyUrlOk`, and `hasStory=true` when a story page exists instead of wiping all story URLs from the stories API.

This prepares PMN for both current static frontend usage and future data/API-product usage: buyers or frontend clients can consume structured market rows, while readers can click into PMN story pages only when those pages exist and are valid.

Related backend report: `/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_ACTIONS_20260702.md`.


---

## 2026-07-03T03:54:12Z — PMI homepage correction: monthly Asset Odds, Live Sports, logos

Owner correction:
- Prior pass missed the core Asset Odds intent: rail must use real Polymarket Finance/Crypto Monthly July 2026 hit-price events, show logos, and scroll through many assets.
- Live Market Intel was wrong for the right rail; owner wants Live Sports / upcoming sports markets such as World Cup matches today/tomorrow.
- Polymarket/logo treatment was missing, and top story must not come from 7d/30d windows.

Changes made:
- Added `pmn/publish/polymarket_supplement.py`, a read-only public Polymarket supplement for homepage rails. It does not modify PMN DB tables, signal ledgers, scrapers, or backend lifecycle state.
- Asset Odds now supplements `out/frontend/v2/home.json` with 40 July month-end Finance/Crypto price-target branches across 20 assets: WTI, Gold, Silver, S&P 500/SPY, META, MSFT, AAPL, GOOGL, AMZN, TSLA, HOOD, ABNB, NatGas, NVDA, BTC, ETH, SOL, XRP, DOGE, COIN. Valuation/FDV/IPO/company-status markets stay excluded.
- Live Sports now supplements the homepage with World Cup moneyline rows from Polymarket sports pages / Gamma event detail: Switzerland-Algeria, Australia-Egypt, Argentina-Cabo Verde, Colombia-Ghana, Canada-Morocco at the time of verification. Rows show the top candidate and all moneyline candidates.
- `assets/app.js` now reads `sportsEvents`, renders `#sportsList`, hides the generic sports fallback when real sports data exists, forces the visible top story to 1h/8h/24h only, and renders asset logo images from `assets/logos/*`.
- `assets/styles.css` now uses continuous vertical scrolling for Asset Odds and compact sports cards.
- Added visible Polymarket SVG logo usage in the top CTA and sports market CTA. Fixed ABNB logo matching so Airbnb does not get the BNB logo.
- Manually refreshed `out/frontend/v2/home.json`; current payload has 40 assetPredictions and 5 sportsEvents.

Verification:
- `python3 -m compileall -q pmn/publish/polymarket_supplement.py pmn/publish/frontend.py` OK.
- `node --check assets/app.js` OK.
- `python3 -m json.tool out/frontend/v2/home.json` OK.
- Targeted frontend/public regression tests: `python3 -m unittest tests.test_public_surface_regressions tests.test_frontend_contract_guardrails` passed 22/22.
- Public QA on current home payload: safe_to_publish=yes, score=9.5, risks=[]. Warning remains for 2 public homepage/signal rows below owner activity floor; this correction did not rebuild the underlying story inventory.
- Browser QA on local server `http://127.0.0.1:8088/index.html?verify=final`: 80 rendered asset rows (40 duplicated for seamless scroll), asset logos visible, Polymarket logo visible, 5 sports rows visible, generic `breakingRail` hidden, top story shown from 1h not 30d.

Known caveat:
- `tests.test_public_hard_reset` still contains stale pre-July/valuation-era asset rail expectations and fails if run as-is; those assertions conflict with the owner’s new “month-end July price targets only; avoid valuation markets” instruction.


## 2026-07-03T08:32:41Z — First-row homepage polish after owner correction

- Static shell order is now `Top Story | Live Sports | Asset Odds`; Asset Odds is right rail, Live Sports is the middle rail beside the lead story.
- Removed visible `View asset signals` and `View sports moves` panel links from the first row.
- Header uses the uploaded `assets/logos/pmn-cosmic-logo-20260703.png` as visible mark plus favicon/apple-touch-icon.
- Official Polymarket PNG brand assets from `/brand` are stored in `assets/logos/polymarket-*.png`; top-story and sports CTAs use `polymarket-icon-blue.png` instead of the prior fake SVG.
- `assets/app.js` renders Asset Odds as static scrollable rows, no duplicate auto-scroll track, and Live Sports as six compact moneyline cards.
- `assets/styles.css` owner-polish overrides enlarge the type, rebalance top-row grid widths, stop rail animation, prevent sports clipping, and keep the first screen dense.
- Current browser QA: no JS console errors; logo visible; six sports boxes fit; Asset Odds readable/not fast-scrolling.


## 2026-07-04 03:31:04Z — dashboard pixel repair notes
- The homepage dashboard presentation now treats Live Sports as a bounded three-row, two-outcome module. Frontend accepts backend sports rows with draw fields but ignores draw for this module and renders only Team A/Team B winner probabilities.
- Asset Odds rendering is normalized to a strict rail grid: asset icon, asset/date copy, right-aligned range, and a far-right signal column for confidence plus sparkline. Sparkline DOM must never sit inside or over the asset-copy/range cells.
- Window columns fill the first visible dashboard area with real window rows first, then code-separated `DEMO_FALLBACK_CARDS` for visual continuity when a window has fewer than three public rows. Public cards must not expose backend/debug strings such as WAITING or threshold messages.
- Source buttons across top story and cards use the blue Polymarket-style icon treatment for visual consistency.
