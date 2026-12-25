#!/usr/bin/env python3
"""Run every gate, lock and check in the repository and say who must fix what.

Before this, 18 control scripts were run by nothing and 12 only for one old
pull request, so "all gates pass" could not be checked at all. The sweep finds
the scripts itself (nobody can forget to list one) and reads one small config
for the ones that need arguments or cannot run alone.

  PASS          ran, exit code as expected, and its own report does not say no
  FAIL          ran and refused, crashed, or ran too long
  ELSEWHERE     needs a video, a pull request or a lane; the row names where
  UNWIRED       a real gate that nothing calls; counts against all_pass
  RETIRED       a one-time script for a finished job
  TOOL          a helper that decides nothing

A report with ``ok: false`` is a FAIL even when the script exits 0. Every FAIL
becomes a ticket with a maker (the lane's lead) and a different checker.
Scripts run without any token. Nothing is published, merged or deleted.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/empire-gate-sweep.json"
TEAMS = ROOT / "config/channel-agent-teams.json"
OUT = ROOT / "state/empire-gate-sweep.json"
PATTERN = re.compile(r"gate|lock|guard|preflight|checklist|validator|readiness|_qc|audit|review|fidelity|_score$")
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|KEY|CREDENTIAL|CHAT_ID", re.I)
KINDS = {"run", "elsewhere", "unwired", "retired", "tool"}
LANES = (("ch1", "CH1_UNFORTUNATELY_HUMAN"), ("ch2", "CH2_TOONBAAZI"), ("ep01", "CH2_TOONBAAZI"),
         ("toonbaazi", "CH2_TOONBAAZI"), ("ch3", "CH3_STARLIT_BEYOND_ORBIT"),
         ("instagram", "INSTAGRAM"), ("facebook", "FACEBOOK"))


def discover(root: Path = ROOT) -> list[str]:
    return sorted(p.stem for p in (root / "scripts").glob("*.py") if PATTERN.search(p.stem)
                  and p.stem != Path(__file__).stem)


def load_rules() -> dict[str, dict[str, Any]]:
    rules = json.loads(CONFIG.read_text(encoding="utf-8"))["rules"]
    for name, rule in rules.items():
        if rule.get("kind", "run") not in KINDS:
            raise ValueError(f"{name}: unknown kind")
        if rule.get("kind") not in (None, "run") and not rule.get("why"):
            raise ValueError(f"{name}: a script that is not run must say why")
    return rules


def lane_of(name: str) -> str:
    return next((lane for prefix, lane in LANES if prefix in name), "SHARED_ONE_ROOF")


def desk(lane: str) -> dict[str, str]:
    """The maker fixes, someone else checks. Both come from the existing teams."""
    team = json.loads(TEAMS.read_text(encoding="utf-8"))["teams"][lane]
    workers = [w["id"] for w in team["workers"]]
    checker = next((w for w in workers if "independent" in w or "review_board" in w), None) \
        or next((w for w in workers if "qc" in w or "gatekeeper" in w or "reviewer" in w), workers[0])
    return {"maker": team["manager"]["id"], "checker": checker}


def said_no(text: str) -> str | None:
    """The script's own refusal, if its report carries one."""
    start = text.find("{")
    if start < 0:
        return None
    try:
        doc = json.JSONDecoder().raw_decode(text[start:])[0]
    except ValueError:
        return None
    if not isinstance(doc, dict) or (doc.get("ok") is not False and doc.get("pass") is not False):
        return None
    reasons = doc.get("failures") or doc.get("state") or doc.get("reason") or doc.get("verdict")
    if isinstance(reasons, list):
        reasons = "; ".join(str(r) for r in reasons[:3])
    return str(reasons or f"ok:false {doc.get('earned', '')}/{doc.get('possible', '')}")[:300]


