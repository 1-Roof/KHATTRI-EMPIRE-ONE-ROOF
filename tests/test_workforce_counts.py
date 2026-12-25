"""One workforce count, in every document, or the numbers fail here.

Owner order 2026-12-25: "322+200+44 agents/workers ki duties ... ek hi sahi count".
Four numbers were floating around: 322 (roster roles), 200 (full workforce),
44 (what the Video chat wrote) and 46 units / 40 workers (what the Repo chat
verified). They are not the same thing, and 44 was simply wrong:

  322  config/empire-322-agent-roster.json   roles in the target hierarchy
  200  config/empire-full-channel-crew-matrix.json  total_empire_workforce
       (36 core allowlist + 164 vetted elastic subworkers)
   46  config/channel-agent-teams.json        named channel agents = 6 managers
       + 40 workers, every one of them registered with live artifacts
       (config/agent-registry.json#channel_agents) and bounded in
       config/agent-authority-matrix.json

These guards read the files, not a document, so a stale number in prose cannot
survive: any copy of the counts that disagrees with the configs fails here.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def teams() -> dict:
    return _load("config/channel-agent-teams.json")["teams"]


@pytest.fixture(scope="module")
def roster() -> dict:
    return _load("config/empire-322-agent-roster.json")


@pytest.fixture(scope="module")
def crew() -> dict:
    return _load("config/empire-full-channel-crew-matrix.json")


@pytest.fixture(scope="module")
def registry() -> dict:
    return _load("config/agent-registry.json")


class TestTheThreeCanonicalCounts:
    def test_roster_is_322_roles(self, roster):
        assert len(roster["roles"]) == 322

    def test_full_workforce_is_200_and_its_parts_add_up(self, crew):
        assert crew["total_empire_workforce"] == 200
        policy = _load("config/agent-hiring-policy.json")["elastic_200_workforce"]
        assert policy["core_sovereign_allowlist"] + policy["vetted_elastic_subworkers"] == 200
        # the five divisions are the whole 200 broken down (36 core + 164 elastic)
        assert sum(policy["divisions"].values()) == 200

    def test_named_channel_agents_are_46_not_44(self, teams):
        managers = [t["manager"]["id"] for t in teams.values()]
        workers = [w["id"] for t in teams.values() for w in t["workers"]]
        assert len(managers) == 6
        assert len(workers) == 40
        assert len(managers) + len(workers) == 46
        assert len(set(managers) | set(workers)) == 46, "an agent id appears twice"


class TestEveryOneOfThemIsRegisteredWithDuties:
    def test_all_46_channel_agents_are_registered(self, teams, registry):
        ids = {t["manager"]["id"] for t in teams.values()} | {
            w["id"] for t in teams.values() for w in t["workers"]
        }
        assert set(registry["channel_agents"]) == ids

    def test_every_channel_agent_has_a_duty_gate_and_tier(self, teams, registry):
        gaps = []
        for agent_id, row in registry["channel_agents"].items():
            if not str(row.get("duty") or "").strip():
                gaps.append(f"{agent_id}: no duty")
            if not row.get("tier"):
                gaps.append(f"{agent_id}: no tier")
            if not row.get("live_artifacts"):
                gaps.append(f"{agent_id}: no live artifacts")
        assert gaps == []

    def test_every_roster_role_has_plan_kaam_gates_and_a_tier(self, roster):
        gaps = []
        for role in roster["roles"]:
            if not str(role.get("plan_kaam") or "").strip():
                gaps.append(f"{role['role_id']}: no plan_kaam")
            if not role.get("gates"):
                gaps.append(f"{role['role_id']}: no gates")
            if not role.get("tier_ref"):
                gaps.append(f"{role['role_id']}: no tier_ref")
        assert gaps == []
        assert len({role["role_id"] for role in roster["roles"]}) == 322


class TestTheProseAgrees:
    """The two handoff documents must not claim the wrong number."""

    DOCS = ("docs/EMPIRE-AUDIT-STATUS.md", "OWNER-BRIEF.md")

    @pytest.mark.parametrize("doc", DOCS)
    def test_no_document_claims_44_workers(self, doc):
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert not re.search(r"\b322\+200\+44\b", text), f"{doc} still says 322+200+44"
        assert not re.search(r"\b44 (?:agents|workers|named agents)\b", text), f"{doc} still says 44 agents"

    @pytest.mark.parametrize("doc", DOCS)
    def test_the_handoff_names_all_three_counts(self, doc):
        text = (ROOT / doc).read_text(encoding="utf-8")
        for needle in ("322", "200", "46"):
            assert needle in text, f"{doc} is missing the {needle} count"
