from __future__ import annotations

import unittest
from unittest.mock import patch

from pmn.storage.mysql_archive import sync_sqlite_archive_until_caught_up


class MySQLArchiveCatchupTests(unittest.TestCase):
    @patch("pmn.storage.mysql_archive.sync_sqlite_archive")
    def test_aggregates_batches_until_archive_is_caught_up(self, sync_batch):
        sync_batch.side_effect = [
            {
                "status": "ok",
                "enabled": True,
                "caught_up": False,
                "copied": {"snapshots": 2000, "daily_rollups": 2000},
            },
            {
                "status": "ok",
                "enabled": True,
                "caught_up": True,
                "copied": {"snapshots": 300, "daily_rollups": 500},
            },
        ]
        result = sync_sqlite_archive_until_caught_up(object(), max_batches=3)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["caught_up"])
        self.assertEqual(result["batches_completed"], 2)
        self.assertEqual(result["copied"]["snapshots"], 2300)
        self.assertEqual(result["copied"]["daily_rollups"], 2500)

    @patch("pmn.storage.mysql_archive.sync_sqlite_archive")
    def test_batch_ceiling_reports_partial_and_blocks_pruning(self, sync_batch):
        sync_batch.return_value = {
            "status": "ok",
            "enabled": True,
            "caught_up": False,
            "copied": {"snapshots": 2000},
        }
        result = sync_sqlite_archive_until_caught_up(object(), max_batches=2)
        self.assertEqual(result["status"], "partial")
        self.assertFalse(result["caught_up"])
        self.assertEqual(result["copied"]["snapshots"], 4000)


if __name__ == "__main__":
    unittest.main()
