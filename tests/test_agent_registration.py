"""No agent may run unregistered.

Owner's rule (2026-12-25): every agent that exists or runs must be registered in
the Empire with evidence, and no agent may exist outside the registry.

What was measured before this run: `config/channel-agent-teams.json` declared 46
agents across six channel lines. All 46 had live artifacts on disk and all 46
already acted as gate makers/checkers in `empire-gate-sweep.yml` (`maker=`,
`checker=` in every sweep line) — and **none** of the 46 was in
`config/agent-registry.json` or `config/agent-authority-matrix.json`. The registry
only knew 12 runtime + 22 creative agents, so 58% of the agents that touch channel
work were invisible to every registry gate.

The guards below keep it that way in both directions: a new team agent without a
registration fails, and a registration without a live agent fails too.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import agent_authority_gate, agent_registration_gate  # noqa: E402

TEAMS = ROOT / "config/channel-agent-teams.json"
REGISTRY = ROOT / "config/agent-registry.json"
MATRIX = ROOT / "config/agent-authority-matrix.json"


@pytest.fixture(scope="module")
def teams_doc():
    return json.loads(TEAMS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def registry_doc():
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


class TestEveryTeamAgentIsRegistered:
    def test_the_gate_passes_on_the_real_tree(self):
        report = agent_registration_gate.evaluate(ROOT)
        assert report["ok"] is True, report["failures"][:5]
        assert report["state"] == "ALL_AGENTS_REGISTERED"

    def test_every_declared_agent_has_a_registration_row(self, teams_doc, registry_doc):
        declared = agent_registration_gate.discovered_agents(teams_doc)
        registered = registry_doc["channel_agents"]
        assert len(declared) >= 46
        assert set(declared) == set(registered), sorted(set(declared) - set(registered))[:5]

    def test_registration_matches_the_team_file(self, teams_doc, registry_doc):
        declared = agent_registration_gate.discovered_agents(teams_doc)
        for agent_id, agent in declared.items():
            row = registry_doc["channel_agents"][agent_id]
            assert row["channel"] == agent["channel"]
            assert row["kind"] == agent["kind"]
            assert row["duty"].strip()
            assert row["live_artifacts"] == agent["live_artifacts"]

    def test_every_live_artifact_really_exists(self, registry_doc):
        for agent_id, row in registry_doc["channel_agents"].items():
            for artifact in row["live_artifacts"]:
                assert (ROOT / artifact).exists(), f"{agent_id} claims a missing artifact {artifact}"

    def test_the_summary_counts_are_not_rounded_up(self, registry_doc):
        summary = registry_doc["registration_summary"]
        registry = registry_doc
        assert summary["channel_agents"] == len(registry["channel_agents"])
        assert summary["total_registered"] == (
            len(registry["runtime_agents"]) + len(registry["creative_agents"]) + len(registry["channel_agents"])
        )
        assert summary["unregistered_discovered"] == 0


class TestRegistrationIsBounded:
    def test_every_channel_agent_is_bounded_by_the_matrix(self, registry_doc):
        matrix = json.loads(MATRIX.read_text(encoding="utf-8"))
        bounded = {row["agent"]: row for row in matrix["agents"]}
        for agent_id in registry_doc["channel_agents"]:
            assert agent_id in bounded, f"{agent_id} has no authority-matrix row"
            for right in ("publish", "spend", "trade", "secrets"):
                assert bounded[agent_id][right] is False, f"{agent_id} holds {right}"

    def test_the_authority_gate_counts_all_eighty_agents(self):
        report = agent_authority_gate.evaluate(ROOT)
        assert report["ok"] is True, report["failures"][:5]
        assert report["agents_checked"] >= 80


class TestTheGateRefusesWhatItShould:
    def _copy_tree(self, tmp_path: Path) -> Path:
        root = tmp_path / "empire"
        (root / "config").mkdir(parents=True)
        for name in ("channel-agent-teams.json", "agent-registry.json", "agent-authority-matrix.json"):
            shutil.copy(ROOT / "config" / name, root / "config" / name)
        # keep every live artifact path resolvable inside the temp root
        teams = json.loads((root / "config/channel-agent-teams.json").read_text())
        for team in teams["teams"].values():
            rows = [team["manager"]] + list(team.get("workers") or [])
            for row in rows:
                row["live_artifacts"] = []
        (root / "config/channel-agent-teams.json").write_text(json.dumps(teams))
        registry = json.loads((root / "config/agent-registry.json").read_text())
        for row in registry["channel_agents"].values():
            row["live_artifacts"] = []
        (root / "config/agent-registry.json").write_text(json.dumps(registry))
        return root

    def test_an_unregistered_agent_fails_the_gate(self, tmp_path):
        root = self._copy_tree(tmp_path)
        registry = json.loads((root / "config/agent-registry.json").read_text())
        registry["channel_agents"].pop("ch2_review_board")
        (root / "config/agent-registry.json").write_text(json.dumps(registry))
        report = agent_registration_gate.evaluate(root)
        assert report["ok"] is False
        assert any("unregistered" in failure for failure in report["failures"])

    def test_an_orphan_registration_fails_the_gate(self, tmp_path):
        root = self._copy_tree(tmp_path)
        registry = json.loads((root / "config/agent-registry.json").read_text())
        registry["channel_agents"]["ghost_agent"] = {
            "channel": "CH1_UNFORTUNATELY_HUMAN", "kind": "worker", "duty": "x",
            "live_artifacts": [], "tier": "maker",
        }
        (root / "config/agent-registry.json").write_text(json.dumps(registry))
        report = agent_registration_gate.evaluate(root)
        assert report["ok"] is False
        assert any("no longer exists" in failure for failure in report["failures"])

    def test_a_missing_artifact_fails_the_gate(self, tmp_path):
        root = self._copy_tree(tmp_path)
        teams = json.loads((root / "config/channel-agent-teams.json").read_text())
        teams["teams"]["FACEBOOK"]["manager"]["live_artifacts"] = ["scripts/does-not-exist.py"]
        (root / "config/channel-agent-teams.json").write_text(json.dumps(teams))
        registry = json.loads((root / "config/agent-registry.json").read_text())
        registry["channel_agents"]["fb_content_director"]["live_artifacts"] = ["scripts/does-not-exist.py"]
        (root / "config/agent-registry.json").write_text(json.dumps(registry))
        report = agent_registration_gate.evaluate(root)
        assert report["ok"] is False
        assert any("missing on disk" in failure for failure in report["failures"])
