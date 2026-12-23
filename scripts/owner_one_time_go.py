#!/usr/bin/env python3
"""May the owner be asked for his one GO yet?

Owner direction, 2026-12-23: one GO, once, only when the whole setup is proven
ready and running. This script turns "ready" into checks on real evidence and
writes the answer. Until every check is true, no part of the empire may mention
a GO to him. It records and reports; it opens no lock.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RECORD = "config/owner-one-time-go.json"
OUT = "state/owner-go-readiness.json"
LIMITS = ("publish", "money", "delete")
ALWAYS_ON = ("ORCHESTRATOR", "WATCHDOG", "SNAPSHOT", "KEEPALIVE", "AUTO-OPS")
MAX_SILENCE_HOURS = 3.0
VIDEO_LANES = ("ch1", "ch1_short", "ch2", "ch3", "instagram", "facebook")
MAX_AGE = timedelta(hours=36)


def _load(root: Path, rel: str) -> dict[str, Any]:
    try:
        doc = json.loads((root / rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _fresh(doc: dict[str, Any], key: str, now: datetime) -> bool:
    try:
        return timedelta(0) <= now - datetime.fromisoformat(str(doc[key])) <= MAX_AGE
    except (KeyError, ValueError, TypeError):
        return False


def record_state(record: dict[str, Any]) -> str:
    """A GO without a date, his words and written limits is not a GO."""
    if record.get("schema") != "OWNER_ONE_TIME_GO_V1" or record.get("status") not in ("NOT_GIVEN", "GIVEN"):
        return "INVALID"
    if record["status"] == "NOT_GIVEN":
        return "NOT_GIVEN"
    limits = record.get("limits") if isinstance(record.get("limits"), dict) else {}
    complete = record.get("given_at_utc") and record.get("owner_words") and all(limits.get(k) for k in LIMITS)
    return "GIVEN" if complete else "INVALID"


def evaluate(root: Path = ROOT, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    beat, gates, videos, brain, tokens, lock = (
        _load(root, f) for f in ("state/workflow-heartbeat.json", "state/empire-gate-sweep.json",
                                 "state/av-auto-review.json", "state/ai-brain-proof.json",
                                 "state/token-lifecycle-status.json", "config/owner-publish-lock.json"))
    lanes = {r["lane"]: r for r in beat.get("lanes", [])} if _fresh(beat, "run_history_checked_at_utc", now) else {}
    dead = [f"{n}={r['status']}" for n, r in lanes.items() if r["status"] != "LIVE" and n != "CH1-publish"]
    silent = [f"{n}={(lanes.get(n) or {}).get('longest_silence_24h_hours', '?')}h" for n in ALWAYS_ON
              if not isinstance((lanes.get(n) or {}).get("longest_silence_24h_hours"), (int, float))
              or lanes[n]["longest_silence_24h_hours"] > MAX_SILENCE_HOURS]
    failover = brain.get("failover") or {}
    red = [r["gate"] for r in gates.get("rows", []) if r["verdict"] in ("FAIL", "UNWIRED")]
    latest = videos.get("latest") or {}
    unseen = [f"{n}={(latest.get(n) or {}).get('views_passed', 'no review')}" for n in VIDEO_LANES
              if (latest.get(n) or {}).get("views_passed") != 5]
    ungated = [f"{n}={(latest.get(n) or {}).get('gates_passed', 'no review')}" for n in VIDEO_LANES
               if (latest.get(n) or {}).get("gates_passed") != 5]
    checks = {
        "orchestrator_and_every_lane_live": (bool(lanes) and not dead, dead or "heartbeat missing or old"),
        "always_on_lanes_silent_under_3h": (bool(lanes) and not silent, silent),
        "two_free_ai_providers_answered": (_fresh(brain, "observed_at_utc", now) and failover.get("proven") is True,
                                           f"answering: {failover.get('answering') or 'not measured'}"),
        "every_gate_passes": (_fresh(gates, "generated_at_utc", now) and gates.get("all_pass") is True,
                              red or "gate sweep missing or old"),
        "five_av_reviews_pass_on_every_lane": (not unseen, unseen),
        "five_quality_gates_pass_on_every_lane": (not ungated, ungated),
        "every_login_healthy": (bool(tokens.get("configured_count"))
                                and tokens.get("healthy_count") == tokens.get("configured_count"),
                                f"{tokens.get('healthy_count')}/{tokens.get('configured_count')}"),
        "publish_lock_still_closed": (lock.get("state") == "LOCKED", lock.get("state") or "unreadable"),
    }
    record = record_state(_load(root, RECORD))
    ready = all(ok for ok, _ in checks.values())
    return {
        "schema": "OWNER_GO_READINESS_V1",
        "checked_at_utc": now.isoformat(timespec="seconds"),
        "go_record": record,
        "ready": ready,
        "may_ask_owner": ready and record == "NOT_GIVEN",
        "passed": sum(ok for ok, _ in checks.values()), "total": len(checks),
        "checks": {name: {"ok": ok, "open": [] if ok else why} for name, (ok, why) in checks.items()},
        "truth": "Free runners are best-effort, so ready means schedule, heartbeat, catch-up and fallback were all "
                 "seen working, not that an outage is impossible. This file opens no lock.",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--notify", action="store_true", help="tell the owner once, when he may be asked")
    args = ap.parse_args()
    old = _load(ROOT, OUT)
    report = evaluate()
    report["owner_told_at_utc"] = old.get("owner_told_at_utc")
    if args.notify and report["may_ask_owner"] and not report["owner_told_at_utc"]:
        sent = subprocess.run(
            [sys.executable, str(ROOT / "scripts/empire_event_notifier.py"), "--lane", "ONE ROOF",
             "--event", "Setup ready for the one-time GO", "--status", "OK", "--summary",
             "Setup ready hai aur chal raha hai, saboot repo mein hai. Ab aapka ek GO chahiye: publish, money, delete ki limit ke saath."],
            cwd=ROOT, capture_output=True, text=True, timeout=120)
        try:
            if (json.loads(sent.stdout).get("telegram") or {}).get("sent"):
                report["owner_told_at_utc"] = report["checked_at_utc"]
        except ValueError:
            pass
    (ROOT / OUT).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"ready={report['ready']} may_ask_owner={report['may_ask_owner']} {report['passed']}/{report['total']}")
    for name, row in report["checks"].items():
        print(f"  {'OK  ' if row['ok'] else 'OPEN'} {name} {'' if row['ok'] else row['open']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
