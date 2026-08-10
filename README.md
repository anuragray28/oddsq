# OddsQ

OddsQ is a headline-first prediction-market intelligence platform. It reads
Polymarket and Kalshi market movements, normalizes them into durable identities,
connects related markets, applies editorial and lifecycle rules, and publishes
source-linked stories and market surfaces.

This repository contains the current deployable application source exported from
the active production checkout. It is the codebase, not a copy of production
state.

## What is here

- `pmn/` - backend packages for collection, normalization, market intelligence,
  event thinking, curation, editorial writing, QA, lifecycle, publishing,
  Telegram/social delivery, storage, and operator telemetry.
- `scripts/production_cycle.py` - canonical production-cycle entry point.
- `index.html`, `window-*.html`, `about.html`, `api.html`, `assets/` - public
  static frontend and visual assets.
- `tests/` - backend, frontend-contract, lifecycle, retention, source, and
  social tests.
- `ops/systemd/`, `systemd/`, `ops/nginx/` - reviewed deployment templates for
  the cycle, retention, Telegram dispatcher, maintenance window, and Nginx.
- `prompts/`, `config/`, and `docs/` - editorial contracts, Hermes context,
  standards, runbooks, and architecture notes.

## Runtime state is separate

Production SQLite/MySQL databases, WAL/SHM files, generated releases, current
release pointers, operator reports, candidate queues, social queues, logs,
backups, locks, screenshots, uploads, and temporary files are intentionally not
committed. They are operational state and must be migrated or rebuilt separately.

Secrets are also outside Git. Use `.env.example` for variable names only, then
provide real values through protected host configuration such as `/etc/pmn/*.env`.
TLS certificates and private keys are provisioned separately.

See [the repository export guide](docs/ODDSQ_REPOSITORY_EXPORT.md) before
provisioning another host.

## Local setup

```powershell
python -m venv .venv
\.venv\Scripts\Activate.ps1
pip install -r requirements-production.txt
pytest -q
```

Do not point a local checkout at the production database. Use a disposable test
database or fixtures when exercising the pipeline.

## Production shape

The hourly `pmn-cycle.timer` invokes the oneshot cycle service. A cycle builds a
candidate/release workspace, runs the source and editorial pipeline, performs
public QA, and atomically promotes a release only when its publication contract
passes. Retention and Telegram dispatch are separate guarded units. Nginx serves
the static frontend and the promoted `out/current` API payloads.

Review the templates and environment requirements before enabling any unit on a
new host. Never copy a production database or credentials into this repository.

## Current verification

- Python compilation passed for `pmn`, `scripts`, and `tests`.
- Current local suite result: `856 passed, 6 skipped, 3 failed`.
- The three failures are documented in
  [the export guide](docs/ODDSQ_REPOSITORY_EXPORT.md); they are existing timer,
  default-interval, and manual-image contract mismatches, not ignored failures
  from the repository transfer.
