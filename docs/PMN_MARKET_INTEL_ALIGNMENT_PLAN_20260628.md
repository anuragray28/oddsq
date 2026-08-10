# PMN Market Intel Alignment Implementation Plan

> For Hermes / implementer: this is a planning artifact only. Do not treat it as completed implementation. Use TDD and execute task-by-task. The owner’s original PMN vision and `docs/OWNER_CORE.md` outrank rewritten summaries.

Goal: align PMN around one simple product: a prediction-market intelligence platform that scans active Polymarket markets every refresh, compares current odds against historical odds at 1h, 8h, 24h, 7d, and 30d, writes clean intelligence headlines/articles for qualifying moves, and publishes one non-duplicated public display item per market/event move.

Architecture: PMN should become a deterministic market-intel engine first, with Hermes/AI as the writer/editor after movement evidence is proven. The source-of-truth pipeline should be: Polymarket live universe -> historical comparison from Heisenberg/provider -> qualified movement evidence -> exclusive public display assignment -> Hermes headline/story writing -> homepage/API/public QA. Local storage should remain an operational cache/audit ledger, not the authority for whether 7d/30d movement exists when Heisenberg can answer it.

Tech stack: Python, SQLite ledger/cache, Polymarket Gamma/CLOB live data, Heisenberg historical market data, static JSON/HTML publishing, Hermes AI for writing only after deterministic movement selection.

---

## 1. Owner goal restated plainly

PMN is not a generic news site and not a dashboard of old signals.

PMN should answer one core question for users:

> Which Polymarket markets just moved meaningfully over 1h, 8h, 24h, 7d, or 30d, and why does that matter?

The public product should show market intel across exactly these windows:

- 1 hour
- 8 hours
- 24 hours
- 7 days
- 30 days

The owner’s simpler desired loop:

1. Pull all current active Polymarket markets/events.
2. For each market, know the current live probability, volume, liquidity, IDs, token IDs, event grouping, and source URL.
3. For each market, ask historical data where the market stood at:
   - 1 hour ago
   - 8 hours ago
   - 24 hours ago
   - 7 days ago
   - 30 days ago
4. Compute the probability move for each official window.
5. Apply simple movement/activity gates so PMN does not publish noise.
6. Group branches under the event where appropriate.
7. Pick one best public display position for a market/event so the same thing does not appear in multiple places.
8. Let Hermes write better headlines and article copy for the selected intel.
9. Publish homepage/API/story pages.
10. Run public QA and coverage QA.

This is the core idea. Everything else should either serve this loop or be demoted/stopped.

---

## 2. Important correction to the current window logic

The previous explanation said:

> If something moved in 1h, it can also appear in 8h, 24h, 7d, or 30d only if the longer window independently qualifies.

That remains correct as a data/evidence rule, but it is incomplete as a public display rule.

New owner-aligned rule:

> A market/event may qualify in multiple windows as evidence, but it should be displayed publicly in only one primary place/window unless the UI explicitly expands a detail view. If it appears in 1h, it should not also appear as a separate 8h/24h/7d/30d card. If a longer-window move is the better intelligence angle, assign it to that longer window and remove/demote the shorter-window duplicate from public display.

So PMN needs two layers:

1. Evidence layer:
   - keeps every qualifying market/window row
   - does not throw away 1h/8h/24h/7d/30d facts
   - can be used for debugging, API details, archives, and story context

2. Public assignment layer:
   - chooses exactly one `primary_display_window` per market/event cluster
   - surfaces that row once on the homepage
   - prevents duplicate Starmer/Trump/Iran/etc. cards from filling multiple shelves
   - allows a detail drawer/API payload to show “also moved 8h/24h/7d/30d” without duplicating public cards

This resolves the owner’s “one thing can be displayed only at one place” requirement without losing the evidence.

---

## 3. Current structure observed on 2026-06-28

### 3.1 Repository / git state

Command checked:

```bash
git status --short
```

Result:

```text
fatal: not a git repository (or any of the parent directories): .git
```

Important: `/home/ubuntu/pmn` currently is not a git repo in this environment, so implementation should use file-level backups or initialize/restore version control before risky changes.

### 3.2 Current important code files

Current market-intel / belief-shift structure:

- `pmn/editorial/movement_policy.py`
  - defines official public windows: `1h`, `8h`, `24h`, `7d`, `30d`
  - defines movement gates:
    - 1h: 5pt, volume 5k, liquidity 500
    - 8h: 7pt, volume 15k, liquidity 1.5k
    - 24h: 10pt, volume 25k, liquidity 2.5k
    - 7d: 14pt, volume 50k, liquidity 5k
    - 30d: 19pt, volume 100k, liquidity 10k

- `pmn/market_intel/lifecycle.py`
  - scans latest market rows across official windows
  - writes `market_window_scan_ledger`
  - writes `out/operator/window_coverage_latest.json`
  - currently uses `get_history_provider(conn, prefer="hybrid")`
  - if Heisenberg is unavailable, long windows fall back to Polymarket cached fields

- `pmn/history/provider.py`
  - has local, Heisenberg, and hybrid providers
  - `HEISENBERG_REQUIRED_WINDOWS = {"1h", "8h", "24h", "7d", "30d"}`
  - hybrid currently can use local data, then external/Heisenberg depending on availability and window

