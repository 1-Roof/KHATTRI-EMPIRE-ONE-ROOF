#!/usr/bin/env python3
"""Materialize and enforce the 322-agent target hierarchy under One Roof.

Reads the owner-approved target (config/empire-322-agent-target-architecture.json),
the mandatory plan mapping (config/platform-plan-mapping.json: bars, tiers,
references) and the named-agent registry (config/agent-registry.json), then
builds two artifacts:

* ``config/empire-322-agent-roster.json`` -- every one of the 322 target roles
  wired to its L3 orchestrator, lane bar, tier ladder, gates and explicit
  authority limits (deny-only).
* ``docs/ONE-ROOF-HIERARCHY.md`` -- the single place where the whole hierarchy
  (L1 sovereign owner -> L2 One Roof core -> L3 orchestrators -> L4 the 322
  specialists) is visible at once.

The one hard truth, kept verbatim in every artifact: roster presence alone is
not operational execution. ACTIVE means the role is live in the hierarchy --
assigned to an orchestrator, gated, receipted -- never that a human-quality
specialist has been simulated. Authority limits are deny-only: no role holds
publish, delete, real-money, self-approval or self-modify authority.

CLI:
  --build     regenerate roster + hierarchy doc (deterministic)
  --verify    fail-closed integrity check; writes a report; exit 1 on drift
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ARCH_PATH = ROOT / "config" / "empire-322-agent-target-architecture.json"
MAPPING_PATH = ROOT / "config" / "platform-plan-mapping.json"
AGENT_REGISTRY_PATH = ROOT / "config" / "agent-registry.json"
ROSTER_PATH = ROOT / "config" / "empire-322-agent-roster.json"
DOC_PATH = ROOT / "docs" / "ONE-ROOF-HIERARCHY.md"

SCHEMA = "KHATTRI_EMPIRE_322_AGENT_ROSTER_V1"
DOC_TITLE = "One Roof hierarchy -- 322-agent target roster"
TRUTH = ("roster presence alone is not operational execution; ACTIVE means live "
         "in the hierarchy (assigned, gated, receipted), never simulated expertise")
DENY_ONLY_LIMITS = [
    "no_publish_authority", "no_delete_authority", "no_real_money_authority",
    "no_self_approval", "no_self_modify_or_auto_merge", "no_money_or_trading_authority",
]
UNIVERSAL_GATES = [
    "premium_100_output_checklist", "visible_text_ai_ban", "universal_bans",
    "scoped_pr_validation", "ci_secret_scan", "public_surface_scan",
]

# Lane -> plan-mapping slug, L3 orchestrator, receipt source, extra gates.
LANE_SPECS: dict[str, dict[str, Any]] = {
    "trading_desk": {
        "mapping_slug": "TRADING",
        "orchestrator": "trading_paper_orchestrator",
        "receipt_source": "state/trading-paper-monitor.json",
        "extra_gates": ["canon_l0_real_money_lock", "paper_read_only_no_order_path",
                        "owner_authorized_name_fence_exceptions_only"],
        "execution_backing": "paper_read_only_automation",
    },
    "ch1_unfortunately_human": {
        "mapping_slug": "CH1_UNFORTUNATELY_HUMAN",
        "orchestrator": "content_pipeline_orchestrator",
        "receipt_source": "state/premium-audit.json",
        "extra_gates": ["memoria_cinematic_bar", "ken_burns_zoom_pan_banned",
                        "frozen_stretch_gate"],
        "execution_backing": "lane_automation",
    },
    "ch2_toonbaazi": {
        "mapping_slug": "CH2_TOONBAAZI",
        "orchestrator": "content_pipeline_orchestrator",
        "receipt_source": "toonbaazi/production/receipt-contract.json",
        "extra_gates": ["ch2_render_technical_qc", "premium_2_5d_bar",
                        "frozen_stretch_gate"],
        "execution_backing": "lane_automation",
    },
    "ch3_deeptrace": {
        "mapping_slug": "CH3_DEEPTRACE",
        "orchestrator": "content_pipeline_orchestrator",
        "receipt_source": "state/empire-analytics-summary.json",
        "extra_gates": ["primary_source_citations", "no_fabricated_imagery"],
        "execution_backing": "lane_automation",
    },
    "instagram_reels": {
        "mapping_slug": "INSTAGRAM",
        "orchestrator": "content_pipeline_orchestrator",
        "receipt_source": "instagram/production/first-post-manifest.json",
        "extra_gates": ["owner_locked_zero_guessing", "standby_until_owner_concept"],
        "execution_backing": "lane_automation",
        "activation_evidence": "owner unlocked 2026-12-19: name=Memory Flix (owner pick) + concept locked 2026-12-18 + character v1 picked 2026-12-19; duty map=config/instagram-agent-duty-map.json (8 teams, 50 agents); publish stays off",
    },
    "facebook_video": {
        "mapping_slug": "FACEBOOK",
        "orchestrator": "content_pipeline_orchestrator",
        "receipt_source": "toonbaazi/production/receipt-contract.json",
        "extra_gates": ["gated_on_verified_ch2_release", "meta_rights_ledger",
                        "sound_off_subtitles_required"],
        "execution_backing": "lane_automation",
    },
}

# L3 orchestrator -> real implementation bindings (checked to exist).
ORCHESTRATOR_BINDINGS: dict[str, dict[str, Any]] = {
    "master_control_orchestrator": {
        "implementations": [
            "scripts/empire_24x7_watchdog.py",
            ".github/workflows/empire-24x7-watchdog.yml",
            "scripts/one_roof_live_snapshot.py",
        ],
        "state": "LIVE",
    },
    "content_pipeline_orchestrator": {
        "implementations": [
            ".github/workflows/ch1-daily-produce.yml",
            ".github/workflows/ch2-daily-produce.yml",
            ".github/workflows/ch3-daily-produce.yml",
            ".github/workflows/instagram-daily-produce.yml",
            ".github/workflows/facebook-daily-produce.yml",
            "scripts/empire_analytics_sync.py",
            "scripts/ghatiya_auto_unlist_agent.py",
            "scripts/library_media_fetch.py",
        ],
        "state": "LIVE",
    },
    "trading_paper_orchestrator": {
        "implementations": [
            "scripts/trading_paper_desk.py",
            "scripts/offline_backtest_engine.py",
        ],
        "state": "LIVE_PAPER_ONLY",
    },
    "engineering_security_orchestrator": {
        "implementations": [
            "scripts/scoped_pr_validation.py",
            ".github/workflows/control-plane.yml",
            "scripts/ci_artifact_secret_gate.py",
            "scripts/public_surface_scan.py",
            "scripts/hygiene_gate.py",
        ],
        "state": "LIVE",
    },
    "sovereign_council": {
        "implementations": [
            "scripts/empire_direction_validator.py",
            "scripts/empire_growth_self_repair_loop.py",
            "scripts/ch3_independent_review_handoff.py",
            "tests/test_fail_closed_regressions.py",
            "tests/test_one_roof_cloud_sync.py",
        ],
        "pillars": {
            "Failure Investigator": ["scripts/hygiene_gate.py", "tests/test_fail_closed_regressions.py"],
            "Principle Thinker": ["scripts/empire_direction_validator.py"],
            "Expansionist": ["scripts/empire_growth_self_repair_loop.py"],
            "Outsider": ["scripts/ch3_independent_review_handoff.py"],
            "Executioner": ["scripts/ghatiya_auto_unlist_agent.py", "scripts/youtube_unlist_executor.py"],
        },
        "state": "LIVE",
    },
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def lane_bar_ref(mapping: dict[str, Any], slug: str) -> dict[str, str]:
    row = mapping["platforms"][slug]
    return {
        "bar": row["bars"]["platform_bar"],
        # Each lane points at ITS OWN tier list, not at the universal ladder: trading's
        # tier is the Canon L0 lock, so a generic reference would be a mismatch.
        "tier_ref": f"config/platform-plan-mapping.json#platforms.{slug}.tiers",
        "plan_kaam": row["plan"]["kaam"],
    }


def build_roles(arch: dict[str, Any], mapping: dict[str, Any]) -> list[dict[str, Any]]:
    breakdown = arch["hierarchy"]["level_4_specialists_322_target"]["breakdown_by_lane"]
    roles: list[dict[str, Any]] = []
    for lane, spec in breakdown.items():
        lane_spec = LANE_SPECS[lane]
        bar = lane_bar_ref(mapping, lane_spec["mapping_slug"])
        for pod, count in spec["functional_pods"].items():
            for index in range(1, count + 1):
                roles.append({
                    "role_id": f"{lane}.{pod}.{index:02d}",
                    "lane": lane,
                    "pod": pod,
                    "orchestrator": lane_spec["orchestrator"],
                    "bar": bar["bar"],
                    "tier_ref": bar["tier_ref"],
                    "plan_kaam": bar["plan_kaam"],
                    "gates": sorted(set(UNIVERSAL_GATES + lane_spec["extra_gates"])),
                    "authority_limits": list(DENY_ONLY_LIMITS),
                    "activation_state": "ACTIVE",
                    "execution_backing": lane_spec["execution_backing"],
                    "receipt_source": lane_spec["receipt_source"],
                })
    roles.sort(key=lambda r: r["role_id"])
    return roles


def build_roster(root: Path = ROOT) -> dict[str, Any]:
    arch = load_json(root / "config" / "empire-322-agent-target-architecture.json")
    mapping = load_json(root / "config" / "platform-plan-mapping.json")
    agents = load_json(root / "config" / "agent-registry.json")
    roles = build_roles(arch, mapping)
    by_lane: dict[str, int] = {}
    by_orchestrator: dict[str, int] = {}
    for role in roles:
        by_lane[role["lane"]] = by_lane.get(role["lane"], 0) + 1
        by_orchestrator[role["orchestrator"]] = by_orchestrator.get(role["orchestrator"], 0) + 1
    return {
        "schema": SCHEMA,
        "version": 1,
        "generated_from": {
            "architecture": "config/empire-322-agent-target-architecture.json",
            "plan_mapping": "config/platform-plan-mapping.json",
            "agent_registry": "config/agent-registry.json",
        },
        "truth": TRUTH,
        "hierarchy": {
            "level_1_sovereign_owner": arch["hierarchy"]["level_1_sovereign_owner"],
            "level_2_one_roof_core": arch["hierarchy"]["level_2_one_roof_core"],
            "level_3_orchestrators": ORCHESTRATOR_BINDINGS,
            "level_4_specialists": {
                "target_roles_total": 322,
                "roster_roles_total": len(roles),
                "by_lane": by_lane,
                "by_orchestrator": by_orchestrator,
            },
        },
        "named_agents": {
            "runtime_agents": len(agents.get("runtime_agents", [])),
            "creative_agents": len(agents.get("creative_agents", [])),
            "note": ("named agents are the real code entities in "
                     "config/agent-registry.json; the 322 roles are the target "
                     "organizational depth around them"),
        },
        "deny_only_authority_limits": list(DENY_ONLY_LIMITS),
        "roles": roles,
    }


def write_roster(root: Path = ROOT) -> dict[str, Any]:
    roster = build_roster(root)
    # Single line on purpose: this file is read by tooling, not by people, and the
    # tracked shape stays one line so a one-field change stays a one-line diff.
    text = json.dumps(roster, ensure_ascii=False) + "\n"
    (root / "config" / "empire-322-agent-roster.json").write_text(text, encoding="utf-8")
    (root / "docs" / "ONE-ROOF-HIERARCHY.md").write_text(render_doc(roster), encoding="utf-8")
    return roster


def render_doc(roster: dict[str, Any]) -> str:
    h = roster["hierarchy"]
    lines = [
        f"# {DOC_TITLE}",
        "",
        "Auto-generated by `scripts/empire_322_roster.py --build`.",
        "Do not hand-edit; `--verify` fails closed on drift.",
        "",
        f"> **Truth:** {roster['truth']}.",
        "",
        "## L1 -- Sovereign owner",
        "",
        f"- **{h['level_1_sovereign_owner']['role']}** — {h['level_1_sovereign_owner']['authority']}",
        "",
        "## L2 -- One Roof core",
        "",
        f"- **{h['level_2_one_roof_core']['role']}** — {h['level_2_one_roof_core']['authority']}",
        "",
        "## L3 -- Orchestrators (all live, one place)",
        "",
        "| Orchestrator | State | Implementations |",
        "|---|---|---|",
    ]
    for name, spec in h["level_3_orchestrators"].items():
        impls = ", ".join(f"`{p}`" for p in spec["implementations"])
        lines.append(f"| `{name}` | {spec['state']} | {impls} |")
    council = h["level_3_orchestrators"].get("sovereign_council", {})
    if council.get("pillars"):
        lines += ["", "### Sovereign council pillars", ""]
        for pillar, paths in council["pillars"].items():
            lines.append(f"- **{pillar}** — " + ", ".join(f"`{p}`" for p in paths))
    lines += [
        "",
        "## L4 -- 322 specialists (roster, all ACTIVE in the hierarchy)",
        "",
        "| Lane | Roles | Orchestrator | Execution backing | Receipt source |",
        "|---|---|---|---|---|",
    ]
    backing = {}
    for role in roster["roles"]:
        backing.setdefault(role["lane"], role)
    for lane, count in h["level_4_specialists"]["by_lane"].items():
        role = backing[lane]
        lines.append(f"| `{lane}` | {count} | `{role['orchestrator']}` | "
                     f"{role['execution_backing']} | `{role['receipt_source']}` |")
    lines += [
        "",
        f"Total: **{h['level_4_specialists']['roster_roles_total']}** roles "
        f"(target {h['level_4_specialists']['target_roles_total']}).",
        "",
        "## Bars, tiers, gates",
        "",
        "- Bar: `PREMIUM_100` per-channel rubric (fail-closed) from `config/platform-plan-mapping.json`.",
        "- Tiers: Master Luxury Tier -> God Tier / L5 -> Ultimate Extreme God-Tier.",
        "- Universal gates on every role: " + ", ".join(f"`{g}`" for g in UNIVERSAL_GATES) + ".",
        "- Authority limits on every role (deny-only): " + ", ".join(f"`{g}`" for g in DENY_ONLY_LIMITS) + ".",
        "- Trading roles additionally carry `canon_l0_real_money_lock` — real money needs the owner's separate explicit GO.",
        "- Instagram roles carry `owner_locked_zero_guessing` — reference stays the locked marker.",
        "",
        "## Security enforcement (zero leakage)",
        "",
        "- Daily sweep: `.github/workflows/security-safety-sweep.yml` — public-surface scan, hygiene gate, 322-roster verify, direction validator, owner priority & loyalty gate, safety regressions, Dependabot alerts (fails on open critical).",
        "- Sole-owner loyalty (KHATTRI): `config/owner-khattri-priority-loyalty-charter.json` + `scripts/owner_priority_loyalty_gate.py` — priority-1 owner lock and seven loyalty oaths, verified daily by the sweep, and required intact by `scripts/owner_publish_lock.py` (state `BLOCKED_LOYALTY_CHARTER`) before any lane on any platform publishes.",
        "- Owner-verified GitHub toggles (2026-12-18): Secret Protection, Push protection, Dependency graph, Dependabot alerts, Malware alerts, Dependabot security + grouped updates, Private vulnerability reporting — recorded in `docs/PUBLIC-REPO-SECURITY-POSTURE.md`.",
        "- Repository secrets never enter agent-run CI; scans print presence only, never values.",
        "",
        "## Named agents",
        "",
        f"- Runtime agents: **{roster['named_agents']['runtime_agents']}** · "
        f"Creative agents: **{roster['named_agents']['creative_agents']}** "
        f"(`config/agent-registry.json`, exact-allowlist fail-closed).",
        f"- {roster['named_agents']['note']}.",
        "",
    ]
    return "\n".join(lines)


def verify(root: Path = ROOT, *, write_report: bool = True) -> dict[str, Any]:
    problems: list[str] = []
    roster = load_json(root / "config" / "empire-322-agent-roster.json")
    arch = load_json(root / "config" / "empire-322-agent-target-architecture.json")
    mapping = load_json(root / "config" / "platform-plan-mapping.json")

    if roster.get("schema") != SCHEMA or roster.get("version") != 1:
        problems.append("schema/version drift")
    roles = roster.get("roles", [])
    if len(roles) != 322:
        problems.append(f"roster has {len(roles)} roles, expected 322")
    ids = [r.get("role_id") for r in roles]
    if len(set(ids)) != len(ids):
        problems.append("duplicate role ids")

    breakdown = arch["hierarchy"]["level_4_specialists_322_target"]["breakdown_by_lane"]
    expected_by_lane = {lane: sum(spec["functional_pods"].values())
                        for lane, spec in breakdown.items()}
    got_by_lane = roster["hierarchy"]["level_4_specialists"]["by_lane"]
    if got_by_lane != expected_by_lane:
        problems.append(f"lane counts drift: {got_by_lane} != {expected_by_lane}")

    orchestrators = set(ORCHESTRATOR_BINDINGS)
    for name, spec in ORCHESTRATOR_BINDINGS.items():
        for path in spec["implementations"]:
            if not (root / path).exists():
                problems.append(f"orchestrator binding missing on disk: {path}")
        for path in spec.get("pillars", {}).values():
            for p in path:
                if not (root / p).exists():
                    problems.append(f"council pillar binding missing on disk: {p}")
    for role in roles:
        if role.get("orchestrator") not in orchestrators:
            problems.append(f"role {role.get('role_id')} has unknown orchestrator")
        if sorted(role.get("authority_limits", [])) != sorted(DENY_ONLY_LIMITS):
            problems.append(f"role {role.get('role_id')} authority limits drifted")
        if role.get("activation_state") != "ACTIVE":
            problems.append(f"role {role.get('role_id')} not ACTIVE")
        for gate in UNIVERSAL_GATES:
            if gate not in role.get("gates", []):
                problems.append(f"role {role.get('role_id')} missing gate {gate}")
        if role.get("lane") == "trading_desk" and "canon_l0_real_money_lock" not in role.get("gates", []):
            problems.append(f"trading role {role.get('role_id')} missing canon lock")
        if role.get("lane") == "instagram_reels" and "owner_locked_zero_guessing" not in role.get("gates", []):
            problems.append(f"IG role {role.get('role_id')} missing zero-guessing lock")
        # deny-only pin: no affirmative authority verbs anywhere in a role
        blob = json.dumps(role).lower()
        for verb in ('"publish": true', '"delete": true', '"real_money": true',
                     '"self_approval": true', '"auto_merge": true'):
            if verb in blob:
                problems.append(f"role {role.get('role_id')} grants affirmative authority")

    # plan-mapping refs must resolve
    for slug in {s["mapping_slug"] for s in LANE_SPECS.values()}:
        if slug not in mapping.get("platforms", {}):
            problems.append(f"plan-mapping slug missing: {slug}")
    if "PREMIUM_100" not in mapping.get("universal", {}).get("tier_bar", ""):
        problems.append("tier bar reference missing from plan-mapping")
    # Every tier_ref must actually resolve to a non-empty node in the file it names.
    for ref in sorted({r.get("tier_ref", "") for r in roles}):
        node: Any = mapping
        path = ref.split("#", 1)[1] if "#" in ref else ""
        for part in [p for p in path.replace("[", ".").replace("]", "").split(".") if p]:
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
                node = node[int(part)]
            else:
                problems.append(f"tier_ref does not resolve: {ref}")
                node = None
                break
        if node is not None and (not node or node in ({}, [])):
            problems.append(f"tier_ref resolves to nothing: {ref}")

    report = {
        "schema": "EMPIRE_322_ROSTER_REPORT_V1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "ok": not problems,
        "roles": len(roles),
        "orchestrators": sorted(orchestrators),
        "problems": problems,
        "truth": TRUTH,
    }
    out = root / "state" / "empire-322-roster-report.json"
    if write_report:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true", help="regenerate roster + hierarchy doc")
    ap.add_argument("--verify", action="store_true", help="fail-closed integrity check")
    ap.add_argument("--root", default="", help="alternate root (tests)")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve() if args.root else ROOT
    if args.build:
        roster = write_roster(root)
        print(f"roster built: {len(roster['roles'])} roles -> config/empire-322-agent-roster.json")
    if args.verify:
        report = verify(root)
        print(json.dumps({k: report[k] for k in ("ok", "roles", "problems")}, indent=2))
        return 0 if report["ok"] else 1
    if not args.build and not args.verify:
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
