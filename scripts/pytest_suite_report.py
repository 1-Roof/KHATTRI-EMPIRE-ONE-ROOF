#!/usr/bin/env python3
"""Turn a full `pytest --junitxml` run into one honest, reviewable record.

The Empire's pending list has carried "full repository pytest suite not
executed (bounded 52-test gate subset green only)" since 2026-12-23. A green
52-test subset says nothing about the other ~5500 tests, so the claim could not
be checked. This script makes the whole suite checkable: it reads the JUnit XML
a real run produced and writes a compact JSON record -- totals, per-file
outcomes, every failure with its line, and the slowest tests -- so the number in
the audit doc is traceable to a run instead of to a memory.

Usage:
    python3 scripts/pytest_suite_report.py /tmp/full-suite.xml \
        --out state/full-pytest-suite-<date>.json
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _outcome(case: ET.Element) -> tuple[str, str]:
    """(outcome, detail) for one <testcase>."""
    for tag, label in (("failure", "failed"), ("error", "error"), ("skipped", "skipped")):
        child = case.find(tag)
        if child is not None:
            detail = (child.get("message") or "").strip()
            if tag == "skipped":
                # pytest writes the skip reason as the message; empty == plain skip
                return ("skipped", detail or "skipped")
            return (label, detail.replace("\n", " ")[:400])
    return ("passed", "")


def summarise(xml_path: Path) -> dict:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root

    counts: Counter[str] = Counter()
    per_file: dict[str, Counter[str]] = {}
    failures: list[dict] = []
    slowest: list[dict] = []
    total_time = 0.0

    for case in suite.iter("testcase"):
        outcome, detail = _outcome(case)
        counts[outcome] += 1
        file_name = str(case.get("file") or case.get("classname") or "unknown")
        per_file.setdefault(file_name, Counter())[outcome] += 1
        try:
            seconds = float(case.get("time") or 0.0)
        except ValueError:
            seconds = 0.0
        total_time += seconds
        name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
        if outcome in ("failed", "error"):
            failures.append({"test": name, "file": file_name,
                             "outcome": outcome, "detail": detail})
        slowest.append({"test": name, "seconds": round(seconds, 2)})

    slowest.sort(key=lambda x: x["seconds"], reverse=True)
    executed = counts["passed"] + counts["failed"] + counts["error"]
    return {
        "schema": "ONE_ROOF_FULL_PYTEST_SUITE_V1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_xml": str(xml_path),
        "totals": {
            "collected": sum(counts.values()),
            "executed": executed,
            "passed": counts["passed"],
            "failed": counts["failed"],
            "errors": counts["error"],
            "skipped": counts["skipped"],
            "pass_rate_of_executed": (
                round(100.0 * counts["passed"] / executed, 2) if executed else None
            ),
            "wall_seconds_summed": round(total_time, 1),
        },
        "failures": failures,
        "failures_by_file": dict(sorted(
            Counter(f["file"] for f in failures).items(), key=lambda kv: -kv[1]
        )),
        "files_with_failures": sorted({f["file"] for f in failures}),
        "slowest_tests": slowest[:15],
        "honesty": (
            "Counts come from the JUnit XML this run wrote; skipped includes "
            "pytest.importorskip and environment guards. A green subset elsewhere "
            "in the repo does not override anything here."
        ),
        "authorizes_publish": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Summarise a pytest JUnit XML run")
    ap.add_argument("xml", help="path to the --junitxml output")
    ap.add_argument("--out", default=None, help="write the JSON record here")
    args = ap.parse_args(argv)

    xml_path = Path(args.xml)
    if not xml_path.is_file():
        print(json.dumps({"ok": False, "reason": "xml_missing", "path": str(xml_path)}))
        return 2
    report = summarise(xml_path)
    report["ok"] = report["totals"]["failed"] == 0 and report["totals"]["errors"] == 0
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        report["written_to"] = str(out)
    print(json.dumps({k: report[k] for k in ("ok", "totals", "failures_by_file")}, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
