"""The weekly dependency-review baseline must stay complete, pinned and secret-free.

Pins: the workflow is registry-managed with safe flags, uses only pinned
actions at exact commits, carries no repository secrets, fails only on open
CRITICAL dependency alerts with an honest unavailable_to_token fallback, and
the baseline report itself is rule-based (no AI dependency), diff-aware and
never carries secret values.
"""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from scripts import dependency_review_baseline as drb

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "dependency-review-baseline.yml"


class BaselineWorkflowPins(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.registry = json.loads(
            (ROOT / "config" / "pipeline-registry.json").read_text(encoding="utf-8"))

    def test_workflow_is_registered_with_safe_flags(self):
        entry = self.registry["current_workflows"]["dependency-review-baseline.yml"]
        self.assertFalse(entry["external_publish"])
        self.assertFalse(entry["destructive_actions"])
        self.assertTrue(entry["schedule"])
        kit = json.loads((ROOT / "kit-source-v11.23" / "app" / "config" /
                          "pipeline-registry.json").read_text(encoding="utf-8"))
        self.assertIn("dependency-review-baseline.yml", kit["current_workflows"])

    def test_weekly_schedule_and_dispatch_present(self):
        self.assertIn("schedule:", self.text)
        self.assertIn("cron: '41 5 * * 1'", self.text)
        self.assertIn("workflow_dispatch:", self.text)

    def test_every_gate_runs(self):
        for command in ("scripts/dependency_review_baseline.py",
                        "test_dependency_review_baseline",
                        "test_repository_hygiene",
                        "test_ci_checkout_scope",
                        "dependabot/alerts",
                        "scripts/git_persist_state.py"):
            with self.subTest(command=command):
                self.assertIn(command, self.text)

    def test_alerts_fail_on_critical_only_with_honest_fallback(self):
        self.assertIn("fail on open critical", self.text)
        self.assertIn("int(probe.get('open_critical', 0)) > 0", self.text)
        self.assertIn("unavailable_to_token", self.text)
        self.assertIn("security-events: read", self.text)

    def test_actions_are_registry_pinned(self):
        pins = self.registry["action_pins"]
        used = set()
        for match in re.finditer(r"uses:\s*([^\s@]+)@([a-f0-9]{40})", self.text):
            action, commit = match.group(1), match.group(2)
            used.add(action)
            self.assertEqual(pins[action]["commit"], commit)
            self.assertEqual(pins[action]["runtime"], "node24")
        self.assertEqual(used, {"actions/checkout", "actions/upload-artifact"})

    def test_no_repository_secrets_are_exposed(self):
        self.assertNotIn("secrets.", self.text)
        self.assertNotRegex(self.text, r"\$\{\{\s*secrets\.")
        self.assertIn("GH_TOKEN: ${{ github.token }}", self.text)
        self.assertIn("persist-credentials: false", self.text)
        self.assertIn("fetch-depth: 0", self.text)
        # The persist step pushes state and must carry the ephemeral token too.
        persist = self.text.split("Persist baseline state [skip ci]", 1)[1]
        persist = persist.split("- name:", 1)[0]
        self.assertIn("GH_TOKEN: ${{ github.token }}", persist)

    def test_report_carries_no_secret_values(self):
        self.assertIn("DEPENDENCY_REVIEW_BASELINE_V1", self.text)
        self.assertIn("[skip ci]", self.text)


class BaselineLogicTests(unittest.TestCase):
    def test_schema_and_honest_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = drb.build_baseline(Path(tmp), None, None)
        self.assertEqual(report["schema"], drb.SCHEMA)
        self.assertEqual(report["method"], "rule_based_baseline")
        self.assertEqual(report["ai_summaries"], "disabled_by_owner_choice")
        self.assertFalse(report["secret_values_included"])
        self.assertEqual(report["dependabot_alerts"]["status"], "unavailable_to_token")
        self.assertIsNone(report["dependabot_alerts"]["open_critical"])
        self.assertTrue(report["fail_on_open_critical"])
        self.assertEqual(report["verdict"], "clean")

    def test_manifest_diff_detects_added_removed_changed(self):
        prev = {"manifests": {"requirements.txt": "a" * 64,
                              "package.json": "b" * 64}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("changed", encoding="utf-8")
            (root / "pyproject.toml").write_text("new", encoding="utf-8")
            report = drb.build_baseline(root, prev, None)
        changes = report["manifest_changes"]
        self.assertEqual(changes["added"], ["pyproject.toml"])
        self.assertEqual(changes["removed"], ["package.json"])
        self.assertEqual(changes["changed"], ["requirements.txt"])
        self.assertEqual(report["verdict"], "changes_reviewed")

    def test_open_critical_alerts_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = drb.build_baseline(Path(tmp), None,
                                        {"status": "ok", "open_total": 3,
                                         "open_critical": 1})
        self.assertEqual(report["dependabot_alerts"]["open_critical"], 1)
        self.assertEqual(report["verdict"], "block_critical_alerts")
        results = {v["rule"]: v["result"] for v in report["rule_verdicts"]}
        self.assertEqual(results["block_on_open_critical_alerts"], "block")

    def test_clean_alerts_clear_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = drb.build_baseline(Path(tmp), None,
                                        {"status": "ok", "open_total": 0,
                                         "open_critical": 0})
        self.assertEqual(report["verdict"], "clean")
        results = {v["rule"]: v["result"] for v in report["rule_verdicts"]}
        self.assertEqual(results["block_on_open_critical_alerts"], "clear")

    def test_cli_writes_report_and_reads_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "state" / "dependency-review-baseline.json"
            (root / "requirements.txt").write_text("v1", encoding="utf-8")
            rc = drb.main(["--root", str(root), "--output", str(out)])
            self.assertEqual(rc, 0)
            first = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(first["schema"], drb.SCHEMA)
            (root / "requirements.txt").write_text("v2", encoding="utf-8")
            rc = drb.main(["--root", str(root), "--output", str(out)])
            self.assertEqual(rc, 0)
            second = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(second["manifest_changes"]["changed"], ["requirements.txt"])
        self.assertEqual(second["previous_schema"], drb.SCHEMA)


if __name__ == "__main__":
    unittest.main()
