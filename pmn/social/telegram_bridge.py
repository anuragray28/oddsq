"""Secret-safe Telegram delivery for approved OddsQ intelligence posts."""

from __future__ import annotations

import json
import os
from typing import Any

import requests


TELEGRAM_API = "https://api.telegram.org/bot{BOT_TOKEN}"


class TelegramBridge:
    """Send social post text to a Telegram channel/chat."""

    def __init__(
        self,
        bot_token: str | None = None,
        chat_id: str | None = None,
        dry_run: bool = False,
    ) -> None:
        self.bot_token = bot_token or os.environ.get("PMN_TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id or os.environ.get("PMN_TELEGRAM_CHANNEL_ID", "")
        self.dry_run = dry_run
        self._base_url = TELEGRAM_API.format(BOT_TOKEN=self.bot_token) if self.bot_token else ""

    def send_post(self, post_id: str, text: str) -> dict[str, Any]:
        """Send a social post text to Telegram.

        Returns:
            {"ok": bool, "telegram_message_id": str|None, "error": str|None}
        """
        if self.dry_run:
            return {
                "ok": True,
                "telegram_message_id": f"dry_run_{post_id}",
                "error": None,
                "dry_run_text": text,
            }

        if not self.bot_token or not self.chat_id:
            return {
                "ok": False,
                "telegram_message_id": None,
                "error": "Telegram credentials not configured",
            }

        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "disable_web_page_preview": False,
        }

        try:
            resp = requests.post(
                f"{self._base_url}/sendMessage",
                json=payload,
                timeout=30,
            )
            status_code = int(resp.status_code)
            try:
                data = resp.json()
            except (TypeError, ValueError):
                data = {}

            if 200 <= status_code < 300 and data.get("ok"):
                message_id = data.get("result", {}).get("message_id")
                return {
                    "ok": True,
                    "telegram_message_id": str(message_id),
                    "error": None,
                    "status_code": status_code,
                    "retryable": False,
                }

            retry_after = data.get("parameters", {}).get("retry_after")
            delivery_unknown = status_code >= 500
            return {
                "ok": False,
                "telegram_message_id": None,
                "error": _safe_api_error(status_code, data),
                "status_code": status_code,
                # Telegram does not provide an idempotency key. A 5xx may be
                # returned after the platform accepted the message, so do not
                # automatically retry and risk a duplicate broadcast.
                "retryable": status_code == 429,
                "retry_after_seconds": _positive_int(retry_after),
                "delivery_unknown": delivery_unknown,
            }

        except requests.RequestException as exc:
            # A connection timeout is safe to retry because no request reached
            # Telegram. Read timeouts and generic transport failures can occur
            # after Telegram accepted the request, so they require review.
            definitely_not_delivered = isinstance(exc, requests.ConnectTimeout)
            return {
                "ok": False,
                "telegram_message_id": None,
                "error": _safe_request_error(exc),
                "status_code": _status_code(exc),
                "retryable": definitely_not_delivered,
                "retry_after_seconds": None,
                "delivery_unknown": not definitely_not_delivered,
            }

    def is_configured(self) -> bool:
        """Return True if bot_token and chat_id are both set."""
        return bool(self.bot_token and self.chat_id)

    def test_connection(self) -> dict[str, Any]:
        """Test Telegram API connectivity by calling getMe."""
        if not self.bot_token:
            return {"ok": False, "error": "No bot token configured"}

        try:
            resp = requests.get(
                f"{self._base_url}/getMe",
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            return {
                "ok": data.get("ok", False),
                "bot_username": data.get("result", {}).get("username"),
                "error": None,
            }
        except requests.RequestException as exc:
            return {"ok": False, "error": _safe_request_error(exc)}


def _status_code(exc: requests.RequestException) -> int | None:
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _safe_request_error(exc: requests.RequestException) -> str:
    """Return an operational error that cannot contain a bot-token URL."""
    status = _status_code(exc)
    if status is not None:
        return f"Telegram request failed with HTTP {status}"
    return f"Telegram request failed ({type(exc).__name__})"


def _safe_api_error(status_code: int, data: dict[str, Any]) -> str:
    description = str(data.get("description") or "Telegram API request failed")
    description = description.replace("\r", " ").replace("\n", " ").strip()[:300]
    return f"Telegram HTTP {status_code}: {description}"


def _positive_int(value: Any) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None
