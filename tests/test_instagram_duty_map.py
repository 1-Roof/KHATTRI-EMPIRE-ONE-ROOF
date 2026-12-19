"""Duty-map defense grid: the 50-agent IG map must carry bars, tiers and
output gates for every tiny thing (owner requirement 2026-12-19)."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InstagramDutyMapTests(unittest.TestCase):
    def setUp(self):
        self.duty = json.loads(
            (ROOT / "config" / "instagram-agent-duty-map.json").read_text(encoding="utf-8"))

    def test_eight_teams_sum_to_fifty_agents(self):
        teams = self.duty["teams"]
        self.assertEqual(len(teams), 8)
        self.assertEqual(sum(t["size"] for t in teams), 50)
        self.assertEqual(self.duty["totals"]["agents"], 50)

    def test_every_team_has_lead_members_and_duties(self):
        for team in self.duty["teams"]:
            with self.subTest(team=team["team_id"]):
                self.assertTrue(team["lead"])
                self.assertTrue(team["members"])
                self.assertGreaterEqual(len(team["duties"]), 2)

    def test_quality_bars_pin_premium_100_score_and_output_gate(self):
        bars = self.duty["quality_bars"]
        self.assertIn("100/100", bars["premium_score_required"])
        for key in ("audio_bar", "visual_bar", "copy_bar", "identity_bar", "output_gate"):
            with self.subTest(bar=key):
                self.assertTrue(bars[key])
        self.assertIn("publish stays off", bars["output_gate"])

    def test_gates_remain_owner_locked(self):
        gates = " ".join(self.duty["gates_unchanged"]).lower()
        self.assertIn("zero_guessing", gates)
        self.assertIn("publish stays off", gates)
        self.assertIn("owner", gates)

    def test_owner_music_direction_recorded(self):
        self.assertIn("wahan ka alag hai", self.duty["owner_directions"]["music"])
        self.assertIn("learning", self.duty["owner_directions"]["activation"].lower())


if __name__ == "__main__":
    unittest.main()
