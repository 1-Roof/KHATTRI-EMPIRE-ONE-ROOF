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
# Only these need the 200 MB of large media; the others stay quick without it.
MEDIA = {"ch2-daily-produce.yml", "ch2-master-release.yml", "ch2-reference-learning.yml", "facebook-daily-produce.yml",
         "empire-gate-sweep.yml", "empire-lifetime-clone.yml", "one-roof-drive-sync.yml", "one-roof-dropbox-sync.yml",
         "channel-branding-generate.yml", "empire-auto-update.yml", "non-ch1-channel-kit-operations.yml"}
ACTION_USE = "./.github/actions/private-workspace"
LOGIN = "login: ${{ secrets.GOOGLE_DRIVE_SA_JSON }}"
STEP = re.compile(r"^(?P<pad> +)- .*\n(?:(?P=pad) +.*\n|[ ]*\n|(?P=pad)#.*\n)*", re.M)


def convert(text: str, media: bool = False, branch: str = "") -> tuple[str, list[str]]:
    """The workflow working from private storage, and what still needs a person's eye."""
    notes = []

    def step(match: re.Match) -> str:
        block, pad = match.group(0), match["pad"]
        if "uses: actions/checkout@" in block or re.search(r"git fetch .*\$GITHUB_SHA", block):
            block = re.sub(r"^( +)sparse-checkout: \|\n(?:\1 +.*\n)+", "", block, flags=re.M)
            block = re.sub(r"^ +sparse-checkout-cone-mode:.*\n", "", block, flags=re.M)
            load = f"{pad}- uses: {ACTION_USE}\n{pad}  with:\n{pad}    {LOGIN}\n" + f"{pad}    media: true\n" * media
            load += f"{pad}    history: true\n" * ("fetch-depth: 0" in block)
            block = re.sub(r"^ +(?:fetch-depth: 0|filter: blob:none|# Two gates read old commits.*)\n", "", block, flags=re.M)
            block = re.sub(r"^( +)with:\n(?!\1 )", "", block, flags=re.M)  # nothing left under it
            return block.rstrip("\n") + "\n" + load + "\n"
        for name, mode in (("upload", "keep"), ("download", "fetch")):
            if f"uses: actions/{name}-artifact@" in block:
                block = re.sub(rf"uses: actions/{name}-artifact@.*", f"uses: {ACTION_USE}", block)
                block = re.sub(r"^ +(?:retention-days|if-no-files-found|github-token|compression-level|include-hidden-files|overwrite):.*\n", "",
                               block, flags=re.M)
                return re.sub(r"^( +)with:\n", rf"\1with:\n\1  mode: {mode}\n\1  {LOGIN}\n", block, flags=re.M)
        return block

    if ACTION_USE not in text:
        text = STEP.sub(step, text)
        if ACTION_USE not in text:
            notes.append("works without the files")
    else:  # the switch falls away: the private files are the only files
        text = re.sub(r"^ +if: \$\{\{ inputs\.private_workspace \}\}\n", "", text, flags=re.M)
        text = STEP.sub(lambda m: step(m) if "-artifact@" in m.group(0) else m.group(0), text)
    if branch:  # a rehearsal on another branch must take the same paths as main
        text = text.replace("github.ref_name == 'main'", f"github.ref_name == '{branch}'")
        text = text.replace("github.ref == 'refs/heads/main'", f"github.ref == 'refs/heads/{branch}'")
    if re.search(r"actions/(?:up|down)load-artifact@", text):
        notes.append("uses a public artifact")
    return text, notes


def build(root: Path, out: Path, branch: str = "") -> dict:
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
        text, notes = convert(path.read_text(encoding="utf-8"), path.name in MEDIA, branch)
        (out / WORKFLOWS / path.name).write_text(text, encoding="utf-8")
        if notes:
            open_points[path.name] = notes
    files = [p for p in out.rglob("*") if p.is_file()]
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files), "retired": sorted(RETIRED),
            "open_points": open_points}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--branch", default="", help="rehearsal: treat this branch as main")
    args = parser.parse_args()
    print(json.dumps(build(ROOT, args.out, args.branch), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
