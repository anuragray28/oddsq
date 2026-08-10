# PMN Local ChatGPT Image Worker Plan

Purpose: automate the owner's local-system side of PMN image generation while keeping PMN production safe and QA-gated.

## Current working flow

1. Hermes/VPS sends a PMN image prompt to Telegram.
2. Owner generates the image locally in ChatGPT.
3. Owner sends image back to the Hermes Telegram bot.
4. Hermes saves the image under PMN, runs QA, and only wires/publishes after approval.

This flow is verified with the first image:

- Telegram bot: @img12333333_bot
- Local-relayed image saved at: `/home/ubuntu/pmn/out/operator/image_tests/main_story_us_iran_nuclear_deal_manual_chatgpt_20260620_074053.png`
- QA report: `/home/ubuntu/pmn/out/operator/image_tests/main_story_us_iran_nuclear_deal_manual_chatgpt_20260620_074053_qa.md`

## Recommended automation levels

### Level 1 — reliable assisted automation, recommended now

- Hermes sends prompt to Telegram.
- Local machine has ChatGPT already open/logged in.
- A small local helper copies prompts from Telegram/clipboard into ChatGPT and watches the Downloads folder.
- Owner handles any CAPTCHA/login/model selection manually.
- Helper sends the downloaded image back to Hermes Telegram bot.

This removes repeated copy/upload work but does not try to bypass human verification or hidden web restrictions.

### Level 2 — local browser automation, possible but brittle

- Local Python + Playwright launches a persistent Chrome profile already logged into ChatGPT.
- Script pastes prompt, clicks generate, waits for image, downloads it, sends it to Telegram.
- This can break whenever ChatGPT UI changes.
- It must not bypass CAPTCHA, login challenges, rate limits, or product restrictions.
- Run visibly, not as a stealth scraper.

### Level 3 — real backend, best for production

- Configure FAL/OpenAI Images/Replicate/Stability/local ComfyUI.
- Hermes generates images directly through an API/backend.
- Strongest metadata, repeatability, QA, and queue management.

## Important Telegram note

Do not run a second script polling the same Hermes bot token while Hermes gateway is polling it; Telegram Bot API long polling allows only one active consumer. For a fully automated local worker, use one of these:

1. A separate worker bot token, e.g. `pmn_image_worker_bot`, just for local generation jobs; or
2. Telegram Desktop/UI automation on the owner account; or
3. A local webhook/tunnel such as Tailscale, Cloudflare Tunnel, or ngrok.

The cleanest design is a separate worker bot:

- Hermes bot -> owner/user-facing control and image return.
- Worker bot -> local PC job queue.
- Local PC listens to worker bot, generates in ChatGPT, then sends result back to Hermes bot or uploads to VPS.

## Implemented Windows worker package

Built and sent to Telegram:

- Source folder: `/home/ubuntu/pmn/tools/local_chatgpt_image_worker_windows/`
- Zip package: `/home/ubuntu/pmn/out/pmn_windows_image_worker.zip`
- VPS job sender: `/home/ubuntu/pmn/tools/send_local_image_job.py`

Current implementation uses a local HTTP job endpoint instead of Telegram polling, because polling the same Hermes bot from two places would conflict with the Hermes gateway.

Windows loop:

1. Owner runs `run_worker.ps1` on Windows.
2. Worker listens on `http://127.0.0.1:8765/job` with `X-PMN-Secret` auth.
3. Hermes/VPS can send jobs to the local worker through Tailscale, Cloudflare Tunnel, ngrok, or another private/tunneled URL.
4. Worker opens ChatGPT in a persistent visible Playwright Chromium profile.
5. Worker pastes/submits the prompt.
6. Owner handles any login/CAPTCHA/model issue manually if it appears.
7. Worker watches the configured Downloads folder for a new PNG/JPEG/WebP.
8. Worker sends the resulting image back to the Hermes Telegram bot with metadata caption: slug, source `manual_chatgpt_owner_local_worker`, status `ready_for_hermes_qa`.
9. Hermes saves, QA-checks, and only then imports/wires the image as a PMN manual override.

## Safety rules

- No CAPTCHA bypass.
- No hidden mass scraping of ChatGPT UI.
- Keep image generation/private testing separate from PMN publishing.
- Hermes QA/import must happen before any PMN public wiring.
- Keep production PMN image generation settings off until owner explicitly re-enables them.