- `pmn/history/heisenberg.py`
  - Heisenberg availability is controlled by `HEISENBERG_API_TOKEN` or `HEISENBERG_API_KEY`
  - current coverage artifact says Heisenberg is not available

- `pmn/editorial/belief_shifts.py`
  - new canonical selector exists
  - reads latest `market_window_scan_ledger.checked_at`
  - outputs current-cycle public belief-shift candidates
  - excludes stale historical signals
  - blocks local 30d if local history is under 30 days
  - feeds homepage/API surfaces

- `pmn/orchestrator/jobs_gen2.py`
  - coordinates market-intel lifecycle, curation, publishing, coverage artifacts
  - writes belief-shift coverage artifact

- `pmn/publish/frontend.py`
  - builds homepage JSON
  - currently dedupes some homepage cards
  - still needs a clearer public assignment model so one market/event does not appear in multiple shelves

- `pmn/publish/api_static.py`
  - publishes static APIs such as live moves, intel feed, stories

- `pmn/reporter/*`
  - Hermes/rule-based article generation and quality gates
  - should remain after deterministic evidence selection, not before it

- `pmn/media/*`, social layers, training/commercial layers
  - not core to the current owner goal
  - should be disabled/demoted unless explicitly re-enabled

### 3.3 Current DB/output facts

Checked on 2026-06-28 after the prior implementation and fresh QA.

SQLite counts:

```text
markets: 2667
market_snapshots: 1215562
market_window_scan_ledger: 653115
signals: 90309
stories: 96
market_scan_state: 2667
```

Latest ledger timestamp:

```text
2026-06-28T14:04:32.525263Z
```

Latest window coverage artifact:

```json
{
  "heisenberg_available": false,
  "history_provider": "local_short_cached_long",
  "total_active_markets": 2667,
  "windows": {
    "1h":  {"eligible": 2667, "checked": 91,   "coverage_pct": 3.41,  "candidates_found": 3},
    "8h":  {"eligible": 2667, "checked": 2211, "coverage_pct": 82.9,  "candidates_found": 32},
    "24h": {"eligible": 2667, "checked": 479,  "coverage_pct": 17.96, "candidates_found": 71},
    "7d":  {"eligible": 2667, "checked": 2489, "coverage_pct": 93.33, "candidates_found": 143},
    "30d": {"eligible": 2227, "checked": 2153, "coverage_pct": 96.68, "candidates_found": 142}
  }
}
```

Current canonical selector output:

```text
total public canonical candidates: 10
by window: 7d=4, 30d=2, 8h=2, 24h=2, 1h=0
providers: local=6, polymarket_cached_fields=4
```

Current public artifacts:

```text
home.json breaking: 5
home.json signals: 10
home.json windowSections: 1h=0, 8h=2, 24h=2, 7d=4, 30d=2
live-moves.json liveMoves: 10
intel-feed.json signals: 1452
```

Fresh public QA command:

```bash
python3 -m pmn.orchestrator.cli public-qa
```

Fresh result:

```text
status: pass
safe_to_publish: yes
score: 10.0
warnings: []
risks: []
```

Important caveat: public QA now passes, but the product is still not fully aligned with the owner’s goal because coverage and Heisenberg truth are not aligned yet.

### 3.4 Current service state

Command checked:

```bash
systemctl status pmn-cycle.service pmn-cycle.timer --no-pager
```

Observed:

```text
pmn-cycle.service: activating since 2026-06-28 15:17:15 UTC; about 39 minutes at check time
pmn-cycle.timer: active, Run PMN refresh every 4 hours
Environment: PMN_HERMES_ENABLED=0 PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0 PMN_IMAGE_PROMPT_QUEUE_ENABLED=false
```

Interpretation:

- Good: Hermes writing and image generation are disabled in the root cycle environment.
- Bad: cycle service is still long-running/stuck relative to the owner’s desired simple hourly market-intel scan.
- The timer is 4 hours, not hourly.

---

## 4. Current alignment score against the owner goal

### Aligned

- Official public windows are now mostly centered on 1h / 8h / 24h / 7d / 30d.
- A canonical belief-shift selector now exists.
- Homepage and live-moves API are no longer totally disconnected.
- Stale all-time `signals` are no longer the primary public belief-shift source.
- Image generation is disabled.
- Fresh public QA passes.

### Not aligned enough

1. Heisenberg is currently unavailable.
   - This conflicts with the owner’s core idea: use live Polymarket + historical Heisenberg.
   - 7d/30d currently use many `polymarket_cached_fields`, not verified Heisenberg candlestick/history evidence.

2. 1h coverage is extremely low.
   - Only 91 of 2667 eligible markets checked for 1h in the latest coverage artifact.
   - The skip reason is `insufficient_local_history`, which should not happen as the main answer if PMN is using live Polymarket current state + historical provider correctly.

3. 24h coverage is also low.
   - Only 479 of 2667 checked.
   - This suggests local snapshot lookup/tolerance issues or provider fallback problems.

4. Public display exclusivity is not formalized.
   - The selector can keep multiple windows per same market.
   - Homepage dedupe exists, but PMN needs a first-class assignment rule: one market/event -> one primary public window/card.

