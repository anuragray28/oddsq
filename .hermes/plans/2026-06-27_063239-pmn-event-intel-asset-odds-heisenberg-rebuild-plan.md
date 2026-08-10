# PMN Event-Intel, Asset Odds, and Heisenberg Rebuild Execution Plan

> **For Hermes:** Use this plan as the source-of-truth execution notebook before changing PMN again. Implement task-by-task with TDD and verification. Do not treat this as a summary; treat it as the build map.

**Created:** 2026-06-27T06:35:31.740654Z

**Goal:** Rebuild PMN so it is an event-aware prediction-market intelligence product: it scans Polymarket events/markets, uses Heisenberg intelligently for the first historical bootstrap and later incremental checks, builds real event-level stories from market movement, fills Asset Odds with crypto/commodities/macro/finance event intelligence, and publishes only qualifying 1h / 8h / 24h / 7d / 30d movement — never generic `current` filler.

**Architecture:** Python remains the raw-data and deterministic evidence engine. Heisenberg supplies missing historical probability evidence when local history is not enough, especially during the first bootstrap. Hermes/AI is the editor-in-chief and event-intel reasoner: it should read compact event packets, infer the story across branches, select the best branch/market, and produce sharp headlines/small briefs, not consume raw 2,500-market dumps or fabricate data.

**Tech Stack:** Python, SQLite, Polymarket Gamma API, Heisenberg semantic/candlestick APIs, PMN orchestrator jobs, static frontend JSON/HTML, deterministic public QA, Hermes editorial review.

---

## 0. Owner Direction Captured Exactly Into Product Requirements

This plan is based on the latest owner correction. The key correction is not just “fix an empty rail.” The product direction is:

1. PMN is pure prediction-market intelligence, not generic news and not a dashboard dump.
2. The core unit is the Polymarket **event**, not an isolated market row.
3. A Polymarket event often contains many branches/markets, e.g. WTI above/below many price levels, Fed rate-cut bands, BTC price bands.
4. The useful story often comes from comparing all branches inside the event:
   - WTI above $95 collapsed.
   - WTI above $90 collapsed.
   - WTI below $65 rose.
   - Therefore the event-level story is not “one market moved,” it is “oil upside repriced down / downside risk rose.”
5. Asset Odds means the PMN homepage section that should cover asset and macro-finance intelligence from Polymarket Finance/Crypto/etc.; it does **not** mean a separate arbitrary finance block.
6. Asset Odds should include, when qualifying:
   - BTC
   - ETH
   - XRP
   - SOL
   - DOGE
   - WTI crude/oil
   - gold
   - silver
   - Fed rate-cut/rate-band intelligence
   - OpenAI / Anthropic / major AI valuation or IPO-adjacent pricing when it is real market-intel
   - other asset/macro instruments if the event tells a reader-useful story
7. Asset Odds must not be empty when qualifying events exist.
8. Asset Odds must not be filled with generic `current market pricing` rows.
9. A first bootstrap can use Heisenberg heavily, but later cycles should not waste queries by rechecking full history for every old market.
10. Market age must gate windows:
    - if a market is not 30 days old, do not ask for 30d history.
    - if not 7 days old, do not ask for 7d history.
    - if not 24h old, do not ask for 24h history.
    - if not 8h old, do not ask for 8h history.
    - if not 1h old, do not ask for 1h history.
11. Use Polymarket market metadata (`createdAt`, `startDate`, event metadata) to decide market age before querying Heisenberg.
12. First run: bootstrap historical baselines from Heisenberg or source cached fields.
13. Later runs: compare current probability to stored baselines/current state, only backfill new markets or missing windows.
14. The AI role is to make sense of compact event packets, not to write long articles for everything.
15. PMN should write sharper headlines and small explanatory copy: “what moved, how much, in which window, why it matters.”
16. Top story, Biggest Belief Shifts, Asset Odds, story pages, and Polymarket buttons all need to be grounded in the exact source event/market URL.
17. The current state is not acceptable if 1h/8h/30d are empty without proof that no qualifying events exist.
18. The current state is not acceptable if Asset Odds is empty while Polymarket Finance/Crypto events contain big repricing.

---

## 1. Translation of Owner Examples Into Concrete Product Behavior

### 1.1 WTI crude example

Owner observed a Polymarket Finance event like: “What will WTI crude oil hit in June 2026?” with many branches:

- below / above price bands
- above $95 down heavily
- above $90 down heavily
- above $80 down heavily
- below $65 up

The product should not publish four disconnected cards. It should create one event-level Asset Odds intelligence card:

**Possible card:** `WTI crude upside odds collapse as sub-$65 risk rises`

**Required evidence inside card / story packet:**

- event title
- winning branch used for CTA/source link
- supporting branches and their movements
- window used, preferably 24h or 7d unless a sharper 1h/8h move dominates
- current probability / prior probability / delta for the selected branch
- brief explanation: “Oil traders repriced the June range lower across multiple strike bands.”

