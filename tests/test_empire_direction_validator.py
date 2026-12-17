"""Unit tests for scripts/empire_direction_validator.py."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestEmpireDirectionValidator(unittest.TestCase):
    def test_validator_execution(self):
        """Verify scripts/empire_direction_validator.py runs and passes with code 0."""
        script = ROOT / "scripts" / "empire_direction_validator.py"
        self.assertTrue(script.is_file(), "Validator script missing")

        proc = subprocess.run(
            [sys.executable, "-B", str(script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, f"Validator failed: {proc.stderr}")

        data = json.loads(proc.stdout)
        self.assertEqual(data.get("schema"), "EMPIRE_DIRECTION_VALIDATION_V1")
        self.assertTrue(data.get("ok"))
        self.assertEqual(data.get("pillars_intact"), 15)
        self.assertEqual(len(data.get("missing_pillars", [])), 0)
        self.assertTrue(data.get("target_architecture_valid"))
        self.assertTrue(data.get("bans_enforced"))
        self.assertTrue(data.get("directives_verified"))
        self.assertTrue(data.get("scaling_and_seo_valid"))
        self.assertTrue(data.get("multipliers_valid"))
        self.assertTrue(data.get("zero_mistake_safety_valid"))
        self.assertTrue(data.get("tier_bar_architecture_valid"))

    def test_validator_direct(self):
        """Verify validator function directly."""
        from scripts.empire_direction_validator import validate_empire_direction

        res = validate_empire_direction()
        self.assertTrue(res["ok"])
        self.assertEqual(res["pillars_checked"], 15)
        self.assertEqual(res["pillars_intact"], 15)
        self.assertTrue(res["target_architecture_valid"])
        self.assertTrue(res["bans_enforced"])
        self.assertTrue(res["directives_verified"])
        self.assertTrue(res["scaling_and_seo_valid"])
        self.assertTrue(res["multipliers_valid"])
        self.assertTrue(res["zero_mistake_safety_valid"])
        self.assertTrue(res["tier_bar_architecture_valid"])


if __name__ == "__main__":
    unittest.main()
