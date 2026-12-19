"""Army readiness: every department must carry ALL layers (owner 2026-12-19:
'koi ek jagah zyada ek jagah kam nahi... no weak')."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ("manager", "agents", "training_sops", "security_guard", "data_guard",
            "strict_passes", "output_gate", "trained")


class EmpireArmyTrainingRegistryTests(unittest.TestCase):
    def setUp(self):
        self.reg = json.loads(
            (ROOT / "config" / "empire-army-training-registry.json").read_text(encoding="utf-8"))

    def test_every_department_carries_all_layers(self):
        deps = self.reg["departments"]
        self.assertGreaterEqual(len(deps), 7)
        for name, dep in deps.items():
            with self.subTest(department=name):
                for key in REQUIRED:
                    self.assertIn(key, dep, f"{name} missing {key}")
                self.assertIs(dep["trained"], True)

    def test_security_and_data_guards_are_named_teams(self):
        sec = self.reg["departments"]["security_and_data_guards"]
        self.assertGreaterEqual(len(sec["security_guard"]), 4)
        self.assertGreaterEqual(len(sec["data_guard"]), 3)

    def test_no_weak_rule_and_guard_layer_exist(self):
        self.assertIn("no_weak_rule", self.reg)
        self.assertGreaterEqual(len(self.reg["guard_layer_after_all_that"]), 6)
        self.assertGreaterEqual(len(self.reg["weak_spot_closures_2026_12_19"]), 3)


if __name__ == "__main__":
    unittest.main()
