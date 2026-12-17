"""Unit test for the Empire 322-Agent Target Architecture and Hierarchy."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCH_PATH = ROOT / "config" / "empire-322-agent-target-architecture.json"


class TestEmpire322AgentTargetArchitecture(unittest.TestCase):
    def test_architecture_file_exists_and_is_valid_json(self):
        self.assertTrue(ARCH_PATH.is_file(), "Architecture file must exist")
        doc = json.loads(ARCH_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc.get("schema"), "KHATTRI_EMPIRE_322_AGENT_TARGET_ARCHITECTURE_V1")

    def test_hierarchy_levels_are_present_in_order(self):
        doc = json.loads(ARCH_PATH.read_text(encoding="utf-8"))
        hierarchy = doc.get("hierarchy", {})
        self.assertIn("level_1_sovereign_owner", hierarchy)
        self.assertIn("level_2_one_roof_core", hierarchy)
        self.assertIn("level_3_orchestrators", hierarchy)
        self.assertIn("level_4_specialists_322_target", hierarchy)

    def test_council_five_pillars_are_defined(self):
        doc = json.loads(ARCH_PATH.read_text(encoding="utf-8"))
        council = (
            doc.get("hierarchy", {})
            .get("level_3_orchestrators", {})
            .get("sovereign_council", {})
            .get("pillars", [])
        )
        pillar_names = {p.get("name") for p in council}
        expected = {
            "Failure Investigator",
            "Principle Thinker",
            "Expansionist",
            "Outsider",
            "Executioner",
        }
        self.assertEqual(pillar_names, expected)

    def test_specialists_sum_to_exact_322_target(self):
        doc = json.loads(ARCH_PATH.read_text(encoding="utf-8"))
        specs = doc.get("hierarchy", {}).get("level_4_specialists_322_target", {})
        self.assertEqual(specs.get("target_roles_total"), 322)
        breakdown = specs.get("breakdown_by_lane", {})
        self.assertEqual(breakdown.get("trading_desk", {}).get("target_roles"), 72)
        content_channels = [
            "ch1_unfortunately_human",
            "ch2_toonbaazi",
            "ch3_deeptrace",
            "instagram_reels",
            "facebook_video",
        ]
        for ch in content_channels:
            self.assertEqual(
                breakdown.get(ch, {}).get("target_roles"),
                50,
                f"{ch} must have 50 target roles",
            )
        total = breakdown.get("trading_desk", {}).get("target_roles", 0) + sum(
            breakdown.get(ch, {}).get("target_roles", 0) for ch in content_channels
        )
        self.assertEqual(total, 322)


if __name__ == "__main__":
    unittest.main()