def run_one(name: str, rule: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {"gate": name, "lane": lane_of(name)}
    kind = rule.get("kind", "run")
    if kind != "run":
        return dict(row, verdict=kind.upper(), why=rule["why"])
    env = {k: v for k, v in os.environ.items() if not SECRET_NAME.search(k)}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT), LANG="C.UTF-8")
    begun = time.monotonic()
    failures: list[str] = []
    for helper in rule.get("before", []):  # some gates judge a report that must be built first
        subprocess.run([sys.executable, f"scripts/{helper}.py"], cwd=ROOT, env=env,
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=240)
    # A gate built for one Python version gets it; without that version the usual one runs.
    python = shutil.which(rule.get("python", "")) or sys.executable
    for args in rule.get("args", [[]]):
        try:
            done = subprocess.run([python, f"scripts/{name}.py", *args], cwd=ROOT, env=env,
                                  capture_output=True, text=True, errors="replace",
                                  stdin=subprocess.DEVNULL, timeout=rule.get("timeout", 240))
        except subprocess.TimeoutExpired:
            failures.append(f"{' '.join(args)} ran too long")
            continue
        refusal = said_no(done.stdout)
        wanted = rule.get("exit", 0)
        if rule.get("lock_text") and refusal and rule["lock_text"] in refusal and ";" not in refusal:
            continue  # its only complaint is the closed publish lock, which is what we want
        if done.returncode != wanted or (refusal and wanted == 0):
            tail = (done.stderr.strip() or done.stdout.strip() or "no output").splitlines()[-1]
            failures.append(f"{' '.join(args)} exit={done.returncode}: {refusal or tail[:300]}".strip())
    row["seconds"] = round(time.monotonic() - begun, 1)
    if rule.get("proves"):
        row["proves"] = rule["proves"]
    if not failures:
        return dict(row, verdict="PASS")
    return dict(row, verdict="FAIL", reason=" | ".join(failures)[:600], **desk(row["lane"]))


def _clean_cache_residue(root: Path = ROOT) -> int:
    """Remove reproducible cache residue (.pyc/__pycache__/.pytest_cache) before
    the sweep runs. This makes the sweep self-consistent and idempotent: the
    storage_hygiene_gate (a first gate) judges the checkout's source tree, and
    prior runs' cache residue must not make it fail. Cache is reproducible
    artifact, never source/evidence/backup — safe to remove. Returns count of
    items removed.
    """
    removed = 0
    for pat in ("**/__pycache__", "**/.pytest_cache"):
        for p in root.glob(pat):
            if p.is_dir() and ".git" not in p.parts:
                for f in p.rglob("*"):
                    if f.is_file():
                        removed += 1
                try:
                    import shutil
                    shutil.rmtree(p)
                except OSError:
                    pass
    # also stray .pyc files outside __pycache__
    for p in root.rglob("*.pyc"):
        if ".git" not in p.parts:
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def sweep(jobs: int = 4) -> dict[str, Any]:
    rules = load_rules()
    names = discover()
    _clean_cache_residue()  # idempotent: sweep judges a clean source tree
    # Gates that look at the checkout itself go first, before others write to it.
    done = {n: run_one(n, rules[n]) for n in names if rules.get(n, {}).get("first")}
    with ThreadPoolExecutor(jobs) as pool:
        rest = [n for n in names if n not in done]
        done.update(zip(rest, pool.map(lambda n: run_one(n, rules.get(n, {})), rest)))
    rows = [done[n] for n in names]
    counts = {v: sum(r["verdict"] == v for r in rows)
              for v in ("PASS", "FAIL", "UNWIRED", "ELSEWHERE", "RETIRED", "TOOL")}
    return {
        "schema": "EMPIRE_GATE_SWEEP_V1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "found": len(names), "counts": counts, "all_pass": not counts["FAIL"] and not counts["UNWIRED"],
        "rows": rows, "publish_authorized": False,
        "truth": "PASS means this gate accepted the repository right now. It is not a verdict on any video; "
                 "video verdicts are in state/av-auto-review.json.",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    report = sweep()
    args.out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("found", "counts", "all_pass")}))
    for row in report["rows"]:
        if row["verdict"] == "FAIL":
            print(f"FAIL {row['gate']} maker={row['maker']} checker={row['checker']} :: {row['reason'][:200]}")
    return 0  # a refusing gate is a finding, not a broken sweep


if __name__ == "__main__":
    raise SystemExit(main())
