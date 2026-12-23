"""One-shot GO-readiness alert for the paper track (2026-12-19).

Owner spec: "jab real money ke liye sab done ho toh khud bata dena Telegram
pe" -- when the 14-day paper track completes, a distinct READY alert must go
out ONCE, separate from the daily status ping.

Generic and fail-closed:
- reads the session ledger and the honest readiness counters;
- alerts only when track_ready is True (the counter refuses to count no-feed
  or historical sessions -- no shortcuts);
- fires at most once per alert date file (telegram-event-dedup plus this
  file keep double-fires harmless);
- never touches the real-money lock: this script only reports readiness, it
  cannot and does not unlock anything.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "state" / "trading-paper-ledger.jsonl"
ALERT_FLAG = ROOT / "state" / "trading-ready-alert.json"
GO_READINESS = ROOT / "state" / "owner-go-readiness.json"

sys.path.insert(0, str(ROOT))
from scripts.trading_paper_desk import (  # noqa: E402
    read_session_ledger,
    readiness_from_ledger,
)


def ready_alert_state(receipts, already_alerted: bool) -> dict:
    """Pure decision: should the one-shot READY alert fire now?"""
    counters = readiness_from_ledger(receipts)
    should = bool(counters.get("track_ready")) and not already_alerted
    summary = (
        "TRADING PAPER TRACK COMPLETE: %s/%s verified days. "
        "Readiness evidence complete. Real-money switch = owner ka ek "
        "GO, uski likhi limit ke andar. Is alert ka matlab GO nahi - sirf readiness puri hui."
        % (counters.get("paper_track_days"), counters.get("paper_track_needs_days"))
    )
    assert not any(ch in summary for ch in "_*`["), "markdown specials in summary"
    return {"should_alert": should, "counters": counters, "summary": summary}


def owner_may_be_asked() -> bool:
    """Owner direction 2026-12-23: one GO only, not mentioned before setup is proven ready."""
    try:
        return json.loads(GO_READINESS.read_text(encoding="utf-8")).get("may_ask_owner") is True
    except (OSError, ValueError, AttributeError):
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--send", action="store_true",
                    help="actually call scripts/empire_event_notifier.py")
    args = ap.parse_args()

    already = False
    if ALERT_FLAG.is_file():
        try:
            already = bool(json.loads(ALERT_FLAG.read_text()).get("alerted"))
        except Exception:
            already = False

    verdict = ready_alert_state(read_session_ledger(str(LEDGER)), already)
    print(json.dumps(verdict, default=str))
    if not verdict["should_alert"] or args.dry_run or not args.send or not owner_may_be_asked():
        return 0

    import subprocess
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "empire_event_notifier.py"),
         "--lane", "TRADING PAPER", "--event", "TRADING READY FOR GO",
         "--summary", verdict["summary"], "--status", "OK", "--force"],
        capture_output=True, text=True, timeout=90)
    print((proc.stdout or proc.stderr)[-1200:])
    sent = False
    try:
        res = json.loads(proc.stdout)
        sent = proc.returncode == 0 and bool((res.get("telegram") or {}).get("sent"))
    except Exception:
        sent = False
    if sent:
        ALERT_FLAG.write_text(json.dumps({
            "schema": "TRADING_READY_ALERT_V1",
            "alerted": True,
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }))
    return 0 if sent else 1


if __name__ == "__main__":
    raise SystemExit(main())
