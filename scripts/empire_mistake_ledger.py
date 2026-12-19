#!/usr/bin/env python3
"""empire_mistake_ledger — Owner: "tu jo baar baar galti kar raha h kyun kar raha h".

Every owner correction is recorded with its ROOT CAUSE and converted into a
machine rule with a test gate. Rules are checked by the auto-improve loop at
every step so the same mistake class cannot repeat silently.

Usage:
  python3 scripts/empire_mistake_ledger.py add --correction "..." --root "..." --rule "..."
  python3 scripts/empire_mistake_ledger.py rules
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "state" / "mistake-ledger.jsonl"
RULES = ROOT / "config" / "mistake-rules.json"

# Seeded from real owner corrections (2026-12-19 style drift is the latest).
SEED = [
    {
        "id": "style-2d-flat-not-3d-cgi",
        "correction": "jo select kiya tha vo 2.5D tha... yeh 3D CGI hai ghatiya",
        "root_cause": "locked-spec drift: spec text ('3D-CGI Pixar') overrode the owner-selected REFERENCE AESTHETIC (2D flat animation)",
        "rule": "art output must pass the 2D-flat/CEL look gate (quantized flats + lineart) before delivery; owner-selected references are the ground truth over spec text",
        "gate": "ig_cel_style_filter applied + style-metric check",
        "status": "implemented",
    },
    {
        "id": "no-repetitive-outputs",
        "correction": "bar bar same ghatiya bhej raha h tu",
        "root_cause": "shipping minor variants of the same deliverable type",
        "rule": "two consecutive deliverables must differ in kind (scene/mood/topic), not just parameters",
        "gate": "deliverable-kind uniqueness check",
        "status": "active",
    },
    {
        "id": "no-claims-without-evidence",
        "correction": "bina evidence achieved claim mat karo",
        "root_cause": "reporting intent as result",
        "rule": "every 'done/achieved' claim carries a file/test/link evidence reference",
        "gate": "10x tracker claimable_improvement + report evidence refs",
        "status": "active",
    },
    {
        "id": "no-video-review-requests",
        "correction": "User se videos, DP ya banners review mat karwao",
        "root_cause": "asking owner to verdict pipeline outputs",
        "rule": "deliver links without asking for reviews; only unavoidable owner actions may be requested",
        "gate": "report template owner-action whitelist",
        "status": "active",
    },
]


def ensure_rules() -> dict:
    RULES.parent.mkdir(exist_ok=True)
    if RULES.exists():
        return json.loads(RULES.read_text(encoding="utf-8"))
    data = {"schema": "EMPIRE_MISTAKE_RULES_V1", "rules": SEED}
    RULES.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def add(correction: str, root: str, rule: str) -> dict:
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "correction": correction, "root_cause": root, "rule": rule, "status": "active"}
    LEDGER.parent.mkdir(exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    data = ensure_rules()
    data["rules"].append({"id": f"ledger-{int(time.time())}", **entry})
    RULES.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--correction", required=True)
    a.add_argument("--root", required=True)
    a.add_argument("--rule", required=True)
    sub.add_parser("rules")
    args = ap.parse_args()
    if args.cmd == "add":
        print(json.dumps(add(args.correction, args.root, args.rule), indent=2, ensure_ascii=False))
    else:
        data = ensure_rules()
        print(json.dumps({"count": len(data["rules"]),
                          "ids": [r["id"] for r in data["rules"]]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
