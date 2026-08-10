# PMN Holy-Grail Feedback Pass — Final Verification Report

Generated: 2026-06-15T02:55:09Z
Repo path: `/home/ubuntu/pmn`

## Executive status

Status: materially improved and now public-QA pass.

The requested continuation tasks were completed from the prior session state rather than restarting the implementation pass:

1. Re-ran targeted tests after the final cleanup patches.
2. Re-ran the full unittest suite.
3. Re-ran the PMN systemd production cycle.
4. Re-ran public QA.
5. Inspected homepage payload, story/API inventory, links, runtime services, and browser-rendered localhost page.
6. Wrote this final report under `/home/ubuntu/pmn/docs/`.

Most important result: public QA moved from `fail / safe_to_publish=no / score=8.0` to `pass / safe_to_publish=yes / score=9.0`.

Remaining truth: PMN is safe to keep live, but it is not yet the owner’s full 9.5/10 premium editorial product. Story writing and true Hermes/AI autonomy still need another pass.

## Exact files changed in this holy-grail feedback pass

Because `/home/ubuntu/pmn` is not currently a git repository from the live shell view (`git status` returned `fatal: not a git repository`), this list is reconstructed from the files actually edited/created during this pass.

### Code / implementation files

- `/home/ubuntu/pmn/pmn/operator/loop_memory.py`
  - New loop-memory ledger helper for Hermes-relevant stages.
  - Writes compact Markdown ledgers under `docs/pmn_loop_memory/`.

- `/home/ubuntu/pmn/pmn/orchestrator/runner.py`
  - Wired cycle completion into `write_cycle_loop_memories(...)` so stage MD files are refreshed every run.

- `/home/ubuntu/pmn/pmn/reporter/article.py`
  - Added context-first article/headline pass.
  - Improved geopolitical research classification so Iran/nuclear stories do not inherit company/valuation language.
  - Improved PMN read wording to include the actual question/context.
  - Replaced generic fallback “live read on crowd expectations” language with more specific contract/event language.

- `/home/ubuntu/pmn/pmn/orchestrator/jobs_gen2.py`
  - Imported and applied article-context editorial pass before final story publication.
  - Added story-quality publication filter for thin/low-value story rows.
  - Removed stale embedded `story_json` before republishing refreshed story rows so old generic story copy does not keep contaminating API output.
  - Added `story_quality_filtered` reporting.
  - Tightened low-value markers to catch both `visit Oregon` and `Oregon visit` style phrasing.

- `/home/ubuntu/pmn/pmn/publish/frontend.py`
  - Improved ticker/slider labels.
  - Added direct patterns for Fed, Iran nuclear, U.S.-Iran invasion, Israel multi-country strikes, OpenAI/SpaceX/Anthropic IPO valuation.
  - Added asset-rail backfill from current market snapshots so BTC/ETH/SOL/XRP/etc. can populate when recent movement rows are sparse.
  - Preserved asset rail rows through the payload update path.

- `/home/ubuntu/pmn/pmn/operator/public_qa.py`
  - Strengthened public QA scoring.
  - Added ticker label checks.
  - Raised asset rail expectation.
  - Added surface scores for lead/ticker/asset rail/links/story URLs.
  - Treated high generic story inventory as a risk, not merely a warning.
  - Tightened low-value row detection.

### Tests changed

- `/home/ubuntu/pmn/tests/test_public_hard_reset.py`
  - Added asset-rail current snapshot backfill coverage.
  - Added regression check for Iran nuclear context not inheriting company valuation language.
  - Updated expected ETH label to current compact style (`ETH to $4.5K`).

- `/home/ubuntu/pmn/tests/test_operator_reporting.py`
  - Updated public QA fixture to satisfy stricter ticker and asset-rail expectations.

### Runtime/generated files updated by the cycle/reporting path

