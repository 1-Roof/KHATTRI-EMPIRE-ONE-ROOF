#!/usr/bin/env python3
"""Correct the heartbeat with what GitHub says really happened.

``workflow_heartbeat.py`` counts a lane as LIVE when its cron exists and its
state file is fresh. That is not enough: on 2026-12-23 it called Facebook and
the token lane LIVE although their last runs had failed. This script reads the
run history and rewrites the same two files:

  LIVE         evidence fresh, last finished run succeeded
  FAILING      the last finished run failed
  WIRED-IDLE   a cron exists but there is no fresh evidence
  UNCONFIRMED  the run history could not be read; never counted as live

It also records the longest silence of every lane in the last 24 hours, because
GitHub drops most scheduled ticks and "scheduled" is not the same as "ran".
Read-only on GitHub. Publishes nothing.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import workflow_heartbeat as heartbeat  # noqa: E402

REPO = "1-Roof/KHATTRI-EMPIRE-ONE-ROOF"
WINDOW = timedelta(hours=24)
FINISHED = {"success", "failure", "timed_out", "startup_failure"}

# Lanes the first heartbeat never listed. They prove themselves by their runs.
EXTRA = {
    "ORCHESTRATOR": "empire-agent-dispatch.yml",
    "AUTO-OPS": "empire-auto-ops.yml",
    "AI-BRAIN": "empire-ai-brain-proof.yml",
    "DRIVE-SYNC": "one-roof-drive-sync.yml",
    "DROPBOX-SYNC": "one-roof-dropbox-sync.yml",
    "GATE-SWEEP": "empire-gate-sweep.yml",
}


def fetch_runs(workflow: str, token: str, now: datetime | None = None) -> list[dict[str, Any]]:
    """Newest first, until a page reaches past the window.

    One page is 100 runs. The watchdog runs more often than that in a day, and
    the runs left out looked like 8.7 hours of silence.
    """
    start = (now or datetime.now(timezone.utc)) - WINDOW
    runs: list[dict[str, Any]] = []
    for page in range(1, 11):
        rows = _page(workflow, token, page)
        runs += rows
        if len(rows) < 100 or datetime.fromisoformat(rows[-1]["created_at"].replace("Z", "+00:00")) <= start:
            break
    return runs


def _page(workflow: str, token: str, page: int) -> list[dict[str, Any]]:
    url = (f"https://api.github.com/repos/{REPO}/actions/workflows/{workflow}"
           f"/runs?branch=main&per_page=100&page={page}")
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "khattri-empire-live-truth/1.0",
        "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8")).get("workflow_runs") or []


def summarise(runs: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Last finished run, plus the longest silence inside the window."""
    stamps = []
    for run in runs:
        created = datetime.fromisoformat(str(run["created_at"]).replace("Z", "+00:00"))
        stamps.append((created, run))
    stamps.sort(key=lambda row: row[0])
    finished = [row for row in stamps if row[1].get("conclusion") in FINISHED]
    start = now - WINDOW
    # A cancelled or skipped run did no work, so it does not end a silence.
    worked = [t for t, run in stamps if run.get("conclusion") not in ("cancelled", "skipped")]
    inside = [t for t in worked if t > start]
    before = [t for t in worked if t <= start]
    marks = [max(before) if before else start, *inside, now]
    last = finished[-1] if finished else None
    return {
        "last_result": last[1]["conclusion"] if last else None,
        "last_run_url": last[1].get("html_url") if last else None,
        "last_run_age_hours": round((now - last[0]).total_seconds() / 3600, 1) if last else None,
        "runs_24h": len(inside),
        "longest_silence_24h_hours": round(
            max((b - a).total_seconds() for a, b in zip(marks, marks[1:])) / 3600, 1),
    }


def judge(row: dict[str, Any], facts: dict[str, Any] | None) -> str:
    if row.get("status") == "BLOCKED":
        return "BLOCKED"
    if facts is None or facts["last_result"] is None:
        return "UNCONFIRMED"
    if facts["last_result"] != "success":
        return "FAILING"
    return "LIVE" if row["fresh"] else "WIRED-IDLE"


def amend(doc: dict[str, Any], fetch: Callable[[str], list[dict[str, Any]]],
          now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    rows = [dict(row) for row in doc["lanes"]]
    rows += [{"lane": lane, "workflow": f".github/workflows/{name}", "evidence": "run history",
              "wired": True, "fresh": False, "age_hours": None, "status": "", "state_hint": "run history"}
             for lane, name in EXTRA.items()]
    for row in rows:
        try:
            facts = summarise(fetch(Path(row["workflow"]).name), now)
        except Exception as exc:  # noqa: BLE001 - one unreadable lane must not hide the rest
            facts, row["read_error"] = None, type(exc).__name__
        if facts:
            row.update(facts)
            if row["lane"] in EXTRA:
                row["age_hours"] = facts["last_run_age_hours"]
                row["fresh"] = row["age_hours"] is not None and row["age_hours"] <= 24
        row["status"] = judge(row, facts)
    live = sum(row["status"] == "LIVE" for row in rows)
    doc = dict(doc, schema="WORKFLOW_HEARTBEAT_V2", lanes=rows, lanes_passed=live,
               lanes_total=len(rows), percent=round(100.0 * live / len(rows), 1),
               run_history_checked_at_utc=now.isoformat(timespec="seconds"))
    doc["truth"] = (
        "LIVE needs a fresh state file and a last finished run that succeeded. Runs start on a "
        "free, best-effort schedule, so longest_silence_24h_hours is the real cadence. This is "
        "schedule plus heartbeat plus catch-up, not guaranteed 24/7.")
    return doc


def render(doc: dict[str, Any]) -> str:
    lines = ["# WORKFLOW HEARTBEAT — what runs without you", "",
             f"Generated `{doc['run_history_checked_at_utc']}`  ·  "
             f"**{doc['lanes_passed']}/{doc['lanes_total']} lanes live = {doc['percent']}%**", "",
             doc["truth"], "",
             "| Lane | Status | Last finished run | Runs in 24h | Longest silence that touched the last 24h |",
             "|---|---|---|---|---|"]
    for row in doc["lanes"]:
        result = row.get("last_result") or "not readable"
        link = f"[{result}]({row['last_run_url']})" if row.get("last_run_url") else result
        gap = row.get("longest_silence_24h_hours")
        lines.append(f"| {row['lane']} | **{row['status']}** | {link} | "
                     f"{row.get('runs_24h', '?')} | {'?' if gap is None else f'{gap}h'} |")
    return "\n".join(lines + [""])


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "")

    def fetch(workflow: str) -> list[dict[str, Any]]:
        if not token:
            raise PermissionError("GITHUB_TOKEN missing")
        return fetch_runs(workflow, token)

    doc = amend(heartbeat.build(), fetch)
    (ROOT / "state/workflow-heartbeat.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (ROOT / "docs/WORKFLOW-HEARTBEAT.md").write_text(render(doc), encoding="utf-8")
    print(render(doc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
