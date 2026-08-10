# PMN Logic Audit Remediation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task.

**Goal:** Convert the prior logic-audit feedback into a quality-preserving improvement path for PMN: make the app more genuinely editorial, better curated, better instrumented, and safer to publish without lowering public quality.

**Architecture:** Keep Python as the raw data and deterministic safety engine. Use Hermes/AI only at high-leverage editorial checkpoints: event understanding, candidate memo building, rewrite/self-review, and operator review. Do not replace working deterministic pieces with expensive opaque calls; instead wire the existing subsystems into the production cycle and enforce stronger gates.

**Tech Stack:** Python 3, SQLite, static JSON/HTML publishing, PMN orchestrator, systemd timer, existing tests under `tests/`, generated artifacts under `out/` and `stories/`.

---

## Current Context

Owner/audit source files:
- `/home/ubuntu/pmn/docs/OWNER_CORE.md`
- `/home/ubuntu/pmn/docs/OWNER_LOGIC_AUDIT_REQUEST.md`

Latest observed cycle evidence from `/home/ubuntu/pmn/out/jobs/latest_cycle.json`:
- Fetch/normalize works: 4,200 Polymarket raw records, 2,100 normalized.
- Heisenberg long-window check is available, but latest cycle found 0 long-window candidates.
- `curate.ranker_used` is still false.
- `publish_frontend.writer_mode` says `hermes_cli` and generated/rewrite budgets were used, but `token_roi.calls` is 0.
- Public QA returned 10/10, but the prior audit says QA may miss generic/template quality and logic-integration failures.
- Image generation is off (`max_image_generations: 0`) and must remain off unless the owner explicitly re-enables it.

Core audit diagnosis:
1. PMN works as a static publishing pipeline.
2. PMN does not yet consistently work as premium prediction-market news.
3. The main risk is not lack of code; it is disconnected logic: curation, writing, learning, token accounting, event thinking, and QA do not fully reinforce one another.

Quality-preserving rule:
- No change should increase output volume, token spend, or apparent intelligence unless it also improves source grounding, dedupe, editorial specificity, and QA pass/fail honesty.

---

## Non-Negotiable Guardrails

Before any implementation task:
1. Do not enable image generation.
2. Do not enable social posting.
3. Keep production refresh on the safe root `pmn-cycle.timer` path.
4. Prefer `PMN_HERMES_ENABLED=0` for production unless the task is explicitly about controlled Hermes editorial calls.
5. Every code change must add or update tests.
6. Every public-output change must be verified by:
   - `python3 -m unittest discover tests -v`
   - `python3 -m pmn.orchestrator.cli run-once`
   - `python3 -m pmn.orchestrator.cli public-qa`
   - inspect `out/frontend/v2/home.json`, `out/api/v1/*.json`, and at least one generated story page.
7. Do not declare success from `public_qa.score == 10.0` alone. Also manually/automatically check generic copy, duplicate clusters, source links, and token ROI instrumentation.

---

## Phase 0: Baseline Snapshot and Regression Harness

### Task 0.1: Capture a before-state report

**Objective:** Freeze the current state so improvements can be compared against reality, not vibes.

**Files:**
- Read: `/home/ubuntu/pmn/out/jobs/latest_cycle.json`
- Read: `/home/ubuntu/pmn/out/frontend/v2/home.json`
- Read: `/home/ubuntu/pmn/out/api/v1/stories.json`
- Read: `/home/ubuntu/pmn/out/operator/public_qa_latest.json`
- Create: `/home/ubuntu/pmn/out/operator/logic_audit_baseline_YYYYMMDD_HHMMSS.json`

**Steps:**
1. Count homepage lead, breaking, trending, asset rail, story URLs.
2. Count duplicate families by normalized topic/event/cluster.
3. Count generic phrases in homepage/story text.
4. Count missing source URLs and missing event/market IDs.
5. Record `ranker_used`, `writer_mode`, `story_generations`, `story_rewrites`, and `token_roi.calls`.

**Validation:**
- Baseline file exists.
- It clearly separates uptime/static publishing from premium-editorial quality.

### Task 0.2: Add a logic-audit regression test module

