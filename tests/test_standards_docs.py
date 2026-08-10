from __future__ import annotations

import unittest

from pmn.learning.standards import REQUIRED_STANDARD_SECTIONS, validate_all_standards


class StandardsDocsTests(unittest.TestCase):
    def test_all_loop_standard_files_exist_and_have_required_sections(self):
        report = validate_all_standards(expected_count=16)
        self.assertEqual(report["status"], "pass", report)
        self.assertEqual(report["files_found"], 16)
        self.assertFalse(report["failed_files"])

    def test_required_standard_sections_contract_includes_hermes_and_fallback(self):
        self.assertIn("When to call Hermes", REQUIRED_STANDARD_SECTIONS)
        self.assertIn("Fallback behavior", REQUIRED_STANDARD_SECTIONS)
        self.assertIn("Owner feedback incorporated", REQUIRED_STANDARD_SECTIONS)


if __name__ == "__main__":
    unittest.main()