5. Candidate funnel may be too narrow or not transparent enough.
   - Lifecycle found many threshold candidates: 1h=3, 8h=32, 24h=71, 7d=143, 30d=142.
   - Public canonical selector shows only 10 after gates/dedupe/public filters.
   - Some filtering is likely correct, but PMN needs an explicit “why not public” breakdown.

6. The coverage artifact’s `homepage_api_agree` can be misleading.
   - `breaking=5` while `liveMoves=10` can be valid if homepage is capped/deduped and API is more complete.
   - The artifact should compare equivalent surfaces, e.g. `home.signals/windowSections` vs `liveMoves`, and separately report homepage card cap/dedupe.

7. The cycle is too heavy/slow.
   - The service was active for tens of minutes.
   - The owner wants a simple repeated intelligence refresh, ideally hourly.

8. The system still has many non-core layers.
   - Images, social, training, commercial, and broad article/context machinery should not be in the critical path for this market-intel rebuild.

---

## 5. Target architecture

### 5.1 New simple core pipeline

```text
Polymarket market universe
  -> live market snapshot builder
  -> historical window evidence builder
  -> movement qualification
  -> event/branch grouping
  -> exclusive public assignment
  -> Hermes headline/story writing queue
  -> static homepage/API/story publish
  -> public QA + coverage QA
```

### 5.2 Data contracts

#### Market universe row

Each active market should have:

- `market_id`
- `source_market_id`
- `condition_id`
- `question_id`
- `yes_token_id`
- `no_token_id`
- `clob_token_ids_json`
- `event_id`
- `event_slug`
- `event_title`
- `market_slug`
- `question`
- `canonical_event_url`
- `canonical_market_url`
- `current_probability`
- `volume_24h`
- `liquidity`
- `market_created_at`
- `market_start_date`
- `market_end_date`
- `active`
- `closed`
- `archived`
- `accepting_orders`

#### Window evidence row

For every eligible market/window, PMN should produce either checked evidence or an explicit skip.

Fields:

- `cycle_id`
- `checked_at`
- `market_id`
- `event_id`
- `window` = one of `1h`, `8h`, `24h`, `7d`, `30d`
- `eligible`
- `result_status` = `checked` / `skipped` / `provider_error`
- `skip_reason`
- `provider` = `heisenberg` / `local_cache` / `polymarket_cached_fields` / `none`
- `current_probability`
- `previous_probability`
- `delta_points`
- `current_observed_at`
- `prior_observed_at`
- `window_coverage_pct`
- `volume_window`
- `volume_24h`
- `liquidity`
- `activity_gate_passed`
- `movement_gate_passed`
- `public_candidate`
- `why_not_public`

#### Public assignment row

After evidence is computed:

- `market_id`
- `event_id`
- `primary_display_window`
- `primary_reason`
- `display_rank`
- `cluster_rank`
- `suppressed_duplicate_windows`
- `also_qualified_windows`
- `headline_seed`
- `needs_hermes_story`
- `story_status`

---

## 6. Local storage policy

The owner said: “we don’t need any local storage, dude.”

The product interpretation should be:

- Do not use local history as the authority when Heisenberg can provide the actual historical odds.
- Do not block 1h/8h/24h/7d/30d coverage just because local snapshots are sparse.
- Do keep local SQLite for operational reasons:
  - cache current Polymarket snapshots
  - avoid repeating expensive provider calls unnecessarily
  - record checked/skipped proof
  - debug QA
  - preserve story lifecycle
  - serve static JSON quickly

So the rule is:

> Local storage is allowed as cache/audit/output memory, but not as the product truth for historical movement when provider history is available.

---

## 7. Public display exclusivity policy

### 7.1 Evidence can be multi-window

A market can qualify in multiple windows:

```text
Market A:
  1h: +6pt
  8h: +10pt
  24h: +22pt
  7d: +30pt
```

All of these are valid evidence.

### 7.2 Public display should be one primary row

The homepage should display Market A once.

Proposed primary assignment logic:

1. Group by event/market identity.
   - Prefer event-level grouping when markets are branches of the same event.
   - Use market-level grouping when branches are materially different outcomes.

2. Compute a `window_strength_ratio` for each qualified row:

```python
window_strength_ratio = abs(delta_points) / WINDOW_GATES[window].public_delta
```

3. Compute display score:

```python
display_score = (
    window_strength_ratio * 100
    + editorial_importance_score
    + volume_liquidity_score
    + provider_confidence_score
    + freshness_bonus
)
```

4. Use this default decision rule:

- If a 1h row is the only qualified row, display it in 1h.
- If 1h and 8h both qualify but 8h is only slightly stronger, prefer 1h because it is fresher.
- If 24h/7d/30d is materially stronger, assign to that longer window and suppress 1h/8h duplicates.
- “Materially stronger” means either:
  - longer row `window_strength_ratio >= shorter_row_ratio * 1.25`, or
  - longer row absolute delta exceeds shorter row by at least the longer window’s public threshold, or
  - longer row has much better story/event importance.

5. Record suppressed rows:

```json
{
  "primary_display_window": "24h",
  "also_qualified_windows": ["1h", "8h", "7d"],
  "suppressed_duplicate_windows": ["1h", "8h", "7d"],
  "primary_reason": "24h move materially stronger than 1h/8h duplicate"
}
```

### 7.3 API shape

To satisfy both product clarity and data transparency:

- `live-moves.json` should publish public assigned rows only, one per market/event.
- A separate debug/operator artifact can preserve full evidence:
  - `out/operator/belief_shift_evidence_latest.json`
  - or `out/api/v1/move-evidence.json` if public API detail is desired later.

This avoids a homepage/API mismatch while still allowing developers to inspect every window.

---

## 8. 7d and 30d correction plan

The owner expects more long-window intel because there are ~2,500 markets and many should move over 7d/30d.

Current long-window state is partially good but not ideal:

- 7d coverage: 2489 checked / 2667 eligible = 93.33%
- 30d coverage: 2153 checked / 2227 eligible = 96.68%
- But Heisenberg is unavailable, so much of this comes from Polymarket cached fields.

Plan:

1. Make Heisenberg availability a hard status gate for historical authority.
   - If no token/API key, coverage should say “provider unavailable,” not quietly pretend cached fields equal full history.

2. Resolve Polymarket token IDs reliably.
   - Use `yes_token_id`, `no_token_id`, `clob_token_ids_json`, `condition_id`, and market metadata.
   - Heisenberg candlesticks need outcome token IDs.

3. For 7d/30d, prefer Heisenberg candles/history.
   - Use cached Polymarket fields as fallback only when Heisenberg fails.
   - Label cached fields as lower confidence.

4. Do not use local 30d until local data spans 30 days.
   - Existing selector already blocks local 30d when local span is under 30 days.
   - Keep that rule.

5. Add long-window coverage assertions:
   - if 30d Heisenberg unavailable and cached fields are used, public copy must not claim full historical certainty
   - QA should warn if 30d provider is not Heisenberg or source-cached
   - QA should fail if 30d uses local under 30 days

6. Explain count gaps with reasons:
   - too young
   - closed/archived
   - no token ID
   - provider unavailable
   - provider returned insufficient history
   - below movement threshold
   - below volume/liquidity threshold
   - near-settled
   - duplicate suppressed by public assignment

---

## 9. What should be stopped, removed, or demoted

Do not delete files blindly. Demote from the critical path first, then prune after tests prove unused.

### Stop / keep disabled now

- AI image generation
  - keep `PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0`
  - keep `PMN_IMAGE_PROMPT_QUEUE_ENABLED=false`
  - keep `40-image-off.conf`

- Social posting
  - keep disabled unless owner explicitly re-enables

- Broad GPT-heavy story generation for every candidate
  - only Hermes-write selected public assignments
  - use rule-based headline fallback when token budget is zero

- Non-official public windows
  - no `3h`, `4h`, `12h`, `3d`, `10d`, `15d`, `21d` on public Biggest Belief Shifts unless owner re-adds them

- `current` filler rows
  - never use as fake movement intel

### Demote from critical path

- `pmn/media/*`
- `pmn/training/*`
- `pmn/commercial/*`
- social queue publishing
- generic article/context fetches that do not explain the movement

### Keep but simplify

- Story lifecycle
- public QA
- API publishing
- event identity preservation
- operator coverage artifacts
- Hermes article/headline writing for selected intel

---

## 10. Implementation phases

## Phase 0 — Stabilize runtime before code changes

Objective: avoid fighting a stuck production loop while changing market-intel logic.

Files:

- No code files yet.
- Inspect systemd units/drop-ins:
  - `/etc/systemd/system/pmn-cycle.service`
  - `/etc/systemd/system/pmn-cycle.timer`
  - `/etc/systemd/system/pmn-cycle.service.d/*.conf`

Steps:

1. Check whether `pmn-cycle.service` is still running.

```bash
systemctl status pmn-cycle.service pmn-cycle.timer --no-pager
```

2. If it is still stuck after a safe threshold, stop it before implementation.

```bash
sudo systemctl stop pmn-cycle.service
```

3. Keep timer disabled during implementation if needed.

```bash
sudo systemctl stop pmn-cycle.timer
```

4. Confirm low-token/image-off env.

```bash
systemctl show pmn-cycle.service -p Environment --no-pager
```

Expected:

```text
PMN_HERMES_ENABLED=0
PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0
PMN_IMAGE_PROMPT_QUEUE_ENABLED=false
```

Acceptance:

- No uncontrolled cycle running while code changes are underway.
- Images remain off.
- Hermes writing remains off unless explicitly testing story writing.

---

## Phase 1 — Create one official-window contract module

Objective: put windows, durations, gates, display ordering, provider preference, and owner semantics in one place.

Files:

- Create: `pmn/editorial/windows.py`
- Modify: `pmn/editorial/movement_policy.py`
- Modify: `pmn/history/provider.py`
- Modify: `pmn/market_intel/lifecycle.py`
- Modify: `pmn/editorial/belief_shifts.py`
- Test: `tests/test_official_windows_contract.py`

Behavior:

- Official windows are exactly `1h`, `8h`, `24h`, `7d`, `30d`.
- Each window has:
  - duration
  - public delta threshold
  - strong delta threshold
  - min volume
  - min liquidity
  - provider preference
  - display freshness weight
  - market-age requirement

