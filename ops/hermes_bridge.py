#!/usr/bin/env python3
"""OddsQ editorial bridge shim — drop-in replacement for the Hermes CLI.

The production writer calls:
  hermes chat -Q --provider P -m M [-t T] [--ignore-rules] --max-turns N -q PROMPT

This shim preserves that exact interface but, instead of calling a provider
API, writes the request to out/bridge/requests/<id>.json and waits for a
human/agent-authored response at out/bridge/responses/<id>.json. It exists
because all provider quotas (Kimi coding until 2026-07-19, OpenAI Codex until
2026-07-23) are exhausted; the OddsQ owner authorized bridging the editorial
pass through a Kimi-class agent session. Every request and response is logged
under out/bridge/ for audit.
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/pmn")
BRIDGE = ROOT / "out" / "bridge"
REQUESTS = BRIDGE / "requests"
RESPONSES = BRIDGE / "responses"
WAIT_SECONDS = int(os.environ.get("PMN_BRIDGE_WAIT_SECONDS", "1500"))
POLL_SECONDS = float(os.environ.get("PMN_BRIDGE_POLL_SECONDS", "2"))


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_args(argv: list[str]) -> dict[str, str]:
    parsed = {"provider": "", "model": "", "prompt": ""}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "-q" and i + 1 < len(argv):
            parsed["prompt"] = argv[i + 1]
            i += 2
            continue
        if arg in ("--provider", "-m", "--max-turns", "-t") and i + 1 < len(argv):
            if arg == "--provider":
                parsed["provider"] = argv[i + 1]
            elif arg == "-m":
                parsed["model"] = argv[i + 1]
            i += 2
            continue
        i += 1
    return parsed


def main() -> int:
    args = _parse_args(sys.argv[1:])
    if not args["prompt"]:
        print("hermes_bridge: no -q prompt supplied", file=sys.stderr)
        return 2

    REQUESTS.mkdir(parents=True, exist_ok=True)
    RESPONSES.mkdir(parents=True, exist_ok=True)

    request_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:8]
    request_path = REQUESTS / f"{request_id}.json"
    response_path = RESPONSES / f"{request_id}.json"

    request_path.write_text(
        json.dumps(
            {
                "id": request_id,
                "created_at": _utc(),
                "provider": args["provider"],
                "model": args["model"],
                "prompt": args["prompt"],
                "wait_deadline": WAIT_SECONDS,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    deadline = time.time() + WAIT_SECONDS
    while time.time() < deadline:
        if response_path.exists():
            try:
                payload = json.loads(response_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                time.sleep(POLL_SECONDS)
                continue
            text = str(payload.get("response") or "")
            if not text.strip():
                print(f"hermes_bridge: empty response for {request_id}", file=sys.stderr)
                return 1
            sys.stdout.write(text)
            if not text.endswith("\n"):
                sys.stdout.write("\n")
            return 0
        time.sleep(POLL_SECONDS)

    print(
        f"hermes_bridge: response timeout after {WAIT_SECONDS}s for {request_id}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
