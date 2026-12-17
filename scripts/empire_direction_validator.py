#!/usr/bin/env python3
"""KHATTRI EMPIRE — ONE ROOF — Master Direction & Zero-Guessing Validator.

Retrieves, validates, and reports the complete 15-pillar master direction
codified in docs/EMPIRE-DIRECTION.md and config/empire-322-agent-target-architecture.json.
Fail-closed if any pillar, ban, or quality requirement is missing or corrupted.

Usage:
    python3 scripts/empire_direction_validator.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_15_PILLARS = (
    "### 1. 🧠 CH1 — UNFORTUNATELY HUMAN",
    "### 2. 🎨 CH2 — TOONBAAZI",
    "### 3. 🚀 CH3 — DEEPTRACE",
    "### 4. 📸 INSTAGRAM",
    "### 5. 📘 FACEBOOK",
    "### 6. 📈 TRADING",
    "### 7. 🏠 ONE ROOF",
    "### 8. 🛠️ ENGINEER",
    "### 9. 🤖 AGENTS & COUNCIL",
    "### 10. 🧠 BRAINS, MEMORY & LEARNING",
    "### 11. 👑 TIERS & OVERALL QUALITY",
    "### 12. 📊 GROWTH & PUBLISHING",
    "### 13. ⚡ SPEED, CLOUD & DEPLOYMENT",
    "### 14. 🛡️ SAFETY & ZERO-WIPE",
    "### 15. 🔍 JO ZAROORI CHEEZ ABHI SPECIFY NAHI HUI (Unspecified Gaps Identified)",
)


def validate_empire_direction() -> dict:
    results: dict[str, object] = {
        "schema": "EMPIRE_DIRECTION_VALIDATION_V1",
        "pillars_checked": len(EXPECTED_15_PILLARS),
        "pillars_intact": 0,
        "missing_pillars": [],
        "target_architecture_valid": False,
        "bans_enforced": False,
        "directives_verified": False,
        "live_token_status": None,
        "channel_audit_grades": {},
        "ok": False,
        "scaling_and_seo_valid": False,
        "multipliers_valid": False,
        "zero_mistake_safety_valid": False,
        "tier_bar_architecture_valid": False,
    }

    direction_file = ROOT / "docs" / "EMPIRE-DIRECTION.md"
    if not direction_file.is_file():
        results["error"] = "docs/EMPIRE-DIRECTION.md not found"
        return results

    content = direction_file.read_text(encoding="utf-8")

    # Check 15 pillars
    missing = []
    for pillar in EXPECTED_15_PILLARS:
        if pillar in content:
            results["pillars_intact"] = int(results["pillars_intact"]) + 1
        else:
            missing.append(pillar)
    results["missing_pillars"] = missing

    # Check architecture config
    arch_file = ROOT / "config" / "empire-322-agent-target-architecture.json"
    if arch_file.is_file():
        try:
            arch = json.loads(arch_file.read_text(encoding="utf-8"))
            hierarchy = arch.get("hierarchy", {})
            lvl1 = hierarchy.get("level_1_sovereign_owner", {})
            lvl3 = hierarchy.get("level_3_orchestrators", {})
            council = lvl3.get("sovereign_council", {})
            lvl4 = hierarchy.get("level_4_specialists_322_target", {})

            if (
                arch.get("schema") == "KHATTRI_EMPIRE_322_AGENT_TARGET_ARCHITECTURE_V1"
                and lvl1.get("role") == "Praveen Khattri"
                and lvl4.get("target_roles_total") == 322
                and len(hierarchy) == 4
                and len(council.get("pillars", [])) == 5
            ):
                results["target_architecture_valid"] = True
        except (json.JSONDecodeError, KeyError):
            results["target_architecture_valid"] = False

    # Check mandatory bans in direction
    bans_found = (
        "Wikimedia" in content
        and ("slideshow" in content or "zoom-pan" in content)
        and ("guess nahi" in content or "Zero Guessing" in content)
        and ("real-money" in content or "real money" in content)
    )
    results["bans_enforced"] = bans_found

    # Check directives in direction
    directives_found = (
        "anime" in content
        and ("7-8 min" in content or "7–8 minute" in content)
        and ("L0 Locked" in content or "Canon L0 Locked" in content)
        and "unlist" in content
    )
    results["directives_verified"] = directives_found

    # Read live token status if present
    token_file = ROOT / "state" / "token-lifecycle-status.json"
    if token_file.is_file():
        try:
            tokens = json.loads(token_file.read_text(encoding="utf-8"))
            results["live_token_status"] = tokens.get("ok")
        except Exception:
            pass

    # Read premium audit grades if present
    audit_file = ROOT / "state" / "premium-audit.json"
    if audit_file.is_file():
        try:
            audits = json.loads(audit_file.read_text(encoding="utf-8"))
            grades = {}
            for k, v in audits.items():
                if isinstance(v, dict) and "grade" in v:
                    grades[k] = v.get("grade")
            results["channel_audit_grades"] = grades
        except Exception:
            pass

    # Check scaling & SEO master architecture
    scaling_file = ROOT / "config" / "empire-master-scaling-and-seo-architecture.json"
    scaling_valid = False
    if scaling_file.is_file():
        try:
            scale_data = json.loads(scaling_file.read_text(encoding="utf-8"))
            if (
                scale_data.get("schema") == "KHATTRI_EMPIRE_MASTER_SCALING_AND_SEO_V1"
                and len(scale_data.get("exponential_cadence_ladder", {}).get("stages", [])) == 5
                and len(scale_data.get("audience_views_ambition_ladder", {}).get("milestones", [])) == 6
                and len(scale_data.get("universal_seo_and_description_architecture", {}).get("description_universal_blueprint", [])) == 7
            ):
                scaling_valid = True
        except Exception:
            scaling_valid = False
    results["scaling_and_seo_valid"] = scaling_valid

    # Check multipliers matrix
    mult_file = ROOT / "config" / "empire-10x-100x-multipliers-matrix.json"
    multipliers_valid = False
    if mult_file.is_file():
        try:
            mult_data = json.loads(mult_file.read_text(encoding="utf-8"))
            if (
                mult_data.get("schema") == "KHATTRI_EMPIRE_10X_100X_MULTIPLIERS_V1"
                and len(mult_data.get("multiplier_10x_cinematic_polish", {}).get("channels", {})) == 5
                and len(mult_data.get("multiplier_100x_speed_and_scale_ambition", {}).get("architectural_pillars", [])) == 5
            ):
                multipliers_valid = True
        except Exception:
            multipliers_valid = False
    results["multipliers_valid"] = multipliers_valid

    # Check zero-mistake safety architecture
    safety_file = ROOT / "config" / "empire-zero-mistake-safety-architecture.json"
    safety_valid = False
    if safety_file.is_file():
        try:
            safety_data = json.loads(safety_file.read_text(encoding="utf-8"))
            if (
                safety_data.get("schema") == "KHATTRI_EMPIRE_ZERO_MISTAKE_SAFETY_V1"
                and len(safety_data.get("ladder_1_2_4_8_16_verification", {}).get("layers", [])) == 5
                and len(safety_data.get("multiplier_10x_craft_filter", {}).get("checkpoints", [])) >= 4
                and len(safety_data.get("multiplier_100x_scale_isolation", {}).get("controls", [])) == 4
            ):
                safety_valid = True
        except Exception:
            safety_valid = False
    results["zero_mistake_safety_valid"] = safety_valid

    # Check universal tier bar architecture
    tier_bar_file = ROOT / "config" / "empire-universal-tier-bar-architecture.json"
    tier_bar_valid = False
    if tier_bar_file.is_file():
        try:
            tb_data = json.loads(tier_bar_file.read_text(encoding="utf-8"))
            if (
                tb_data.get("schema") == "KHATTRI_EMPIRE_UNIVERSAL_TIER_BAR_ARCHITECTURE_V1"
                and len(tb_data.get("tier_bar_classification", {}).get("tiers", [])) == 4
                and len(tb_data.get("granular_component_tier_bars", {})) >= 6
                and len(tb_data.get("powers_of_two_operational_ladder", {}).get("cadence_ladder_1_2_4_8_16", [])) == 5
                and len(tb_data.get("powers_of_two_operational_ladder", {}).get("verification_layers_1_2_4_8_16", [])) == 5
                and len(tb_data.get("channels_and_platforms_coverage", [])) >= 6
                and tb_data.get("agent_hierarchy_binding_322_roles", {}).get("target_roles_total") == 322
                and tb_data.get("universal_binding_mandate", {}).get("status") == "IMMUTABLE_STANDING_LAW"
            ):
                tier_bar_valid = True
        except Exception:
            tier_bar_valid = False
    results["tier_bar_architecture_valid"] = tier_bar_valid

    results["ok"] = bool(
        results["pillars_intact"] == len(EXPECTED_15_PILLARS)
        and results["target_architecture_valid"]
        and results["bans_enforced"]
        and results["directives_verified"]
        and results["scaling_and_seo_valid"]
        and results["multipliers_valid"]
        and results["zero_mistake_safety_valid"]
        and results["tier_bar_architecture_valid"]
    )

    return results


def main() -> int:
    status = validate_empire_direction()
    print(json.dumps(status, indent=2))
    return 0 if status["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
