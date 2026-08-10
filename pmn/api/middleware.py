"""FastAPI middleware for auth, rate limits, usage logging, error normalization.

Lazy imports: safe to import without FastAPI installed.
"""

import os
import time
from typing import Any

try:
    from fastapi import Request, HTTPException
    from starlette.middleware.base import BaseHTTPMiddleware
    _HAS_FASTAPI = True
except Exception:
    Request = None  # type: ignore
    HTTPException = None  # type: ignore
    BaseHTTPMiddleware = None  # type: ignore
    _HAS_FASTAPI = False

from ..commercial.auth import extract_key_from_headers, validate_key
from ..commercial.rate_limit import check_rate_limit
from ..commercial.usage import log_usage
from ..storage.db import connect, default_db_path


def _get_conn():
    return connect(default_db_path())


def _auth_required() -> bool:
    return os.environ.get("PMN_API_REQUIRE_AUTH") == "1"


class PMNAuthMiddleware:
    """FastAPI-compatible auth middleware (callable)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if not _HAS_FASTAPI:
            raise RuntimeError("FastAPI is required for middleware")
        # FastAPI middleware is usually added via add_middleware; this is a fallback
        await self.app(scope, receive, send)


async def auth_dependency(request: Any) -> dict[str, Any] | None:
    """FastAPI dependency for auth. Use in route decorators."""
    if not _auth_required():
        return None

    headers = dict(request.headers)
    raw_key = extract_key_from_headers(headers)
    if not raw_key:
        raise HTTPException(status_code=401, detail={"error": "unauthorized", "message": "API key required"})

    conn = _get_conn()
    try:
        key_record = validate_key(conn, raw_key)
        if not key_record:
            raise HTTPException(status_code=401, detail={"error": "unauthorized", "message": "Invalid or revoked API key"})
        return key_record
    finally:
        conn.close()


async def rate_limit_dependency(request: Any, key_record: dict[str, Any] | None = None) -> dict[str, Any]:
    """FastAPI dependency for rate limiting."""
    if not key_record:
        return {"allowed": True}

    conn = _get_conn()
    try:
        result = check_rate_limit(conn, key_record["key_id"], key_record["tier"])
        if not result["allowed"]:
            raise HTTPException(status_code=429, detail={
                "error": result["error"],
                "message": result["message"],
                "reset_at": result["reset_at"],
            })
        return result
    finally:
        conn.close()


def normalize_error(status_code: int, detail: Any) -> dict[str, Any]:
    """Normalize error responses to a consistent shape."""
    if isinstance(detail, dict):
        return {"error": detail.get("error", "unknown"), "message": detail.get("message", str(detail)), "status_code": status_code}
    return {"error": "unknown", "message": str(detail), "status_code": status_code}
