"""The workboard must agree with the status file it is built from."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_ultimate_workboard import _bootstrap_test_inputs

ROOT = Path(__file__).resolve().parents[1]
BOARD = "config/ultimate-master-workboard.json"
MIRROR = "kit-source-v11.23/app/config/ultimate-master-workboard.json"
STATUS = "reports/ultimate-status.json"
# Everything the builder reads or writes. It runs on a copy, so the tracked board
# stays as it is while other tests read it.
FILES = ("scripts/build_ultimate_workboard.py", BOARD, MIRROR, STATUS,
         "dashboard/ultimate-workboard.html", "reports/safe-improvement-queue.json",
         "config/ultimate-extreme-god-tier.json", "config/owner-intervention-budget.json",
         "config/strict-line-progression.json", "toonbaazi/production/master-workboard.json",
         "state/google-drive-owner-vault-backup-2026-11-13.json")


class ConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # reports/ is generated and ignored by Git, so a clean checkout lacks it.
        _bootstrap_test_inputs()
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        for name in FILES:
            (cls.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, cls.root / name)
        # A builder that skips the mirror must not pass on the copied one.
        (cls.root / MIRROR).write_text("{}")
        done = subprocess.run([sys.executable, "-B", "scripts/build_ultimate_workboard.py"],
                              cwd=cls.root, capture_output=True, text=True, timeout=300)
        cls.code = done.returncode
        cls.report = json.loads(done.stdout)
        cls.board = json.loads((cls.root / BOARD).read_text())
        cls.status = json.loads((cls.root / STATUS).read_text())

    def test_it_runs(self):
        self.assertEqual(self.code, 0)

    def test_overall_matches_the_status_file(self):
        scores = {row["name"]: row["earned"] for row in self.board["score_lines"]}
        self.assertEqual(scores["Overall mission completion"],
                         self.status["mission_completion_score"])

    def test_backend_matches_the_status_file(self):
        scores = {row["name"]: row["earned"] for row in self.board["score_lines"]}
        self.assertEqual(scores["Backend integrity"],
                         self.status["system_integrity_score"])

    def test_no_score_exceeds_its_possible(self):
        for row in self.board["score_lines"]:
            with self.subTest(row=row["name"]):
                self.assertLessEqual(row["earned"], row["possible"])

    def test_every_line_carries_its_possible(self):
        for row in self.board["score_lines"]:
            with self.subTest(row=row["name"]):
                self.assertIsInstance(row["possible"], int)
                self.assertGreater(row["possible"], 0)

    def test_the_kit_mirror_is_identical(self):
        self.assertEqual((self.root / BOARD).read_bytes(), (self.root / MIRROR).read_bytes(),
                         "the packaged board drifted from the master")

    def test_the_report_is_self_consistent(self):
        self.assertEqual(self.report["mission_score"],
                         self.status["mission_completion_score"])


if __name__ == "__main__":
    unittest.main()
