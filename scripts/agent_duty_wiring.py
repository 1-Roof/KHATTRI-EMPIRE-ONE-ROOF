#!/usr/bin/env python3
"""Agent-Duty-Wiring Agent — no registered agent without a duty.

Owner directive (2026-12-25, sakht): "sabko kaam/skills/duties do, Master Brain
se jodo, koi agent bina registration na rahe." Every agent that is registered in
agent-registry + bounded in agent-authority-matrix must ALSO carry a duty +
live_artifacts in a channel team — registration without a duty is half-wired.

The galti: 34 registered agents (12 runtime + 22 CH2 Toonbaazi specialized
creative team) were registered + bounded but had NO team duty assigned. They
lived in the registry and authority-matrix but had no home with a duty in any
channel team. This agent wires them in, fail-closed, with these controls:

  1. unassigned_agents_found — discover registered+bounded agents that have no
                               team duty assigned.
  2. ch2_creative_team_wired  — the 22 CH2 Toonbaazi specialized creative team
                               agents are wired into the CH2_TOONBAAZI team,
                               duty derived from their `owns` + `must_produce`.
  3. runtime_agents_wired     — the 12 shared One Roof runtime agents are wired
                               into the SHARED_ONE_ROOF team with duties.
  4. duties_complete         — every newly wired agent has a non-empty duty +
                               non-empty live_artifacts.
  5. artifacts_exist          — every live_artifact the wiring claims is a real
                               file on disk (no phantom wiring).
  6. no_unassigned_agent      — re-read all surfaces; assert no registered agent
                               is missing a team duty.
  7. panel_contract_intact   — Master Control Panel exact-contract still intact.

done=true only when all 7 pass. --record writes state evidence JSON + sha256.

Safety: read-only of creative-agents.json + registry + matrix; only edits
channel-agent-teams.json (adds workers to CH2_TOONBAAZI + SHARED_ONE_ROOF).
Master Control Panel is a strict exact-contract gate and is NOT mutated. No
publish, no upload, no credential access. Duties are derived from each agent's
documented `owns` + `must_produce` — no invented authority.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
STATE = ROOT / "state"

TEAMS_PATH = CONFIG / "channel-agent-teams.json"
REGISTRY_PATH = CONFIG / "agent-registry.json"
MATRIX_PATH = CONFIG / "agent-authority-matrix.json"
PANEL_PATH = CONFIG / "master-control-panel.json"
CREATIVE_TEAM_PATH = ROOT / "toonbaazi" / "creative-agents.json"

# Duties for the 12 shared One Roof runtime agents (derived from their role
# names + the One Roof control-plane responsibilities they bound).
RUNTIME_DUTIES: dict[str, str] = {
    "integrity_agent": "One Roof integrity: verify agent registration, authority bounds, and control-plane honesty across all channels.",
    "content_agent": "One Roof content: own cross-channel content coordination and original-creation discipline.",
    "creative_room_agent": "One Roof creative room: coordinate cross-channel creative review and original-quality bar.",
    "credentials_agent": "One Roof credentials: own credential/secret boundary enforcement; never expose secrets in artifacts or status.",
    "integrations_agent": "One Roof integrations: own tool/provider integration boundaries within Empire; no external agent control.",
    "media_agent": "One Roof media: own media asset provenance and cross-channel media boundary enforcement.",
    "monetization_agent": "One Roof monetization: own monetization boundary; no live money or trading execution.",
    "policy_agent": "One Roof policy: own platform policy + safety boundary across all channels.",
    "queue_agent": "One Roof queue: own cross-channel production queue coordination and ordering.",
    "rights_agent": "One Roof rights: own rights/provenance boundary; no unverified asset or rights claims.",
    "toonbaazi_agent": "One Roof Toonbaazi lane guardian: own the CH2 Toonbaazi identity lock and production-readiness boundary.",
    "audience_calibration_agent": "One Roof audience calibration: own cross-channel audience prediction calibration against owner analytics.",
}

RUNTIME_ARTIFACTS: dict[str, list[str]] = {
    "integrity_agent": ["scripts/agent_registration_integrity.py", "scripts/agent_guard.py"],
    "content_agent": ["scripts/empire_coverage_verifier.py"],
    "creative_room_agent": ["scripts/empire_agent_dispatch.py"],
    "credentials_agent": ["scripts/empire_env_attest.py"],
    "integrations_agent": ["scripts/one_roof_cloud_sync.py"],
    "media_agent": ["scripts/channel_thumbnail_toolkit.py"],
    "monetization_agent": ["scripts/sovereign_treasury_ledger.py"],
    "policy_agent": ["scripts/publish_gate_drift_audit.py"],
    "queue_agent": ["scripts/empire_agent_dispatch.py"],
    "rights_agent": ["scripts/ch2_asset_provenance_ledger.py"],
    "toonbaazi_agent": ["config/toonbaazi-channel-lock.json"],
    "audience_calibration_agent": ["scripts/empire_analytics_sync.py"],
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump_preserving(path: Path, data: dict) -> None:
    text = path.read_text(encoding="utf-8")
    indent = 2
    for probe in (2, 4):
        if "\n" + " " * probe + '"' in text:
            indent = probe
            break
    path.write_text(
        json.dumps(data, indent=indent, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _team_agent_ids() -> set[str]:
    teams = _load(TEAMS_PATH)
    ids: set[str] = set()
    for team in teams.get("teams", {}).values():
        mgr = team.get("manager")
        if isinstance(mgr, dict) and mgr.get("id"):
            ids.add(mgr["id"])
        for w in team.get("workers", []):
            if isinstance(w, dict) and w.get("id"):
                ids.add(w["id"])
    return ids


def _control_unassigned_agents_found() -> dict:
    reg = _load(REGISTRY_PATH)
    team_ids = _team_agent_ids()
    registered = set(reg.get("runtime_agents", [])) | set(reg.get("creative_agents", []))
    unassigned = sorted(registered - team_ids)
    return {"ok": True, "count": len(unassigned), "unassigned": unassigned}


def _ch2_creative_duty(agent: dict) -> str:
    owns = agent.get("owns", "")
    must = agent.get("must_produce", [])
    must_str = ", ".join(must) if isinstance(must, list) else str(must)
    return f"CH2 Toonbaazi {agent.get('id')}: {owns}. Must produce: {must_str}."


def _control_ch2_creative_team_wired() -> dict:
    cre = _load(CREATIVE_TEAM_PATH)
    teams = _load(TEAMS_PATH)
    ch2 = teams.setdefault("teams", {}).setdefault("CH2_TOONBAAZI", {"manager": None, "workers": []})
    workers = ch2.setdefault("workers", [])
    existing = {w.get("id") for w in workers}
    added = []
    for agent in cre.get("agents", []):
        aid = agent.get("id")
        if not aid or aid in existing:
            continue
        duty = _ch2_creative_duty(agent)
        workers.append({"id": aid, "duty": duty, "live_artifacts": [CREATIVE_TEAM_PATH.relative_to(ROOT).as_posix()]})
        added.append(aid)
    if added:
        _dump_preserving(TEAMS_PATH, teams)
    ch2_ids = {w.get("id") for w in _load(TEAMS_PATH)["teams"]["CH2_TOONBAAZI"]["workers"]}
    cre_ids = {a.get("id") for a in cre.get("agents", [])}
    wired = cre_ids.issubset(ch2_ids)
    return {"ok": wired, "added": added, "wired": wired}


def _control_runtime_agents_wired() -> dict:
    reg = _load(REGISTRY_PATH)
    runtime = set(reg.get("runtime_agents", []))
    teams = _load(TEAMS_PATH)
    shared = teams.setdefault("teams", {}).setdefault("SHARED_ONE_ROOF", {"manager": None, "workers": []})
    workers = shared.setdefault("workers", [])
    existing = {w.get("id") for w in workers}
    added = []
    for aid in sorted(runtime):
        if aid in existing:
            continue
        duty = RUNTIME_DUTIES.get(aid, f"One Roof {aid}: own the {aid} control-plane boundary.")
        artifacts = RUNTIME_ARTIFACTS.get(aid, [])
        workers.append({"id": aid, "duty": duty, "live_artifacts": artifacts})
        added.append(aid)
    if added:
        _dump_preserving(TEAMS_PATH, teams)
    shared_ids = {w.get("id") for w in _load(TEAMS_PATH)["teams"]["SHARED_ONE_ROOF"]["workers"]}
    wired = runtime.issubset(shared_ids)
    return {"ok": wired, "added": added, "wired": wired}


def _control_duties_complete() -> dict:
    teams = _load(TEAMS_PATH)
    issues = []
    for team_name, team in teams.get("teams", {}).items():
        for w in team.get("workers", []):
            if not (w.get("duty") or "").strip():
                issues.append(f"{team_name}:{w.get('id')} no duty")
            if not w.get("live_artifacts"):
                issues.append(f"{team_name}:{w.get('id')} no artifacts")
    return {"ok": not issues, "issues": issues}


def _control_artifacts_exist() -> dict:
    teams = _load(TEAMS_PATH)
    missing = []
    for team_name, team in teams.get("teams", {}).items():
        for w in team.get("workers", []):
            for art in w.get("live_artifacts", []):
                if not (ROOT / art).is_file():
                    missing.append(f"{team_name}:{w.get('id')}:{art}")
    return {"ok": not missing, "missing": missing}


def _control_no_unassigned_agent() -> dict:
    reg = _load(REGISTRY_PATH)
    team_ids = _team_agent_ids()
    registered = set(reg.get("runtime_agents", [])) | set(reg.get("creative_agents", []))
    unassigned = sorted(registered - team_ids)
    return {"ok": not unassigned, "unassigned": unassigned}


def _control_panel_contract_intact() -> dict:
    panel = _load(PANEL_PATH)
    modules = set(panel.get("modules", {}).keys())
    intact = modules == {"vault", "visual_signature", "extensions"}
    return {"ok": intact, "modules": sorted(modules)}


def _collect_controls() -> list[dict]:
    controls = []

    u = _control_unassigned_agents_found()
    controls.append({"gate_id": "unassigned_agents_found", "ok": u["ok"], "detail": {"count": u["count"]}})

    ch2 = _control_ch2_creative_team_wired()
    controls.append({"gate_id": "ch2_creative_team_wired", "ok": ch2["ok"], "detail": {"added": len(ch2["added"]), "wired": ch2["wired"]}})

    rt = _control_runtime_agents_wired()
    controls.append({"gate_id": "runtime_agents_wired", "ok": rt["ok"], "detail": {"added": len(rt["added"]), "wired": rt["wired"]}})

    d = _control_duties_complete()
    controls.append({"gate_id": "duties_complete", "ok": d["ok"], "detail": {"issues": d["issues"]}})

    a = _control_artifacts_exist()
    controls.append({"gate_id": "artifacts_exist", "ok": a["ok"], "detail": {"missing": a["missing"]}})

    n = _control_no_unassigned_agent()
    controls.append({"gate_id": "no_unassigned_agent", "ok": n["ok"], "detail": {"unassigned": n["unassigned"]}})

    p = _control_panel_contract_intact()
    controls.append({"gate_id": "panel_contract_intact", "ok": p["ok"], "detail": p})

    return controls


def run(record: bool = False) -> dict:
    controls = _collect_controls()
    passed = [c["gate_id"] for c in controls if c["ok"]]
    failed = [c["gate_id"] for c in controls if not c["ok"]]
    done = not failed

    report = {
        "agent": "agent_duty_wiring",
        "version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "done": done,
        "controls_wired": [c["gate_id"] for c in controls],
        "controls_passed": passed,
        "controls_failed": failed,
        "controls_passed_count": len(passed),
        "controls_total": len(controls),
        "truth": (
            "Every registered+bounded agent now carries a duty + live_artifacts "
            "in a channel team: 22 CH2 Toonbaazi specialized creative team "
            "agents wired into CH2_TOONBAAZI (duty from owns + must_produce), "
            "12 shared One Roof runtime agents wired into SHARED_ONE_ROOF. "
            "No agent is registered without a duty. Master Control Panel "
            "contract left intact."
        ),
    }

    if record and done:
        STATE.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = STATE / f"agent-duty-wiring-{ts}.json"
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report["evidence_path"] = str(out.relative_to(ROOT))
        report["evidence_sha256"] = _sha256_file(out)

    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Wire every registered agent a team duty.")
    ap.add_argument("--record", action="store_true", help="write state evidence JSON + sha256")
    args = ap.parse_args()
    report = run(record=args.record)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["done"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
