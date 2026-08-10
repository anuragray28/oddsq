# PMN Runtime Fix Report — 2026-06-14

## Root cause

The public files were in the correct publish path, but the files were not web-readable by the running PMN web service.

Evidence before the fix:

- `pmn-web.service` was running as `User=ubuntu` from `WorkingDirectory=/home/ubuntu/pmn`.
- The HTTP server was correctly serving `/home/ubuntu/pmn` on port 80.
- Public artifacts existed at the expected paths, but key files were `root:root` and mode `0600`, for example:
  - `/home/ubuntu/pmn/data.json`
  - `/home/ubuntu/pmn/out/frontend/v2/home.json`
  - `/home/ubuntu/pmn/out/api/v1/live-moves.json`
  - `/home/ubuntu/pmn/out/api/v1/intel-feed.json`
  - `/home/ubuntu/pmn/out/api/v1/stories.json`
- Because Python `http.server` was running as `ubuntu`, it could not read root-owned `0600` files. Python `SimpleHTTPRequestHandler` reports unreadable files as HTTP 404, which matched the symptom: homepage HTML loaded, but JSON/story/API payloads returned 404 or caused frontend data load failure.

The deeper publish-path bug was in `pmn.publish.atomic.write_atomic`: it used `tempfile.mkstemp()`, whose default mode is `0600`, then `os.replace()` published the temp file without setting a public artifact mode. If a PMN cycle or manual publish was run as root, the final static artifacts became `root:root 0600`. Even when run as `ubuntu`, the files were still `0600`, which was too fragile for a static public website deployment.

The publish path itself was correct. The problem was ownership and mode of files written into that path.

## Files/services changed

Code changed:

- `/home/ubuntu/pmn/pmn/publish/atomic.py`
  - `write_atomic()` now sets the temp file mode to `0644` with `os.fchmod()` before `os.replace()` publishes it.
  - This makes all static artifacts written through `write_atomic()` / `write_json_atomic()` web-readable immediately at publish time, independent of writer umask and resilient to accidental root-run publishes.

Tests changed/added:

- `/home/ubuntu/pmn/tests/test_atomic_publish_permissions.py`
  - Added regression coverage that `write_atomic()` and `write_json_atomic()` publish `0644` files even under restrictive `umask 077`.
- `/home/ubuntu/pmn/tests/test_public_hard_reset.py`
  - Updated the default cycle interval regression test to assert the intended 4-hour production cadence (`14400` seconds), matching the current PMN runtime mode.

Systemd deployment changed:

- `/etc/systemd/system/pmn-cycle.service.d/30-publish-permissions.conf`
  - Added `UMask=0022` for the PMN cycle service.
- `/etc/systemd/system/pmn-web.service.d/10-runtime-safety.conf`
  - Added `UMask=0022` for the PMN web service.
- Ran `systemctl daemon-reload` after adding the drop-ins.

Existing public artifacts repaired:

- Re-owned public static surfaces to `ubuntu:ubuntu`:
  - `/home/ubuntu/pmn/data.json`
  - `/home/ubuntu/pmn/index.html`
  - `/home/ubuntu/pmn/out/frontend`
  - `/home/ubuntu/pmn/out/api`
  - `/home/ubuntu/pmn/stories`
  - `/home/ubuntu/pmn/assets`
- Set public directories to `0755` and public files to `0644`.

## Exact fix applied

1. Fixed the atomic static publisher so new PMN public artifacts are created with web-safe permissions:

   - Before: `tempfile.mkstemp()` created `0600` temp files and `os.replace()` published them as-is.
   - After: `write_atomic()` writes content, calls `os.fchmod(fd, 0o644)`, closes the descriptor, then atomically replaces the target path.

2. Added systemd runtime umask guards:

   - `pmn-cycle.service` now has `UMask=0022`.
   - `pmn-web.service` now has `UMask=0022`.

3. Repaired already-published broken artifacts so the live site recovered immediately:

   - `chown -R ubuntu:ubuntu` on the public static surfaces.
   - `chmod 0755` on public directories.
   - `chmod 0644` on public files.

