"""The 322-agent target hierarchy must stay wired, gated and deny-only.

Pins: the roster is exactly the architecture's 322 roles, every role is bound
to a live L3 orchestrator with bars/tiers/gates and explicit deny-only
authority limits, trading/IG locks hold, and --verify fails closed on drift.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import empire_322_roster as roster  # noqa: E402


class BuildTests(unittest.TestCase):
    def test_build_is_deterministic_and_counts_322(self):
        a = roster.build_roster()
        b = roster.build_roster()
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(len(a["roles"]), 322)
        self.assertEqual(a["hierarchy"]["level_4_specialists"]["target_roles_total"], 322)

    def test_breakdown_matches_the_architecture(self):
        arch = roster.load_json(roster.ARCH_PATH)
        expected = {lane: sum(spec["functional_pods"].values())
                    for lane, spec in arch["hierarchy"]["level_4_specialists_322_target"]
                    ["breakdown_by_lane"].items()}
        got = roster.build_roster()["hierarchy"]["level_4_specialists"]["by_lane"]
        self.assertEqual(got, expected)
        self.assertEqual(sum(got.values()), 322)

    def test_every_role_is_fully_wired(self):
        for role in roster.build_roster()["roles"]:
            with self.subTest(role=role["role_id"]):
                self.assertIn(role["orchestrator"], roster.ORCHESTRATOR_BINDINGS)
                self.assertEqual(role["activation_state"], "ACTIVE")
                self.assertEqual(role["authority_limits"], roster.DENY_ONLY_LIMITS)
                for gate in roster.UNIVERSAL_GATES:
                    self.assertIn(gate, role["gates"])
                self.assertTrue(role["bar"])
                self.assertTrue(role["receipt_source"])


class LockTests(unittest.TestCase):
    def test_trading_roles_carry_the_canon_l0_lock(self):
        for role in roster.build_roster()["roles"]:
            if role["lane"] == "trading_desk":
                with self.subTest(role=role["role_id"]):
                    self.assertIn("canon_l0_real_money_lock", role["gates"])
                    self.assertIn("paper_read_only_no_order_path", role["gates"])

    def test_instagram_roles_carry_zero_guessing_lock(self):
        for role in roster.build_roster()["roles"]:
            if role["lane"] == "instagram_reels":
                with self.subTest(role=role["role_id"]):
                    # The zero-guessing lock is permanent; execution flipped to
                    # live automation on owner unlock 2026-12-19 (name + concept
                    # + character locked; duty map in config/instagram-agent-duty-map.json).
                    self.assertIn("owner_locked_zero_guessing", role["gates"])
                    self.assertEqual(role["execution_backing"], "lane_automation")

    def test_roles_grant_no_affirmative_authority(self):
        deny = ('"publish": true', '"delete": true', '"real_money": true',
                '"self_approval": true', '"auto_merge": true')
        blob = json.dumps(roster.build_roster()).lower()
        for verb in deny:
            self.assertNotIn(verb, blob)


class OrchestratorTests(unittest.TestCase):
    def test_all_orchestrator_bindings_exist_on_disk(self):
        for name, spec in roster.ORCHESTRATOR_BINDINGS.items():
            for path in spec["implementations"]:
                with self.subTest(orchestrator=name, path=path):
                    self.assertTrue((ROOT / path).exists(), path)

    def test_every_lane_has_an_orchestrator_and_no_orphans(self):
        built = roster.build_roster()
        lanes = set(built["hierarchy"]["level_4_specialists"]["by_lane"])
        self.assertEqual(lanes, set(roster.LANE_SPECS))
        for lane, spec in roster.LANE_SPECS.items():
            self.assertIn(spec["orchestrator"], roster.ORCHESTRATOR_BINDINGS)

    def test_council_pillars_are_all_five(self):
        pillars = roster.ORCHESTRATOR_BINDINGS["sovereign_council"]["pillars"]
        self.assertEqual(sorted(pillars), sorted(
            ["Failure Investigator", "Principle Thinker", "Expansionist",
             "Outsider", "Executioner"]))


class VerifyTests(unittest.TestCase):
    def test_verify_passes_on_the_real_tree(self):
        report = roster.verify(write_report=False)
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["roles"], 322)

    def _materialize_root(self, root: Path) -> None:
        (root / "config").mkdir()
        (root / "docs").mkdir()
        for src in (roster.ARCH_PATH, roster.MAPPING_PATH, roster.AGENT_REGISTRY_PATH):
            shutil.copy(src, root / "config" / src.name)
        for spec in roster.ORCHESTRATOR_BINDINGS.items():
            for path in spec[1]["implementations"]:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()
        for pillar_paths in roster.ORCHESTRATOR_BINDINGS["sovereign_council"]["pillars"].values():
            for path in pillar_paths:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()

    def test_verify_fails_closed_on_role_tampering(self):
        with tempfile.TemporaryDirectory(prefix="roster-verify-") as tmp:
            root = Path(tmp)
            self._materialize_root(root)
            roster.write_roster(root)
            self.assertTrue(roster.verify(root, write_report=False)["ok"])
            doc = root / "config" / "empire-322-agent-roster.json"
            data = json.loads(doc.read_text())
            data["roles"][0]["authority_limits"] = ["publish_everything"]
            doc.write_text(json.dumps(data))
            report = roster.verify(root, write_report=False)
            self.assertFalse(report["ok"])
            self.assertTrue(any("authority limits drifted" in p for p in report["problems"]))

    def test_verify_fails_if_a_role_disappears(self):
        with tempfile.TemporaryDirectory(prefix="roster-drop-") as tmp:
            root = Path(tmp)
            self._materialize_root(root)
            roster.write_roster(root)
            doc = root / "config" / "empire-322-agent-roster.json"
            data = json.loads(doc.read_text())
            data["roles"] = data["roles"][:-1]
            doc.write_text(json.dumps(data))
            report = roster.verify(root, write_report=False)
            self.assertFalse(report["ok"])
            self.assertTrue(any("expected 322" in p for p in report["problems"]))


class DocTests(unittest.TestCase):
    def test_hierarchy_doc_is_the_single_place(self):
        doc = (ROOT / "docs" / "ONE-ROOF-HIERARCHY.md").read_text(encoding="utf-8")
        self.assertIn("roster presence alone is not operational execution", doc)
        for name in roster.ORCHESTRATOR_BINDINGS:
            self.assertIn(name, doc)
        self.assertIn("**322**", doc)
        self.assertIn("L1 -- Sovereign owner", doc)
        self.assertIn("L3 -- Orchestrators (all live, one place)", doc)
        self.assertIn("no_real_money_authority", doc)

    def test_roster_config_and_doc_agree(self):
        built = roster.build_roster()
        saved = json.loads((ROOT / "config" / "empire-322-agent-roster.json").read_text())
        self.assertEqual(json.dumps(built, sort_keys=True), json.dumps(saved, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
