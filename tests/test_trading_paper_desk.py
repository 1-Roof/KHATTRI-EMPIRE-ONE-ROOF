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


class CouncilTwelveBotTests(unittest.TestCase):
    """The 12-bot council (TRADING_COUNCIL_V1): consensus, veto, spec zone."""

    def _all_yes(self):
        return {bot: True for bot in desk.ALL_BOTS}

    def test_twelve_yes_and_risk_approval_allows_the_paper_trade(self):
        sizing = desk.size_calc(equity_inr=3000, risk_pct=3.0, leverage=10,
                                entry_price=100.0, liquidation_distance_pct=10.0)
        d = desk.council_decision(self._all_yes(), risk_gate={"approve": True},
                                  sizing=sizing)
        self.assertTrue(d["trade_allowed"], d["failures"])
        self.assertEqual(d["yes_count"], 12)

    def test_nine_of_twelve_refuses_no_consensus_no_trade(self):
        votes = self._all_yes()
        for bot in ("smart_money", "dev_check", "rug_filter"):
            votes[bot] = False
        d = desk.council_decision(votes, risk_gate={"approve": True})
        self.assertFalse(d["trade_allowed"])
        self.assertIn("consensus_below_threshold:9/10", d["failures"])

    def test_risk_gate_veto_beats_eleven_yes(self):
        votes = self._all_yes()
        votes["risk_gate"] = False
        d = desk.council_decision(votes, risk_gate={"approve": False})
        self.assertFalse(d["trade_allowed"])
        self.assertIn("risk_gate_veto", d["failures"])
        self.assertTrue(d["risk_gate_holds_final_veto"])

    def test_missing_votes_are_fail_closed(self):
        d = desk.council_decision({}, risk_gate={"approve": True})
        self.assertFalse(d["trade_allowed"])
        self.assertEqual(len(d["missing"]), 12)

    def test_sizing_refusal_blocks_the_trade(self):
        d = desk.council_decision(self._all_yes(), risk_gate={"approve": True},
                                  sizing={"ok": False})
        self.assertIn("sizing_refused", d["failures"])

    def test_research_layer_must_be_unanimous(self):
        votes = self._all_yes()
        votes["rug_filter"] = False
        d = desk.council_decision(votes, risk_gate={"approve": True})
        self.assertFalse(d["trade_allowed"])
        self.assertIn("research_layer_not_unanimous:rug_filter", d["failures"])


class SpecZoneAndFeesTests(unittest.TestCase):
    def test_leverage_above_10x_refused(self):
        r = desk.size_calc(equity_inr=1500, risk_pct=3.0, leverage=11,
                           entry_price=100.0, liquidation_distance_pct=10.0)
        self.assertFalse(r["ok"])
        self.assertIn("leverage_out_of_spec_zone", r["failures"])

    def test_risk_above_3pct_refused(self):
        r = desk.size_calc(equity_inr=1500, risk_pct=3.5, leverage=5,
                           entry_price=100.0, liquidation_distance_pct=10.0)
        self.assertIn("risk_pct_out_of_spec_zone", r["failures"])

    def test_below_min_notional_lot_refused(self):
        r = desk.size_calc(equity_inr=1000, risk_pct=1.0, leverage=10,
                           entry_price=100.0, liquidation_distance_pct=30.0)
        self.assertFalse(r["ok"])
        self.assertIn("below_min_notional_lot", r["failures"])

    def test_fee_model_matches_owner_delta_lab_round_trip(self):
        f = desk.fee_model(1000, side="taker", kind="futures", legs=2)
        self.assertTrue(f["ok"])
        self.assertAlmostEqual(f["fee_with_gst_inr"], 1.18, places=2)

    def test_exchange_decision_prefers_delta_for_the_spec_zone(self):
        self.assertEqual(desk.EXCHANGE_DECISION["recommended"], "delta_exchange_india")
        self.assertFalse(desk.EXCHANGE_DECISION["binance_usd"]["fits_spec_zone_at_1000_inr"])
        self.assertTrue(desk.REFERENCE_CLAIMS_UNVERIFIED)


