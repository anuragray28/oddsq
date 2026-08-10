#!/usr/bin/env python3
"""PMN Windows local ChatGPT image worker.

Visible/local automation only. This script does not bypass login, CAPTCHA,
rate limits, or product restrictions. It opens ChatGPT in a browser profile,
pastes a prompt, watches for a downloaded image, and sends the image back to
Hermes via Telegram Bot API.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass
class Config:
    host: str
    port: int
    shared_secret: str
    hermes_bot_token: str
    hermes_chat_id: str
    downloads_dir: Path
    browser_user_data_dir: Path
    chatgpt_url: str = "https://chatgpt.com/"
    open_browser: bool = True
    auto_submit_prompt: bool = True
    download_wait_seconds: int = 900
    poll_seconds: int = 2
    send_as_document: bool = False


def load_config(path: Path) -> Config:
    raw = json.loads(path.read_text(encoding="utf-8"))
    required = ["shared_secret", "hermes_bot_token", "hermes_chat_id", "downloads_dir"]
    missing = [k for k in required if not str(raw.get(k, "")).strip() or str(raw.get(k, "")).startswith("PASTE_") or str(raw.get(k, "")).startswith("CHANGE_ME")]
    if missing:
        raise SystemExit(f"config.json missing required values: {', '.join(missing)}")
    return Config(
        host=str(raw.get("host") or "127.0.0.1"),
        port=int(raw.get("port") or 8765),
        shared_secret=str(raw["shared_secret"]),
        hermes_bot_token=str(raw["hermes_bot_token"]),
        hermes_chat_id=str(raw["hermes_chat_id"]),
        downloads_dir=Path(os.path.expandvars(str(raw["downloads_dir"]))).expanduser(),
        browser_user_data_dir=Path(os.path.expandvars(str(raw.get("browser_user_data_dir") or "chatgpt_profile"))).expanduser(),
        chatgpt_url=str(raw.get("chatgpt_url") or "https://chatgpt.com/"),
        open_browser=bool(raw.get("open_browser", True)),
        auto_submit_prompt=bool(raw.get("auto_submit_prompt", True)),
        download_wait_seconds=int(raw.get("download_wait_seconds") or 900),
        poll_seconds=int(raw.get("poll_seconds") or 2),
        send_as_document=bool(raw.get("send_as_document", False)),
    )


def safe_slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip("-")
    return value[:80] or "pmn-image-job"


def newest_image_since(downloads_dir: Path, since: float) -> Path | None:
    if not downloads_dir.exists():
        return None
    candidates: list[Path] = []
    for p in downloads_dir.iterdir():
        if not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        # Ignore temporary/partial downloads and old files.
        if st.st_mtime >= since and st.st_size > 10_000 and not p.name.endswith(('.crdownload', '.tmp')):
            candidates.append(p)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def send_telegram_file(cfg: Config, image_path: Path, caption: str) -> dict[str, Any]:
    method = "sendDocument" if cfg.send_as_document else "sendPhoto"
    field_name = "document" if cfg.send_as_document else "photo"
    url = f"https://api.telegram.org/bot{cfg.hermes_bot_token}/{method}"
    boundary = "----PMNLocalWorkerBoundary7MA4YWxkTrZu0gW"
    body: list[bytes] = []

    def add_field(name: str, value: str) -> None:
        body.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))

    def add_file(name: str, path: Path) -> None:
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{path.name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode("utf-8")
        )
        body.append(data)
        body.append(b"\r\n")

    add_field("chat_id", cfg.hermes_chat_id)
    add_field("caption", caption[:1000])
    add_file(field_name, image_path)
    body.append(f"--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        url,
        data=b"".join(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def open_chatgpt_and_submit(cfg: Config, prompt: str) -> None:
    from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError

    cfg.browser_user_data_dir.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            str(cfg.browser_user_data_dir),
            headless=not cfg.open_browser,
            accept_downloads=True,
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(cfg.chatgpt_url, wait_until="domcontentloaded")
        if not cfg.auto_submit_prompt:
            print("[PMN] Browser opened. auto_submit_prompt=false, paste manually.")
            await context.close()
            return

        selectors = [
            'div[contenteditable="true"]',
            'textarea',
            '[data-testid="prompt-textarea"]',
            '.ProseMirror',
        ]
        box = None
        for selector in selectors:
            try:
                loc = page.locator(selector).last
                await loc.wait_for(timeout=20000)
                box = loc
                break
            except PlaywrightTimeoutError:
                continue
        if box is None:
            print("[PMN] Could not find ChatGPT prompt box. Log in/solve any challenge, paste manually, then download the image.")
            await context.close()
            return
        await box.click()
        await page.keyboard.insert_text(prompt)
        await page.keyboard.press("Enter")
        print("[PMN] Prompt submitted to ChatGPT. If it did not submit, press Enter manually in the browser.")
        # Keep browser open briefly; generation/download happens in visible browser.
        await page.wait_for_timeout(5000)
        await context.close()


def run_job(cfg: Config, job: dict[str, Any]) -> dict[str, Any]:
    prompt = str(job.get("prompt") or "").strip()
    if not prompt:
        return {"ok": False, "error": "missing prompt"}
    slug = safe_slug(str(job.get("slug") or job.get("headline") or "pmn-image-job"))
    start = time.time()
    print(f"[PMN] Job started: {slug}")
    print(f"[PMN] Watching downloads: {cfg.downloads_dir}")

    # Launch browser automation in this thread via asyncio.
    try:
        import asyncio
        asyncio.run(open_chatgpt_and_submit(cfg, prompt))
    except Exception as exc:
        print(f"[PMN] Browser automation warning: {exc!r}")
        print("[PMN] Continue manually in ChatGPT; worker will still watch Downloads.")

    deadline = time.time() + cfg.download_wait_seconds
    found = None
    while time.time() < deadline:
        found = newest_image_since(cfg.downloads_dir, start)
        if found:
            break
        time.sleep(cfg.poll_seconds)
    if not found:
        return {"ok": False, "error": "timed out waiting for downloaded image", "seconds": cfg.download_wait_seconds}

    caption = (
        f"PMN local ChatGPT image worker result\n"
        f"slug: {slug}\n"
        f"source: manual_chatgpt_owner_local_worker\n"
        f"file: {found.name}\n"
        f"status: ready_for_hermes_qa"
    )
    telegram = send_telegram_file(cfg, found, caption)
    print(f"[PMN] Sent image back to Hermes Telegram: {found}")
    return {"ok": True, "slug": slug, "image_path": str(found), "telegram_ok": telegram.get("ok")}


class WorkerHandler(BaseHTTPRequestHandler):
    cfg: Config

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            return self._json(200, {"ok": True, "service": "pmn-local-chatgpt-image-worker"})
        return self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/job":
            return self._json(404, {"ok": False, "error": "not found"})
        if self.headers.get("X-PMN-Secret") != self.cfg.shared_secret:
            return self._json(403, {"ok": False, "error": "bad secret"})
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 200_000:
            return self._json(400, {"ok": False, "error": "invalid body length"})
        try:
            job = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            return self._json(400, {"ok": False, "error": f"bad json: {exc}"})

        # Run job in background so HTTP caller returns quickly.
        def worker() -> None:
            try:
                result = run_job(self.cfg, job)
                print("[PMN] Job result:", json.dumps(result, indent=2))
            except Exception as exc:
                print(f"[PMN] Job failed: {exc!r}", file=sys.stderr)

        threading.Thread(target=worker, daemon=True).start()
        return self._json(202, {"ok": True, "accepted": True})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()
    cfg = load_config(Path(args.config))
    cfg.downloads_dir.mkdir(parents=True, exist_ok=True)
    WorkerHandler.cfg = cfg
    server = ThreadingHTTPServer((cfg.host, cfg.port), WorkerHandler)
    print(f"[PMN] Local ChatGPT image worker listening on http://{cfg.host}:{cfg.port}")
    print("[PMN] Health: GET /health; Jobs: POST /job with X-PMN-Secret")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[PMN] Stopping worker")


if __name__ == "__main__":
    main()
