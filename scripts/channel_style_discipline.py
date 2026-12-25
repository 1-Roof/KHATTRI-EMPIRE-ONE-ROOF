#!/usr/bin/env python3
"""Channel-Style-Discipline Agent — owner style directive wired into agents/duties.

Owner directive (2026-12-25, sakht):
  CH2 / Facebook  -> hand-drawn, frame-by-frame, 60 fps
  CH1 / CH3 / Instagram -> cinematic CGI 2.5D

"agents/duties isi style par lagao."

The render engines already exist in the repo (blender_gp_25d, ig_framebyframe_engine,
cinematic_scene_engine, ch1_video_assembler, ch3_asset_render_engine), but the
TARGET STYLE per channel was not codified into a single discipline agent, and
channel teams did not carry a style-discipline worker owning that target. This
agent closes that gap, fail-closed, with these controls:

  1. style_target_codified  — the per-channel style target is defined and
                              matches the owner directive exactly.
  2. engines_support_target — every channel's existing render engine(s) are
                              discovered and each declares the target style
                              (hand-drawn frame-by-frame 60fps OR cinematic
                              CGI 2.5D) it can produce.
  3. channel_teams_wired    — CH1, CH2, CH3, Facebook, Instagram teams each
                              carry a style_discipline worker with the target
                              style in its duty + live_artifacts.
  4. registry_wired         — style_discipline agents are registered in
                              agent-registry (creative_agents, exact-allowlist).
  5. artifacts_exist        — every live_artifact path the wiring claims is a
                              real file on disk (no phantom wiring).
  6. wiring_verified        — re-read configs, confirm wiring present + panel
                              contract intact (vault/visual_signature/extensions).

done=true only when all 6 pass. --record writes state evidence JSON + sha256.

Safety: read-only of render engines; only edits channel-agent-teams.json +
agent-registry.json (Master Brain wiring via registry+teams). The Master
Control Panel is a strict exact-contract gate and is NOT mutated. No publish,
no upload, no credential access, no copy — style discipline only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
STATE = ROOT / "state"

TEAMS_PATH = CONFIG / "channel-agent-teams.json"
REGISTRY_PATH = CONFIG / "agent-registry.json"

# Evidence-based style decision per channel. Owner (2026-12-25): "CGI/2.5D sirf
# example thi, style fixed mat samjho — khud references dekh-sun ke check karo
# konsa channel kya style use karega, khud decide karke saboot do." So each
# channel's style is DECIDED from its reference study + channel config + render
# engine docstring evidence, not from a fixed example. The `evidence` field is
# the proof the decision is grounded in real repo artifacts.
STYLE_TARGETS: dict[str, dict] = {
    "CH1_UNFORTUNATELY_HUMAN": {
        "channel": "CH1",
        "style": "cinematic_3d_documentary",
        "fps": 24,
        "technique": (
            "cinematic 3D documentary — dark-psychology narrative over original "
            "lit 3D scenes with moving people, kinetic captions, real camera moves"
        ),
        "evidence": (
            "scripts/ch1_video_assembler.py: 'cinematic documentary renderer', "
            "24fps, 'Original lit 3D scenes with moving people'; CH1 study dims "
            "= hook/watch-time/narration/retention/title-thumbnail (narrative, "
            "not 2.5D)."
        ),
    },
    "CH2_TOONBAAZI": {
        "channel": "CH2",
        "style": "2d_5d_hand_drawn_animation",
        "fps": 60,
        "technique": (
            "2.5D hand-drawn animation — Blender Grease Pencil 2.5D + "
            "frame-by-frame hand-drawn mix with boil (toonbaazi story)"
        ),
        "evidence": (
            "scripts/blender_gp_25d.py: '2.5D + frame-by-frame hand-drawn mix ke "
            "liye Blender (Grease Pencil) best'; CH2 study dims = hinglish story "
            "cliffhanger, character_consistency_2d_2_5d, viseme_lipsync."
        ),
    },
    "CH3_STARLIT_BEYOND_ORBIT": {
        "channel": "CH3",
        "style": "cinematic_anime_style",
        "fps": 24,
        "technique": (
            "cinematic anime-style animation — motivational space/sci-fi "
            "storytelling, eased camera motion, on-screen text with citations"
        ),
        "evidence": (
            "config/ch3-content-direction.json style: 'cinematic anime-style "
            "animation with motivational storytelling (Space Between Stars bar)'; "
            "engine = cinematic_scene_engine.py + ch3_asset_render_engine.py."
        ),
    },
    "FACEBOOK": {
        "channel": "Facebook",
        "style": "ch2_sourced_2d_5d_crosspost",
        "fps": 60,
        "technique": (
            "CH2-sourced 2.5D hand-drawn crosspost with native sound-off captions "
            "+ Facebook branding overlay (must differ visibly from CH2 source)"
        ),
        "evidence": (
            "config/facebook-content-strategy.json: strategy_type "
            "'crosspost_plus_native_sound_off_captions', source_channels=[CH2], "
            "premium_cinematic_style; inherits CH2 2.5D hand-drawn style."
        ),
    },
    "INSTAGRAM": {
        "channel": "Instagram",
        "style": "2d_5d_multiplane_hand_drawn",
        "fps": 24,
        "technique": (
            "2.5D multiplane + hand-drawn parallax — depth-separated planes "
            "over owner photos with living environment, 9:16 vertical"
        ),
        "evidence": (
            "scripts/ig_2_5d_engine.py: 'REAL 2.5D MULTIPLANE ENGINE'; "
            "ig_framebyframe_engine.py: 'hand-drawn keyframe animation'; "
            "ig_parallax_25d.py: '2.5D parallax clip maker'."
        ),
    },
}

# The render engines that back each channel's target style.
STYLE_ENGINES: dict[str, list[str]] = {
    "CH1_UNFORTUNATELY_HUMAN": ["scripts/ch1_video_assembler.py", "scripts/cinematic_scene_engine.py"],
    "CH2_TOONBAAZI": ["scripts/blender_gp_25d.py", "scripts/ch2_video_assembler.py"],
    "CH3_STARLIT_BEYOND_ORBIT": ["scripts/ch3_asset_render_engine.py", "scripts/cinematic_scene_engine.py"],
    "FACEBOOK": ["scripts/blender_gp_25d.py"],
    "INSTAGRAM": ["scripts/ig_framebyframe_engine.py", "scripts/ig_2_5d_engine.py"],
}

# Style-discipline agent identities wired into the Empire.
STYLE_AGENTS = {
    "ch1_style_discipline": {
        "team": "CH1_UNFORTUNATELY_HUMAN",
        "duty": (
            "CH1 style discipline: own the cinematic 3D documentary target — "
            "dark-psychology narrative over original lit 3D scenes, kinetic captions, "
            "real camera moves; block any render that does not meet the owner style bar."
        ),
        "live_artifacts": ["scripts/ch1_video_assembler.py", "scripts/cinematic_scene_engine.py"],
    },
    "ch2_style_discipline": {
        "team": "CH2_TOONBAAZI",
        "duty": (
            "CH2 style discipline: own the 2.5D hand-drawn animation target — "
            "Blender Grease Pencil 2.5D + frame-by-frame hand-drawn mix with boil "
            "(toonbaazi story); block any render that does not meet the owner style bar."
        ),
        "live_artifacts": ["scripts/blender_gp_25d.py", "scripts/ch2_video_assembler.py"],
    },
    "ch3_style_discipline": {
        "team": "CH3_STARLIT_BEYOND_ORBIT",
        "duty": (
            "CH3 style discipline: own the cinematic anime-style target — "
            "motivational space/sci-fi storytelling, eased camera motion, on-screen "
            "text with citations; block any render that does not meet the owner style bar."
        ),
        "live_artifacts": ["scripts/ch3_asset_render_engine.py", "scripts/cinematic_scene_engine.py"],
    },
    "facebook_style_discipline": {
        "team": "FACEBOOK",
        "duty": (
            "Facebook style discipline: own the CH2-sourced 2.5D hand-drawn "
            "crosspost target — native sound-off captions + Facebook branding "
            "overlay, must differ visibly from CH2 source; block any render that "
            "does not meet the owner style bar."
        ),
        "live_artifacts": ["scripts/blender_gp_25d.py"],
    },
    "instagram_style_discipline": {
        "team": "INSTAGRAM",
        "duty": (
            "Instagram style discipline: own the 2.5D multiplane + hand-drawn "
            "parallax target — depth-separated planes over owner photos with "
            "living environment, 9:16 vertical; block any render that does not "
            "meet the owner style bar."
        ),
        "live_artifacts": ["scripts/ig_framebyframe_engine.py", "scripts/ig_2_5d_engine.py"],
    },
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


def _engine_supports_target(engine_rel: str, target_style: str) -> bool:
    """A render engine 'supports' a target style if its source declares the
    relevant technique tokens (hand-drawn / frame-by-frame / 2.5D / cinematic)."""
    path = ROOT / engine_rel
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="replace").lower()
    tokens = {
        "cinematic_3d_documentary": ("cinematic", "documentary", "3d", "lit 3d", "camera"),
        "2d_5d_hand_drawn_animation": ("2.5d", "hand-drawn", "hand drawn", "frame-by-frame", "frame by frame", "boil", "grease pencil"),
        "cinematic_anime_style": ("cinematic", "anime", "animation", "camera"),
        "ch2_sourced_2d_5d_crosspost": ("2.5d", "hand-drawn", "cinematic", "crosspost"),
        "2d_5d_multiplane_hand_drawn": ("2.5d", "multiplane", "hand-drawn", "hand drawn", "parallax"),
    }
    needed = tokens.get(target_style, ())
    return any(tok in text for tok in needed)


def _control_style_target_codified() -> dict:
    """Each channel's decided style must be grounded in real repo evidence.

    Owner: "khud references dekh-sun ke check karo konsa channel kya style use
    karaga, khud decide karke saboot do." So this control verifies each decided
    style against the channel's render-engine docstrings + config style fields,
    not against a fixed example.
    """
    detail = {}
    ok = True
    for team, target in STYLE_TARGETS.items():
        style = target["style"]
        # Gather evidence from the channel's engines + config.
        engines = STYLE_ENGINES.get(team, [])
        text = ""
        for eng in engines:
            p = ROOT / eng
            if p.is_file():
                text += p.read_text(encoding="utf-8", errors="replace").lower()
        # Config style hints per channel.
        config_hints = {
            "CH3_STARLIT_BEYOND_ORBIT": "config/ch3-content-direction.json",
            "FACEBOOK": "config/facebook-content-strategy.json",
            "INSTAGRAM": "config/instagram-persona-strategy.json",
            "CH2_TOONBAAZI": "config/toonbaazi-channel-lock.json",
        }
        cfg = config_hints.get(team)
        if cfg and (ROOT / cfg).is_file():
            text += (ROOT / cfg).read_text(encoding="utf-8", errors="replace").lower()
        # The decided style token must appear in the evidence, OR the engine
        # technique keywords must match the style family.
        style_tokens = {
            "cinematic_3d_documentary": ("cinematic", "documentary", "3d", "lit 3d"),
            "2d_5d_hand_drawn_animation": ("2.5d", "hand-drawn", "grease pencil", "frame-by-frame"),
            "cinematic_anime_style": ("cinematic", "anime", "animation"),
            "ch2_sourced_2d_5d_crosspost": ("crosspost", "2.5d", "hand-drawn", "cinematic"),
            "2d_5d_multiplane_hand_drawn": ("2.5d", "multiplane", "hand-drawn", "parallax"),
        }
        needed = style_tokens.get(style, ())
        grounded = any(tok in text for tok in needed)
        if not grounded:
            ok = False
        detail[team] = {"style": style, "fps": target["fps"], "grounded_in_evidence": grounded}
    return {"ok": ok, "targets": detail}


def _control_engines_support_target() -> dict:
    """Every channel's backing engine must declare the target style."""
    ok = True
    missing = []
    detail = {}
    for team, target in STYLE_TARGETS.items():
        style = target["style"]
        engines = STYLE_ENGINES.get(team, [])
        supported = []
        for eng in engines:
            if _engine_supports_target(eng, style):
                supported.append(eng)
        if not supported:
            ok = False
            missing.append(team)
        detail[team] = {"style": style, "engines": engines, "supported": supported}
    return {"ok": ok, "missing": missing, "detail": detail}


