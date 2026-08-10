# PMN Final Verification and Rating Report — 2026-06-14T11:23:39Z

## 0. Scope and source-of-truth files read

Before finalizing this report I re-read the required owner/context documents from disk:

1. `/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_SCOPE_CHANGE_PLAN_20260613.md`
2. `/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_MEGA_RESPONSE_20260614.md`
3. `/home/ubuntu/pmn/docs/PMN_OWNER_FEEDBACK_MEGA_SCOPE_AND_ANSWERS_20260614.md`
4. `/home/ubuntu/pmn/docs/PMN_RUNTIME_QA_REPORT_20260614.md`
5. `/home/ubuntu/pmn/docs/PMN_RUNTIME_FIX_REPORT_20260614.md`
6. `/home/ubuntu/pmn/docs/PMN_IMPLEMENTATION_COMPLETION_REPORT_20260613.md`

Those documents define the owner intent: PMN should not be only a scraper; it should be a serious prediction-market newsroom where Python collects/normalizes/stores the truth, and Hermes/AI or a standards-based fallback reviews loops, protects quality, writes better context, reports honestly, and avoids low-value/public junk.

This report covers the completion pass that was interrupted and then resumed. In the resumed phase I did not redo implementation blindly. I inspected the repo/runtime state after the last run, re-ran verification commands where safe, inspected outputs and rendered pages, and wrote this final report.

## 1. Exact files changed in this completion pass

There is no `.git` directory in `/home/ubuntu/pmn`, so I could not use `git diff` as the source of truth. I verified the repo is not a git repository with:

```bash
git -C /home/ubuntu/pmn rev-parse --show-toplevel
# fatal: not a git repository (or any of the parent directories): .git
```

The code/test files changed during the implementation part of this completion pass were:

1. `/home/ubuntu/pmn/pmn/publish/frontend.py`
   - Added a public-story activity gate for homepage/story surfaces.
   - Added volume/liquidity helper logic.
   - Excluded thin volume or thin liquidity story cards from public homepage/signal surfaces.
   - Changed `signals` and `windowSections` in `home.json` to use public-quality homepage/signal items instead of the full broader story universe.
   - Preserved asset rail and finance section generation from the broader item pool so the asset rail still has fallback coverage when available.

2. `/home/ubuntu/pmn/pmn/operator/public_qa.py`
   - Added story/API payload QA, not just homepage QA.
   - Added checks for low-value/thin-liquidity published stories.
   - Added checks for generic/template-like story copy.
   - Added public homepage/signal activity-floor warnings.
   - Added asset-rail underpopulation warning.
   - Merged story-page warnings into `run_public_qa` output and into the overall QA score/safe-to-publish result.

3. `/home/ubuntu/pmn/tests/test_public_hard_reset.py`
   - Added regression coverage proving thin low-volume/thin-liquidity public story cards are excluded from homepage surfaces while high-value markets remain public.

4. `/home/ubuntu/pmn/tests/test_operator_reporting.py`
   - Added regression coverage for story/API QA warnings.
   - Added regression coverage proving `run_public_qa` merges story-page warnings into the latest public QA report.

5. This final report file:
   - `/home/ubuntu/pmn/docs/PMN_FINAL_VERIFICATION_AND_RATING_REPORT_20260614T112339Z.md`

No additional code was changed after the context-compression resume. The resumed work was inspection, verification, and reporting only.

## 2. Tests run and result

### 2.1 Full unit test suite

Command run from `/home/ubuntu/pmn`:

```bash
python3 -m unittest discover tests -v
```

Result:

- `Ran 198 tests in 7.046s`
- `OK`

Important coverage included in that passing suite:

- Polymarket identity preservation and market/event linking.
- Storage/snapshot behavior.
- Heisenberg provider and long-window movement behavior.
- Movement policy thresholds.
- Event thinking and branch-specific labeling.
- Frontend URL/story URL correctness.
- Public hard-reset rules.
- Public QA/operator reporting tests.
- Story-page regression tests.
- Standards-doc existence/required sections.

### 2.2 Public QA command

Command run from `/home/ubuntu/pmn`:

```bash
python3 -m pmn.orchestrator.cli public-qa
```

Result:

```json
{
  "status": "fail",
  "safe_to_publish": "no",
  "score": 8.5,
  "items_checked": 53,
  "lead_headline": "US-Iran nuclear deal odds jump",
  "warnings": [
    "Asset predictions rail is underpopulated; owner expects broader asset coverage when qualifying Polymarket asset markets exist",
    "Published story/API inventory still contains low-value or thin-liquidity story rows: 1",
    "Published story/API inventory still contains generic/template-like story copy: 31"
  ],
  "surface_counts": {
    "breaking": 12,
    "trending": 8,
    "assetPredictions": 1,
    "signals": 31
  },
  "stories_checked": 31
}
```

Interpretation: QA is doing its job and refusing to call the product premium/safe. The homepage activity cleanup improved public signal quality, but story-page writing is still below the owner standard.

### 2.3 Operator report command

Command run from `/home/ubuntu/pmn`:

```bash
sudo bash -lc 'set -a; . /etc/pmn/pmn.env; set +a; cd /home/ubuntu/pmn; sudo -E -u ubuntu /usr/bin/python3 -m pmn.orchestrator.cli operator-report'
```

Result files:

- `/home/ubuntu/pmn/out/operator/reports/latest_daily_operator_report.md`
- `/home/ubuntu/pmn/out/operator/reports/daily_operator_report_20260614T112127182527Z.md`
- `/home/ubuntu/pmn/out/hermes/reports/latest_operator_report.md`
- `/home/ubuntu/pmn/out/hermes/reports/operator_report_20260614T112127182527Z.md`

Latest operator report status:

- `status: failed`
- `safe_to_publish: no`
- `public_quality_score: 8.5`
- `current_lead: US-Iran nuclear deal odds jump`
- `failed_components: public_qa`

## 3. Runtime/system verification

### 3.1 Latest systemd cycle

Latest cycle file inspected:

- `/home/ubuntu/pmn/out/jobs/latest_cycle.json`

Latest cycle timestamp:

- `2026-06-14T09:12:42.069247Z`

The last systemd PMN cycle completed successfully before the resume:

- `pmn-cycle.service`: inactive/dead after successful run
- Exit status: `0/SUCCESS`
- CPU time: `3min 9.317s`
- Triggered by active `pmn-cycle.timer`

Current systemd status inspected:

- `pmn-cycle.timer`: active/waiting, next trigger at `2026-06-14 13:06:46 UTC`
- `pmn-cycle.service`: inactive/dead after success
- `pmn-web.service`: active/running
- `pmn-web.service` command: `/usr/bin/python3 -m http.server 80 --bind ::`

### 3.2 HTTP/public website checks

Commands run:

```bash
curl -I --max-time 10 http://localhost/
curl -I --max-time 10 http://13.201.88.249/
curl -I --max-time 10 http://localhost/out/frontend/v2/home.json
```

Results:

- `http://localhost/`: HTTP 200 OK
- `http://13.201.88.249/`: HTTP 200 OK
- `http://localhost/out/frontend/v2/home.json`: HTTP 200 OK
- `home.json` content length: `731845` bytes
- `home.json` last modified: `Sun, 14 Jun 2026 09:12:37 GMT`

### 3.3 Browser/manual frontend check

Browser loaded:

- `http://localhost/`

Observed homepage state:

- Page title: `PMN | Probability news before the headline`
- Top story rendered: `US-Iran nuclear deal odds jump`
- Top story shows: `61% -> 79%`, `+18 pts`, `24h window`, World category.
- Asset rail rendered with one row: `BTC below $55K` downside risk.
- Biggest belief shifts rendered with 31 filtered public signals after cleanup.
- Low-volume `$45/$100/$2K` junk was removed from `signals`/main public filtered pool after the activity gate, but some ticker text still uses less-polished labels because ticker copy is not yet fully story-quality rewritten.
- Browser console: no JS errors and no console messages.

Story page clicked from the homepage top story:

- URL: `stories/us-iran-nuclear-deal-before-2027.html`
- Story page rendered successfully.
- Open-on-Polymarket CTA is present.
- Article sources are present.
- However, the story page still contains category/template leakage: the nuclear deal story says coverage is clustering around `valuation expectations` and `investor appetite around the company`, which is wrong for a geopolitics/nuclear deal story. This is a material writing-quality failure.

## 4. Latest backend/output verification

### 4.1 Latest cycle stage summary

From `/home/ubuntu/pmn/out/jobs/latest_cycle.json`:

- Fetch:
  - Polymarket status: `ok`
  - Raw count: `5000`