Suggested `pmn/editorial/windows.py` shape:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

@dataclass(frozen=True)
class OfficialWindow:
    key: str
    duration: timedelta
    public_delta: float
    strong_delta: float
    min_volume: float
    min_liquidity: float
    provider_preference: tuple[str, ...]
    display_order: int
    freshness_bonus: float

OFFICIAL_WINDOWS: tuple[str, ...] = ("1h", "8h", "24h", "7d", "30d")

WINDOWS: dict[str, OfficialWindow] = {
    "1h": OfficialWindow("1h", timedelta(hours=1), 5.0, 10.0, 5_000.0, 500.0, ("heisenberg", "local_cache"), 1, 50.0),
    "8h": OfficialWindow("8h", timedelta(hours=8), 7.0, 12.0, 15_000.0, 1_500.0, ("heisenberg", "local_cache"), 2, 40.0),
    "24h": OfficialWindow("24h", timedelta(hours=24), 10.0, 15.0, 25_000.0, 2_500.0, ("heisenberg", "local_cache"), 3, 30.0),
    "7d": OfficialWindow("7d", timedelta(days=7), 14.0, 19.0, 50_000.0, 5_000.0, ("heisenberg", "polymarket_cached_fields", "local_cache"), 4, 15.0),
    "30d": OfficialWindow("30d", timedelta(days=30), 19.0, 25.0, 100_000.0, 10_000.0, ("heisenberg", "polymarket_cached_fields"), 5, 5.0),
}
```

Test cases:

- official windows are exactly five keys
- no non-official window leaks into public policy
- 30d provider preference does not put local first
- thresholds match owner-approved policy

Command:

```bash
python3 -m unittest tests.test_official_windows_contract -v
```

Expected:

```text
OK
```

---

## Phase 2 — Build a provider-first market evidence matrix

Objective: for every active market and every official window, build checked/skipped evidence using live Polymarket current odds plus Heisenberg/provider historical odds.

Files:

- Modify: `pmn/market_intel/lifecycle.py`
- Modify: `pmn/history/provider.py`
- Modify: `pmn/history/heisenberg.py`
- Create or modify: `pmn/storage/movement_evidence.py`
- Test: `tests/test_market_evidence_matrix.py`

Core rule:

```text
For each active market M:
  For each official window W:
    If market age < W: skipped too_young
    Else resolve current live probability
    Else resolve prior probability at now-W via provider preference
    Else write checked/provider_error/skipped with exact reason
```

Provider preference should be explicit:

- 1h/8h/24h:
  - preferred: Heisenberg if configured and fast enough
  - fallback: local cache/snapshots if the prior point is sufficiently covered
  - do not silently skip thousands of markets because local cache is sparse

- 7d/30d:
  - preferred: Heisenberg
  - fallback: Polymarket cached oneWeek/oneMonth fields
  - local 30d only after local history spans 30d

Implementation notes:

- Keep `market_window_scan_ledger` or create `market_move_evidence` if cleaner.
- Add `why_not_public` and `coverage_window_pct` fields if schema allows.
- Always write one row per eligible market/window per cycle, even if skipped.

Tests:

1. All eligible markets/windows produce a ledger row.
2. Too-young markets are skipped with `too_young`.
3. Heisenberg-available windows call provider.
4. Provider error records `provider_error`, not silent skip.
5. Local 30d is rejected if local span <30d.
6. Cached 30d fallback is allowed but lower-confidence.

Verification command:

```bash
python3 -m unittest tests.test_market_evidence_matrix tests.test_market_intel_lifecycle tests.test_history_window_moves -v
```

Acceptance:

- `window_coverage_latest.json` can prove checked/skipped status for all active markets/windows.
- 1h coverage is no longer tiny solely because local snapshot history is sparse.
- Heisenberg unavailable is visible as a provider status problem.

---

## Phase 3 — Fix Heisenberg availability and token-ID route

Objective: make Heisenberg a real provider for Polymarket historical odds, especially 7d/30d.

Files:

- Modify: `pmn/history/heisenberg.py`
- Modify: `pmn/history/provider.py`
- Modify: `pmn/sources/polymarket_identity.py` if token IDs are not reliably extracted
- Test: `tests/test_heisenberg_polymarket_history.py`

Tasks:

1. Check environment availability.

```bash
systemctl show pmn-cycle.service -p Environment --no-pager
```

2. Confirm whether `HEISENBERG_API_TOKEN` / `HEISENBERG_API_KEY` is present in the runtime env.

3. If absent, add it through the proper secret/config path, not hard-coded.

4. Ensure Polymarket markets have token IDs stored:

- `yes_token_id`
- `no_token_id`
- `clob_token_ids_json`
- `condition_id`

5. Ensure Heisenberg candlestick fetch uses the correct token and interval for each window.

6. Add a provider health artifact:

```json
{
  "heisenberg_available": true,
  "agent_ids": {"polymarket_markets": 574, "polymarket_candlesticks": 568},
  "sample_market_history_ok": true,
  "last_error": null
}
```

Tests:

- fake Heisenberg transport returns candlesticks and produces correct prior/current/delta
- missing token marks provider unavailable
- bad token/provider error is recorded and surfaced

Acceptance:

- If Heisenberg is configured, `window_coverage_latest.json` shows Heisenberg provider counts.
- If not configured, public/operator status says historical coverage is degraded.

---

## Phase 4 — Add exclusive public assignment selector

Objective: keep all evidence but display each market/event only once publicly.

Files:

- Create: `pmn/editorial/belief_shift_assignment.py`
- Modify: `pmn/editorial/belief_shifts.py`
- Modify: `pmn/orchestrator/jobs_gen2.py`
- Modify: `pmn/publish/frontend.py`
- Modify: `pmn/publish/api_static.py`
- Test: `tests/test_belief_shift_assignment.py`

Core API:

```python
def assign_public_belief_shifts(candidates: list[dict]) -> list[dict]:
    """Return one public display row per market/event cluster.

    Preserve also_qualified_windows and suppressed_duplicate_windows on the
    selected row for transparency.
    """