### 1.2 Fed rate-cut example

Owner observed “How many Fed rate cuts in 2026?” with branches:

- 0 bps up dramatically
- 25 bps down
- 50 bps down
- 75 bps down

The product should identify the event-level story:

**Possible card:** `No-cut 2026 Fed path jumps as rate-cut bands fade`

This belongs in Asset Odds / macro-finance intelligence, even though it is not an “asset” in the narrow crypto sense. It is exactly PMN’s intel product.

### 1.3 BTC weekly example

Owner observed a BTC event like “BTC above ___ on June 27?” with many bands:

- BTC above 54k near certainty
- BTC above 56k near certainty
- BTC above 58k strong
- BTC above 60k down dramatically

The product should infer:

**Possible card:** `BTC $60K weekly upside reprices lower while lower bands hold`

This is not a generic BTC row. It is event-level option-strip interpretation.

---

## 2. Product Contract: Official Windows and Suggested Movement Thresholds

The official windows remain:

1. `1h`
2. `8h`
3. `24h`
4. `7d`
5. `30d`

The owner suggested thinking in tiers:

- 1h: minimum around 5 points
- 8h: around 7 points
- 24h: around 10–14 points
- 7d: around 14–19 points
- 30d: 19+ points

### 2.1 Proposed precise threshold table

| Window | Market age required | Minimum delta | Preferred context | Notes |
|---|---:|---:|---|---|
| 1h | >= 1h | >= 5 pts | shock / live move | Must have enough activity/liquidity, avoid low-value spam |
| 8h | >= 8h | >= 7 pts | intraday repricing | Use Heisenberg or stored baseline; local maturity should not block first bootstrap |
| 24h | >= 24h | >= 10 pts | daily move | Strong home-page candidate if event important |
| 7d | >= 7d | >= 14 pts | weekly conviction shift | Great for Asset Odds and Biggest Belief Shifts |
| 30d | >= 30d | >= 19 pts | monthly regime shift | Must not outrank fresh important shorter-window stories solely due to size |

### 2.2 Important distinction

A market can qualify in multiple windows. PMN should not blindly publish duplicates. It should:

1. compute all qualifying windows;
2. choose a dominant window per event story;
3. store supporting windows;
4. publish one event-level card when multiple branches/windows say the same thing;
5. optionally show supporting window chips or details on the story page.

---

## 3. Current Failure Diagnosis To Preserve

These are the failures discovered before this plan and must not be forgotten:

1. `Asset Odds` became empty after removing current filler. This is correct as a safety move but unacceptable as final product.
2. Polymarket Finance/Crypto events contain asset-intel moves that PMN is not surfacing.
3. Backend window coverage exists, but public website does not reflect it.
4. 8h coverage was tiny because the system was relying too much on local history maturity.
5. The owner does not want local history maturity to block first-run historical scan; Heisenberg should solve that.
6. The manual shell did not have Heisenberg token available; production may have different env. This must be made explicit and verifiable.
7. The previous allocator dropped `asset_rail`/`finance_section` buckets or did not populate them correctly.
8. Current tests include stale expectations, including current snapshot fallback and story URL behavior. Tests need to be realigned to the new product contract.
9. Public QA failed mainly because Asset Odds was underpopulated.
10. Full cycle run was killed before completion; we need a safe staged runbook.

---

## 4. High-Level New Architecture

### 4.1 Fetch layer

Fetch raw Polymarket events and markets. No AI here. Required:

- event_id
- event_slug
- event_title
- event URL
- market_id
- market_slug
- condition_id
- token IDs
- question
- branch label
- category/tag, especially Finance/Crypto
- startDate / createdAt
- active/closed/archived flags
- volume/liquidity
- cached one-week / one-month changes if available

### 4.2 Normalize/storage layer

Store market and event identity first-class. No source identity should be lost.

### 4.3 Bootstrap history layer

First run should:

1. identify eligible windows based on market age;
2. query Heisenberg only for eligible windows;
3. store baselines and window evidence;
4. write a scan ledger with checked/skipped reasons;
5. never say “no move” unless checked.

### 4.4 Incremental refresh layer

Later runs should:

1. fetch current Polymarket state;
2. compare against stored baselines for 1h/8h/24h/7d/30d;
3. update baselines as rolling windows expire;
4. only ask Heisenberg for new markets, missing baselines, or audit repair.

### 4.5 Event-intel layer

Group markets into events and infer the story across branches.

### 4.6 AI/Hermes layer

AI receives compact event packets like:

- event title
- branches sorted by movement
- strongest up/down branch
- volume/liquidity
- window evidence
- category
- proposed product surface

AI outputs:

- event narrative type
- best branch for CTA
- headline
- one-sentence brief
- why reader should care
- surface route
- confidence
- fallback reason if no publish

### 4.7 Frontend publication layer

Homepage sections must reflect product surfaces:

- Top Story
- Biggest Belief Shifts
- Asset Odds
- window shelves: 1h, 8h, 24h, 7d, 30d
- story pages / source CTA

