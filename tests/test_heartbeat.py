from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pmn.operator.heartbeat import build_heartbeat


class HeartbeatTests(unittest.TestCase):
    def _write_json(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_healthy_when_required_artifacts_are_fresh(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            now = datetime.now(timezone.utc)
            self._write_json(root / "frontend/v2/home.json", {"generatedAt": now.isoformat()})
            self._write_json(root / "operator/component_health_latest.json", {"generatedAt": now.isoformat()})
            report = build_heartbeat(root, now=now, timer_status="active")
            self.assertEqual(report["status"], "healthy")

    def test_degraded_when_frontend_is_stale(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            now = datetime.now(timezone.utc)
            old = now - timedelta(hours=3)
            self._write_json(root / "frontend/v2/home.json", {"generatedAt": old.isoformat()})
            self._write_json(root / "operator/component_health_latest.json", {"generatedAt": now.isoformat()})
            report = build_heartbeat(root, now=now, timer_status="active")
            self.assertEqual(report["status"], "degraded")
            self.assertIn("frontend", report["risks"])
