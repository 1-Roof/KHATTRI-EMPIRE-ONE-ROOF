import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import archive_provenance_gate as gate


class ArchiveProvenanceTests(unittest.TestCase):
    def test_historical_receipt_is_not_live_authority(self):
        # Behavioral invariant (2026-12-21 rewrite): the real pinned record must
        # never claim live verification; ok=True ONLY in the fully-chained state.
        # Observed reality: source commit d4195357 is orphaned -> fail-closed
        # HISTORICAL_SOURCE_UNREACHABLE. If the commit is ever re-pushed, the
        # chained state is equally acceptable — but never a forged/restore claim.
        report = gate.evaluate()
        self.assertIn(report['state'], ('HISTORICAL_RECORDED_NOT_LIVE_VERIFIED',
                                        'HISTORICAL_SOURCE_UNREACHABLE', 'BLOCKED'))
        self.assertEqual(report['source_commit'], gate.SOURCE_COMMIT)
        if report['state'] == 'HISTORICAL_RECORDED_NOT_LIVE_VERIFIED':
            self.assertTrue(report['ok'])
            self.assertIn('not live checked', report['limitations'])
        else:
            self.assertFalse(report['ok'])  # dangling provenance = never verified

    def test_chained_synthetic_record_passes_and_reports_limits(self):
        # Real reachable source commit (HEAD) + self-consistent pin -> ok=True.
        with tempfile.TemporaryDirectory() as temp:
            import hashlib
            path = Path(temp) / 'receipt.json'
            head = gate.subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=gate.ROOT,
                                       capture_output=True, text=True, timeout=10).stdout.strip()
            record = {'source_commit': head, 'tracked_files': 1, 'archive': {}, 'manifest': {},
                      'recorded_date_utc': '2026-11-13', 'scope': 'synthetic-test',
                      'limitations': ['not live checked']}
            path.write_bytes(json.dumps(record).encode())
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            with patch.object(gate, 'RECORD_SHA256', sha), patch.object(gate, 'SOURCE_COMMIT', head):
                report = gate.evaluate(path)
            self.assertTrue(report['ok'])
            self.assertEqual(report['state'], 'HISTORICAL_RECORDED_NOT_LIVE_VERIFIED')
            self.assertIn('not live checked', report['limitations'])

    def test_cli_omits_private_archive_identifiers_and_never_claims_restore(self):
        result = {'ok': True, 'state': 'HISTORICAL_RECORDED_NOT_LIVE_VERIFIED',
                  'archive': {'drive_file_id': 'synthetic-private-id', 'sha256': '9' * 64},
                  'manifest': {'drive_file_id': 'synthetic-private-manifest'},
                  'limitations': ['untrusted free text']}
        output = io.StringIO()
        with patch.object(gate, 'evaluate', return_value=result), contextlib.redirect_stdout(output):
            self.assertEqual(gate.main(), 0)
        self.assertTrue(json.loads(output.getvalue())['ok'])
        self.assertFalse(json.loads(output.getvalue())['restore_verified'])
        for private in ('synthetic-private-id', 'synthetic-private-manifest', 'drive_file_id', '9' * 64, 'untrusted free text'):
            self.assertNotIn(private, output.getvalue())
        with patch.object(gate, 'evaluate', return_value={'ok': True, 'state': 'FORGED_RESTORED'}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(gate.main(), 1)

    def test_tampering_symlinks_and_missing_commit_block(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'receipt.json'; path.write_bytes(gate.RECORD.read_bytes() + b' ')
            self.assertFalse(gate.evaluate(path)['ok'])
            path.unlink(); path.symlink_to(gate.RECORD)
            self.assertFalse(gate.evaluate(path)['ok'])
        with patch.object(gate.subprocess, 'run') as run:
            run.return_value.returncode = 1
            self.assertFalse(gate.evaluate()['ok'])


if __name__ == '__main__': unittest.main()
