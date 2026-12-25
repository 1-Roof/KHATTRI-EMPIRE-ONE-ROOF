#!/usr/bin/env python3
"""Run the whole test suite and write the one receipt the empire score reads.

Why this exists: the platform cell `tests_green` used to be
``os.environ.get("EMPIRE_TESTS_GREEN") == "1"``. Nothing in the cron sets that
variable, so the cell read ``False`` even while the whole suite was passing --
the score was blind to its own strongest evidence. A boolean nobody sets is not
a measurement.

This script runs the suite for real (or reads a junit XML a CI job already
produced), and writes ``state/empire-test-suite-receipt.json`` with the counts,
the command, the git sha and the exact time. ``scripts/overall_empire_score.py``
counts the cell only when that receipt is fresh (<= 7 days) and shows zero
failures with at least ``MIN_PASSED`` passing tests. A red suite overwrites the
receipt with a red one, so the cell goes false instead of silently ageing into a
pass.

Nothing is published, nothing is spent, no secret is read: this runs local
tests and writes one JSON file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "state" / "empire-test-suite-receipt.json"
SCHEMA = "EMPIRE_TEST_SUITE_RECEIPT_V1"
MIN_PASSED = 5000
MAX_AGE_DAYS = 7


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _git_sha() -> str:
    try:
        done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=30)
        return done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_junit(path: Path) -> dict:
    """Turn pytest's junit XML into the four numbers the receipt needs."""
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    total = failures = errors = skipped = 0
    for suite in suites:
        total += int(float(suite.get("tests") or 0))
        failures += int(float(suite.get("failures") or 0))
        errors += int(float(suite.get("errors") or 0))
        skipped += int(float(suite.get("skipped") or 0))
    passed = max(0, total - failures - errors - skipped)
    return {"total": total, "passed": passed, "failed": failures + errors, "skipped": skipped}


SUMMARY_PATTERNS = {
    "passed": re.compile(r"(\d+)\s+passed"),
    "failed": re.compile(r"(\d+)\s+failed"),
    "skipped": re.compile(r"(\d+)\s+skipped"),
    "xfailed": re.compile(r"(\d+)\s+xfailed"),
    "subtests_passed": re.compile(r"(\d+)\s+subtests?\s+passed"),
}


def parse_summary(text: str) -> dict | None:
    """Read pytest's own last line, which counts real tests, not subtest cases.

    pytest-subtests writes every subtest as its own <testcase> in the junit XML,
    so the XML's total (15,717) is not the number of tests (5,520). The summary
    line is the honest count; the XML is kept for provenance only.
    """
    lines = [ln for ln in (text or "").splitlines() if " passed" in ln or " failed" in ln or " error" in ln]
    if not lines:
        return None
    tail = lines[-1]
    found: dict[str, int] = {}
    for key, pattern in SUMMARY_PATTERNS.items():
        match = pattern.search(tail)
        found[key] = int(match.group(1)) if match else 0
    errors = re.search(r"(\d+)\s+errors?", tail)
    if errors:
        found["failed"] += int(errors.group(1))
    passed, failed = found["passed"], found["failed"]
    skipped = found["skipped"] + found["xfailed"]
    return {
        "total": passed + failed + skipped,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "subtests_passed": found["subtests_passed"],
        "source": "pytest_summary",
    }


def build_receipt(counts: dict, *, command: list[str], exit_code: int, duration_s: float,
                  started: str, junit_path: Path | None, xdist: int) -> dict:
    ok = exit_code == 0 and counts["failed"] == 0 and counts["passed"] >= MIN_PASSED
    if ok:
        verdict = "SUITE_GREEN"
        truth = (
            f"The whole suite ran in this repository at {started}: {counts['passed']} passed, "
            f"0 failed, {counts['skipped']} skipped. That is evidence of a green tree today, "
            "not a promise about tomorrow -- the receipt expires after "
            f"{MAX_AGE_DAYS} days and a red run overwrites it."
        )
    elif exit_code != 0 and counts["failed"] == 0 and counts["total"] == 0:
        verdict = "SUITE_DID_NOT_RUN"
        truth = "pytest exited non-zero without reporting a single test; nothing was proven."
    else:
        verdict = "SUITE_RED"
        truth = (
            f"{counts['failed']} of {counts['total']} tests failed at {started}. "
            "A red run is recorded as red; the score must not read it as green."
        )
    return {
        "schema": SCHEMA,
        "started_at_utc": started,
        "finished_at_utc": _now(),
        "duration_s": round(duration_s, 1),
        "command": " ".join(command),
        "python": sys.version.split()[0],
        "xdist_workers": xdist,
        "git_sha": _git_sha(),
        "counts": counts,
        "exit_code": exit_code,
        "junit_sha256": hashlib.sha256(junit_path.read_bytes()).hexdigest() if junit_path and junit_path.is_file() else "",
        "ok": ok,
        "verdict": verdict,
        "min_passed_for_score": MIN_PASSED,
        "max_age_days_for_score": MAX_AGE_DAYS,
        "authorizes_publish": False,
        "publish_authorized": False,
        "truth": truth,
    }


def run_suite(xdist: int, extra: list[str]) -> tuple[dict, int, float, str, Path]:
    started = _now()
    tmp = Path(tempfile.mkdtemp(prefix="empire-junit-"))
    junit = tmp / "suite.xml"
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests",
               f"--junitxml={junit}"]
    if xdist > 0:
        command += ["-n", str(xdist)]
    command += extra
    began = time.time()
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    duration = time.time() - began
    if done.returncode != 0 and done.stdout:
        print("\n".join((done.stdout + done.stderr).splitlines()[-25:]), file=sys.stderr)
    counts = parse_summary(done.stdout) or parse_summary(done.stderr)
    if counts is None:
        counts = parse_junit(junit) if junit.is_file() else {"total": 0, "passed": 0, "failed": 0, "skipped": 0}
    return counts, done.returncode, duration, started, junit


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the whole suite and write the score's test receipt.")
    ap.add_argument("--from-junit", help="read a junit XML a CI job already produced instead of running")
    ap.add_argument("--xdist", type=int, default=0, help="parallel workers (0 = serial)")
    ap.add_argument("--out", default=str(RECEIPT))
    ap.add_argument("pytest_args", nargs="*", help="extra arguments passed through to pytest")
    args = ap.parse_args(argv)

    if args.from_junit:
        junit = Path(args.from_junit)
        if not junit.is_file():
            print(json.dumps({"ok": False, "reason": "junit_xml_missing", "path": str(junit)}))
            return 2
        counts = parse_junit(junit)
        receipt = build_receipt(counts, command=["from-junit", str(junit)], exit_code=0 if counts["failed"] == 0 else 1,
                                duration_s=0.0, started=_now(), junit_path=junit, xdist=0)
    else:
        counts, code, duration, started, junit = run_suite(args.xdist, args.pytest_args)
        receipt = build_receipt(counts, command=receipt_command(args), exit_code=code, duration_s=duration,
                                started=started, junit_path=junit, xdist=args.xdist)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(json.dumps({k: receipt[k] for k in ("verdict", "ok", "counts", "duration_s", "git_sha", "finished_at_utc")}, indent=2))
    return 0 if receipt["ok"] else 1


def receipt_command(args: argparse.Namespace) -> list[str]:
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]
    if args.xdist > 0:
        command += ["-n", str(args.xdist)]
    return command + list(args.pytest_args)


if __name__ == "__main__":
    raise SystemExit(main())
