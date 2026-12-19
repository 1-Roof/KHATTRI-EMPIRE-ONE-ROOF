"""Straddle radar (2026-12-19) - compression/dual-side detection, paper-safe.

Owner weapons list #8 and the dual-side signal-stack reference: before a
breakout, volatility compresses; a dual-side (straddle-like) plan is favored
when the squeeze is tight and both directions remain live. This module is
pure analysis on OHLC rows: it measures volatility compression, range
tightening and directional indecision, and rates whether a dual-side plan
is favored. Zero network, zero execution; feeds council vote inputs only.
"""
from __future__ import annotations

import statistics
from typing import Any

# Compression thresholds are transparent mechanism constants here.
COMPRESS_RATIO = 0.6
SQUEEZE_RATIO = 0.4


def _ranges(rows: list[dict[str, Any]]) -> list[float]:
    out: list[float] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        try:
            h, l = float(r.get("high")), float(r.get("low"))
        except (TypeError, ValueError):
            continue
        if h == h and l == l and h >= l:
            out.append(h - l)
    return out


def compression_state(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare the recent ranges against the longer baseline."""
    rngs = _ranges(rows)
    if len(rngs) < 6:
        return {"ok": False, "reason": "need_at_least_6_ohlc_rows"}
    half = len(rngs) // 2
    baseline = statistics.fmean(rngs[:half]) or 1e-9
    recent = statistics.fmean(rngs[half:])
    ratio = recent / baseline
    if ratio <= SQUEEZE_RATIO:
        state = "SQUEEZE"
    elif ratio <= COMPRESS_RATIO:
        state = "COMPRESSING"
    else:
        state = "NORMAL"
    return {
        "ok": True,
        "rows": len(rngs),
        "baseline_range": round(baseline, 6),
        "recent_range": round(recent, 6),
        "compression_ratio": round(ratio, 4),
        "state": state,
    }


def dual_side_favored(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """A dual-side plan is favored on a squeeze with live directional indecision."""
    comp = compression_state(rows)
    if not comp.get("ok"):
        return {**comp, "favored": False}
    rngs = _ranges(rows)
    ups = downs = 0
    for r in rows:
        if not isinstance(r, dict):
            continue
        try:
            o, c = float(r.get("open")), float(r.get("close"))
        except (TypeError, ValueError):
            continue
        if o == o and c == c:
            if c > o:
                ups += 1
            elif c < o:
                downs += 1
    total = max(ups + downs, 1)
    balance = min(ups, downs) / total
    favored = comp["state"] == "SQUEEZE" and balance >= 0.3
    return {
        "ok": True,
        "compression": comp,
        "up_closes": ups,
        "down_closes": downs,
        "direction_balance": round(balance, 4),
        "favored": bool(favored),
    }