**Objective:** Make the prior feedback executable so future changes cannot quietly regress.

**Files:**
- Create: `tests/test_logic_audit_regressions.py`

**Test cases to add:**
1. Public homepage must not contain repeated generic headline phrases such as:
   - `reprices on prediction markets`
   - `draws fresh prediction-market interest`
   - `shifts on prediction-market repricing`
   - `PMN is flagging`
2. At least N of the top public stories must include a non-empty `sourceUrl` and source/event/market identity fields.
3. No homepage section may repeat the same normalized cluster more than the configured cap.
4. `token_roi.calls == 0` while `writer_mode == hermes_cli` and story generations occurred should be flagged as instrumentation failure.
5. Public QA must fail or warn when asset rail is underpopulated or duplicated.

**Validation command:**
```bash
cd /home/ubuntu/pmn
python3 -m unittest tests.test_logic_audit_regressions -v
```

Expected first result: some tests may fail. That is acceptable; this phase makes hidden feedback visible.

---

## Phase 1: Stop Parallel-Pipeline Confusion

### Task 1.1: Make the production entry path explicit

**Objective:** Ensure there is one clearly blessed production path: `pmn.orchestrator.runner.run_once()` through `pmn-cycle.timer`.

**Files likely to change:**
- `generate_real_pmn_data.py`
- `README.md`
- `docs/PMN_CURRENT_RUNTIME_AND_HERMES_AGENT_LOOPS.md` if present
- `tests/test_public_hard_reset.py` or a new `tests/test_entrypoint_contract.py`

**Implementation shape:**
1. Add a loud runtime warning if `generate_real_pmn_data.py` runs the legacy monolith path.
2. Default local/production docs to `python3 -m pmn.orchestrator.cli run-once`.
3. Keep legacy path only as an explicit fallback, not an accidental default.
4. Add a test asserting the documented production command uses the orchestrator path.

**Quality protection:**
- Do not delete the old path immediately; deprecate it behind an explicit flag.
- Compare generated `home.json` before/after to ensure no public section disappears.

---

## Phase 2: Make Curation Policy Actually Control the Product

### Task 2.1: Wire `curation.json` weights into layered scoring

**Objective:** Stop computing policy weights and then ignoring them.

**Files likely to change:**
- `pmn/curation/scoring.py`
- `pmn/curation/policy.py`
- `curation.json`
- `tests/test_headline_quality.py` or new `tests/test_curation_policy_effect.py`

**Implementation shape:**
1. Keep layered scores as the base.
2. Apply configured policy as controlled modifiers, not as a replacement.
3. Preserve `legacy_score` for diagnostics.
4. Store both `policy_adjusted_score` and `layered_score` in `decision_meta`.
5. Add tests where changing `serious_news_bonus`, `near_settled_penalty`, or source freshness changes final ordering.

**Quality protection:**
- Policy should never let obscure low-liquidity markets become hero solely from delta.
- Lead must still pass owner top-story criteria: importance, recognizability, volume/liquidity, and explainability.

### Task 2.2: Enforce topic/cluster caps across all homepage surfaces

**Objective:** Prevent Iran/Fed/Trump-visit-style floods without hiding useful related moves.

**Files likely to change:**
- `pmn/editorial/allocator.py`
- `pmn/curation/clustering.py`
- `pmn/features/cluster_features.py`
- `tests/test_public_surface_regressions.py`
- `tests/test_logic_audit_regressions.py`

**Implementation shape:**
1. Load topic/cluster caps from `curation.json`.
2. Apply caps to hero, live moves, belief shifts, story pages, API, and browse where appropriate.
3. Distinguish:
   - same exact market duplicate
   - same event with different branches
   - same broad topic but genuinely different news angle
4. Prefer the best representative per cluster by public score, volume, liquidity, freshness, and source grounding.
5. Add a `suppressed_duplicate_count` metric to the cycle output.

**Quality protection:**
- If suppressing duplicates leaves a section too small, leave it smaller or backfill from a different serious cluster; do not repeat weak variants.

---

## Phase 3: Make Story Intelligence Real but Controlled

### Task 3.1: Introduce a structured story packet before writing

