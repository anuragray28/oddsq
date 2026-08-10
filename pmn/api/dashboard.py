"""Dashboard API endpoints for FastAPI.

Lazy imports for optional FastAPI dependency.
"""

import os
import sqlite3
from typing import Any

try:
    from fastapi import APIRouter, Depends, HTTPException
    _HAS_FASTAPI = True
except Exception:
    APIRouter = None  # type: ignore
    Depends = None  # type: ignore
    HTTPException = None  # type: ignore
    _HAS_FASTAPI = False

from ..storage.db import connect, default_db_path
from ..publish.dashboard import build_dashboard_payload
from ..social.approval import approve_post, reject_post
from .middleware import auth_dependency


def _get_conn() -> sqlite3.Connection:
    db_path = os.environ.get("PMN_DB_PATH") or default_db_path()
    return connect(db_path)


if _HAS_FASTAPI:
    router = APIRouter(prefix="/dashboard")
else:
    router = None  # type: ignore


def _dashboard_routes():
    if not _HAS_FASTAPI or not router:
        return

    @router.get("/state")
    def dashboard_state(key: Any = Depends(auth_dependency)):
        conn = _get_conn()
        try:
            return build_dashboard_payload(conn)
        finally:
            conn.close()

    @router.get("/source-health")
    def dashboard_source_health(key: Any = Depends(auth_dependency)):
        conn = _get_conn()
        try:
            rows = conn.execute("SELECT * FROM source_health ORDER BY source").fetchall()
            return {"sources": [dict(r) for r in rows]}
        finally:
            conn.close()

    @router.get("/api-usage")
    def dashboard_api_usage(key: Any = Depends(auth_dependency), days: int = 1):
        from ..commercial.usage import usage_summary
        conn = _get_conn()
        try:
            return {"usage": usage_summary(conn, days=days)}
        finally:
            conn.close()

    @router.get("/evals")
    def dashboard_evals(key: Any = Depends(auth_dependency)):
        from ..training.report import load_latest_report
        return {"eval": load_latest_report()}

    @router.post("/social/{post_id}/approve")
    def dashboard_social_approve(post_id: str, key: Any = Depends(auth_dependency)):
        conn = _get_conn()
        try:
            ok = approve_post(conn, post_id)
            conn.commit()
            if not ok:
                raise HTTPException(status_code=404, detail="Post not found")
            return {"status": "approved", "post_id": post_id}
        finally:
            conn.close()

    @router.post("/social/{post_id}/reject")
    def dashboard_social_reject(post_id: str, key: Any = Depends(auth_dependency)):
        conn = _get_conn()
        try:
            ok = reject_post(conn, post_id)
            conn.commit()
            if not ok:
                raise HTTPException(status_code=404, detail="Post not found")
            return {"status": "rejected", "post_id": post_id}
        finally:
            conn.close()


_dashboard_routes()