4. Kept PMN in the requested 4-hour Hermes + Heisenberg mode:

   - `pmn-cycle.timer` remains enabled and active with a 4-hour cadence.
   - `pmn-cycle.service` still resolves to `PMN_HERMES_ENABLED=1`.
   - Latest successful cycle reported `publish_frontend.writer_mode = "hermes_cli"`.
   - Latest successful cycle reported `detect_heisenberg_long.heisenberg_available = true`, provider `heisenberg`, windows `3d`, `7d`, `10d`, `15d`, `21d`, `30d`.

## Verification performed

Service/runtime verification:

- `systemctl show pmn-cycle.service` confirmed:
  - `User=ubuntu`
  - `WorkingDirectory=/home/ubuntu/pmn`
  - `Environment=PYTHONUNBUFFERED=1 PMN_HERMES_ENABLED=1`
  - `EnvironmentFiles=/etc/pmn/pmn.env (ignore_errors=yes)`
  - `UMask=0022`
- `systemctl show pmn-web.service` confirmed:
  - `User=ubuntu`
  - `WorkingDirectory=/home/ubuntu/pmn`
  - `UMask=0022`
- `systemctl status pmn-cycle.timer` confirmed the timer is active and waiting, with the next trigger about 4 hours after the manual successful cycle.
- Manual `sudo systemctl start pmn-cycle.service` completed successfully:
  - `Result=success`
  - `ExecMainStatus=0`

Permission verification after repair and after a new PMN cycle:

- Key public artifacts are now `0644 ubuntu:ubuntu`:
  - `/home/ubuntu/pmn/data.json`
  - `/home/ubuntu/pmn/out/frontend/v2/home.json`
  - `/home/ubuntu/pmn/out/api/v1/live-moves.json`
  - `/home/ubuntu/pmn/out/api/v1/intel-feed.json`
  - `/home/ubuntu/pmn/out/api/v1/stories.json`
  - story HTML files under `/home/ubuntu/pmn/stories/`
- `find /home/ubuntu/pmn/out/frontend /home/ubuntu/pmn/out/api /home/ubuntu/pmn/stories -type f ! -perm -004` returned no remaining non-world-readable public artifacts.

HTTP verification after the successful cycle:

- Local HTTP checks returned 200:
  - `/` → `200 text/html`
  - `/out/frontend/v2/home.json` → `200 application/json`
  - `/out/api/v1/live-moves.json` → `200 application/json`
  - `/out/api/v1/intel-feed.json` → `200 application/json`
  - `/out/api/v1/stories.json` → `200 application/json`
- Lead story and detail API checks returned 200:
  - `/stories/us-iran-nuclear-deal-before-2027.html` → `200 text/html`
  - `/out/api/v1/stories/us-iran-nuclear-deal-before-2027.json` → `200 application/json`
- Public IPv4 smoke checks returned 200:
  - `http://13.201.88.249/` → `200 text/html`
  - `http://13.201.88.249/out/frontend/v2/home.json` → `200 application/json`

Frontend/browser verification:

- Loaded `http://127.0.0.1/` in browser.
- Browser rendered the homepage lead story: `US-Iran nuclear deal odds jump`.
- Browser check confirmed `document.body.innerText.includes("Data failed to load") === false`.
- Browser console reported no JavaScript errors and no console messages.
- Browser resource timing showed `/out/frontend/v2/home.json?...` was fetched successfully.

Automated verification:

- `python3 -m unittest tests.test_atomic_publish_permissions -v` passed.
- `python3 -m unittest discover tests -v` passed: 195 tests OK.
- `python3 -m pmn.orchestrator.cli public-qa` returned:
  - `status: pass`
  - `safe_to_publish: yes`
  - `score: 10.0`
  - `items_checked: 81`
  - `risks: []`
  - `warnings: []`

## Residual risk

- PMN is not currently in a git checkout at `/home/ubuntu/pmn`, so these source/test edits and systemd drop-ins are live filesystem changes, not committed repository changes.
- The fix covers the static public publisher paths that use `write_atomic()` / `write_json_atomic()` and adds service-level umask protection. If future code writes public artifacts with custom open/write logic outside this publisher, it should either use `write_atomic()` or explicitly set `0644`.
- A previous cycle log showed a transient `KeyError: '3d'` from the Heisenberg path before this fix session, but the manual post-fix cycle completed successfully with Heisenberg available. No residual runtime failure was present after verification.
