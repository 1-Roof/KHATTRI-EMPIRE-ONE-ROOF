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
