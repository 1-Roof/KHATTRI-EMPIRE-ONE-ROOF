"""The daily security-safety sweep must stay complete, pinned and secret-free.

Pins: the workflow runs every scanner and gate (public surface, hygiene gate,
322-roster verify, direction validator, safety regressions), uses only
registry-pinned actions, carries no repository secrets, and the persisted
report never contains secret values.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "security-safety-sweep.yml"


class SweepWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.registry = json.loads(
            (ROOT / "config" / "pipeline-registry.json").read_text(encoding="utf-8"))

    def test_workflow_is_registered_with_safe_flags(self):
        entry = self.registry["current_workflows"]["security-safety-sweep.yml"]
        self.assertFalse(entry["external_publish"])
        self.assertFalse(entry["destructive_actions"])
        self.assertTrue(entry["schedule"])
        kit = json.loads((ROOT / "kit-source-v11.23" / "app" / "config" /
                          "pipeline-registry.json").read_text(encoding="utf-8"))
        self.assertIn("security-safety-sweep.yml", kit["current_workflows"])

    def test_every_scanner_and_gate_runs(self):
        for command in ("scripts/public_surface_scan.py",
                        "scripts/hygiene_gate.py",
                        "scripts/empire_322_roster.py --verify",
                        "scripts/empire_direction_validator.py",
                        "scripts/owner_priority_loyalty_gate.py",
                        "test_public_surface_scan",
                        "test_repository_hygiene",
                        "test_ci_checkout_scope",
                        "test_empire_322_roster",
                        "dependabot/alerts",
                        "scripts/git_persist_state.py"):
            with self.subTest(command=command):
                self.assertIn(command, self.text)

    def test_dependabot_alerts_fail_on_critical_only(self):
        self.assertIn("fail on open critical", self.text)
        self.assertIn('"critical", 0) > 0', self.text)
        self.assertIn("unavailable_to_token", self.text)
        self.assertIn("security-events: read", self.text)

    def test_actions_are_registry_pinned(self):
        pins = self.registry["action_pins"]
        for match in re.finditer(r"uses:\s*([^\s@]+)@([a-f0-9]{40})", self.text):
            action, commit = match.group(1), match.group(2)
            with self.subTest(action=action):
                self.assertEqual(pins[action]["commit"], commit)

    def test_no_repository_secrets_are_exposed(self):
        self.assertNotIn("secrets.", self.text)
        # The only token allowed is the ephemeral Actions token.
        self.assertNotRegex(self.text, r"\$\{\{\s*secrets\.")
        self.assertIn("GH_TOKEN: ${{ github.token }}", self.text)
        self.assertIn("persist-credentials: false", self.text)

    def test_report_carries_no_secret_values(self):
        self.assertIn('"secret_values_included": False', self.text)
        self.assertIn("SECURITY_SAFETY_SWEEP_REPORT_V1", self.text)

    def test_owner_loyalty_gate_runs_daily_and_is_receipted(self):
        self.assertIn("id: loyalty", self.text)
        self.assertIn("LOYALTY: ${{ steps.loyalty.outcome }}", self.text)
        self.assertIn('"LOYALTY"', self.text)
        self.assertIn("KHATTRI sole-owner lock", self.text)

    def test_security_settings_surface_is_verified_daily(self):
        self.assertIn("id: security_settings", self.text)
        self.assertIn("SECURITY_SETTINGS: ${{ steps.security_settings.outcome }}", self.text)
        self.assertIn('"SECURITY_SETTINGS"', self.text)
        for needle in ("private-vulnerability-reporting",
                       "code-scanning/alerts",
                       "secret-scanning/alerts",
                       "code-scanning/analyses",
                       "main-protection",
                       "state/security-settings-sweep.json",
                       "unavailable_to_workflow_token"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.text)

    def test_security_settings_failures_are_named_not_pap(self):
        self.assertIn('"secret_values_included": False', self.text)
        self.assertIn("security settings regression", self.text)
        self.assertIn("private vulnerability reporting is OFF", self.text)
        self.assertIn("main-protection ruleset not active", self.text)
        self.assertIn("code scanning analyses stale", self.text)
        self.assertIn("code_scanning_alert_details", self.text)
        self.assertIn("code_scanning_alerts_by_rule", self.text)

    def test_code_scanning_alerts_are_baseline_named_and_new_fails(self):
        self.assertIn("CODE_SCANNING_BASELINE", self.text)
        self.assertIn("NEW code scanning alerts", self.text)
        self.assertIn("baseline_resolved_alerts", self.text)
        self.assertIn("baseline_known_alerts", self.text)
        entries = re.findall(r"\n\s+(\d+): \('(?:py|js)/", self.text)
        self.assertEqual(len(entries), 36, "every known alert stays named in the baseline")
        self.assertEqual(sorted(map(int, entries)), list(range(1, 37)))
        self.assertIn("not editable", self.text)


if __name__ == "__main__":
    unittest.main()
