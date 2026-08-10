# PMN Biggest Belief Shifts Core Logic Strengthening Plan

> **For Hermes:** This is a low-token/no-LLM implementation plan. Do not spend GPT/Hermes calls to decide market truth. Use deterministic SQL, local snapshots, Polymarket cached fields, bounded Heisenberg calls, and regression tests.

**Goal:** Make Biggest Belief Shifts a trustworthy official-window market-intelligence surface: every row must prove current Polymarket price, prior price, window, provider, detected time, activity/liquidity gates, and public/API consistency.

**Architecture:** Build one canonical deterministic `belief_shift_candidates` selector shared by homepage `breaking`/Biggest Belief Shifts, `windowSections`, `intel-feed`, and `live-moves`. Local snapshots answer short windows where local prior coverage exists; Polymarket cached fields and bounded Heisenberg answer 7d/30d until local history matures. The frontend must never reconstruct belief shifts from stale all-time signal history.

**Tech Stack:** Python, SQLite, `python3 -m unittest`, Polymarket Gamma metadata/cached changes, Heisenberg only via bounded provider calls, static JSON/API publishers.

---

## Current evidence from code/DB scan

No high GPT/model calls were used for this scan; evidence came from local code and SQLite/artifacts.

### Current artifacts

- `out/frontend/v2/home.json` generated at `2026-06-28T07:46:08Z`:
  - `breaking`: 348
  - `assetPredictions`: 13
  - `windowSections`: `1h=210`, `8h=26`, `24h=88`, `7d=24`, `30d=1`
- `out/api/v1/live-moves.json`: `liveMoves=0`
- `out/api/v1/intel-feed.json`: `signals=1452`

### Current DB/history facts

- Local snapshot span: `2026-06-07T06:28:09Z` to `2026-06-28T11:17:29Z` (~21 days).
- Latest local prior availability from current latest snapshots:
  - `1h`: 93 / 2667 markets = 3.49%
  - `8h`: 484 / 2667 = 18.15%
  - `24h`: 2548 / 2667 = 95.54%
  - `7d`: 2293 / 2667 = 85.98%
  - `30d`: 0 / 2667 = 0% local support
  - `90d`: 0 / 2667 = 0% local support
- Latest lifecycle coverage artifact says:
  - `1h` checked 91/2667 = 3.41%
  - `8h` checked 111/2667 = 4.16%
  - `24h` checked 2570/2667 = 96.36%
  - `7d` checked 2489/2667 = 93.33%
  - `30d` checked 2153/2227 = 96.68%, mostly `polymarket_cached_fields`

### Root cause findings

1. `signals` is an accumulated historical table, not a current-cycle candidate table.
2. `pmn/publish/frontend.py::_section_top_items()` filters by `window` and sorts by delta/editorial score, but does not filter by current cycle/detected_at/provider coverage. This is why a visible `1h` shelf can contain rows detected on June 7/8/11.
3. `job_publish_frontend_gen2()` queries all historical signals matching gates and sends them to `publish_frontend_v2()`. It does not define a cycle-scoped Biggest Belief Shifts table.
4. Frontend `breaking` is rebuilt by `_sanitize_public_payload()` from public signal fallback pools, while API `live-moves.json` is published from `allocated.get("live_moves", [])`.
5. `allocate_sections()` currently returns `live_moves=0` on the same routed set where the frontend later shows `breaking=348`; therefore homepage/API disagree by design, not by data absence.
6. `detect_and_upsert_signals()` and `compute_all_deltas()` include many non-official windows (`5m`, `15m`, `3h`, `4h`, `6h`, `3d`, `10d`, `14d`, `15d`, `21d`), while the public product contract is only `1h/8h/24h/7d/30d`.
7. `job_detect_heisenberg_long_window_signals()` checks a bounded market set but returned 0 candidates in latest finished cycle, while lifecycle/window coverage later uses cached Polymarket fields for 7d/30d. These are two separate truth paths and should be reconciled.
8. There is no current 90d / 3-month support in local snapshots or official public code. Local history cannot prove 90d, and official windows do not include it.

---

## Correct product meaning for Biggest Belief Shifts

Biggest Belief Shifts should not mean “all historic rows that once had a 1h/8h window.”

It should mean:

