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

from datetime import datetime, timezone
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
                      snapshot: dict[str, Any] | None,
                      vote_summary: dict[str, Any] | None = None,
                      candidates_rejected: int | None = None,
                      doubling_milestone: int | None = None) -> dict[str, Any]:
    """Record one paper-mode market session receipt. Fail-closed on bad data.

    The receipt captures what the market looked like and that a session was
    run. It makes no predictions, takes no positions, and places no orders.

    Optional skill-bar counters (all generic tallies, no strategy values):
    - vote_summary: {"agents_total", "agents_approve", "quorum_threshold",
      "risk_veto"} from whatever private council produced the session.
      quorum_ok is computed here and is fail-closed: missing, malformed or
      vetoed summaries record quorum_ok=False (unknown never counts as pass).
    - candidates_rejected: how many candidates died at the gates this session.
    - doubling_milestone: which doubling step the paper equity sits at
      (the private session runner computes it; this desk only tallies).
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
    quorum_ok = False
    clean_votes: dict[str, Any] | None = None
    if isinstance(vote_summary, dict):
        try:
            total = int(vote_summary["agents_total"])
            approve = int(vote_summary["agents_approve"])
            threshold = int(vote_summary["quorum_threshold"])
            veto = bool(vote_summary.get("risk_veto", False))
            valid = (total > 0 and 0 <= approve <= total and 0 < threshold <= total)
            clean_votes = {
                "agents_total": total, "agents_approve": approve,
                "quorum_threshold": threshold, "risk_veto": veto,
            }
            quorum_ok = bool(valid and not veto and approve >= threshold)
        except (KeyError, TypeError, ValueError):
            clean_votes, quorum_ok = None, False
    clean_rejected: int | None = None
    if isinstance(candidates_rejected, int) and not isinstance(candidates_rejected, bool) and candidates_rejected >= 0:
        clean_rejected = candidates_rejected
    clean_milestone: int | None = None
    if isinstance(doubling_milestone, int) and not isinstance(doubling_milestone, bool) and doubling_milestone >= 0:
        clean_milestone = doubling_milestone
    return {
        "schema": SCHEMA,
        "session_id": session_id,
        "ts_utc": ts_utc,
        "mode": mode,
        "data_source": data_source,
        "feed_ok": feed_ok,
        "snapshot": clean_snapshot,
        "vote_summary": clean_votes,
        "quorum_ok": quorum_ok,
        "candidates_rejected": clean_rejected,
        "doubling_milestone": clean_milestone,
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


def needs_session_today(rows: list[dict[str, Any]],
                        now: datetime | None = None) -> bool:
    """True when today (UTC) has no SUCCESSFUL forward session yet.

    Feedless receipts do not block a retry: a dead feed at one tick must not
    cost the day its honest track record. The readiness counter only counts
    days with real feed data, and this guard keeps retries open until one
    lands. Deterministic and pure for tests; the auto-ops workflow calls it
    instead of any wall-clock window (GitHub cron throttling drifts 4-5h, so
    a fixed hour window can silently skip whole days).
    """
    now = now or datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    for r in rows:
        if (isinstance(r, dict)
                and str(r.get("ts_utc", ""))[:10] == today
                and r.get("feed_ok") is True):
            return False
    return True


def readiness_from_ledger(receipts: list[dict[str, Any]]) -> dict[str, Any]:
    """Honest day counters from the session ledger.

    paper_track_days counts DISTINCT UTC dates that have a forward-mode
    session WITH real feed data. Historical sessions and no-feed sessions
    never advance it. The private readiness gate consumes these counters.
    """
    forward_days, feedless, historical = set(), 0, 0
    quorum_passed, veto_blocks, rejected_total, max_milestone = 0, 0, 0, 0
    for r in receipts:
        if not isinstance(r, dict):
            continue
        day = str(r.get("ts_utc", ""))[:10]
        if r.get("quorum_ok") is True:
            quorum_passed += 1
        votes = r.get("vote_summary")
        if isinstance(votes, dict) and votes.get("risk_veto") is True:
            veto_blocks += 1
        if isinstance(r.get("candidates_rejected"), int):
            rejected_total += r["candidates_rejected"]
        if isinstance(r.get("doubling_milestone"), int) and r["doubling_milestone"] > max_milestone:
            max_milestone = r["doubling_milestone"]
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
        "quorum_passed_sessions": quorum_passed,
        "risk_veto_blocks": veto_blocks,
        "candidates_rejected_total": rejected_total,
        "max_doubling_milestone": max_milestone,
        "track_ready": len(forward_days) >= TRACK_NEED_DAYS,
    }
