"""The full-suite gate must catch a new failure and never hide a bad run."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import pr_full_tests as gate  # noqa: E402

GOOD = "def test_a():\n    pass\n"
BAD = "def test_a():\n    assert False, 'boom'\n"


@unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
class GateTests(unittest.TestCase):
    """Each test builds a small repository and runs the real gate on it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
            cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        self.git("rm", "-rqf", "--ignore-unmatch", ".")
        for name, text in {"tests/test_ok.py": "def test_ok():\n    pass\n", **files}.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "c", "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def check(self, base, head):
        """Return the exit code and what the owner reads."""
        out, summary = StringIO(), self.repo.parent / "summary.md"
        summary.unlink(missing_ok=True)
        here = os.getcwd()
        os.chdir(self.repo)
        try:
            # The outer run's plugins and options are not part of this check.
            with redirect_stdout(out), mock.patch.dict(
                    os.environ, {"PYTEST_ADDOPTS": "", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}):
                code = gate.main(["--base", self.commit(base), "--head", self.commit(head),
                                  "--workers", "1", "--summary", str(summary)])
        finally:
            os.chdir(here)
        self.printed = out.getvalue()
        return code, (summary.read_text() if summary.exists() else out.getvalue())

    def test_all_green_passes(self):
        code, report = self.check({}, {"tests/test_a.py": GOOD})
        self.assertEqual(code, 0)
        self.assertIn("- passed: 2", report)

    def test_failure_already_on_the_base_is_shown_but_does_not_block(self):
        code, report = self.check({"tests/test_a.py": BAD}, {"tests/test_a.py": BAD})
        self.assertEqual(code, 0)
        self.assertIn("Already broken on the base (does not block): 1", report)
        self.assertIn("::warning title=Already broken on main::tests/test_a.py::test_a", self.printed)
        self.assertIn("::notice title=Full test suite::1 passed, 1 failed, 0 skipped", self.printed)
        self.assertIn("tests/test_a.py::test_a", report)

    def test_test_that_the_change_breaks_blocks(self):
        code, report = self.check({"tests/test_a.py": GOOD}, {"tests/test_a.py": BAD})
        self.assertEqual(code, 1)
        self.assertIn("Broken by this pull request (blocks): 1", report)

    def test_new_failing_test_blocks_beside_an_old_failure(self):
        code, report = self.check(
            {"tests/test_a.py": BAD},
            {"tests/test_a.py": BAD + "\ndef test_b():\n    assert False\n", "tests/test_c.py": BAD})
        self.assertEqual(code, 1)
        self.assertIn("(blocks): 2", report)
        self.assertIn("(does not block): 1", report)

    def test_file_that_no_longer_loads_blocks(self):
        code, report = self.check({"tests/test_a.py": GOOD}, {"tests/test_a.py": "import nope_nope\n"})
        self.assertEqual(code, 1)
        self.assertIn("`tests/test_a.py`", report)

    def test_failing_subtest_blocks(self):
        text = ("import unittest\nclass T(unittest.TestCase):\n    def test_s(self):\n"
                "        for i in (1, 2):\n            with self.subTest(i=i):\n"
                "                self.assertEqual(i, {})\n")
        code, report = self.check({"tests/test_a.py": text.format("i")},
                                  {"tests/test_a.py": text.format("1")})
        self.assertEqual(code, 1)
        self.assertIn("tests/test_a.py::T::test_s", report)

    def test_the_workflow_fetches_the_history_that_tests_check(self):
        text = (Path(gate.__file__).parents[1] / ".github/workflows/pr-full-tests.yml").read_text()
        self.assertIn("fetch-depth: 0\n", text)

    def test_suite_that_cannot_run_is_a_failure(self):
        for name, files in (("broken conftest", {"tests/conftest.py": "import nope_nope\n"}),
                            ("pytest killed", {"tests/test_a.py": "import os\nos._exit(0)\n"}),
                            ("no tests at all", {"tests/test_ok.py": "\n"})):
            with self.subTest(name):
                code, shown = self.check({}, files)
                self.assertEqual(code, 2)
                self.assertIn("did not finish", shown)

    def test_unstable_test_is_reported_and_the_working_tree_is_untouched(self):
        flag = self.repo.parent / "flag"
        flaky = (f"from pathlib import Path\ndef test_a():\n    f = Path({str(flag)!r})\n"
                 "    seen = f.exists()\n    f.touch()\n    Path('tests/test_ok.py').write_text('x')\n"
                 "    assert seen\n")
        code, report = self.check({"tests/test_a.py": GOOD}, {"tests/test_a.py": flaky})
        self.assertEqual(code, 0)
        self.assertIn("passed when run again (does not block): 1", report)
        self.assertIn("::warning title=Failed once, passed when run again::tests/test_a.py::test_a", self.printed)
        self.assertEqual(self.git("status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
