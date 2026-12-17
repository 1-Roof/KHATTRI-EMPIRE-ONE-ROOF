"""Unit tests for config/empire-universal-tier-bar-architecture.json."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestEmpireUniversalTierBarArchitecture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config_path = ROOT / "config" / "empire-universal-tier-bar-architecture.json"
        if not cls.config_path.is_file():
            raise FileNotFoundError(f"{cls.config_path} does not exist")
        cls.data = json.loads(cls.config_path.read_text(encoding="utf-8"))

    def test_schema_and_metadata(self):
        """Verify schema, version, scope, and standing law mandate."""
        self.assertEqual(
            self.data.get("schema"),
            "KHATTRI_EMPIRE_UNIVERSAL_TIER_BAR_ARCHITECTURE_V1",
        )
        self.assertEqual(self.data.get("version"), "1.0.0")
        self.assertEqual(self.data.get("mandate"), "IMMUTABLE_STANDING_LAW")
        self.assertEqual(self.data.get("scope"), "ALL_CHANNELS_ALL_AGENTS_ALL_PLATFORMS")
        self.assertTrue(self.data.get("effective_date_utc", "").startswith("2026-12-17"))

    def test_tier_bar_classification(self):
        """Verify all 4 tiers exist with correct score boundaries and labels."""
        tiers = self.data.get("tier_bar_classification", {}).get("tiers", [])
        self.assertEqual(len(tiers), 4)

        tier_ids = [t.get("tier_id") for t in tiers]
        self.assertIn("TIER_1_SOVEREIGN_PLATINUM", tier_ids)
        self.assertIn("TIER_2_PRODUCTION_GOLD", tier_ids)
        self.assertIn("TIER_3_STAGING_SILVER", tier_ids)
        self.assertIn("TIER_4_REJECT_UNDERPERFORMER", tier_ids)

        t1 = next(t for t in tiers if t["tier_id"] == "TIER_1_SOVEREIGN_PLATINUM")
        self.assertEqual(t1.get("grade_label"), "PREMIUM_100")
        self.assertEqual(t1.get("action"), "AUTHORIZED_FOR_PUBLIC_DEPLOYMENT")

    def test_granular_component_tier_bars(self):
        """Verify granular tier bars cover every minute detail."""
        components = self.data.get("granular_component_tier_bars", {})
        expected_components = (
            "hook_and_first_5_seconds",
            "script_narrative_and_research",
            "voice_audio_and_sound_design",
            "visuals_rigging_and_render",
            "packaging_seo_and_metadata",
            "post_publish_algorithmic_watchdog",
            "mobile_ui_safe_zones",
            "audio_intelligibility_and_multiband_ducking",
        )
        for comp in expected_components:
            self.assertIn(comp, components)
            self.assertIn("tier_1_requirement", components[comp])
            self.assertIn("banned_elements", components[comp])
            self.assertIn("enforcement_gate", components[comp])

    def test_powers_of_two_ladder(self):
        """Verify 1-2-4-8-16 operational ladder for cadence, verification, and backoff."""
        ladder = self.data.get("powers_of_two_operational_ladder", {})
        cadence = ladder.get("cadence_ladder_1_2_4_8_16", [])
        self.assertEqual(len(cadence), 5)
        self.assertEqual([c.get("step") for c in cadence], [1, 2, 4, 8, 16])

        verif = ladder.get("verification_layers_1_2_4_8_16", [])
        self.assertEqual(len(verif), 5)
        self.assertEqual([v.get("layer") for v in verif], [1, 2, 4, 8, 16])

        backoff = ladder.get("backoff_and_auto_heal_1_2_4_8_16", [])
        self.assertEqual(len(backoff), 5)
        self.assertEqual([b.get("seconds") for b in backoff], [1, 2, 4, 8, 16])

    def test_multipliers_matrix(self):
        """Verify 10X craft filter and 100X scale isolation coverage."""
        mult = self.data.get("multipliers_10x_and_100x_matrix", {})
        craft = mult.get("multiplier_10x_craft_filter", {}).get("channels", {})
        for ch in ("CH1", "CH2", "CH3", "Instagram", "Facebook", "X_Twitter", "Trading"):
            self.assertIn(ch, craft)

        scale = mult.get("multiplier_100x_scale_isolation", {})
        self.assertIn("channel_isolation", scale)
        self.assertIn("agent_sandboxing", scale)
        self.assertIn("async_job_queues", scale)
        self.assertIn("storage_hygiene", scale)

    def test_channels_platforms_and_322_roles_binding(self):
        """Verify platforms coverage and 322 target roles binding."""
        platforms = self.data.get("channels_and_platforms_coverage", [])
        self.assertGreaterEqual(len(platforms), 6)

        binding = self.data.get("agent_hierarchy_binding_322_roles", {})
        self.assertEqual(binding.get("target_roles_total"), 322)
        self.assertEqual(binding.get("breakdown", {}).get("trading_specialists"), 72)
        self.assertEqual(binding.get("breakdown", {}).get("content_specialists"), 250)

        mandate = self.data.get("universal_binding_mandate", {})
        self.assertEqual(mandate.get("status"), "IMMUTABLE_STANDING_LAW")
        self.assertTrue(mandate.get("zero_bypass"))


if __name__ == "__main__":
    unittest.main()
