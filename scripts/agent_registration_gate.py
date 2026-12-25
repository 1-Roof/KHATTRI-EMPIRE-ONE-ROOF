#!/usr/bin/env python3
"""No agent may run unregistered.

The owner's rule, 2026-12-25: "Jo agents bane/running hain unko Empire mein
registered karo saboot ke saath, koi agent bina registration na rahe."

What was true before this gate existed: `config/channel-agent-teams.json` declared
46 agents (6 channel lines x one manager plus workers). Every one of them had live
artifacts on disk and was already acting as a gate maker or checker in the
six-hourly `empire_gate_sweep.yml` — and not one of the 46 appeared in
`config/agent-registry.json` or in `config/agent-authority-matrix.json`. The
registry only knew the 12 runtime and 22 creative agents, so 58% of the agents
that actually touch channel work were invisible to every registry gate.

This gate reads the agents that exist (the team file), then requires for each one:

* a registry entry under ``channel_agents`` with the same channel line and kind,
* a non-empty duty and at least one live artifact that really exists,
* a bounding row in ``config/agent-authority-matrix.json`` that denies publish,
  spend, trade and secrets.

It also fails on drift in the other direction: a registered channel agent that no
longer exists in the team file is an orphan and must be removed, not left to
inflate the roster. Registration is not an execution claim: the dispatch and sweep
receipts keep reporting
``execution_scope=LOCAL_CONTROL_CHECKS_NOT_INDEPENDENT_AGENT_EXECUTION``.

    python3 scripts/agent_registration_gate.py [--json PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "AGENT_REGISTRATION_GATE_V1"
TEAMS_REL = "config/channel-agent-teams.json"
REGISTRY_REL = "config/agent-registry.json"
MATRIX_REL = "config/agent-authority-matrix.json"
FORBIDDEN = ("publish", "spend", "trade", "secrets")
TIERS = {"lead", "guard", "operator", "maker", "analyst"}


def _load(path: Path) -> dict[str, Any]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path} is not a JSON object")
    return doc


def discovered_agents(teams_doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every agent the team file declares, with its channel line and kind."""
    teams = teams_doc.get("teams")
    if not isinstance(teams, dict) or not teams:
        raise ValueError("channel-agent-teams.json has no teams")
    found: dict[str, dict[str, Any]] = {}
    for channel, team in teams.items():
        if not isinstance(team, dict):
            raise ValueError(f"team {channel} is not an object")
        rows = [("manager", team.get("manager"))] + [("worker", w) for w in (team.get("workers") or [])]
        for kind, row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"team {channel} has a malformed {kind}")
            agent_id = row.get("id")
            if not isinstance(agent_id, str) or not agent_id.strip():
                raise ValueError(f"team {channel} has a {kind} without an id")
            if agent_id in found:
                raise ValueError(f"agent {agent_id} is declared twice")
            found[agent_id] = {
                "channel": channel,
                "kind": kind,
                "duty": str(row.get("duty") or "").strip(),
                "live_artifacts": [str(a) for a in (row.get("live_artifacts") or [])],
            }
    return found


