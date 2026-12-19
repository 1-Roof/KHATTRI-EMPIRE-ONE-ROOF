"""Auto-coverage guard: no empire component may sit outside the defense grid
(owner 2026-12-19: 'mujhe tujhe batana na pade na yaad karvana pade')."""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import empire_coverage_verifier  # noqa: E402


class EmpireCoverageVerifierTests(unittest.TestCase):
    def test_every_component_maps_to_a_trained_department(self):
        report = empire_coverage_verifier.verify(ROOT)
        self.assertTrue(report["ok"], report["problems"])
        self.assertGreaterEqual(report["departments"], 23)
        self.assertEqual(report["covered"], report["components_scanned"])

    def test_registry_departments_all_trained_with_layers(self):
        import json
        reg = json.loads((ROOT / "config" / "empire-army-training-registry.json").read_text(encoding="utf-8"))
        for name, dep in reg["departments"].items():
            with self.subTest(department=name):
                self.assertIs(dep["trained"], True)
                for key in ("manager", "security_guard", "data_guard", "strict_passes", "output_gate"):
                    self.assertIn(key, dep)


if __name__ == "__main__":
    unittest.main()
