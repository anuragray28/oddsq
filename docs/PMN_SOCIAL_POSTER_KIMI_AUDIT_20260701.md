# PMN Social Poster / Kimi Issue Audit — 2026-07-01T14:04Z

## Scope

Owner asked to resume from the prior PMN state, read logs, and check Kimi's issue list for a newly built `pmn_social_poster` social poster.

This audit checked the live VPS/repo state at `/home/ubuntu/pmn` and the wider `/home/ubuntu` + `/tmp` filesystem for the package/files named in Kimi's report.

## Prior PMN state recovered from logs

Latest PMN working-log entries show the active work before this prompt was not a social-poster deployment; it was the production 1h/8h stale-precomputed fix and verified no-Hermes/no-image cycle.

Key recovered state:

- Latest full production fix completed: 2026-07-01.
- Full tests after that fix: 285/285 OK.
- `pmn-cycle.timer` is active on the 4-hour cadence.
- `pmn-heisenberg-ingest.timer` is active.
- Latest operator report at 2026-07-01T12:36Z says:
  - `safe_to_publish: yes`
  - `public_quality_score: 9.5`
  - `PMN_HERMES_ENABLED: 0`
  - `HEISENBERG_API_TOKEN_present: True`
  - `writer_mode: rule_based`
  - degraded mainly because deterministic fallback copy is used.

## Critical finding: Kimi's package is not present on this VPS

I searched for the exact files/package named in the Kimi report:

- `pmn_social_poster/`
- `poster.py`
- `state.py` under a social poster package
- `formatters.py`
- `selectors.py`
- `platforms/x_client.py`
- `platforms/linkedin_client.py`
- `linkedin_client.py`
- `record_posted`
- `record_cycle`

Result:

- No `pmn_social_poster` package exists under `/home/ubuntu/pmn`, `/home/ubuntu`, or `/tmp`.
- `python3` import check returned `pmn_social_poster -> None`.
- No `poster.py` exists under `/home/ubuntu` or `/tmp`.
- No `linkedin_client.py` exists under `/home/ubuntu` or `/tmp`.

Therefore I cannot honestly confirm or patch Kimi's specific line-level bugs on the VPS because that code is not present here.

If Kimi built those files in `C:\Users\anura\Documents\kimi\workspace\...`, they still need to be copied/synced to the VPS/repo before Hermes can run, test, or patch them.

## What social code actually exists here

The current PMN repo has an older/social-scaffold package at:

- `/home/ubuntu/pmn/pmn/social/cli.py`
- `/home/ubuntu/pmn/pmn/social/x_client.py`
- `/home/ubuntu/pmn/pmn/social/selector.py`
- `/home/ubuntu/pmn/pmn/social/copy.py`
- `/home/ubuntu/pmn/pmn/social/card_render.py`
- `/home/ubuntu/pmn/pmn/social/approval.py`
- `/home/ubuntu/pmn/pmn/social/schema.py`
- `/home/ubuntu/pmn/pmn/publish/social_queue.py`

Current social layer standards say social remains disabled until owner explicitly asks, and queued drafts are allowed but automatic posting is forbidden by default.

## Verification run

Commands run:

```bash
cd /home/ubuntu/pmn
python3 - <<'PY'
import importlib.util
for name in ['pmn_social_poster','pmn.social','pmn.social.cli','pmn.social.x_client']:
    spec=importlib.util.find_spec(name)
    print(name, '->', spec.origin if spec else None)
PY

python3 -m pmn.social.cli --help
python3 -m pmn.social.cli post-approved --dry-run --limit 1
python3 -m unittest tests.test_social_engine test_pmn_social_copy test_pmn_social_selector test_pmn_social_approval -v
python3 -m unittest discover -s tests -v
```

Observed results:

- `pmn_social_poster -> None`
- `pmn.social -> /home/ubuntu/pmn/pmn/social/__init__.py`
- Social CLI help loads.
- `post-approved --dry-run --limit 1` returned `Posted: 0, Failed: 0`.
- Targeted social tests: 12/12 OK.
- Full PMN test suite: 285/285 OK.

## Assessment of Kimi's listed issues against the actual VPS state