- Normalize:
  - Total normalized: `2500`
  - Skipped: `0`
  - Source counts: `polymarket: 2500`

- Event thinking:
  - Enabled: `true`
  - Events: `2500`
  - Packets: `250`
  - Publishable packets: `250`
  - Signals enriched: `5312`
  - Families: world 62, politics 116, finance 40, asset_pricing 10, sports 21, culture 1
  - Routes: homepage_story 178, finance_section 40, asset_rail 10, api_only 22

- Movement detection:
  - Delta signals: `1151`
  - New volume signals: `0`

- Heisenberg long-window layer:
  - Enabled: `true`
  - Provider: `heisenberg`
  - Heisenberg available: `true`
  - Markets checked: `10`
  - Candidates: `0`
  - Windows: `3d`, `7d`, `10d`, `15d`, `21d`, `30d`
  - Movement evidence written: `0`

- Publish frontend:
  - `home.json`: `/home/ubuntu/pmn/out/frontend/v2/home.json`
  - Story pages: `28`
  - Stories persisted: `28`
  - Markets in frontend: `2605`
  - Variants generated: `24`
  - Variants selected: `2`
  - Quality failures: `0`
  - Writer mode: `hermes_cli`
  - Story rewrites used: `2/2`
  - Story rewrite denials due to budget exhaustion: `3`

### 4.2 Database state

There is a small `/home/ubuntu/pmn/pmn.db`, but the active live DB appears to be:

- `/home/ubuntu/pmn/pmn-live.db`
- Size: `620290048` bytes

Counts inspected in `/home/ubuntu/pmn/pmn-live.db`:

- `markets`: 2605
- `market_snapshots`: 962362
- `event_markets`: 2503
- `events`: 573
- `market_tokens`: 2503
- `signals`: 21288
- `stories`: 67
- `movement_evidence`: 2
- `ai_decision_log`: 0
- `source_health`: 1

Important note: component health currently reports `PMN_DB_PATH: None` even though the live data is clearly in `pmn-live.db`. That should be cleaned up so operator reports do not confuse the owner/operator about which DB is authoritative.

### 4.3 Homepage payload state

From `/home/ubuntu/pmn/out/frontend/v2/home.json`:

- Lead: `US-Iran nuclear deal odds jump`
- Lead source URL: `https://polymarket.com/event/us-iran-nuclear-deal-before-2027`
- Lead story URL: `stories/us-iran-nuclear-deal-before-2027.html`
- Lead market ID: `polymarket:us-iran-nuclear-deal-before-2027`
- Lead event slug: `us-iran-nuclear-deal-before-2027`
- Lead movement: `61% -> 79%`, `+18 pts`, `24h`
- Breaking rows: `12`
- Trending rows: `8`
- Asset predictions: `1`
- Signals: `31`
- Public low-activity homepage/signal rows after cleanup: `0`

This is materially better than before the activity gate. The first page is now less polluted by very thin public cards. However, asset rail breadth and second-page copy still fail premium PMN standard.

### 4.4 API/story payload state

From `/home/ubuntu/pmn/out/api/v1/stories.json`:

- Story/API rows checked by public QA: `31`
- Generic/template-like story rows detected: `31`
- Low-value/thin-liquidity story rows detected: `1`

Example problematic story rows detected:

- `On $20K flow, Donald Trump visit Oregon in 2026` with only `$20K` 24h volume and `~$138` liquidity.
- `the U.S. invade Iran before 2027 crosses to 26% after a 10-point move`
- `On $601K flow, Ukraine agree to cede territory to Russia before 2027`
- `Paramount close Warner Bros. acquisition by end of 2026 crosses to 80% after a 23-point move`
- `On $71K flow, Robert F. Kennedy Jr. leave the Trump administration before 2027`

The story API is still too template-heavy and not yet an editorial-quality newsroom output.

## 5. What is now working

1. Polymarket-only launch source is working.
   - Latest fetch pulled 5000 Polymarket raw records.
   - Latest normalization produced 2500 normalized records.

2. Market/event identity preservation is working at the storage/code level.
   - Tests cover market/event tokens and links.
   - Live DB has `event_markets`, `events`, and `market_tokens` populated.

3. SQLite live history is substantial.
   - `market_snapshots`: 962,362 rows in `pmn-live.db`.
   - Signals and stories are persisted.

