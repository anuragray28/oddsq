"""Webhook subscriptions, delivery, and HMAC signing.
"""

import hashlib
import hmac
import json
import sqlite3
import urllib.request
from typing import Any

from ..storage.db import make_id, utc_now


def create_subscription(
    conn: sqlite3.Connection,
    key_id: str,
    url: str,
    event_types: list[str],
    filters: dict[str, Any] | None = None,
    secret: str | None = None,
) -> str:
    """Create a webhook subscription. Returns subscription_id."""
    sub_id = make_id("sub", utc_now()[:10], key_id[:16])
    import secrets
    secret = secret or secrets.token_hex(32)
    conn.execute(
        "INSERT INTO webhook_subscriptions (subscription_id, key_id, url, event_types, filters_json, secret, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sub_id, key_id, url, ",".join(event_types), json.dumps(filters or {}), secret, utc_now()),
    )
    return sub_id


def list_subscriptions(conn: sqlite3.Connection, key_id: str | None = None) -> list[dict[str, Any]]:
    """List webhook subscriptions."""
    if key_id:
        rows = conn.execute(
            "SELECT * FROM webhook_subscriptions WHERE key_id = ? ORDER BY created_at DESC",
            (key_id,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM webhook_subscriptions ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def delete_subscription(conn: sqlite3.Connection, subscription_id: str) -> bool:
    """Delete a webhook subscription."""
    c = conn.execute(
        "DELETE FROM webhook_subscriptions WHERE subscription_id = ?",
        (subscription_id,),
    )
    return c.rowcount > 0


def _sign_payload(payload: str, secret: str) -> str:
    """Sign a payload with HMAC-SHA256."""
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def deliver_event(
    conn: sqlite3.Connection,
    subscription: dict[str, Any],
    event_type: str,
    data: dict[str, Any],
    dry_run: bool = True,
) -> dict[str, Any]:
    """Deliver a webhook event. Returns delivery result."""
    event_id = make_id("evt", utc_now()[:10], subscription["subscription_id"][:16])
    payload = {
        "event": event_type,
        "event_id": event_id,
        "created_at": utc_now(),
        "data": data,
    }
    payload_json = json.dumps(payload, ensure_ascii=False, default=str)
    signature = _sign_payload(payload_json, subscription["secret"])

    if dry_run:
        conn.execute(
            "INSERT INTO webhook_deliveries (subscription_id, event_id, payload_json, response_status, response_body, attempted_at, success) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (subscription["subscription_id"], event_id, payload_json, 0, "dry_run", utc_now(), 0),
        )
        return {"status": "dry_run", "event_id": event_id, "error": None}

    try:
        req = urllib.request.Request(
            subscription["url"],
            data=payload_json.encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-PMN-Signature": signature,
                "X-PMN-Event": event_type,
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            conn.execute(
                "INSERT INTO webhook_deliveries (subscription_id, event_id, payload_json, response_status, response_body, attempted_at, success) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (subscription["subscription_id"], event_id, payload_json, resp.status, body, utc_now(), 1),
            )
            return {"status": "delivered", "event_id": event_id, "http_status": resp.status}
    except Exception as e:
        conn.execute(
            "INSERT INTO webhook_deliveries (subscription_id, event_id, payload_json, response_status, response_body, attempted_at, success) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (subscription["subscription_id"], event_id, payload_json, 0, str(e)[:500], utc_now(), 0),
        )
        return {"status": "failed", "event_id": event_id, "error": str(e)}


def filter_matches(subscription: dict[str, Any], data: dict[str, Any]) -> bool:
    """Check if a subscription's filters match the event data."""
    filters = json.loads(subscription.get("filters_json") or "{}")
    if not filters:
        return True
    for key, value in filters.items():
        if data.get(key) != value:
            return False
    return True
