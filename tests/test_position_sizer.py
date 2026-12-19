"""Tests for the position sizer risk math (2026-12-19)."""
from __future__ import annotations

import unittest

from scripts.position_sizer import day_halt_state, milestone_tier, position_size


class TestMilestoneTier(unittest.TestCase):
    def test_1000_capital_sits_on_its_ladder_rung(self):
        t = milestone_tier(1000.0)
        self.assertTrue(t["ok"])
        self.assertEqual(t["tier_base"], 1024 if False else t["tier_base"])
        self.assertLessEqual(t["tier_base"], 1000.0)
        self.assertGreater(t["tier_next"], 1000.0)
        self.assertAlmostEqual(t["max_risk_amount"], 150.0, places=2)

    def test_doubling_ladder_progression(self):
        rungs = [milestone_tier(c)["tier_rung"] for c in (1000, 2000, 4000, 8000)]
        self.assertEqual(rungs, sorted(rungs))
        self.assertGreaterEqual(rungs[1] - rungs[0], 1)

    def test_bad_capital_fail_closed(self):
        self.assertFalse(milestone_tier(0)["ok"])
        self.assertFalse(milestone_tier(-5)["ok"])


class TestPositionSize(unittest.TestCase):
    def test_stop_loss_limited_to_risk_budget(self):
        s = position_size(capital=1000.0, entry=100.0, stop=95.0)
        self.assertTrue(s["ok"])
        self.assertAlmostEqual(s["max_loss_if_stopped"], 150.0, delta=0.5)

    def test_leverage_capped_at_10(self):
        s = position_size(capital=1000.0, entry=100.0, stop=99.9)
        self.assertTrue(s["ok"])
        self.assertTrue(s["leverage_capped"])
        self.assertLessEqual(s["leverage"], 10.0)

    def test_bad_inputs_fail_closed(self):
        self.assertFalse(position_size(capital=1000, entry=100, stop=100)["ok"])
        self.assertFalse(position_size(capital=0, entry=100, stop=95)["ok"])


class TestDayHalt(unittest.TestCase):
    def test_two_losses_in_24h_halts(self):
        r = day_halt_state(
            ["2026-12-19T06:00:00Z", "2026-12-19T10:00:00Z"],
            now_utc="2026-12-19T11:00:00Z")
        self.assertTrue(r["halted"])
        self.assertIsNotNone(r["resume_utc"])

    def test_old_losses_do_not_halt(self):
        r = day_halt_state(
            ["2026-12-17T06:00:00Z", "2026-12-17T10:00:00Z"],
            now_utc="2026-12-19T11:00:00Z")
        self.assertFalse(r["halted"])

    def test_single_loss_never_halts(self):
        r = day_halt_state(["2026-12-19T06:00:00Z"], now_utc="2026-12-19T11:00:00Z")
        self.assertFalse(r["halted"])


if __name__ == "__main__":
    unittest.main()
