"""Tests for pmn.social.telegram_bridge — Telegram sender."""

import pytest
import requests

from pmn.social.telegram_bridge import TelegramBridge


class TestTelegramBridgeDryRun:
    def test_dry_run_returns_dry_run_id(self):
        bridge = TelegramBridge(bot_token="fake", chat_id="123", dry_run=True)
        result = bridge.send_post("post_001", "Test message")
        assert result["ok"] is True
        assert result["telegram_message_id"].startswith("dry_run_")
        assert result["dry_run_text"] == "Test message"

    def test_dry_run_no_error(self):
        bridge = TelegramBridge(dry_run=True)
        result = bridge.send_post("post_001", "Test message")
        assert result["ok"] is True


class TestTelegramBridgeConfig:
    def test_not_configured_without_token(self):
        bridge = TelegramBridge(bot_token="", chat_id="")
        assert bridge.is_configured() is False

    def test_configured_with_token(self):
        bridge = TelegramBridge(bot_token="123:abc", chat_id="456")
        assert bridge.is_configured() is True

    def test_unconfigured_send_returns_error(self):
        bridge = TelegramBridge(bot_token="", chat_id="")
        result = bridge.send_post("post_001", "Test")
        assert result["ok"] is False
        assert "credentials not configured" in result["error"]


class _Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class TestTelegramBridgeFailures:
    def test_rate_limit_returns_retry_delay_without_secret(self, monkeypatch):
        monkeypatch.setattr(
            requests,
            "post",
            lambda *args, **kwargs: _Response(
                429,
                {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 42}},
            ),
        )
        bridge = TelegramBridge(bot_token="123:super-secret", chat_id="456")
        result = bridge.send_post("post_001", "Test")

        assert result["ok"] is False
        assert result["retryable"] is True
        assert result["retry_after_seconds"] == 42
        assert "super-secret" not in result["error"]

    def test_request_exception_never_persists_token_url(self, monkeypatch):
        def fail(*args, **kwargs):
            raise requests.ConnectionError(
                "failed https://api.telegram.org/bot123:super-secret/sendMessage"
            )

        monkeypatch.setattr(requests, "post", fail)
        bridge = TelegramBridge(bot_token="123:super-secret", chat_id="456")
        result = bridge.send_post("post_001", "Test")

        assert result["ok"] is False
        assert result["retryable"] is False
        assert result["delivery_unknown"] is True
        assert "super-secret" not in result["error"]
        assert "api.telegram.org" not in result["error"]