```

Grouping key:

```python
def public_cluster_key(item):
    return item.get("event_id") or item.get("event_slug") or item.get("market_id")
```

But use market-level identity when event branches are materially different and should not collapse.

Selection rule:

```python
ratio = abs(delta_points) / gate.public_delta
score = ratio * 100 + editorial_score + provider_confidence + freshness_bonus
```

Suppression behavior:

- selected row gets `primary_display_window`
- non-selected windows are added to `also_qualified_windows`
- selected row gets `suppressed_duplicate_windows`
- homepage/API display only selected rows
- operator evidence artifact keeps all rows

Tests:

1. Same market qualifying in 1h and 24h appears once.
2. If 24h is materially stronger, primary is 24h and 1h is suppressed.
3. If 1h is fresh and only slightly weaker, primary is 1h.
4. Same event with materially different branches can keep separate branch cards if configured.
5. API `liveMoves` and homepage `signals/windowSections` use assigned rows consistently.

Command:

```bash
python3 -m unittest tests.test_belief_shift_assignment tests.test_belief_shifts_selector tests.test_api_contract -v
```

Acceptance:

- No duplicate same-market cards across public windows.
- The public user sees one clean intel card per market/event move.
- Evidence is still preserved for debugging/context.

---

## Phase 5 — Make story/headline generation follow evidence, not drive evidence

Objective: Hermes writes only after deterministic movement evidence and public assignment are complete.

Files:

- Modify: `pmn/reporter/packet.py`
- Modify: `pmn/reporter/hermes_engine.py`
- Modify: `pmn/reporter/rule_based.py`
- Modify: `pmn/orchestrator/jobs_gen2.py`
- Test: `tests/test_story_generation_from_belief_shift_assignment.py`

Rules:

1. Every selected public assignment gets a story/headline packet.
2. Packet must include:
   - market question
   - event title
   - current probability
   - previous probability
   - delta
   - primary window
   - also-qualified windows
   - provider
   - current/prior observed timestamps
   - source URL
   - why public
3. Hermes is allowed to improve wording, not invent facts.
4. If Hermes disabled, rule-based writer produces acceptable headline.
5. Story page explains the bet first, then the movement, then context.

Headline patterns:

- `Lebanon-Israel recognition odds jump over 7d`
- `Starmer exit odds surge, strongest over 30d`
- `U.S.-Iran nuclear-deal odds climb over 7d`
- `BTC downside odds rise over 24h`

Avoid:

- generic “reprices on prediction markets”
- repeated “Will... Will...”
- claiming causality without source context
- calling signal cards “articles” unless a story page exists

Acceptance:

- selected movement rows have clean headlines
- no hallucinated source facts
- no story generated from non-qualified evidence

---

## Phase 6 — Simplify homepage/API around the market-intel contract

Objective: public surfaces should reflect the owner goal, not historical leftovers.

Files:

- Modify: `pmn/publish/frontend.py`
- Modify: `assets/app.js`
- Modify: `assets/styles.css`
- Modify: `index.html`
- Modify: `pmn/publish/api_static.py`
- Test: `tests/test_public_market_intel_contract.py`

Public homepage sections:

1. Lead Intel
   - highest-ranked assigned movement row

2. Biggest Belief Shifts
   - five official windows
   - each market/event appears only once in its primary window
   - if a window has no assigned rows, show clear empty state: “No qualified current-cycle 1h moves”

3. Asset Odds
   - derived only from qualifying assigned/evidence movement rows
   - no current filler

4. Market Tape
   - compact movement stream from assigned rows

API endpoints:

- `/api/v1/live-moves.json`
  - public assigned rows only

- `/api/v1/intel-feed.json`
  - can include richer signal/story feed, but must not contradict live moves

- `/api/v1/stories.json`
  - actual story pages only

- optional operator/debug only:
  - `out/operator/belief_shift_evidence_latest.json`
  - all market/window evidence rows and why-not-public breakdowns

Acceptance:

- Homepage and API use the same assigned public rows.
- No window displays stale/archive rows as live moves.
- Empty windows have honest empty states.
- Public copy never implies 100% coverage unless coverage artifact proves it.

---

## Phase 7 — Strengthen coverage and QA gates

Objective: PMN should know when it is incomplete and say so loudly.

Files:

- Modify: `pmn/operator/public_qa.py`
- Modify: `pmn/orchestrator/jobs_gen2.py`
- Create or modify: `pmn/operator/coverage_qa.py`
- Test: `tests/test_market_intel_coverage_qa.py`

Add QA gates:

1. Official windows only.
2. Public display rows unique by market/event assignment.
3. No local 30d unless local span >=30d.
4. 7d/30d provider must be Heisenberg or cached/source field, explicitly labeled.
5. 1h and 24h coverage cannot be tiny without warning/fail.
6. Heisenberg unavailable should warn/fail for “complete coverage” claims.
7. `live-moves.json` and homepage assigned rows agree.
8. If homepage displays a row with no `storyUrl`, label it as market signal, not article.
9. Images remain off.
10. Cycle duration must be under target threshold or flagged.

Coverage artifact should include:

```json
{
  "safe_to_claim_complete_coverage": false,
  "why_not_complete": [
    "heisenberg_unavailable",
    "1h_checked_only_3.41pct",
    "24h_checked_only_17.96pct"
  ],
  "public_assignment_count": 10,
  "evidence_candidate_count": 391,
  "suppressed_duplicate_count": 42,
  "why_not_public_counts": {
    "below_activity_gate": 100,
    "near_settled": 50,
    "duplicate_suppressed": 42,
    "low_importance": 10
  }
}
```

Acceptance:

- Public QA can pass visual/source/story quality while coverage QA separately says whether PMN can claim complete scan truth.
- Operator report distinguishes “safe to publish current output” from “complete market coverage.”

---

## Phase 8 — Runtime performance and hourly refresh

Objective: make the cycle simple enough to run hourly without getting stuck.

Files:

- Modify: `pmn/orchestrator/runner.py`
- Modify: `pmn/orchestrator/jobs_gen2.py`
- Modify: `pmn/market_intel/lifecycle.py`
- Modify systemd timer after tests:
  - `/etc/systemd/system/pmn-cycle.timer`

Plan:

1. Split heavy history scanning from lightweight publishing if needed.

Possible units:

- hourly live scan/publish:
  - fetch current markets
  - compute 1h/8h/24h using provider/cache
  - publish

- long-window top-up:
  - rotate 7d/30d Heisenberg checks
  - update long-window evidence cache

But keep public product simple: all five windows appear from latest available evidence with coverage status.

2. Add time budgets:

- max cycle runtime target: 10–15 minutes
- max Heisenberg calls per cycle
- resume queue for remaining markets

3. Add progress checkpoints:

- current market count
- windows completed
- provider calls made
- provider errors
- candidates found
- assigned rows
- publish complete

4. Timer change only after code is stable:

```ini
[Timer]
OnBootSec=5min
OnUnitActiveSec=1h
Persistent=true
```

Acceptance:

- no service remains `activating` for hours
- hourly cycle finishes under target runtime
- if provider budget prevents full 30d coverage, artifact says so clearly

---

## Phase 9 — Clean non-core components after the core is green

Objective: remove “bullshit” from the active product path without breaking PMN.

Do this only after phases 1–8 pass.

Actions:

1. Keep image generation disabled.
2. Remove image prompt queue from run-once path unless explicitly enabled.
3. Keep social queue disabled.
4. Remove/deactivate non-official window UI/filter code.
5. Remove current filler from Asset Odds and movement surfaces.
6. Mark archive/all-moves as separate from live Biggest Belief Shifts.
7. Keep old story pages either archived or pruned intentionally.
8. Update docs/runbooks to reflect the new core loop.

Tests:

```bash
python3 -m unittest discover tests -v
python3 -m pmn.orchestrator.cli public-qa
```

Acceptance:

- public product still works
- no disabled image/social layer silently runs
- no old component reintroduces stale signals into live surfaces

---

## 11. Exact files likely to change

Core policy/selection:

- `pmn/editorial/windows.py` — new official window contract
- `pmn/editorial/movement_policy.py` — import/use official contract
- `pmn/editorial/belief_shifts.py` — keep evidence selector, add why-not-public details
- `pmn/editorial/belief_shift_assignment.py` — new exclusive public assignment layer
- `pmn/editorial/allocator.py` — consume assignment rows, not raw historical signals

History/provider:

- `pmn/history/heisenberg.py` — validate token/candlestick route/provider health
- `pmn/history/provider.py` — provider-first window movement with proper fallbacks
- `pmn/history/heisenberg_moves.py` — align with official windows only

Lifecycle/storage:

- `pmn/market_intel/lifecycle.py` — all-market/window evidence matrix
- `pmn/storage/movement_evidence.py` — add helper/schema if needed
- `pmn/storage/db.py` — schema migration if adding columns/table

Orchestrator/publishing:

- `pmn/orchestrator/jobs_gen2.py` — wire evidence -> assignment -> publish
- `pmn/orchestrator/runner.py` — cycle timing/progress budget
- `pmn/publish/frontend.py` — homepage uses assigned rows
- `pmn/publish/api_static.py` — live-moves uses assigned rows, evidence debug separate
- `assets/app.js` — official window display and empty states
- `assets/styles.css` — compact display if needed
- `index.html` — copy/labels only official windows

Writing:

- `pmn/reporter/packet.py`
- `pmn/reporter/hermes_engine.py`
- `pmn/reporter/rule_based.py`
- `pmn/reporter/quality_gate.py`

QA/tests:

- `pmn/operator/public_qa.py`
- `pmn/operator/coverage_qa.py`
- `tests/test_official_windows_contract.py`
- `tests/test_market_evidence_matrix.py`
- `tests/test_heisenberg_polymarket_history.py`
- `tests/test_belief_shift_assignment.py`
- `tests/test_public_market_intel_contract.py`
- existing tests:
  - `tests/test_belief_shifts_selector.py`
  - `tests/test_api_contract.py`
  - `tests/test_public_hard_reset.py`
  - `tests/test_market_intel_lifecycle.py`
  - `tests/test_history_window_moves.py`

Docs:

- `docs/PMN_MARKET_INTEL_ALIGNMENT_PLAN_20260628.md` — this file
- `docs/PMN_WORKING_LOG.md` — update every PMN work session
- `docs/OWNER_CORE.md` — read-only source of truth, do not overwrite owner words

---

## 12. Verification sequence for implementation

After each phase:

```bash
python3 -m unittest <targeted_tests> -v
```

Before claiming completion:

```bash
cd /home/ubuntu/pmn
python3 -m unittest \
  tests.test_official_windows_contract \
  tests.test_market_evidence_matrix \
  tests.test_heisenberg_polymarket_history \
  tests.test_belief_shift_assignment \
  tests.test_belief_shifts_selector \
  tests.test_api_contract \
  tests.test_public_hard_reset \
  tests.test_market_intel_lifecycle \
  tests.test_history_window_moves -v
