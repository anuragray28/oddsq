# PMN Runtime QA Report - 2026-06-14

Checked at: 2026-06-14T07:00Z
Scope: runtime/service state, latest cycle status, Hermes/Heisenberg mode, public QA outputs, homepage/story/API payload health, visible website display, obvious broken links or missing fields detectable from current outputs.

## Verdict

The PMN web process is running, and the latest generated local JSON artifacts look structurally healthy when read from disk as root. However, the public website is not displaying properly right now. The homepage JavaScript cannot load `/out/frontend/v2/home.json` or `/data.json` over HTTP because those generated files are owned by root with mode `0600`; the browser shows `Data failed to load` and empty content areas. Story pages and API JSON endpoints sampled over HTTP also return 404 for the same permission/access problem. Treat the current public site as broken/degraded despite internal public QA reporting `pass`.

## 1. Current runtime/service state

Confirmed:
- `pmn-web.service` is loaded and active/running.
- `pmn-web.service` command is `/usr/bin/python3 -m http.server 80 --bind ::`.
- It has been running since 2026-06-12 19:05:13 UTC.
- Port 80 is listening.
- `pmn-cycle.timer` is loaded, enabled, active/waiting.
- Timer next trigger reported around 2026-06-14 10:25:36 UTC.

Degraded / suspicious:
- `pmn-live.service` is not present, which is okay if production is intended to use `pmn-web.service` plus `pmn-cycle.timer`, but it confirms no separate live service exists.
- `pmn-cycle.service` is currently inactive/dead and recent journal entries show failures/termination after the last successful run.
- `systemctl cat` shows conflicting PMN Hermes settings: base service and `10-pmn-env.conf` set `PMN_HERMES_ENABLED=0`, but `20-ai-mode.conf` sets `PMN_HERMES_ENABLED=1` later.

Broken:
- Public payload files are not readable by the `ubuntu` web service user after the latest generation. This causes HTTP 404 responses from Python SimpleHTTPServer for files that exist on disk but are root-owned `0600`.

## 2. Latest cycle status

Confirmed working:
- A cycle completed successfully at 2026-06-14 06:22:58 UTC according to journal output.
- That completed cycle logged healthy components, published frontend and static API artifacts, and wrote public QA status pass.

Degraded / broken:
- A later `pmn-cycle.service` run at 2026-06-14 06:24:53 UTC failed with:
  - `KeyError: '3d'`
  - location: `pmn/history/provider.py`, `get_window_move`, missing `WINDOW_OFFSETS['3d']`
- A subsequent run started at 2026-06-14 06:25:36 UTC and was killed with `signal=TERM` at 2026-06-14 06:34:25 UTC.
- Despite those service failures, artifacts have mtimes around 2026-06-14 06:40:14-06:40:17 UTC, implying a later/manual/root generation or a cycle path outside the normal successful systemd journal path. Those newer artifacts are root-owned and not web-readable.

## 3. Hermes active or fallback

Confirmed:
- Latest `out/operator/component_health_latest.json` reports runtime config `PMN_HERMES_ENABLED=1`.
- Latest component health reports `publish_frontend` summary: `writer=hermes_cli`.

Degraded / suspicious:
- Latest `out/operator/token_roi_latest.json` reports `calls=0`, `total_tokens_estimated=0`, `accepted_decisions=0` and lesson: `No AI/Hermes decisions were logged; deterministic fallback or Hermes-disabled mode was used.`
- Therefore Hermes appears configured/enabled and the writer label says `hermes_cli`, but token ROI provides no evidence of actual AI decisions. Conservative status: Hermes active/configured, but effective AI contribution is unverified or fallback-like.

## 4. Heisenberg active or degraded

Confirmed:
- Latest component health reports `detect_heisenberg_long` healthy with summary: `Checked 10 markets; Heisenberg available=True.`
- Runtime config says `HEISENBERG_API_TOKEN_present=True` and `HEISENBERG_API_KEY_present=False`.

Degraded / suspicious:
- The successful 06:22 cycle had `Checked 1000 markets; Heisenberg available=False`.
- A later failed service run hit `KeyError: '3d'` in the Heisenberg long-window path.
- Latest local artifact says Heisenberg is available, but the recent service failure means this should be considered active but fragile/degraded until the `3d` window error is fixed or explained.

