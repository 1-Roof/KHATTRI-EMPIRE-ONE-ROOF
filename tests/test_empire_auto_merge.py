"""The auto-merger must refuse far more often than it agrees.

Every test here represents a way an auto-merge could destroy the repo.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import empire_auto_merge as am  # noqa: E402


def pr(branch="arena/x", state="open", base="main", draft=False, repo=am.REPOSITORY,
       changed_files=1):
    return {"number": 1, "state": state, "draft": draft, "changed_files": changed_files,
            "head": {"ref": branch, "sha": "a" * 40, "repo": {"full_name": repo}},
            "base": {"ref": base}}


def check(name="scoped-final", conclusion="success", app="github-actions"):
    return {"name": name, "conclusion": conclusion, "app": {"slug": app}}


FULL = check(name="full-tests")


class AutoMergeRefusalTests(unittest.TestCase):
    def decide(self, **kw):
        return am.decide(kw.get("pr", pr()), kw.get("checks", [check(), FULL]),
                         kw.get("files", [{"filename": "docs/x.md"}]))

    def test_a_clean_pr_is_allowed(self):
        ok, reasons = self.decide()
        self.assertTrue(ok, reasons)

    def test_fork_is_refused(self):
        ok, reasons = self.decide(pr=pr(repo="attacker/fork"))
        self.assertFalse(ok)

    def test_closed_pr_is_refused(self):
        self.assertFalse(self.decide(pr=pr(state="closed"))[0])

    def test_draft_is_refused(self):
        self.assertFalse(self.decide(pr=pr(draft=True))[0])

    def test_wrong_base_is_refused(self):
        self.assertFalse(self.decide(pr=pr(base="dev"))[0])

    def test_unknown_branch_prefix_is_refused(self):
        for branch in ("random/thing", "main", "hotfix/x"):
            with self.subTest(branch=branch):
                self.assertFalse(self.decide(pr=pr(branch=branch))[0])

    def test_failing_check_is_refused(self):
        self.assertFalse(self.decide(checks=[check(conclusion="failure"), FULL])[0])

    def test_pending_check_is_refused(self):
        self.assertFalse(self.decide(checks=[check(conclusion="in_progress"), FULL])[0])

    def test_no_checks_is_refused(self):
        self.assertFalse(self.decide(checks=[])[0])

    def test_workflow_file_is_refused(self):
        ok, reasons = self.decide(files=[{"filename": ".github/workflows/x.yml"}])
        self.assertFalse(ok)
        self.assertTrue(any("workflow" in r for r in reasons))

    def test_owner_publish_flag_is_refused(self):
        ok, reasons = self.decide(files=[{"filename": "config/toonbaazi-channel-lock.json"}])
        self.assertFalse(ok)
        self.assertTrue(any("publish" in r for r in reasons))

    def test_no_files_is_refused(self):
        self.assertFalse(self.decide(files=[])[0])

    def test_unsupported_check_state_is_not_treated_as_green(self):
        self.assertFalse(self.decide(checks=[check(conclusion="neutral"), FULL])[0])

    def test_every_publish_control_is_refused(self):
        for path in (
            "config/owner-publish-lock.json",
            "scripts/owner_publish_lock.py",
            "scripts/ch1_youtube_publish.py",
            "scripts/ch2_youtube_publish.py",
            "scripts/ch3_youtube_publish.py",
            "scripts/facebook_graph_publish.py",
            "scripts/instagram_graph_publish.py",
            "scripts/ch1_telegram_publish_gate.py",
            "scripts/ch1_control_gate.py",
            "scripts/ch1_daily_autopilot.py",
            "scripts/youtube_unlist_executor.py",
            "state/ch1-publish-approvals.json",
            "tests/test_owner_publish_lock.py",
            "kit-source-v11.23/app/config/toonbaazi-channel-lock.json",
            "CONFIG/Owner-Publish-Lock.json",
        ):
            with self.subTest(path=path):
                ok, reasons = self.decide(files=[{"filename": path}])
                self.assertFalse(ok)
                self.assertTrue(any("publish" in r and path in r for r in reasons), reasons)

    def test_the_merge_guard_cannot_merge_itself(self):
        for path in (
            "scripts/empire_auto_merge.py",
            "tests/test_empire_auto_merge.py",
            "scripts/scoped_pr_validation.py",
            "config/scoped-pr-test-support.json",
            "scripts/agent_authority_gate.py",
            "scripts/pr_full_tests.py",
            "tests/test_pr_full_tests.py",
        ):
            with self.subTest(path=path):
                self.assertFalse(self.decide(files=[{"filename": path}])[0])

    def test_every_file_that_calls_a_publish_api_is_protected(self):
        """A new uploader must not become auto-mergeable by having a new name."""
        api = re.compile(r"upload/youtube|youtube/v3/videos|/media_publish|/video_reels")
        callers = [p.relative_to(ROOT).as_posix()
                   for folder in ("scripts", "autopilot", "deployment", "kit-source-v11.23")
                   for p in (ROOT / folder).rglob("*.py")
                   if api.search(p.read_text(encoding="utf-8", errors="replace"))]
        self.assertGreaterEqual(len(callers), 5)
        self.assertEqual([p for p in callers if am.protected_reason(p) is None], [])

    def test_a_protected_file_hidden_among_others_is_refused(self):
        files = [{"filename": f"docs/{i}.md"} for i in range(150)]
        files.append({"filename": "config/owner-publish-lock.json"})
        self.assertFalse(self.decide(pr=pr(changed_files=151), files=files)[0])

    def test_renaming_a_lock_away_is_refused(self):
        self.assertFalse(self.decide(files=[
            {"filename": "docs/old.json", "previous_filename": "config/owner-publish-lock.json"}])[0])

    def test_incomplete_file_list_is_refused(self):
        for count in (2, None):
            with self.subTest(changed_files=count):
                self.assertFalse(self.decide(pr=pr(changed_files=count))[0])

    def test_only_the_required_check_counts_as_green(self):
        for rows in (
            [check(name="scan")],
            [check(name="scoped-pr")],
            [check(conclusion="skipped"), check(name="scan")],
            [check(app="some-other-app"), FULL],
            [check()],
            [FULL],
            [check(), check(name="full-tests", conclusion="skipped")],
            [check(), check(name="full-tests", app="some-other-app")],
        ):
            with self.subTest(rows=rows):
                self.assertFalse(self.decide(checks=rows)[0])

    def test_skipped_duplicate_beside_a_green_required_check_is_allowed(self):
        """control-plane.yml reports scoped-final twice: one real, one skipped."""
        ok, reasons = self.decide(checks=[check(), check(conclusion="skipped"), FULL])
        self.assertTrue(ok, reasons)

    def test_every_refusal_returns_a_reason(self):
        ok, reasons = self.decide(checks=[check(conclusion="failure"), FULL])
        self.assertFalse(ok)
        self.assertTrue(reasons)
        self.assertTrue(all(isinstance(r, str) for r in reasons))


class AutomationCommitTests(unittest.TestCase):
    def test_no_workflow_commit_starts_a_render_build(self) -> None:
        """Render builds on every push to main unless the message says to skip."""
        commits = [
            (path.name, line.strip())
            for path in sorted((ROOT / ".github" / "workflows").glob("*.yml"))
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip().startswith("git commit ")
        ]
        self.assertTrue(commits)
        self.assertEqual([c for c in commits if "[skip render]" not in c[1]], [])


class AutoMergeMainTests(unittest.TestCase):
    """main() against a fake GitHub: no network, and every call is recorded."""

    def run_main(self, files):
        calls = []

        def fake(method, path, body=None):
            calls.append((method, path, body))
            if method == "PUT":
                return {"merged": True, "sha": "b" * 40}
            page = int(re.search(r"[?&]page=(\d+)", path).group(1)) if "page=" in path else 1
            window = slice((page - 1) * am.PAGE_SIZE, page * am.PAGE_SIZE)
            if "/check-runs" in path:
                return {"check_runs": [check(), FULL][window]}
            if "/files" in path:
                return files[window]
            return pr(changed_files=len(files))

        with mock.patch.object(am, "_call", fake), mock.patch("builtins.print"), \
                mock.patch.object(sys, "argv", ["empire_auto_merge.py", "1"]):
            code = am.main()
        return code, [c for c in calls if c[0] == "PUT"]

    def test_an_ordinary_pr_is_merged_at_the_checked_head_only(self):
        code, merges = self.run_main([{"filename": "docs/x.md"}])
        self.assertEqual(code, 0)
        self.assertEqual(len(merges), 1)
        self.assertEqual(merges[0][2]["sha"], "a" * 40)

    def test_a_lock_change_on_page_two_never_reaches_the_merge_call(self):
        files = [{"filename": f"docs/{i}.md"} for i in range(100)]
        files.append({"filename": "config/owner-publish-lock.json"})
        code, merges = self.run_main(files)
        self.assertEqual(code, 1)
        self.assertEqual(merges, [])


if __name__ == "__main__":
    unittest.main()