- `/home/ubuntu/pmn/docs/pmn_loop_memory/stage_03_motion_direction.md`
- `/home/ubuntu/pmn/docs/pmn_loop_memory/stage_04_heisenberg_evidence.md`
- `/home/ubuntu/pmn/docs/pmn_loop_memory/stage_05_event_packets.md`
- `/home/ubuntu/pmn/docs/pmn_loop_memory/stage_06_scoring_routing.md`
- `/home/ubuntu/pmn/docs/pmn_loop_memory/stage_07_08_context_writing.md`
- `/home/ubuntu/pmn/docs/pmn_loop_memory/stage_09_public_qa.md`
- `/home/ubuntu/pmn/docs/pmn_loop_memory/stage_10_publish_autonomy.md`
- `/home/ubuntu/pmn/out/frontend/v2/home.json`
- `/home/ubuntu/pmn/out/api/v1/stories.json`
- `/home/ubuntu/pmn/out/jobs/latest_cycle.json`
- `/home/ubuntu/pmn/out/operator/public_qa_latest.json`
- `/home/ubuntu/pmn/out/operator/reports/latest_daily_operator_report.md`
- `/home/ubuntu/pmn/out/hermes/reports/latest_operator_report.md`
- `/home/ubuntu/pmn/out/operator/reports/daily_operator_report_20260615T025447044393Z.md`
- `/home/ubuntu/pmn/out/hermes/reports/operator_report_20260615T025447044393Z.md`

### This final report

- `/home/ubuntu/pmn/docs/PMN_HOLY_GRAIL_FEEDBACK_FINAL_REPORT_20260615T025509Z.md`

## Tests rerun and results

### Targeted regression suite

Command:

```bash
cd /home/ubuntu/pmn
python3 -m unittest tests.test_article_packet tests.test_public_hard_reset tests.test_operator_reporting -v
```

Result:

- 37 tests run
- 37 passed
- 0 failed
- Runtime: 0.105s

### Full unittest suite

Command:

```bash
cd /home/ubuntu/pmn
python3 -m unittest discover tests -v
```

Result:

- 200 tests run
- 200 passed
- 0 failed
- Runtime: 7.073s

## PMN cycle rerun

Command:

```bash
cd /home/ubuntu/pmn
sudo systemctl start pmn-cycle.service
systemctl status pmn-cycle.service --no-pager | cat
```

Result:

- `pmn-cycle.service` completed successfully.
- Main process exited with `status=0/SUCCESS`.
- Service deactivated cleanly after run.
- CPU consumed: 2min 31.810s.
- The cycle wrote loop memory output including `stage_10_publish_autonomy.md`.

## Public QA result after final cycle

Command:

```bash
cd /home/ubuntu/pmn
python3 -m pmn.orchestrator.cli public-qa
```

Result:

```json
{
  "checked_at": "2026-06-15T02:54:45.788799Z",
  "status": "pass",
  "safe_to_publish": "yes",
  "score": 9.0,
  "items_checked": 63,
  "lead_headline": "US-Iran nuclear deal odds jump",
  "risks": [],
  "warnings": [
    "Published story/API inventory still contains low-value or thin-liquidity story rows: 1",
    "Published story/API inventory still contains generic/template-like story copy: 4"
  ],
  "surface_counts": {
    "breaking": 12,
    "trending": 10,
    "assetPredictions": 6,
    "signals": 34
  },
  "surface_scores": {
    "lead": 10.0,
    "ticker": 10.0,
    "asset_rail": 10.0,
    "links": 10.0,
    "story_urls": 10.0
  },
  "stories_checked": 23,
  "story_page_risks": [],
  "story_page_warnings": [
    "Published story/API inventory still contains low-value or thin-liquidity story rows: 1",
    "Published story/API inventory still contains generic/template-like story copy: 4"
  ]
}
```

Important delta from prior failed run:

- Previous: `status=fail`, `safe_to_publish=no`, `score=8.0`.
- Previous generic/template rows: 22.
- New: `status=pass`, `safe_to_publish=yes`, `score=9.0`.
- New generic/template rows: 4.
- Low-value/thin-liquidity rows: still 1.

## Runtime/system checks

### Systemd status

Checked:

```bash
systemctl status pmn-cycle.timer pmn-cycle.service pmn-web.service --no-pager | cat
```

Result:

- `pmn-cycle.timer`: active/waiting.
- Next trigger at `2026-06-15 06:50:28 UTC`.
- `pmn-cycle.service`: inactive/dead after successful run; last run exited `0/SUCCESS`.
- `pmn-web.service`: active/running.
- Web command: `/usr/bin/python3 -m http.server 80 --bind ::`.

### HTTP/static site checks

Checked localhost:

- `http://localhost/`: HTTP 200.
- `http://localhost/out/frontend/v2/home.json`: HTTP 200.