| Kimi issue | VPS status | Notes |
|---|---:|---|
| Wrong circular import in `pmn_social_poster/state.py` | Not verifiable here | File/package absent. The reported bug is plausible if Kimi's code really contains `from ..poster import _utc_now, make_cycle_id` inside a same-package state module. |
| `make_cycle_id` missing in `poster.py` | Not verifiable here | File/package absent. Plausible if Kimi's code imports it from the wrong module. |
| No Python logging | Partly true for current social scaffold | Existing `/pmn/social` mostly returns dicts/prints from CLI, not structured logging. Since posting is disabled by default, this is not currently a live production break. |
| Malformed JSON handling in `_read_pmn_output()` | Not verifiable here | No `_read_pmn_output()`/poster package exists here. Current PMN main publisher uses atomic writes and has its own tests. |
| No retry logic for API failures | True for current X scaffold | `/pmn/social/x_client.py` catches exceptions but does not retry or back off. Current posting is disabled by default. |
| No image/media upload | True for current X scaffold | Existing social can render cards to HTML/SVG/optional PNG, but `post_x()` posts text only. No LinkedIn client exists. |
| LinkedIn refresh missing | Not applicable here | No LinkedIn client exists on VPS. |
| No CLI/argument parsing | False for current social scaffold | `/pmn/social/cli.py` exists and supports queue/render/approve/reject/post-approved/dry-run. Kimi's separate poster may still lack it. |
| Confusing URL logic in `formatters.py` | Not verifiable here | No `formatters.py` exists here. |
| Empty PMN output/schema-change handling | Not verifiable for Kimi code | Existing PMN public pipeline is covered by frontend/API/operator tests, but Kimi's separate poster absent. |
| X char count wide Unicode | True as a future hardening item | Current `build_x_text()` uses Python `len()`, not X weighted length rules. |
| No test suite | False for current repo | Full suite exists and passes 285/285; targeted social tests pass 12/12. Kimi's separate package may have no tests. |
| Blind timer/content hash | Not applicable to current disabled social scaffold | Existing PMN site cycle is timer-based; social auto-posting is disabled. If a new social poster is adopted, content-hash/idempotency is required. |
| Topic classification diverges from PMN | Risk for any new separate poster | Current social selector reads DB signal/market fields but is not the new package Kimi described. Any new poster must reuse PMN event_thinking/topic fields instead of reinventing. |
| No X threads | True for current X scaffold | Only one text post supported. |
| Hardcoded English | True for current X scaffold | PMN is currently English-only in public copy. |

## Safety decision

I did not patch Kimi's P0/P1 issues because the referenced code is absent from the VPS. Patching the older `/pmn/social` package as if it were Kimi's `pmn_social_poster` would risk changing the wrong component.

The correct next action is to either:

1. Copy/sync Kimi's `pmn_social_poster` package into `/home/ubuntu/pmn` and then run import/tests against it; or
2. Decide to abandon Kimi's separate package and extend the existing `/home/ubuntu/pmn/pmn/social` scaffold instead.

Given PMN's owner standards, option 2 is probably cleaner unless Kimi's package has substantial functionality not represented in the current scaffold. PMN should not have two divergent social poster systems.

## Recommended next implementation order if social posting is explicitly enabled

1. Keep social posting disabled by default; continue owner approval/manual dry-run first.
2. Choose one canonical social module. Prefer extending `pmn/social` rather than adding `pmn_social_poster` unless there is a strong reason.
3. Add structured logging to social CLI/client paths.
4. Add retry/backoff and rate-limit handling to X client.
5. Add media upload support using already-rendered PMN social cards, but do not generate images unless owner re-enables image generation.
6. Add content-hash/idempotency so unchanged PMN output is skipped and duplicate posts are impossible.
7. Add LinkedIn only after token-refresh handling and dry-run tests exist.
8. Add tests before live posting: formatter URL validation, malformed JSON/output handling if reading artifacts, retry behavior, idempotency, media-disabled fallback, approval gate, and no-posting-without-env flag.

## Bottom line

Kimi's critique may be correct for the code they built, but that code is not present on the VPS. The live PMN repo's existing social layer imports, CLI dry-run, targeted social tests, and full test suite are currently green. The real production risk is architectural divergence: do not adopt a separate untested `pmn_social_poster` until it is synced here, deduped against `pmn/social`, and protected by tests.

## Follow-up hardening applied — 2026-07-01T15:38:50Z

After the owner said "do it", I did not fabricate the missing `pmn_social_poster` package. Instead I hardened the canonical existing PMN social layer under `/home/ubuntu/pmn/pmn/social`:

- `copy.py`: X weighted character counting, safer trimming, and strict public `http(s)` URL inclusion.
- `x_client.py`: structured logging, transient retry/backoff, explicit live-post gate, and optional media upload from existing local card/image files.
- `cli.py`: explicit `--live-post`, `--db-path`, `--log-level`, `pending`, media/retry flags, and dry-run now keeps approved posts approved instead of treating previews as failures.
- `tests/test_social_poster_hardening.py`: regression coverage for weighted length, URL filtering, dry-run state safety, X retry behavior, and media dry-run reporting.

Verification after this follow-up:

- Targeted social tests: 17/17 OK.
- Full PMN tests: 294/294 OK.
- `python3 -m pmn.social.cli --help`: OK.
- `python3 -m pmn.social.cli post-approved --dry-run --limit 1`: `Posted: 0, Failed: 0, Dry-run kept approved: 0`.
- `python3 -m pmn.orchestrator.cli public-qa`: pass, `safe_to_publish=yes`, score 9.0.

Still not done by design: no social posting was enabled, no LinkedIn client was added, and no separate `pmn_social_poster` package was introduced.
