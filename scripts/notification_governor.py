#!/usr/bin/env python3
"""Notification Governor — OWNER RULE (2026-12-19): no notification spam!

Policy:
  * Routine OK/status pings -> THROTTLED to one send per 30 minutes per channel
    (extras are buffered and ride out inside the next send as a mini-digest).
  * IMPORTANT / "majedar" events (errors, blocks, owner-approvals, publish,
    money/monetization, milestones, strikes) -> sent IMMEDIATELY (bypass gap).

Every Telegram/Gmail transport in the empire calls `gate()` before sending.
Free, offline, state file persists on the runtime host.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = ROOT / "state" / "notification-governor.json"
MIN_GAP_SECONDS = int(os.environ.get("NOTIFICATION_MIN_GAP_SECONDS", str(30 * 60)))
BUFFER_MAX = 6

_IMPORTANT_RE = re.compile(
    r"(🚨|⚠️|❌|STRIKE|EXPIRED|URGENT|"
    r"action needed|GO needed|approval needed|owner action|"
    r"monetiz|revenue|payout|milestone|viral|breakthrough)",
    re.IGNORECASE,
)
_IMPORTANT_STATUS = {"ERROR", "FAIL", "FAILED", "BLOCKED", "HOLD", "WARN", "URGENT"}

# Fresh-state fallback (CI runs with no persisted state): routine pings may only
# leave during the first minutes of each 30-min slot -> max 2 routine sends per
# window even with zero shared state.
_SLOT_WINDOW_SECONDS = 5 * 60


def is_important(text: str, status: str = "") -> bool:
    if (status or "").strip().upper() in _IMPORTANT_STATUS:
        return True
    return bool(_IMPORTANT_RE.search(text or ""))


def _load() -> dict:
    try:
        doc = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(doc, dict):
            return doc
    except Exception:
        pass
    return {"channels": {}}


def _save(doc: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(STATE_PATH)


def gate(kind: str, text: str, status: str = "", now_ts: float | None = None) -> dict:
    """Decide what to do with one outgoing notification.

    Returns {"action": "send"|"buffer", "digest_prefix": str}.
    Caller sends `digest_prefix + text` when action == "send".
    """
    now = float(now_ts if now_ts is not None else time.time())
    doc = _load()
    ch = doc.setdefault("channels", {}).setdefault(
        kind, {"last_sent_ts": 0.0, "buffer": []}
    )
    important = is_important(text, status)
    gap_ok = (now - float(ch.get("last_sent_ts") or 0.0)) >= MIN_GAP_SECONDS
    fresh = float(ch.get("last_sent_ts") or 0.0) == 0.0
    # Fresh state (CI with no cache): routine pings only inside the slot window.
    if fresh and not important:
        gap_ok = (now % MIN_GAP_SECONDS) < _SLOT_WINDOW_SECONDS

    if important or gap_ok:
        buffered = list(ch.get("buffer") or [])
        ch["buffer"] = []
        ch["last_sent_ts"] = now
        _save(doc)
        prefix = ""
        if buffered:
            lines = "\n".join(f"• {b}" for b in buffered[-BUFFER_MAX:])
            prefix = f"📋 *Digest* ({len(buffered)} updates):\n{lines}\n\n"
        return {"action": "send", "digest_prefix": prefix, "important": important}

    # throttle: buffer this routine ping
    buf = list(ch.get("buffer") or [])
    short = (text or "").strip().replace("\n", " ")[:140]
    if short and short not in buf:
        buf.append(short)
    ch["buffer"] = buf[-BUFFER_MAX:]
    _save(doc)
    return {"action": "buffer", "digest_prefix": "", "important": False}


def policy_snapshot() -> dict:
    return {
        "min_gap_seconds": MIN_GAP_SECONDS,
        "buffer_max": BUFFER_MAX,
        "important_status": sorted(_IMPORTANT_STATUS),
        "state_path": str(STATE_PATH),
    }