### Browser/render check

Opened `http://localhost/` in the browser tool.

Observed:

- Page title: `PMN | Probability news before the headline`.
- Top story rendered: `US-Iran nuclear deal odds jump`.
- Header ticker rendered with specific labels such as:
  - `U.S.-Iran invasion risk fall`
  - `Fed rate-hike odds slide`
  - `OpenAI IPO odds surge`
  - `SpaceX IPO value odds surge`
  - `Israel multi-country strike odds rise`
- Asset rail rendered with multiple assets:
  - `BTC below $55K`
  - `ETH below $1.5K`
  - `SOL to $400`
  - `XRP below $0.20`
  - `HYPE to $100`
- Browser console showed no JavaScript errors.

Caveat from rendered page: the asset rail visually repeats items because the UI carousel duplicates the rail sequence for scrolling. That is not a data-count failure, but the rendered repetition is still a presentation issue.

## Homepage payload inspection

File inspected:

- `/home/ubuntu/pmn/out/frontend/v2/home.json`

Summary:

- `generatedAt`: `2026-06-15T02:54:27.328327Z`
- Lead headline: `US-Iran nuclear deal odds jump`
- Lead source URL: `https://polymarket.com/event/us-iran-nuclear-deal-before-2027`
- Lead story URL: `stories/us-iran-nuclear-deal-before-2027.html`
- Lead ticker label: `Iran nuclear-deal odds jump`
- Lead ticker context: `61% → 79% (+18 pts) · 24h`

Surface counts:

- breaking: 12
- trending: 10
- assetPredictions: 6
- signals: 34

Asset labels:

- `BTC below $55K`
- `ETH below $1.5K`
- `SOL to $400`
- `XRP below $0.20`
- `DOGE to $0.16`
- `HYPE to $100`

Ticker label manual inspection:

- Weak ticker labels found by the public-QA heuristic: 0.

Link inspection:

- Bad Polymarket source URL count in story/API rows: 0.
- Missing generated story file count from story/API rows: 0.

## Story/API inventory inspection

File inspected:

- `/home/ubuntu/pmn/out/api/v1/stories.json`

Summary:

- Stories checked manually: 23.
- Generic/template-like story rows by QA markers: 4.
- Low-value/thin-liquidity public story rows: 1.
- Missing/invalid Polymarket source URLs: 0.
- Missing local generated story files: 0.

Remaining generic/template sample headlines:

- `On $20K flow, Donald Trump visit Oregon in 2026`
- `Robert F. Kennedy Jr. leave odds jump`
- `Trump sell 1-100 Gold Cards odds jump`
- `Mallory McMorrow winning the 2026 Michigan Democratic Primary odds fall 20 points to 9%`

Remaining low-value/thin-liquidity row:

```json
{
  "headline": "On $20K flow, Donald Trump visit Oregon in 2026",
  "volume": 20143.365963000004,
  "liquidity": 137.86331
}
```

This means the final cleanup materially improved the story/API inventory, but one stale/local oddity still leaks through.

## What changed in loop/infrastructure

### Stage 3–6: motion, evidence, event packets, scoring/routing

- Routing now includes a deterministic Hermes/editorial-attention layer on top of Python scores.
- Geopolitics, macro, AI/tech, and major asset-pricing markets receive stronger editorial consideration.
- Low-value novelty rows are penalized harder.
- This is still deterministic, but it better reflects the owner’s instruction that Python should not own placement alone.

### Stage 7–8: context before headline/story writing

- Article context is now built before the final headline/body pass in `jobs_gen2.py`.
- `article.py` now has `apply_article_context_editorial_pass(...)` and context-first headline logic.
- Research brief classification was fixed so geopolitical stories do not accidentally use company/valuation framing.
- Generic fallback story language was reduced.

### Stage 9: public QA

- Public QA now scores lead/ticker/asset rail/links/story URLs separately.
- Ticker labels are checked for excessive length/generic phrasing.
- Asset rail underpopulation threshold is stricter.
- Heavy generic story inventory is treated as a publish risk.

### Stage 10: publish/autonomy

- Cycle writes per-stage Markdown loop memory files to `docs/pmn_loop_memory/`.
- This gives every Hermes-relevant loop a small persistent MD trail for failures, feedback, and next-cycle memory.
- Publishing still runs safely in deterministic/no-Hermes mode. True LLM editorial ownership is not proven yet.

