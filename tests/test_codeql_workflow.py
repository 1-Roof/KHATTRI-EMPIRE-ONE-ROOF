"""CodeQL advanced setup must stay pinned, minimal and language-complete.

Pins: the workflow uses only registry-pinned node24 actions at exact commits,
scans python + javascript, grants exactly the permissions code scanning needs
(security-events: write), exposes no repository secrets, and stays registered
in both pipeline registries.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "codeql.yml"
CODEQL_COMMIT = "536ab0cf61cdc964bbc218ac93b5274e7c297b2c"


class CodeQLWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.registry = json.loads(
            (ROOT / "config" / "pipeline-registry.json").read_text(encoding="utf-8"))

    def test_workflow_is_registered_with_safe_flags(self):
        entry = self.registry["current_workflows"]["codeql.yml"]
        self.assertFalse(entry["external_publish"])
        self.assertFalse(entry["destructive_actions"])
        kit = json.loads((ROOT / "kit-source-v11.23" / "app" / "config" /
                          "pipeline-registry.json").read_text(encoding="utf-8"))
        self.assertIn("codeql.yml", kit["current_workflows"])

    def test_actions_are_registry_pinned_node24(self):
        pins = self.registry["action_pins"]
        used = set()
        for match in re.finditer(r"uses:\s*([^\s@]+)@([a-f0-9]{40})", self.text):
            action, commit = match.group(1), match.group(2)
            used.add(action)
            self.assertIn(action, pins)
            self.assertEqual(pins[action]["commit"], commit)
            self.assertEqual(pins[action]["runtime"], "node24")
            self.assertRegex(pins[action]["release"], r"^v\d+\.\d+\.\d+$")
        self.assertEqual(used, {"actions/checkout",
                                "github/codeql-action/init",
                                "github/codeql-action/analyze"})

    def test_codeql_commit_is_pinned_exactly(self):
        self.assertIn(f"github/codeql-action/init@{CODEQL_COMMIT}", self.text)
        self.assertIn(f"github/codeql-action/analyze@{CODEQL_COMMIT}", self.text)

    def test_languages_and_permissions_are_exact(self):
        self.assertIn("languages: python,javascript", self.text)
        self.assertIn("contents: read", self.text)
        self.assertIn("security-events: write", self.text)
        self.assertNotIn("contents: write", self.text)
        self.assertNotIn("secrets.", self.text)

    def test_schedule_and_triggers_are_present(self):
        self.assertIn("schedule:", self.text)
        self.assertIn("pull_request:", self.text)
        self.assertIn("push:", self.text)


if __name__ == "__main__":
    unittest.main()
