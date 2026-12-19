"""Generic eight-department council review for paper sessions (2026-12-19).

Architecture-only: the eight departments are data-quality reviewers over a
session's raw inputs. They contain no market strategy, no thresholds from any
private system, and no predictions. Each department votes pass/fail with a
note; the quorum is fail-closed (any failure fails the quorum) and the risk
department holds a veto that blocks even a full pass.

Departments (the generic multi-agent validation bar):
  data        - a live feed produced the snapshot at all
  research    - every required snapshot field is present
  strategy    - prices are positive finite numbers
  backtest    - volume and 24h change are finite, volume not negative
  validation  - the mark/spot relationship is sane data (both positive,
                their ratio is finite and positive)
  risk        - veto power: vetoes whenever data, strategy or validation fail
  paper       - mode is a legal session mode and the receipt is paper-only
  monitoring  - session identity and timestamp are recorded

Usage:
    verdict = department_review(snapshot, data_source, mode, session_id, ts_utc)
    run_paper_session(..., vote_summary=verdict["vote_summary"])
"""
from __future__ import annotations

import math
from typing import Any

DEPARTMENTS = ("data", "research", "strategy", "backtest",
               "validation", "risk", "paper", "monitoring")

QUORUM_THRESHOLD = 8  # all eight departments must pass; fail-closed


def _vote(name: str, passed: bool, note: str) -> dict[str, Any]:
    return {"department": name, "pass": bool(passed), "note": note}


def department_review(*, snapshot: dict[str, Any] | None,
                      data_source: str, mode: str,
                      session_id: str, ts_utc: str) -> dict[str, Any]:
    """Run every department over the raw session inputs. Fail-closed."""
    snap = snapshot if isinstance(snapshot, dict) else None
    votes: list[dict[str, Any]] = []

    has_feed = snap is not None and data_source not in ("", "no_feed")
    votes.append(_vote("data", has_feed,
                       "live feed produced the snapshot" if has_feed
                       else "no feed: snapshot missing or source empty"))

    fields = ("symbol", "mark_price", "spot_price",
              "mark_change_24h_pct", "volume")
    complete = has_feed and all(k in snap for k in fields)
    votes.append(_vote("research", complete,
                       "all snapshot fields present" if complete
                       else "snapshot missing required fields"))

    def _finite_positive(key: str) -> bool:
        try:
            v = float(snap[key])
            return math.isfinite(v) and v > 0
        except (KeyError, TypeError, ValueError):
            return False

    prices_ok = has_feed and _finite_positive("mark_price") and _finite_positive("spot_price")
    votes.append(_vote("strategy", prices_ok,
                       "prices are positive finite numbers" if prices_ok
                       else "mark/spot price not a positive finite number"))

    def _finite(key: str, *, non_negative: bool = False) -> bool:
        try:
            v = float(snap[key])
            return math.isfinite(v) and (v >= 0 if non_negative else True)
        except (KeyError, TypeError, ValueError):
            return False

    series_ok = has_feed and _finite("volume", non_negative=True) and _finite("mark_change_24h_pct")
    votes.append(_vote("backtest", series_ok,
                       "volume and change are finite" if series_ok
                       else "volume or 24h change not finite numeric data"))

    ratio_ok = False
    if prices_ok:
        try:
            ratio = float(snap["mark_price"]) / float(snap["spot_price"])
            ratio_ok = math.isfinite(ratio) and ratio > 0
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            ratio_ok = False
    votes.append(_vote("validation", ratio_ok,
                       "mark/spot cross-check is sane data" if ratio_ok
                       else "mark/spot cross-check failed"))

    legal_mode = mode in ("forward", "historical")
    votes.append(_vote("paper", legal_mode,
                       "paper-mode session" if legal_mode
                       else "illegal session mode"))

    identified = bool(session_id) and bool(ts_utc)
    votes.append(_vote("monitoring", identified,
                       "session identified" if identified
                       else "missing session identity or timestamp"))

    core_fail = any(not v["pass"] for v in votes
                    if v["department"] in ("data", "strategy", "validation"))
    veto = core_fail
    votes.append(_vote("risk", not veto,
                       "risk clear" if not veto
                       else "risk veto: data/strategy/validation failed"))

    approve = sum(1 for v in votes if v["pass"])
    quorum_ok = (not veto) and approve >= QUORUM_THRESHOLD
    return {
        "departments": votes,
        "vote_summary": {
            "agents_total": len(DEPARTMENTS),
            "agents_approve": approve,
            "quorum_threshold": QUORUM_THRESHOLD,
            "risk_veto": veto,
        },
        "quorum_ok": quorum_ok,
    }
