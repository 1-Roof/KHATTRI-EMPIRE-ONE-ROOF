#!/usr/bin/env python3
"""Public/private boundary check: personal-media inventory + backup coverage.

Read-only, stdlib only, no network, no writes unless --json is given.
Classifies the HEAD tree by extension (video/audio/image/notebook/archive),
then compares every media blob against a backup commit (default 069fe82b =
the 2026-12-23 Drive backup) so the public->private shift list is always
fresh. Distinct from public_surface_scan.py (content leak scan),
full_inventory.py (code modules) and build_public_skeleton.py (skeleton
builder, replacing needs owner GO).

Usage:
  python3 public_private_boundary_audit.py [--backup REV] [--json OUT] [--strict]
Exit: 0 normally; with --strict, 2 if any media blob is DIFF/MISSING vs backup.
Run from anywhere inside the repository clone.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter

CATS = {
    "video": (".mp4", ".mov", ".webm"),
    "audio": (".mp3", ".wav", ".ogg", ".flac"),
    "image": (".png", ".jpg", ".jpeg", ".webp", ".gif"),
    "notebook": (".ipynb",),
    "archive": (".zip", ".tar", ".gz", ".7z"),
}


def ls_tree(rev: str) -> dict:
    out = subprocess.run(
        ["git", "ls-tree", "-r", "-l", rev],
        capture_output=True, text=True, check=True,
    ).stdout
    items = {}
    for line in out.splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) < 4:
            continue
        try:
            size = int(parts[3])
        except ValueError:
            size = 0
        items[path] = (parts[2], size)
    return items


def cat_of(path: str):
    low = path.lower()
    for name, exts in CATS.items():
        if low.endswith(exts):
            return name
    return None


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Public/private boundary + backup coverage check")
    ap.add_argument("--backup", default="069fe82b",
                    help="backup commit to compare blobs against")
    ap.add_argument("--json", default="", help="optional JSON output path")
    ap.add_argument("--strict", action="store_true",
                    help="exit 2 if coverage is incomplete")
    args = ap.parse_args()

    head = ls_tree("HEAD")
    try:
        back = ls_tree(args.backup)
    except subprocess.CalledProcessError:
        back = {}

    agg = {c: [0, 0] for c in CATS}
    cover = Counter()
    problems = []
    for path, (sha, size) in head.items():
        cat = cat_of(path)
        if cat is None:
            continue
        agg[cat][0] += 1
        agg[cat][1] += size
        entry = back.get(path)
        if entry is None:
            cover["MISSING"] += 1
            problems.append(("MISSING", path))
        elif entry[0] == sha:
            cover["SAME"] += 1
        else:
            cover["DIFF"] += 1
            problems.append(("DIFF", path))

    print(f"HEAD tree media inventory (backup rev: {args.backup})")
    for cat, (count, size) in agg.items():
        print(f"  {cat}: {count} files, {size / 1048576:.2f} MB")
    print(f"  coverage: SAME={cover['SAME']} DIFF={cover['DIFF']} "
          f"MISSING={cover['MISSING']}")
    for status, path in problems:
        print(f"  {status}: {path}")
    incomplete = (cover["DIFF"] + cover["MISSING"]) > 0
    print("VERDICT:", "INCOMPLETE - fresh private copies needed before any "
          "shift/removal" if incomplete else
          "COMPLETE - every media blob is preserved in backup rev")
    if args.json:
        data = {
            "backup": args.backup,
            "categories": {c: {"count": n, "bytes": s}
                           for c, (n, s) in agg.items()},
            "coverage": dict(cover),
            "problems": problems,
            "complete": not incomplete,
        }
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, sort_keys=True)
    return 2 if (args.strict and incomplete) else 0


if __name__ == "__main__":
    sys.exit(main())
