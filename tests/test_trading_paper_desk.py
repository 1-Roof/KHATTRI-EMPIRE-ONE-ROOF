"""Trading paper desk: journal integrity, no-look-ahead backtests, fail-closed risk.

These tests prove the structural safety properties the owner demanded:
paper/read-only only (no order path exists), signals can never see the
future, stale data is refused, missing risk limits refuse the trade, and
reports never claim profit or a live edge.
"""

from __future__ import annotations

import ast
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts import trading_paper_desk as desk

ROOT = Path(__file__).resolve().parents[1]


def _bars(n=30, start=100.0, step=0.5):
    return [
        {"ts": f"2026-12-0{1 + i // 10}T{i % 10}:00:00Z" if i < 20 else f"2026-12-03T{i}:00:00Z",
         "open": start + i * step, "close": start + (i + 1) * step}
        for i in range(n)
    ]


def _momentum_signal(history):
    if len(history) < 3:
        return "flat"
    return "long" if history[-1]["close"] > history[-2]["close"] else "flat"


class NoRealMoneyPathTests(unittest.TestCase):
    def test_module_declares_paper_only_and_no_real_order_path(self):
        self.assertEqual(desk.MODE, "paper-read-only")
        self.assertIs(desk.REAL_MONEY_GO_REQUIRED, True)
        self.assertIs(desk.REAL_MONEY_ORDER_PATH_EXISTS, False)
        self.assertFalse(hasattr(desk, "place_real_order"))
        self.assertFalse(hasattr(desk, "submit_order"))
        self.assertFalse(hasattr(desk, "buy"))

    def test_module_source_has_no_network_client(self):
        source = (ROOT / "scripts" / "trading_paper_desk.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        for banned in ("urllib", "requests", "http", "socket", "httpx", "aiohttp"):
            self.assertNotIn(banned, imported, f"{banned} must never appear in the paper desk")

    def test_reports_carry_honesty_markers_not_claims(self):
        self.assertIs(desk.HONESTY["backtest_not_live_edge"], True)
        self.assertIs(desk.HONESTY["profit_claim_made"], False)
        self.assertIs(desk.HONESTY["zero_loss_claim_made"], False)


class JournalChainTests(unittest.TestCase):
    def test_append_chains_and_verify_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.jsonl"
            desk.journal_append({"kind": "research", "note": "NASA cadence review"}, journal_path=path)
            desk.journal_append({"kind": "strategy", "note": "momentum baseline"}, journal_path=path)
            report = desk.journal_verify(path)
            self.assertTrue(report["ok"], report)
            self.assertEqual(len(report["records"]), 2)
            self.assertEqual(report["records"][1]["prev_sha256"],
                             report["records"][0]["entry_sha256"])
            lines = path.read_text(encoding="utf-8").splitlines()
            broken = json.loads(lines[1])
            broken["entry"]["note"] = "edited after the fact"
            path.write_text(lines[0] + "\n" + json.dumps(broken) + "\n", encoding="utf-8")
            report = desk.journal_verify(path)
            self.assertFalse(report["ok"])
            self.assertIn("line_2_hash_mismatch", report["failures"])

    def test_empty_entries_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                desk.journal_append({}, journal_path=Path(tmp) / "j.jsonl")


class BacktestNoLookAheadTests(unittest.TestCase):
    def test_mutating_future_bars_never_changes_past_trades(self):
        bars = _bars(30)
        base = desk.backtest_strategy(bars, _momentum_signal)
        mutated = copy.deepcopy(bars)
        for bar in mutated[20:]:
            bar["open"] *= 10
            bar["close"] *= 10
        altered = desk.backtest_strategy(mutated, _momentum_signal)
        base_past = [t for t in base["trades"] if t["fill_ts"] <= bars[19]["ts"]]
        altered_past = [t for t in altered["trades"] if t["fill_ts"] <= bars[19]["ts"]]
        self.assertEqual(base_past, altered_past)
        for trade in base["trades"]:
            self.assertLessEqual(trade["signal_history_len"],
                                 len(bars))  # history bounded by past

    def test_signal_history_is_strictly_past_at_every_fill(self):
        seen = []

        def tracking(history):
            seen.append(len(history))
            return _momentum_signal(history)

        desk.backtest_strategy(_bars(12), tracking)
        # Fill i+1 must come from a signal that saw exactly i+1 bars.
        for index, length in enumerate(seen):
            self.assertEqual(length, index + 1)

    def test_stale_or_duplicated_timestamps_are_refused(self):
        bars = _bars(5)
        bars[3]["ts"] = bars[2]["ts"]
        with self.assertRaises(ValueError):
            desk.backtest_strategy(bars, _momentum_signal)

    def test_report_carries_no_live_edge_claim(self):
        report = desk.backtest_strategy(_bars(15), _momentum_signal)
        self.assertIs(report["backtest_not_live_edge"], True)
        self.assertIs(report["profit_claim_made"], False)
        self.assertEqual(report["ledger_type"], "strategy_backtest")

    def test_bad_signals_are_refused(self):
        with self.assertRaises(ValueError):
            desk.backtest_strategy(_bars(6), lambda h: "yolo")


class RiskSimulationTests(unittest.TestCase):
    LIMITS = {"max_position_pct": 20, "max_daily_loss_pct": 5,
              "max_drawdown_pct": 15, "max_concentration_pct": 30}

    def test_within_limits_passes(self):
        report = desk.risk_simulation(equity=1000, position_value_pct=10,
                                      daily_loss_pct=1, drawdown_pct=3,
                                      concentration_pct=12, limits=self.LIMITS)
        self.assertTrue(report["ok"], report)

    def test_missing_limits_fail_closed(self):
        report = desk.risk_simulation(equity=1000, position_value_pct=10,
                                      daily_loss_pct=1, drawdown_pct=3,
                                      concentration_pct=12, limits=None)
        self.assertFalse(report["ok"])
        self.assertTrue(any("limit_missing_or_invalid" in f for f in report["failures"]))

    def test_exceeded_limit_is_named(self):
        report = desk.risk_simulation(equity=1000, position_value_pct=50,
                                      daily_loss_pct=1, drawdown_pct=3,
                                      concentration_pct=12, limits=self.LIMITS)
        self.assertFalse(report["ok"])
        self.assertTrue(any("limit_exceeded:max_position_pct" in f for f in report["failures"]))

    def test_status_is_honestly_paper_only(self):
        status = desk.status()
        self.assertEqual(status["mode"], "paper-read-only")
        self.assertIs(status["real_money_order_path_exists"], False)


if __name__ == "__main__":
    unittest.main()
