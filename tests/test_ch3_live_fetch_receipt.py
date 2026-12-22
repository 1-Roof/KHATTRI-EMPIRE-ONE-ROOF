import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.ch3_fact_check_gate import evaluate_asset
from scripts.ch3_live_fetch_receipt import build_receipt, validate_receipt


class CH3LiveFetchReceiptTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
        text = "A source snapshot with specific attributed information."
        self.draft = {
            "source_evidence": {
                "schema": "CH3_SOURCE_EVIDENCE_V1",
                "sources": [{
                    "source_id": "SRC-1",
                    "title": "Example primary source",
                    "url": "https://science.nasa.gov/example",
                    "captured_at_utc": (self.now - timedelta(hours=1)).isoformat(),
                    "snapshot_text": text,
                    "content_sha256": hashlib.sha256(text.encode()).hexdigest(),
                }],
                "claims": [{"claim_id": "CLAIM-1", "text": text, "source_ids": ["SRC-1"]}],
            }
        }
        self.preflight = {
            "ready_to_render": True,
            "fact_check": evaluate_asset(self.draft, now=self.now),
            "quality_gate": {"ok": True},
            "premium": {"ok": True},
        }
        self.temp = tempfile.TemporaryDirectory()
        self.draft_path = Path(self.temp.name) / "draft.json"
        self.raw = json.dumps(self.draft, sort_keys=True).encode()
        self.draft_path.write_bytes(self.raw)

    def tearDown(self):
        self.temp.cleanup()

    def make_receipt(self):
        return build_receipt(self.draft, self.preflight, draft_bytes=self.raw,
                             run_id="12345", workflow_sha="a" * 40,
                             event="schedule", now=self.now)

    def test_builds_receipt_but_never_claims_truth_or_publish_authority(self):
        receipt = self.make_receipt()
        self.assertTrue(receipt["ok"])
        self.assertTrue(receipt["fetch_step_successful"])
        self.assertFalse(receipt["fact_accuracy_verified"])
        self.assertFalse(receipt["publish_authorized"])
        self.assertTrue(validate_receipt(receipt, self.draft_path, now=self.now)["ok"])

    def test_exact_draft_change_invalidates_receipt(self):
        receipt = self.make_receipt()
        self.draft_path.write_bytes(self.raw + b" ")
        result = validate_receipt(receipt, self.draft_path, now=self.now)
        self.assertFalse(result["ok"])
        self.assertIn("receipt does not bind the current exact draft", result["failures"])

    def test_stale_receipt_is_rejected(self):
        receipt = self.make_receipt()
        late = self.now + timedelta(hours=73)
        result = validate_receipt(receipt, self.draft_path, now=late)
        self.assertFalse(result["ok"])
        self.assertIn("receipt is outside the 72-hour freshness window", result["failures"])

    def test_no_receipt_for_failed_quality_or_premium_preflight(self):
        for key in ("quality_gate", "premium"):
            preflight = dict(self.preflight)
            preflight[key] = {"ok": False}
            with self.subTest(key=key), self.assertRaises(ValueError):
                build_receipt(self.draft, preflight, draft_bytes=self.raw,
                              run_id="12345", workflow_sha="a" * 40,
                              event="schedule", now=self.now)

    def test_unknown_event_or_invalid_commit_is_rejected(self):
        for run_id, sha, event in (("x", "a" * 40, "schedule"),
                                   ("12345", "bad", "schedule"),
                                   ("12345", "a" * 40, "pull_request")):
            with self.subTest(run_id=run_id, sha=sha, event=event), self.assertRaises(ValueError):
                build_receipt(self.draft, self.preflight, draft_bytes=self.raw,
                              run_id=run_id, workflow_sha=sha, event=event, now=self.now)


if __name__ == "__main__":
    unittest.main()
