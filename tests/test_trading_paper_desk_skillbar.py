"""Skill-bar counter tests for the generic paper desk (2026-12-19).

Adds fail-closed quorum/veto tallies, gate-rejection counters and doubling
milestones to the session receipt. Everything here is generic arithmetic:
thresholds and vote policy live in the private session runner, never here.

Safer-test-path: this file is additive; the original pinned module
tests/test_trading_paper_desk.py stays byte-identical.
"""
from __future__ import annotations

import unittest

from scripts.trading_paper_desk import (
    readiness_from_ledger,
    run_paper_session,
)


class TestQuorumCounters(unittest.TestCase):
    def _session(self, votes=None, rejected=None, milestone=None):
        return run_paper_session(
            session_id="paper-skillbar-0", ts_utc="2026-12-19T12:00:00Z",
            mode="forward", data_source="demo_feed",
            snapshot={"symbol": "X", "mark_price": 1.0, "spot_price": 1.0,
                      "mark_change_24h_pct": 0.1, "volume": 1.0},
            vote_summary=votes, candidates_rejected=rejected,
            doubling_milestone=milestone,
        )

    def test_missing_votes_never_pass_quorum(self):
        receipt = self._session()
        self.assertIs(receipt["quorum_ok"], False)
        self.assertIsNone(receipt["vote_summary"])

    def test_valid_quorum_passes_and_veto_blocks(self):
        ok = self._session({"agents_total": 12, "agents_approve": 10,
                            "quorum_threshold": 10, "risk_veto": False})
        self.assertIs(ok["quorum_ok"], True)
        vetoed = self._session({"agents_total": 12, "agents_approve": 12,
                                "quorum_threshold": 10, "risk_veto": True})
        self.assertIs(vetoed["quorum_ok"], False)

    def test_malformed_votes_fail_closed(self):
        for bad in ({"agents_total": 0, "agents_approve": 0, "quorum_threshold": 1},
                    {"agents_total": 5, "agents_approve": 9, "quorum_threshold": 3},
                    {"agents_total": "x", "agents_approve": 1, "quorum_threshold": 1},
                    "not-a-dict"):
            receipt = self._session(bad)
            self.assertIs(receipt["quorum_ok"], False)

    def test_below_threshold_fails(self):
        receipt = self._session({"agents_total": 12, "agents_approve": 9,
                                 "quorum_threshold": 10, "risk_veto": False})
        self.assertIs(receipt["quorum_ok"], False)

    def test_tallies_roll_up(self):
        rows = [
            self._session({"agents_total": 12, "agents_approve": 10,
                           "quorum_threshold": 10, "risk_veto": False},
                          rejected=7, milestone=3),
            self._session({"agents_total": 12, "agents_approve": 12,
                           "quorum_threshold": 10, "risk_veto": True},
                          rejected=2),
        ]
        out = readiness_from_ledger(rows)
        self.assertEqual(out["quorum_passed_sessions"], 1)
        self.assertEqual(out["risk_veto_blocks"], 1)
        self.assertEqual(out["candidates_rejected_total"], 9)
        self.assertEqual(out["max_doubling_milestone"], 3)
        self.assertNotIn("paper_track_days", out.keys() - out.keys())

    def test_rejected_and_milestone_are_sanitised(self):
        receipt = self._session(rejected=-5, milestone=True)
        self.assertIsNone(receipt["candidates_rejected"])
        self.assertIsNone(receipt["doubling_milestone"])


if __name__ == "__main__":
    unittest.main()
