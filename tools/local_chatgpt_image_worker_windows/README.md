# PMN Windows Local ChatGPT Image Worker

This package runs on your Windows PC. It lets Hermes/PMN send an image prompt to your local machine, opens ChatGPT in a visible browser session, watches for the generated image download, and sends the image back to the Hermes Telegram bot for QA/import.

This is intentionally visible and user-controlled:
- no CAPTCHA bypass
- no stealth scraping
- no hidden bulk abuse of ChatGPT UI
- PMN still QA-gates every image before public use

## What this automates

1. Receive a PMN image job over local HTTP (`POST /job`).
2. Open ChatGPT using a persistent browser profile.
3. Paste the prompt and submit it.
4. Watch your Downloads folder for a new `.png`, `.jpg`, `.jpeg`, or `.webp`.
5. Send the newest generated image back to the Hermes Telegram bot.

If ChatGPT asks for login/CAPTCHA/model choice, handle it manually in the visible browser. The worker continues watching for the downloaded image.

## Files

- `pmn_local_chatgpt_worker.py` — worker server + ChatGPT/browser + Telegram return.
- `config.example.json` — copy to `config.json` and fill in.
- `setup.ps1` — creates venv and installs Python dependencies.
- `run_worker.ps1` — starts the worker.
- `send_test_job.ps1` — sends a test job to your local worker.

## Windows setup

1. Install Python 3.11+ from https://python.org/ and tick “Add Python to PATH”.
2. Unzip this folder somewhere like:
   `C:\PMN\local_chatgpt_image_worker_windows`
3. Open PowerShell in that folder.
4. Run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\setup.ps1
copy config.example.json config.json
notepad config.json
```

5. Fill `config.json`:

- `hermes_bot_token`: the Hermes Telegram bot token from BotFather.
- `hermes_chat_id`: your Telegram numeric chat ID.
- `shared_secret`: any long random string; Hermes/VPS must send this in `X-PMN-Secret`.
- `downloads_dir`: usually `C:\Users\YOURNAME\Downloads`.

6. Start the worker:

```powershell
.\run_worker.ps1
```

7. First run: the browser opens ChatGPT. Log in manually once. The profile is saved under `chatgpt_profile` so future runs remain logged in.

## Test locally

In another PowerShell window:

```powershell
.\send_test_job.ps1
```

The worker should open ChatGPT, paste a test prompt, then wait for you/ChatGPT to download the image. Once a new image appears in Downloads, it sends it back to Hermes Telegram.

## Production PMN flow

- Hermes writes a real PMN prompt.
- Hermes/VPS POSTs the job to your local worker URL.
- Local worker generates/downloads through your ChatGPT account.
- Local worker returns image to Hermes Telegram.
- Hermes saves, vision-QAs, and only then wires a manual override into PMN.

To let the VPS reach your Windows PC, use one of:
- Tailscale Funnel/Tailscale Serve
- Cloudflare Tunnel
- ngrok
- or run both on the same private network/VPN

Do not expose this worker publicly without the `shared_secret` header.
