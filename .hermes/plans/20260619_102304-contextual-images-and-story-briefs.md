# Contextual Images and Page-2 Story Briefs Implementation Plan

> For Hermes: this plan is for immediate execution in this session, not a plan-only handoff.

Goal: Make PMN story images and second-page article copy feel useful to a reader: images must match the actual story/bet, and News Brief copy must explain the bet plus what the linked articles are saying without generic source-yapping.

Architecture: Keep generated images off. Use public/open image search keyed by the exact story headline, market question, and linked article titles/snippets, then score image relevance against those same terms before accepting. Rewrite the article brief builder so the page leads with the bet, then summarizes concrete themes from linked article titles/snippets and connects those themes back to the prediction-market move.

Tech Stack: Python stdlib, Wikimedia Commons/Openverse-style public image metadata where available, existing PMN `unittest` suite, PMN static publisher.

---

## Acceptance criteria

1. Image selection is not random topic art:
   - query exact story headline first;
   - query source market question second;
   - query linked article titles/snippets next;
   - accept only images with license/source/credit metadata;
   - reject images whose title/caption/metadata has weak overlap with the story/article terms.
2. Image QA exists:
   - public QA should fail or warn when a story has an attributed image that is likely off-context;
   - story payload should expose enough image metadata/query/relevance evidence for QA.
3. Page-2 copy is article-like and user-useful:
   - News Brief starts with what the bet is;
   - it then says what the linked articles are saying in concrete terms;
   - it connects that article context to why this Polymarket contract moved/is worth watching;
   - avoid “according to Google/Yahoo”, “the useful outside context”, and placeholder scaffolding.
4. Verify with targeted tests, full tests, PMN no-Hermes cycle, public QA, and payload inspection.

---

## Step-by-step execution

### Task 1: Strengthen image query generation

Files:
- Modify: `pmn/media/source_images.py`
- Test: `tests/test_source_images.py`

Steps:
1. Add helpers to build image queries from:
   - `story.headline`
   - `story.question`
   - `signal.question`
   - `external_context[].title`
   - `external_context[].summary`
2. Make exact headline and question queries run before broad topic fallback.
3. Store accepted image evidence fields:
   - `image_query`
   - `image_relevance_score`
   - `image_relevance_terms`
   - `image_context_basis`
4. Add a test that a mocked Commons/Openverse result is selected only when it matches headline/article terms.

### Task 2: Add image relevance scoring and QA

Files:
- Modify: `pmn/media/source_images.py`
- Modify: `pmn/operator/public_qa.py`
- Test: `tests/test_source_images.py`
- Test: `tests/test_operator_reporting.py`

Steps:
1. Implement term extraction from title/question/article titles.
2. Score image metadata (`title`, `caption`, `alt`, provider metadata) against those terms.
3. Reject search-result images below relevance threshold unless from curated exact registry.
4. In public QA, inspect story rows and rendered story HTML/payload for image metadata.
5. Add risks/warnings for missing image attribution or low image relevance on active story pages.

### Task 3: Rewrite article/research brief construction

Files:
- Modify: `pmn/reporter/article.py`
- Modify: `pmn/publish/stories.py`
- Test: `tests/test_article_packet.py`

Steps:
1. Replace generic `_research_brief` phrasing with structured sentences:
   - “The bet is whether …”
   - “The linked coverage is focused on …”
   - “For the market, that matters because …”
2. Extract concrete themes from article titles/summaries by stripping source names and dates.
3. Avoid naming aggregators as the story: no “according to Google News/Yahoo”; use source names only in Article Sources list.
4. Keep market caveats neutral: article context does not prove outcome.
5. Add tests to block generic phrases and assert bet/article/market components are present.

### Task 4: Regenerate and verify

Commands:
- `python3 -m unittest tests.test_source_images tests.test_article_packet tests.test_operator_reporting -v`
- `python3 -m unittest discover tests -v`
- `PMN_HERMES_ENABLED=0 PMN_SOURCE_IMAGE_MAX_FETCHES=24 python3 -m pmn.orchestrator.cli run-once`
- `python3 -m pmn.orchestrator.cli public-qa`
- inspect `out/frontend/v2/home.json`, `out/api/v1/stories.json`, and representative `stories/*.html`.

Expected:
- tests pass;
- PMN cycle publishes;
- public QA safe_to_publish yes with no image/story-page risks;
- no random/out-of-context image evidence on story rows;
- story brief copy is readable and tied to bet + article context + market signal.