**Objective:** Give every story enough context to explain the bet before any prose is generated.

**Files likely to change:**
- `pmn/reporter/article.py`
- `pmn/reporter/rule_based.py`
- `pmn/reporter/schema.py`
- `pmn/engine/event_thinking.py`
- `tests/test_article_packet.py`

**Packet fields required:**
- market question
- event ID/slug and market ID/slug
- exact source URL
- current probability
- previous probability
- move size/window
- volume/liquidity
- route/section
- cluster key
- why this matters in one structured sentence
- what outside context exists, with source links if checked
- caveat: market odds are not certainty

**Quality protection:**
- If outside context is missing, story must say only market-context facts. It must not fake causality.

### Task 3.2: Replace generic `why_it_matters` maps with evidence-based memos

**Objective:** Stop hard-coded keyword sentences from masquerading as analysis.

**Files likely to change:**
- `pmn/reporter/article.py`
- `pmn/reporter/rule_based.py`
- `pmn/publish/stories.py`
- `tests/test_headline_quality.py`
- `tests/test_article_packet.py`

**Implementation shape:**
1. Build the memo from the structured packet.
2. Use topic templates only as fallback framing, never as the whole explanation.
3. Require the copy to mention the actual outcome being priced.
4. Require direction, size, window, and why it matters.
5. Reject generic filler phrases.

**Quality protection:**
- Rule-based fallback must become better, not just more verbose.
- No unsupported causality such as “because X happened” unless X is in checked source context.

### Task 3.3: Add Hermes self-review as a gate, not a volume machine

**Objective:** Use Hermes where the owner wants intelligence, without lowering quality or exploding tokens.

**Files likely to change:**
- `pmn/reporter/hermes_engine.py`
- `pmn/reporter/quality_gate.py`
- `pmn/learning/token_roi.py`
- `pmn/operator/daily_report.py`
- `tests/test_operator_reporting.py`

**Implementation shape:**
1. Keep deterministic first draft.
2. Use Hermes only for the top few high-value candidates per cycle.
3. Ask Hermes for structured review output, not freeform replacement text:
   - `specificity_score`
   - `grounding_score`
   - `generic_copy_risk`
   - `unsupported_causality_risk`
   - `recommend_publish: yes/no`
   - `suggested_revision`
4. Accept revision only if it improves deterministic QA and remains grounded.
5. Log every call to `ai_decision_log` with input hash, output hash, token estimate, accepted/rejected, stage, and reason.

**Quality protection:**
- Hermes failure must degrade to deterministic output with a visible warning, not a fake `writer_mode: hermes_cli` success.
- If `PMN_HERMES_ENABLED=0`, reports should say “deterministic mode,” not imply AI writing happened.

---

## Phase 4: Close the Learning and Token-ROI Loop

### Task 4.1: Make token ROI honest

**Objective:** Fix the contradiction where story generations occur but ROI says zero calls.

**Files likely to change:**
- `pmn/learning/token_roi.py`
- `pmn/reporter/hermes_engine.py`
- `pmn/orchestrator/runner.py`
- `tests/test_operator_reporting.py`

**Implementation shape:**
1. Require all AI/Hermes calls to pass through one logging wrapper.
2. Record accepted/rejected decisions.
3. Record estimated cost/tokens.
4. If the writer mode reports Hermes usage but no token rows exist, public operator report must show `status: degraded`.

**Quality protection:**
- Token ROI is not a reason to publish weak AI output; it is a reason to learn which calls are worth spending.

### Task 4.2: Wire feedback/ranker training into a safe offline step

**Objective:** Move learning from “library code exists” to “production can consume verified weights.”

**Files likely to change:**
- `scripts/learning_cycle.py`
- `pmn/learning/train_ranker.py`
- `pmn/learning/ranker.py`
- `pmn/orchestrator/runner.py`
- `tests/test_operator_reporting.py`

**Implementation shape:**
1. Keep training offline or scheduled after publish, not inline before publish.
2. Produce `out/models/ranker_weights_candidate.json`.
3. Validate candidate weights against a holdout/baseline check.
4. Promote to `ranker_weights.json` only if public quality and dedupe improve.
5. Record `ranker_used: true` only when promoted non-fallback weights actually affected ranking.

