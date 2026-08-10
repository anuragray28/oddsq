# PMN Session Checkpoint - 2026-06-06 - Second Page Pass

## Current Saved State

The second/story page pass is complete and verified.

### Completed

- Rebuilt story pages as clean PMN intelligence memo pages.
- Kept only the three main reader-facing article sections:
  - News Brief
  - Source Contract
  - Market Context
- Removed old/noisy sections:
  - Outside Context
  - PMN Read
  - Social Card
  - Share Package
- Fixed the large blank gap under the story heading by moving the article body directly under the headline/proof strip in the left column.
- Kept the right rail focused on:
  - article image placeholder/illustration
  - source and trigger label
  - market-implied odds card
  - one blue Polymarket CTA
  - Article Sources
  - Related Markets when present
- Fixed Polymarket CTA behavior:
  - exactly one `Open on Polymarket` button per story page
  - blue button
  - smaller 16px Polymarket logo
  - no duplicate CTA in the header
  - no `target="_blank"`
  - verified in browser that clicking navigates to the real Polymarket event URL
- Added article-source research fallback logic for niche markets:
  - crypto token / FDV contracts now try token-launch fallbacks
  - fight / UFC contracts now try MMA/UFC fallbacks
  - all active story pages now receive linked article sources
- Added a regression test for Ink FDV-style token-launch research queries.

### Verification

- Generated story pages: `22`
- Story pages with article sources: `22/22`
- Story pages with old removed sections: `0`
- Story pages with bad Polymarket buttons: `0`
- Blank news briefs: `0`
- Full Python test suite: `156 tests OK`
- JS syntax check: `node --check assets/app.js` passed
- Browser check completed on:
  - `http://127.0.0.1:8787/stories/will-steve-hilton-get-the-first-or-second-most-votes-in-the-2026-california-governor-primary-election.html?v=second-page-final-20260606`

### Files Changed In This Pass

- `pmn/research/cache.py`
- `pmn/reporter/article.py`
- `pmn/publish/stories.py`
- `pmn/orchestrator/jobs_gen2.py`
- `tests/test_article_packet.py`

## Important Product Decisions Locked

- The homepage template is currently acceptable and should not be redesigned unless specifically requested.
- Ticker and asset rail can link directly to Polymarket.
- Biggest Belief Shifts and top story items should use local story pages.
- Story pages should read like neutral intelligence memos, not AI dashboards.
- Story pages should use article sources to write a concise neutral brief.
- Do not expose internal PMN reasoning sections to public readers.

## Next Work When Resuming

- Improve story writing quality beyond deterministic briefs:
  - better market-specific reasoning
  - cleaner headline/lede phrasing
  - stronger source synthesis
- Add real generated article images when the image-generation workflow is ready.
- Continue improving frontend font/style only if requested, without breaking the approved homepage structure.
- Keep checking Polymarket link correctness after future backend changes.