---
## 5. Component-by-Component Change Plan

### 5.1. Source Fetch

**File:** `/home/ubuntu/pmn/pmn/collectors/polymarket.py`

**Goal:** Fetch event and market raw payloads, including category/tag and start metadata.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.2. Snapshot Normalization

**File:** `/home/ubuntu/pmn/pmn/storage/snapshots.py`

**Goal:** Persist first-class market/event metadata and cached Polymarket movement fields.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.3. DB Schema

**File:** `/home/ubuntu/pmn/pmn/storage/db.py`

**Goal:** Add/verify event baseline tables, window baselines, bootstrap status, and scan ledger columns.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.4. Heisenberg Client

**File:** `/home/ubuntu/pmn/pmn/history/heisenberg.py`

**Goal:** Resolve token IDs and fetch candlestick/history rows for eligible windows only.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.5. History Provider

**File:** `/home/ubuntu/pmn/pmn/history/provider.py`

**Goal:** Prefer Heisenberg for bootstrap; use local/current-state deltas after baselines exist.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.6. Heisenberg Moves

**File:** `/home/ubuntu/pmn/pmn/history/heisenberg_moves.py`

**Goal:** Scan official windows and produce evidence with provider and coverage.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.7. Market Intel Lifecycle

**File:** `/home/ubuntu/pmn/pmn/market_intel/lifecycle.py`

**Goal:** Checked-or-skipped proof for every market/window, including age gates and bootstrap/incremental modes.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.8. Delta Engine

**File:** `/home/ubuntu/pmn/pmn/signals/delta.py`

**Goal:** Official-window delta computation and threshold integration.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.9. Movement Policy

**File:** `/home/ubuntu/pmn/pmn/editorial/movement_policy.py`

**Goal:** Owner-approved thresholds: 5/7/10/14/19 with activity gates.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.10. Event Thinking

**File:** `/home/ubuntu/pmn/pmn/engine/event_thinking.py`

**Goal:** Build event packets and route asset/macro/crypto event intelligence.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.11. Allocator

**File:** `/home/ubuntu/pmn/pmn/editorial/allocator.py`

**Goal:** Return explicit asset_odds / finance-event buckets and avoid dropping qualifying rows.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.12. Frontend Publisher

**File:** `/home/ubuntu/pmn/pmn/publish/frontend.py`

**Goal:** Render Asset Odds from event intelligence, no current filler, official windows only.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.13. Static API Publisher

**File:** `/home/ubuntu/pmn/pmn/publish/api_static.py`

**Goal:** Expose evidence, event packet, source URL, and dominant/supporting windows.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.14. Story Pages

**File:** `/home/ubuntu/pmn/pmn/publish/stories.py`

**Goal:** Render compact intelligence memo with exact event/market CTA.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.15. Public QA

**File:** `/home/ubuntu/pmn/pmn/operator/public_qa.py`

**Goal:** Fail when Asset Odds empty despite qualifying asset events; verify no current filler.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.16. Operator Report

**File:** `/home/ubuntu/pmn/pmn/operator/daily_report.py`

**Goal:** Report Heisenberg availability, checked/skipped coverage, asset event counts, token spend.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.17. Orchestrator Runner

**File:** `/home/ubuntu/pmn/pmn/orchestrator/runner.py`

**Goal:** Run bootstrap and incremental modes safely, persist partial progress.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.18. Frontend JS

**File:** `/home/ubuntu/pmn/assets/app.js`

**Goal:** Render Asset Odds, window filters, source buttons, cache-busted payloads.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

### 5.19. Frontend CSS

**File:** `/home/ubuntu/pmn/assets/styles.css`

**Goal:** Make Asset Odds and window sections polished and non-shabby.

**Required changes:**

1. Add tests that reproduce the current failure for this component.
2. Implement only the minimum change required for the new event-intel contract.
3. Preserve source/event/market identity.
4. Preserve source URLs; never invent Polymarket URLs.
5. Emit machine-readable evidence so public QA can prove the website is correct.
6. Verify this component independently before integrating it into the cycle.

**Acceptance criteria:**

- Evidence is deterministic and inspectable.
- Component output can be traced back to exact Polymarket event/market.
- Official windows are used consistently.
- Empty public output is explained by checked/skipped proof, not silent filtering.

---

## 6. Detailed Phase Plan

The implementation must be done in phases. Do not jump straight to a full production cycle.

### Phase 0 — Freeze Current Contract

- [ ] 0.1 Write this plan into repo
- [ ] 0.2 Record current broken counts for Asset Odds and window shelves
- [ ] 0.3 Back up DB and public artifacts
- [ ] 0.4 Do not run mutating fixes until tests are written

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 1 — Define Product Contract in Code

- [ ] 1.1 Create official window constants
- [ ] 1.2 Create threshold constants
- [ ] 1.3 Create asset/macro taxonomy
- [ ] 1.4 Document finance means Polymarket Finance/Crypto event-intel feeding Asset Odds

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 2 — Fix Heisenberg Availability and Environment Truth

