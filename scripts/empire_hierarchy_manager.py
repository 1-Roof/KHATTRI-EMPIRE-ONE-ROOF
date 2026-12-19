"""Empire hierarchy manager (2026-12-19) - one view over every agent layer.

Owner ask: handle the full hierarchy - per-channel ~50 agents, the 322-agent
target roster, the 200-army elastic workforce, and who manages whom. Four
authoritative artifacts already define the layers; this module merges them
into one verifiable hierarchy report and cross-checks their numbers:

  L4  config/empire-322-agent-roster.json          - 322 target roles (50/lane)
      config/channel-agent-teams.json              - named live leads + managers
      config/empire-full-channel-crew-matrix.json  - 200-army crew allocation
      config/agent-hiring-policy.json              - elastic 200 workforce policy

Read-only: it verifies and reports, never claims an agent live without the
artifact checks of scripts/channel_agent_manager.py.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import channel_agent_manager  # noqa: E402

ROSTER_PATH = ROOT / "config" / "empire-322-agent-roster.json"
CREW_PATH = ROOT / "config" / "empire-full-channel-crew-matrix.json"
HIRING_PATH = ROOT / "config" / "agent-hiring-policy.json"
CROSSWALK_PATH = ROOT / "config" / "pod-lead-crosswalk.json"

# Roster lane -> channel-agent-teams key.
LANE_TO_TEAM = {
    "ch1_unfortunately_human": "CH1_UNFORTUNATELY_HUMAN",
    "ch2_toonbaazi": "CH2_TOONBAAZI",
    "ch3_deeptrace": "CH3_STARLIT_BEYOND_ORBIT",
    "instagram_reels": "INSTAGRAM",
    "facebook_video": "FACEBOOK",
    "trading_desk": "SHARED_ONE_ROOF",
}


class HierarchyError(RuntimeError):
    pass


def _load(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HierarchyError(f"hierarchy artifact missing: {path.name}") from exc


def load_layers() -> dict[str, Any]:
    roster = _load(ROSTER_PATH)
    crew = _load(CREW_PATH)
    hiring = _load(HIRING_PATH)
    teams = channel_agent_manager.load_teams()
    crosswalk = _load(CROSSWALK_PATH)
    if len(roster.get("roles") or []) != 322:
        raise HierarchyError("roster no longer holds 322 roles")
    return {"roster": roster, "crew": crew, "hiring": hiring,
            "teams": teams, "crosswalk": crosswalk}


def pod_coverage(layers: dict[str, Any] | None = None) -> dict[str, Any]:
    """Join roster pods with the crosswalk: every pod needs an interim lead."""
    layers = layers or load_layers()
    roster_pods = {(str(r.get("lane")), str(r.get("pod"))) for r in layers["roster"]["roles"]}
    known_leads: set[str] = set()
    for team in layers["teams"]["teams"].values():
        known_leads.add(str(team["manager"].get("id")))
        known_leads.update(str(w.get("id")) for w in team.get("workers") or [])

    rows = layers["crosswalk"].get("crosswalk") or []
    mapped: set[tuple[str, str]] = set()
    unknown_leads: list[str] = []
    status_counts: dict[str, int] = {}
    for row in rows:
        key = (str(row.get("lane")), str(row.get("pod")))
        mapped.add(key)
        lead = str(row.get("interim_lead") or "")
        if lead not in known_leads:
            unknown_leads.append(lead)
        st = str(row.get("status") or "")
        status_counts[st] = status_counts.get(st, 0) + 1

    unmapped = sorted(roster_pods - mapped)
    phantom = sorted(mapped - roster_pods)
    return {
        "schema": "POD_COVERAGE_REPORT_V1",
        "roster_pods": len(roster_pods),
        "mapped_pods": len(mapped),
        "unmapped_pods": [{"lane": l, "pod": p} for l, p in unmapped],
        "phantom_rows": [{"lane": l, "pod": p} for l, p in phantom],
        "unknown_leads": unknown_leads,
        "status_counts": status_counts,
        "complete": not unmapped and not phantom and not unknown_leads,
    }


# Which elastic-army micro-specialties can serve each TARGET_SPECIALIST pod.
# An empty list is a genuine gap the army cannot cover yet - reported, never
# papered over.
TARGET_TO_ARMY_SKILLS: dict[str, list[str]] = {
    "viseme_timing_and_lipsync_alignment": ["lip_sync_visemes_and_musetalk"],
    "multi_speaker_voice_and_monsoon_foley": [
        "voice_casting_and_multi_speaker_tts", "audio_mastering_14_lufs_and_foley"],
    "kinetic_data_cards_and_pacing": ["subtitles_and_kinetic_captions"],
    "caption_seo_and_loop_timing": ["thumbnail_title_packaging_ctr"],
    "muted_autoplay_hook_optimization": ["thumbnail_title_packaging_ctr"],
    "sound_off_burned_in_typography": ["subtitles_and_kinetic_captions"],
    "shareability_copywriting": ["script_hook_and_retention_pacing"],
    # psychology research + curation = fact/rights verification of sourced
    # material plus retention-aware story curation; both are real crew skills.
    "psychology_research_and_curation": [
        "fact_check_and_rights_ledger", "script_hook_and_retention_pacing"],
    # 3D CGI lighting/art has NO crew micro-specialty - a genuine gap needing
    # specialist hiring or owner direction. Never claimed covered.
    "memoria_3d_cgi_lighting_and_art": [],
}


def army_skill_coverage(layers: dict[str, Any] | None = None) -> dict[str, Any]:
    """Which target specialists the 200-army skills can serve, and real gaps."""
    layers = layers or load_layers()
    crew_skills = set(layers["crew"].get("micro_specialties_covered") or [])
    rows = layers["crosswalk"].get("crosswalk") or []
    covered: list[dict[str, Any]] = []
    gaps: list[str] = []
    for row in rows:
        if str(row.get("status")) != "TARGET_SPECIALIST":
            continue
        pod = str(row.get("pod"))
        skills = [s for s in TARGET_TO_ARMY_SKILLS.get(pod, []) if s in crew_skills]
        if skills:
            covered.append({"pod": pod, "army_skills": skills})
        else:
            gaps.append(pod)
    return {
        "schema": "ARMY_SKILL_COVERAGE_V1",
        "target_specialist_pods": sum(
            1 for r in rows if str(r.get("status")) == "TARGET_SPECIALIST"),
        "army_covered": covered,
        "army_uncovered_gaps": gaps,
        "truth": "gaps need specialist hiring or owner direction - never claimed covered",
    }


def hierarchy_report(layers: dict[str, Any] | None = None) -> dict[str, Any]:
    layers = layers or load_layers()
    roles = layers["roster"]["roles"]
    lane_counts = Counter(r.get("lane") for r in roles)
    pod_map: dict[str, list[str]] = {}
    for r in roles:
        pod_map.setdefault(str(r.get("lane")), [])
        pod = str(r.get("pod"))
        if pod not in pod_map[str(r.get("lane"))]:
            pod_map[str(r.get("lane"))].append(pod)

    leads = channel_agent_manager.resolve_all(layers["teams"])
    crew_channels = layers["crew"].get("channels") or {}
    elastic = layers["hiring"].get("elastic_200_workforce") or {}

    channels: dict[str, Any] = {}
    for lane, team_key in LANE_TO_TEAM.items():
        team = leads["teams"].get(team_key, {})
        crew_row = {}
        for crew_key, crew_val in crew_channels.items():
            if team_key.startswith(crew_key.upper().replace("INSTAGRAM", "INSTAGRAM")):
                crew_row = crew_val
                break
        channels[team_key] = {
            "roster_lane": lane,
            "target_roles": lane_counts.get(lane, 0),
            "pods": pod_map.get(lane, []),
            "manager": team.get("manager", {}),
            "named_leads": team.get("workers", []),
            "army_allocated_crew": crew_row.get("allocated_crew_count"),
            "voice_config": crew_row.get("voice_config"),
        }

    counts = {
        "roster_total": len(roles),
        "named_leads_total": leads["agent_counts"]["total"],
        "named_leads_live": leads["agent_counts"]["live"],
        "army_total": elastic.get("total_empire_workforce"),
        "army_core": elastic.get("core_sovereign_allowlist"),
        "army_elastic": elastic.get("vetted_elastic_subworkers"),
    }
    return {
        "schema": "EMPIRE_HIERARCHY_REPORT_V1",
        "levels": {
            "L1": "Sovereign Owner - final sole authority (owner-only gates)",
            "L2": "One Roof core - 24/7 orchestration",
            "L3": "Orchestrators - content pipeline, trading paper, engineering security, master control",
            "L4": "Per-channel divisions - named leads over 50-role target pods with 200-army crews",
        },
        "channels": channels,
        "counts": counts,
    }


def format_brief(report: dict[str, Any]) -> str:
    lines = []
    for name, row in report["channels"].items():
        m = row.get("manager") or {}
        pods = ", ".join(row.get("pods") or [])
        lines.append(
            f"{name}: MANAGER {m.get('id', '?')}[{str(m.get('status', '?'))[0]}] | "
            f"{row['target_roles']} target roles in {len(row['pods'] or [])} pods | "
            f"army crew {row['army_allocated_crew']} | pods: {pods}"
        )
    c = report["counts"]
    lines.append(
        f"TOTAL: roster {c['roster_total']} | named leads {c['named_leads_live']}/{c['named_leads_total']} LIVE | "
        f"army {c['army_total']} (core {c['army_core']} + elastic {c['army_elastic']})"
    )
    return "\n".join(lines)


def main() -> int:
    print(format_brief(hierarchy_report()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