class RealMoneyReadinessTests(unittest.TestCase):
    def test_never_ready_without_owner_go(self):
        r = desk.readiness(owner_go=False, paper_track_days=30,
                           forward_paper_verified=True, council_dry_runs=50,
                           exchange_setup_done=True)
        self.assertFalse(r["ready_for_real_money"])
        self.assertIn("owner_separate_explicit_go", r["blocked_by"])

    def test_all_green_reports_ready_and_notice_asks_for_go(self):
        r = desk.readiness(owner_go=True, paper_track_days=14,
                           forward_paper_verified=True, council_dry_runs=20,
                           exchange_setup_done=True)
        self.assertTrue(r["ready_for_real_money"])
        notice = desk.telegram_readiness_notice(r)
        self.assertIn("Awaiting YOUR explicit GO", notice)

    def test_not_ready_notice_lists_blockers(self):
        r = desk.readiness(owner_go=False, paper_track_days=3,
                           forward_paper_verified=False, council_dry_runs=0,
                           exchange_setup_done=False)
        notice = desk.telegram_readiness_notice(r)
        self.assertIn("NOT ready", notice)
        self.assertIn("paper_track_record_14d_plus", notice)


class WeaponTests(unittest.TestCase):
    """Owner master-points #3, #8, #14 as paper weapons (claim words are
    targets, never guarantees)."""

    def test_cost_to_cost_lock_trails_above_cost_and_flags_cooldown(self):
        r = desk.weapon_cost_to_cost_lock(
            entry_price=100.0, fee_per_unit=0.12, last_price=104.9,
            highest_since_entry=105.0, consecutive_losses=2,
            bar_volatility_pct=0.4)
        self.assertTrue(r["ok"])
        self.assertEqual(r["gear"], "calm")
        self.assertGreaterEqual(r["lock_level"], r["cost_level"])
        self.assertTrue(r["in_cooldown"])
        self.assertFalse(r["stopped_out"])

    def test_cost_to_cost_lock_stops_out_at_the_lock(self):
        r = desk.weapon_cost_to_cost_lock(
            entry_price=100.0, fee_per_unit=0.12, last_price=99.9,
            highest_since_entry=100.2, consecutive_losses=0,
            bar_volatility_pct=3.0)
        self.assertEqual(r["gear"], "volatile")
        self.assertTrue(r["stopped_out"])

    def test_scam_wick_shield_refuses_one_venue_wick(self):
        r = desk.weapon_scam_wick_shield(
            candle={"open": 100.0, "high": 112.0, "low": 99.5, "close": 100.5},
            other_venue_closes={"delta": 100.2, "binance": 100.4, "bybit": 100.1})
        self.assertTrue(r["scam_wick_detected"])
        self.assertTrue(r["signal_refused"])
        self.assertEqual(r["owner_point"], 3)

    def test_scam_wick_shield_passes_honest_candle(self):
        r = desk.weapon_scam_wick_shield(
            candle={"open": 100.0, "high": 100.8, "low": 99.7, "close": 100.4},
            other_venue_closes={"delta": 100.2, "binance": 100.4, "bybit": 100.1})
        self.assertFalse(r["scam_wick_detected"])
        self.assertFalse(r["signal_refused"])

    def test_news_straddle_needs_the_threshold(self):
        quiet = desk.weapon_news_straddle_sniper(price_before=100.0, spike_return_pct=1.0,
                                                 size_inr=100.0, spike_threshold_pct=3.0)
        self.assertFalse(quiet["triggered"])
        spike = desk.weapon_news_straddle_sniper(price_before=100.0, spike_return_pct=4.2,
                                                 size_inr=100.0, spike_threshold_pct=3.0)
        self.assertTrue(spike["triggered"])
        self.assertEqual(spike["legs"], ["long_paper", "short_paper"])