**Quality protection:**
- The ranker must be constrained by editorial policy and source grounding. It cannot learn clickbait.

---

## Phase 5: Fix Event-Thinking Overwrite Risk

### Task 5.1: Change event thinking from overwrite to merge-with-provenance

**Objective:** Preserve better engine scoring and make event-thinking additions auditable.

**Files likely to change:**
- `pmn/engine/event_thinking.py`
- `pmn/orchestrator/runner.py`
- `tests/test_event_thinking.py`

**Implementation shape:**
1. Event-thinking may add fields such as `event_context`, `event_angle`, `event_route_suggestion`.
2. It must not blindly overwrite `route`, `headline`, `summary`, or scores after the engine phase.
3. If it changes a route, store:
   - previous route
   - new route
   - reason
   - confidence
   - source stage
4. Add a cycle metric: `event_thinking_overrides_count`.

**Quality protection:**
- If engine and event thinking disagree, prefer the route with stronger source grounding and public QA confidence.

---

## Phase 6: Strengthen Public QA so 10/10 Means Something

### Task 6.1: Add editorial-quality checks to public QA

**Objective:** Public QA should catch the exact issues the audit found.

**Files likely to change:**
- `pmn/operator/public_qa.py`
- `pmn/reporter/quality_gate.py`
- `tests/test_public_surface_regressions.py`
- `tests/test_logic_audit_regressions.py`

**Checks to add:**
1. Generic headline/body phrase detection.
2. Duplicate cluster/topic flooding.
3. Missing source/event/market identity.
4. Story pages with no real explanation of the bet.
5. Asset rail underpopulation or repeated same asset.
6. `writer_mode`/token ROI inconsistency.
7. Localhost URLs in public metadata.
8. Synthetic chart data presented as real.

**Quality protection:**
- Failing QA should not break the static site instantly; it should mark `safe_to_publish: no`, preserve the last known good payload when possible, and write an explicit operator report.

### Task 6.2: Add “premium score” separate from uptime score

**Objective:** Stop collapsing “site is up” and “site is premium” into one number.

**Files likely to change:**
- `pmn/operator/public_qa.py`
- `pmn/operator/daily_report.py`
- `tests/test_operator_reporting.py`

**Output fields:**
- `uptime_score`
- `data_pipeline_score`
- `source_grounding_score`
- `editorial_specificity_score`
- `dedupe_score`
- `asset_rail_score`
- `premium_public_score`
- `safe_to_publish`

**Quality protection:**
- A site can be safe to keep live as raw/static output while still failing premium editorial standard. Reports must say both truths.

---

## Phase 7: Clean Up Public Metadata and Story Lifecycle

### Task 7.1: Fix localhost/social-card metadata

**Objective:** Ensure generated story metadata points to the public PMN host or uses relative paths.

**Files likely to change:**
- `pmn/publish/stories.py`
- `pmn/publish/frontend.py`
- `tests/test_frontend_urls.py`

**Implementation shape:**
1. Add config value for public base URL.
2. Default to relative URLs if no public base URL is set.
3. Test that generated HTML contains no `127.0.0.1` or `localhost` public metadata.

**Quality protection:**
- Do not enable social posting; this is only metadata correctness.

### Task 7.2: Preserve story lifecycle and memory

**Objective:** Avoid deleting/regenerating all story pages in a way that erases editorial memory.

**Files likely to change:**
- `pmn/publish/stories.py`
- `pmn/reporter/lifecycle.py` if present
- `tests/test_gen4_lifecycle_budget.py`

**Implementation shape:**
1. Existing high-quality stories should be refreshed only when the underlying market move/context changes.
2. Store prior headline/body/source packet hashes.
3. Avoid rewriting a good story only because a cycle ran.
4. Use `carry_forward_memory` intentionally and report it clearly.

**Quality protection:**
- Story memory must not preserve stale facts. If probability/source data changed materially, refresh the story.

---

## Phase 8: Keep API/Commercial Scope Honest

### Task 8.1: Decide static API vs FastAPI now, not both-as-claims