def evaluate(root: Path = ROOT) -> dict[str, Any]:
    failures: list[str] = []
    try:
        teams_doc = _load(root / TEAMS_REL)
        registry = _load(root / REGISTRY_REL)
        matrix = _load(root / MATRIX_REL)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"schema": SCHEMA, "ok": False, "state": "UNREADABLE_INPUTS",
                "failures": [f"{type(exc).__name__}: {exc}"], "counts": {}}

    try:
        discovered = discovered_agents(teams_doc)
    except ValueError as exc:
        return {"schema": SCHEMA, "ok": False, "state": "MALFORMED_TEAM_FILE",
                "failures": [str(exc)], "counts": {}}

    registered = registry.get("channel_agents")
    if not isinstance(registered, dict):
        return {"schema": SCHEMA, "ok": False, "state": "NO_CHANNEL_AGENT_REGISTRY",
                "failures": ["config/agent-registry.json has no channel_agents section"],
                "counts": {"discovered": len(discovered), "registered": 0}}

    bounded = {
        row.get("agent"): row
        for row in (matrix.get("agents") or [])
        if isinstance(row, dict) and isinstance(row.get("agent"), str)
    }
    verified: list[str] = []
    for agent_id, agent in sorted(discovered.items()):
        row = registered.get(agent_id)
        if not isinstance(row, dict):
            failures.append(f"agent runs unregistered: {agent_id} ({agent['channel']}/{agent['kind']})")
            continue
        if row.get("channel") != agent["channel"]:
            failures.append(f"{agent_id}: registry channel {row.get('channel')!r} != team channel {agent['channel']!r}")
        if row.get("kind") != agent["kind"]:
            failures.append(f"{agent_id}: registry kind {row.get('kind')!r} != team kind {agent['kind']!r}")
        if not str(row.get("duty") or "").strip():
            failures.append(f"{agent_id}: registered without a duty")
        artifacts = row.get("live_artifacts")
        if not isinstance(artifacts, list) or not artifacts:
            failures.append(f"{agent_id}: registered without live artifacts")
            artifacts = []
        if set(artifacts) != set(agent["live_artifacts"]):
            failures.append(f"{agent_id}: registry artifacts do not match the team file")
        for artifact in artifacts:
            if not isinstance(artifact, str) or not artifact.strip():
                failures.append(f"{agent_id}: empty artifact path")
                continue
            if Path(artifact).is_absolute() or ".." in Path(artifact).parts:
                failures.append(f"{agent_id}: artifact path must stay inside the repository: {artifact}")
                continue
            if not (root / artifact).exists():
                failures.append(f"{agent_id}: live artifact is missing on disk: {artifact}")
        tier = row.get("tier")
        if tier not in TIERS:
            failures.append(f"{agent_id}: unknown tier {tier!r}")
        bound = bounded.get(agent_id)
        if not isinstance(bound, dict):
            failures.append(f"{agent_id}: no row in the authority matrix")
        else:
            for right in FORBIDDEN:
                if bound.get(right) is not False:
                    failures.append(f"{agent_id}: authority matrix grants forbidden right {right}")
            if not isinstance(bound.get("max_concurrent_tasks"), int) or not isinstance(
                bound.get("max_files_written_per_run"), int
            ):
                failures.append(f"{agent_id}: authority matrix has no limits")
        verified.append(agent_id)

    orphans = sorted(set(registered) - set(discovered))
    for agent_id in orphans:
        failures.append(f"registered channel agent no longer exists in the team file: {agent_id}")

    registered_ids = [agent for agent in discovered if agent in registered]
    counts = {
        "discovered": len(discovered),
        "registered": len(registered_ids),
        "verified": len(verified),
        "orphans": len(orphans),
        "unregistered": len(discovered) - len(registered_ids),
        "bounded": len([agent for agent in discovered if agent in bounded]),
        "registry_total": len(registered),
    }
    ok = not failures
    return {
        "schema": SCHEMA,
        "ok": ok,
        "state": "ALL_AGENTS_REGISTERED" if ok else "UNREGISTERED_AGENTS_PRESENT",
        "counts": counts,
        "failures": failures,
        "execution_scope": "REGISTRATION_AND_BOUNDS_ONLY_NOT_INDEPENDENT_AGENT_EXECUTION",
        "truth": ("Every agent that the team file declares is registered with its channel line, duty and live artifacts and is "
                  "bounded by the authority matrix. This proves registration, not autonomous execution."),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail if any channel-team agent runs unregistered.")
    parser.add_argument("--json", default=None, help="write the report here as well")
    args = parser.parse_args(argv)
    report = evaluate(ROOT)
    text = json.dumps(report, indent=2)
    print(text)
    if args.json:
        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
