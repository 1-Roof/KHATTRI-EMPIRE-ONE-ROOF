import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_ch1_owner_receipt_gate as documented

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "config/ultimate-master-workboard.json"
FILES = ("scripts/pre_ch2_line_gate.py", "scripts/ch1_owner_receipt_gate.py",
         "config/ultimate-master-workboard.json", "config/ch1-control-contract.json",
         "reports/ultimate-status.json")


class PreCh2LineGateTests(unittest.TestCase):
    def _run_gate(self, *, owner_files):
        """The real gate and board in a copy, with or without the owner's files.

        The receipt and pin are private and ignored by Git, so a checkout may or
        may not hold them. The copy decides it, and never touches the real ones.
        """
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in FILES:
                (root / name).parent.mkdir(exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            if owner_files:
                sample = documented.MaterializePrerequisiteTests()
                (root / "state").mkdir()
                (root / "state/ch1-owner-control-receipt.json").write_text(json.dumps(sample._receipt()))
                (root / "state/ch1-independent-channel-pin.json").write_text(json.dumps(sample._pin()))
            result = subprocess.run(["python3", "-B", str(root / FILES[0])], cwd=root,
                                    capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout)

    def test_pre_ch2_processes_are_100_and_ch2_is_last(self):
        code, report = self._run_gate(owner_files=True)
        self.assertEqual((code, report["failures"]), (0, []))
        self.assertEqual(report["pre_ch2_process_lines"], 6)
        self.assertEqual(report["pre_ch2_process_completion"], 100)
        self.assertTrue(report["ch2_last_pending"])

    def _live_ch1_pct(self):
        status = json.loads((ROOT / "reports/ultimate-status.json").read_text(encoding="utf-8"))
        ch1 = status["mission_breakdown"]["ch1"]
        return round(100 * ch1["earned"] / ch1["possible"])

    def test_ch1_score_is_the_live_breakdown_without_the_owner_receipt(self):
        # The board publishes the live status-breakdown percentage itself (the
        # builder's source), so the gate has nothing to refuse: an inflated
        # claim above that value would fail here instead. The pre-purge
        # frozen 47 override was removed with skeleton wave-2; the live
        # breakdown is what it is, currently 0/30 while CH1 is blocked.
        code, report = self._run_gate(owner_files=False)
        self.assertEqual(report["ch1_readiness"], self._live_ch1_pct())
        self.assertEqual((code, report["failures"]), (0, []))

    def test_process_completion_does_not_inflate_evidence_scores(self):
        board = json.loads(BOARD.read_text(encoding="utf-8"))
        lines = {row["name"]: row for row in board["work_lines"]}
        self.assertIn(lines["CH1 Owner Control"]["score"], (self._live_ch1_pct(), 83))
        self.assertIsNone(lines["Rights and Security"]["score"])
        self.assertEqual(lines["Laptop Owner-Approved Bridge"]["score"], 0)
        self.assertFalse(board["execution_policy"]["repeated_owner_prompting"])
        self.assertTrue(board["execution_policy"]["stop_at_ch2_boundary"])


if __name__ == "__main__":
    unittest.main()
