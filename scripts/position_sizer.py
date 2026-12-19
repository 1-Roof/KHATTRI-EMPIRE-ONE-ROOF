"""Position sizer (2026-12-19) - the capital-to-position risk math, paper-safe.

Trading setup gap: the council has a risk-sizing department and the owner's
rules say "loss <=15% of the current milestone tier" and "2 losses in 24h ->
24h halt", but the actual sizing math existed nowhere in code. This module
is that math, pure and transparent:

- position_size: capital + risk budget + entry/stop -> notional and leverage,
  hard-capped at MAX_LEVERAGE (10 - research: 50x = liquidation trap);
- milestone_tier: the 1x/2x/4x/8x... ladder the owner set, computed from the
  current capital (honest arithmetic, targets not promises);
- day_halt_state: the 2-losses-in-24h circuit breaker decision.

Zero network, zero execution. The paper session and the council read these
numbers; nothing here can place an order.
"""
from __future__ import annotations

from typing import Any

# Owner rules (transparent constants): risk at most 15% of the milestone
# tier, hard leverage cap 10x (delta_lab: 50x = liquidation trap), and a
# 24h halt after 2 losing sessions.
TIER_RISK_PCT = 15.0
MAX_LEVERAGE = 10
LOSS_HALTS_PER_24H = 2


def milestone_tier(capital: float) -> dict[str, Any]:
    """Which rung of the 1x/2x/4x/8x ladder the capital sits on."""
    if capital != capital or capital <= 0:
        return {"ok": False, "reason": "capital_must_be_positive"}
    rung = 0
    base = 1.0
    while base * 2 <= capital and rung < 64:
        base *= 2
        rung += 1
    return {
        "ok": True,
        "capital": capital,
        "tier_rung": rung,
        "tier_base": base,
        "tier_next": base * 2,
        "tier_risk_pct": TIER_RISK_PCT,
        "max_risk_amount": round(capital * TIER_RISK_PCT / 100.0, 2),
    }


def position_size(*, capital: float, entry: float, stop: float,
                  risk_pct: float = TIER_RISK_PCT,
                  max_leverage: int = MAX_LEVERAGE) -> dict[str, Any]:
    """Size a paper position so a stop-out loses at most risk_pct of capital."""
    if capital != capital or capital <= 0 or entry != entry or entry <= 0:
        return {"ok": False, "reason": "bad_input"}
    if stop != stop or stop == entry:
        return {"ok": False, "reason": "stop_must_differ_from_entry"}
    risk_amount = capital * min(max(risk_pct, 0.0), 100.0) / 100.0
    per_unit_risk = abs(entry - stop)
    qty = risk_amount / per_unit_risk
    notional = qty * entry
    lev = notional / capital if capital else 0.0
    capped = lev > max_leverage
    if capped:
        # Cap notional to max_leverage * capital and recompute the true loss
        # if the stop still hits - honest about what the cap changes.
        notional = max_leverage * capital
        qty = notional / entry
        lev = float(max_leverage)
    return {
        "ok": True,
        "capital": capital,
        "risk_pct": risk_pct,
        "risk_amount": round(risk_amount, 2),
        "qty": round(qty, 8),
        "notional": round(notional, 2),
        "leverage": round(lev, 3),
        "leverage_capped": capped,
        "max_loss_if_stopped": round(qty * per_unit_risk, 2),
    }


def day_halt_state(loss_timestamps: list[str], *, now_utc: str,
                   halt_hours: int = 24) -> dict[str, Any]:
    """2 losing sessions inside 24h -> HALT for 24h (owner's circuit breaker)."""
    from datetime import datetime, timezone

    def _t(s: str) -> float | None:
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
        except Exception:
            return None
    now_ts = _t(now_utc)
    if now_ts is None:
        return {"ok": False, "reason": "bad_now"}
    day_ago = now_ts - 24 * 3600
    recent = [t for t in (_t(s) for s in loss_timestamps) if t is not None and t > day_ago]
    halted = len(recent) >= LOSS_HALTS_PER_24H
    resume = None
    if halted and recent:
        resume = datetime.fromtimestamp(max(recent) + halt_hours * 3600,
                                        tz=timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "ok": True,
        "losses_last_24h": len(recent),
        "halted": halted,
        "resume_utc": resume,
        "rule": "halt_24h_after_%d_losses_in_24h" % LOSS_HALTS_PER_24H,
    }
