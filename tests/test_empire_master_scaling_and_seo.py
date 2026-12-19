"""Unit tests for config/empire-master-scaling-and-seo-architecture.json."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestEmpireMasterScalingAndSEO(unittest.TestCase):
    def setUp(self):
        file_path = ROOT / "config" / "empire-master-scaling-and-seo-architecture.json"
        self.assertTrue(file_path.is_file(), "Master scaling and SEO file missing")
        self.data = json.loads(file_path.read_text(encoding="utf-8"))

    def test_schema_and_owner(self):
        self.assertEqual(self.data.get("schema"), "KHATTRI_EMPIRE_MASTER_SCALING_AND_SEO_V1")
        self.assertEqual(self.data.get("owner"), "Sovereign Owner")
        self.assertEqual(self.data.get("core_command"), "/empire")

    def test_exponential_cadence_ladder_powers_of_two(self):
        ladder = self.data.get("exponential_cadence_ladder", {})
        self.assertEqual(ladder.get("progression_base"), 2)
        stages = ladder.get("stages", [])
        self.assertEqual(len(stages), 5)
        levels = [s["level"] for s in stages]
        self.assertEqual(levels, [1, 2, 4, 8, 16])
        releases = [s["weekly_target_releases"] for s in stages]
        self.assertEqual(releases, [1, 2, 4, 8, 16])

    def test_audience_views_ambition_ladder(self):
        audience = self.data.get("audience_views_ambition_ladder", {})
        milestones = audience.get("milestones", [])
        self.assertEqual(len(milestones), 6)
        names = [m["milestone"] for m in milestones]
        self.assertIn("1K Views", names)
        self.assertIn("10K Views", names)
        self.assertIn("100K Views", names)
        self.assertIn("1M Views", names)
        self.assertIn("10M Views", names)
        self.assertIn("100M Views", names)

    def test_multipliers_trinity(self):
        trinity = self.data.get("multipliers_trinity", {})
        self.assertIn("10x_cinematic_polish", trinity)
        self.assertIn("100x_speed_and_scale", trinity)
        self.assertIn("1000x_resonance_and_reach", trinity)

    def test_universal_seo_and_description_architecture(self):
        seo = self.data.get("universal_seo_and_description_architecture", {})
        self.assertIn("title_framework", seo)
        blueprint = seo.get("description_universal_blueprint", [])
        self.assertEqual(len(blueprint), 7)
        anti_spam = seo.get("anti_spam_and_hygiene_rules", [])
        self.assertGreaterEqual(len(anti_spam), 3)

    def test_channels_coverage(self):
        coverage = self.data.get("channels_coverage", {})
        for ch in ("CH1", "CH2", "CH3", "Instagram", "Facebook", "Trading", "One_Roof"):
            self.assertIn(ch, coverage)


if __name__ == "__main__":
    unittest.main()
