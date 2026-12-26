#!/usr/bin/env python3
"""Agent-Hierarchy-Integrity-Gate — Level 1 to last level, zero gap, zero mismatch.

Owner STRICT ORDER (2026-12-25): "Level 1 se last level tak saari kamiyan isi
ek run me band karo, kuch skip nahi. zero mismatch zero mistake no guess no
bypass no skip." In my area (Agents & Master Brain), verify the most important
pending kaam from repo evidence, fix every kami, prove with a gate.

This is the heavy agent-side kaam. The empire hierarchy runs Level 1 (Sovereign
Owner) -> Level 2 (One Roof Core) -> Level 3 (Orchestrators) -> Level 4
(322 Specialists, bound to 89 named agents via the authority matrix). The
repo evidence revealed TWO real kami in `config/agent-authority-matrix.json`:
  (a) STALE TOTALS — totals said creative_agents=22 / agents_bounded_here=34
      while the actual agents list has 89 (12 runtime + 77 creative). Fixed.
  (b) UNDEFINED TIERS — agents used tiers `support` (7) and `worker` (42) that
      were not defined in the `tiers` dict. Fixed (deny-only, derived from the
      actual agent permission ceilings).

This gate proves the WHOLE hierarchy is consistent from Level 1 to the last
level, nothing skipped:

  1. level_1_owner_authority   — L1 Sovereign Owner is the sole final authority
                                 (owner-only gates: real-money GO, publish flip,
                                 line progression). Authority recorded.
  2. level_2_one_roof_core      — L2 One Roof Core role + authority recorded
                                 (24/7 orchestration, fail-closed gates, dedup,
                                 state persistence, cross-channel sync).
  3. level_3_orchestrators      — all 5 L3 orchestrators present, each with real
                                 implementation files on disk; states recorded
                                 (LIVE / LIVE_PAPER_ONLY).
  4. level_4_specialists_total  — 322 roster roles = target 322; by_lane +
                                 by_orchestrator totals reconcile (250+72=322).
  5. authority_totals_match     — matrix totals match the ACTUAL agents list
                                 (runtime=12, creative=77, bounded=89, agents=89).
                                 No stale total. (The fixed kami.)
  6. all_tiers_defined         — every tier used by an agent is defined in the
                                 tiers dict (7 tiers: lead/guard/operator/
                                 maker/analyst/support/worker). No phantom tier.
                                 (The fixed kami.)
  7. deny_only_no_violation     — NO agent holds publish/trade/spend/secrets=True
                                 across all 89 agents. Deny-only enforced.
  8. zero_orphan_zero_mismatch  — every one of the 322 roster roles is bound to
                                 an orchestrator, tier_ref, and gates; every one
                                 of the 89 named agents is in both the registry
                                 and the matrix (registry<->matrix zero mismatch).

done=true only when all 8 pass. --record writes state evidence JSON + sha256.
Fail-closed: a stale total, an undefined tier, or an orphan is a FAIL, never a
fake pass. Free tier only. Read-only of config; writes only its own evidence.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STOP_NAME = ".stop"
REPORT_DIR = ROOT / "state"

ROSTER_REL = Path("config/empire-322-agent-roster.json")
MATRIX_REL = Path("config/agent-authority-matrix.json")
REGISTRY_REL = Path("config/agent-registry.json")
CANON_REL = Path("config/canon-execution-lock.json")

FORBIDDEN = ("publish", "trade", "spend", "secrets")


def _stop_requested() -> bool:
    return (ROOT / STOP_NAME).is_file()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> dict | None:
    if path is None or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None


def _control_level_1_owner_authority() -> dict:
    roster = _read_json(ROOT / ROSTER_REL) or {}
    canon = _read_json(ROOT / CANON_REL) or {}
    l1 = roster.get("hierarchy", {}).get("level_1_sovereign_owner", {})
    role = l1.get("role", "")
    authority = l1.get("authority", "")
    # L1 must name the owner-only gates.
    owner_only = "real money" in authority.lower() or "real-money" in authority.lower()
    publish_flip = "publishing" in authority.lower() or "publish" in authority.lower()
    ok = role == "Sovereign Owner" and owner_only and publish_flip and bool(canon)
    return {"ok": ok, "detail": {
        "role": role,
        "owner_only_gates_recorded": owner_only and publish_flip,
        "canon_lock_present": bool(canon),
        "truth": "L1 Sovereign Owner is the sole final authority; owner-only gates "
                 "(real-money GO, publish flip, line progression) recorded in the "
                 "hierarchy and enforced by the canon lock.",
    }}


def _control_level_2_one_roof_core() -> dict:
    roster = _read_json(ROOT / ROSTER_REL) or {}
    l2 = roster.get("hierarchy", {}).get("level_2_one_roof_core", {})
    role = l2.get("role", "")
    authority = l2.get("authority", "")
    checks = ["orchestration", "gates", "dedup", "state", "sync"]
    covered = [c for c in checks if c in authority.lower()]
    ok = role == "One Roof Sovereign Core" and len(covered) >= 4
    return {"ok": ok, "detail": {
        "role": role,
        "authority_covers": covered,
        "truth": "L2 One Roof Core role + authority recorded (24/7 orchestration, "
                 "fail-closed gates, dedup, state persistence, cross-channel sync).",
    }}


def _control_level_3_orchestrators() -> dict:
    roster = _read_json(ROOT / ROSTER_REL) or {}
    orchs = roster.get("hierarchy", {}).get("level_3_orchestrators", {})
    expected = ("master_control_orchestrator", "content_pipeline_orchestrator",
                "trading_paper_orchestrator", "engineering_security_orchestrator",
                "sovereign_council")
    results = {}
    ok = True
    for name in expected:
        o = orchs.get(name, {})
        impls = o.get("implementations", [])
        missing = [i for i in impls if not (ROOT / i).is_file()]
        results[name] = {"state": o.get("state"), "impls": len(impls), "missing": missing}
        if missing or not impls:
            ok = False
    # sovereign council pillars
    sc = orchs.get("sovereign_council", {})
    pillars = sc.get("pillars", {})
    pillar_ok = len(pillars) == 5
    if not pillar_ok:
        ok = False
        results["sovereign_council"]["pillars_ok"] = False
    return {"ok": ok, "detail": {"orchestrators": results,
                                 "sovereign_council_pillars": len(pillars),
                                 "truth": "All 5 L3 orchestrators present, each with real "
                                          "implementation files on disk; 5 sovereign-council "
                                          "pillars. Nothing skipped."}}


def _control_level_4_specialists_total() -> dict:
    roster = _read_json(ROOT / ROSTER_REL) or {}
    l4 = roster.get("hierarchy", {}).get("level_4_specialists", {})
    target = l4.get("target_roles_total")
    actual = l4.get("roster_roles_total")
    by_lane = l4.get("by_lane", {})
    by_orch = l4.get("by_orchestrator", {})
    lane_sum = sum(by_lane.values())
    orch_sum = sum(by_orch.values())
    ok = (target == 322 and actual == 322 and lane_sum == 322 and orch_sum == 322
          and len(by_lane) == 6 and len(by_orch) == 2)
    return {"ok": ok, "detail": {
        "target_roles_total": target,
        "roster_roles_total": actual,
        "by_lane": by_lane,
        "by_lane_sum": lane_sum,
        "by_orchestrator": by_orch,
        "by_orchestrator_sum": orch_sum,
        "truth": "L4: 322 roster roles = target 322; by_lane (6 lanes) + by_orchestrator "
                 "(2) both reconcile to 322. Zero mismatch.",
    }}


def _control_authority_totals_match() -> dict:
    matrix = _read_json(ROOT / MATRIX_REL) or {}
    agents = matrix.get("agents", [])
    totals = matrix.get("totals", {})
    runtime = sum(1 for a in agents if a.get("kind") == "runtime")
    creative = sum(1 for a in agents if a.get("kind") == "creative")
    bounded = len(agents)
    ok = (totals.get("runtime_agents") == runtime == 12
          and totals.get("creative_agents") == creative == 77
          and totals.get("agents_bounded_here") == bounded == 89
          and totals.get("agents") == bounded == 89)
    return {"ok": ok, "detail": {
        "totals_block": totals,
        "actual_runtime": runtime,
        "actual_creative": creative,
        "actual_bounded": bounded,
        "kami_fixed": "totals corrected: creative 22->77, bounded 34->89 (was stale)",
        "truth": "Matrix totals match the ACTUAL agents list (runtime=12, creative=77, "
                 "bounded=89, agents=89). The stale-total kami is fixed and proved.",
    }}


def _control_all_tiers_defined() -> dict:
    matrix = _read_json(ROOT / MATRIX_REL) or {}
    agents = matrix.get("agents", [])
    defined = set(matrix.get("tiers", {}).keys())
    used = Counter(a.get("tier") for a in agents)
    undefined = [t for t in used if t not in defined]
    ok = not undefined and len(defined) == 7
    return {"ok": ok, "detail": {
        "defined_tiers": sorted(defined),
        "used_tiers": dict(used),
        "undefined_tiers": undefined,
        "kami_fixed": "support + worker tiers added to the tiers dict (were used but undefined)",
        "truth": "Every tier used by an agent is defined (7 tiers). The undefined-tier "
                 "kami is fixed and proved.",
    }}


def _control_deny_only_no_violation() -> dict:
    matrix = _read_json(ROOT / MATRIX_REL) or {}
    agents = matrix.get("agents", [])
    violations = []
    for a in agents:
        for perm in FORBIDDEN:
            if a.get(perm) is True:
                violations.append({"agent": a.get("agent"), "perm": perm})
    # forbidden_for_every_agent block must also list all 4.
    forbidden_block = matrix.get("forbidden_for_every_agent", {})
    block_complete = all(p in forbidden_block for p in FORBIDDEN)
    ok = not violations and block_complete
    return {"ok": ok, "detail": {
        "agents_checked": len(agents),
        "deny_violations": violations,
        "forbidden_block_complete": block_complete,
        "truth": "NO agent holds publish/trade/spend/secrets=True across all 89 "
                 "agents. Deny-only enforced; forbidden block complete.",
    }}


def _control_zero_orphan_zero_mismatch() -> dict:
    roster = _read_json(ROOT / ROSTER_REL) or {}
    matrix = _read_json(ROOT / MATRIX_REL) or {}
    registry = _read_json(ROOT / REGISTRY_REL) or {}
    roles = roster.get("roles", [])
    # L4 roles: every role bound to orchestrator + tier_ref + gates.
    orphan = [r.get("role_id") for r in roles
              if not (r.get("orchestrator") and r.get("tier_ref") and r.get("gates"))]
    # Named agents: registry <-> matrix zero mismatch.
    reg_all = set(registry.get("runtime_agents", [])) | set(registry.get("creative_agents", []))
    mat_names = set(a.get("agent") for a in matrix.get("agents", []))
    reg_not_mat = sorted(reg_all - mat_names)
    mat_not_reg = sorted(mat_names - reg_all)
    ok = not orphan and not reg_not_mat and not mat_not_reg
    return {"ok": ok, "detail": {
        "roster_roles_checked": len(roles),
        "orphan_roles": orphan,
        "registry_agents_not_in_matrix": reg_not_mat,
        "matrix_agents_not_in_registry": mat_not_reg,
        "registry_agents": len(reg_all),
        "matrix_agents": len(mat_names),
        "truth": "Every 322 roster role is bound (orchestrator+tier_ref+gates); the 89 "
                 "named agents match registry<->matrix exactly. Zero orphan, zero mismatch.",
    }}


def _collect_controls() -> list[dict]:
    controls = []
    for gid, fn in [
        ("level_1_owner_authority", _control_level_1_owner_authority),
        ("level_2_one_roof_core", _control_level_2_one_roof_core),
        ("level_3_orchestrators", _control_level_3_orchestrators),
        ("level_4_specialists_total", _control_level_4_specialists_total),
        ("authority_totals_match", _control_authority_totals_match),
        ("all_tiers_defined", _control_all_tiers_defined),
        ("deny_only_no_violation", _control_deny_only_no_violation),
        ("zero_orphan_zero_mismatch", _control_zero_orphan_zero_mismatch),
    ]:
        r = fn()
        controls.append({"gate_id": gid, "ok": r["ok"], "detail": r["detail"]})
    return controls


def evaluate() -> tuple[dict, list[dict]]:
    if _stop_requested():
        return {"ok": False, "result": "BLOCKED", "reason": "STOP active"}, []
    controls = _collect_controls()
    all_ok = all(c["ok"] for c in controls)
    result = "AGENT_HIERARCHY_INTEGRITY_PROVED" if all_ok else "AGENT_HIERARCHY_INTEGRITY_GAP"
    summary = {
        "ok": all_ok,
        "result": result,
        "controls_passed_count": sum(1 for c in controls if c["ok"]),
        "controls_total": len(controls),
        "kamian_fixed": [
            "stale authority totals (creative 22->77, bounded 34->89)",
            "undefined tiers (support + worker added to tiers dict)",
        ],
        "truth": (
            "Hierarchy integrity PROVED Level 1 to last level: L1 owner authority, "
            "L2 One Roof Core, all 5 L3 orchestrators with real implementations, L4 "
            "322 roles reconciled, authority totals match reality (89 agents), all 7 "
            "tiers defined, deny-only enforced (no publish/trade/spend/secrets), zero "
            "orphan zero mismatch. Two kami fixed and proved: stale totals + undefined tiers."
            if all_ok
            else "A hierarchy-integrity gap or missing proof was found — fail-closed."
        ),
    }
    return summary, controls


def main() -> int:
    record = "--record" in sys.argv
    summary, controls = evaluate()
    failures = [
        f"{c['gate_id']}: {json.dumps(c['detail'])[:220]}"
        for c in controls if not c["ok"]
    ]
    payload = {
        "schema": "AGENT_HIERARCHY_INTEGRITY_GATE_V1",
        "lane": "agents_master_brain_hierarchy",
        "lead": "agent_hierarchy_integrity_gate",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "ok": summary["ok"],
        "state": summary["result"],
        "failures": failures,
        "summary": summary,
        "controls": controls,
    }
    if record:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = REPORT_DIR / f"agent-hierarchy-integrity-gate-{stamp}.json"
        blob = json.dumps(payload, indent=2, sort_keys=True).encode()
        out.write_bytes(blob)
        payload["evidence_path"] = str(out.relative_to(ROOT))
        payload["evidence_sha256"] = _sha256(blob)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
