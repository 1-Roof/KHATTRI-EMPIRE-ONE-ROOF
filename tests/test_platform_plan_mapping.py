"""The platform plan mapping is mandatory: bars, tiers and references per platform.

Locks the Zero Guessing rule: Instagram's reference/identity may only come from
the owner's explicit concept, so its mapping must carry the locked marker and
invented reference names must never appear anywhere in the mapping.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAPPING = json.loads((ROOT / "config" / "platform-plan-mapping.json").read_text(encoding="utf-8"))
DIRECTION = (ROOT / "docs" / "EMPIRE-DIRECTION.md").read_text(encoding="utf-8")

EXPECTED_PLATFORMS = {
    "CH1_UNFORTUNATELY_HUMAN", "CH2_TOONBAAZI", "CH3_DEEPTRACE", "INSTAGRAM",
    "FACEBOOK", "TRADING", "ONE_ROOF", "ENGINEER",
}
LOCKED = "OWNER_LOCKED_ZERO_GUESSING"
DROPPED_IG_BRANDS = ("AURUM LOOM", "SIGNAL GILDED", "VELVET CIRCUIT")


class MappingShapeTests(unittest.TestCase):
    def test_every_platform_row_exists(self):
        self.assertEqual(set(MAPPING["platforms"]), EXPECTED_PLATFORMS)

    def test_universal_bar_and_bans_are_present(self):
        universal = MAPPING["universal"]
        self.assertIn("PREMIUM_100", universal["tier_bar"])
        self.assertTrue(universal["tier_ladder"])
        self.assertTrue(universal["universal_bans"])

    def test_plan_bars_tiers_and_references_are_mandatory(self):
        for name, row in MAPPING["platforms"].items():
            with self.subTest(platform=name):
                self.assertTrue(row["plan"]["kaam"].strip())
                self.assertTrue(row["plan"]["gate"].strip())
                self.assertTrue(row["bars"]["platform_bar"].strip())
                self.assertTrue(row["bars"]["bans"], f"{name} must list its bans")
                self.assertTrue(row["tiers"], f"{name} must list its tiers")
                self.assertTrue(row["references"], f"{name} must carry references")


class ZeroGuessingTests(unittest.TestCase):
    def test_instagram_reference_is_the_locked_marker_not_a_guess(self):
        self.assertEqual(MAPPING["platforms"]["INSTAGRAM"]["references"], [LOCKED])

    def test_invented_instagram_brands_never_appear_in_the_mapping(self):
        blob = json.dumps(MAPPING).upper()
        for brand in DROPPED_IG_BRANDS:
            self.assertNotIn(brand, blob.replace(" (", "(").replace("/ ", "/"), )

    def test_locked_marker_is_declared_only_for_instagram(self):
        carriers = [name for name, row in MAPPING["platforms"].items()
                    if LOCKED in row["references"]]
        self.assertEqual(carriers, ["INSTAGRAM"])


class ReferenceBindingTests(unittest.TestCase):
    def test_named_references_come_from_the_master_spec(self):
        """Every proper-noun reference in the mapping must exist in the direction
        doc -- the mapping may never invent a reference the owner did not give."""
        named = {
            "MEMORIA", "HARD TOONZ", "SPACE BETWEEN STARS",
        }
        for ref in named:
            with self.subTest(reference=ref):
                self.assertIn(ref, DIRECTION)
                self.assertIn(ref, json.dumps(MAPPING))

    def test_references_the_owner_ruled_out_do_not_come_back(self):
        """Owner 2026-12-23: Hard Toonz only for CH2, NASA banned on CH3."""
        platforms = MAPPING["platforms"]
        self.assertNotIn("NOT YOUR TYPE", json.dumps(platforms["CH2_TOONBAAZI"]).upper())
        self.assertNotIn("NASA", json.dumps(platforms["CH3_DEEPTRACE"]["references"]))

    def test_every_evidence_path_exists(self):
        for name, row in MAPPING["platforms"].items():
            for rel in row.get("enforcement", {}).get("evidence", []):
                with self.subTest(platform=name, path=rel):
                    self.assertTrue((ROOT / rel).exists(), f"missing evidence: {rel}")


class OneRoofViewTests(unittest.TestCase):
    def test_human_view_lists_every_platform(self):
        doc = (ROOT / "docs" / "PLATFORM-PLAN-MAPPING.md").read_text(encoding="utf-8")
        for label in ("CH1", "CH2", "CH3", "Instagram", "Facebook", "Trading",
                      "One Roof", "Engineer"):
            with self.subTest(platform=label):
                self.assertIn(label, doc)
        self.assertIn(LOCKED, doc)
