"""Channel agent manager (2026-12-19) - who manages whom, for every channel.

Owner ask: "sabhi channels ke multi agents - kaun manager, kaun kya - handle
karega." This module resolves the team map in config/channel-agent-teams.json
against the real repository: every live_artifact must exist on disk or the
agent reports PENDING. No agent is ever claimed live without working code.

It is a coordinator and reporter only - it publishes nothing and changes no
state. Authority limits (unlist-only never-delete, owner-only gates, real
money locked) come straight from the config and are echoed in every report.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TEAMS_PATH = ROOT / "config" / "channel-agent-teams.json"


class TeamConfigError(RuntimeError):
    pass


def load_teams(path: Path = TEAMS_PATH) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TeamConfigError("team config unavailable") from exc
    if doc.get("schema") != "CHANNEL_AGENT_TEAMS_V1":
        raise TeamConfigError("team schema mismatch")
    if not isinstance(doc.get("teams"), dict) or not doc["teams"]:
        raise TeamConfigError("no teams defined")
    return doc


def _resolve_agent(agent: dict[str, Any]) -> dict[str, Any]:
    artifacts = [str(a) for a in agent.get("live_artifacts") or []]
    missing = [a for a in artifacts if not (ROOT / a).exists()]
    return {
        "id": str(agent.get("id") or ""),
        "duty": str(agent.get("duty") or ""),
        "live_artifacts": artifacts,
        "missing_artifacts": missing,
        "status": "LIVE" if artifacts and not missing else "PENDING",
    }


def resolve_team(team: dict[str, Any]) -> dict[str, Any]:
    manager = _resolve_agent(team.get("manager") or {})
    manager["role"] = "manager"
    workers = []
    for w in team.get("workers") or []:
        resolved = _resolve_agent(w)
        resolved["role"] = "worker"
        workers.append(resolved)
    return {
        "channel_line": str(team.get("channel_line") or ""),
        "manager": manager,
        "workers": workers,
    }


def resolve_all(teams: dict[str, Any] | None = None) -> dict[str, Any]:
    doc = teams or load_teams()
    resolved = {name: resolve_team(t) for name, t in doc["teams"].items()}
    total = sum(1 + len(t["workers"]) for t in resolved.values())
    live = sum(
        1
        for t in resolved.values()
        for a in [t["manager"], *t["workers"]]
        if a["status"] == "LIVE"
    )
    return {
        "schema": "CHANNEL_AGENT_STATUS_V1",
        "teams": resolved,
        "agent_counts": {"total": total, "live": live, "pending": total - live},
        "global_authority_limits": doc.get("global_authority_limits") or {},
        "identity_rule": doc.get("identity_rule", ""),
    }


def format_brief(status: dict[str, Any]) -> str:
    """One short line per team: who manages, who works, honest status."""
    lines = []
    for name, team in status["teams"].items():
        m = team["manager"]
        workers = ", ".join(f"{w['id']}[{w['status'][0]}]" for w in team["workers"])
        lines.append(f"{name}: MANAGER {m['id']}[{m['status'][0]}] | {workers}")
    counts = status["agent_counts"]
    lines.append(f"TOTAL: {counts['total']} agents | LIVE {counts['live']} | PENDING {counts['pending']}")
    return "\n".join(lines)


def main() -> int:
    status = resolve_all()
    print(format_brief(status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
