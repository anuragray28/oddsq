"""Optional FastAPI app for PMN API.

FastAPI is a soft dependency: this module can be imported safely
without FastAPI installed, but the app will not be created.
"""

import os
import sqlite3
from pathlib import Path
from typing import Any

try:
    from fastapi import FastAPI, HTTPException, Query
    from fastapi.responses import JSONResponse
    _HAS_FASTAPI = True
except Exception:
    FastAPI = None
    HTTPException = Exception
    Query = None
    JSONResponse = None
    _HAS_FASTAPI = False

from ..storage.db import connect, default_db_path
from . import repository, schemas


if _HAS_FASTAPI:
    app = FastAPI(title="PMN API", version="0.1.0")
else:
    app = None


def _get_conn():
    db_path = os.environ.get("PMN_DB_PATH") or default_db_path()
    return connect(db_path)


if _HAS_FASTAPI and app:
    @app.get("/api/v1/signals")
    def api_list_signals(status: str | None = None, limit: int = 100):
        conn = _get_conn()
        try:
            rows = repository.list_signals(conn, status=status, limit=limit)
            return {"signals": [schemas.signal_list_item(r) for r in rows]}
        finally:
            conn.close()

    @app.get("/api/v1/signals/{signal_id}")
    def api_get_signal(signal_id: str):
        conn = _get_conn()
        try:
            row = repository.get_signal(conn, signal_id)
            if not row:
                raise HTTPException(status_code=404, detail="Signal not found")
            return schemas.signal_detail(row)
        finally:
            conn.close()

    @app.get("/api/v1/stories")
    def api_list_stories(status: str | None = None, limit: int = 100):
        conn = _get_conn()
        try:
            rows = repository.list_stories(conn, status=status, limit=limit)
            return {"stories": [schemas.story_item(r) for r in rows]}
        finally:
            conn.close()

    @app.get("/api/v1/health")
    def api_health():
        conn = _get_conn()
        try:
            rows = repository.list_source_health(conn)
            return {"sources": [schemas.health_item(r["source"], r) for r in rows]}
        finally:
            conn.close()

    @app.get("/api/v1/homepage")
    def api_homepage():
        conn = _get_conn()
        try:
            data = repository.get_homepage_stories(conn)
            all_stories = data["all"]
            lead = all_stories[0] if all_stories else None
            hot = all_stories[1:4]
            sharp = all_stories[4:9]
            browse = all_stories[9:]
            return schemas.homepage_payload(lead, hot, sharp, browse)
        finally:
            conn.close()
