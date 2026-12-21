import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import quality_mandate_check as audit


class RightsEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ev = self.root / "state" / "rights-evidence"
        self.ev.mkdir(parents=True)
        self.audio_dir = self.root / "runtime" / "ig-memory-flix" / "reel-the-visit" / "series"
        self.audio_dir.mkdir(parents=True)
        (self.audio_dir / "bed.wav").write_bytes(b"real-audio-bytes")

    def tearDown(self):
        self.tmp.cleanup()

    def run_t5(self):
        results = []
        with mock.patch.object(audit, "ROOT", str(self.root)), mock.patch.object(
            audit, "rec", side_effect=lambda *args: results.append(args)
        ):
            audit.t5_rights()
        return results[-1]

    def test_missing_receipts_fail_without_autocreating_rights_claims(self):
        result = self.run_t5()
        self.assertFalse(result[2])
        self.assertFalse((self.ev / "audio-file.json").exists())
        self.assertFalse((self.ev / "music-synthesis.json").exists())

    def test_matching_metadata_does_not_self_certify_legal_rights(self):
        payload = {
            "asset": "bed.wav",
            "sha256": hashlib.sha256(b"real-audio-bytes").hexdigest(),
            "platform": "instagram",
            "intended_use": "reel audio",
            "licence": "owner-created original",
        }
        (self.ev / "audio-file.json").write_text(json.dumps(payload))
        result = self.run_t5()
        self.assertFalse(result[2], "hash alone must not self-certify legal rights")

        payload.update({
            "reviewer_identity": "reviewer-1",
            "reviewed_at_utc": "2026-12-01T00:00:00Z",
            "rights_basis_evidence": "signed source record",
        })
        (self.ev / "audio-file.json").write_text(json.dumps(payload))
        result = self.run_t5()
        self.assertFalse(result[2])
        self.assertEqual(result[6], "UNVERIFIED")
        self.assertIn("metadata-consistent=True", result[4])

    def test_malformed_receipt_fails_closed_without_crashing(self):
        (self.ev / "audio-file.json").write_text("not-json")
        result = self.run_t5()
        self.assertFalse(result[2])
        self.assertIn("audio-file", result[4])

    def test_stale_audio_hash_is_rejected_even_with_review_fields(self):
        payload = {
            "asset": "bed.wav",
            "sha256": "0" * 64,
            "platform": "instagram",
            "intended_use": "reel audio",
            "licence": "owner-created original",
            "reviewer_identity": "reviewer-1",
            "reviewed_at_utc": "2026-12-01T00:00:00Z",
            "rights_basis_evidence": "signed source record",
        }
        (self.ev / "audio-file.json").write_text(json.dumps(payload))
        self.assertFalse(self.run_t5()[2])


if __name__ == "__main__":
    unittest.main()
