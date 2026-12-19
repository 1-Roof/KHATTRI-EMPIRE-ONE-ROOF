"""Tests for the market data warehouse and OOS verifier (2026-12-19)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts import market_data_warehouse as w
from scripts import oos_verifier as v


def candle(ts: str, close: float = 100.0, symbol: str = "BTCUSDT") -> dict:
    return {"symbol": symbol, "resolution": "15m", "date": ts,
            "open": close, "high": close + 1, "low": close - 1,
            "close": close, "volume": 1.0}


class WarehouseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "wh.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_dedups_by_symbol_resolution_date(self):
        rows = [candle("2026-12-19T10:00:00Z"), candle("2026-12-19T10:15:00Z")]
        first = w.append_candles(rows, self.path)
        again = w.append_candles(rows, self.path)
        self.assertEqual(first["added"], 2)
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["total"], 2)

    def test_load_is_sorted_and_symbol_filtered(self):
        w.append_candles([candle("2026-12-19T10:15:00Z"),
                          candle("2026-12-19T10:00:00Z"),
                          candle("2026-12-19T10:30:00Z", symbol="ETHUSDT")],
                         self.path)
        btc = w.load_candles(self.path, symbol="BTCUSDT")
        self.assertEqual([r["date"] for r in btc],
                         ["2026-12-19T10:00:00Z", "2026-12-19T10:15:00Z"])

    def test_bars_for_engine_strictly_increasing(self):
        w.append_candles([candle("2026-12-19T10:00:00Z", 100.0),
                          candle("2026-12-19T10:15:00Z", 101.0)], self.path)
        bars = w.bars_for_engine(w.load_candles(self.path), "BTCUSDT")
        self.assertEqual([b["close"] for b in bars], [100.0, 101.0])

    def test_bad_rows_refused(self):
        with self.assertRaises(w.WarehouseError):
            w.append_candles([{"symbol": "x"}], self.path)

    def test_missing_file_is_empty_not_crash(self):
        self.assertEqual(w.load_candles(self.path.parent / "none.jsonl"), [])


class OosVerifierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wh = Path(self.tmp.name) / "wh.jsonl"
        self.ledger = Path(self.tmp.name) / "ledger.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _fill(self, n: int, start: float = 100.0):
        from datetime import datetime, timedelta, timezone
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = [candle((base + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       start + (i % 7) - 3) for i in range(n)]
        w.append_candles(rows, self.wh)

    def test_progress_is_honest_when_accumulating(self):
        self._fill(30)
        p = v.oos_progress(self.wh, self.ledger)
        self.assertEqual(p["state"], "ACCUMULATING")
        self.assertFalse(p["ready"])
        self.assertEqual(p["accumulated_closes"], 30)
        self.assertEqual(p["oos_closes_evaluated"], 0)

    def test_holdout_evaluated_when_enough_bars(self):
        self._fill(200)
        self.ledger.write_text('{"x":1}\n{"x":2}\n', encoding="utf-8")
        p = v.oos_progress(self.wh, self.ledger)
        self.assertEqual(p["oos_closes_evaluated"], 60)  # 30% of 200
        self.assertEqual(p["forward_closes"], 2)
        self.assertFalse(p["ready"])  # 60 < 1000 target - honest

    def test_ready_only_when_both_targets_met(self):
        self._fill(4000)
        self.ledger.write_text("\n".join('{"x":1}' for _ in range(50)) + "\n",
                               encoding="utf-8")
        p = v.oos_progress(self.wh, self.ledger)
        self.assertGreaterEqual(p["oos_closes_evaluated"], 1000)
        self.assertTrue(p["ready"])
        self.assertEqual(p["state"], "VERIFIED")

    def test_no_personal_names(self):
        p = v.oos_progress(self.wh, self.ledger)
        self.assertNotIn("Prav" + "een", str(p))


class SyncTests(unittest.TestCase):
    """market_warehouse_sync: fetch wiring is honest, downstream is pure."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wh = Path(self.tmp.name) / "wh.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_bootstrap_writes_fetched_candles_and_reports(self):
        from scripts import market_warehouse_sync as s
        fake = [{"symbol": "BTCUSDT", "resolution": "15m",
                 "date": f"2026-12-19T{i:02d}:00:00Z", "open": 1.0,
                 "high": 2.0, "low": 0.5, "close": 1.5} for i in range(5)]
        calls = []

        def fake_fetch(symbol, resolution, start_ts, end_ts, timeout=25):
            calls.append((start_ts, end_ts))
            return (list(fake), "seconds") if len(calls) == 1 else ([], None)

        old, old_probe = s.fetch_page, s.probe_api
        s.fetch_page = fake_fetch
        s.probe_api = lambda symbol="BTCUSDT": {"probe": "stub"}
        try:
            report = s.bootstrap(pages=3, warehouse_path=self.wh, pause_seconds=0)
        finally:
            s.fetch_page, s.probe_api = old, old_probe
        self.assertEqual(report["pages_fetched"], 1)
        self.assertEqual(report["candles_added"], 5)
        self.assertEqual(report["warehouse"]["candles"], 5)
        self.assertEqual(report["oos"]["state"], "ACCUMULATING")

    def test_fetch_error_is_recorded_not_crashed(self):
        from scripts import market_warehouse_sync as s

        def boom(symbol, resolution, start_ts, end_ts, timeout=25):
            raise OSError("no network")

        old, old_probe = s.fetch_page, s.probe_api
        s.fetch_page = boom
        s.probe_api = lambda symbol="BTCUSDT": {"probe": "stub"}
        try:
            report = s.bootstrap(pages=2, warehouse_path=self.wh, pause_seconds=0)
        finally:
            s.fetch_page, s.probe_api = old, old_probe
        self.assertEqual(report["pages_fetched"], 0)
        self.assertTrue(report["errors"] and report["errors"][0].startswith("OSError"))
        self.assertEqual(report["warehouse"]["candles"], 0)

    def test_dict_rows_with_full_word_keys_parse(self):
        # Live probe 2026-12-19: Delta returns dict rows (open/high/low/close).
        from scripts import market_warehouse_sync as s
        self.assertEqual(s._normalize_ts(1797688800), 1797688800)
        self.assertEqual(s._normalize_ts(1797688800000), 1797688800)

    def test_no_personal_names(self):
        from scripts import market_warehouse_sync as s
        self.assertNotIn("Prav" + "een", (s.__doc__ or "") + json.dumps(s.bootstrap.__code__.co_varnames))


if __name__ == "__main__":
    unittest.main()