- [ ] 2.1 Add command/report to check effective env for shell and systemd separately
- [ ] 2.2 Expose HEISENBERG_AVAILABLE in lifecycle report
- [ ] 2.3 Do not claim Heisenberg used unless provider returns token-available true in the actual run

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 3 — Market Age Gating

- [ ] 3.1 Use Polymarket createdAt/startDate before querying history
- [ ] 3.2 Skip impossible windows with too_young
- [ ] 3.3 Store next eligibility time
- [ ] 3.4 Avoid wasting Heisenberg queries

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 4 — First Bootstrap Historical Baselines

- [ ] 4.1 For eligible markets/windows, query Heisenberg once
- [ ] 4.2 Store baseline probability at window start
- [ ] 4.3 Store provider and evidence timestamp
- [ ] 4.4 Persist failures and retry policy

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 5 — Incremental Refresh Logic

- [ ] 5.1 Fetch current probabilities only
- [ ] 5.2 Compare to stored baselines
- [ ] 5.3 Roll baselines forward as windows age
- [ ] 5.4 Only backfill new/missing markets

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 6 — Event Packet Builder

- [ ] 6.1 Group all markets by event_id/event_slug
- [ ] 6.2 Sort branches by movement
- [ ] 6.3 Identify upside/downside/range repricing
- [ ] 6.4 Create compact packet for AI

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 7 — Asset Odds Taxonomy

- [ ] 7.1 Include crypto assets
- [ ] 7.2 Include commodities
- [ ] 7.3 Include macro rate events
- [ ] 7.4 Include AI/tech valuation only when event-intel worthy
- [ ] 7.5 Exclude current filler and low-value noise

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 8 — AI Event-Intel Reasoner

- [ ] 8.1 Use AI on compact packets only
- [ ] 8.2 Ask for headline/brief/dominant branch/supporting branches
- [ ] 8.3 Reject unsupported causality
- [ ] 8.4 Store AI decision JSON

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 9 — Allocator and Surface Routing

- [ ] 9.1 Return explicit asset_odds bucket
- [ ] 9.2 Return biggest_belief_shifts bucket
- [ ] 9.3 Return window shelves
- [ ] 9.4 Do not drop finance/asset event packets

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 10 — Frontend Rendering

- [ ] 10.1 Render Asset Odds with polished cards
- [ ] 10.2 Render official window shelves only
- [ ] 10.3 No empty sections without explanation
- [ ] 10.4 Open Polymarket button clean and obvious

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 11 — Story Pages

- [ ] 11.1 Compact intelligence memo
- [ ] 11.2 Exact source contract and event CTA
- [ ] 11.3 Supporting branches visible
- [ ] 11.4 No long generic article padding

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 12 — Public QA

- [ ] 12.1 Fail if Asset Odds empty while qualifying events exist
- [ ] 12.2 Fail if current filler appears
- [ ] 12.3 Fail if Heisenberg unavailable but report claims used
- [ ] 12.4 Fail if 1h/8h/24h/7d/30d coverage is silent

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 13 — Token/API Accounting

- [ ] 13.1 Count Heisenberg calls
- [ ] 13.2 Count AI packet calls
- [ ] 13.3 Count story generation/rewrite calls
- [ ] 13.4 Separate image spend from text spend

**Verification:** Write or run a targeted test for this phase before moving on.

### Phase 14 — Production Runbook

- [ ] 14.1 Run bootstrap in bounded batches
- [ ] 14.2 Publish after QA only
- [ ] 14.3 Report counts and safe_to_publish
- [ ] 14.4 Keep static site alive on failure

**Verification:** Write or run a targeted test for this phase before moving on.

---

## 7. Data Model Plan

### 7.1 Tables to verify or add

#### `markets`
Must contain:

- `market_id`
- `source`
- `source_market_id`
- `slug`
- `question`
- `category`
- `url`
- `event_id`
- `event_slug`
- `event_title`
- `condition_id`
- `yes_token_id`
- `no_token_id`
- `market_created_at`
- `market_start_date`
- `market_end_date`
- `active`
- `closed`
- `archived`
- `accepting_orders`
- `source_one_week_price_change`
- `source_one_month_price_change`
- `source_volume_1wk`
- `source_volume_1mo`

#### New or verified `market_window_baselines`
Purpose: store historical baseline per market/window so later runs do not re-query Heisenberg.

Columns:

- `market_id`
- `window`
- `baseline_at`
- `baseline_probability`
- `provider`
- `provider_request_id`
- `coverage_ratio`
- `created_at`
- `updated_at`
- `expires_at`
- `source_raw_json`

#### New or verified `event_intel_packets`
Purpose: compact event-level branch movement evidence.

Columns:

