# OddsQ (PredictionMarketNews)

OddsQ is a headline-first prediction-market newsroom that turns Polymarket and
Kalshi odds movements into readable, source-linked market intelligence.

This checkout is the deployable application source. Production databases,
generated releases, secrets, and other runtime state are intentionally excluded;
see [docs/ODDSQ_REPOSITORY_EXPORT.md](docs/ODDSQ_REPOSITORY_EXPORT.md).

---

# Historical Project Notes

Last updated: 2026-05-21 20:07:35 IST
Project path: `C:\Users\anura\OneDrive\Documents\codex\pmn`
Current state: static local alpha, no git repository yet.

---

## 1. What we are building

### Product vision in the user's words

Based on the user's prompts and corrections, PMN is trying to become:

> A serious, headline-first prediction market newsroom.
>
> Not a Polymarket clone.
> Not a betting site.
> Not a crypto gimmick site.
> Not a raw odds dashboard.
> Not a random market feed.
>
> It should feel like Bloomberg / Reuters / a market terminal, but for what prediction markets are pricing about the future.
>
> The homepage should instantly tell the reader what markets are pricing right now that actually matters.
>
> PMN turns live market odds into readable news.
>
> The product is: news from markets that price the future.

User's repeated direction:
- Headline first.
- Serious newsroom.
- Premium finance/newsroom feel.
- No filler.
- No Weird Desk dominating the main product.
- No Elon/Trump-kiss type garbage.
- Sports only if truly important.
- No repeated Iran/oil/date variants flooding the homepage.
- No `Probability check` wording.
- No raw `Will X happen?` phrasing on the front page.
- No fake confidence.
- No busy useless cards.
- No generic dashboard vibes.
- Use market-implied probability, not certainty.

### Product definition

PredictionMarketNews should become a premium, headline-first probability newsroom.

It is not meant to be:
- a generic prediction-market feed,
- a casino/betting-looking site,
- a raw Polymarket/Kalshi clone,
- a trader-only terminal,
- or a blog explaining prediction markets before showing news.

It should answer immediately:

> What are markets pricing about the real world and the future that matters right now?

The product promise:
- News from markets that price the future.
- Every story shows market-implied probability, movement, source, timestamp, and caveat.
- Market odds are never framed as certainty.
- Public homepage is for readers.
- Internal drafts, pipeline controls, social posting, and API controls stay hidden unless intentionally exposed.

---

## 2. Current implementation status

Files currently present:
- `index.html` - static homepage shell.
- `assets/styles.css` - full visual design / responsive styling.
- `assets/app.js` - frontend rendering, filtering, carousel, search, source filters, topic rails.
- `data.json` - generated market/news feed consumed by the frontend.
- `generate_real_pmn_data.py` - current backend collector/generator.
- `curation.json` - starter editorial policy file.
- `scripts_generate_card.py` - current social/X card generator.
- `out/latest_x_draft.txt` - generated X draft.
- `out/social_package.json` - generated social package.
- `out/pmn_escalation_x_card.png` - current generated social image.
- Planning docs: `PMN_ROADMAP.md`, `PMN_STATUS_AND_ROADMAP.md`, `PMN_FRONT_PAGE_STRATEGY_BASELINE.md`, `PMN_PRODUCT_POSITIONING.md`, `PMN_POLYMARKET_KALSHI_LAYOUT_LEARNINGS.md`.

Currently working:
- Homepage loads locally at `http://127.0.0.1:8787/index.html` when served with `python -m http.server 8787`.
- Browser QA on 2026-05-21 found 0 JavaScript console errors on initial load.
- It fetches/render `data.json` client-side.
- Current data pulls public Polymarket Gamma data, Kalshi public/elections trade API data where reachable, and Galaxy Research page context.
- Homepage has a headline-first IA: lead story, breaking rail, hot topics, pulse cards, sections, browse, research context, footer.
- Visible Weird Desk section was removed.
- Frontend has escaping helpers for API-provided text before `innerHTML` templates.
- Current hero chart is hidden unless `seriesIsReal` is true.
- `curation.json` exists but is not fully wired into the generator.

Current lead from `data.json` at the time of this README:
- Source: Polymarket
- Category: MACRO
- Topic: oil
- Headline: `WTI crude $110 touch risk falls to 30% in May after a 21-point repricing`
- Data timestamp: `2026-05-21T10:27:02Z`

---

## 3. Straight answer: how much tech debt is left?

Short answer: still a lot. The UI alpha is useful, but the product is not complete.

Estimated total remaining work to complete the full plan properly:

| Area | Remaining effort | Confidence | Notes |
|---|---:|---|---|
| Backend / data pipeline | 60-90 hours | Medium | Biggest blocker. Needs real history, modular jobs, schema, storage, curation engine, story generation. |
| Frontend / product UI | 35-55 hours | Medium | Homepage is strong alpha, but needs story pages, real browse filters, source health, mobile QA, and cleanup. |
| Editorial/content system | 25-45 hours | Medium | Headline rewriting, duplicate suppression, story taxonomy, why-it-moved copy, methodology language. |
| Testing / validation / deployment hygiene | 20-35 hours | High | No test suite, no schema validation, no atomic writes, no CI, no git repo yet. |
| Social/distribution package | 12-25 hours | Medium | Current card exists but needs dynamic per-story package and approval flow. |

Total realistic remaining effort: 150-250 hours for a solid full product, depending on how polished we want v1.

MVP that feels credible enough to show privately: about 45-75 hours.
Public-quality v1: about 120-180 hours.
Full newsroom/data product plan: about 150-250 hours.

---

## 4. Backend work left

### Backend P0 - must do before this is credible

1. Real editorial curation engine
   - Current issue: some policy is in `curation.json`, some is hardcoded in `generate_real_pmn_data.py`, and some is duplicated in `assets/app.js`.
   - Needed:
     - Load every `curation.json` field in the generator.
     - Apply excludes before scoring.
     - Apply topic caps before homepage section assignment.
     - Apply stale/near-settled/low-liquidity penalties consistently.
     - Produce explicit debug fields explaining why a market was selected/demoted/excluded.
   - Estimated work: 8-14 hours.

2. Better story scoring
   - Current issue: ranking still overweights movement/volume and allows repeated Iran-style clusters.
   - Needed fields:
     - `editorial_score`
     - `importance_score`
     - `novelty_score`
     - `source_quality_score`
     - `topic_cluster`
     - `selection_reason`
     - `demotion_reason`
   - Estimated work: 10-16 hours.

3. Duplicate/topic-cluster suppression
   - Current issue: visible `Iran17` hot topic and many related Iran variants still dominate the page.
   - Needed:
     - One global cluster pass before choosing lead/breaking/trending/pulse.
     - Max-per-topic by section and globally.
     - Merge variants like Iran ceasefire dates, US-Iran peace dates, WTI threshold markets, crypto price thresholds.
   - Estimated work: 6-12 hours.

4. Real historical charts
   - Current issue: `fake_series()` still exists in `generate_real_pmn_data.py` and output series are marked synthetic.
   - Needed:
     - Polymarket CLOB/history integration using condition/token IDs where available.
     - Kalshi history where reachable.
     - Cache time-series locally.
     - Explicit fallback when history unavailable.
     - Never silently show synthetic curves as real.
   - Estimated work: 14-28 hours.

5. Data schema validation
   - Current issue: `data.json` is large and unvalidated.
   - Needed:
     - Define a JSON schema or Python validation layer.
     - Validate before writing.
     - Fail safely if required fields are missing.
     - Add fixture-based tests.
   - Estimated work: 5-10 hours.

6. Atomic writes and safe refresh
   - Current issue: generator writes output directly.
   - Needed:
     - Write to temp file.
     - Validate temp file.
     - Atomic replace `data.json`.
     - Keep last good snapshot on fetch/generation failure.
   - Estimated work: 3-6 hours.

### Backend P1 - needed for real product depth

7. PMN-owned story pages generator
   - Current issue: cards link directly to Polymarket/Kalshi source markets.
   - Needed:
     - Generate `stories/<slug>.html` or equivalent static pages.
     - Include headline, subtitle, probability, movement, source, chart, why it moved, why it matters, caveat, related markets.
     - Homepage should link PMN story page first, source market CTA second.
   - Estimated work: 12-22 hours.

8. Modular pipeline instead of one large script
   - Current issue: `generate_real_pmn_data.py` is doing collection, normalization, scoring, writing, and social draft generation.
   - Needed modules:
     - collectors
     - normalizers
     - curation/scoring
     - story builder
     - schema validation
     - file writer
     - social package generator
   - Estimated work: 12-20 hours.

9. Local storage / cache
   - Current issue: no durable market DB/history cache.
   - Needed:
     - SQLite or file-cache layer.
     - Store market snapshots over time.
     - Use snapshots to detect true movement if API history is incomplete.
   - Estimated work: 10-18 hours.

10. Automation
   - Current issue: no quiet scheduled refresh in this repo.
   - Needed:
     - Scheduled runner every 10-15 minutes or hourly.
     - Logs to `out/refresh.log`.
     - Alerts only on failures.
     - No visible terminal/Chrome popups.
   - Estimated work: 4-8 hours.

---

## 5. Frontend work left

