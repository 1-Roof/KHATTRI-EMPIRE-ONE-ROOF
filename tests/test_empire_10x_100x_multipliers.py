"""Unit tests for config/empire-10x-100x-multipliers-matrix.json."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestEmpire10x100xMultipliers(unittest.TestCase):
    def setUp(self):
        matrix_path = ROOT / "config" / "empire-10x-100x-multipliers-matrix.json"
        self.assertTrue(matrix_path.is_file(), "Multipliers matrix file missing")
        self.data = json.loads(matrix_path.read_text(encoding="utf-8"))

    def test_schema_and_owner(self):
        self.assertEqual(self.data.get("schema"), "KHATTRI_EMPIRE_10X_100X_MULTIPLIERS_V1")
        self.assertEqual(self.data.get("owner"), "Sovereign Owner")
        self.assertIn("10X Cinematic Polish", self.data.get("core_philosophy", ""))
        self.assertIn("100X Speed & Scale Ambition", self.data.get("core_philosophy", ""))

    def test_10x_cinematic_polish_channels(self):
        polish = self.data.get("multiplier_10x_cinematic_polish", {})
        self.assertIn("definition", polish)
        self.assertGreaterEqual(len(polish.get("universal_rules", [])), 4)

        channels = polish.get("channels", {})
        self.assertEqual(len(channels), 5)
        for ch in ("CH1_Unfortunately_Human", "CH2_Toonbaazi", "CH3_DeepTrace", "Instagram", "Facebook"):
            self.assertIn(ch, channels)
            cfg = channels[ch]
            self.assertIn("-14 LUFS", cfg.get("audio_standard", ""))
            self.assertGreaterEqual(len(cfg.get("craft_pillars", [])), 4)

    def test_100x_speed_and_scale_ambition(self):
        scale = self.data.get("multiplier_100x_speed_and_scale_ambition", {})
        self.assertIn("definition", scale)
        pillars = scale.get("architectural_pillars", [])
        self.assertEqual(len(pillars), 5)

        pillar_names = [p["pillar"] for p in pillars]
        self.assertTrue(any("322 Target Roles" in name for name in pillar_names))
        self.assertTrue(any("No-Laptop 24/7 Cloud" in name for name in pillar_names))
        self.assertTrue(any("Free GPU" in name for name in pillar_names))
        self.assertTrue(any("Autonomous Self-Repair" in name for name in pillar_names))
        self.assertTrue(any("Multi-Cloud Sovereign" in name for name in pillar_names))

        honesty = scale.get("honesty_boundaries", {})
        self.assertFalse(honesty.get("is_view_multiplier_guarantee"))
        self.assertFalse(honesty.get("is_financial_profit_claim"))


if __name__ == "__main__":
    unittest.main()
