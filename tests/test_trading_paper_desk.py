"""Tests for the generic public market-session recorder.

The full trading canon (strategy, gates, parameters) lives only in the
owner's private stores; these tests cover only the generic public surface.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timezone

from scripts import trading_paper_desk as desk


SNAPSHOT = {"symbol": "TESTUSDT", "mark_price": 100.0, "spot_price": 100.1,
            "mark_change_24h_pct": 1.2, "volume": 5.0}


class SessionReceiptTests(unittest.TestCase):
    def test_receipt_is_paper_and_honest(self):
        r = desk.run_paper_session(session_id="paper-test-1",
                                   ts_utc="2026-12-19T12:00:00Z",
                                   mode="forward", data_source="public_feed:test",
                                   snapshot=SNAPSHOT)
        self.assertEqual(r["schema"], "TRADING_PAPER_SESSION_V1")
        self.assertFalse(r["real_money_order_path_exists"])
        self.assertTrue(r["feed_ok"])
        self.assertIn("not evidence of profit", r["honesty"])
        self.assertEqual(r["snapshot"]["symbol"], "TESTUSDT")

    def test_bad_snapshot_is_fail_closed(self):
        for bad in (None, {"mark_price": "junk"}, {"mark_price": -5.0,
                    "spot_price": 1.0, "mark_change_24h_pct": 1.0, "volume": 1.0}):
            r = desk.run_paper_session(session_id="x", ts_utc="2026-12-19T12:00:00Z",
                                       mode="forward", data_source="public_feed:test",
                                       snapshot=bad)
            self.assertFalse(r["feed_ok"], bad)
            self.assertIsNone(r["snapshot"])

    def test_no_feed_source_never_counts(self):
        r = desk.run_paper_session(session_id="x", ts_utc="2026-12-19T12:00:00Z",
                                   mode="forward", data_source="no_feed",
                                   snapshot=SNAPSHOT)
        self.assertFalse(r["feed_ok"])

    def test_mode_must_be_known(self):
        with self.assertRaises(ValueError):
            desk.run_paper_session(session_id="x", ts_utc="t", mode="live",
                                   data_source="s", snapshot=None)

    def test_receipt_contains_no_strategy_fields(self):
        r = desk.run_paper_session(session_id="x", ts_utc="2026-12-19T12:00:00Z",
                                   mode="forward", data_source="public_feed:test",
                                   snapshot=SNAPSHOT)
        forbidden = {"votes", "council", "sizing", "fee", "weapons",
                     "vote_heuristics", "paper_position_opened",
                     "capital_plan", "milestone_ladder", "spec_zone"}
        self.assertFalse(forbidden & set(r), forbidden & set(r))


class LedgerTests(unittest.TestCase):
    def _ledger(self, rows):
        path = os.path.join(tempfile.mkdtemp(), "ledger.jsonl")
        for i, (mode, feed, day) in enumerate(rows):
            snap = dict(SNAPSHOT) if feed else None
            r = desk.run_paper_session(session_id=f"s{i}", ts_utc=day + "T12:00:00Z",
                                       mode=mode,
                                       data_source="src" if feed else "no_feed",
                                       snapshot=snap)
            desk.append_session_ledger(r, path=path)
        return path

    def test_counts_only_forward_feed_days(self):
        path = self._ledger([("forward", True, "2026-12-01"),
                             ("forward", True, "2026-12-01"),
                             ("forward", True, "2026-12-02"),
                             ("forward", False, "2026-12-03"),
                             ("historical", True, "2026-12-04")])
        c = desk.readiness_from_ledger(desk.read_session_ledger(path))
        self.assertEqual(c["paper_track_days"], 2)
        self.assertEqual(c["feedless_sessions"], 1)
        self.assertEqual(c["historical_sessions"], 1)
        self.assertFalse(c["track_ready"])

    def test_fourteen_forward_days_makes_track_ready(self):
        receipts = [{"mode": "forward", "feed_ok": True,
                     "ts_utc": f"2027-01-{d:02d}T12:00:00Z"} for d in range(1, 15)]
        c = desk.readiness_from_ledger(receipts)
        self.assertTrue(c["track_ready"])
        self.assertEqual(c["paper_track_days"], 14)

    def test_missing_ledger_is_empty_not_crash(self):
        self.assertEqual(desk.read_session_ledger("/nonexistent/ledger.jsonl"), [])


class SessionGuardTests(unittest.TestCase):
    """needs_session_today: one successful session per UTC day, retries open."""

    def _now(self):
        return datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)

    def test_empty_ledger_needs_a_session(self):
        self.assertTrue(desk.needs_session_today([], self._now()))

    def test_feedless_today_does_not_block_a_retry(self):
        rows = [{"ts_utc": "2026-12-20T05:00:00Z", "feed_ok": False}]
        self.assertTrue(desk.needs_session_today(rows, self._now()))

    def test_successful_session_today_blocks_a_second(self):
        rows = [{"ts_utc": "2026-12-20T12:08:18Z", "feed_ok": True}]
        self.assertFalse(desk.needs_session_today(rows, self._now()))

    def test_yesterdays_session_does_not_block_today(self):
        rows = [{"ts_utc": "2026-12-19T12:08:18Z", "feed_ok": True}]
        self.assertTrue(desk.needs_session_today(rows, self._now()))


if __name__ == "__main__":
    unittest.main()
