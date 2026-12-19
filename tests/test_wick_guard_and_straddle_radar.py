"""Tests for the wick guard and straddle radar mechanisms (2026-12-19)."""
from __future__ import annotations

import unittest

from scripts.straddle_radar import compression_state, dual_side_favored
from scripts.wick_guard import snapshot_hazard, wick_profile, wick_safe_stop


def _row(o, h, l, c):
    return {"open": o, "high": h, "low": l, "close": c}


class TestWickGuard(unittest.TestCase):
    def test_hunt_candle_detected(self):
        # Tiny body, huge both-side wicks: the classic stop-hunt candle.
        p = wick_profile(_row(100.0, 110.0, 90.0, 100.5))
        self.assertTrue(p["ok"])
        self.assertTrue(p["hunt_candle"])

    def test_normal_candle_is_not_flagged(self):
        p = wick_profile(_row(100.0, 103.0, 99.0, 102.5))
        self.assertFalse(p["upper_spike"])
        self.assertFalse(p["lower_spike"])
        self.assertFalse(p["hunt_candle"])

    def test_wick_safe_stop_sits_below_the_low_for_long(self):
        s = wick_safe_stop(side="long", entry=101.0,
                           row=_row(100.0, 110.0, 90.0, 100.5))
        self.assertTrue(s["ok"])
        self.assertLessEqual(s["wick_adjusted_stop"], 90.0)

    def test_snapshot_hazard_rates_high_on_many_spikes(self):
        rows = [_row(100, 110, 90, 100.5) for _ in range(5)]
        h = snapshot_hazard(rows)
        self.assertTrue(h["ok"])
        self.assertIn(h["hazard"], ("HIGH", "MEDIUM"))

    def test_bad_rows_are_fail_closed(self):
        self.assertFalse(wick_profile({"open": 1})["ok"])
        self.assertFalse(snapshot_hazard([{"x": 1}])["ok"])


class TestStraddleRadar(unittest.TestCase):
    def _squeeze_rows(self):
        rows = [_row(100, 101, 99, 100.2), _row(100, 101, 99, 99.8),
                _row(100, 101, 99, 100.1), _row(100, 101, 99, 99.9)]
        # Tight ranges (ratio ~0.25 vs baseline) and a balanced close mix.
        rows += [_row(100, 100.3, 99.7, 100.1), _row(100, 100.3, 99.7, 99.9),
                 _row(100, 100.2, 99.8, 100.1), _row(100, 100.2, 99.8, 99.9)]
        return rows

    def test_squeeze_detected_after_wide_baseline(self):
        comp = compression_state(self._squeeze_rows())
        self.assertTrue(comp["ok"])
        self.assertEqual(comp["state"], "SQUEEZE")

    def test_dual_side_favored_on_balanced_squeeze(self):
        d = dual_side_favored(self._squeeze_rows())
        self.assertTrue(d["ok"])
        self.assertTrue(d["favored"])

    def test_dual_side_not_favored_on_trending_rows(self):
        rows = [_row(100 + i, 101 + i, 99 + i, 101 + i) for i in range(8)]
        d = dual_side_favored(rows)
        self.assertFalse(d["favored"])

    def test_too_few_rows_fail_closed(self):
        self.assertFalse(compression_state([_row(1, 2, 1, 1.5)])["ok"])


if __name__ == "__main__":
    unittest.main()