4. Event thinking layer is active.
   - Latest cycle: 2500 events, 250 packets, 250 publishable packets, 5312 signals enriched.

5. Heisenberg is now available in runtime.
   - Latest cycle reports `heisenberg_available: true`.
   - Provider: `heisenberg`.
   - Token exists in `/etc/pmn/pmn.env`.

6. Public first-page activity gate is working.
   - Low-volume/thin-liquidity public homepage/signal rows are filtered out from the main public signal pool.
   - Regression test added and passing.
   - Latest payload has zero low-activity public homepage/signal rows by the new floor.

7. Public QA now checks more than the homepage.
   - It inspects story/API inventory for low-value and generic/template story risks.
   - It correctly marks the system `safe_to_publish: no` instead of pretending everything is premium.

8. Website uptime is working.
   - Root web service is active.
   - Local HTTP and public IPv4 HTTP both return 200.
   - Browser rendering succeeds without JS console errors.

9. Operator reports are being generated.
   - Latest operator report is present under both `out/operator/reports` and `out/hermes/reports`.

10. Unit tests are green.
   - 198 tests passed.

## 6. What is only partially working

1. Hermes/AI autonomy is only partially working.
   - Runtime env has `PMN_HERMES_ENABLED=1` and writer mode reports `hermes_cli`.
   - But token ROI report shows `calls: 0`, `accepted_decisions: 0`, and `No AI/Hermes decisions were logged`.
   - So the current evidence does not prove the full desired Hermes self-review/self-improvement loop is actually operating deeply.

2. Heisenberg integration is available but not yet producing long-window public value in this cycle.
   - Available: yes.
   - Markets checked: 10.
   - Candidates: 0.
   - Signals: 0.
   - Movement evidence written this cycle: 0.
   - This is better than unavailable, but the long-window discovery loop still needs tuning/verification over more cycles.

3. First page is materially improved, but not perfect.
   - Lead is sensible and high-importance.
   - Public low-activity homepage junk is filtered.
   - But asset rail is underpopulated and some ticker/filter labels are still not editorially polished enough.

4. Story pages exist and render, but story writing quality is still weak.
   - Story pages have source CTAs and article/source sections.
   - But all 31 story/API rows were flagged for generic/template-like copy.
   - Manual top-story page inspection found category leakage into a geopolitics story.

5. Runtime reporting exists but DB config reporting is confusing.
   - `pmn-live.db` appears to be the real live DB.
   - Component health reports `PMN_DB_PATH: None`.
   - `/home/ubuntu/pmn/pmn.db` exists but contains zero key rows, which can confuse operators.

6. Token-budget behavior exists but is still blunt.
   - Story rewrite budget worked and prevented unlimited calls.
   - However, three story rewrites were denied due to cycle budget exhaustion, leaving weaker copy live.

## 7. What is still broken, weak, or uncertain

1. Public QA is failing.
   - Latest score: 8.5.
   - `safe_to_publish: no`.
   - Failed component: `public_qa`.

2. Second-page writing quality is below owner standard.
   - Generic/template-like copy detected in 31/31 story/API rows.
   - Manual story page inspection confirmed wrong context language in the top Iran nuclear deal story.

3. Asset rail is underpopulated.
   - Only one asset prediction row is public: BTC downside.
   - Owner expects broader asset coverage when real qualifying asset markets exist.

4. AI/Hermes decision logging and token ROI are not proven.
   - Token ROI: 0 calls, 0 accepted decisions.
   - This means the desired self-prompting, self-reviewing, token-ROI learning layer is still not verifiably complete.

5. Heisenberg long-window layer is available but not producing candidates/signals in the latest cycle.
   - This may be correct for the current candidate set, but the owner specifically cares about 7d/15d/21d/30d intelligence, so it needs continued observation and likely candidate tuning.

6. Runtime config still says `PMN_HERMES_ENABLED=1`.
   - This may be intended now, but earlier runtime safety docs recommended `PMN_HERMES_ENABLED=0` during token-sensitive production fallback.
   - If token budget is constrained, this is a risk.

7. The repo has no git metadata.
   - That makes exact diff/revert/change audit harder.
   - I can list changed files by known edits/mtimes, but I cannot provide a formal git diff.

## 8. Ratings out of 10

### Backend: 8.0 / 10

Why:

