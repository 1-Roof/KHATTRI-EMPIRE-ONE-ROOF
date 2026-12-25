#!/usr/bin/env python3
"""Canonical recount of docs/EMPIRE-AUDIT-STATUS.md sections 1-4.

Run 42 council decision: the counting rule lives here, once, instead of
in each run's chat memory. The Status column is located by its header
name inside each section table (never by cell-text search and never by
hardcoded position), so the section-2 column literally named "Missing"
and descriptive cells that happen to equal a status word cannot be
miscounted. Unknown status values are reported and fail loud (exit 2).

Read-only. Standard library only.

Usage:
    python3 scripts/empire_audit_recount.py [path-to-status-doc] [--json]
"""

import json
import re
import sys
from pathlib import Path

VOCAB = ("Done", "Partial", "Sirf Likha", "Missing")
STATUSES = frozenset(VOCAB)
SECTION_RE = re.compile(r"^## ([1-4])\.\s")
SEPARATOR_CELL = re.compile(r"^:?-{2,}:?$")
EXPECTED_SECTIONS = {"1", "2", "3", "4"}


def _cells(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def recount_text(text: str) -> dict:
    """Count Status values in sections 1-4 of the audit status document."""
    sections: dict = {}
    unparsed: list = []
    current = None
    status_idx = None
    for raw in text.splitlines():
        if raw.startswith("## "):
            match = SECTION_RE.match(raw)
            current = match.group(1) if match else None
            status_idx = None
            continue
        if current is None or not raw.startswith("|") or "||" in raw:
            continue
        cells = _cells(raw)
        if status_idx is None:
            if "Status" in cells:
                status_idx = cells.index("Status")
                sections.setdefault(current, {v: 0 for v in VOCAB})
            continue
        if cells and all(SEPARATOR_CELL.match(c) for c in cells):
            continue
        if len(cells) <= status_idx:
            unparsed.append((current, cells[0] if cells else "", "<short row>"))
            continue
        value = cells[status_idx]
        if value in STATUSES:
            sections[current][value] += 1
        else:
            unparsed.append((current, cells[0], value))
    totals = {v: 0 for v in VOCAB}
    for counts in sections.values():
        for v in VOCAB:
            totals[v] += counts[v]
    total = sum(totals.values())
    return {
        "sections": sections,
        "totals": totals,
        "total": total,
        "asli_pct": round(totals["Done"] * 100 / total, 1) if total else 0.0,
        "likha_pct": (
            round((total - totals["Missing"]) * 100 / total, 1) if total else 0.0
        ),
        "unparsed": unparsed,
    }


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    if args:
        doc = Path(args[0])
    else:
        doc = (
            Path(__file__).resolve().parents[1]
            / "docs"
            / "EMPIRE-AUDIT-STATUS.md"
        )
    result = recount_text(doc.read_text(encoding="utf-8"))
    problems = list(result["unparsed"])
    if set(result["sections"]) != EXPECTED_SECTIONS:
        problems.append(
            (
                "<doc>",
                "<sections>",
                "expected sections 1-4, found %s" % sorted(result["sections"]),
            )
        )
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for sec in ("1", "2", "3", "4"):
            counts = result["sections"].get(sec)
            if counts:
                print(
                    "section %s: total=%d " % (sec, sum(counts.values()))
                    + " ".join("%s=%d" % (k, counts[k]) for k in VOCAB)
                )
        totals = result["totals"]
        print(
            "TOTAL: %d rows | " % result["total"]
            + " ".join("%s %d" % (k, totals[k]) for k in VOCAB)
        )
        print(
            "asli %d/%d = %.1f%% | likha %d/%d = %.1f%%"
            % (
                totals["Done"],
                result["total"],
                result["asli_pct"],
                result["total"] - totals["Missing"],
                result["total"],
                result["likha_pct"],
            )
        )
        for sec, first, value in problems:
            print(
                "UNPARSED section %s row %r: %r" % (sec, first, value),
                file=sys.stderr,
            )
    return 2 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