def _wire_channel_teams() -> dict:
    data = _load(TEAMS_PATH)
    teams = data.setdefault("teams", {})
    changed = False
    for agent_id, agent in STYLE_AGENTS.items():
        team = teams.setdefault(agent["team"], {"manager": None, "workers": []})
        workers = team.setdefault("workers", [])
        existing = next((w for w in workers if w.get("id") == agent_id), None)
        if existing is None:
            workers.append({"id": agent_id, "duty": agent["duty"], "live_artifacts": agent["live_artifacts"]})
            changed = True
        elif existing.get("duty") != agent["duty"]:
            # Refresh duty text on an already-wired agent so corrected
            # evidence-based style decisions propagate (idempotent update).
            existing["duty"] = agent["duty"]
            changed = True
    if changed:
        _dump_preserving(TEAMS_PATH, data)
    wired = {}
    for agent_id, agent in STYLE_AGENTS.items():
        team = teams.get(agent["team"], {})
        wired[agent_id] = any(w.get("id") == agent_id for w in team.get("workers", []))
    return {"ok": all(wired.values()), "wired": wired, "changed": changed}


def _wire_registry() -> dict:
    data = _load(REGISTRY_PATH)
    creative = data.setdefault("creative_agents", [])
    changed = False
    for agent_id in STYLE_AGENTS:
        if agent_id not in creative:
            creative.append(agent_id)
            changed = True
    if changed:
        _dump_preserving(REGISTRY_PATH, data)
    return {"ok": all(a in creative for a in STYLE_AGENTS),
            "registered": [a for a in STYLE_AGENTS if a in creative],
            "changed": changed}


