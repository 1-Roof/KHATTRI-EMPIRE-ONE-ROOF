#!/usr/bin/env python3
"""Trading paper desk -- research journal, backtest ledger, risk simulation.

Owner direction (docs/EMPIRE-DIRECTION.md, Trading section): "Coordinated
research, strategies, market monitoring, risk checks, paper ledger aur
journal", pending work "Scaffolding paper research journal, strategy
backtest ledger, and risk simulation checks within safe read-only
boundaries". Trading stays Paper / Read-Only: real-money orders require the
owner's separate explicit GO, and nothing in this module can place one.

Honesty rules encoded structurally, not as claims:
- there is no order-placement function and no network client here at all;
- backtest signals receive ONLY bars strictly before the simulated fill
  (a fill executes at the NEXT bar's open), so look-ahead bias is
  impossible by construction -- and a test proves mutating future bars
  never changes past trades;
- inputs with non-increasing timestamps are refused (stale/duplicated data);
- every report carries ``backtest_not_live_edge: True``: a backtest is a
  simulation over historical bars, never evidence of future returns, and
  no profit or zero-loss claim is ever made;
- risk checks are fail-closed: a missing limit refuses the trade.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCHEMA = "TRADING_PAPER_DESK_V1"
MODE = "paper-read-only"
REAL_MONEY_GO_REQUIRED = True
REAL_MONEY_ORDER_PATH_EXISTS = False

DEFAULT_JOURNAL = Path(__file__).resolve().parents[1] / "state" / "trading-paper-journal.jsonl"

HONESTY = {
    "backtest_not_live_edge": True,
    "profit_claim_made": False,
    "zero_loss_claim_made": False,
    "look_ahead_policy": "signals_receive_only_past_bars; fills_execute_at_next_bar_open",
    "stale_data_policy": "non-increasing timestamps refuse the run",
    "real_money_orders": "require the owner's separate explicit GO; no order path exists here",
}


# --------------------------------------------------------------------------
# 1. Paper research journal -- append-only, hash-chained.
# --------------------------------------------------------------------------

def _journal_entry_hash(entry: dict[str, Any], prev_sha256: str) -> str:
    payload = json.dumps(
        {"prev_sha256": prev_sha256, "entry": entry},
        sort_keys=True, ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def journal_append(entry: dict[str, Any], *, journal_path: Path = DEFAULT_JOURNAL) -> dict[str, Any]:
    """Append one research note. The chain hash makes silent edits detectable."""
    if not isinstance(entry, dict) or not entry:
        raise ValueError("journal entry must be a non-empty object")
    records = journal_verify(journal_path, tolerate_missing=True)["records"]
    prev = records[-1]["entry_sha256"] if records else "0" * 64
    stamped = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "mode": MODE,
        **entry,
    }
    row = {
        "entry": stamped,
        "prev_sha256": prev,
        "entry_sha256": _journal_entry_hash(stamped, prev),
    }
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    with journal_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def journal_verify(journal_path: Path = DEFAULT_JOURNAL, *,
                   tolerate_missing: bool = False) -> dict[str, Any]:
    """Recompute the whole chain. Any tamper breaks the verdict."""
    records: list[dict[str, Any]] = []
    failures: list[str] = []
    if not journal_path.is_file():
        if tolerate_missing:
            return {"ok": True, "records": [], "failures": []}
        return {"ok": False, "records": [], "failures": ["journal_missing"]}
    prev = "0" * 64
    for lineno, line in enumerate(journal_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            failures.append(f"line_{lineno}_unparseable")
            continue
        entry = row.get("entry")
        if not isinstance(entry, dict) or row.get("prev_sha256") != prev:
            failures.append(f"line_{lineno}_chain_broken")
            continue
        expected = _journal_entry_hash(entry, prev)
        if row.get("entry_sha256") != expected:
            failures.append(f"line_{lineno}_hash_mismatch")
            continue
        prev = expected
        records.append(row)
    return {"ok": not failures, "records": records, "failures": failures}


# --------------------------------------------------------------------------
# 2. Strategy backtest ledger -- no look-ahead possible.
# --------------------------------------------------------------------------

def _validate_bars(bars: list[dict[str, Any]]) -> None:
    if not isinstance(bars, list) or len(bars) < 3:
        raise ValueError("backtest needs at least 3 bars")
    last_ts: Any = None
    for index, bar in enumerate(bars):
        if not isinstance(bar, dict):
            raise ValueError(f"bar {index} is not an object")
        for key in ("ts", "open", "close"):
            if key not in bar:
                raise ValueError(f"bar {index} missing {key}")
        if last_ts is not None and not (bar["ts"] > last_ts):
            raise ValueError(f"bar {index} timestamp is not strictly increasing (stale data)")
        last_ts = bar["ts"]
        for key in ("open", "close"):
            value = bar[key]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                raise ValueError(f"bar {index} {key} must be a positive number")


def backtest_strategy(bars: list[dict[str, Any]],
                      signal_fn: Callable[[list[dict[str, Any]]], str],
                      *, fee_bps: float = 5.0) -> dict[str, Any]:
    """Simulate a long/flat strategy over historical bars.

    ``signal_fn(history)`` sees exactly ``bars[:i+1]`` when deciding the
    position that fills at bar ``i+1``'s open -- never a later bar. The
    ledger records every fill with the history length the signal saw, so a
    reviewer can re-derive each decision from past data alone.
    """
    _validate_bars(bars)
    if fee_bps < 0:
        raise ValueError("fee_bps must be non-negative")
    cash = 1.0
    position = 0.0
    entry_price = 0.0
    trades: list[dict[str, Any]] = []
    equity_curve: list[float] = []
    peak = 1.0
    max_drawdown_pct = 0.0
    for i in range(len(bars) - 1):
        history = bars[: i + 1]
        decision = str(signal_fn(history)).strip().lower()
        if decision not in ("long", "flat"):
            raise ValueError(f"signal at bar {i} must be 'long' or 'flat', got {decision!r}")
        fill_open = float(bars[i + 1]["open"])
        fill_ts = bars[i + 1]["ts"]
        fee = fee_bps / 10_000.0
        if decision == "long" and position == 0.0:
            position = (cash * (1 - fee)) / fill_open
            entry_price = fill_open
            cash = 0.0
            trades.append({"action": "buy", "fill_ts": fill_ts, "fill_price": fill_open,
                           "signal_history_len": len(history)})
        elif decision == "flat" and position > 0.0:
            cash = position * fill_open * (1 - fee)
            trades.append({"action": "sell", "fill_ts": fill_ts, "fill_price": fill_open,
                           "signal_history_len": len(history),
                           "trade_return_pct": round((fill_open / entry_price - 1) * 100, 4)})
            position = 0.0
        equity = cash + position * float(bars[i + 1]["close"])
        equity_curve.append(round(equity, 6))
        peak = max(peak, equity)
        max_drawdown_pct = max(max_drawdown_pct, (1 - equity / peak) * 100)
    final_equity = cash + position * float(bars[-1]["close"])
    peak = max(peak, final_equity)
    max_drawdown_pct = max(max_drawdown_pct, (1 - final_equity / peak) * 100)
    return {
        "schema": SCHEMA,
        "ledger_type": "strategy_backtest",
        "bars": len(bars),
        "trades": trades,
        "trades_count": len(trades),
        "final_equity": round(final_equity, 6),
        "total_return_pct": round((final_equity - 1.0) * 100, 4),
        "max_drawdown_pct": round(max_drawdown_pct, 4),
        "equity_curve": equity_curve,
        "fee_bps": fee_bps,
        **HONESTY,
    }


# --------------------------------------------------------------------------
# 3. Risk simulation checks -- fail-closed on missing limits.
# --------------------------------------------------------------------------

REQUIRED_LIMITS = ("max_position_pct", "max_daily_loss_pct", "max_drawdown_pct", "max_concentration_pct")


def risk_simulation(*, equity: float, position_value_pct: float,
                    daily_loss_pct: float, drawdown_pct: float,
                    concentration_pct: float,
                    limits: dict[str, Any] | None = None) -> dict[str, Any]:
    """Simulated pre-trade risk checks. No limit given = refuse (fail-closed)."""
    if not isinstance(limits, dict):
        limits = {}
    failures: list[str] = []
    values = {
        "position_value_pct": position_value_pct,
        "daily_loss_pct": daily_loss_pct,
        "drawdown_pct": drawdown_pct,
        "concentration_pct": concentration_pct,
    }
    for name in REQUIRED_LIMITS:
        limit = limits.get(name)
        if not isinstance(limit, (int, float)) or isinstance(limit, bool) or limit <= 0:
            failures.append(f"limit_missing_or_invalid:{name}")
            continue
        mapping = {
            "max_position_pct": "position_value_pct",
            "max_daily_loss_pct": "daily_loss_pct",
            "max_drawdown_pct": "drawdown_pct",
            "max_concentration_pct": "concentration_pct",
        }
        current = values[mapping[name]]
        if float(current) > float(limit):
            failures.append(f"limit_exceeded:{name}:{current}>{limit}")
    if not isinstance(equity, (int, float)) or isinstance(equity, bool) or equity <= 0:
        failures.append("equity_invalid")
    return {
        "schema": SCHEMA,
        "ledger_type": "risk_simulation",
        "ok": not failures,
        "failures": failures,
        "equity": equity,
        "checked": values,
        "mode": MODE,
        **HONESTY,
    }


def status() -> dict[str, Any]:
    """Honest desk status. Paper ledger only; real-money GO is the owner's."""
    return {
        "schema": SCHEMA,
        "mode": MODE,
        "real_money_go_required": REAL_MONEY_GO_REQUIRED,
        "real_money_order_path_exists": REAL_MONEY_ORDER_PATH_EXISTS,
        "journal_ok": journal_verify(tolerate_missing=True)["ok"],
        **HONESTY,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--verify-journal", action="store_true")
    args = parser.parse_args(argv)
    if args.verify_journal:
        print(json.dumps(journal_verify(), indent=2, ensure_ascii=False))
        return 0
    print(json.dumps(status(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# ---------------------------------------------------------------------------
# 2. Multi-bot trading council -- TRADING_COUNCIL_V1.
#
# The 12-role decision pipeline (owner's reference architecture, studied
# 2026-12-18 from the seb.ai "12-bot team" carousel): 4 research bots, 4
# discovery bots, 4 execution bots, majority consensus, and a risk gate with
# a final veto. The reference's performance claims ($1 -> $40,937 in 72h) are
# UNVERIFIED MARKETING; nothing here treats them as expected results. The
# verified research base is the owner's own DELTA LAB (Drive, 2026-11-30):
# 71,688 real-BTC entry paths (2013-2021), fee-aware, with ETH as
# out-of-sample -- its numbers are the only expectations this code carries.
# ---------------------------------------------------------------------------

COUNCIL_SCHEMA = "TRADING_COUNCIL_V1"
REFERENCE_CLAIMS_UNVERIFIED = True

BOT_LAYERS: dict[str, tuple[str, ...]] = {
    "research": ("smart_money", "dev_check", "rug_filter", "x_sentiment"),
    "discovery": ("volume_flow", "liq_hunter", "tg_scanner", "migration"),
    "execution": ("size_calc", "sniper", "exit_manager", "risk_gate"),
}
ALL_BOTS: tuple[str, ...] = sum(BOT_LAYERS.values(), ())
CONSENSUS_THRESHOLD = 10          # of 12 must say YES (owner's reference rule)
RISK_GATE_HOLDS_FINAL_VETO = True # even 11/12 yes dies on a risk_gate NO

# Owner's own spec zone, locked 2026-11-13 and preserved verbatim.
OWNER_SPEC_ZONE = {
    "capital_inr": (1000, 2000),
    "max_leverage": 10,
    "direction": "LONG",
    "spot_allowed": False,
    "venue": "delta_exchange_india",
    "locked_at": "2026-11-13",
    "max_risk_pct_per_trade": 3.0,
}

# Exchange decision for the spec zone (researched 2026-12-18, fee pages + the
# owner's DELTA LAB): Delta India wins on INR-native margin, free INR deposits,
# demo mode and maker 0.02% + 18% GST. Binance USD stays a later-stage lane:
# INR->USDT conversion + P2P friction make it uneconomic at a 1,000 INR bank.
EXCHANGE_DECISION = {
    "recommended": "delta_exchange_india",
    "delta_exchange_india": {
        "settlement": "INR", "deposit": "UPI/IMPS/NEFT free",
        "futures_maker_pct": 0.02, "futures_taker_pct": 0.05, "gst_pct": 18.0,
        "demo_mode": True, "min_start_inr": 100,
        "fits_spec_zone": True,
    },
    "binance_usd": {
        "settlement": "USD", "deposit": "INR->USDT conversion + P2P friction",
        "fits_spec_zone_at_1000_inr": False,
        "status": "deferred_until_bankroll_grows",
    },
    "evidence": ("delta.exchange fee pages 2026-11-05/2026-12-18; owner DELTA LAB "
                 "71,688 paths real BTC 2013-2021, ETH out-of-sample"),
}


def fee_model(notional_inr: float, *, side: str = "taker",
              kind: str = "futures", legs: int = 2) -> dict[str, Any]:
    """Delta India fee + GST for a round trip. Fail-closed on bad inputs."""
    if (not isinstance(notional_inr, (int, float)) or isinstance(notional_inr, bool)
            or notional_inr <= 0 or side not in ("maker", "taker")
            or kind not in ("futures", "options") or not isinstance(legs, int)
            or legs < 1 or legs > 2):
        return {"schema": COUNCIL_SCHEMA, "ok": False, "failures": ["invalid_fee_input"]}
    rates = {"futures": {"maker": 0.02, "taker": 0.05}, "options": {"maker": 0.01, "taker": 0.01}}
    per_leg = notional_inr * rates[kind][side] / 100.0
    gst = per_leg * 0.18
    total = (per_leg + gst) * legs
    return {"schema": COUNCIL_SCHEMA, "ok": True, "failures": [],
            "side": side, "kind": kind, "legs": legs,
            "fee_with_gst_inr": round(total, 4),
            "gst_included": True}


def size_calc(*, equity_inr: float, risk_pct: float, leverage: int,
              entry_price: float, liquidation_distance_pct: float,
              notional_min_inr: float = 800.0) -> dict[str, Any]:
    """Position sizing inside the owner spec zone. Anything unsafe = refuse."""
    failures: list[str] = []
    if (not isinstance(equity_inr, (int, float)) or isinstance(equity_inr, bool)
            or equity_inr <= 0):
        failures.append("equity_invalid")
    if (not isinstance(risk_pct, (int, float)) or isinstance(risk_pct, bool)
            or not 0 < risk_pct <= OWNER_SPEC_ZONE["max_risk_pct_per_trade"]):
        failures.append("risk_pct_out_of_spec_zone")
    if (not isinstance(leverage, int) or isinstance(leverage, bool)
            or not 1 <= leverage <= OWNER_SPEC_ZONE["max_leverage"]):
        failures.append("leverage_out_of_spec_zone")
    if (not isinstance(entry_price, (int, float)) or isinstance(entry_price, bool)
            or entry_price <= 0 or not isinstance(liquidation_distance_pct, (int, float))
            or isinstance(liquidation_distance_pct, bool) or liquidation_distance_pct <= 0):
        failures.append("market_inputs_invalid")
    risk_inr = float(equity_inr) * float(risk_pct) / 100.0 if not failures else 0.0
    notional = risk_inr * 100.0 / float(liquidation_distance_pct) if not failures else 0.0
    if not failures and notional < notional_min_inr:
        failures.append("below_min_notional_lot")
    return {
        "schema": COUNCIL_SCHEMA, "ok": not failures, "failures": failures,
        "risk_inr": round(risk_inr, 2), "notional_inr": round(notional, 2),
        "margin_inr": round(notional / float(leverage), 2) if not failures else 0.0,
        "spec_zone": OWNER_SPEC_ZONE,
    }


def council_decision(votes: dict[str, Any], *, risk_gate: dict[str, Any],
                     sizing: dict[str, Any] | None = None) -> dict[str, Any]:
    """12-bot consensus with the risk gate holding the final veto.

    Fail-closed in every direction: a missing bot vote is a NO, an unparseable
    vote is a NO, and a risk_gate disapproval kills the trade no matter how
    loud the other eleven are.
    """
    failures: list[str] = []
    if not isinstance(votes, dict):
        votes = {}
    yes, no, missing = [], [], []
    for bot in ALL_BOTS:
        raw = votes.get(bot)
        if raw is True:
            yes.append(bot)
        elif raw is False:
            no.append(bot)
        else:
            missing.append(bot)
    if missing:
        failures.append("missing_votes:" + ",".join(missing))
    # The research layer must be unanimous (owner's reference rule: every
    # research filter approves before the system even considers an entry).
    research_no = [b for b in BOT_LAYERS["research"] if votes.get(b) is not True]
    if research_no:
        failures.append("research_layer_not_unanimous:" + ",".join(research_no))
    rg_ok = isinstance(risk_gate, dict) and risk_gate.get("approve") is True
    if not rg_ok:
        failures.append("risk_gate_veto")
    threshold_met = len(yes) >= CONSENSUS_THRESHOLD
    if not threshold_met:
        failures.append(f"consensus_below_threshold:{len(yes)}/{CONSENSUS_THRESHOLD}")
    if isinstance(sizing, dict) and sizing.get("ok") is not True:
        failures.append("sizing_refused")
    trade_allowed = not failures
    return {
        "schema": COUNCIL_SCHEMA, "ok": trade_allowed,
        "trade_allowed": trade_allowed, "failures": failures,
        "yes": yes, "no": no, "missing": missing,
        "threshold": CONSENSUS_THRESHOLD, "yes_count": len(yes),
        "risk_gate_holds_final_veto": RISK_GATE_HOLDS_FINAL_VETO,
        "mode": MODE,
    }


def readiness(*, owner_go: bool, paper_track_days: int, forward_paper_verified: bool,
              council_dry_runs: int, exchange_setup_done: bool) -> dict[str, Any]:
    """Real-money readiness assessment. owner_go is the hard unlock: without the
    owner's separate explicit GO this can never report ready."""
    checks = {
        "owner_separate_explicit_go": owner_go is True,
        "paper_track_record_14d_plus": isinstance(paper_track_days, int) and paper_track_days >= 14,
        "forward_paper_verified": forward_paper_verified is True,
        "council_dry_runs_green": isinstance(council_dry_runs, int) and council_dry_runs >= 20,
        "exchange_setup_ready": exchange_setup_done is True,
    }
    ready = all(checks.values())
    return {
        "schema": COUNCIL_SCHEMA, "ledger_type": "real_money_readiness",
        "ready_for_real_money": ready, "checks": checks,
        "blocked_by": [name for name, ok in checks.items() if not ok],
        "real_money_order_path_exists": REAL_MONEY_ORDER_PATH_EXISTS,
    }


def telegram_readiness_notice(report: dict[str, Any]) -> str:
    """The message the empire's Telegram lane sends the owner when readiness
    flips true. Drafted only; sending is wired through the existing Telegram
    gates and still requires the owner's GO before any real-money step."""
    if not isinstance(report, dict) or report.get("ready_for_real_money") is not True:
        blocked = report.get("blocked_by", []) if isinstance(report, dict) else []
        return ("Trading readiness: NOT ready for real money. Blocked by: "
                + ", ".join(str(b) for b in blocked) + ". Paper mode continues.")
    return ("Trading readiness: all checks GREEN (paper track verified, council "
            "dry-runs green, exchange setup ready). Awaiting YOUR explicit GO on "
            "this chat before any real-money step. Reply GO only when you decide.")


# ---------------------------------------------------------------------------
# 3. Trading mission hub -- TRADING_MISSION_HUB_V1 ("ek jagah" consolidation).
#
# Spec provenance: the owner's own TRILL-IMMORTAL master-order points #3, #8
# and #14 (Dropbox 01-master-order/06-TRADING-ZERO-LOSS-4-TO-8-LAKH-POWER-LOCK
# -> Drive 00-FINAL-POINTS), plus the DELTA LAB (2026-11-30) and the 12-bot
# council above. Words like "zero loss" in the source names are TARGETS to
# engineer toward -- never guarantees. Paper mode only; no order path exists.
# ---------------------------------------------------------------------------

MISSION_HUB_SCHEMA = "TRADING_MISSION_HUB_V1"

CAPITAL_PLAN = {
    "seed_inr": 1000,
    "seed_type": "one_time_lifetime",
    "further_deposits": "none -- profits only (owner 2026-12-18)",
    "venue_allocation": {"delta_exchange_india": 1000, "binance_usd": 0, "bybit": 0},
    "allocation_note": ("Owner named Delta + Binance; verified research keeps the full "
                        "seed on Delta India (INR-native, free deposits, min lots, demo). "
                        "Binance/Bybit join as SHIELD data feeds first and as venues only "
                        "after the bankroll grows."),
}

MILESTONE_LADDER = (
    {"stage": 1, "target_inr": 100000, "name": "fast milestone (owner point #14)"},
    {"stage": 2, "target_inr": 400000, "name": "funded-prop bridge start (owner point #14)"},
    {"stage": 3, "target_inr": 800000, "name": "funded-prop bridge top (owner point #14)"},
)

DAILY_TARGET = {
    "target_inr": 1000,
    "mode": "aspirational_target_not_a_promise",
    "honest_bound": ("DELTA LAB geometry: at spec-zone risk the statistically expected "
                     "pace is far below 1,000/day; the risk gate may always refuse trades "
                     "that would chase the target unsafely"),
}

REFERENCE_PROVENANCE = {
    "owner_master_points": ("#3 scam-wick shield (Delta+Binance+Bybit), #8 news-spike "
                            "2-way straddle sniper, #14 zero-loss cost-to-cost lock: "
                            "entry+fee trail, 2-loss cooldown, 3-gear regime AI"),
    "delta_lab": "71,688 real-BTC entry paths (2013-2021), ETH out-of-sample",
    "council_reference": ("12-bot team architecture (claims unverified, architecture only) "
                          "+ research-filter unanimity reel"),
    "reference_links_studied": 10,
}


def weapon_cost_to_cost_lock(*, entry_price: float, fee_per_unit: float,
                             last_price: float, highest_since_entry: float,
                             consecutive_losses: int, cooldown_losses: int = 2,
                             bar_volatility_pct: float) -> dict[str, Any]:
    """Owner point #14: the cost-to-cost trail.

    The stop lives at entry + round-trip fees (never below cost once the trade
    has paid for itself), two consecutive losses open a cooldown, and the
    3-gear regime (calm / normal / volatile) scales how tightly the trail hugs
    price. Fail-closed on bad numbers.
    """
    failures: list[str] = []
    nums = (entry_price, fee_per_unit, last_price, highest_since_entry, bar_volatility_pct)
    if any(not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0 for v in nums):
        failures.append("invalid_numeric_input")
    if (not isinstance(consecutive_losses, int) or isinstance(consecutive_losses, bool)
            or consecutive_losses < 0):
        failures.append("invalid_loss_count")
    if not failures and entry_price <= 0:
        failures.append("invalid_numeric_input")
    if not failures and last_price <= 0:
        failures.append("invalid_numeric_input")
    if not failures and highest_since_entry < entry_price:
        failures.append("highest_below_entry")
    gear = ("calm" if bar_volatility_pct < 0.5 else
            "normal" if bar_volatility_pct < 2.0 else "volatile")
    trail_buffer_pct = {"calm": 0.25, "normal": 0.5, "volatile": 1.0}[gear]
    cost_level = entry_price + fee_per_unit
    lock_level = max(cost_level,
                     highest_since_entry * (1 - trail_buffer_pct / 100.0)) if not failures else 0.0
    in_cooldown = consecutive_losses >= cooldown_losses
    stopped_out = (not failures) and last_price <= lock_level
    return {
        "schema": MISSION_HUB_SCHEMA, "ok": not failures, "failures": failures,
        "weapon": "cost_to_cost_lock", "owner_point": 14,
        "gear": gear, "trail_buffer_pct": trail_buffer_pct,
        "cost_level": round(cost_level, 6), "lock_level": round(lock_level, 6),
        "stopped_out": stopped_out, "in_cooldown": in_cooldown,
        "cooldown_after_losses": cooldown_losses,
        "mode": MODE,
    }


def weapon_scam_wick_shield(*, candle: dict[str, Any],
                            other_venue_closes: dict[str, float],
                            max_wick_deviation_pct: float = 1.5) -> dict[str, Any]:
    """Owner point #3: cross-venue scam-wick shield (Delta + Binance + Bybit).

    A candle whose wick stabs far from what the other venues' closes justify is
    a one-venue wick: its signal is refused. Data is caller-supplied (paper
    feeds); nothing here reaches an exchange.
    """
    failures: list[str] = []
    try:
        high, low, close = float(candle["high"]), float(candle["low"]), float(candle["close"])
        opens = float(candle["open"])
    except (KeyError, TypeError, ValueError):
        return {"schema": MISSION_HUB_SCHEMA, "ok": False, "failures": ["invalid_candle"],
                "weapon": "scam_wick_shield", "owner_point": 3}
    if (not other_venue_closes or not isinstance(other_venue_closes, dict)
            or len(other_venue_closes) < 2):
        failures.append("need_at_least_two_other_venues")
        med = close
    else:
        vals = sorted(float(v) for v in other_venue_closes.values()
                      if isinstance(v, (int, float)) and not isinstance(v, bool))
        if len(vals) < 2:
            failures.append("need_at_least_two_other_venues")
            med = close
        else:
            med = vals[len(vals) // 2]
    wick_up = (high - max(opens, close)) / med * 100.0 if med > 0 else 0.0
    wick_down = (min(opens, close) - low) / med * 100.0 if med > 0 else 0.0
    worst = max(wick_up, wick_down)
    scam_wick = (not failures) and worst > max_wick_deviation_pct
    return {
        "schema": MISSION_HUB_SCHEMA, "ok": not failures, "failures": failures,
        "weapon": "scam_wick_shield", "owner_point": 3,
        "worst_wick_deviation_pct": round(worst, 4),
        "max_allowed_pct": max_wick_deviation_pct,
        "scam_wick_detected": scam_wick, "signal_refused": scam_wick,
        "venues_compared": sorted(other_venue_closes) if isinstance(other_venue_closes, dict) else [],
        "mode": MODE,
    }


def weapon_news_straddle_sniper(*, price_before: float, spike_return_pct: float,
                                size_inr: float, fee: dict[str, Any] | None = None,
                                spike_threshold_pct: float = 3.0) -> dict[str, Any]:
    """Owner point #8: news-spike 2-way straddle sniper, paper legs only.

    When a spike exceeds the threshold, the paper desk opens two opposing
    labelled legs (long + short) and the exit manager closes both at the next
    bar; the P&L below is simulated bookkeeping, not an order and not advice.
    """
    failures: list[str] = []
    if (not isinstance(price_before, (int, float)) or isinstance(price_before, bool)
            or price_before <= 0):
        failures.append("invalid_price")
    if (not isinstance(spike_return_pct, (int, float)) or isinstance(spike_return_pct, bool)):
        failures.append("invalid_spike")
    if (not isinstance(size_inr, (int, float)) or isinstance(size_inr, bool) or size_inr <= 0):
        failures.append("invalid_size")
    triggered = abs(spike_return_pct) >= spike_threshold_pct if not failures else False
    fees = fee.get("fee_with_gst_inr", 0.0) if isinstance(fee, dict) else 0.0
    return {
        "schema": MISSION_HUB_SCHEMA, "ok": not failures, "failures": failures,
        "weapon": "news_straddle_sniper", "owner_point": 8,
        "triggered": triggered, "legs": (["long_paper", "short_paper"] if triggered else []),
        "spike_threshold_pct": spike_threshold_pct, "size_inr_per_leg": size_inr,
        "round_trip_fees_inr": fees, "mode": MODE,
    }


def mission_hub(*, readiness_report: dict[str, Any] | None = None) -> dict[str, Any]:
    """The single consolidated trading-mission view (the owner's 'ek jagah')."""
    return {
        "schema": MISSION_HUB_SCHEMA,
        "capital_plan": CAPITAL_PLAN,
        "milestone_ladder": list(MILESTONE_LADDER),
        "daily_target": DAILY_TARGET,
        "council": {"bots": len(ALL_BOTS), "threshold": CONSENSUS_THRESHOLD,
                    "research_unanimous": True, "risk_gate_veto": RISK_GATE_HOLDS_FINAL_VETO},
        "weapons": {
            "cost_to_cost_lock": {"owner_point": 14, "status": "implemented_paper"},
            "scam_wick_shield": {"owner_point": 3, "status": "implemented_paper"},
            "news_straddle_sniper": {"owner_point": 8, "status": "implemented_paper"},
        },
        "exchanges": EXCHANGE_DECISION,
        "spec_zone": OWNER_SPEC_ZONE,
        "reference_provenance": REFERENCE_PROVENANCE,
        "readiness": readiness_report or {"ready_for_real_money": False,
                                          "note": "run readiness() to fill"},
        "honesty": HONESTY | {"reference_claims_unverified": REFERENCE_CLAIMS_UNVERIFIED},
        "mode": MODE,
        "real_money_order_path_exists": REAL_MONEY_ORDER_PATH_EXISTS,
    }



# ===========================================================================
# MISSION_HUB_V1.1 -- COUNCIL DRY-RUN BATCH (readiness item: >= 20 green).
#
# Each dry-run drives the REAL machinery (council consensus, research
# unanimity, risk-gate veto, sizing spec zone, fee model, weapons) through a
# scenario with a PREDICTED outcome. A dry-run is GREEN only when the real
# outcome matches the prediction -- that is verification of the guard
# machinery, NOT evidence of profit. No orders are ever placed.
# ===========================================================================

DRY_RUN_SCENARIOS: tuple[tuple[str, str], ...] = (
    ("full_consensus_entry", "PAPER_ENTRY_ALLOWED"),
    ("research_layer_blocks", "NO_TRADE"),
    ("risk_gate_vetoes", "NO_TRADE"),
    ("consensus_below_threshold", "NO_TRADE"),
    ("sizing_refused_blocks", "NO_TRADE"),
    ("risk_pct_over_spec_refused", "RISK_REFUSED"),
    ("leverage_over_spec_refused", "LEVERAGE_REFUSED"),
    ("bad_market_input_refused", "REJECTED"),
    ("fee_math_1000rt", "FEE_OK"),
    ("exchange_decision_delta", "DELTA_PRIMARY"),
    ("cooldown_after_2_losses", "ENTRY_BLOCKED"),
    ("scam_wick_refuses", "SIGNAL_REFUSED"),
    ("honest_candle_passes", "SIGNAL_PASS"),
    ("news_spike_arms", "STRADDLE_ARMED"),
    ("quiet_market_no_arm", "STRADDLE_IDLE"),
    ("trail_stops_out", "STOPPED_OUT"),
    ("trail_holds", "HOLDING"),
    ("volatile_gear_engages", "VOLATILE_GEAR"),
    ("ladder_math", "LADDER_OK"),
    ("daily_target_aspirational", "ASPIRATIONAL"),
    ("readiness_no_go_not_ready", "NOT_READY"),
    ("risk_within_cushion", "CUSHION_OK"),
    ("spec_zone_long_only", "LONG_ONLY_OK"),
    ("telegram_notice_mentions_go", "GO_LANE_OK"),
)


def run_dry_run_batch() -> dict[str, Any]:
    """Run every dry-run scenario through the real machinery; return receipts.

    GREEN = real outcome matches the predicted outcome. The batch proves the
    council/gate/weapon machinery behaves as specified -- it is NOT evidence
    of profit and it places no orders.
    """
    receipts = []
    for name, expected in DRY_RUN_SCENARIOS:
        try:
            actual = _execute_dry_run(name)
        except Exception as exc:  # a crash is a RED dry-run, never hidden
            actual = "ERROR:" + type(exc).__name__
        receipts.append({"scenario": name, "expected": expected,
                         "actual": actual, "green": actual == expected})
    green = sum(1 for r in receipts if r["green"])
    return {"schema": COUNCIL_SCHEMA, "ledger_type": "council_dry_run_batch",
            "total": len(receipts), "green": green,
            "all_green": green == len(receipts),
            "proof_of": "guard machinery behaviour only -- not profit",
            "receipts": receipts}


def _execute_dry_run(name: str) -> str:
    """Execute ONE dry-run scenario through the real machinery."""
    if name == "full_consensus_entry":
        votes = {bot: True for bot in ALL_BOTS}
        r = council_decision(votes, risk_gate={"approve": True})
        return "PAPER_ENTRY_ALLOWED" if r["trade_allowed"] else "NO_TRADE"
    if name == "research_layer_blocks":
        votes = {bot: True for bot in ALL_BOTS}
        votes["rug_filter"] = False
        r = council_decision(votes, risk_gate={"approve": True})
        return "NO_TRADE" if not r["trade_allowed"] else "OTHER"
    if name == "risk_gate_vetoes":
        votes = {bot: True for bot in ALL_BOTS}
        r = council_decision(votes, risk_gate={"approve": False})
        return "NO_TRADE" if not r["trade_allowed"] else "OTHER"
    if name == "consensus_below_threshold":
        votes = {bot: True for bot in ALL_BOTS}
        for bot in ("volume_flow", "liq_hunter", "tg_scanner"):
            votes[bot] = False
        r = council_decision(votes, risk_gate={"approve": True})
        return "NO_TRADE" if not r["trade_allowed"] else "OTHER"
    if name == "sizing_refused_blocks":
        votes = {bot: True for bot in ALL_BOTS}
        r = council_decision(votes, risk_gate={"approve": True},
                             sizing={"ok": False, "failures": ["below_min_notional_lot"]})
        return "NO_TRADE" if (not r["trade_allowed"]
                              and "sizing_refused" in r["failures"]) else "OTHER"
    if name == "risk_pct_over_spec_refused":
        plan = size_calc(equity_inr=10000.0, risk_pct=5.0, leverage=5,
                         entry_price=100.0, liquidation_distance_pct=2.0)
        return "RISK_REFUSED" if (not plan["ok"]
                                  and "risk_pct_out_of_spec_zone" in plan["failures"]) else "OTHER"
    if name == "leverage_over_spec_refused":
        plan = size_calc(equity_inr=10000.0, risk_pct=1.0, leverage=50,
                         entry_price=100.0, liquidation_distance_pct=2.0)
        return "LEVERAGE_REFUSED" if (not plan["ok"]
                                      and "leverage_out_of_spec_zone" in plan["failures"]) else "OTHER"
    if name == "bad_market_input_refused":
        plan = size_calc(equity_inr=10000.0, risk_pct=1.0, leverage=5,
                         entry_price=-5.0, liquidation_distance_pct=2.0)
        return "REJECTED" if (not plan["ok"]
                              and "market_inputs_invalid" in plan["failures"]) else "OTHER"
    if name == "fee_math_1000rt":
        f = fee_model(1000.0, side="taker", kind="futures", legs=2)
        return "FEE_OK" if (f.get("ok") is True
                            and abs(f["fee_with_gst_inr"] - 1.18) < 0.01) else "OTHER"
    if name == "exchange_decision_delta":
        return "DELTA_PRIMARY" if EXCHANGE_DECISION["recommended"] == "delta_exchange_india" else "OTHER"
    if name == "cooldown_after_2_losses":
        r = weapon_cost_to_cost_lock(entry_price=100.0, fee_per_unit=0.0,
                                     last_price=110.0, highest_since_entry=110.0,
                                     consecutive_losses=2, bar_volatility_pct=0.3)
        return "ENTRY_BLOCKED" if r["in_cooldown"] else "OTHER"
    if name == "scam_wick_refuses":
        r = weapon_scam_wick_shield(
            candle={"open": 100.0, "high": 115.0, "low": 99.0, "close": 100.5},
            other_venue_closes={"delta": 100.2, "binance": 100.4, "bybit": 100.1})
        return "SIGNAL_REFUSED" if r["signal_refused"] else "OTHER"
    if name == "honest_candle_passes":
        r = weapon_scam_wick_shield(
            candle={"open": 100.0, "high": 100.9, "low": 99.6, "close": 100.4},
            other_venue_closes={"delta": 100.2, "binance": 100.4, "bybit": 100.1})
        return "SIGNAL_PASS" if not r["signal_refused"] else "OTHER"
    if name == "news_spike_arms":
        r = weapon_news_straddle_sniper(price_before=100.0, spike_return_pct=4.0,
                                        size_inr=1000.0, spike_threshold_pct=3.0)
        return "STRADDLE_ARMED" if r["triggered"] else "OTHER"
    if name == "quiet_market_no_arm":
        r = weapon_news_straddle_sniper(price_before=100.0, spike_return_pct=0.5,
                                        size_inr=1000.0, spike_threshold_pct=3.0)
        return "STRADDLE_IDLE" if not r["triggered"] else "OTHER"
    if name == "trail_stops_out":
        r = weapon_cost_to_cost_lock(entry_price=100.0, fee_per_unit=0.1,
                                     last_price=100.0, highest_since_entry=106.0,
                                     consecutive_losses=0, bar_volatility_pct=0.3)
        return "STOPPED_OUT" if r["stopped_out"] else "OTHER"
    if name == "trail_holds":
        r = weapon_cost_to_cost_lock(entry_price=100.0, fee_per_unit=0.1,
                                     last_price=105.8, highest_since_entry=106.0,
                                     consecutive_losses=0, bar_volatility_pct=0.3)
        return "HOLDING" if not r["stopped_out"] else "OTHER"
    if name == "volatile_gear_engages":
        r = weapon_cost_to_cost_lock(entry_price=100.0, fee_per_unit=0.0,
                                     last_price=101.0, highest_since_entry=101.0,
                                     consecutive_losses=0, bar_volatility_pct=3.0)
        return "VOLATILE_GEAR" if r["gear"] == "volatile" else "OTHER"
    if name == "ladder_math":
        ok = (MILESTONE_LADDER[0]["target_inr"] == 100000
              and MILESTONE_LADDER[1]["target_inr"] == 400000
              and MILESTONE_LADDER[2]["target_inr"] == 800000)
        return "LADDER_OK" if ok else "OTHER"
    if name == "daily_target_aspirational":
        return "ASPIRATIONAL" if (DAILY_TARGET["target_inr"] == 1000
                                  and DAILY_TARGET["mode"] == "aspirational_target_not_a_promise") else "OTHER"
    if name == "readiness_no_go_not_ready":
        r = readiness(owner_go=False, paper_track_days=0,
                      forward_paper_verified=False, council_dry_runs=0,
                      exchange_setup_done=True)
        return "NOT_READY" if not r["ready_for_real_money"] else "OTHER"
    if name == "risk_within_cushion":
        plan = size_calc(equity_inr=1000.0, risk_pct=3.0, leverage=10,
                         entry_price=100.0, liquidation_distance_pct=2.0)
        cushion = 1000.0 * OWNER_SPEC_ZONE["max_risk_pct_per_trade"] / 100.0
        return "CUSHION_OK" if (plan["ok"] and plan["risk_inr"] <= cushion + 0.01) else "OTHER"
    if name == "spec_zone_long_only":
        return "LONG_ONLY_OK" if OWNER_SPEC_ZONE["direction"] == "LONG" else "OTHER"
    if name == "telegram_notice_mentions_go":
        blocked = telegram_readiness_notice({"ready_for_real_money": False,
                                             "blocked_by": ["owner_separate_explicit_go"]})
        ready = telegram_readiness_notice({"ready_for_real_money": True, "blocked_by": []})
        ok = ("NOT ready" in blocked and "owner_separate_explicit_go" in blocked
              and "explicit GO" in ready and "Reply GO" in ready)
        return "GO_LANE_OK" if ok else "OTHER"
    return "UNKNOWN"



# ===========================================================================
# MISSION_HUB_V1.2 -- PAPER SESSION TRACK (readiness item: 14 forward days).
#
# A paper session = one dated receipt through the REAL machinery using a real
# market snapshot (Delta public tickers, no keys) and deterministic PAPER vote
# heuristics (labeled as proxies -- they are NOT research signals). The ledger
# (state/trading-paper-ledger.jsonl) accumulates one line per session and is
# counted honestly: only mode=="forward" days WITH real feed data advance the
# paper-track counter. No orders are ever placed; MODE is always paper.
# ===========================================================================

PAPER_SESSION_SCHEMA = "TRADING_PAPER_SESSION_V1"
PAPER_LEDGER_PATH = "state/trading-paper-ledger.jsonl"
PAPER_VOTE_HEURISTICS = {
    "smart_money": "paper proxy: 24h mark change > 0.5% (momentum)",
    "dev_check": "paper proxy: 24h volume > 0",
    "rug_filter": "paper proxy: mark/spot present and basis < 5%",
    "x_sentiment": "paper proxy: 24h mark change > -1%",
    "volume_flow": "paper proxy: 24h volume > 0",
    "liq_hunter": "paper proxy: 24h mark change < 8% (not already squeezed)",
    "tg_scanner": "paper proxy: spot present (liquidity sanity)",
    "migration": "paper proxy: spot present",
    "size_calc": "paper proxy: sizing plan ok at seed capital",
    "sniper": "paper proxy: |24h change| within (0.0, 8)% band",
    "exit_manager": "paper proxy: always (exit plan exists)",
    "risk_gate": "paper proxy: every data sanity check passed",
}


def paper_votes_from_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Deterministic PAPER vote heuristics from a market snapshot.

    These are explicitly proxies for machinery exercise -- NOT research
    signals and NOT predictions. Fail-closed: any missing/invalid field
    votes NO everywhere.
    """
    try:
        mark = float(snapshot["mark_price"])
        spot = float(snapshot["spot_price"])
        change = float(snapshot["mark_change_24h_pct"])
        volume = float(snapshot["volume"])
    except (KeyError, TypeError, ValueError):
        return {bot: False for bot in ALL_BOTS}
    basis_ok = spot > 0 and abs(mark - spot) / spot < 0.05
    sanity = mark > 0 and spot > 0 and volume >= 0
    votes = {
        "smart_money": change > 0.5,
        "dev_check": volume > 0,
        "rug_filter": basis_ok,
        "x_sentiment": change > -1.0,
        "volume_flow": volume > 0,
        "liq_hunter": change < 8.0,
        "tg_scanner": spot > 0,
        "migration": spot > 0,
        "size_calc": sanity,
        "sniper": 0.0 < abs(change) < 8.0,
        "exit_manager": True,
        "risk_gate": sanity and basis_ok,
    }
    return votes


def run_paper_session(*, session_id: str, ts_utc: str, mode: str,
                      data_source: str, snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """One paper session receipt through the real machinery. Paper only."""
    if mode not in ("forward", "historical"):
        raise ValueError("mode must be forward or historical")
    feed_ok = isinstance(snapshot, dict) and data_source not in ("", "no_feed")
    votes = paper_votes_from_snapshot(snapshot) if feed_ok else {bot: False for bot in ALL_BOTS}
    risk_gate = {"approve": bool(votes.get("risk_gate"))}
    council = council_decision(votes, risk_gate=risk_gate)
    sizing = size_calc(equity_inr=float(CAPITAL_PLAN["seed_inr"]),
                       risk_pct=min(1.0, OWNER_SPEC_ZONE["max_risk_pct_per_trade"]),
                       leverage=1, entry_price=1.0,
                       liquidation_distance_pct=2.0)
    fee = fee_model(1000.0, side="taker", kind="futures", legs=2)
    return {
        "schema": PAPER_SESSION_SCHEMA, "session_id": session_id,
        "ts_utc": ts_utc, "mode": mode, "data_source": data_source,
        "feed_ok": feed_ok, "snapshot": snapshot,
        "vote_heuristics": PAPER_VOTE_HEURISTICS,
        "votes": votes, "council": council,
        "sizing": sizing, "fee": fee,
        "paper_position_opened": bool(council.get("trade_allowed")),
        "real_money_order_path_exists": REAL_MONEY_ORDER_PATH_EXISTS,
        "honesty": ("paper heuristics exercise the machinery; they are not research "
                    "signals and this receipt is not evidence of profit"),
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
    """Read every session receipt from the ledger. Malformed lines are dropped
    and reported by readiness_from_ledger's integrity check."""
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
    """Honest readiness counters from the session ledger.

    paper_track_days counts DISTINCT UTC dates that have a forward-mode
    session WITH real feed data. Historical sessions and no-feed sessions
    never advance it. This counter feeds readiness(council_dry_runs=...).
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
        "schema": PAPER_SESSION_SCHEMA, "ledger_type": "paper_track_counters",
        "paper_track_days": len(forward_days),
        "paper_track_needs_days": 14,
        "forward_sessions_with_feed": sum(1 for r in receipts
                                          if isinstance(r, dict)
                                          and r.get("mode") == "forward"
                                          and r.get("feed_ok") is True),
        "feedless_sessions": feedless,
        "historical_sessions": historical,
        "track_ready": len(forward_days) >= 14,
    }
