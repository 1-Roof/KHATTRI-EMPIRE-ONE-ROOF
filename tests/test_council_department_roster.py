"""Tests for the generic eight-department council roster (2026-12-19)."""
from __future__ import annotations

import unittest

from scripts.council_department_roster import (
    DEPARTMENTS,
    QUORUM_THRESHOLD,
    department_review,
)


def _good_inputs():
    return dict(
        snapshot={"symbol": "X", "mark_price": 100.0, "spot_price": 100.5,
                  "mark_change_24h_pct": 0.4, "volume": 123.0},
        data_source="demo_feed", mode="forward",
        session_id="paper-t", ts_utc="2026-12-19T12:00:00Z",
    )


class TestDepartmentReview(unittest.TestCase):
    def test_all_green_on_clean_inputs(self):
        verdict = department_review(**_good_inputs())
        self.assertTrue(verdict["quorum_ok"])
        self.assertEqual(verdict["vote_summary"]["agents_total"],
                         len(DEPARTMENTS))
        self.assertEqual(verdict["vote_summary"]["agents_approve"],
                         QUORUM_THRESHOLD)
        self.assertFalse(verdict["vote_summary"]["risk_veto"])

    def test_no_feed_fails_quorum_and_risk_vetoes(self):
        verdict = department_review(snapshot=None, data_source="no_feed",
                                    mode="forward", session_id="s",
                                    ts_utc="t")
        self.assertFalse(verdict["quorum_ok"])
        self.assertTrue(verdict["vote_summary"]["risk_veto"])

    def test_bad_price_fails_and_vetoes(self):
        inputs = _good_inputs()
        inputs["snapshot"]["mark_price"] = -1.0
        verdict = department_review(**inputs)
        self.assertFalse(verdict["quorum_ok"])
        self.assertTrue(verdict["vote_summary"]["risk_veto"])

    def test_missing_field_fails_research_only(self):
        inputs = _good_inputs()
        del inputs["snapshot"]["volume"]
        verdict = department_review(**inputs)
        notes = {v["department"]: v["pass"] for v in verdict["departments"]}
        self.assertFalse(notes["research"])
        self.assertFalse(notes["backtest"])
        # strategy/validation prices still pass but risk veto covers core fail
        self.assertFalse(verdict["quorum_ok"])

    def test_illegal_mode_fails_paper_department(self):
        inputs = _good_inputs()
        inputs["mode"] = "live"
        verdict = department_review(**inputs)
        notes = {v["department"]: v["pass"] for v in verdict["departments"]}
        self.assertFalse(notes["paper"])
        self.assertFalse(verdict["quorum_ok"])

    def test_nan_price_never_passes(self):
        inputs = _good_inputs()
        inputs["snapshot"]["spot_price"] = float("nan")
        verdict = department_review(**inputs)
        self.assertFalse(verdict["quorum_ok"])


if __name__ == "__main__":
    unittest.main()
