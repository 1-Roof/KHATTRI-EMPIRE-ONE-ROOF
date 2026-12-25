"""The scoped-restore verifier must fail closed on every weak receipt."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import restore_receipt_verifier as verifier  # noqa: E402

# One hour behind the real clock: owner_doctor rejects future-dated receipts
# against the real now, independent of the injected verify() instant.
NOW = datetime.now(timezone.utc) - timedelta(hours=1)
SHA = "e815e94030de309c93d635b5f141275f7913ca4a0d0fea2aee85d9ad02ae9ded"
MD5 = "54b4f2708c9ae68af446c5db911580ab"
SCOPE = "scoped-project-backup-restore-not-full-disaster-recovery"


def valid_receipt(**overrides):
    data = {
        "schema": 1,
        "tested_at": NOW.isoformat(),
        "source_provider": "google_drive",
        "source_artifact_class": "toonbaazi_longform_blueprint_guidance_backup",
        "provider_metadata_verified_at": NOW.isoformat(),
        "source_md5": MD5,
        "source_owned_by_owner": True,
        "source_trashed": False,
        "source_sha256": SHA,
        "restored_sha256": SHA,
        "bytes": 41104,
        "restore_opened": True,
        "archive_test_passed": True,
        "expected_entry_count": 11,
        "opened_entry_count": 11,
        "scope": SCOPE,
        "cloud_mutation": False,
        "personal_data_in_receipt": False,
        "finance_or_trading_touched": False,
    }
    data.update(overrides)
    return data


class RestoreReceiptVerifierTests(unittest.TestCase):
    def verify(self, data=None, raw=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "receipt.json"
            if raw is not None:
                path.write_text(raw, encoding="utf-8")
            elif data is not None:
                path.write_text(json.dumps(data), encoding="utf-8")
            return verifier.verify(path, NOW)

    def test_fresh_complete_receipt_passes(self):
        result = self.verify(valid_receipt())
        self.assertTrue(result["restore_ready"])
        self.assertEqual(result["state"], "PASS")
        self.assertTrue(result["fresh"])
        self.assertTrue(result["full_entry_open"])
        self.assertTrue(result["archive_test_passed"])
        self.assertFalse(result["provider_or_restore_authenticated"])
        self.assertFalse(result["full_disaster_recovery_proven"])

    def test_missing_receipt_is_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            result = verifier.verify(Path(directory) / "absent.json", NOW)
        self.assertFalse(result["restore_ready"])
        self.assertEqual(result["state"], "BLOCKED")

    def test_malformed_receipt_is_blocked(self):
        result = self.verify(raw="{not json")
        self.assertFalse(result["restore_ready"])

    def test_stale_receipt_is_blocked_even_when_well_formed(self):
        old = (NOW - timedelta(days=91)).isoformat()
        result = self.verify(valid_receipt(tested_at=old, provider_metadata_verified_at=old))
        self.assertTrue(result["structure_valid"])
        self.assertFalse(result["fresh"])
        self.assertFalse(result["restore_ready"])

    def test_partial_open_is_blocked(self):
        result = self.verify(valid_receipt(opened_entry_count=1))
        self.assertTrue(result["structure_valid"])
        self.assertFalse(result["full_entry_open"])
        self.assertFalse(result["restore_ready"])

    def test_hash_mismatch_is_blocked(self):
        result = self.verify(valid_receipt(restored_sha256="0" * 64))
        self.assertFalse(result["declared_hashes_match"])
        self.assertFalse(result["restore_ready"])

    def test_unclaimed_restore_is_blocked(self):
        result = self.verify(valid_receipt(restore_opened=False, archive_test_passed=False))
        self.assertFalse(result["restore_ready"])

    def test_wrong_scope_is_blocked(self):
        result = self.verify(valid_receipt(scope="full-disaster-recovery"))
        self.assertIsNone(result["scope"])
        self.assertFalse(result["restore_ready"])

    def test_future_tested_at_is_blocked(self):
        future = (NOW + timedelta(days=1)).isoformat()
        result = self.verify(valid_receipt(tested_at=future,
                                           provider_metadata_verified_at=future))
        self.assertFalse(result["restore_ready"])


if __name__ == "__main__":
    unittest.main()
