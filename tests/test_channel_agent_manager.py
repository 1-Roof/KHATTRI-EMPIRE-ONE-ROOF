"""Tests for the channel agent manager (2026-12-19)."""
from __future__ import annotations

import json
import unittest

from scripts import channel_agent_manager as m

ALL_CHANNELS = ("CH1_UNFORTUNATELY_HUMAN", "CH2_TOONBAAZI",
                "CH3_STARLIT_BEYOND_ORBIT", "INSTAGRAM", "FACEBOOK",
                "SHARED_ONE_ROOF")


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.doc = m.load_teams()
        self.status = m.resolve_all(self.doc)

    def test_every_channel_team_exists(self):
        for ch in ALL_CHANNELS:
            self.assertIn(ch, self.doc["teams"])

    def test_exactly_one_manager_per_team(self):
        for name, team in self.doc["teams"].items():
            self.assertIn("manager", team, name)
            self.assertNotIn("manager", [w.get("role") for w in team.get("workers", [])])

    def test_every_agent_has_duty_and_id(self):
        for name, team in self.doc["teams"].items():
            self.assertTrue(team["manager"].get("duty"), name)
            for w in team["workers"]:
                self.assertTrue(w.get("id"), name)
                self.assertTrue(w.get("duty"), w.get("id"))

    def test_manager_report_names_who_does_what(self):
        brief = m.format_brief(self.status)
        for ch in ALL_CHANNELS:
            self.assertIn(ch, brief)
        self.assertIn("MANAGER", brief)
        self.assertIn("TOTAL:", brief)


class HonestyTests(unittest.TestCase):
    def setUp(self):
        self.doc = m.load_teams()
        self.status = m.resolve_all(self.doc)

    def test_every_live_artifact_exists_on_disk(self):
        # The core honesty pin: an artifact listed as live must be real code.
        for name, team in self.doc["teams"].items():
            for agent in [team["manager"], *team["workers"]]:
                for art in agent.get("live_artifacts") or []:
                    self.assertTrue((m.ROOT / art).exists(), f"{agent['id']}: {art}")

    def test_agents_with_no_artifacts_are_pending(self):
        # Simulate a missing artifact -> PENDING, never fake-live.
        fake = {"id": "ghost", "duty": "x", "live_artifacts": ["scripts/no_such_file.py"]}
        resolved = m._resolve_agent(fake)
        self.assertEqual(resolved["status"], "PENDING")
        self.assertEqual(resolved["missing_artifacts"], ["scripts/no_such_file.py"])

    def test_reviewer_authority_is_unlist_only_never_delete(self):
        limits = self.doc["global_authority_limits"]
        self.assertTrue(limits["unlist_only_never_delete"])
        self.assertIn("real_money_go", limits["owner_only_gates"])

    def test_no_personal_names_anywhere(self):
        blob = json.dumps(self.doc).encode("utf-8")
        needle = b"Prav" + b"een"
        self.assertNotIn(needle, blob)

    def test_all_resolved_artifacts_live_in_this_repo(self):
        # Every listed artifact must resolve to scripts/ or workflows/.
        for name, team in self.doc["teams"].items():
            for agent in [team["manager"], *team["workers"]]:
                for art in agent.get("live_artifacts") or []:
                    self.assertTrue(
                        art.startswith("scripts/") or art.startswith(".github/workflows/"),
                        f"{agent['id']}: {art}")


if __name__ == "__main__":
    unittest.main()
