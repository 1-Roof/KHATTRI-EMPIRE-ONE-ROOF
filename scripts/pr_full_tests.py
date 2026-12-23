#!/usr/bin/env python3
"""Run the whole test suite for a pull request and block only what it broke.

  pr_full_tests.py --base COMMIT [--head COMMIT] [--workers N] [--summary FILE]

The suite already has failures on main, so "all green" cannot be the rule yet.
There is no list of known failures to go stale: whatever fails on the head is
run again on the head and on the base, with only the files that failed.

  NEW          fails on the head, passes or does not exist on the base: blocks
  OLD          fails on both: reported, does not block
  UNSTABLE     failed in the full run, passed again: reported, does not block

A crash, an empty run or an incomplete rerun is a failure, never a pass. Each
run uses its own fresh checkout, because the suite rewrites tracked files.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = "tests"
# Loaded into pytest. Records exact test ids, which the console output cuts.
PLUGIN = '''
import json, os

result = {"bad": {}, "passed": 0, "skipped": 0, "ran": []}

def note(report):
    text = str(getattr(report, "longrepr", "") or "").strip().splitlines()
    result["bad"].setdefault(report.nodeid, text[-1][:200] if text else report.outcome)

def pytest_runtest_logreport(report):
    if report.failed:
        note(report)
    elif report.skipped and report.when != "teardown":
        result["skipped"] += 1
    elif report.when == "call" and type(report).__name__ == "TestReport":
        result["passed"] += 1
    if report.when == "teardown":
        result["ran"].append(report.nodeid)

def pytest_collectreport(report):
    if report.failed:
        note(report)

def pytest_sessionfinish(session, exitstatus):
    if not hasattr(session.config, "workerinput"):
        result["exit"] = int(exitstatus)
        with open(os.environ["PR_FULL_TESTS_OUT"], "w") as out:
            json.dump(result, out)
'''


class RunError(Exception):
    """The suite did not run properly, so nothing can be concluded."""


def _git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise RunError(f"git {args[0]} failed: {done.stderr.strip()[-300:]}")
    return done.stdout.strip()


def checkout(repo: Path, commit: str, where: Path) -> Path:
    """A clean tree of one commit that shares objects with the repository."""
    source = Path(_git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=repo))
    where.mkdir()
    _git("init", "-q", cwd=where)
    (where / ".git/objects/info/alternates").write_text(f"{source / 'objects'}\n")
    if (source / "shallow").exists():
        (where / ".git/shallow").write_bytes((source / "shallow").read_bytes())
    _git("checkout", "-q", "--detach", commit, cwd=where)
    return where


def run(tree: Path, targets: list[str], workers: int, work: Path,
        finished: tuple[int, ...] = (0, 1)) -> dict:
    """Run pytest once and return what the plugin recorded."""
    (work / "pr_full_tests_plugin.py").write_text(PLUGIN)
    out = work / "result.json"
    out.unlink(missing_ok=True)
    env = {**os.environ, "PR_FULL_TESTS_OUT": str(out), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": str(work)}
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "pr_full_tests_plugin",
               "-p", "no:cacheprovider", "--continue-on-collection-errors", "--tb=short"]
    if workers > 1:
        command += ["-n", str(workers)]
    done = subprocess.run([*command, *targets], cwd=tree, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(done.stdout[-6000:], flush=True)
    if not out.exists():
        raise RunError(f"pytest died with exit code {done.returncode} and left no result")
    result = json.loads(out.read_text())
    # 0 all passed, 1 some failed. Interrupted, internal error, usage error and
    # "nothing collected" (5) all mean the suite was not really checked.
    if result["exit"] not in finished:
        raise RunError(f"pytest stopped with exit code {result['exit']}")
    if result["exit"] == 1 and not result["bad"]:
        raise RunError("pytest failed without naming a test")
    return result


def rerun(tree: Path, ids: list[str], work: Path) -> set[str]:
    """Which of these fail in this tree when only their own files run.

    Whole files, because pytest refuses the command for one id the base lacks.
    """
    files = sorted({i.split("::")[0] for i in ids if (tree / i.split("::")[0]).is_file()})
    if not files:
        return set()
    # The base may hold the file without any test in it yet: that is exit 5.
    result = run(tree, files, 1, work, finished=(0, 1, 5))
    known = set(result["ran"]) | set(result["bad"])
    return {i for i in ids if i in result["bad"]
            # The whole file does not load here, so this test is broken here too.
            or (i not in known and i.split("::")[0] in result["bad"])}


def classify(bad: dict[str, str], head_again: set[str], base: set[str]) -> dict[str, list[str]]:
    return {"new": sorted(i for i in bad if i in head_again and i not in base),
            "old": sorted(i for i in bad if i in base),
            "unstable": sorted(i for i in bad if i not in head_again and i not in base)}


def render(full: dict, groups: dict[str, list[str]], base: str, head: str) -> str:
    lines = ["## Full test suite", "",
             f"Head `{head[:12]}` against base `{base[:12]}`.", "",
             f"- passed: {full['passed']}", f"- failed: {len(full['bad'])}",
             f"- skipped: {full['skipped']}", ""]
    for key, title in (("new", "Broken by this pull request (blocks)"),
                       ("old", "Already broken on the base (does not block)"),
                       ("unstable", "Failed in the full run, passed when run again (does not block)")):
        lines += [f"### {title}: {len(groups[key])}", ""]
        lines += [f"- `{i}`: {full['bad'][i]}" for i in groups[key]]
        lines += [""] if groups[key] else []
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--summary", type=Path, help="append the report to this file")
    args = ap.parse_args(argv)
    repo = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="pr-full-tests-") as tmp:
        work = Path(tmp)
        try:
            head = _git("rev-parse", "--verify", f"{args.head}^{{commit}}", cwd=repo)
            base = _git("rev-parse", "--verify", f"{args.base}^{{commit}}", cwd=repo)
            full = run(checkout(repo, head, work / "full"), [TESTS], args.workers, work)
            bad = sorted(full["bad"])
            head_again = rerun(checkout(repo, head, work / "head"), bad, work) if bad else set()
            on_base = rerun(checkout(repo, base, work / "base"), bad, work) if bad else set()
        except RunError as exc:
            print(f"::error title=Full test suite did not finish::{exc}")
            return 2
    groups = classify(full["bad"], head_again, on_base)
    report = render(full, groups, base, head)
    print(report)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as out:
            out.write(report)
    # Annotations are the only part of a run that can be read without its log.
    print(f"::notice title=Full test suite::{full['passed']} passed, {len(full['bad'])} failed, "
          f"{full['skipped']} skipped")
    for name in groups["old"]:
        print(f"::warning title=Already broken on main::{name}")
    for name in groups["unstable"]:
        print(f"::warning title=Failed once, passed when run again::{name}")
    for name in groups["new"]:
        print(f"::error title=Broken by this pull request::{name}")
    return 1 if groups["new"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
