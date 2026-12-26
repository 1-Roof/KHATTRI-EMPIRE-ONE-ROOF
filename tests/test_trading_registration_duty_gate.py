"""The trading registration/duty gate must prove things and must refuse on drift.

Owner order 2026-12-25: no invented verified status, no invented credential, no
invented account. These tests pin both halves: the repo passes today, and each
guard actually fails when the thing it guards is broken.
"""
import json
import unittest
from pathlib import Path

from scripts.empire_gate_sweep import discover
from scripts.trading_registration_duty_gate import (
    check_duties,
    check_paper_evidence,
    check_fence,
    check_lock,
    check_no_broker,
    registrations,
    resolve,
    verify,
)

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


class RealRepositoryTests(unittest.TestCase):
    def test_every_check_passes_on_the_repository_as_it_is(self):
        report = verify()
        self.assertTrue(report["ok"], report["failures"])
        for name, body in report["checks"].items():
            self.assertTrue(body["ok"], f"{name}: {body['failures']}")
        self.assertEqual(report["checks"]["duties"]["trading_roles"], 72)

    def test_no_trading_account_or_credential_is_claimed(self):
        report = verify()
        self.assertIn("trading_broker_or_exchange", report["owner_gated"])
        broker = next(r for r in report["registrations"] if r["platform"] == "trading_broker_or_exchange")
        self.assertEqual(broker["state"], "OWNER_GATED")
        self.assertIn("separate explicit GO", broker["next_step"])

    def test_sweep_discovers_the_gate_so_it_cannot_go_unrun(self):
        self.assertIn("trading_registration_duty_gate", discover())


class DriftTests(unittest.TestCase):
    def test_unresolvable_tier_reference_is_a_failure(self):
        self.assertIsNotNone(resolve(load("platform-plan-mapping.json"),
                                     "config/platform-plan-mapping.json#platforms.TRADING.tiers"))
        self.assertIsNone(resolve(load("platform-plan-mapping.json"),
                                  "config/platform-plan-mapping.json#platforms.NOPE.tiers"))

    def test_role_without_the_canon_lock_fails(self):
        roster = load("empire-322-agent-roster.json")
        roster["roles"] = [dict(r) for r in roster["roles"]]
        for role in roster["roles"]:
            if role["lane"] == "trading_desk":
                role["gates"] = [g for g in role["gates"] if g != "canon_l0_real_money_lock"]
                break
        problems, _ = check_duties(roster, load("platform-plan-mapping.json"))
        self.assertTrue(any("missing gate canon_l0_real_money_lock" in p for p in problems))

    def test_role_whose_tier_points_at_the_wrong_lane_fails(self):
        roster = load("empire-322-agent-roster.json")
        roster["roles"] = [dict(r) for r in roster["roles"]]
        for role in roster["roles"]:
            if role["lane"] == "trading_desk":
                role["tier_ref"] = "config/platform-plan-mapping.json#platforms.INSTAGRAM.tiers"
                break
        problems, _ = check_duties(roster, load("platform-plan-mapping.json"))
        self.assertTrue(any("does not point at the trading Canon L0 tier" in p for p in problems))

    def test_lock_file_claiming_live_access_fails(self):
        lock = load("canon-execution-lock.json")
        lock["live_access"] = True
        self.assertTrue(any("live_access" in p for p in check_lock(lock)))

    def test_job_that_checks_out_code_or_reads_a_secret_fails(self):
        lock = load("canon-execution-lock.json")
        lock["enforcement_job"] = "report"  # the report job does check the repository out
        problems = check_lock(lock)
        self.assertTrue(any("checks the code out" in p for p in problems), problems)

    def test_a_registered_broker_integration_fails(self):
        integrations = load("integrations.json")
        integrations = dict(integrations)
        integrations["binance"] = {"mode": "rest", "required": ["BINANCE_API_KEY"], "enabled": False}
        self.assertTrue(any("broker integration" in p for p in check_no_broker(integrations)))

    def test_registration_rows_carry_a_next_step_for_owner_gated_items(self):
        rows = registrations(load("integrations.json"))
        for row in rows:
            self.assertTrue(row["next_step"])
            if row["state"] == "OWNER_GATED":
                self.assertIn("owner", row["next_step"].lower())

    def test_paper_desk_that_admits_real_money_fails(self):
        monitor = json.loads((ROOT / "state" / "trading-paper-monitor.json").read_text(encoding="utf-8"))
        ledger = (ROOT / "state" / "trading-paper-ledger.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(check_paper_evidence(monitor, ledger), [])
        monitor = dict(monitor, real_money_authorized=True)
        self.assertTrue(any("real_money_authorized" in p for p in check_paper_evidence(monitor, ledger)))

    def test_ledger_with_a_live_order_field_fails(self):
        ledger = (ROOT / "state" / "trading-paper-ledger.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertTrue(any("live order field" in p
                            for p in check_paper_evidence({"paper_only": True, "places_no_orders": True,
                                                           "real_money_authorized": False,
                                                           "engine": {"freshness": {"ok": True}}},
                                                          ledger + ['{"order_id": "x"}'])))

    def test_relaxed_name_fence_fails(self):
        text = (ROOT / "scripts" / "scoped_pr_validation.py").read_text(encoding="utf-8")
        self.assertEqual(check_fence(text), [])
        relaxed = text.replace("'scripts/trading_paper_desk.py',", "")
        self.assertTrue(any("owner authorized exactly 2" in p for p in check_fence(relaxed)))
        weakened = text.replace("FORBIDDEN_NAMES = re.compile(r'trading|finance|financial|money|bank|jarvis', re.IGNORECASE)",
                                "FORBIDDEN_NAMES = re.compile(r'financial|money|bank|jarvis', re.IGNORECASE)")
        self.assertTrue(any("no longer bans trading" in p for p in check_fence(weakened)))


if __name__ == "__main__":
    unittest.main()