**Objective:** Avoid claiming live auth/rate-limit/commercial API features if production serves static files.

**Files likely to change:**
- `README.md`
- `docs/*API*` if present
- `pmn/api/main.py`
- `pmn/operator/component_health.py`
- `tests/test_api_static_v2.py`

**Recommended near-term choice:**
- Keep static JSON API as the real public API for launch.
- Mark FastAPI/commercial auth/webhooks as future/private unless actually served.

**Quality protection:**
- Do not add operational complexity before the editorial product is solid.

---

## Phase 9: Verification and Release Gate

### Task 9.1: Run full verification after each phase

**Commands:**
```bash
cd /home/ubuntu/pmn
python3 -m unittest discover tests -v
python3 -m pmn.orchestrator.cli run-once
python3 -m pmn.orchestrator.cli public-qa
python3 -m pmn.orchestrator.cli operator-report
```

**Artifact checks:**
```bash
cd /home/ubuntu/pmn
python3 - <<'PY'
import json
home=json.load(open('out/frontend/v2/home.json'))
cycle=json.load(open('out/jobs/latest_cycle.json'))
print('lead:', home.get('lead', {}).get('headline'))
print('breaking:', len(home.get('breaking', [])))
print('trending:', len(home.get('trending', [])))
print('assets:', len(home.get('assetPredictions', [])))
print('ranker_used:', cycle.get('results', {}).get('curate', {}).get('ranker_used'))
print('writer_mode:', cycle.get('results', {}).get('publish_frontend', {}).get('writer_mode'))
print('token_roi:', cycle.get('results', {}).get('token_roi', {}))
print('qa:', cycle.get('results', {}).get('public_qa', {}))
PY
```

**Manual/public checks:**
1. Homepage lead is actually newsworthy.
2. Biggest belief shifts are not duplicates.
3. Asset rail has real asset-pricing signals, not random finance/politics.
4. Story page explains the bet first.
5. Polymarket button opens the correct source.
6. No story text pretends to know causality not in evidence.
7. Public metadata does not point to localhost.

---

## Recommended Execution Order

1. Phase 0: Baseline + regression tests.
2. Phase 6: Stronger public QA first, so quality cannot go down silently.
3. Phase 2: Curation policy + dedupe, because this directly improves homepage quality.
4. Phase 3: Story packet + evidence-based writing, because this addresses the core “premium news” gap.
5. Phase 4: Token ROI + learning loop, because this makes AI spend honest and improvable.
6. Phase 5: Event-thinking merge/provenance, because it protects the engine from being overwritten.
7. Phase 1: Entrypoint cleanup, because it prevents future confusion.
8. Phase 7: Metadata/lifecycle cleanup.
9. Phase 8: API/commercial truth-in-docs.

Reason for this order:
- Put QA and regression gates first.
- Fix what readers see next: dedupe, ranking, writing, links.
- Then improve intelligence/learning behind the scenes.
- Avoid making the app more complex before public quality is protected.

---

## Definition of Done

PMN is “better without quality going down” only when all are true:

1. Public QA has separate uptime and premium-editorial scoring.
2. Generic/template copy is blocked or warned.
3. Duplicate cluster floods are blocked.
4. Top story is important, grounded, and understandable.
5. Story pages explain the bet and the move, not just display numbers.
6. Polymarket source links are preserved across homepage, story pages, and APIs.
7. Token ROI reflects actual Hermes/AI calls, or reports deterministic mode honestly.
8. `ranker_used` is true only when real promoted weights affected ranking.
9. No public metadata points to localhost.
10. Images remain off unless owner explicitly re-enables them.
11. Full tests pass and one orchestrator cycle completes.
12. Operator report clearly says whether the site is safe to keep live and whether it meets the premium PMN standard.

---

## High-Level Principle

Do not chase “more AI” or “more features.” The owner’s feedback says PMN needs better logic integration. The winning path is:

Raw Polymarket data -> real movement evidence -> event-aware grouping -> disciplined curation -> grounded story packet -> controlled Hermes review -> strict public QA -> honest operator report -> learning loop.

That makes the project stronger without lowering quality.