## 5. Public QA outputs

Confirmed working from disk / HTTP:
- `/out/operator/public_qa_latest.json` is publicly readable over HTTP and returns 200.
- Latest public QA file:
  - `checked_at`: 2026-06-14T06:40:17.322785Z
  - `status`: pass
  - `safe_to_publish`: yes
  - `score`: 10.0
  - `items_checked`: 83
  - lead headline: `US-Iran nuclear deal odds jump`
  - risks: []
  - warnings: []
  - surface counts: breaking 12, trending 9, assetPredictions 1, signals 60

Broken / false positive risk:
- Public QA says pass, but it did not catch that the homepage payload, fallback data payload, stories, and API files are not publicly readable. Public QA is not sufficient as a publication gate in the current state.

## 6. Homepage payload health

Confirmed locally:
- `/home/ubuntu/pmn/out/frontend/v2/home.json` exists, is valid JSON when read as root, size 1,174,241 bytes, mtime 2026-06-14T06:40:15Z.
- Local JSON has `status=healthy` and contains content counts including breaking 12, trending 9, assetPredictions 1, financeSection 9, marketTape 4, sourceHealth 1, signals 60.
- `/home/ubuntu/pmn/data.json` exists, is valid JSON when read as root, size 786,909 bytes, mtime 2026-06-14T06:40:14Z.

Broken publicly:
- HTTP GET `http://127.0.0.1/out/frontend/v2/home.json` returns 404.
- HTTP GET `http://127.0.0.1/data.json` returns 404.
- Browser console reports:
  - `PMN v2 payload unavailable, falling back to data.json ... home.json failed with 404`
  - `PMN payload fetch failed (/data.json ... data.json failed with 404)`
- File ownership/permissions explain this: `home.json`, `data.json`, API files, and sampled story files are root-owned with mode `0600`, while the web server runs as `ubuntu`.

## 7. Story-page generation health

Confirmed locally:
- Story HTML files exist in `/home/ubuntu/pmn/stories/`; count observed: 938 HTML files.
- API story JSON files exist in `/home/ubuntu/pmn/out/api/v1/stories/`; count observed: 119 JSON files.
- Home payload story URLs sampled had matching files on disk.

Broken publicly:
- Sampled story URLs from the home payload all returned HTTP 404, including:
  - `/stories/us-iran-nuclear-deal-before-2027.html`
  - `/stories/will-the-us-invade-iran-before-2027.html`
  - `/stories/will-paramount-close-warner-bros-acquisition-by-end-of-2026.html`
  - `/stories/will-openai-ipo-by-december-31-2026.html`
  - `/stories/fed-rate-hike-in-2026.html`
- Sampled story file permissions are root-owned `0600`, so the `ubuntu` web process cannot serve them.

## 8. API payload health

Confirmed locally:
- `/home/ubuntu/pmn/out/api/v1/health.json` valid JSON, generatedAt 2026-06-14T06:40:17.180651Z, Polymarket status healthy, last_count 2500.
- `/home/ubuntu/pmn/out/api/v1/stories.json` valid JSON with 32 stories.
- `/home/ubuntu/pmn/out/api/v1/signals.json` valid JSON with 1000 signals.
- `/home/ubuntu/pmn/out/api/v1/intel-feed.json` valid JSON with 1000 signals.
- `/home/ubuntu/pmn/out/api/v1/live-moves.json` valid JSON with 356 liveMoves.

Broken publicly:
- HTTP GETs to these endpoints return 404 because files are not readable by the web service user:
  - `/out/api/v1/health.json`
  - `/out/api/v1/stories.json`
  - `/out/api/v1/signals.json`
  - `/out/api/v1/intel-feed.json`
  - `/out/api/v1/live-moves.json`
  - sampled `/out/api/v1/stories/<slug>.json`

## 9. Obvious broken links or missing fields detectable from current outputs

Confirmed locally:
- A recursive scan of the local home payload found 269 story-like items with title/headline and URL-ish fields; no missing title/headline and no missing URL-ish fields in that scan.
- Sampled home story URLs had matching local files on disk.

