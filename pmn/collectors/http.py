"""Shared HTTP helper with timeout, retry, backoff.

No external dependencies beyond stdlib.
"""

import json
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

DEFAULT_TIMEOUT = 30
DEFAULT_RETRIES = 2
DEFAULT_BACKOFF = 1.0


class FetchError(Exception):
    def __init__(
        self,
        message: str,
        *,
        attempts: int | None = None,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


def _parse_retry_after(value: Any, *, now: datetime | None = None) -> float | None:
    """Return a non-negative Retry-After delay for seconds or HTTP dates."""
    if value in (None, ""):
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        pass
    try:
        parsed = parsedate_to_datetime(str(value))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        reference = now or datetime.now(timezone.utc)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)
        return max(0.0, (parsed.astimezone(timezone.utc) - reference.astimezone(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _retry_delay(
    attempt: int,
    *,
    backoff: float,
    retry_after_seconds: float | None = None,
    max_backoff: float = 60.0,
) -> float:
    """Calculate bounded exponential delay with small anti-herd jitter."""
    cap = max(0.0, float(max_backoff))
    exponential = max(0.0, float(backoff)) * (2 ** max(0, int(attempt)))
    requested = max(exponential, max(0.0, float(retry_after_seconds or 0.0)))
    if cap <= 0:
        return 0.0
    jitter = random.uniform(0.0, min(exponential * 0.25, 2.0)) if exponential else 0.0
    return min(cap, requested + jitter)


def _http_error_details(error: Exception) -> tuple[int | None, float | None]:
    if not isinstance(error, urllib.error.HTTPError):
        return None, None
    retry_after = error.headers.get("Retry-After") if error.headers else None
    return int(error.code), _parse_retry_after(retry_after)


def fetch_json(
    url,
    timeout=DEFAULT_TIMEOUT,
    retries=DEFAULT_RETRIES,
    backoff=DEFAULT_BACKOFF,
    headers=None,
    max_backoff=60.0,
    max_total_backoff=None,
):
    """Fetch JSON from url with retries and exponential backoff."""
    req_headers = {
        "User-Agent": "PMN-Collector/1.0",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)

    last_err = None
    last_status = None
    last_retry_after = None
    total_backoff = 0.0
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read().decode("utf-8", errors="replace")
                return json.loads(data)
        except Exception as e:
            last_err = e
            last_status, last_retry_after = _http_error_details(e)
            if attempt < retries:
                delay = _retry_delay(
                    attempt,
                    backoff=backoff,
                    retry_after_seconds=last_retry_after,
                    max_backoff=max_backoff,
                )
                if max_total_backoff is not None:
                    remaining = max(0.0, float(max_total_backoff) - total_backoff)
                    delay = min(delay, remaining)
                if delay > 0:
                    time.sleep(delay)
                    total_backoff += delay
    raise FetchError(
        f"Failed after {retries + 1} attempts: {last_err}",
        attempts=retries + 1,
        status_code=last_status,
        retry_after_seconds=last_retry_after,
    )


def fetch_text(
    url,
    timeout=DEFAULT_TIMEOUT,
    retries=DEFAULT_RETRIES,
    backoff=DEFAULT_BACKOFF,
    headers=None,
    max_backoff=60.0,
    max_total_backoff=None,
):
    """Fetch raw text from url with retries."""
    req_headers = {
        "User-Agent": "PMN-Collector/1.0",
    }
    if headers:
        req_headers.update(headers)

    last_err = None
    last_status = None
    last_retry_after = None
    total_backoff = 0.0
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            last_err = e
            last_status, last_retry_after = _http_error_details(e)
            if attempt < retries:
                delay = _retry_delay(
                    attempt,
                    backoff=backoff,
                    retry_after_seconds=last_retry_after,
                    max_backoff=max_backoff,
                )
                if max_total_backoff is not None:
                    remaining = max(0.0, float(max_total_backoff) - total_backoff)
                    delay = min(delay, remaining)
                if delay > 0:
                    time.sleep(delay)
                    total_backoff += delay
    raise FetchError(
        f"Failed after {retries + 1} attempts: {last_err}",
        attempts=retries + 1,
        status_code=last_status,
        retry_after_seconds=last_retry_after,
    )
