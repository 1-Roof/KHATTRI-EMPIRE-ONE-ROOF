"""Tests for the one-shot GO-readiness alert (2026-12-19)."""
from __future__ import annotations

import unittest

from scripts.go_readiness_alert import ready_alert_state


def _row(day: str):
    return {"schema": "TRADING_PAPER_SESSION_V1", "mode": "forward",
            "feed_ok": True, "ts_utc": day + "T12:00:00Z"}


class TestReadyAlert(unittest.TestCase):
    def test_no_alert_before_track_completes(self):
        rows = [_row("2026-12-%02d" % d) for d in range(1, 8)]
        verdict = ready_alert_state(rows, already_alerted=False)
        self.assertFalse(verdict["should_alert"])
        self.assertFalse(verdict["counters"]["track_ready"])

    def test_alert_fires_exactly_once_when_track_completes(self):
        rows = [_row("2026-12-%02d" % d) for d in range(1, 15)]
        first = ready_alert_state(rows, already_alerted=False)
        self.assertTrue(first["should_alert"])
        second = ready_alert_state(rows, already_alerted=True)
        self.assertFalse(second["should_alert"])

    def test_feedless_days_never_complete_the_track(self):
        rows = [_row("2026-12-%02d" % d) for d in range(1, 15)]
        for r in rows[:7]:
            r["feed_ok"] = False
        verdict = ready_alert_state(rows, already_alerted=False)
        self.assertFalse(verdict["should_alert"])
        self.assertFalse(verdict["counters"]["track_ready"])

    def test_summary_has_no_markdown_specials(self):
        rows = [_row("2026-12-%02d" % d) for d in range(1, 15)]
        verdict = ready_alert_state(rows, already_alerted=False)
        for ch in "_*`[":
            self.assertNotIn(ch, verdict["summary"])


if __name__ == "__main__":
    unittest.main()
