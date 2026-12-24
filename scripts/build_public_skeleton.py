#!/usr/bin/env python3
"""Build the public skeleton of this repository in another folder.

  python3 scripts/build_public_skeleton.py --out DIR

The skeleton holds the name, the licence, the security policy and the workflows.
Every workflow gets one extra step that loads the working files from the owner's
private Drive. Nothing in this repository is changed or deleted: replacing the
public files with the result needs the owner's GO.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ".github/workflows"
ACTION = ".github/actions/private-workspace"
KEEP = ("README.md", "LICENSE", "SECURITY.md", ".github/dependabot.yml",
        *(f"{ACTION}/{n}" for n in ("action.yml", "main.js", "post.js", "workspace.py")))
# They check pull requests against the public files, which will not be there.
RETIRED = {"control-plane.yml", "pr-full-tests.yml", "public-surface-gate.yml", "dependency-review-baseline.yml",
           "codeql.yml"}
CHECKOUT = re.compile(r"^(?P<pad> +)- (?:name: .*\n(?P=pad)  )?uses: actions/checkout@.*\n(?:(?P=pad)  .*\n|\n(?=(?P=pad)  ))*", re.M)
STEP = ("{pad}- uses: ./.github/actions/private-workspace\n{pad}  with:\n"
        "{pad}    login: ${{{{ secrets.GOOGLE_DRIVE_SA_JSON }}}}\n{pad}    media: true\n")


def convert(text: str) -> tuple[str, list[str]]:
    """The workflow with the loading step, and what still needs a person's eye."""
    notes = []
    if "private-workspace" not in text:
        text, count = CHECKOUT.subn(lambda m: m.group(0).rstrip("\n") + "\n" + STEP.format(pad=m["pad"]) + "\n", text)
        if not count:
            notes.append("has no checkout step")
    else:  # the switch falls away: the private files are the only files
        text = re.sub(r"^ +if: \$\{\{ inputs\.private_workspace \}\}\n", "", text, flags=re.M)
    if "fetch-depth: 0" in text:
        notes.append("reads git history, which the private files do not carry")
    if re.search(r"git fetch .*GITHUB_SHA", text):
        notes.append("fetches its own commit")
    if "actions/upload-artifact" in text:
        notes.append("uploads an artifact, which anyone signed in to GitHub can download")
    return text, notes


def build(root: Path, out: Path) -> dict:
    if out.exists() and any(out.iterdir()):
        raise SystemExit("the output folder is not empty")
    for name in KEEP:
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / name, out / name)
    (out / WORKFLOWS).mkdir(parents=True)
    open_points = {}
    for path in sorted((root / WORKFLOWS).glob("*.yml")):
        if path.name in RETIRED:
            continue
        text, notes = convert(path.read_text(encoding="utf-8"))
        (out / WORKFLOWS / path.name).write_text(text, encoding="utf-8")
        if notes:
            open_points[path.name] = notes
    files = [p for p in out.rglob("*") if p.is_file()]
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files), "retired": sorted(RETIRED),
            "open_points": open_points}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(build(ROOT, parser.parse_args().out), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