- `event_id`
- `event_slug`
- `event_title`
- `category`
- `dominant_window`
- `dominant_market_id`
- `dominant_branch_label`
- `dominant_delta_points`
- `supporting_markets_json`
- `asset_class`
- `intel_story_type`
- `ai_summary_json`
- `route`
- `safe_to_publish`
- `created_at`
- `updated_at`

#### `market_window_scan_ledger`
Keep and improve.

Each row must answer:

- Was market/window eligible?
- Why or why not?
- Was it checked?
- Which provider?
- What current/prior probability?
- What delta?
- Was it a candidate?
- Was it published?

---

## 8. Asset Odds Intelligence Taxonomy

Asset Odds should be renamed internally as `asset_odds` or `asset_intel`, but frontend label can remain “Asset Odds.”

### 8.1 Include classes

| Class | Examples | Event story pattern |
|---|---|---|
| Crypto price bands | BTC, ETH, SOL, XRP, DOGE | upside/downside band repricing |
| Commodities | WTI, Brent, oil, gold, silver, natural gas | range repricing / downside risk / breakout odds |
| Macro rates | Fed cuts, no cuts, bps bands | policy path repricing |
| Major AI/tech valuation | OpenAI, Anthropic, Nvidia/Tesla if market-price-like | valuation/IPO/market-cap expectation repricing |
| Index targets | S&P 500, Nasdaq if Polymarket has such events | index risk repricing |

### 8.2 Exclude or heavily demote

- generic company-status with no pricing story
- acquisition rumors unless market-moving and liquid
- FDV/airdrop noise
- gas/gwei rows
- Gold Card political products
- generic “largest company” races unless event packet shows a useful market-cap story
- near-settled 99/1 markets unless the movement is fresh and meaningful
- “current market pricing” fallback rows

### 8.3 Asset Odds card schema

Each card should contain:

- `assetLabel`: e.g. `WTI crude`, `BTC`, `Fed cuts`, `Gold`
- `headline`: event-level story
- `dominantWindow`: one of 1h/8h/24h/7d/30d
- `currentProbability`
- `previousProbability`
- `deltaPoints`
- `sourceUrl`
- `eventUrl`
- `marketUrl`
- `supportingBranches`: compact list
- `aiBrief`: one sentence
- `confidence`
- `provider`: Heisenberg/local/cached field

---

## 9. AI Prompt Contract for Event Packets

AI should not receive raw dumps. It should receive one compact event packet at a time.

### 9.1 Input packet

```json
{
  "event_title": "What will WTI crude oil hit in June 2026?",
  "event_slug": "wti-crude-june-2026",
  "category": "Finance",
  "candidate_surface": "asset_odds",
  "windows": ["1h", "8h", "24h", "7d", "30d"],
  "branches": [
    {
      "market_id": "...",
      "branch_label": "Above $95",
      "window": "7d",
      "current_probability": 12,
      "previous_probability": 86,
      "delta_points": -74,
      "volume": 123456,
      "liquidity": 45678,
      "source_url": "https://polymarket.com/event/..."
    }
  ]
}
```

### 9.2 Output packet

```json
{
  "publish": true,
  "surface": "asset_odds",
  "headline": "WTI crude upside odds collapse as sub-$65 risk rises",
  "brief": "Polymarket traders repriced the June oil range lower across multiple WTI strike bands.",
  "dominant_market_id": "...",
  "supporting_market_ids": ["..."],
  "story_type": "range_repricing",
  "confidence": 0.86,
  "no_publish_reason": null
}
```

### 9.3 AI must never invent

- cause
- external news
- URLs
- token IDs
- “insider” language
- source claims not in packet

---

## 10. Heisenberg Query Strategy

### 10.1 First bootstrap

For every active Polymarket market:

1. read market age from `market_start_date` / `market_created_at`;
2. decide eligible windows;
3. if baseline missing for eligible window, query Heisenberg;
4. store baseline and evidence;
5. mark checked/skipped in ledger.

### 10.2 Query avoidance

Do not query Heisenberg when:

- market too young for window;
- market closed/archived;
- baseline already exists and is still valid;
- current probability did not change enough to make recheck useful;
- event/market is low-activity and not in bootstrap priority batch unless owner requests exhaustive full bootstrap.

### 10.3 Later cycles

1. Fetch current Polymarket snapshot.
2. Compare current vs stored baseline for each window.
3. If window baseline expired, roll baseline forward from stored snapshots or query only that market/window.
4. Query new markets only.
5. Query missing evidence only.

---

## 11. Test Plan

Every code phase needs tests first. Use `python3 -m unittest`, not pytest unless already adopted.

### 11.1 New targeted tests

- `tests/test_asset_odds_event_intel.py`
- `tests/test_heisenberg_bootstrap_incremental.py`
- `tests/test_event_packet_builder.py`
- `tests/test_official_window_thresholds.py`
- `tests/test_public_asset_odds_surface.py`
- `tests/test_public_qa_asset_odds.py`

### 11.2 Must-have test cases

