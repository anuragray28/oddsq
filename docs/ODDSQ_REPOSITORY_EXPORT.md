# OddsQ Repository Export

This repository contains the deployable OddsQ application source copied from the
active production working tree on 2026-08-10. It includes the Python backend,
frontend source and assets, tests, prompts, documentation, and deployment
templates. The working tree was used deliberately because the live checkout
contains production patches not represented by its historical Git index. The
base checkout commit was `4eb3c65f4c210a4649ba7724246e869b735c2ff0`.

The systemd templates under `ops/systemd/` were captured from the active units
under `/etc/systemd/system`; the application source was captured from
`/home/ubuntu/pmn`.

## Deliberately excluded

- SQLite/MySQL databases, journals, WAL/SHM files, and runtime locks.
- `out/` releases, `out/current`, candidates, operator reports, social queues,
  generated API payloads, and other cycle output.
- Backups, staging directories, screenshots, logs, uploads, temporary files,
  archives, and generated audit data.
- Environment files, API tokens, passwords, private keys, TLS certificates,
  and other machine-specific credentials.

The production database and generated releases are state, not source. They must
be migrated or rebuilt separately when provisioning another host.

## Deployment prerequisites

1. Install the Python dependencies from `requirements-production.txt`.
2. Create the runtime directories and configure secrets outside the repository,
   using `.env.example` only as a variable-name reference.
3. Set the target database path explicitly, normally through `PMN_DB_PATH`.
4. Install and review the templates under `ops/systemd/` and `ops/nginx/`.
5. Provision TLS certificates separately; the repository contains no certificate
   or private-key material.
6. Run the test suite and a read-only smoke check before enabling production
   timers.

This repository is not a production-state backup. Keep database and release
backups in protected storage with access controls independent of GitHub.

## Export verification

- Python compilation: passed for `pmn`, `scripts`, and `tests`.
- Test suite: `856 passed, 6 skipped, 3 failed`.
- The three failures are existing source/test contract mismatches: two tests
  still assert an older hourly timer/default interval contract, and one test
  expects a manual image override field that the exported implementation does
  not return. The export did not alter production logic to hide these failures.