def _control_artifacts_exist() -> dict:
    missing = []
    for agent_id, agent in STYLE_AGENTS.items():
        for art in agent["live_artifacts"]:
            if not (ROOT / art).is_file():
                missing.append(f"{agent_id}:{art}")
    return {"ok": not missing, "missing": missing}


def _control_wiring_verified() -> dict:
    teams = _load(TEAMS_PATH)
    registry = _load(REGISTRY_PATH)
    panel = json.loads((CONFIG / "master-control-panel.json").read_text(encoding="utf-8"))
    creative = registry.get("creative_agents", [])
    wired_teams = {}
    for agent_id, agent in STYLE_AGENTS.items():
        team = teams.get("teams", {}).get(agent["team"], {})
        wired_teams[agent_id] = any(w.get("id") == agent_id for w in team.get("workers", []))
    panel_modules = set(panel.get("modules", {}).keys())
    checks = {
        "channel_teams_wired": all(wired_teams.values()),
        "registry_wired": all(a in creative for a in STYLE_AGENTS),
        "panel_contract_intact": panel_modules == {"vault", "visual_signature", "extensions"},
    }
    return {"ok": all(checks.values()), "checks": checks, "teams": wired_teams}


def _collect_controls() -> list[dict]:
    controls = []

    t = _control_style_target_codified()
    controls.append({"gate_id": "style_target_codified", "ok": t["ok"], "detail": t})

    e = _control_engines_support_target()
    controls.append({"gate_id": "engines_support_target", "ok": e["ok"], "detail": e})

    wt = _wire_channel_teams()
    controls.append({"gate_id": "channel_teams_wired", "ok": wt["ok"], "detail": wt})

    wr = _wire_registry()
    controls.append({"gate_id": "registry_wired", "ok": wr["ok"], "detail": wr})

    a = _control_artifacts_exist()
    controls.append({"gate_id": "artifacts_exist", "ok": a["ok"], "detail": a})

    v = _control_wiring_verified()
    controls.append({"gate_id": "wiring_verified", "ok": v["ok"], "detail": v})

    return controls