class MissionHubTests(unittest.TestCase):
    def test_hub_consolidates_capital_ladder_weapons_and_honesty(self):
        h = desk.mission_hub()
        self.assertEqual(h["capital_plan"]["seed_inr"], 1000)
        self.assertEqual(h["capital_plan"]["seed_type"], "one_time_lifetime")
        self.assertEqual(h["capital_plan"]["venue_allocation"]["delta_exchange_india"], 1000)
        self.assertEqual(h["milestone_ladder"][-1]["target_inr"], 800000)
        self.assertEqual(set(h["weapons"]),
                         {"cost_to_cost_lock", "scam_wick_shield", "news_straddle_sniper"})
        self.assertTrue(h["honesty"]["reference_claims_unverified"])
        self.assertFalse(h["real_money_order_path_exists"])

    def test_hub_embeds_the_readiness_report_when_given(self):
        r = desk.readiness(owner_go=False, paper_track_days=1,
                           forward_paper_verified=False, council_dry_runs=0,
                           exchange_setup_done=False)
        h = desk.mission_hub(readiness_report=r)
        self.assertFalse(h["readiness"]["ready_for_real_money"])
        self.assertEqual(h["council"]["bots"], 12)


class DryRunBatchTests(unittest.TestCase):
    def test_dry_run_batch_all_green(self):
        r = desk.run_dry_run_batch()
        self.assertTrue(r["all_green"], r["receipts"])
        self.assertEqual(r["total"], 24)
        self.assertEqual(r["green"], 24)
        self.assertIn("not profit", r["proof_of"])

    def test_dry_run_receipts_predict_before_verify(self):
        r = desk.run_dry_run_batch()
        for rec in r["receipts"]:
            self.assertIn("expected", rec)
            self.assertIn("actual", rec)
            self.assertTrue(rec["green"], rec)


class PaperSessionTests(unittest.TestCase):
    def test_session_receipt_is_paper_and_honest(self):
        r = desk.run_paper_session(
            session_id="paper-test-1", ts_utc="2026-12-18T12:00:00Z",
            mode="forward", data_source="delta_public_api:test",
            snapshot={"symbol": "BTCUSDT", "mark_price": 100.0,
                      "spot_price": 100.1, "mark_change_24h_pct": 1.2,
                      "volume": 5.0})
        self.assertEqual(r["schema"], "TRADING_PAPER_SESSION_V1")
        self.assertFalse(r["real_money_order_path_exists"])
        self.assertIn("not evidence of profit", r["honesty"])
        self.assertEqual(set(r["votes"]), set(desk.ALL_BOTS))

    def test_bad_snapshot_votes_all_no_fail_closed(self):
        votes = desk.paper_votes_from_snapshot({"mark_price": "junk"})
        self.assertTrue(all(v is False for v in votes.values()))

    def test_ledger_counts_only_forward_feed_days(self):
        import tempfile, os
        path = os.path.join(tempfile.mkdtemp(), "ledger.jsonl")
        for i, (mode, feed, day) in enumerate([
                ("forward", True, "2026-12-01"), ("forward", True, "2026-12-01"),
                ("forward", True, "2026-12-02"), ("forward", False, "2026-12-03"),
                ("historical", True, "2026-12-04")]):
            snap = {"symbol": "BTCUSDT", "mark_price": 100.0, "spot_price": 100.0,
                    "mark_change_24h_pct": 1.0, "volume": 1.0} if feed else None
            r = desk.run_paper_session(session_id=f"s{i}", ts_utc=day + "T12:00:00Z",
                                       mode=mode,
                                       data_source="src" if feed else "no_feed",
                                       snapshot=snap)
            desk.append_session_ledger(r, path=path)
        receipts = desk.read_session_ledger(path)
        c = desk.readiness_from_ledger(receipts)
        self.assertEqual(c["paper_track_days"], 2)   # 12-01, 12-02 only
        self.assertEqual(c["feedless_sessions"], 1)  # 12-03 never counts
        self.assertEqual(c["historical_sessions"], 1)
        self.assertFalse(c["track_ready"])

    def test_fourteen_forward_days_makes_track_ready(self):
        receipts = [{"mode": "forward", "feed_ok": True,
                     "ts_utc": f"2027-01-{d:02d}T12:00:00Z"} for d in range(1, 15)]
        c = desk.readiness_from_ledger(receipts)
        self.assertTrue(c["track_ready"])
        self.assertEqual(c["paper_track_days"], 14)