1. PMN fetched current Polymarket market state.
2. For each active market and official window, PMN either checked it or recorded a skip reason.
3. If checked, PMN has:
   - current probability
   - previous probability
   - delta points
   - window
   - provider: `local`, `polymarket_cached_fields`, or `heisenberg`
   - observed/current timestamp
   - prior timestamp or source field timestamp where available
   - detected_at/current cycle timestamp
   - activity/liquidity gates
4. PMN ranks the biggest qualifying shifts for the current refresh, not stale all-time rows.
5. Homepage and API read the same selector output.

---

## Implementation tasks

### Task 1: Add a deterministic belief-shift selector module

**Objective:** Create one canonical selector for Biggest Belief Shifts and API live moves.

**Create:** `pmn/editorial/belief_shifts.py`

**Responsibilities:**

- Input: SQLite connection and optional `cycle_started_at` / `latest_snapshot_max_obs`.
- Output: list of canonical dict rows.
- Only official windows: `1h`, `8h`, `24h`, `7d`, `30d`.
- Prefer current-cycle `market_window_scan_ledger` rows as truth.
- Fall back to `signals` only when the signal is linked to the current/latest cycle and has valid evidence.
- Include provider and skip/coverage metadata.
- Deduplicate by `(market_id, window)`.
- Rank by:
  1. absolute delta
  2. owner importance/attention score
  3. volume/liquidity
  4. freshness/current cycle

**Public row schema:**

```python
{
    "signal_id": str | None,
    "market_id": str,
    "event_id": str | None,
    "event_slug": str | None,
    "market_slug": str | None,
    "question": str,
    "headline": str,
    "source": "Polymarket",
    "source_url": str,
    "window": "1h" | "8h" | "24h" | "7d" | "30d",
    "current_probability": float,
    "previous_probability": float,
    "delta_points": float,
    "volume_24h": float,
    "liquidity": float,
    "provider": "local" | "polymarket_cached_fields" | "heisenberg",
    "detected_at": str,
    "observed_at": str | None,
    "prior_observed_at": str | None,
    "coverage_status": "checked",
    "coverage_confidence": float,
}
```

### Task 2: Add tests proving stale 1h rows cannot enter Biggest Belief Shifts

**Create/modify:** `tests/test_belief_shifts_selector.py`

Test cases:

1. A 1h signal detected 10 days ago is excluded from current Biggest Belief Shifts.
2. A 1h movement checked in the latest ledger/current cycle is included.
3. An 8h movement checked in the latest ledger is included.
4. A market without prior/current probability is excluded.
5. A row below owner volume/liquidity gates is excluded.

**Run:**

```bash
cd /home/ubuntu/pmn
python3 -m unittest tests.test_belief_shifts_selector -v
```

### Task 3: Make homepage Biggest Belief Shifts use the selector

**Modify:** `pmn/orchestrator/jobs_gen2.py`

Current broken path:

- `routed_rows` selects all historical `signals` passing gates.
- `publish_frontend_v2()` sanitizes/fallbacks into `breaking` and `windowSections`.

New path:

- Call `select_belief_shift_candidates(conn, cycle_started_at=...)`.
- Use selector output for:
  - Biggest Belief Shifts / `breaking`
  - `windowSections`
  - API live moves
- Keep stories separate; story generation should not decide whether the movement exists.

### Task 4: Make API and homepage agree

**Modify:**

- `pmn/orchestrator/jobs_gen2.py`
- `pmn/publish/api_static.py`
- maybe `pmn/publish/frontend.py`

Acceptance contract:

- If homepage `breaking` has N belief-shift rows, `out/api/v1/live-moves.json -> liveMoves` must have the same canonical rows or the same selector subset with a documented limit.
- It must never be `0` while homepage has hundreds of rows from the same selector.

Regression test:

```python
def test_live_moves_api_and_homepage_share_belief_shift_selector():
    ...
```

Expected current failure: homepage has rows but live moves API has 0.

### Task 5: Reconcile local, Polymarket cached fields, and Heisenberg consensus

**Modify:**

- `pmn/market_intel/lifecycle.py`
- `pmn/history/provider.py`
- `pmn/history/heisenberg_moves.py`

Consensus rule:

1. For `1h/8h/24h`, local snapshots are preferred only if local prior coverage exists near the exact target window.
2. For `7d`, prefer local if span/coverage is enough; else use Polymarket cached one-week fields; use Heisenberg only for high-priority gaps or audit sampling.
3. For `30d`, local is currently impossible; use Polymarket cached one-month fields and/or bounded Heisenberg. Do not claim local 30d until snapshot span is >=30 days.
4. Every skip gets a reason:
   - `too_young`
   - `missing_age_anchor`
   - `missing_prior_snapshot`
   - `no_cached_field`
   - `heisenberg_unavailable`
   - `below_delta_gate`
   - `below_activity_gate`
5. Do not create candidate signals from unchecked windows.

### Task 6: Stop scanning non-official public windows for Biggest Belief Shifts

**Modify:** `pmn/signals/delta.py` or call sites in `pmn/signals/triggers.py` / orchestrator.

- Keep non-official windows only if used for internal diagnostics.
- Public belief-shift candidate generation should pass explicit windows:

```python
compute_all_deltas(conn, windows=["1h", "8h", "24h", "7d", "30d"])
```

Acceptance:

- `3d`, `10d`, `14d`, `15d`, `21d` cannot leak into public Biggest Belief Shifts.

### Task 7: Add coverage QA specifically for Biggest Belief Shifts

**Modify:** `pmn/operator/public_qa.py`

Fail conditions:

- `1h` shelf includes stale rows older than allowed current-cycle freshness.
- `8h` shelf includes stale rows outside the defined freshness horizon.
- `live-moves.json` count is zero while homepage belief-shift count is nonzero.
- `30d` rows exist without provider `polymarket_cached_fields` or `heisenberg` while local span <30d.
- `coverage_pct` for `1h` or `8h` is tiny but UI claims broad all-market coverage.

### Task 8: Add an operator artifact for owner trust

**Create:** `out/operator/belief_shift_coverage_latest.json`

Fields:

```json
{
  "generated_at": "...",
  "cycle_started_at": "...",
  "official_windows": ["1h", "8h", "24h", "7d", "30d"],
  "by_window": {
    "1h": {"eligible": 2667, "checked": 91, "candidates": 0, "displayed": 0, "coverage_pct": 3.41},
    "8h": {...}
  },
  "homepage_breaking_count": 0,
  "live_moves_api_count": 0,
  "safe_to_claim_complete_coverage": false,
  "notes": []
}
```

This lets the owner see whether missing 30d/long-window rows means “no moves” or “not checked enough.”

---

## Verification commands

Run in this order, without Hermes/GPT story writing:

```bash
cd /home/ubuntu/pmn
PMN_HERMES_ENABLED=0 python3 -m unittest tests.test_belief_shifts_selector -v
PMN_HERMES_ENABLED=0 python3 -m unittest tests.test_api_contract tests.test_public_hard_reset tests.test_market_intel_lifecycle tests.test_history_window_moves -v
PMN_HERMES_ENABLED=0 python3 -m pmn.orchestrator.cli public-qa
```

Then run one controlled cycle only after targeted tests pass:

```bash
cd /home/ubuntu/pmn
PMN_HERMES_ENABLED=0 python3 -m pmn.orchestrator.cli run-once
PMN_HERMES_ENABLED=0 python3 -m pmn.orchestrator.cli public-qa
```

Inspect:

```bash
python3 - <<'PY'
import json
home=json.load(open('out/frontend/v2/home.json'))
live=json.load(open('out/api/v1/live-moves.json'))
cov=json.load(open('out/operator/belief_shift_coverage_latest.json'))
print('breaking', len(home.get('breaking', [])))
print('liveMoves', len(live.get('liveMoves', [])))
print({k: len(v or []) for k,v in (home.get('windowSections') or {}).items()})
print(json.dumps(cov, indent=2)[:3000])
PY
```

---

## Definition of done

- Biggest Belief Shifts no longer uses stale all-time signal history as the front-page truth.
- `1h` means current/fresh 1h movement, not a June 7 signal that once had a 1h delta.
- Homepage and `live-moves.json` are produced from the same selector.
- `30d` is labeled by provider and never claimed from local history until local snapshots span 30d.
- Coverage report says exactly how many markets/windows were checked/skipped.
- Public QA fails loudly when the UI overclaims coverage or freshness.
- No GPT/Hermes calls are required to run the selector, QA, or API consistency logic.