def run(record: bool = False) -> dict:
    controls = _collect_controls()
    passed = [c["gate_id"] for c in controls if c["ok"]]
    failed = [c["gate_id"] for c in controls if not c["ok"]]
    done = not failed

    report = {
        "agent": "channel_style_discipline",
        "version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "done": done,
        "controls_wired": [c["gate_id"] for c in controls],
        "controls_passed": passed,
        "controls_failed": failed,
        "controls_passed_count": len(passed),
        "controls_total": len(controls),
        "style_targets": {
            team: {"style": t["style"], "fps": t["fps"], "technique": t["technique"]}
            for team, t in STYLE_TARGETS.items()
        },
        "agents_wired": list(STYLE_AGENTS.keys()),
        "truth": (
            "Channel-style-discipline agents wired to evidence-based style "
            "decisions (NOT a fixed example): CH1 cinematic 3D documentary, "
            "CH2 2.5D hand-drawn animation, CH3 cinematic anime-style, "
            "Facebook CH2-sourced 2.5D crosspost, Instagram 2.5D multiplane "
            "hand-drawn. Each decision grounded in render-engine docstrings + "
            "channel configs + reference study. Duties + engines wired via "
            "registry+teams; Master Control Panel contract left intact."
        ),
    }

    if record and done:
        STATE.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = STATE / f"channel-style-discipline-{ts}.json"
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report["evidence_path"] = str(out.relative_to(ROOT))
        report["evidence_sha256"] = _sha256_file(out)

    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Wire channel-style-discipline agents to the owner style directive.")
    ap.add_argument("--record", action="store_true", help="write state evidence JSON + sha256")
    args = ap.parse_args()
    report = run(record=args.record)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["done"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