Broken publicly:
- Links from homepage/story payloads to story pages are effectively broken for users because story HTML files return HTTP 404.
- API links/endpoints are effectively broken for users because API JSON files return HTTP 404.
- The homepage cannot populate the market desk because both primary and fallback payload URLs return HTTP 404.

Unverified:
- External source links to Polymarket were not exhaustively checked.
- All 938 story pages were not individually fetched over HTTP; sampled top story pages failed, and permissions indicate the failure is systemic for newly generated root-owned story files.
- All story/API schema fields were not exhaustively validated beyond top-level JSON parsing and rough missing title/URL checks.

## 10. Website display check

Broken enough to affect users:
- The homepage shell loads, but real content does not display properly.
- Visual browser check shows a red `Data failed to load` badge.
- Main content area shows: `PMN could not load the market desk. Please check the local server output.`
- `ASSET ODDS` area is empty.
- `BIGGEST BELIEF SHIFTS` only shows explanatory/static UI, not populated market cards.
- The footer/header render, but the data-driven site is broken.

## What is confirmed working

- `pmn-web.service` process is running and bound to port 80.
- `pmn-cycle.timer` is active/waiting.
- Static root `/` returns HTTP 200 and the base HTML shell loads.
- Operator QA JSON files under `/out/operator/` are publicly readable.
- Latest local generated payloads are present and valid JSON when read as root.
- Latest local component health says overall healthy, public QA pass, and source health healthy.
- Local generated story and API artifacts exist.

## What is degraded

- Latest normal systemd cycle history is not clean: one failure with `KeyError: '3d'`, followed by a TERM-killed run.
- Hermes status is ambiguous: configured/enabled and writer label says `hermes_cli`, but token ROI logs zero calls/decisions and says deterministic fallback or Hermes-disabled mode was used.
- Heisenberg status is mixed: latest local artifact says available, but prior completed cycle said unavailable and a later service run failed inside Heisenberg long-window handling.
- Public QA is degraded as a gate because it passed despite public payload/story/API fetch failures.

## What is broken

- Public homepage payload endpoint `/out/frontend/v2/home.json` returns 404.
- Public fallback payload `/data.json` returns 404.
- Public API endpoints under `/out/api/v1/*.json` return 404.
- Public story pages sampled under `/stories/*.html` return 404.
- The website display is broken for users: homepage shows `Data failed to load` and empty data sections.
- Root-owned `0600` generated artifacts are the immediate detectable cause.

## What is unverified

- Public access from the outside internet to `13.201.88.249` could not be browser-verified here because browser navigation to the public IP was blocked by the client; localhost HTTP checks and web-service logs confirm the server-side behavior.
- Exhaustive validation of every story page and every story/API payload field was not performed.
- Full external broken-link crawl was not performed.
- Whether the 06:40 artifacts were produced by an intended service path or a manual/root invocation is unverified.
- Whether Hermes made any real LLM-backed editorial decisions is unverified despite `PMN_HERMES_ENABLED=1`.

## What should be checked next manually

1. Fix or investigate ownership/permissions for generated public artifacts: they should be readable by the `ubuntu` web service user, not root-only `0600`.
2. Re-run public HTTP checks after permissions are corrected:
   - `/out/frontend/v2/home.json`
   - `/data.json`
   - `/out/api/v1/health.json`
   - `/out/api/v1/stories.json`
   - representative `/stories/*.html`
3. Re-open the homepage in a browser and verify there is no `Data failed to load` badge and that content cards populate.
4. Investigate why the latest normal `pmn-cycle.service` failed with `KeyError: '3d'` and why the following run was TERM-killed.
5. Resolve the PMN Hermes configuration conflict between `PMN_HERMES_ENABLED=0` and `PMN_HERMES_ENABLED=1`, then verify whether Hermes actually logs calls/decisions.
6. Re-check Heisenberg long-window handling, especially support for the `3d` window and whether availability is stable.
7. Update public QA so it performs true HTTP fetches as the public web user/path and fails if public payload/story/API URLs return 404.
