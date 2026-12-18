"""The free-lifetime stack must stay free, complete, receipted and zero-laptop.

Pins (owner mandate 2026-12-18 — FREE LIFETIME, no paid anything, no laptop,
zero manual): every inventory entry is FREE with cost 0 and no laptop
dependency; the builder fails closed on any paid item; cloud backup receipts
carry hashes and owner-only marks; the one-roof doc and the plan-mapping
(PREMIUM_100 bars/tiers) reference stay wired.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from scripts import free_lifetime_stack as fls

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "FREE-LIFETIME-STACK.md"
STATE = ROOT / "state" / "free-lifetime-stack.json"
RECEIPTS = ROOT / "state" / "free-lifetime-cloud-backup-receipts.json"


class FreeOnlyGateTests(unittest.TestCase):
    def test_every_resource_is_free_with_zero_cost(self):
        for entry in fls.FREE_RESOURCES:
            with self.subTest(resource=entry["resource"]):
                self.assertEqual(entry["tier"], "FREE")
                self.assertIs(entry["paid"], False)
                self.assertEqual(entry["cost_usd"], 0)
                self.assertIs(entry["runs_without_laptop"], True)

    def test_inventory_covers_storage_hosting_live_and_notifications(self):
        blob = " ".join(r["resource"] + r["role"] for r in fls.FREE_RESOURCES)
        for needle in ("GitHub", "Google Drive", "Dropbox", "Gmail",
                       "Actions", "live"):
            with self.subTest(needle=needle):
                self.assertIn(needle, blob)

    def test_builder_refuses_paid_resources(self):
        poisoned = [dict(r) for r in fls.FREE_RESOURCES]
        poisoned[0]["paid"] = True
        import scripts.free_lifetime_stack as mod
        saved = mod.FREE_RESOURCES
        try:
            mod.FREE_RESOURCES = tuple(poisoned)
            with self.assertRaises(ValueError):
                mod.build_stack(None)
        finally:
            mod.FREE_RESOURCES = saved

    def test_builder_refuses_paid_backup(self):
        with self.assertRaises(ValueError):
            fls.build_stack([{"target": "x", "paid": True, "cost_usd": 0}])

    def test_report_verifies_clean(self):
        report = fls.build_stack(None)
        self.assertEqual(fls.verify_stack(report), [])
        self.assertEqual(report["paid_resources"], 0)
        self.assertEqual(report["total_cost_usd"], 0)
        self.assertIs(report["zero_laptop_guarantee"], True)
        self.assertIs(report["zero_manual_guarantee"], True)
        self.assertIs(report["secret_values_included"], False)
        self.assertIn("docs/PLATFORM-PLAN-MAPPING.md",
                      report["platform_plan_mapping_reference"])


class ReceiptsAndStateTests(unittest.TestCase):
    def test_committed_state_passes_the_verifier(self):
        report = json.loads(STATE.read_text(encoding="utf-8"))
        self.assertEqual(fls.verify_stack(report), [])
        self.assertEqual(report["schema"], fls.SCHEMA)
        self.assertGreaterEqual(len(report["cloud_backups"]), 4)

    def test_backup_receipts_are_hashed_owner_only_and_free(self):
        receipts = json.loads(RECEIPTS.read_text(encoding="utf-8"))
        targets = set()
        for receipt in receipts:
            with self.subTest(item=receipt["item"]):
                self.assertTrue(receipt.get("sha256"))
                self.assertIs(receipt["owner_only"], True)
                self.assertIs(receipt["paid"], False)
                self.assertEqual(receipt["cost_usd"], 0)
                targets.add(receipt["target"])
        self.assertEqual(targets, {"google_drive", "dropbox"})

    def test_state_matches_builder_schema(self):
        report = json.loads(STATE.read_text(encoding="utf-8"))
        rebuilt = fls.build_stack(report["cloud_backups"])
        for key in ("schema", "mandate", "paid_resources", "total_cost_usd",
                    "zero_laptop_guarantee", "zero_manual_guarantee"):
            self.assertEqual(report[key], rebuilt[key])


class OneRoofDocTests(unittest.TestCase):
    def test_doc_declares_the_mandate_and_free_only_policy(self):
        text = DOC.read_text(encoding="utf-8")
        for needle in ("FREE LIFETIME", "no paid", "zero manual", "zero laptop",
                       "Google Drive", "Dropbox", "GitHub", "Gmail",
                       "docs/PLATFORM-PLAN-MAPPING.md", "PREMIUM_100",
                       "docs/EMPIRE-DIRECTION.md"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
