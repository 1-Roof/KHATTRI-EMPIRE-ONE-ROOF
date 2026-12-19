"""OOS verification progress (2026-12-19) - the 1000-OOS / 50-forward target.

Master pending item: "Trading Bot: 1000 OOS + 50 forward closes verification."
This reports honest progress toward that target from two real sources:

  * out-of-sample closes = holdout closes actually evaluated by the offline
    backtest engine over accumulated warehouse candles (30% holdout split);
  * forward closes = paper session ledger rows (real live-feed sessions).

It never claims readiness unless both targets are met on real data. Too few
candles = "ACCUMULATING" with the exact counts, never a guessed score.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import market_data_warehouse  # noqa: E402
from scripts.offline_backtest_engine import backtest, load_bars  # noqa: E402

TARGET_OOS_CLOSES = 1000
TARGET_FORWARD_CLOSES = 50
HOLDOUT_FRACTION = 0.30
MIN_BARS_FOR_BACKTEST = 60
DEFAULT_SYMBOL = "BTCUSDT"
DEFAULT_LEDGER = Path(__file__).resolve().parents[1] / "state" / "trading-paper-ledger.jsonl"


def _forward_closes(ledger_path: Path = DEFAULT_LEDGER) -> int:
    try:
        return sum(1 for line in ledger_path.read_text(encoding="utf-8").splitlines()
                   if line.strip())
    except OSError:
        return 0


def oos_progress(warehouse_path: Path | None = None,
                 ledger_path: Path = DEFAULT_LEDGER,
                 symbol: str = DEFAULT_SYMBOL) -> dict[str, Any]:
    wh_path = warehouse_path or market_data_warehouse.WAREHOUSE_PATH
    rows = market_data_warehouse.load_candles(wh_path)
    bars = market_data_warehouse.bars_for_engine(rows, symbol) if rows else []
    forward = _forward_closes(ledger_path)

    result: dict[str, Any] = {
        "schema": "OOS_VERIFICATION_PROGRESS_V1",
        "symbol": symbol,
        "accumulated_closes": len(bars),
        "target_oos_closes": TARGET_OOS_CLOSES,
        "target_forward_closes": TARGET_FORWARD_CLOSES,
        "forward_closes": forward,
        "oos_closes_evaluated": 0,
        "state": "ACCUMULATING",
        "ready": False,
        "strategy": {"name": "momentum", "lookback": 12,
                     "source": "delta_lab best cell t12 research config"},
    }

    if len(bars) >= MIN_BARS_FOR_BACKTEST:
        split = max(1, int(len(bars) * HOLDOUT_FRACTION))
        holdout = bars[-split:]
        # Dates must keep increasing inside the holdout slice (they do: the
        # warehouse sorts), so the engine accepts it as its own series.
        try:
            report = backtest(load_bars(holdout), strategy="momentum", lookback=12)
            result["oos_closes_evaluated"] = len(holdout)
            result["holdout_report"] = {
                "closed_trades": report.get("closed_trades"),
                "net_return_pct": report.get("net_return_pct"),
                "cost_bps_per_trade": report.get("cost_bps_per_trade"),
            }
        except Exception as exc:  # engine refusal is honest data, not a crash
            result["holdout_report"] = {"ok": False, "error": type(exc).__name__}

    oos_done = result["oos_closes_evaluated"] >= TARGET_OOS_CLOSES
    fwd_done = forward >= TARGET_FORWARD_CLOSES
    result["state"] = ("VERIFIED" if oos_done and fwd_done
                       else "ACCUMULATING")
    result["ready"] = bool(oos_done and fwd_done)
    result["progress"] = {
        "oos_pct": round(100.0 * result["oos_closes_evaluated"] / TARGET_OOS_CLOSES, 1),
        "forward_pct": round(100.0 * forward / TARGET_FORWARD_CLOSES, 1),
    }
    return result


def format_progress(p: dict[str, Any]) -> str:
    return (f"OOS {p['oos_closes_evaluated']}/{p['target_oos_closes']} closes "
            f"({p['progress']['oos_pct']}%) | forward {p['forward_closes']}/"
            f"{p['target_forward_closes']} ({p['progress']['forward_pct']}%) | "
            f"{p['state']}")


def main() -> int:
    print(format_progress(oos_progress()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
