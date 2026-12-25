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
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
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


def _pytest_check(module: str) -> tuple[bool, int, str]:
    ok, out = _run([sys.executable, "-m", "pytest", "-q", "--no-header",
                    f"tests/test_{module}.py"], 180)
    match = re.search(r"(\d+) passed", out)
    passed = int(match.group(1)) if match else 0
    return ok and passed > 0, passed, out[-200:]


# ---- orchestrator duties (real checks only) --------------------------------
def master_control(fast: bool) -> dict[str, Any]:
    ok1, o1 = _run([sys.executable, "scripts/empire_coverage_verifier.py"], 180)
    cov = {}
    try:
        cov = json.loads(o1[o1.index("{"):])
    except Exception:  # noqa: BLE001
        pass
    status_ok, status_output = _run(["git", "status", "--porcelain"], 30)
    clean = status_ok and not status_output.strip()
    return {"checks": {"coverage": cov.get("covered"), "coverage_ok": cov.get("ok"),
                        "git_status_available": status_ok, "worktree_clean": clean},
            "ok": bool(cov.get("ok")) and status_ok, "detail": o1[-120:]}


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
    topic_path = ROOT / "config/instagram-topic-bank.json"
    try:
        topics = json.loads(topic_path.read_text(encoding="utf-8")).get("topics", [])
    except (OSError, ValueError, TypeError):
        topics = []
    investigator_ok, investigator_passed, investigator_detail = _pytest_check("empire_mistake_ledger")
    executioner_ok, executioner_passed, executioner_detail = _pytest_check("owner_publish_lock")
    checks = {
        "principle_thinker_policy_present": all(k in text for k in ("BANS", "HIERARCHY", "NON-NEGOTIABLES")),
        "expansionist_topic_bank_valid": isinstance(topics, list) and len(topics) >= 37,
        "outsider_policy_present": "slideshow" in text and "Wikimedia" in text,
        "failure_investigator_tests_passed": investigator_ok,
        "failure_investigator_tests_count": investigator_passed,
        "executioner_refusal_tests_passed": executioner_ok,
        "executioner_tests_count": executioner_passed,
    }
    details = "; ".join(x for x in (investigator_detail, executioner_detail) if x)
    return {"checks": checks, "ok": all(
        value for key, value in checks.items() if key.endswith("_passed") or key.endswith("_valid") or key.endswith("_present")
    ), "detail": details}


# ---- channel teams --------------------------------------------------------
def _ch3_agent_review_recorded(root: Path, draft_path: Path) -> bool:
    """True only when a hash-bound AI-agent source review exists for this draft.

    The review record (state/ch3-agent-source-review.json) is agent-side
    evidence: the cited live source was fetched and compared by hand. It
    never sets fact_accuracy_verified (the CH3 gates keep it false by
    design) and never replaces the pending human independent review.
    Binding is the draft byte hash — the same binding as the fetch
    receipt — so a regenerated daily draft invalidates the old review.
    """
    try:
        review = json.loads(
            (root / "state" / "ch3-agent-source-review.json").read_text(encoding="utf-8"))
        if not isinstance(review, dict):
            return False
        if review.get("schema") != "CH3_AGENT_SOURCE_REVIEW_V1":
            return False
        if review.get("verdict") != "SUPPORTED_BY_LIVE_SOURCE":
            return False
        if review.get("reviewer_type") != "AI_AGENT":
            return False
        if review.get("publish_authorized") is not False:
            return False
        if review.get("draft_sha256") != hashlib.sha256(draft_path.read_bytes()).hexdigest():
            return False
        reviewed = datetime.fromisoformat(
            str(review.get("reviewed_at_utc", "")).replace("Z", "+00:00"))
        if reviewed.tzinfo is None:
            return False
        age = datetime.now(timezone.utc) - reviewed.astimezone(timezone.utc)
        return timedelta(minutes=-5) <= age <= timedelta(days=30)
    except (OSError, ValueError, TypeError):
        return False


