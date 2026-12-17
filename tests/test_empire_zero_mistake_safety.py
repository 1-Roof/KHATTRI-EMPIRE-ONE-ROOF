"""Unit tests for config/empire-zero-mistake-safety-architecture.json."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestEmpireZeroMistakeSafety(unittest.TestCase):
    def setUp(self):
        file_path = ROOT / "config" / "empire-zero-mistake-safety-architecture.json"
        self.assertTrue(file_path.is_file(), "Zero mistake safety architecture file missing")
        self.data = json.loads(file_path.read_text(encoding="utf-8"))

    def test_schema_and_owner(self):
        self.assertEqual(self.data.get("schema"), "KHATTRI_EMPIRE_ZERO_MISTAKE_SAFETY_V1")
        self.assertEqual(self.data.get("owner"), "Praveen Khattri")
        mandate = self.data.get("universal_binding_mandate", {})
        self.assertEqual(mandate.get("status"), "IMMUTABLE_STANDING_LAW")
        self.assertIn("running and future agents", mandate.get("enforcement_scope", ""))

    def test_ladder_1_2_4_8_16_layers(self):
        ladder = self.data.get("ladder_1_2_4_8_16_verification", {})
        layers = ladder.get("layers", [])
        self.assertEqual(len(layers), 5)
        layer_numbers = [l["layer"] for l in layers]
        self.assertEqual(layer_numbers, [1, 2, 4, 8, 16])
        for layer in layers:
            self.assertIn("name", layer)
            self.assertIn("action", layer)
            self.assertIn("fail_action", layer)

    def test_multiplier_10x_craft_filter(self):
        craft = self.data.get("multiplier_10x_craft_filter", {})
        checkpoints = craft.get("checkpoints", [])
        self.assertGreaterEqual(len(checkpoints), 4)
        self.assertIn("gate_enforcement", craft)

    def test_multiplier_100x_scale_isolation(self):
        scale = self.data.get("multiplier_100x_scale_isolation", {})
        controls = scale.get("controls", [])
        self.assertEqual(len(controls), 4)
        control_names = [c["control"] for c in controls]
        self.assertTrue(any("Independent Isolation" in name for name in control_names))
        self.assertTrue(any("Transactional Idempotency" in name for name in control_names))
        self.assertTrue(any("Kill-Switch" in name for name in control_names))
        self.assertTrue(any("Auto-Unlist" in name for name in control_names))


if __name__ == "__main__":
    unittest.main()
