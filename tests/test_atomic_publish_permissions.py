"""Regression tests for web-readable static publish artifacts."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from pmn.publish.atomic import write_atomic, write_json_atomic


@unittest.skipIf(os.name == "nt", "POSIX permission bits are not enforced on Windows")
class AtomicPublishPermissionTests(unittest.TestCase):
    def test_write_atomic_publishes_world_readable_file_under_restrictive_umask(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "home.json"
            old_umask = os.umask(0o077)
            try:
                write_atomic(path, '{"ok": true}')
            finally:
                os.umask(old_umask)

            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)

    def test_write_json_atomic_publishes_world_readable_file_under_restrictive_umask(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out" / "api" / "v1" / "stories.json"
            old_umask = os.umask(0o077)
            try:
                write_json_atomic(path, {"ok": True})
            finally:
                os.umask(old_umask)

            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)


if __name__ == "__main__":
    unittest.main()
