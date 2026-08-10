# PMN OWNER_CORE Execution Report

Generated: 2026-06-18T19:15:27Z
Repo: `/home/ubuntu/pmn`

## Status

Completed.

The owner-core instruction has been wired into PMN's operational prompt, runtime config, public QA gate, loop artifacts, and production systemd image-off safety. Image generation remains off.

## Owner authority applied

Read fully:

- `/home/ubuntu/pmn/docs/OWNER_CORE.md`

Priority applied:

1. Owner's original transcript and Holy Grail transcript outrank wrappers.
2. PMN must be a serious prediction-market newsroom/intelligence product, not a scraper.
3. Python provides compact evidence and safe fallback.
4. Hermes/AI owns meaning, ranking, surface phrasing, story context, QA, self-review, and token-ROI learning.
5. Public surfaces should target 9/10+.
6. Image generation stays off until the owner explicitly re-enables it.

## Files changed

### Runtime/config

- `/home/ubuntu/pmn/pmn.local.json`
  - `max_image_generations_per_cycle` changed from `8` to `0`.
  - `image_prompt_queue_enabled` changed from `true` to `false`.

- `/home/ubuntu/pmn/pmn/orchestrator/config.py`
  - Added environment override support for:
    - `PMN_HERMES_ENABLED`
    - `PMN_PUBLISH_SOCIAL`
    - `PMN_IMAGE_PROMPT_QUEUE_ENABLED`
    - `PMN_PUBLIC_QA_ENABLED`
    - `PMN_CYCLE_INTERVAL_SECONDS`
    - `PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE`
    - `PMN_FINAL_PUBLIC_GATE_REQUIRED_SCORE`
  - This makes owner safety switches enforceable even if a local config drifts.

- `/etc/systemd/system/pmn-cycle.service.d/40-image-off.conf`
  - Added production drop-in:
    - `Environment=PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0`
    - `Environment=PMN_IMAGE_PROMPT_QUEUE_ENABLED=false`

### Public QA and frontend gate

- `/home/ubuntu/pmn/pmn/operator/public_qa.py`
  - Public QA now includes `owner_core_gate` metadata pointing to `docs/OWNER_CORE.md`.
  - Public component score gate is 9.0.
  - Asset rail underpopulation is now a risk, not just a warning.
  - `owner_core_gate.image_generation_allowed` is explicitly `false`.

- `/home/ubuntu/pmn/pmn/publish/frontend.py`
  - Fixed Senate step-down ticker handling so long raw labels like `Will Mitch McConnell step down from the Senate before hi slide` do not leak.
  - Tightened public homepage activity threshold so high-importance exceptions still need at least `$15K` volume rather than `$10K`.

### Prompt/doc artifacts

- `/home/ubuntu/pmn/docs/PMN_HERMES_CRON_OPERATOR_PROMPT.md`
  - Now requires reading `docs/OWNER_CORE.md` first, in full.
  - Explicitly says owner transcript outranks rewritten wrappers, reports, and this cron prompt.

- `/home/ubuntu/pmn/docs/PMN_OWNER_CORE_AUTO_PROMPT_AND_QA_GATES.md`
  - New ready-to-use owner-core auto prompt.
  - New public QA gate contract.
  - Preserves key owner-word requirements and maps them to runtime stages.

### Tests

- `/home/ubuntu/pmn/tests/test_public_hard_reset.py`
  - Added regression test that image generation remains disabled until owner re-enables it.

- `/home/ubuntu/pmn/tests/test_operator_reporting.py`
  - Added regression checks for owner-core QA metadata.
  - Added regression test that underpopulated asset rail fails public QA.

## Verification run results

### Targeted tests

Command:

```bash
cd /home/ubuntu/pmn
python3 -m unittest tests.test_public_hard_reset tests.test_operator_reporting -v
```

Result:

- 27 tests run
- 27 passed
- 0 failed

### Full unittest suite

Command:

```bash
cd /home/ubuntu/pmn
python3 -m unittest discover tests -v
```

Result:

- 202 tests run
- 202 passed
- 0 failed

### Manual PMN cycle with image-off env

Command:

```bash
cd /home/ubuntu/pmn
PMN_MAX_IMAGE_GENERATIONS_PER_CYCLE=0 PMN_IMAGE_PROMPT_QUEUE_ENABLED=false python3 -m pmn.orchestrator.cli run-once
python3 -m pmn.orchestrator.cli public-qa
python3 -m pmn.orchestrator.cli operator-report
```

Result after final code changes:

- PMN cycle exited successfully.
- Public QA: `pass`
- `safe_to_publish: yes`
- `score: 10.0`
- warnings: `[]`
- risks: `[]`
- lead: `US-Iran nuclear deal odds jump`
- surface scores:
  - lead: `10.0`
  - ticker: `10.0`
  - asset rail: `10.0`
  - links: `10.0`
  - story URLs: `10.0`
- `owner_core_gate.image_generation_allowed: false`

### Production systemd PMN cycle

Command:

```bash
sudo systemctl start pmn-cycle.service
systemctl status pmn-cycle.service --no-pager | cat
python3 -m pmn.orchestrator.cli public-qa
```

Result:

- `pmn-cycle.service` exited `0/SUCCESS`.
- Drop-ins included `40-image-off.conf`.
- Public QA after production cycle:
  - `status: pass`
  - `safe_to_publish: yes`
  - `score: 10.0`
  - warnings: `[]`
  - risks: `[]`
  - `owner_core_gate.image_generation_allowed: false`

### Latest cycle image safety

Latest cycle inspection:

- `writer_mode: hermes_cli`
- `image_queue_path: None`
- `image_generation: None`
- `budget.image_generations: 0`
- `budget.max_image_generations: 0`

### Web service / HTTP checks

Command:

```bash
systemctl status pmn-web.service pmn-cycle.timer pmn-cycle.service --no-pager | cat
curl -sS -o /dev/null -w 'localhost index %{http_code}\n' http://localhost/
curl -sS -o /dev/null -w 'home json %{http_code}\n' http://localhost/out/frontend/v2/home.json
```

Result:

- `pmn-web.service`: active/running
- web bind: `/usr/bin/python3 -m http.server 80 --bind ::`
- `pmn-cycle.timer`: active/waiting, 4-hour timer
- localhost `/`: HTTP 200
- localhost `/out/frontend/v2/home.json`: HTTP 200

## Current final PMN public QA snapshot

```json
{
  "status": "pass",
  "safe_to_publish": "yes",
  "score": 10.0,
  "lead_headline": "US-Iran nuclear deal odds jump",
  "warnings": [],
  "risks": [],
  "surface_counts": {
    "breaking": 12,
    "trending": 6,
    "assetPredictions": 4,
    "signals": 19
  },
  "surface_scores": {
    "lead": 10.0,
    "ticker": 10.0,
    "asset_rail": 10.0,
    "links": 10.0,
    "story_urls": 10.0
  },
  "owner_core_gate": {
    "rule_source": "docs/OWNER_CORE.md",
    "required_component_score": 9.0,
    "image_generation_allowed": false
  }
}
```

## Remaining note

This pass completed the requested owner-core memory/prompt/QA/image-off execution. It did not turn on image generation or social posting. Future PMN work should start by reading `docs/OWNER_CORE.md` and this new auto-prompt/QA artifact, then use the public QA gate as the yes/no standard.
