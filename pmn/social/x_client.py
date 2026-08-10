"""X (Twitter) API client.

Safe by default. No real posting unless PMN_ENABLE_X_POSTING=1 and caller
explicitly disables dry-run (CLI: --live-post). Optional Tweepy dependency is
imported lazily so PMN can run without social-posting packages installed.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any, Callable, Iterable

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}


def _credentials() -> dict[str, str] | None:
    """Load X API credentials from environment."""
    keys = {
        "api_key": os.environ.get("X_API_KEY", ""),
        "api_secret": os.environ.get("X_API_SECRET", ""),
        "access_token": os.environ.get("X_ACCESS_TOKEN", ""),
        "access_token_secret": os.environ.get("X_ACCESS_TOKEN_SECRET", ""),
    }
    if not all(keys.values()):
        return None
    return keys


def is_posting_enabled() -> bool:
    return os.environ.get("PMN_ENABLE_X_POSTING") == "1"


def _status_code(exc: BaseException) -> int | None:
    """Best-effort extraction of HTTP status codes from Tweepy/requests errors."""
    for attr in ("status_code", "api_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    if isinstance(value, int):
        return value
    return None


def _is_retryable(exc: BaseException) -> bool:
    code = _status_code(exc)
    if code in RETRYABLE_STATUS_CODES:
        return True
    name = exc.__class__.__name__.lower()
    return any(token in name for token in ("timeout", "connection", "temporar"))


def _sleep_backoff(attempt: int, base_delay: float, sleep_fn: Callable[[float], None]) -> None:
    delay = max(0.0, base_delay) * (2 ** max(0, attempt - 1))
    if delay:
        sleep_fn(delay)


def _existing_media_paths(media_paths: Iterable[str | Path] | None) -> list[Path]:
    paths: list[Path] = []
    for item in media_paths or []:
        path = Path(item)
        if path.exists() and path.is_file():
            paths.append(path)
        else:
            logger.warning("Skipping missing social media asset: %s", path)
    return paths


def _upload_media(tweepy: Any, creds: dict[str, str], media_paths: list[Path]) -> list[str]:
    """Upload media via X API v1.1 and return media IDs for v2 create_tweet."""
    if not media_paths:
        return []
    auth = tweepy.OAuth1UserHandler(
        creds["api_key"],
        creds["api_secret"],
        creds["access_token"],
        creds["access_token_secret"],
    )
    api = tweepy.API(auth)
    media_ids: list[str] = []
    for path in media_paths[:4]:
        uploaded = api.media_upload(filename=str(path))
        media_id = getattr(uploaded, "media_id_string", None) or getattr(uploaded, "media_id", None)
        if media_id is None:
            raise RuntimeError(f"X media upload returned no media_id for {path}")
        media_ids.append(str(media_id))
        logger.info("Uploaded X media asset", extra={"media_path": str(path), "media_id": str(media_id)})
    return media_ids


def post_x(
    text: str,
    dry_run: bool = True,
    media_paths: Iterable[str | Path] | None = None,
    retries: int = 2,
    base_delay: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Post to X and return a structured result dict.

    Safety gates:
    - dry_run defaults to True
    - PMN_ENABLE_X_POSTING must be exactly "1" or this function forces dry-run
    - media upload is optional and limited to X's first four media assets
    """
    media = _existing_media_paths(media_paths)
    if not is_posting_enabled():
        if not dry_run:
            logger.warning("PMN_ENABLE_X_POSTING is not set; forcing X dry-run")
        dry_run = True

    if dry_run:
        logger.info("X dry-run", extra={"chars": len(text), "media_count": len(media)})
        return {
            "status": "dry_run",
            "text": text,
            "x_url": None,
            "error": None,
            "media_paths": [str(p) for p in media],
        }

    creds = _credentials()
    if not creds:
        error = "X API credentials missing. Set X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET."
        logger.error(error)
        return {"status": "failed", "text": text, "x_url": None, "error": error, "media_paths": [str(p) for p in media]}

    try:
        import tweepy
    except Exception as exc:
        error = f"tweepy import failed: {exc}"
        logger.error(error)
        return {"status": "failed", "text": text, "x_url": None, "error": error, "media_paths": [str(p) for p in media]}

    attempts = max(1, retries + 1)
    last_error: str | None = None
    for attempt in range(1, attempts + 1):
        try:
            client = tweepy.Client(
                consumer_key=creds["api_key"],
                consumer_secret=creds["api_secret"],
                access_token=creds["access_token"],
                access_token_secret=creds["access_token_secret"],
            )
            media_ids = _upload_media(tweepy, creds, media)
            kwargs: dict[str, Any] = {"text": text}
            if media_ids:
                kwargs["media_ids"] = media_ids
            resp = client.create_tweet(**kwargs)
            tweet_id = resp.data["id"]
            x_url = f"https://x.com/i/web/status/{tweet_id}"
            logger.info("Posted X tweet", extra={"x_url": x_url, "media_count": len(media_ids)})
            return {"status": "posted", "text": text, "x_url": x_url, "error": None, "media_paths": [str(p) for p in media]}
        except Exception as exc:  # tweepy exception classes vary by version
            last_error = str(exc)
            retryable = _is_retryable(exc)
            logger.warning(
                "X post attempt failed",
                extra={"attempt": attempt, "attempts": attempts, "retryable": retryable, "status_code": _status_code(exc), "error": last_error},
            )
            if attempt >= attempts or not retryable:
                break
            _sleep_backoff(attempt, base_delay, sleep_fn)

    return {"status": "failed", "text": text, "x_url": None, "error": last_error or "unknown X API failure", "media_paths": [str(p) for p in media]}