1. WTI multi-branch event produces one asset odds card.
2. Fed cuts event produces one macro asset odds card.
3. BTC band event produces one crypto asset odds card.
4. Market younger than 30d skips 30d without Heisenberg query.
5. Market older than 30d with no baseline gets Heisenberg query.
6. Second run with baseline does not query Heisenberg again.
7. Asset Odds never emits `current market pricing`.
8. Asset Odds fails QA if zero while qualifying events exist.
9. 1h threshold is 5 points.
10. 8h threshold is 7 points.
11. 24h threshold is 10 points.
12. 7d threshold is 14 points.
13. 30d threshold is 19 points.
14. Event packet preserves event ID, event slug, market ID, token IDs, source URL.
15. Public homepage has official window sections only.
16. Public QA reports checked/skipped counts for every window.

---

## 12. Execution Order With Exact Commands

### 12.1 Before code

```bash
cd /home/ubuntu/pmn
python3 -m unittest tests.test_public_surface_regressions -v
python3 -m unittest tests.test_market_intel_lifecycle -v
python3 -m unittest tests.test_history_window_moves -v
```

### 12.2 After each component

Run only targeted tests for changed file.

### 12.3 Before publishing

```bash
cd /home/ubuntu/pmn
python3 -m unittest discover tests -v
python3 -m pmn.orchestrator.cli public-qa
```

### 12.4 Safe production refresh

```bash
cd /home/ubuntu/pmn
python3 -m pmn.orchestrator.cli run-once
python3 -m pmn.orchestrator.cli public-qa
python3 -m pmn.orchestrator.cli operator-report
```

Do not claim success unless:

- run completes;
- public QA passes or failures are intentionally accepted and explained;
- homepage JSON shows non-empty Asset Odds when qualifying events exist;
- rendered website confirms visible Asset Odds cards;
- no `current market pricing` text is visible;
- Heisenberg availability matches actual run environment.

---

## 13. Public QA Acceptance Criteria

Final public QA must require:

1. `assetPredictions` >= 4 when qualifying asset events exist.
2. `assetPredictions` may be 0 only if coverage report proves no qualifying asset events.
3. `finance_section` should not be a hidden/dropped bucket; it should feed Asset Odds or a clearly named Market Intel section.
4. No public row contains `current market pricing`.
5. Every visible row has:
   - sourceUrl
   - marketId
   - eventSlug/eventId where available
   - window
   - current/probability
   - previous/probability
   - delta
   - provider/evidence where possible
6. Window sections are only official windows.
7. Empty window sections display “No qualifying checked moves” only if checked/skipped ledger proves it.
8. `safe_to_publish` is no if Asset Odds is empty while Polymarket Finance/Crypto evidence exists.

---

## 14. UI Plan

### 14.1 Asset Odds visual behavior

Asset Odds should feel like a premium intelligence strip:

- card title: asset/story headline
- chip: `24h +12 pts`, `7d -18 pts`, etc.
- subtext: one-sentence event interpretation
- branch context: “Selected branch: WTI above $90”
- source CTA: “Open on Polymarket”
- supporting branch hint: “Also: above $95 -74 pts, below $65 +5 pts”

### 14.2 Avoid shabby vertical stacking

If many cards:

- use compact grid or horizontal rail
- one card per asset/event family
- no duplicated rows
- show “View all asset moves” if more than first screen

### 14.3 Window shelves

Window shelves should show:

- 1h: live shock
- 8h: intraday repricing
- 24h: daily move
- 7d: weekly conviction shift
- 30d: monthly regime shift

If empty, say:

- “No qualifying checked 8h asset/event moves in this refresh”

Not:

- blank space
- hidden rows
- generic fallback

---

## 15. Open Questions To Resolve During Execution

1. Should Asset Odds include Fed rate-cut events under the visible label `Asset Odds`, or should frontend label become `Asset & Macro Odds`?
2. Should 30d rows appear in Asset Odds if they are the only qualifying asset move, or should Asset Odds prefer 24h/7d and put 30d in Biggest Belief Shifts?
3. Should we keep one hero image for the top story only? Owner said that is fine, but image generation remains off unless explicitly re-enabled.
4. Should first bootstrap be exhaustive for all active markets or batched by priority to avoid Heisenberg overuse?
5. What exact Heisenberg token/env path should production and manual shell share?

---

## 16. Definition of Done

This project is done only when:

1. first bootstrap has run or resume-safe batches are complete;
2. Heisenberg availability is true in the actual run or degradation is explicit;
3. every eligible market/window is checked or skipped with a reason;
4. Asset Odds is populated from real event-intel moves;
5. no public `current` filler exists;
6. PMN can explain WTI/Fed/BTC event examples as event-level stories;
7. public QA passes 9/10 owner gates;
8. rendered website visibly shows polished Asset Odds and official windows;
9. operator report lists token/API/Heisenberg usage;
10. future 4h cycle does not redo the entire historical bootstrap unnecessarily.

---

## 17. Exhaustive Bite-Sized Task Index

This appendix intentionally expands the work into small tasks so implementation cannot skip hidden steps.

