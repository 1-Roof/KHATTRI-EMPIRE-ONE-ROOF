#!/usr/bin/env python3
"""Auto-merge a green, scoped, owner-branch pull request.

Refuses unless every one of these holds:
  * the PR is open, from this repository (never a fork)
  * head branch starts with an allowed prefix
  * the `scoped-final` GitHub Actions check has completed successfully; that
    check is what enforces the scoped validator's path allowlist
  * the `full-tests` check has completed successfully; that check runs the whole
    suite and fails on anything the pull request breaks
  * no check is failing or pending
  * the complete list of changed files was read
  * no protected path is touched: workflows, the owner publish locks, any
    publisher or approval gate, or this merge guard itself

A refused pull request is simply left open for the owner to merge by hand.
Never force-pushes, never merges a red build, never merges a fork.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from fnmatch import fnmatchcase

REPOSITORY = "1-Roof/KHATTRI-EMPIRE-ONE-ROOF"
API = "https://api.github.com"
ALLOWED_PREFIXES = ("arena/", "auto/", "fix/")
GREEN_STATES = {"success"}
BLOCKING_STATES = {"failure", "error", "cancelled", "timed_out", "action_required",
                   "startup_failure", "stale"}
# One green check of any kind is not enough. scoped-final runs last and fails
# unless the scoped regressions passed for the exact head; full-tests fails when
# the pull request breaks any test in the whole suite.
REQUIRED_CHECKS = ("scoped-final", "full-tests")
REQUIRED_CHECK_APP = "github-actions"
PAGE_SIZE = 100
MAX_PAGES = 30  # GitHub lists at most 3000 files for one pull request.

# Only the owner merges changes to these. Patterns match the lower-cased file
# name in any directory, so the kit copies and the tests are covered too.
PUBLISH_PATTERNS = (
    "*publish*", "*approv*", "*unlist*", "*upload*",
    "*-lock.json", "*_lock.py",
    "*control_gate*.py", "*daily_autopilot*.py", "channel_thumbnail_toolkit.py",
    "main.py", "worker.py", "laptop_24x7_worker.py",
)
GUARD_PATTERNS = (
    "*empire_auto_merge.py", "*empire_auto_fix.py",
    "*agent_authority_gate.py", "agent-authority-matrix.json", "*agent_guard.py",
    "*scoped_pr_validation.py", "scoped-pr-test-support.json", "*main_scoped_audit.py",
    "*pr_full_tests.py",
)


def _token() -> str:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if not token:
        raise SystemExit("no token")
    return token


def _call(method: str, path: str, body: dict | None = None) -> object:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path, data=data, method=method,
        headers={"Authorization": f"Bearer {_token()}",
                 "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        return {"_error": exc.code, "_body": exc.read()[:400].decode("utf-8", "replace")}


def _call_pages(path: str, key: str | None = None) -> list[dict] | None:
    """Read every page of a list endpoint. None means the list is unusable."""
    rows: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        doc = _call("GET", f"{path}?per_page={PAGE_SIZE}&page={page}")
        batch = doc.get(key) if key and isinstance(doc, dict) else doc
        if not isinstance(batch, list):
            return None
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            return rows
    return rows


def protected_reason(path: str) -> str | None:
    """Why this path may only be merged by the owner, or None if it is ordinary."""
    lowered = path.lower()
    name = lowered.rsplit("/", 1)[-1]
    if lowered.startswith(".github/"):
        return "touches workflow files"
    if any(fnmatchcase(name, pattern) for pattern in PUBLISH_PATTERNS):
        return "touches the owner publish controls"
    if any(fnmatchcase(name, pattern) for pattern in GUARD_PATTERNS):
        return "touches the auto-merge guard"
    return None


def _required_check_passed(checks: list[dict], name: str) -> bool:
    return any(c.get("name") == name
               and (c.get("app") or {}).get("slug") == REQUIRED_CHECK_APP
               and (c.get("conclusion") or "").lower() in GREEN_STATES
               for c in checks)


def decide(pr: dict, checks: list[dict], files: list[dict]) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if pr.get("state") != "open":
        reasons.append("not open")
    head = pr.get("head") or {}
    base = pr.get("base") or {}
    if head.get("repo", {}).get("full_name") != REPOSITORY:
        reasons.append("head is not this repository")
    if base.get("ref") != "main":
        reasons.append("base is not main")
    ref = (head.get("ref") or "")
    if not ref.startswith(ALLOWED_PREFIXES):
        reasons.append(f"branch {ref!r} is not an allowed auto-merge branch")
    if pr.get("draft"):
        reasons.append("draft")

    failing = [c.get("name") for c in checks
               if (c.get("conclusion") or c.get("state") or "").lower() in BLOCKING_STATES]
    if failing:
        reasons.append("failing checks: " + ", ".join(sorted(map(str, failing))))
    pending = [c.get("name") for c in checks
               if (c.get("conclusion") or c.get("state") or "").lower() in
               ("pending", "queued", "in_progress", "expected", "")]
    if pending:
        reasons.append("pending checks: " + ", ".join(sorted(map(str, pending))))
    if not checks:
        reasons.append("no checks at all")
    for name in REQUIRED_CHECKS:
        if checks and not _required_check_passed(checks, name):
            reasons.append(f"required check {name!r} has not succeeded")

    if not files:
        reasons.append("no files changed")
    elif pr.get("changed_files") != len(files):
        reasons.append(f"incomplete file list: read {len(files)} of {pr.get('changed_files')}")
    # A rename also reports the old path: moving a lock away counts as touching it.
    blocked: dict[str, set[str]] = {}
    for item in files:
        for path in (item.get("filename"), item.get("previous_filename")):
            reason = protected_reason(path) if path else None
            if reason:
                blocked.setdefault(reason, set()).add(path)
    for reason, paths in sorted(blocked.items()):
        reasons.append(f"{reason}: " + ", ".join(sorted(paths)))
    return (not reasons), reasons


def main() -> int:
    pr_number = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if not pr_number:
        print(json.dumps({"ok": True, "skipped": "no PR number supplied"}))
        return 0
    pr = _call("GET", f"/repos/{REPOSITORY}/pulls/{pr_number}")
    if "_error" in pr:
        print(json.dumps({"ok": False, "error": "pr fetch failed", "detail": pr}))
        return 2
    head_sha = pr["head"]["sha"]
    checks = _call_pages(f"/repos/{REPOSITORY}/commits/{head_sha}/check-runs", "check_runs")
    files = _call_pages(f"/repos/{REPOSITORY}/pulls/{pr_number}/files")
    ok, reasons = decide(pr, checks or [], files or [])
    result = {"ok": ok, "pr": pr_number, "branch": pr["head"]["ref"], "reasons": reasons}
    if not ok:
        print(json.dumps(result, indent=2))
        return 1
    merged = _call("PUT", f"/repos/{REPOSITORY}/pulls/{pr_number}/merge",
                   # GitHub refuses the merge if the branch moved after the checks.
                   {"merge_method": "squash", "sha": head_sha})
    if "_error" in merged or not merged.get("merged"):
        result.update({"ok": False, "merge_failed": merged})
        print(json.dumps(result, indent=2))
        return 3
    result["merged"] = True
    result["merge_sha"] = merged.get("sha")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
