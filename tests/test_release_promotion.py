from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from pmn.publish.releases import (
    REQUIRED_PUBLIC_PATHS,
    bootstrap_legacy_release,
    current_release,
    finalize_candidate,
    prepare_candidate,
    prune_candidates,
    prune_validation_databases,
    promote_candidate,
    rollback_release,
    validate_candidate,
)


def _complete_candidate(out_root: Path, edition_id: str) -> Path:
    candidate = prepare_candidate(out_root, edition_id)
    for relative in REQUIRED_PUBLIC_PATHS:
        path = candidate / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"edition": edition_id, "path": relative.as_posix()}), encoding="utf-8")
    return candidate


class CandidateValidationTests(unittest.TestCase):
    def test_missing_required_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = prepare_candidate(Path(tmp), "missing")
            with self.assertRaisesRegex(RuntimeError, "candidate_missing_required_files"):
                validate_candidate(candidate)

    def test_invalid_json_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _complete_candidate(Path(tmp), "bad_json")
            (candidate / "frontend" / "v2" / "home.json").write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "candidate_invalid_json"):
                validate_candidate(candidate)

    def test_manifest_records_every_validated_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = _complete_candidate(Path(tmp), "manifest")
            manifest = finalize_candidate(candidate, "manifest", metadata={"qa": "pass"})
            self.assertEqual(manifest["edition_id"], "manifest")
            self.assertEqual(manifest["validation"]["file_count"], len(REQUIRED_PUBLIC_PATHS))
            self.assertEqual(manifest["metadata"]["qa"], "pass")

    def test_candidate_retention_keeps_only_newest_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            candidates = [prepare_candidate(out, f"candidate_{index}") for index in range(5)]
            for index, candidate in enumerate(candidates):
                os.utime(candidate, (index + 1, index + 1))
            removed = prune_candidates(out, retain=2)
            self.assertEqual({path.name for path in removed}, {"candidate_0", "candidate_1", "candidate_2"})
            self.assertEqual(
                {path.name for path in (out / "candidates").iterdir()},
                {"candidate_3", "candidate_4"},
            )

    def test_candidate_retention_preserves_active_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            active = prepare_candidate(out, "active")
            newest = prepare_candidate(out, "newest")
            os.utime(active, (1, 1))
            os.utime(newest, (2, 2))
            prune_candidates(out, retain=1, preserve=(active,))
            self.assertTrue(active.exists())
            self.assertFalse(newest.exists())

    def test_validation_database_retention_removes_only_expired_clones(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            validation = out / "validation-db"
            validation.mkdir()
            expired = validation / "expired.db"
            recent = validation / "recent.db"
            expired.write_bytes(b"old")
            recent.write_bytes(b"new")
            os.utime(expired, (1, 1))
            removed = prune_validation_databases(out, max_age_hours=1)
            self.assertEqual(removed, [expired])
            self.assertFalse(expired.exists())
            self.assertTrue(recent.exists())


@unittest.skipIf(os.name == "nt", "Atomic directory symlink semantics are verified on the Linux VPS")
class AtomicReleasePromotionTests(unittest.TestCase):
    def test_failed_candidate_never_replaces_current_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            first = _complete_candidate(out, "edition_1")
            finalize_candidate(first, "edition_1")
            release_1, previous = promote_candidate(out, first, "edition_1")
            self.assertIsNone(previous)
            self.assertEqual(current_release(out), release_1.resolve())

            second = _complete_candidate(out, "edition_2")
            finalize_candidate(second, "edition_2")
            (second / "frontend" / "v2" / "home.json").write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "candidate_invalid_json"):
                promote_candidate(out, second, "edition_2")
            self.assertEqual(current_release(out), release_1.resolve())

    def test_rollback_is_one_atomic_pointer_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            first = _complete_candidate(out, "edition_1")
            finalize_candidate(first, "edition_1")
            release_1, _ = promote_candidate(out, first, "edition_1")
            second = _complete_candidate(out, "edition_2")
            finalize_candidate(second, "edition_2")
            release_2, previous = promote_candidate(out, second, "edition_2")
            self.assertEqual(previous, release_1.resolve())
            self.assertEqual(current_release(out), release_2.resolve())

            restored, replaced = rollback_release(out, "edition_1")
            self.assertEqual(restored.resolve(), release_1.resolve())
            self.assertEqual(replaced, release_2.resolve())
            self.assertEqual(current_release(out), release_1.resolve())

    def test_bootstrap_preserves_pre_migration_live_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            legacy_home = out / "frontend" / "v2" / "home.json"
            legacy_home.parent.mkdir(parents=True)
            legacy_home.write_text('{"known_good": true}', encoding="utf-8")
            release = bootstrap_legacy_release(root, out, "bootstrap")
            self.assertEqual(current_release(out), release.resolve())
            self.assertEqual(
                (release / "frontend" / "v2" / "home.json").read_text(encoding="utf-8"),
                '{"known_good": true}',
            )


if __name__ == "__main__":
    unittest.main()