## What got better on the live site

- Public QA now passes: `safe_to_publish=yes`.
- Overall public QA score improved to `9.0`.
- Ticker/slider QA is now 10/10 by the automated rubric.
- Slider labels are shorter and more direct.
- Positive/negative moves now carry readable directional context in ticker context.
- Asset rail is no longer underpopulated; it has 6 rows.
- Asset rail contains major assets/tokens, including BTC, ETH, SOL, XRP, DOGE, HYPE.
- Lead remains a serious geopolitics story rather than a low-value novelty item.
- Polymarket source links are valid in inspected public story/API rows.
- Story URLs point to generated local story files.
- No browser console JavaScript errors appeared on localhost.

## What still fails or remains weak

- Story/API inventory still has 4 generic/template-like rows.
- Story/API inventory still has 1 low-value/thin-liquidity public row: `On $20K flow, Donald Trump visit Oregon in 2026`.
- Asset rail is populated, but rendered carousel duplication and `current price/current window/Current` phrasing still need polish.
- Some homepage rows still have weak category labels or awkward generated copy, e.g. `Misc / Will 7 rise`, `U.S. enacts AI safety bill before 2027?`, and SpaceX launch-count headlines that read too raw.
- True Hermes/LLM autonomy is still not proven: the system now has loop MD ledgers and deterministic editorial scoring, but there is not yet strong evidence of live LLM scoring/rewrite decisions with accepted token-ROI records.
- Heisenberg/long-window value still needs continued attention; this report verifies the current cycle keys exist, not that long-window external provider quality is perfect.
- The repo path is not a git repository from the shell view, which prevents normal git diff/stat verification.

## Ratings out of 10

### Backend: 8.5/10

Reasoning:

- Full test suite passes: 200/200.
- Production cycle exits successfully.
- Link/story-file checks pass.
- Loop memory and QA infrastructure are now wired.
- Remaining backend weakness is mostly autonomy/provider depth rather than basic runtime correctness.

### Frontend: 8.0/10

Reasoning:

- Homepage renders.
- Browser console has no JS errors.
- Lead/ticker/asset surfaces are populated and cleaner.
- Asset rail is much better.
- Remaining weakness: carousel repetition/current-label phrasing and some awkward homepage cards.

### Writing quality: 7.0/10

Reasoning:

- Major improvement: generic story rows dropped from 22 to 4.
- Lead/ticker copy improved a lot.
- Story pages are not yet Washington Post/editor-grade throughout.
- A few rows still feel like deterministic templates or raw market labels.

### Autonomy: 6.0/10

Reasoning:

- Per-loop MD memory now exists and updates.
- Public QA now gates more strongly.
- Deterministic Hermes-like editorial scoring exists.
- But true live Hermes/LLM editorial ownership, retry/rewrite loops, and token-ROI learning are not yet fully proven.

### Overall product: 8.0/10

Reasoning:

- PMN is now safe to publish by its automated public QA.
- The first page is much cleaner and more serious.
- Asset rail and ticker are significantly better.
- The project is still below the owner’s 9+/10 “premium newsroom intelligence” standard because story-page prose/autonomy remain incomplete.

## Top remaining issues

1. Remove or rewrite the final low-value/thin-liquidity story row: `On $20K flow, Donald Trump visit Oregon in 2026`.
2. Rewrite the 4 remaining generic/template-like story rows so second-page inventory stops triggering public QA warnings.
3. Polish asset-rail rendered presentation: avoid visible duplicate feeling, improve `current price/current window/Current` phrasing, and make current-price backfill rows visually distinct from movement rows.
4. Improve raw/misc generated labels, especially SpaceX launch-count rows and AI safety bill rows, so homepage cards read like editorial intelligence rather than transformed market strings.
5. Prove actual Hermes/LLM autonomy with accepted editorial decisions, retry/rewrite records, and token-ROI reporting; current implementation is still mostly deterministic fallback plus ledgers.

## Final verdict

PMN is live, tested, and currently passes public QA. The holy-grail feedback pass substantially improved the first-page product and reduced story/API generic leakage from 22 rows to 4 rows. The product is now safe to keep public, but it still needs another editorial-writing/autonomy pass before it fully matches the owner’s intended premium PMN standard.
