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
