"""API key generation, hashing, and validation.

Never store raw keys. Only SHA-256 hashes.
"""

import hashlib
import secrets
import sqlite3
from datetime import datetime, timezone
from typing import Any

from ..storage.db import utc_now


def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_key_id() -> str:
    return f"key_{secrets.token_hex(8)}"


def generate_raw_key() -> str:
    return f"pmn_{secrets.token_hex(32)}"


def create_key(
    conn: sqlite3.Connection,
    name: str,
    tier: str = "free",
) -> tuple[str, str]:
    """Generate a new API key. Returns (key_id, raw_key). Print raw_key only once."""
    key_id = generate_key_id()
    raw_key = generate_raw_key()
    key_hash = _hash_key(raw_key)
    now = utc_now()
    conn.execute(
        "INSERT INTO api_keys (key_id, name, key_hash, tier, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (key_id, name, key_hash, tier, "active", now),
    )
    return key_id, raw_key


def validate_key(conn: sqlite3.Connection, raw_key: str) -> dict[str, Any] | None:
    """Validate a raw API key. Returns key record or None."""
    key_hash = _hash_key(raw_key)
    row = conn.execute(
        "SELECT * FROM api_keys WHERE key_hash = ? AND status = 'active'",
        (key_hash,),
    ).fetchone()
    return dict(row) if row else None


def revoke_key(conn: sqlite3.Connection, key_id: str) -> bool:
    """Revoke an API key by ID."""
    c = conn.execute(
        "UPDATE api_keys SET status = 'revoked', revoked_at = ? WHERE key_id = ?",
        (utc_now(), key_id),
    )
    return c.rowcount > 0


def list_keys(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """List all API keys (without hashes)."""
    rows = conn.execute(
        "SELECT key_id, name, tier, status, created_at, revoked_at FROM api_keys ORDER BY created_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def extract_key_from_headers(headers: dict[str, str]) -> str | None:
    """Extract raw API key from Authorization or X-PMN-API-Key header."""
    normalized = {str(k).lower(): v for k, v in headers.items()}
    auth = str(normalized.get("authorization") or "")
    if auth.lower().startswith("bearer "):
        key = auth[7:].strip()
        return key or None
    key = str(normalized.get("x-pmn-api-key") or "").strip()
    return key or None