```

Then run controlled publish with Hermes/images off:

```bash
PMN_HERMES_ENABLED=0 \
PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0 \
PMN_IMAGE_PROMPT_QUEUE_ENABLED=false \
python3 -m pmn.orchestrator.cli run-once
```

Then run QA:

```bash
python3 -m pmn.orchestrator.cli public-qa
```

Inspect artifacts:

```bash
python3 - <<'PY'
import json
for p in [
  'out/operator/window_coverage_latest.json',
  'out/operator/belief_shift_coverage_latest.json',
  'out/frontend/v2/home.json',
  'out/api/v1/live-moves.json',
]:
    d=json.load(open(p))
    print('\n', p)
    print(json.dumps({k:d.get(k) for k in d.keys() if k in ['generated_at','safe_to_claim_complete_coverage','by_window','windows','surface_counts']}, indent=2)[:3000])
PY
```

Service verification:

```bash
systemctl status pmn-cycle.service pmn-cycle.timer --no-pager
systemctl show pmn-cycle.service -p ActiveState -p SubState -p Environment --no-pager
systemctl show pmn-cycle.timer -p LastTriggerUSec -p NextElapseUSecRealtime --no-pager
```

Acceptance checklist:

- [ ] Fresh cycle completes under runtime target.
- [ ] Heisenberg availability is correctly reported.
- [ ] Every active market/window is checked/skipped with a reason.
- [ ] No local 30d under 30-day local span.
- [ ] Public rows are unique by market/event assignment.
- [ ] Homepage/API use same assigned rows.
- [ ] Evidence artifact preserves all qualifying windows.
- [ ] 1h/8h/24h/7d/30d labels mean current-cycle evidence, not stale archive.
- [ ] Public QA passes.
- [ ] Coverage QA says whether complete coverage is safe to claim.
- [ ] Images remain off.
- [ ] Social remains off.
- [ ] PMN working log updated.

---

## 13. Main risks and tradeoffs

1. Heisenberg rate limits / availability
   - If Heisenberg cannot check all 2667 markets x 5 windows hourly, use queues and coverage reporting.
   - Do not hide incomplete coverage.

2. Polymarket cached fields may not equal exact historical comparison
   - Use them as fallback, not as equal-confidence Heisenberg evidence.

3. Grouping by event can over-collapse branches
   - Some event branches are different outcomes and deserve separate cards.
   - Use market-level fallback and test with multi-branch events.

4. Showing only one public row can hide useful context
   - Preserve `also_qualified_windows` on the selected card/API row.
   - Add optional expansion later.

5. Full all-market hourly scan may be heavy
   - Separate evidence caching from public publishing.
   - Use incremental queues and provider budgets.

6. Public QA can pass while coverage is incomplete
   - Keep separate `public_qa` and `coverage_qa` concepts.

---

## 14. Recommended immediate next implementation order

1. Stop/stabilize stuck cycle if still running.
2. Add `pmn/editorial/windows.py` official contract.
3. Add `belief_shift_assignment.py` exclusive public assignment layer.
4. Wire homepage/API to assigned rows, evidence artifact to full rows.
5. Fix `belief_shift_coverage_latest.json` agreement semantics.
6. Add why-not-public breakdown.
7. Fix Heisenberg availability/provider health.
8. Rework lifecycle to provider-first all-market/window evidence matrix.
9. Run tests + no-Hermes cycle + public QA + coverage QA.
10. Only then change timer from 4h to hourly.

This keeps the near-term product clean while moving toward the owner’s true simple architecture: live Polymarket + Heisenberg history + Hermes writing.
