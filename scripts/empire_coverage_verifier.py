#!/usr/bin/env python3
"""Empire coverage verifier (owner 2026-12-19: 'mujhe tujhe batana na pade na
yaad karvana pade, no mistake bro').

Self-checking guard: every empire component (platforms AND everything else)
must map to a registry department that carries ALL defense layers (manager,
training SOPs, security_guard, data_guard, strict_passes, output_gate, tests).
Uncovered dirs/script families = FAIL. Run standalone or via tests.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "config" / "empire-army-training-registry.json"
REQUIRED = ("manager", "agents", "training_sops", "security_guard", "data_guard",
            "strict_passes", "output_gate", "trained")

# (department, patterns) -- everything in the empire must hit one of these.
COVERAGE_MAP: tuple[tuple[str, str], ...] = (
    ("ch1_dark_psychology", r"ch1|voice-host|psych"),
    ("ch2_toonbaazi", r"ch2|toon"),
    ("ch3_deeptrace_starlit", r"ch3|deeptrace|starlit"),
    ("facebook_one_roof_studio", r"facebook|fb_|meta|one_roof"),
    ("instagram_memory_flix", r"instagram|ig[-_]|viral_caption|the_visit|visit_rig|bicycle|unsent"),
    ("trading_desk", r"trading|warehouse|candle|paper|oos|delta|market|fno|option|algo|long_short|position|straddle|backtest|treasury|sizer|radar"),
    ("security_and_data_guards", r"security|guard|hygiene|secret|public_surface|creds|wick|provenance|vault|disaster|recovery|wipe|legacy|nonarchive|attest|token_lifecycle|exposure|safety|content_safety"),
    ("owner_security_vault", r"owner[-_]"),
    ("voice_audio_pipeline", r"voice|audio|lufs|prevoice|voiceover|kokoro|cosyvoice|viseme|head_control"),
    ("reddit_audience", r"reddit"),
    ("telegram_alerts", r"telegram|alert|event_notifier|notification|governor"),
    ("cloud_storage", r"google_drive|dropbox|backup|snapshot|storage|archive|library[-_]?media|media[-_]?fetch"),
    ("branding_system", r"branding|channel[-_]?kits|kit[-_]|channel1-dark|proposed|banner|thumbnail|image[-_]search|studio_assets"),
    ("analytics_insights", r"analytics|insight|retention|views|performance|self[_-]improv|unlist|quorum|youtube"),
    ("quality_scoring_system", r"score|grade|compare|side_by_side|continuity|mandate|quality[-_]mandate|premium|10x|ceiling|scoreboard|scorecard|checklist|final_output|confusion|presentation|safe_zone|mobile_ui|language[-_]?reason|language"),
    ("memory_history", r"memory|session|history|arbit|ledger|resume"),
    ("automation_infra", r"autopilot|bridge|dashboard|^app$|deployment|colab|workflow|watchdog|heartbeat|cron|sync|auto_[a-z]|updater|merge|clone|persist|transport|preflight|checkout|scoped|dependency|ci_|digest|bounded|validate|inventory|status|proof|manifest|adhura|audit|doctor|safe_improvement|hierarchy|dispatch|gpu|supermax|free_|qwen|llm|brain|fallback|autocut|vertical|cinematic|animatic|blender|grease|gp_|cel|25d|parallax|finisher|ig_2_5d|cues|dialogue|subtitles|table_read|build_[a-z]|packaging|ep01|season|works|tools|runtime|state|config|scripts|tests|samples|coverage|verifier|authority|gate_sweep|live_truth"),
    ("governance_policy", r"policy|reports|control|governance|canon|direction|workboard|lock|pillar|approval|nonce|sovereign|intervention|loyalty|authorization|rights|lineage|ban\b|drift|review|originality|release|production|strict_line|trinetra|hiring|channel_agent|team|evidence|overall|roster|v1_|vision|prep|style_discipline|reference_driven|style_decision|agent_duty|agent_registration|wiring|integrity|zero_leak|leak|handoff"),
    ("research_skills", r"skill|council|research|growth|learn|reference_study|study"),
    ("docs_knowledge", r"docs|readme|knowledge|docusaurus|start-here|agents[-_]md"),
)


def coverage_hits(name: str) -> list[str]:
    return [dep for dep, pat in COVERAGE_MAP if re.search(pat, name, re.I)]


def verify(root: Path = ROOT) -> dict:
    registry = json.loads((root / "config" / "empire-army-training-registry.json").read_text(encoding="utf-8"))
    problems: list[str] = []
    departments = registry.get("departments", {})

    for name, dep in departments.items():
        for key in REQUIRED:
            if key not in dep:
                problems.append(f"department {name} missing layer {key}")
        if dep.get("trained") is not True:
            problems.append(f"department {name} not trained")

    # Discovery: every top-level dir and every script family must map somewhere.
    targets = [p.name for p in root.iterdir()
               if p.is_dir() and not p.name.startswith((".", "__"))]
    targets += [p.name for p in (root / "scripts").glob("*.py")]
    uncovered = [t for t in sorted(set(targets)) if not coverage_hits(t)]
    for item in uncovered:
        problems.append(f"uncovered component: {item}")

    mapped = {dep for t in targets for dep in coverage_hits(t)}
    known = set(departments)
    for dep in sorted(mapped - known):
        problems.append(f"coverage map references unregistered department: {dep}")

    return {
        "ok": not problems,
        "departments": len(departments),
        "components_scanned": len(set(targets)),
        "covered": len(set(targets)) - len(uncovered),
        "problems": problems,
    }


def main() -> int:
    report = verify()
    print(json.dumps({k: report[k] for k in ("ok", "departments", "components_scanned", "covered")}, indent=2))
    for problem in report["problems"]:
        print(f"FAIL: {problem}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
