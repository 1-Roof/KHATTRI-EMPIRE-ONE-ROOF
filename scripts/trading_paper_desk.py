"""Market session recorder (generic public surface).

This module is the PUBLIC, generic half of the empire's market-session
tracking. It records dated paper-mode session receipts against public market
data and keeps an honest day counter. It deliberately contains NO strategy,
NO position rules, NO parameters, and NO owner specifics.

The full trading canon (strategy, guards, gates, parameters) lives ONLY in
the owner's private stores (Drive / Dropbox) and is never published. Real
money is impossible from this repository: no order path exists here and no
credentials may ever be stored in it.

Public/Private policy: docs/PUBLIC-REPO-SECURITY-POSTURE.md
"""

from __future__ import annotations

from typing import Any

SCHEMA = "TRADING_PAPER_SESSION_V1"
PAPER_SESSION_SCHEMA = SCHEMA
PAPER_LEDGER_PATH = "state/trading-paper-ledger.jsonl"
REAL_MONEY_ORDER_PATH_EXISTS = False

# One-time, generic framing only. The real readiness gate (owner GO, private
# checklist) lives in the private canon; this counter is raw evidence.
SESSION_MODES = ("forward", "historical")
TRACK_NEED_DAYS = 14

HONESTY = (
    "paper-mode receipt of a market snapshot; not a research signal and not "
    "evidence of profit"
)


def run_paper_session(*, session_id: str, ts_utc: str, mode: str,
                      data_source: str,
                      snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Record one paper-mode market session receipt. Fail-closed on bad data.

    The receipt captures what the market looked like and that a session was
    run. It makes no predictions, takes no positions, and places no orders.
    """
    if mode not in SESSION_MODES:
        raise ValueError("mode must be forward or historical")
    feed_ok = isinstance(snapshot, dict) and data_source not in ("", "no_feed")
    clean_snapshot: dict[str, Any] | None = None
    if feed_ok:
        try:
            clean_snapshot = {
                "symbol": str(snapshot.get("symbol", "")),
                "mark_price": float(snapshot["mark_price"]),
                "spot_price": float(snapshot["spot_price"]),
                "mark_change_24h_pct": float(snapshot["mark_change_24h_pct"]),
                "volume": float(snapshot["volume"]),
            }
            if clean_snapshot["mark_price"] <= 0 or clean_snapshot["spot_price"] <= 0:
                clean_snapshot, feed_ok = None, False
        except (KeyError, TypeError, ValueError):
            clean_snapshot, feed_ok = None, False
    return {
        "schema": SCHEMA,
        "session_id": session_id,
        "ts_utc": ts_utc,
        "mode": mode,
        "data_source": data_source,
        "feed_ok": feed_ok,
        "snapshot": clean_snapshot,
        "real_money_order_path_exists": REAL_MONEY_ORDER_PATH_EXISTS,
        "honesty": HONESTY,
    }


def append_session_ledger(receipt: dict[str, Any],
                          path: str = PAPER_LEDGER_PATH) -> str:
    """Append one session receipt as a JSONL line; return the line written."""
    import json as _json
    import os as _os
    line = _json.dumps(receipt, sort_keys=True, default=str)
    _os.makedirs(_os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    return line


def read_session_ledger(path: str = PAPER_LEDGER_PATH) -> list[dict[str, Any]]:
    """Read every session receipt from the ledger. Malformed lines are
    dropped and counted by readiness_from_ledger's integrity fields."""
    import json as _json
    receipts, malformed = [], 0
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    receipts.append(_json.loads(line))
                except ValueError:
                    malformed += 1
    except FileNotFoundError:
        return []
    for r in receipts:
        r.setdefault("_malformed_lines_dropped", malformed)
    return receipts


def readiness_from_ledger(receipts: list[dict[str, Any]]) -> dict[str, Any]:
    """Honest day counters from the session ledger.

    paper_track_days counts DISTINCT UTC dates that have a forward-mode
    session WITH real feed data. Historical sessions and no-feed sessions
    never advance it. The private readiness gate consumes these counters.
    """
    forward_days, feedless, historical = set(), 0, 0
    for r in receipts:
        if not isinstance(r, dict):
            continue
        day = str(r.get("ts_utc", ""))[:10]
        if r.get("mode") == "historical":
            historical += 1
            continue
        if r.get("feed_ok") is True and day:
            forward_days.add(day)
        else:
            feedless += 1
    return {
        "schema": SCHEMA,
        "ledger_type": "paper_track_counters",
        "paper_track_days": len(forward_days),
        "paper_track_needs_days": TRACK_NEED_DAYS,
        "forward_sessions_with_feed": sum(1 for r in receipts
                                          if isinstance(r, dict)
                                          and r.get("mode") == "forward"
                                          and r.get("feed_ok") is True),
        "feedless_sessions": feedless,
        "historical_sessions": historical,
        "track_ready": len(forward_days) >= TRACK_NEED_DAYS,
    }