### Frontend P0 - must do before public-quality v1

1. Story pages UI
   - Current issue: no PMN-owned article/signal pages.
   - Needed:
     - Story page layout.
     - Real chart block.
     - Source CTA.
     - Related markets.
     - Methodology/caveat block.
   - Estimated work: 10-18 hours.

2. Browse/research surface
   - Current issue: browse exists but is not a full research surface.
   - Needed filters/sorts:
     - source
     - category
     - topic
     - movement
     - probability range
     - volume
     - liquidity
     - source freshness
     - resolution date
     - modes: Serious, All, Sports, Long shots
   - Estimated work: 8-14 hours.

3. Source freshness display per card
   - Current issue: topbar freshness exists, but per-card source freshness is not fully surfaced.
   - Needed:
     - `updatedAt` / freshness badge per card.
     - stale visual treatment.
     - no stale lead.
   - Estimated work: 3-6 hours.

4. Mobile QA and responsive tuning
   - Current issue: responsive CSS exists but has not been fully QA'd across widths.
   - Needed:
     - Test 390px, 768px, 1024px, desktop.
     - Fix wraps, tap targets, rail stacking, hero height, browse row density.
   - Estimated work: 5-10 hours.

5. Remove duplicated frontend editorial logic
   - Current issue: frontend still has category/topic/low-quality regex logic in `assets/app.js`.
   - Correct direction:
     - Backend owns classification and curation.
     - Frontend only renders fields and applies UI filters.
   - Estimated work: 4-8 hours.

### Frontend P1 - polish and trust

6. Methodology/About page
   - Explain market-implied probability, not certainty.
   - Explain sources.
   - Explain chart availability and caveats.
   - Estimated work: 3-6 hours.

7. Source health panel
   - Show Polymarket/Kalshi/Galaxy reachability and last successful refresh.
   - Estimated work: 3-6 hours.

8. SEO/share metadata
   - Homepage and story pages need OpenGraph/Twitter card metadata.
   - Story pages need canonical URLs and descriptions.
   - Estimated work: 4-8 hours.

9. Visual cleanup after data quality improves
   - Current UI is ahead of the editorial engine.
   - Do not do a big redesign before data/story quality improves.
   - Later pass should tighten card hierarchy, rails, browse, and story pages.
   - Estimated work: 6-12 hours.

---

## 6. Biggest current tech-debt items

1. `generate_real_pmn_data.py` is a monolith.
   - It collects, normalizes, scores, rewrites, generates charts, writes JSON, and writes social drafts.
   - This should be split.

2. Fake/synthetic history still exists.
   - `fake_series()` remains in the generator.
   - Output uses `seriesIsReal: false` in places.
   - The frontend now hides hero charts without real series, but the backend still produces fake series.

3. Editorial policy is duplicated.
   - `curation.json` has policy.
   - `generate_real_pmn_data.py` has hardcoded policy.
   - `assets/app.js` has additional regexes and classification.
   - This will drift unless centralized.

4. No test suite.
   - No tests for headline rewriting.
   - No tests for hostile market text / escaping regressions.
   - No schema tests for `data.json`.
   - No tests for topic caps or duplicate suppression.

5. No schema contract.
   - `data.json` is effectively an informal API.
   - Frontend and backend can break each other silently.

6. No PMN-owned story pages.
   - This is still more of a strong homepage/feed than a complete media product.

7. No durable market/history storage.
   - Without storage, true movement/history/context is weak.

8. No git repository.
   - Current folder is not a git repo.
   - Before major work, initialize git after confirming repo ownership.

9. Some product docs conflict with current direction.
   - Older docs still mention Weird Desk / sports structures.
   - Current user direction: no Weird Desk/filler in main surfaces; sports must not dominate.

10. Frontend uses many `innerHTML` templates.
   - Escaping helpers exist, but tests are needed to prove all API-provided fields are escaped.

---

## 7. Completion plan by phase

### Phase A - stabilize the current alpha (MVP credibility)

Goal: make the homepage trustworthy enough for private demo.

Tasks:
1. Initialize git if user confirms this folder should become a repo.
2. Add a basic README - this file.
3. Add data schema validation.
4. Add headline rewrite tests.
5. Fully wire `curation.json` into the generator.
6. Add global duplicate/topic-cluster suppression.
7. Remove frontend editorial ownership where backend can provide fields.
8. Stop outputting synthetic series or clearly move it to a non-chart fallback.
9. Run browser QA again.

Estimated effort: 20-35 hours.

### Phase B - real PMN product surface

Goal: move beyond homepage feed into owned newsroom product.