### 17.1. Contract and constants

#### Task 1.1: Implement and verify official windows

**Objective:** Make `official windows` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 1.2: Implement and verify threshold table

**Objective:** Make `threshold table` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 1.3: Implement and verify asset taxonomy

**Objective:** Make `asset taxonomy` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 1.4: Implement and verify macro taxonomy

**Objective:** Make `macro taxonomy` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 1.5: Implement and verify surface names

**Objective:** Make `surface names` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 1.6: Implement and verify no-current rule

**Objective:** Make `no-current rule` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 1.7: Implement and verify event-first rule

**Objective:** Make `event-first rule` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 1.8: Implement and verify Heisenberg availability truth

**Objective:** Make `Heisenberg availability truth` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.2. Storage and identity

#### Task 2.1: Implement and verify market metadata columns

**Objective:** Make `market metadata columns` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 2.2: Implement and verify event metadata columns

**Objective:** Make `event metadata columns` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 2.3: Implement and verify token IDs

**Objective:** Make `token IDs` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 2.4: Implement and verify baseline table

**Objective:** Make `baseline table` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 2.5: Implement and verify event packet table

**Objective:** Make `event packet table` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 2.6: Implement and verify scan ledger fields

**Objective:** Make `scan ledger fields` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 2.7: Implement and verify raw JSON fallback

**Objective:** Make `raw JSON fallback` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 2.8: Implement and verify migration tests

**Objective:** Make `migration tests` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.3. Heisenberg bootstrap

#### Task 3.1: Implement and verify env detection

**Objective:** Make `env detection` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 3.2: Implement and verify market-age gate

**Objective:** Make `market-age gate` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 3.3: Implement and verify eligible-window list

**Objective:** Make `eligible-window list` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 3.4: Implement and verify query planner

**Objective:** Make `query planner` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 3.5: Implement and verify candlestick fetch

**Objective:** Make `candlestick fetch` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 3.6: Implement and verify baseline persistence

**Objective:** Make `baseline persistence` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 3.7: Implement and verify skip reason persistence

**Objective:** Make `skip reason persistence` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 3.8: Implement and verify usage accounting

**Objective:** Make `usage accounting` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.4. Incremental refresh

#### Task 4.1: Implement and verify current snapshot fetch

**Objective:** Make `current snapshot fetch` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 4.2: Implement and verify baseline compare

**Objective:** Make `baseline compare` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 4.3: Implement and verify rolling baseline expiry

**Objective:** Make `rolling baseline expiry` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 4.4: Implement and verify new market detection

**Objective:** Make `new market detection` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 4.5: Implement and verify missing evidence repair

**Objective:** Make `missing evidence repair` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 4.6: Implement and verify query avoidance

**Objective:** Make `query avoidance` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 4.7: Implement and verify state report

**Objective:** Make `state report` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 4.8: Implement and verify recovery after killed run

**Objective:** Make `recovery after killed run` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.5. Event intelligence

#### Task 5.1: Implement and verify group branches

**Objective:** Make `group branches` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 5.2: Implement and verify label branches

**Objective:** Make `label branches` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 5.3: Implement and verify detect range repricing

**Objective:** Make `detect range repricing` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 5.4: Implement and verify detect upside collapse

**Objective:** Make `detect upside collapse` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 5.5: Implement and verify detect downside rise

**Objective:** Make `detect downside rise` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 5.6: Implement and verify detect rate-path repricing

**Objective:** Make `detect rate-path repricing` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 5.7: Implement and verify select dominant branch

**Objective:** Make `select dominant branch` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 5.8: Implement and verify select supporting branches

**Objective:** Make `select supporting branches` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.6. Asset Odds

#### Task 6.1: Implement and verify BTC card

**Objective:** Make `BTC card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.2: Implement and verify ETH card

**Objective:** Make `ETH card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.3: Implement and verify SOL card

**Objective:** Make `SOL card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.4: Implement and verify XRP card

**Objective:** Make `XRP card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.5: Implement and verify DOGE card

**Objective:** Make `DOGE card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.6: Implement and verify WTI/oil card

**Objective:** Make `WTI/oil card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.7: Implement and verify gold card

**Objective:** Make `gold card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.8: Implement and verify silver card

**Objective:** Make `silver card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.9: Implement and verify Fed cuts card

