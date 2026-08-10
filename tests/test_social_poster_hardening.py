"""Tests for social poster CLI and X client hardening."""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from pmn.storage.db import init_db
from pmn.social import cli as social_cli
from pmn.social.copy import build_x_text, validate_x_text, x_weighted_length
from pmn.social.x_client import post_x


class SocialPosterHardeningTests(unittest.TestCase):
    def test_weighted_x_validation_rejects_wide_text_over_limit(self):
        text = "界" * 150
        self.assertEqual(len(text), 150)
        self.assertGreater(x_weighted_length(text), 280)
        result = validate_x_text(text)
        self.assertFalse(result["valid"])
        self.assertIn("weighted chars", result["errors"][0])

    def test_build_x_text_keeps_valid_url_and_drops_invalid_url(self):
        text = build_x_text(
            headline="Fed odds move",
            probability=55,
            delta_points=7,
            volume_24h=100000,
            story_url="not-a-url",
        )
        self.assertNotIn("not-a-url", text)
        self.assertTrue(validate_x_text(text)["valid"])

        text_with_url = build_x_text(
            headline="Fed odds move",
            probability=55,
            delta_points=7,
            volume_24h=100000,
            story_url="https://pmn.news/stories/fed",
        )
        self.assertIn("https://pmn.news/stories/fed", text_with_url)
        self.assertTrue(validate_x_text(text_with_url)["valid"])

    def test_cli_dry_run_keeps_approved_post_approved(self):
        db_path = tempfile.mktemp(suffix=".db")
        conn = init_db(db_path)
        try:
            conn.execute(
                "INSERT INTO social_posts (post_id, signal_id, story_id, x_text, approval_status) VALUES (?, ?, ?, ?, ?)",
                ("post_dry", "sig_1", "story_1", "Dry run text", "approved"),
            )
            conn.commit()
        finally:
            conn.close()

        try:
            code = social_cli.main(["--db-path", db_path, "--log-level", "ERROR", "post-approved", "--dry-run", "--limit", "1"])
            self.assertEqual(code, 0)
            conn = init_db(db_path)
            try:
                row = conn.execute("SELECT approval_status, posted_at FROM social_posts WHERE post_id = ?", ("post_dry",)).fetchone()
                self.assertEqual(row["approval_status"], "approved")
                self.assertIsNone(row["posted_at"])
            finally:
                conn.close()
        finally:
            Path(db_path).unlink(missing_ok=True)

    def test_x_client_retries_transient_failure(self):
        attempts = {"count": 0}

        class Response:
            status_code = 429

        class TransientError(Exception):
            response = Response()

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            def create_tweet(self, **kwargs):
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise TransientError("rate limited")
                return types.SimpleNamespace(data={"id": "12345"})

        fake_tweepy = types.SimpleNamespace(Client=FakeClient)
        env = {
            "PMN_ENABLE_X_POSTING": "1",
            "X_API_KEY": "key",
            "X_API_SECRET": "secret",
            "X_ACCESS_TOKEN": "token",
            "X_ACCESS_TOKEN_SECRET": "token_secret",
        }
        with patch.dict(os.environ, env, clear=False), patch.dict(sys.modules, {"tweepy": fake_tweepy}):
            result = post_x("hello", dry_run=False, retries=1, base_delay=0, sleep_fn=lambda _: None)
        self.assertEqual(result["status"], "posted")
        self.assertEqual(result["x_url"], "https://x.com/i/web/status/12345")
        self.assertEqual(attempts["count"], 2)

    def test_x_client_dry_run_reports_existing_media_without_posting(self):
        with tempfile.NamedTemporaryFile(suffix=".png") as fh:
            result = post_x("hello", dry_run=True, media_paths=[fh.name])
        self.assertEqual(result["status"], "dry_run")
        self.assertEqual(len(result["media_paths"]), 1)


if __name__ == "__main__":
    unittest.main()