Tasks:
1. Generate PMN story pages.
2. Link homepage cards to PMN story pages first.
3. Add real chart history or honest chart-unavailable states.
4. Add story page fields: why moved, why matters, next catalysts, caveat.
5. Add methodology/about page.
6. Add source health panel.
7. Improve browse filters.

Estimated effort: 45-75 hours.

### Phase C - production pipeline

Goal: make it repeatable and safe.

Tasks:
1. Split backend into modules.
2. Add SQLite/cache for market snapshots and chart history.
3. Add atomic writes and last-good fallback.
4. Add quiet scheduled refresh.
5. Add logs and failure alerts.
6. Add CI or local quality gate.
7. Add deployment script when hosting target is known.

Estimated effort: 45-80 hours.

### Phase D - distribution

Goal: make PMN useful on X/social, not only website.

Tasks:
1. Generate branded card for lead + top signals.
2. Generate multiple X draft variants.
3. Build approval-only posting flow.
4. Keep drafts internal until approved.
5. Add OpenGraph/Twitter metadata for story pages.

Estimated effort: 15-30 hours.

---

## 8. What we are doing right now

Current active task requested by user:

> First, understand how much tech debt is left to complete the plan completely, how much backend work is left, how much frontend work is left, what we are doing, and document the user's prompts word-for-word plus the assistant actions word-for-word in a README file.

Action taken:
- Loaded project context.
- Read roadmap/status/baseline docs.
- Inspected `index.html`, `assets/app.js`, `assets/styles.css`, `generate_real_pmn_data.py`, `curation.json`, and current `data.json` shape.
- Verified local homepage loads in browser.
- Checked browser console: 0 JS errors on initial load.
- Wrote this README.

---

## 9. Prompt/action log

This section should be kept updated whenever the user gives project direction and whenever the assistant takes material action.

### 2026-05-21

#### User prompt, word-for-word

`where were we`

#### Assistant action, word-for-word summary

- Searched recent sessions.
- Found the recent active session: `Polymarket News Homepage QA #7`.
- Reported that work was on Polymarket / Prediction Market News.
- Recalled standing PMN direction: headline-first serious probability newsroom, reduce repeated clusters, avoid `Probability check`, no Weird Desk/filler main surfaces, sports/near-settled markets must not dominate, never expose secrets.

---

#### User prompt, word-for-word

`load it`

#### Assistant action, word-for-word summary

- Loaded the `dogfood` QA skill because the active work was web-app QA.
- Inspected project path: `C:\Users\anura\OneDrive\Documents\codex\pmn`.
- Checked git status and found it is not a git repository.
- Listed project files.
- Read PMN status/roadmap/baseline docs and key files.
- Started local server with `python -m http.server 8787`.
- Opened `http://127.0.0.1:8787/index.html` in browser.
- Confirmed the page loaded.
- Checked browser console and found 0 JavaScript errors.
- Reported the current lead story and immediate remaining issue: repeated Iran/topic clusters still dominate.

---

#### User prompt, word-for-word

`first all all how much tech debt do we have left ou to comeplete this plan completely how much backend work is left aand front end work left and what are we doing and all i am doing or prompting word to word and you action on it word to word need to be in a read me file`

#### Assistant action, word-for-word summary

- Loaded the `writing-plans` skill because the request is documentation/planning heavy.
- Read `PMN_ROADMAP.md`.
- Read `generate_real_pmn_data.py`.
- Read `assets/app.js`.
- Read `assets/styles.css`.
- Read `curation.json`.
- Searched the repo for indicators of tech debt such as `fake_series`, `innerHTML`, `Probability check`, `Weird Desk`, `Sports`, `story pages`, `schema`, `atomic`, and `test`.
- Checked current system date/time for the README timestamp.
- Created this `README.md` at the project root.

---

## 10. How to run the current local alpha

From the project folder:

```bash
cd /c/Users/anura/OneDrive/Documents/codex/pmn
python -m http.server 8787
```

Then open:

```text
http://127.0.0.1:8787/index.html
```

To regenerate data:

```bash
cd /c/Users/anura/OneDrive/Documents/codex/pmn
python generate_real_pmn_data.py
```

To generate the social card/package:

```bash
cd /c/Users/anura/OneDrive/Documents/codex/pmn
python scripts_generate_card.py
```

---

## 11. Immediate next recommended action

Do not redesign first.

Next implementation task should be:

1. Add a schema/validation layer for `data.json`.
2. Fully wire `curation.json` into `generate_real_pmn_data.py`.
3. Add duplicate/topic-cluster suppression before section selection.
4. Add tests for headline rewriting and hostile market titles.
5. Run generator + browser QA.

Reason: layout cannot fix weak story selection, repeated clusters, or weak headline grammar.
