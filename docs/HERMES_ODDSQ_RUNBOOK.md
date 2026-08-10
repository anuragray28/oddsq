# Hermes OddsQ Production Runbook

Version: 2026-08-02.1

## Latest Verified Checkpoint

As of release `20260803T040015Z`, the normal scheduled production cycle passed
public QA at `10.0/10.0` (`49` checks), promoted atomically, retained the
existing story inventory, published `8` new stories, updated `6`, and carried
forward `86` valid stories. Both venue sources were collected and normalized.
The hourly cycle timer and Telegram dispatcher timer are active. Current
Telegram delivery completed for message IDs `442` and `443`.

Remote disk usage is approximately `41%` with about `35 GB` free after bounded
cleanup. The hot database, active story rows, and current release were not
deleted or rewritten by cleanup.

Carry-forward probability truth is now checked against the exact historical
`market_window_scan_ledger` frame. A complete match of market, window, evidence
timestamp, current probability, previous probability, and delta is valid retained
evidence and is reported separately from live-state drift. Missing or
inconsistent frames remain a mismatch and add `public_evidence_unverified`.
Never copy only a newer current probability into an older movement frame.

The 05:00 UTC verification also found and patched one source-label defect in
Telegram post `444`: its stable ID was Kalshi but its header was Polymarket.
Future social evidence resolves the venue from stable identity first and the
quality gate blocks any source-label or source-host mismatch. Do not replay sent
posts automatically; correct a historical message only through an explicit
operator remediation.

## Start Every Session Read-Only

1. Read `docs/HERMES_ODDSQ_CONTEXT.md` and `PMN_NEWS_LIFECYCLE_POLICY.md`.
2. Inspect `systemctl is-active pmn-cycle.service` and both production timers.
3. Read the current release pointer plus the latest production, public QA,
   canonical health, and Telegram delivery reports.
4. Check disk, memory, swap, database size, validation clones, candidates, and
   release counts.
5. Do not edit, deploy, prune, or start a manual cycle while the service or lock
   is active.

Useful read-only commands:

```bash
systemctl status pmn-cycle.service --no-pager
systemctl list-timers pmn-cycle.timer oddsq-telegram-dispatch.timer --all --no-pager
readlink -f /home/ubuntu/pmn/out/current
journalctl -u pmn-cycle.service -n 120 --no-pager
df -h / && free -h
du -sh /home/ubuntu/pmn/pmn-live.db /home/ubuntu/pmn/out/validation-db /home/ubuntu/pmn/out/candidates
```

## Safe Code Change

1. Reproduce the defect locally against a current read-only mirror.
2. Write a focused regression test before or with the fix.
3. Run focused tests, prompt-registry validation, `py_compile`, and the complete
   test suite.
4. Render Home, About, API, and all five View All routes at desktop and mobile
   widths. Require HTTP 200, no console errors, no horizontal overflow, no
   empty cards, and correct Polymarket/Kalshi source treatment.
5. Wait for the live cycle to finish, stop only the hourly timer to create a
   deployment boundary, and confirm no cycle process owns the lock.
6. Take one small code-only rollback archive, deploy the bounded file set, run
   import/compile checks, then restart the timer immediately.
7. Let one normal hourly cycle validate the deployment. Do not run overlapping
   stress cycles.

## Required Post-Cycle Evidence

A cycle is accepted only when all of these are true:

- service exits successfully and `out/current` points to the new edition;
- public QA is 10/10 and safe to publish;
- canonical health has no real probability drift or lifecycle risk;
- all five window shelves are generated from lifecycle carry-forward plus fresh
  evidence, not wholesale replacement;
- Top Story is also present in its native window;
- Certain News has at most three panel cards and a separate ticker;
- New Unpriced Events has no crypto-launch, post-count, or expired live-sports
  filler;
- every public source URL, logo, source label, depth/volume unit, and CTA matches
  the actual venue;
- Telegram queues every newly published >=15-point story once, labels its
  source correctly, and dispatches without replay or silent loss;
- there are no Heisenberg requests or overlapping production processes.

## Failure Handling

- Provider failure or rejected editorial output: keep the last approved edition
  and record the earliest failure. Never publish deterministic filler.
- Public QA, lifecycle, source, or probability failure: do not promote the
  candidate. Preserve diagnostics long enough to investigate, then let bounded
  retention remove them.
- Cycle exceeds the hour: do not start another process. The systemd service and
  lock serialize work; inspect the slow stage and recover the next timer only
  after the first process exits.
- Telegram failure: keep the published website edition, leave the queue row
  retryable, and repair the dispatcher independently.
- Disk pressure: prune only known generated validation clones, stale candidate
  directories, and obsolete code backups. Never delete `pmn-live.db`, the
  current release, active story rows, editorial cache, or current-cycle files.

## Never Do

- Never run two production cycles together.
- Never edit `out/current` directly.
- Never merge or average Polymarket and Kalshi probabilities.
- Never treat Kalshi contract counts as Polymarket dollar volume.
- Never restore intelligence memos or internal story pages.
- Never expose credentials in prompts, logs, source, or reports.
- Never change TTLs, eligibility, or venue activation as an incidental fix.

## Gamma Ingestion Recovery

Gamma keyset requests use a bounded five-attempt exponential backoff. A
transient upstream 403 or gateway response must not be treated as a valid
empty market universe. Each source's normalization writes are enclosed in a
SQLite savepoint; if traversal fails after partial pages, roll back only that
source, mark its source health unhealthy, retain the last approved release,
and let the next scheduled cycle retry. Do not manually republish a failed
candidate or start an overlapping recovery cycle.

Verified recovery: the `07:00 UTC` scheduled cycle completed in `2372.05s`
with Polymarket and Kalshi source health restored, public QA `10/10`, zero
probability mismatches, 11 exact carry-forward frames, 0 unverified frames,
and a live release containing all five windows. The cycle queued no new
Telegram item because all candidates were duplicates or below the 15-point
broadcast gate; this is a valid zero-send result, not a dispatcher failure.