- Polymarket fetch/normalize/storage/event thinking are functioning.
- Live DB has substantial snapshots and identity tables.
- Heisenberg is available.
- Unit tests are green.

Deductions:

- Long-window Heisenberg path produced no candidates/signals this cycle.
- DB path/runtime reporting is confusing.
- AI decision log is empty.

### Frontend: 7.0 / 10

Why:

- Site is up locally and publicly.
- Homepage renders correctly with no JS console errors.
- Lead is sensible.
- Public low-activity cards were reduced/filtered.

Deductions:

- Asset rail is underpopulated.
- Some ticker/filter labels remain unpolished.
- Story pages render but include weak/wrong copy.

### Runtime autonomy: 6.5 / 10

Why:

- Systemd timer/web service are active.
- Cycle runs to completion.
- Operator reports and public QA are generated.
- Budget gates exist.

Deductions:

- Public QA is failing.
- Token ROI/AI decision logging shows zero calls/accepted decisions.
- The desired full Hermes self-review/self-improvement loop is not yet proven.
- Runtime DB config reporting is unclear.

### Writing quality: 5.5 / 10

Why:

- Homepage lead and many first-page headlines are more readable than raw market questions.
- Some story structure exists: source contract, market context, sources, Polymarket CTA.

Deductions:

- 31/31 story/API rows are flagged as generic/template-like.
- Manual top story page has category leakage: geopolitics story mentions valuation expectations/investor appetite around a company.
- One low-value/thin-liquidity story remains in story/API inventory.
- This is not yet the owner’s desired 9/10 premium newsroom writing.

### Overall product readiness: 6.8 / 10

Why:

- The product is live, fetching, normalizing, storing, scoring, publishing, and reporting.
- It is operationally much more than a scraper.
- First-page public signal quality improved during this pass.

Deductions:

- It is not safe to call premium/public-ready because public QA fails.
- Story writing remains the main blocker.
- AI/autonomy loop is not verifiably delivering token-logged editorial decisions.
- Asset rail and long-window intelligence need follow-up.

## 9. Top remaining risks

1. Story-page writing quality remains below PMN standard: generic/template copy appears in 31/31 checked story/API rows, and manual inspection found category leakage in the top Iran nuclear deal story.
2. Public QA currently fails with `safe_to_publish: no`; component health marks `public_qa` as failed.
3. Hermes/AI autonomy is not yet proven by logs: token ROI shows zero calls and zero accepted decisions despite `writer_mode: hermes_cli`.
4. Asset predictions rail is underpopulated with only one public asset row.
5. Heisenberg is available but latest long-window scan produced zero candidates/signals/evidence, so 7d/15d/21d/30d intelligence still needs tuning and observation.

## 10. Next most valuable actions

1. Fix story-page/article writer templates so category-specific research context cannot leak finance/company wording into geopolitics, politics, sports, or culture stories.
2. Add a story-quality hard gate that blocks or demotes any story row with generic phrases, category leakage, or low-liquidity low-value conditions before it reaches `stories.json`.
3. Make Hermes decision logging explicit: every AI/Hermes write/rewrite/review should produce a compact `ai_decision_log` row with stage, input hash, accepted/rejected status, estimated tokens, and score lift.
4. Improve asset rail selection and discovery: verify real BTC/ETH/SOL/XRP/oil/gold/major-stock price-target markets and backfill from qualified windows without filling it with general finance/IPO items.
5. Clarify runtime DB configuration: set/report the authoritative live DB path (`pmn-live.db`) so component health, operators, and future scripts do not inspect the empty `pmn.db` by mistake.
6. Tune Heisenberg candidate selection and budget so a small number of high-value 7d/15d/21d/30d candidates are checked each cycle and movement evidence is written when meaningful.
7. Decide production token mode explicitly: if conserving tokens, set/verify `PMN_HERMES_ENABLED=0`; if spending tokens for quality, require logged AI decisions and enforce a per-cycle budget/report.

## 11. Final verdict

PMN is operational and the first-page public signal layer improved during this pass. The backend/runtime foundation is real: fetch, normalize, event thinking, movement detection, publishing, systemd, HTTP serving, and reporting all work. However, the product is not yet at the owner’s desired premium 9/10 newsroom standard. The biggest blocker is second-page writing quality and unproven Hermes/AI autonomy. The correct final status is: working but not premium-ready; public QA intentionally fails until story writing and asset/AI-autonomy gaps are fixed.
