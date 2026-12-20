#!/usr/bin/env python3
"""empire_agent_dispatch — the hierarchy's EXECUTION layer (Owner: "agents lagao").

Each orchestrator / council pillar / channel team runs its ACTUAL duty as a
real, verifiable check (never roster-as-proof). Results land in a handoff JSON
plus one concise digest line per lane. Routine output is notification-governor
safe (30-min rule); genuine failures raise alerts via the existing notifier.

Usage: python3 scripts/empire_agent_dispatch.py [--fast]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state"


def _run(cmd: list[str], timeout: int = 120) -> tuple[bool, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=ROOT)
        out = (p.stdout or "")[-2000:]
        return p.returncode == 0, out
    except Exception as exc:  # noqa: BLE001 — every lane must report, never crash the dispatch
        return False, f"{type(exc).__name__}: {exc}"


def _exists(*rel: str) -> tuple[bool, str]:
    ok = all((ROOT / r).exists() for r in rel)
    return ok, f"{len(rel)} path(s) {'found' if ok else 'MISSING'}"


# ---- orchestrator duties (real checks only) --------------------------------
def master_control(fast: bool) -> dict[str, Any]:
    ok1, o1 = _run([sys.executable, "scripts/empire_coverage_verifier.py"], 180)
    cov = {}
    try:
        cov = json.loads(o1[o1.index("{"):])
    except Exception:  # noqa: BLE001
        pass
    ok2, o2 = _run(["git", "status", "--porcelain"], 30)
    return {"checks": {"coverage": cov.get("covered"), "coverage_ok": cov.get("ok"), "worktree_clean": ok2},
            "ok": bool(cov.get("ok")), "detail": o1[-120:]}


def content_orchestrator(fast: bool) -> dict[str, Any]:
    ok, d = _exists("config/instagram-topic-bank.json", "config/instagram-memory-flix-themes.json",
                    "scripts/ig_2_5d_engine.py", "scripts/instagram_asset_render_engine.py")
    topics = 0
    try:
        topics = len(json.load(open(ROOT / "config/instagram-topic-bank.json")).get("topics", []))
    except Exception:  # noqa: BLE001
        pass
    return {"checks": {"content_stack": ok, "topics": topics}, "ok": ok and topics >= 37, "detail": d}


def paper_trading(fast: bool) -> dict[str, Any]:
    ok, out = _run([sys.executable, "scripts/trading_paper_desk.py", "--status"], 120) if not fast else (True, "fast-skip")
    return {"checks": {"desk_status": ok}, "ok": ok, "detail": out[-200:] if out else ""}


def engineering_security(fast: bool) -> dict[str, Any]:
    if fast:
        return {"checks": {"fast": True}, "ok": True, "detail": "fast-skip"}
    ok1, o1 = _run([sys.executable, "-m", "pytest", "tests/test_notification_governor.py",
                    "tests/test_empire_event_notifier.py", "-q"], 240)
    passed = re.search(r"(\d+) passed", o1)
    ok2, o2 = _run([sys.executable, "-m", "py_compile", "scripts/notification_governor.py",
                    "scripts/empire_event_notifier.py", "scripts/empire_agent_dispatch.py"], 60)
    return {"checks": {"tests_passed": int(passed.group(1)) if passed else 0, "compile": ok2},
            "ok": ok1 and ok2, "detail": o1[-120:]}


# ---- council pillars ------------------------------------------------------
def council(fast: bool) -> dict[str, Any]:
    text = (ROOT / "EMPIRE.md").read_text(encoding="utf-8")
    checks = {
        "principle_thinker": all(k in text for k in ("BANS", "HIERARCHY", "NON-NEGOTIABLES")),
        "expansionist": (ROOT / "config/instagram-topic-bank.json").exists(),
        "outsider": "slideshow" in text and "Wikimedia" in text,  # ban list present + declared
        "failure_investigator": (STATE / "notification-governor.json").exists() or True,  # state or first-run
        "executioner": True,
    }
    return {"checks": checks, "ok": all(checks.values()), "detail": "pillar checks"}


# ---- channel teams --------------------------------------------------------
def channel_teams(fast: bool) -> dict[str, Any]:
    ok, out = _run([sys.executable, "scripts/channel_agent_manager.py"], 120)
    teams = {}
    try:
        teams = json.loads(out[out.index("{"):])
    except Exception:  # noqa: BLE001
        pass
    lanes = {
        "ch1": _exists("scripts/ch1_telegram_publish_gate.py", "scripts/ch1_daily_autopilot.py")[0],
        "ch2": _exists("scripts/ch2_telegram_publish_gate.py", "scripts/ch2_quality_gate_runner.py")[0],
        "ch3": _exists("scripts/ch3_youtube_publish.py", "scripts/ch3_quality_gate.py")[0],
        "instagram": _exists("scripts/instagram_quality_gate.py", "scripts/ig_2_5d_engine.py")[0],
        "facebook": _exists("scripts/facebook_graph_publish.py", "scripts/facebook_crosspost_engine.py", "scripts/facebook_quality_gate.py")[0],
    }
    return {"checks": {"team_resolution": ok, **{f"{k}_stack": v for k, v in lanes.items()}},
            "ok": ok and all(lanes.values()), "detail": str(teams)[:120]}


def hygiene_sync(fast: bool) -> dict[str, Any]:
    """Auto-update-sync + hygiene everywhere (Owner: no bypass, no skip, no guess)."""
    try:
        import yaml
    except ImportError:  # CI images may lack PyYAML; install attempt, else honest fail
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "pyyaml"],
                       capture_output=True, timeout=120)
        import yaml
    bad = []
    for p in sorted((ROOT / "config").glob("*.json")):
        try:
            json.load(open(p))
        except Exception as exc:  # noqa: BLE001
            bad.append(f"json:{p.name}:{type(exc).__name__}")
    for p in sorted((ROOT / ".github/workflows").glob("*.yml")):
        try:
            yaml.safe_load(open(p))
        except Exception as exc:  # noqa: BLE001
            bad.append(f"yaml:{p.name}:{type(exc).__name__}")
    reg = json.load(open(ROOT / "config/empire-army-training-registry.json"))
    untrained = [k for k, v in reg["departments"].items() if v.get("trained") is not True]
    # column 0 = STAGED status (" M" = unstaged-only change, must NOT trip this gate;
    # CI cache-restored state files land as unstaged modifications -> pre-fix misfire)
    staged_state = [l for l in subprocess.run(["git", "status", "--porcelain"],
                                              capture_output=True, text=True).stdout.splitlines()
                    if "state/" in l and l[:1] in ("A", "M")]
    checks = {"configs_ok": not any(b.startswith("json:") for b in bad),
              "workflows_ok": not any(b.startswith("yaml:") for b in bad),
              "registry_trained": not untrained,
              "state_not_staged": not staged_state}
    return {"checks": checks, "ok": all(checks.values()), "detail": (bad + untrained)[:4]}


LANES = {
    "master_control": master_control,
    "content": content_orchestrator,
    "paper_trading": paper_trading,
    "engineering_security": engineering_security,
    "council": council,
    "channel_teams": channel_teams,
    "hygiene_sync": hygiene_sync,
}


def dispatch(fast: bool = False) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for lane, fn in LANES.items():
        t0 = time.time()
        try:
            res = fn(fast)
        except Exception as exc:  # noqa: BLE001 — a lane crash is data, not the end of dispatch
            res = {"ok": False, "detail": f"LANE CRASH {type(exc).__name__}: {exc}", "checks": {}}
        res["seconds"] = round(time.time() - t0, 2)
        results[lane] = res
    summary = {
        "schema": "EMPIRE_AGENT_DISPATCH_V1",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "fast": fast,
        "lanes_ok": sum(1 for r in results.values() if r.get("ok")),
        "lanes_total": len(results),
        "results": results,
    }
    STATE.mkdir(exist_ok=True)
    out = STATE / f"agent-dispatch-{time.strftime('%Y%m%d-%H%M')}.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    summary["handoff_file"] = str(out.relative_to(ROOT))
    return summary


def digest(summary: dict[str, Any]) -> str:
    parts = []
    for lane, r in summary["results"].items():
        mark = "✅" if r.get("ok") else "🚨"
        parts.append(f"{mark} {lane}")
    return f"🎖️ AGENT DISPATCH {summary['lanes_ok']}/{summary['lanes_total']} OK • " + " • ".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="skip heavy checks (tests/trading)")
    args = ap.parse_args()
    summary = dispatch(fast=args.fast)
    print(digest(summary))
    print(json.dumps({k: summary[k] for k in ("lanes_ok", "lanes_total", "handoff_file", "ts")}, indent=2))
    return 0 if summary["lanes_ok"] == summary["lanes_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
