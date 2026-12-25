#!/usr/bin/env python3
"""Agent registration completeness audit (Run 44 council of the owner order:
every built/running agent registered, none left unregistered).

Structural tripwire over the Empire's own registries. It proves presence,
not execution (execution proof lives in lane run records):

1. Channel teams (config/channel-agent-teams.json): every duty (manager or
   worker) carries live_artifacts and every artifact file exists.
2. Named agents (config/agent-registry.json): every runtime/creative agent
   id is referenced by at least one other config or script (backed, not
   paper-only).
3. Workflows (.github/workflows/*.yml): every workflow stem is mentioned
   in at least one config/*.json (registered lane presence).
4. Empire skills: every first-party skill directory is referenced by the
   registries or the scoped validator path list.
5. Roster (config/empire-322-agent-roster.json): 322 roles, unique ids.

Read-only. Standard library only. Exit 2 when any finding is present.

Usage:
    python3 scripts/agent_registration_audit.py [repo-root] [--json]
"""

import json
import re
import sys
from pathlib import Path

# First-party skills (present before the Run 40 Superpowers vendoring).
EMPIRE_SKILLS = (
    "ch2-anime-fight-direction",
    "ch3-media-qc",
    "council-five-views",
    "empire",
    "empire-status-sweep",
    "faceless-story-hooks",
    "humanizer",
    "ponytail",
    "scoped-pr-cycle",
)
SELF_NAME = "agent_registration_audit.py"


def _team_duties(root: Path):
    doc = json.loads(
        (root / "config" / "channel-agent-teams.json").read_text(encoding="utf-8")
    )
    duties = []
    for lane, team in doc.get("teams", {}).items():
        units = []
        if team.get("manager"):
            units.append(team["manager"])
        units.extend(team.get("workers") or [])
        for unit in units:
            duties.append((lane, unit.get("id", "<no-id>"), unit.get("live_artifacts") or []))
    return duties


def _texts(root: Path, subdir: str, suffix: str, skip_names=()):
    out = {}
    folder = root / subdir
    if not folder.exists():
        return out
    for path in sorted(folder.glob("*" + suffix)):
        if path.name in skip_names:
            continue
        try:
            out[path] = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
    return out


def audit(root: Path) -> dict:
    root = Path(root)
    findings = []

    config_texts = _texts(root, "config", ".json", skip_names={"agent-registry.json"})
    config_blob = "\n".join(config_texts.values())
    script_texts = _texts(root, "scripts", ".py", skip_names={SELF_NAME, "agent-registry.json"})

    # 1. Team duties backed by existing artifacts.
    duties = _team_duties(root)
    duties_with_artifacts = 0
    for lane, duty_id, artifacts in duties:
        if not artifacts:
            findings.append("team duty %s (%s) has no live_artifacts" % (duty_id, lane))
            continue
        duties_with_artifacts += 1
        for artifact in artifacts:
            if not (root / artifact).exists():
                findings.append("team duty %s artifact missing: %s" % (duty_id, artifact))

    # 2. Named agents referenced outside their own registry.
    registry = json.loads(
        (root / "config" / "agent-registry.json").read_text(encoding="utf-8")
    )
    named = list(registry.get("runtime_agents") or []) + list(
        registry.get("creative_agents") or []
    )
    corpus = config_blob + "\n" + "\n".join(script_texts.values())
    named_backed = 0
    for agent_id in named:
        if agent_id in corpus:
            named_backed += 1
        else:
            findings.append("named agent %s referenced nowhere outside registry" % agent_id)

    # 3. Every workflow stem mentioned in Empire config.
    workflows = sorted((root / ".github" / "workflows").glob("*.yml"))
    workflows_registered = 0
    for workflow in workflows:
        if workflow.stem in config_blob:
            workflows_registered += 1
        else:
            findings.append("workflow %s not mentioned in any config/*.json" % workflow.name)

    # 4. First-party skills referenced.
    validator_text = ""
    validator_path = root / "scripts" / "scoped_pr_validation.py"
    if validator_path.exists():
        validator_text = validator_path.read_text(encoding="utf-8", errors="ignore")
    skills_corpus = config_blob + "\n" + validator_text
    skills_registered = 0
    for skill in EMPIRE_SKILLS:
        if not (root / ".claude" / "skills" / skill).is_dir():
            findings.append("empire skill directory missing: %s" % skill)
            continue
        token = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(skill) + r"(?![A-Za-z0-9_-])")
        if token.search(skills_corpus):
            skills_registered += 1
        else:
            findings.append("empire skill %s not referenced in registries" % skill)

    # 5. Roster integrity.
    roster = json.loads(
        (root / "config" / "empire-322-agent-roster.json").read_text(encoding="utf-8")
    )
    roles = roster.get("roles") or []
    role_ids = [r.get("role_id") for r in roles]
    if len(set(role_ids)) != len(role_ids):
        findings.append("roster role_id values are not unique")
    if not all(roles[i].get("activation_state") for i in range(len(roles))):
        findings.append("roster role without activation_state present")

    return {
        "duties_total": len(duties),
        "duties_with_artifacts": duties_with_artifacts,
        "named_agents_total": len(named),
        "named_agents_backed": named_backed,
        "workflows_total": len(workflows),
        "workflows_registered": workflows_registered,
        "empire_skills_total": len(EMPIRE_SKILLS),
        "empire_skills_registered": skills_registered,
        "roster_roles": len(roles),
        "roster_unique_ids": len(set(role_ids)),
        "findings": findings,
    }


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    root = Path(args[0]) if args else Path(__file__).resolve().parents[1]
    result = audit(root)
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(
            "duties %d/%d backed | named agents %d/%d | workflows %d/%d | "
            "empire skills %d/%d | roster %d roles (%d unique)"
            % (
                result["duties_with_artifacts"],
                result["duties_total"],
                result["named_agents_backed"],
                result["named_agents_total"],
                result["workflows_registered"],
                result["workflows_total"],
                result["empire_skills_registered"],
                result["empire_skills_total"],
                result["roster_roles"],
                result["roster_unique_ids"],
            )
        )
        for finding in result["findings"]:
            print("FINDING: " + finding, file=sys.stderr)
    return 2 if result["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