**Objective:** Make `Fed cuts card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.10: Implement and verify OpenAI/Anthropic valuation card

**Objective:** Make `OpenAI/Anthropic valuation card` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.11: Implement and verify dedupe per event

**Objective:** Make `dedupe per event` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 6.12: Implement and verify no current filler

**Objective:** Make `no current filler` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.7. Allocator

#### Task 7.1: Implement and verify read decision_json event_route

**Objective:** Make `read decision_json event_route` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 7.2: Implement and verify asset_odds bucket

**Objective:** Make `asset_odds bucket` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 7.3: Implement and verify finance_event bucket

**Objective:** Make `finance_event bucket` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 7.4: Implement and verify do not drop trackable asset intel

**Objective:** Make `do not drop trackable asset intel` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 7.5: Implement and verify respect quality gates

**Objective:** Make `respect quality gates` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 7.6: Implement and verify dedupe market/event

**Objective:** Make `dedupe market/event` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 7.7: Implement and verify preserve source URL

**Objective:** Make `preserve source URL` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 7.8: Implement and verify surface count report

**Objective:** Make `surface count report` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.8. Frontend

#### Task 8.1: Implement and verify asset card schema

**Objective:** Make `asset card schema` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 8.2: Implement and verify window section schema

**Objective:** Make `window section schema` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 8.3: Implement and verify empty state text

**Objective:** Make `empty state text` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 8.4: Implement and verify CTA button

**Objective:** Make `CTA button` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 8.5: Implement and verify supporting branches

**Objective:** Make `supporting branches` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 8.6: Implement and verify responsive layout

**Objective:** Make `responsive layout` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 8.7: Implement and verify cache busting

**Objective:** Make `cache busting` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 8.8: Implement and verify visual QA

**Objective:** Make `visual QA` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.9. Public QA

#### Task 9.1: Implement and verify asset empty fail

**Objective:** Make `asset empty fail` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 9.2: Implement and verify current text fail

**Objective:** Make `current text fail` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 9.3: Implement and verify window coverage warnings

**Objective:** Make `window coverage warnings` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 9.4: Implement and verify Heisenberg env mismatch fail

**Objective:** Make `Heisenberg env mismatch fail` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 9.5: Implement and verify source URL fail

**Objective:** Make `source URL fail` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 9.6: Implement and verify event ID warnings

**Objective:** Make `event ID warnings` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 9.7: Implement and verify rendered count checks

**Objective:** Make `rendered count checks` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 9.8: Implement and verify operator JSON

**Objective:** Make `operator JSON` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

### 17.10. Runbook

#### Task 10.1: Implement and verify backup

**Objective:** Make `backup` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 10.2: Implement and verify targeted tests

**Objective:** Make `targeted tests` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 10.3: Implement and verify full tests

**Objective:** Make `full tests` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 10.4: Implement and verify bootstrap batch

**Objective:** Make `bootstrap batch` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 10.5: Implement and verify publish

**Objective:** Make `publish` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 10.6: Implement and verify public QA

**Objective:** Make `public QA` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 10.7: Implement and verify browser QA

**Objective:** Make `browser QA` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

#### Task 10.8: Implement and verify operator report

**Objective:** Make `operator report` explicit, tested, and visible in the PMN pipeline.

**Steps:**

1. Write a failing unittest that proves current behavior is missing or wrong.
2. Run the targeted unittest and confirm it fails for the expected reason.
3. Implement the minimum code change in the relevant component.
4. Run the targeted unittest and confirm it passes.
5. Run adjacent regression tests for the component.
6. Add a line to operator/public QA output if this behavior affects publication trust.
7. Confirm generated frontend/API payload exposes or records this behavior.
8. Do not move to the next task if output can silently fail.

**Expected artifact:** A deterministic test plus a machine-readable field or public payload effect.

---

## 18. Notes for Future Hermes

- The owner is not asking for generic finance news. The owner is describing Polymarket Finance/Crypto event intelligence.
- Do not over-index on words like “article.” The desired output is compact, sharp intel: headline + small explanation + source button.
- Do not argue that local history is needed for first run. First run is exactly why Heisenberg exists.
- Do not waste Heisenberg queries on too-young markets.
- Do not keep rechecking full history every 4h after baselines exist.
- Do not hide empty Asset Odds behind passing uptime checks.
- If Heisenberg token is missing in the active shell, say it plainly and fix env/profile/run context before claiming Heisenberg was used.
- The owner accepts text token spend for curation/headlines; image generation remains limited/off except one top-story image if explicitly configured.
- Public output must be premium. Empty rails, blank sections, and generic copy are product failures, not minor warnings.

---

## 19. First Implementation Sprint Checklist

When execution begins, do these first:

1. Restore/confirm Heisenberg env for the actual run context.
2. Add `market_window_baselines` schema and tests.
3. Add official threshold tests: 5/7/10/14/19.
4. Add event-packet builder tests using WTI/Fed/BTC examples.
5. Add Asset Odds public QA test: qualifying event => non-empty Asset Odds.
6. Fix allocator so asset/macro event packets are not dropped.
7. Fix frontend so Asset Odds renders event-level story cards.
8. Run targeted tests.
9. Run a bounded bootstrap on a small fixture or 20 real high-priority markets.
10. Inspect payload manually before production full run.

---

## 20. Short Version of the Strategy

PMN should become:

> “Polymarket events go in; checked movement evidence comes from Heisenberg/baselines; event-level intelligence comes out; Asset Odds and top stories explain the market’s repricing in human language with exact Polymarket buttons.”

Not:

> “A list of isolated markets, empty windows, stale current rows, and unexplained missing coverage.”
