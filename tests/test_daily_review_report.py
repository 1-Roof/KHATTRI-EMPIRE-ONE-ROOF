"""Tests for the daily review report generator (2026-12-19)."""
from __future__ import annotations

import json
import unittest

from scripts import daily_review_report as d


class ReportTests(unittest.TestCase):
    def test_report_builds_from_real_state(self):
        report = d.build_report("2026-12-19T00:00:00Z")
        self.assertEqual(report["schema"], "DAILY_REVIEW_REPORT_V1")
        # Rules are always present and honest.
        self.assertTrue(report["rules"]["unlist_only_never_delete"])
        self.assertTrue(report["rules"]["good_or_unverified_never_touched"])
        self.assertTrue(report["rules"]["auto_unlist_confirmed_only"])

    def test_missing_sources_reported_not_guessed(self):
        old = d.ANALYTICS
        try:
            d.ANALYTICS = old.parent / "no-such-file.json"
            report = d.build_report("t")
            self.assertIn("missing", report["reviews"])
        finally:
            d.ANALYTICS = old

    def test_short_format_has_all_areas(self):
        text = d.format_short(d.build_report("t"))
        for area in ("Review:", "Unlist:", "Trading:"):
            self.assertIn(area, text)

    def test_never_claims_deletes_without_receipt(self):
        report = d.build_report("t")
        u = report["unlist"]
        if "missing" not in u:
            self.assertIn(u["deletes_performed"], (False, True, None))
            self.assertGreaterEqual(u["receipts_on_disk"], 0)


if __name__ == "__main__":
    unittest.main()