def ch3_feed_wiring(root: Path = ROOT) -> dict[str, Any]:
    """Check structural wiring plus a recent, exact-draft-bound workflow receipt."""
    try:
        feed_source = (root / "scripts" / "ch3_live_feed.py").read_text(encoding="utf-8")
        workflow = (root / ".github" / "workflows" / "ch3-daily-produce.yml").read_text(encoding="utf-8")
    except OSError:
        return {"code_present": False, "workflow_invokes_feed": False,
                "live_fetch_verified": False, "agent_source_review_recorded": False,
                "receipt_failures": ["feed code/workflow missing"]}
    code_present = "LIVE_FEEDS:" in feed_source and "def fetch_live_items(" in feed_source
    workflow_invokes = all(token in workflow for token in (
        "scripts/ch3_live_feed.py", "scripts/ch3_live_fetch_receipt.py",
        "state/ch3-live-fetch-verification.json",
    ))
    receipt_path = root / "state" / "ch3-live-fetch-verification.json"
    draft_path = root / "ch3" / "production" / "daily" / "CH3-DAILY-LATEST.json"
    try:
        root_text = str(root)
        if root_text not in sys.path:
            sys.path.insert(0, root_text)
        from scripts.ch3_live_fetch_receipt import validate_receipt
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        verification = validate_receipt(receipt, draft_path)
    except (OSError, ValueError, TypeError):
        verification = {"ok": False, "failures": ["fresh workflow fetch receipt missing/invalid"]}
    return {"code_present": code_present, "workflow_invokes_feed": workflow_invokes,
            "live_fetch_verified": verification.get("ok") is True,
            "agent_source_review_recorded": _ch3_agent_review_recorded(root, draft_path),
            "receipt_failures": verification.get("failures", [])}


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
    # Agent/team wiring is not production proof. Join it to the freshest
    # production-readiness evidence and carry each channel's real blocked state
    # and blocker into the handoff rather than letting a code-path PASS imply
    # that an account is operational or authorized to publish.
    production: dict[str, Any] = {}
    production_fresh = False
    readiness_path = STATE / "production-readiness.json"
    try:
        readiness = json.loads(readiness_path.read_text(encoding="utf-8"))
        from datetime import datetime, timezone
        stamp = datetime.fromisoformat(str(readiness.get("generated_at_utc", "")).replace("Z", "+00:00"))
        age_seconds = (datetime.now(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()
        production_fresh = 0 <= age_seconds <= 24 * 60 * 60
        aliases = {"CH1": "ch1", "CH2": "ch2", "CH3": "ch3",
                   "FACEBOOK": "facebook", "INSTAGRAM": "instagram"}
        for lane in readiness.get("lanes", []):
            key = str(lane.get("lane", "")).upper()
            if key in aliases:
                production[aliases[key]] = {
                    "state": lane.get("live_state", "UNKNOWN"),
                    "publish_authorized": lane.get("publish_authorized") is True,
                    "blocker": lane.get("blocker") or "",
                }
    except (OSError, ValueError, TypeError, AttributeError):
        production = {}
    feed_wiring = ch3_feed_wiring(ROOT)
    ch3_row = production.get("ch3")
    if isinstance(ch3_row, dict):
        ch3_row["research_feed_wiring"] = feed_wiring
        if (feed_wiring["code_present"] and feed_wiring["workflow_invokes_feed"]
                and "no live research feed wired" in str(ch3_row.get("blocker", ""))):
            if feed_wiring["live_fetch_verified"]:
                if feed_wiring.get("agent_source_review_recorded"):
                    ch3_row["blocker"] = (
                        "live fetch verified; agent source review recorded vs live "
                        "source, human independent review + publish GO pending"
                    )
                else:
                    ch3_row["blocker"] = (
                        "fresh workflow fetch and citation coverage verified; independent "
                        "source truth review remains unverified"
                    )
            else:
                ch3_row["blocker"] = (
                    "feed code + scheduled workflow are wired; fresh fetch receipt "
                    "missing/invalid and independent source/fact-check remain unverified"
                )
    required_channels = {"ch1", "ch2", "ch3", "facebook", "instagram"}
    production_complete = production_fresh and required_channels <= production.keys()
    checks = {"team_resolution": ok, **{f"{k}_stack": v for k, v in lanes.items()},
              "ch3_feed_code_present": feed_wiring["code_present"],
              "ch3_feed_workflow_invokes": feed_wiring["workflow_invokes_feed"],
              "ch3_live_fetch_verified": feed_wiring["live_fetch_verified"],
              "production_snapshot_fresh": production_fresh,
              "all_five_production_states_present": production_complete}
    return {"checks": checks,
            "ok": ok and all(lanes.values()) and production_complete
                 and feed_wiring["code_present"] and feed_wiring["workflow_invokes_feed"],
            "production_status": production, "detail": str(teams)[:120]}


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
        "execution_scope": "LOCAL_CONTROL_CHECKS_NOT_INDEPENDENT_AGENT_EXECUTION",
        "agent_workers_verified": 0,
        "lanes_ok": sum(1 for r in results.values() if r.get("ok")),
        "lanes_total": len(results),
        "results": results,
    }
    STATE.mkdir(exist_ok=True)
    # Handoffs are immutable history: minute-resolution names could overwrite
    # one another during retries or concurrent One Roof dispatches. Include a
    # nanosecond nonce so parallel runs never share a handoff path.
    out = STATE / (
        f"agent-dispatch-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}.json"
    )
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    summary["handoff_file"] = str(out.relative_to(ROOT))
    return summary


def digest(summary: dict[str, Any]) -> str:
    parts = []
    for lane, r in summary["results"].items():
        mark = "✅" if r.get("ok") else "🚨"
        parts.append(f"{mark} {lane}")
    prod = summary.get("results", {}).get("channel_teams", {}).get("production_status", {})
    blocked = [name for name, row in prod.items()
               if row.get("state") in {"BLOCKED_OPERATIONAL", "BLOCKED_PRODUCTION_NOT_READY",
                                        "BLOCKED_PUBLISHER_BINDING_OR_AUTHORIZATION",
                                        "OWNER_PROTECTED_STATUS_ONLY"}
               or row.get("publish_authorized") is not True]
    suffix = " • ⚠️ account production blocked: " + ", ".join(sorted(blocked)) if blocked else ""
    return f"🛡️ EMPIRE CONTROL DISPATCH {summary['lanes_ok']}/{summary['lanes_total']} checks • " + " • ".join(parts) + suffix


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
