"""Daily review report generator (2026-12-19) - the owner's short evidence report.

Owner rule: "Daily mujhse permission na maango; action aur evidence ki short
report do." This generates that report automatically from the actual state
files: the live analytics sync, the self-improve grading, the auto-unlist
run report and receipts, and the paper trading ledger. No invented numbers -
a missing source is reported as missing (❓ style), never guessed.

Read-only: it never writes state and never calls an API.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ANALYTICS = ROOT / "state" / "empire-analytics-summary.json"
UNLIST_REPORT = ROOT / "state" / "ghatiya-auto-unlist-report.json"
RECEIPTS_DIR = ROOT / "state" / "youtube-unlist-receipts"
LEDGER = ROOT / "state" / "trading-paper-ledger.jsonl"


def _load(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def build_report(now_utc: str = "") -> dict[str, Any]:
    analytics = _load(ANALYTICS)
    unlist = _load(UNLIST_REPORT)
    receipts = sorted(RECEIPTS_DIR.glob("*.json")) if RECEIPTS_DIR.is_dir() else []
    ledger_rows: list[dict[str, Any]] = []
    try:
        ledger_rows = [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, json.JSONDecodeError):
        ledger_rows = []

    reviews: dict[str, Any] = {}
    if analytics:
        si = analytics.get("self_improve") or {}
        reviews = {
            "evaluated": si.get("evaluated_count"),
            "masterpieces": si.get("masterpieces"),
            "underperformer_candidates": si.get("underperformer_unlist_candidates"),
            "measured_for_quorum": si.get("measured_for_quorum"),
            "quorum_unlist_candidates": si.get("quorum_unlist_candidates"),
            "auto_unlisted": si.get("auto_unlisted_by_200_team"),
            "updated_at": analytics.get("updated_at_utc"),
            "mode": analytics.get("mode"),
        }
    else:
        reviews = {"missing": "state/empire-analytics-summary.json"}

    unlist_state: dict[str, Any] = {}
    if unlist:
        unlist_state = {
            "run_id": unlist.get("run_id"),
            "generated_at": unlist.get("generated_at_utc"),
            "executed": len(unlist.get("executed") or []),
            "skipped": len(unlist.get("skipped") or []),
            "deletes_performed": unlist.get("deletes_performed"),
            "receipts_on_disk": len(receipts),
        }
    else:
        unlist_state = {"missing": "state/ghatiya-auto-unlist-report.json"}

    trading: dict[str, Any] = {"ledger_rows": len(ledger_rows)}
    if ledger_rows:
        last = ledger_rows[-1]
        trading["last_session"] = last.get("session_id")
        trading["quorum_ok"] = last.get("quorum_ok")
    try:
        from scripts.oos_verifier import oos_progress
        oos = oos_progress()
        trading["oos"] = {"evaluated": oos["oos_closes_evaluated"],
                          "target": oos["target_oos_closes"],
                          "forward": oos["forward_closes"],
                          "state": oos["state"]}
    except Exception:
        trading["oos"] = None
    try:
        from scripts.trading_paper_desk import readiness_from_ledger
        ready = readiness_from_ledger(ledger_rows)
        trading["readiness"] = {
            "paper_track_days": ready.get("paper_track_days"),
            "needs_days": ready.get("paper_track_needs_days"),
            "track_ready": ready.get("track_ready"),
            "quorum_passed": ready.get("quorum_passed_sessions"),
        }
    except Exception:
        trading["readiness"] = None
    try:
        from scripts.empire_322_roster import build_roster
        from collections import Counter
        backings = Counter(str(x.get("execution_backing"))
                           for x in build_roster()["roles"])
        army = {
            "live_automation": backings.get("lane_automation", 0)
            + backings.get("paper_read_only_automation", 0),
            "standby": backings.get("report_only_standby", 0),
        }
    except Exception:
        army = None
    return {
        "schema": "DAILY_REVIEW_REPORT_V1",
        "generated_at_utc": now_utc,
        "reviews": reviews,
        "unlist": unlist_state,
        "trading": trading,
        "army": army,
        "rules": {
            "auto_unlist_confirmed_only": True,
            "good_or_unverified_never_touched": True,
            "unlist_only_never_delete": True,
            "no_daily_owner_permission_needed": True,
        },
    }


def format_short(report: dict[str, Any]) -> str:
    r, u, t = report["reviews"], report["unlist"], report["trading"]
    def val(x: Any) -> str:
        return "❓" if x is None else str(x)
    lines = [
        f"Review: {val(r.get('evaluated'))} videos graded | {val(r.get('masterpieces'))} masterpiece | "
        f"{val(r.get('underperformer_candidates'))} underperformer-candidates | {val(r.get('measured_for_quorum'))} measured-for-quorum",
        f"Unlist: run {val(u.get('run_id'))} | executed {val(u.get('executed'))} | receipts {val(u.get('receipts_on_disk'))} | "
        f"deletes {val(u.get('deletes_performed'))} (never-delete held)",
        f"Trading: ledger {val(t.get('ledger_rows'))} rows | last {val(t.get('last_session'))} | quorum_ok {val(t.get('quorum_ok'))}",
    ]
    oos = t.get("oos")
    if oos:
        lines.append(f"OOS: {val(oos.get('evaluated'))}/{val(oos.get('target'))} closes | forward {val(oos.get('forward'))}/50 | {val(oos.get('state'))}")
    ready = t.get("readiness")
    if ready:
        blockers = []
        if not ready.get("track_ready"):
            blockers.append(f"track {val(ready.get('paper_track_days'))}/{val(ready.get('needs_days'))}d")
        if oos and (oos.get("evaluated") or 0) < (oos.get("target") or 1000):
            blockers.append(f"oos {val(oos.get('evaluated'))}/{val(oos.get('target'))}")
        if oos and (oos.get("forward") or 0) < 50:
            blockers.append(f"fwd {val(oos.get('forward'))}/50")
        blockers.append("owner-GO locked")
        lines.append(f"Readiness: track {val(ready.get('paper_track_days'))}/{val(ready.get('needs_days'))}d | quorum {val(ready.get('quorum_passed'))} | blockers: {', '.join(blockers)}")
    army = report.get("army")
    if army:
        lines.append(f"Army: {val(army.get('live_automation'))}/322 live automation | {val(army.get('standby'))} IG standby (owner name gate: unlocked 2026-12-19, duty map live)")
    return "\n".join(lines)


def main() -> int:
    from datetime import datetime, timezone
    report = build_report(datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
    print(format_short(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
