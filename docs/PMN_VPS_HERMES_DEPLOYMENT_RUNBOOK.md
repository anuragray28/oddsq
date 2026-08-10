# PMN VPS + Hermes Deployment Runbook

## Purpose
This document is the operational contract for running PMN on a small VPS while development continues. PMN should behave like an always-on prediction-market newsroom: fetch Polymarket, build event-first candidates, verify longer movement windows through Heisenberg only after cheap filtering, publish static homepage/story/API files, and let Hermes monitor the cycle without burning tokens unnecessarily.

## Locked Launch Decisions
- Launch source: Polymarket only.
- Kalshi: parked until its data quality/linking is fixed.
- Runtime database: SQLite, lightweight `pmn-live.db`.
- Heavy local historical DB: do not deploy `pmn.db`.
- Refresh cadence: 15 minutes.
- Heisenberg budget: max 50 verification calls per refresh.
- Image generation: off for now.
- Social posting: off for now.
- AI/Codex/Hermes usage: only after deterministic filtering creates compact packets or detects a real problem.

## VPS Layout
Recommended directory layout:

```text
/home/ubuntu/pmn/
  assets/
  dashboard/
  docs/
  out/
  pmn/
  scripts/
  stories/
  index.html
  api.html
  about.html
  pmn.local.json
  pmn-live.db
  logs/
```

Do not keep these on the VPS unless explicitly needed:

```text
pmn.db
*.db-shm
*.db-wal
__pycache__/
.pytest_cache/
raw archives
large screenshots
experimental local dumps
```

## Minimal Server Requirements
- Python 3.10+.
- Git optional, because this repo is currently deployed by file copy.
- No Python package install is required for the current static/orchestrator path unless new optional API server dependencies are introduced.
- Disk target: keep PMN runtime under 1GB.
- RAM target: PMN refresh should run inside 1GB RAM; current VPS has about 2GB.

## Runtime Config
Use `pmn.local.json` on the VPS with Linux paths:

```json
{
  "db_path": "/home/ubuntu/pmn/pmn-live.db",
  "extract_features": false,
  "max_pages_per_source": 25,
  "cached_long_history_market_limit": 1000,
  "cycle_interval_seconds": 900,
  "sources": ["polymarket"],
  "publish_frontend": true,
  "publish_api": true,
  "publish_social": false
}
```

Secrets must stay in environment variables or Hermes secret storage. Do not commit real tokens into repo files.

## Manual Commands
From `/home/ubuntu/pmn`:

```bash
python3 -m pmn.orchestrator.cli run-once
python3 -m pmn.orchestrator.cli latest
python3 -m pmn.orchestrator.cli health
python3 -m http.server 8787 --bind 0.0.0.0
```

If using a foreground loop:

```bash
python3 -m pmn.orchestrator.cli run-forever --interval 900
```

## Recommended Services
For launch, prefer a timer over a forever process. A timer is simpler on small VPS machines because each cycle starts fresh, releases memory, and is easier to inspect.

`pmn-cycle.service`:

```ini
[Unit]
Description=PMN 15-minute refresh cycle
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=ubuntu
WorkingDirectory=/home/ubuntu/pmn
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 -m pmn.orchestrator.cli run-once
```

`pmn-cycle.timer`:

```ini
[Unit]
Description=Run PMN refresh every 15 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=15min
Persistent=true

[Install]
WantedBy=timers.target
```

`pmn-web.service`:

```ini
[Unit]
Description=PMN static website
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/pmn
ExecStart=/usr/bin/python3 -m http.server 8787 --bind 0.0.0.0
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

## Health Checks
Every cycle should produce:
- `out/jobs/latest_cycle.json`
- `out/frontend/v2/home.json`
- `out/api/v1/signals.json`
- updated `stories/*.html`

Minimum public surface expectations:
- Homepage has enough stories to feel alive.
- Header ticker uses non-asset short labels.
- Asset rail uses asset-pricing markets only.
- Story cards have working local story URLs.
- Polymarket CTA URLs are absolute and valid.
- No public copy says `first read`, `new to us`, `no chart yet`, or `strongest branch`.

## Storage Rules
- Do not archive the full Polymarket universe permanently.
- Keep only runtime DB/cache/lifecycle memory.
- Run retention before storage exceeds 70%.
- Never delete DBs destructively without a backup and explicit confirmation.

## Hermes Role
Hermes should monitor, summarize, and escalate. Hermes should not freely rewrite the codebase every cycle.

Hermes can do autonomously:
- Run health commands.
- Read latest cycle JSON.
- Restart PMN services if they are down.
- Check web JSON/story output exists.
- Detect stale cycles, empty homepage, duplicate story labels, broken Polymarket URLs, and storage growth.
- Write a short incident note in `out/jobs/` or a docs checkpoint.

Hermes must ask Codex/user before:
- Changing backend scoring/routing logic.
- Changing article/story writer behavior.
- Running expensive Heisenberg-wide checks beyond budget.
- Turning on image generation.
- Turning on X/social posting.
- Deleting runtime DBs/backups.
- Adding new paid APIs or storing secrets.

## First Deploy Checklist
1. Copy lightweight PMN source to `/home/ubuntu/pmn`.
2. Write Linux `pmn.local.json`.
3. Run `python3 -m pmn.orchestrator.cli health`.
4. Run `python3 -m pmn.orchestrator.cli run-once`.
5. Verify `out/frontend/v2/home.json` and `stories/` are generated.
6. Start web service on port `8787`.
7. Open `http://13.206.207.94:8787/` if the Lightsail firewall allows it.
8. Enable the 15-minute timer only after one manual cycle succeeds.

