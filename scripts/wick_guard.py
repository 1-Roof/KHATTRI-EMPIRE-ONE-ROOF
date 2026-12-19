"""Wick guard (2026-12-19) - scam-wick detection mechanism, paper-safe.

Owner weapons list #3: a scam-wick is a candle whose high/low spikes far
beyond its body - stops placed inside the wick get hunted and the position
dies without the thesis being wrong. This module is pure analysis on OHLC
rows: it flags rows with wick-risk, computes wick-adjusted stop distances,
and rates the snapshot's overall wick hazard. Zero network, zero positions,
zero parameters beyond transparent math constants here. Feeds the council
vote inputs; it never executes anything.
"""
from __future__ import annotations

from typing import Any

# Body-to-wick ratio above which a wick is considered a hunt spike. The
# number is a transparent mechanism constant, not a tuned strategy parameter.
SPIKE_RATIO = 2.0
# Fraction of the wick to avoid when placing a defensive stop.
WICK_BUFFER = 0.5


def _row_parts(row: dict[str, Any]) -> tuple[float, float, float, float] | None:
    try:
        o, h, l, c = (float(row.get("open")), float(row.get("high")),
                      float(row.get("low")), float(row.get("close")))
    except (TypeError, ValueError):
        return None
    if not all(x == x for x in (o, h, l, c)) or h < l:
        return None
    return o, h, l, c


def wick_profile(row: dict[str, Any]) -> dict[str, Any]:
    """Per-row wick anatomy: body vs upper/lower wick, spike flags."""
    parts = _row_parts(row)
    if parts is None:
        return {"ok": False, "reason": "row_not_ohlc"}
    o, h, l, c = parts
    body = abs(c - o)
    upper = h - max(o, c)
    lower = min(o, c) - l
    rng = max(h - l, 1e-9)
    upper_spike = body > 0 and upper > SPIKE_RATIO * body
    lower_spike = body > 0 and lower > SPIKE_RATIO * body
    # A tiny body with huge both-side wicks is the classic hunt candle.
    hunt_candle = body < 0.1 * rng and (upper > 0.4 * rng or lower > 0.4 * rng)
    return {
        "ok": True,
        "body": round(body, 6),
        "upper_wick": round(upper, 6),
        "lower_wick": round(lower, 6),
        "wick_share": round((upper + lower) / rng, 4),
        "upper_spike": upper_spike,
        "lower_spike": lower_spike,
        "hunt_candle": hunt_candle,
    }


def wick_safe_stop(*, side: str, entry: float, row: dict[str, Any]) -> dict[str, Any]:
    """A defensive stop placed OUTSIDE the hunted wick zone."""
    parts = _row_parts(row)
    if parts is None or entry != entry or entry <= 0:
        return {"ok": False, "reason": "bad_input"}
    _o, h, l, _c = parts
    if side == "long":
        raw = l - WICK_BUFFER * max(0.0, entry - l)
        stop = min(raw, l) if l < entry else raw
    elif side == "short":
        raw = h + WICK_BUFFER * max(0.0, h - entry)
        stop = max(raw, h) if h > entry else raw
    else:
        return {"ok": False, "reason": "side_must_be_long_or_short"}
    return {
        "ok": True,
        "side": side,
        "entry": entry,
        "wick_adjusted_stop": round(stop, 6),
        "distance_pct": round(abs(entry - stop) / entry * 100.0, 3),
    }


def snapshot_hazard(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Overall wick-hazard rating of a feed snapshot (for council votes)."""
    profiles = [wick_profile(r) for r in rows if isinstance(r, dict)]
    good = [p for p in profiles if p.get("ok")]
    if not good:
        return {"ok": False, "reason": "no_ohlc_rows", "hazard": "UNMEASURABLE"}
    spikes = sum(1 for p in good if p.get("upper_spike") or p.get("lower_spike"))
    hunts = sum(1 for p in good if p.get("hunt_candle"))
    share = spikes / len(good)
    hazard = "HIGH" if share >= 0.3 or hunts >= 2 else ("MEDIUM" if share >= 0.1 or hunts else "LOW")
    return {
        "ok": True,
        "rows": len(good),
        "spike_rows": spikes,
        "hunt_candles": hunts,
        "spike_share": round(share, 4),
        "hazard": hazard,
    }
