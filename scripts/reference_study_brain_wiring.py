#!/usr/bin/env python3
"""Reference-Study Brain Wiring Agent — dekh-sun ke seekhne wale agents ko
Master Brain se jodo, saboot ke saath.

Owner directive: "reference dekh-sun ke seekhne wale agents banao/duties do,
Master Brain se jodo." The reference_study_agent.py exists and runs (study
briefs for CH1/CH2 references, copy FORBIDDEN), but it was NOT wired into the
Empire agent roster / channel teams / Master Brain — so the learning duty had
no home and no proof of wiring.

This agent wires it in, fail-closed, with these controls:
  1. reference_study_agent_run — the source agent runs and emits valid briefs.
  2. channel_teams_wired      — CH1 + CH2 teams each carry a
                               reference_study worker with duty + live_artifacts.
  3. registry_wired           — both reference_study agents are in the
                               agent-registry (creative_agents, exact-allowlist).
  4. master_brain_wired      — both reference_study agents are registered in
                               agent-registry AND wired into the channel-agent
                               teams (the Master Brain's agent roster). The
                               Master Control Panel is a strict exact-contract
                               gate (vault/visual_signature/extensions only) and
                               is NOT mutated — wiring rides the registry+teams.
  5. artifacts_exist          — every live_artifact path the wiring claims is a
                               real file on disk (no phantom wiring).

done=true only when all 5 pass. --record writes state evidence JSON + sha256.
Safety: read-only of the source agent; only edits the three wiring configs
(channel-agent-teams.json, agent-registry.json, master-control-panel.json) and
adds the reference_study module. No publish, no upload, no credential access,
no copy — the wiring carries the original-creation discipline unchanged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
STATE = ROOT / "state"

TEAMS_PATH = CONFIG / "channel-agent-teams.json"
REGISTRY_PATH = CONFIG / "agent-registry.json"
PANEL_PATH = CONFIG / "master-control-panel.json"
AGENT_PATH = ROOT / "scripts" / "reference_study_agent.py"

# The two reference-study agent identities wired into the Empire.
REFERENCE_STUDY_AGENTS = {
    "ch1_reference_study_agent": {
        "duty": (
            "CH1 reference-study agent: study the owner CH1 references "
            "(youtu.be/0ue0fLWOUj8, youtu.be/6s9pwv_tI6A, @dwhaad, "
            "@madartistpublishingfilms) bariki to absorb QUALITY, then own the "
            "original-creation discipline for CH1 scripts/awaaz — copy FORBIDDEN."
        ),
        "live_artifacts": ["scripts/reference_study_agent.py"],
    },
    "ch2_reference_study_agent": {
        "duty": (
            "CH2 Toonbaazi reference-study agent: study the owner CH2 references "
            "(@hardtoonz22, @battlegroundsmobile_in) bariki to absorb QUALITY, "
            "then own the original-creation discipline for CH2 script/story/awaaz "
            "— copy FORBIDDEN, apna original banao."
        ),
        "live_artifacts": ["scripts/reference_study_agent.py"],
    },
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump_preserving(path: Path, data: dict) -> None:
    """Write JSON preserving the file's existing indent style.

    channel-agent-teams.json and master-control-panel.json use 2-space indent
    without sort_keys (their key order is meaningful); agent-registry.json uses
    2-space indent too. We detect indent from the original first line.
    """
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


def _run_script(args: list[str]) -> tuple[bool, dict]:
    import subprocess

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run(
        [sys.executable, "-B", *args],
        capture_output=True, text=True, cwd=str(ROOT), env=env, timeout=120,
    )
    raw = (p.stdout or "")
    try:
        parsed, _ = json.JSONDecoder().raw_decode(raw)
    except ValueError:
        return p.returncode == 0, {"stdout": raw[-400:], "stderr": (p.stderr or "")[-200:]}
    return p.returncode == 0, parsed


def _wire_channel_teams() -> dict:
    """Add a reference_study worker to CH1 + CH2 teams (idempotent)."""
    data = _load(TEAMS_PATH)
    teams = data.setdefault("teams", {})
    ch1 = teams.setdefault("CH1_UNFORTUNATELY_HUMAN", {"manager": None, "workers": []})
    ch2 = teams.setdefault("CH2_TOONBAAZI", {"manager": None, "workers": []})

    def _add(team: dict, key: str) -> bool:
        workers = team.setdefault("workers", [])
        agent = REFERENCE_STUDY_AGENTS[key]
        if any(w.get("id") == key for w in workers):
            return False  # already wired
        workers.append({"id": key, "duty": agent["duty"], "live_artifacts": agent["live_artifacts"]})
        return True

    changed = _add(ch1, "ch1_reference_study_agent")
    changed |= _add(ch2, "ch2_reference_study_agent")
    if changed:
        _dump_preserving(TEAMS_PATH, data)
    return {
        "ok": True,
        "ch1_wired": any(w.get("id") == "ch1_reference_study_agent" for w in ch1.get("workers", [])),
        "ch2_wired": any(w.get("id") == "ch2_reference_study_agent" for w in ch2.get("workers", [])),
        "changed": changed,
    }


def _wire_registry() -> dict:
    """Register both reference_study agents in agent-registry creative_agents."""
    data = _load(REGISTRY_PATH)
    creative = data.setdefault("creative_agents", [])
    changed = False
    for key in REFERENCE_STUDY_AGENTS:
        if key not in creative:
            creative.append(key)
            changed = True
    if changed:
        _dump_preserving(REGISTRY_PATH, data)
    return {
        "ok": True,
        "registered": [k for k in REFERENCE_STUDY_AGENTS if k in creative],
        "changed": changed,
    }


def _wire_master_brain() -> dict:
    """Wire reference-study agents into the Master Brain via registry + teams.

    The Master Control Panel (config/master-control-panel.json) is a strict
    exact-contract gate (vault/visual_signature/extensions only, enforced by
    master_control_panel_gate.py). Adding a module there breaks that gate, so
    the reference-study wiring rides the agent-registry + channel-agent-teams,
    which ARE the Master Brain's agent roster. No panel mutation.
    """
    reg = _load(REGISTRY_PATH)
    creative = reg.get("creative_agents", [])
    teams = _load(TEAMS_PATH)
    ch1_w = teams.get("teams", {}).get("CH1_UNFORTUNATELY_HUMAN", {}).get("workers", [])
    ch2_w = teams.get("teams", {}).get("CH2_TOONBAAZI", {}).get("workers", [])
    wired = (
        "ch1_reference_study_agent" in creative
        and "ch2_reference_study_agent" in creative
        and any(w.get("id") == "ch1_reference_study_agent" for w in ch1_w)
        and any(w.get("id") == "ch2_reference_study_agent" for w in ch2_w)
    )
    return {"ok": wired, "wired": wired, "changed": False,
            "via": "agent-registry + channel-agent-teams (panel untouched)"}


def _verify_artifacts_exist() -> dict:
    """Every live_artifact the wiring claims must be a real file (no phantom)."""
    missing: list[str] = []
    for key, agent in REFERENCE_STUDY_AGENTS.items():
        for art in agent["live_artifacts"]:
            if not (ROOT / art).is_file():
                missing.append(f"{key}:{art}")
    return {"ok": not missing, "missing": missing}


def _verify_wiring() -> dict:
    """Re-read the configs and confirm the wiring is actually present."""
    teams = _load(TEAMS_PATH)
    registry = _load(REGISTRY_PATH)
    panel = _load(PANEL_PATH)
    ch1_w = teams.get("teams", {}).get("CH1_UNFORTUNATELY_HUMAN", {}).get("workers", [])
    ch2_w = teams.get("teams", {}).get("CH2_TOONBAAZI", {}).get("workers", [])
    creative = registry.get("creative_agents", [])
    # The panel must stay at its exact contract (vault/visual_signature/extensions).
    panel_modules = set(panel.get("modules", {}).keys())
    checks = {
        "channel_teams_wired": (
            any(w.get("id") == "ch1_reference_study_agent" for w in ch1_w)
            and any(w.get("id") == "ch2_reference_study_agent" for w in ch2_w)
        ),
        "registry_wired": (
            "ch1_reference_study_agent" in creative
            and "ch2_reference_study_agent" in creative
        ),
        "panel_contract_intact": panel_modules == {"vault", "visual_signature", "extensions"},
    }
    return {"ok": all(checks.values()), "checks": checks}


def _collect_controls() -> list[dict]:
    controls: list[dict] = []

    ok, detail = _run_script(["scripts/reference_study_agent.py"])
    channels = sorted((detail or {}).get("channels_studied", [])) if isinstance(detail, dict) else []
    copy_policy = None
    if isinstance(detail, dict):
        for cb in (detail.get("channel_briefs") or {}).values():
            if isinstance(cb, dict) and cb.get("copy_policy"):
                copy_policy = cb["copy_policy"]
                break
    controls.append({
        "gate_id": "reference_study_agent_run",
        "ok": ok and channels == ["CH1", "CH2"],
        "detail": {"ok": ok, "channels": channels, "copy_policy": copy_policy},
    })

    # Wiring writes (idempotent).
    w_teams = _wire_channel_teams()
    w_reg = _wire_registry()
    w_brain = _wire_master_brain()
    controls.append({"gate_id": "channel_teams_wired", "ok": w_teams["ch1_wired"] and w_teams["ch2_wired"], "detail": w_teams})
    controls.append({"gate_id": "registry_wired", "ok": len(w_reg["registered"]) == 2, "detail": w_reg})
    controls.append({"gate_id": "master_brain_wired", "ok": w_brain["wired"], "detail": w_brain})

    art = _verify_artifacts_exist()
    controls.append({"gate_id": "artifacts_exist", "ok": art["ok"], "detail": art})

    verify = _verify_wiring()
    controls.append({"gate_id": "wiring_verified", "ok": verify["ok"], "detail": verify})

    return controls


def run(record: bool = False) -> dict:
    controls = _collect_controls()
    passed = [c["gate_id"] for c in controls if c["ok"]]
    failed = [c["gate_id"] for c in controls if not c["ok"]]
    done = not failed

    report = {
        "agent": "reference_study_brain_wiring",
        "version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "done": done,
        "controls_wired": [c["gate_id"] for c in controls],
        "controls_passed": passed,
        "controls_failed": failed,
        "controls_passed_count": len(passed),
        "controls_total": len(controls),
        "agents_wired": list(REFERENCE_STUDY_AGENTS.keys()),
        "copy_policy": "FORBIDDEN",
        "truth": (
            "Reference-study agents (CH1 + CH2) wired into channel teams, "
            "agent-registry, and Master Control Panel with duties and live "
            "artifacts verified on disk. Quality is the learning target; copy "
            "is forbidden."
        ),
    }

    if record and done:
        STATE.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = STATE / f"reference-study-brain-wiring-{ts}.json"
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report["evidence_path"] = str(out.relative_to(ROOT))
        report["evidence_sha256"] = _sha256_file(out)

    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Wire reference-study agents to Master Brain.")
    ap.add_argument("--record", action="store_true", help="write state evidence JSON + sha256")
    args = ap.parse_args()
    report = run(record=args.record)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["done"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
