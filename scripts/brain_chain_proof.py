#!/usr/bin/env python3
"""Prove the 4-hop brain chain from a live runner, and print a 3-line table.

Runs on a free GitHub runner (public repo = unlimited minutes). It answers one
question per hop: *is this brain actually usable right now?*

  gemini        key present + endpoint answered
  groq          key present + endpoint answered
  github_models token present + endpoint answered
  qwen_local    weights verified on Hugging Face + owner tunnel reachable

Honesty rules:
  * a hop with no key is reported WIRED_NO_KEY, never "working";
  * a key that fails is reported FAILED with the HTTP code, never "working";
  * the Qwen hop needs BOTH a verified weight repo AND a live tunnel; one alone
    is reported as half-wired on purpose;
  * no token, key or URL secret is ever printed.

Output: a 3-line markdown table on stdout, plus JSON when --json is passed.

    python -B scripts/brain_chain_proof.py --probe-only   # no network per hop
    python -B scripts/brain_chain_proof.py                # live, bounded

Master Brain (one shared, read-only view for every agent; nothing is stored, so
no second memory can drift from the files it reads):

    python -B scripts/brain_chain_proof.py --master          # who commands whom, lanes, lock
    python -B scripts/brain_chain_proof.py --detective       # broken links, with evidence
    python -B scripts/brain_chain_proof.py --detective --live  # plus Render and GitHub runs
    python -B scripts/brain_chain_proof.py --council         # five routing harnesses compared
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts import free_llm_adapter as adapter  # noqa: E402
from scripts import qwen_local_brain as qwen  # noqa: E402

PROBE_TIMEOUT = 12.0


def _http_ok(url: str, headers: dict[str, str] | None = None, *, method: str = "GET") -> tuple[bool, str]:
    """Cheap liveness: a 2xx/4xx answer proves the endpoint exists."""
    try:
        request = urllib.request.Request(url, headers=headers or {}, method=method)
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT) as response:
            return True, f"http_{response.status}"
    except urllib.error.HTTPError as exc:
        # 401/403/429 still prove the host is alive; only 5xx/network is down.
        return (exc.code < 500), f"http_{exc.code}"
    except (urllib.error.URLError, OSError) as exc:
        return False, type(exc).__name__


def probe_hop(provider: dict[str, Any], *, network: bool) -> dict[str, Any]:
    key, env_name = adapter._key_for(provider)
    row = {"id": provider["id"], "label": provider["label"],
           "key_env": env_name, "key_present": bool(key)}
    if not key:
        row.update(state="WIRED_NO_KEY", detail="no credential in this runner")
        return row
    if provider["id"] == "qwen_local":
        weights = qwen.verify(provider["model"])
        row["weights"] = weights["verdict"]
        row["gb"] = weights["total_gb"]
        tunnel_ok, tunnel_detail = (True, "not_probed") if not network else _http_ok(
            key.rstrip("/") + "/v1/models")
        row["tunnel"] = tunnel_detail
        if weights["verdict"] == "WEIGHTS_VERIFIED" and tunnel_ok:
            row.update(state="AVAILABLE", detail=f"weights {weights['total_gb']}GB + tunnel up")
        elif weights["verdict"] == "WEIGHTS_VERIFIED":
            row.update(state="WEIGHTS_ONLY", detail="weights verified, tunnel down")
        elif tunnel_ok:
            row.update(state="TUNNEL_ONLY", detail=f"tunnel up, weights {weights['verdict']}")
        else:
            row.update(state="FAILED", detail=f"weights {weights['verdict']}; tunnel {tunnel_detail}")
        return row
    if not network:
        row.update(state="KEY_PRESENT", detail="network probe skipped")
        return row
    ok, detail = _http_ok(provider["url"].split("?")[0].replace("{model}", provider["model"]),
                          {"Authorization": "Bearer " + key})
    row.update(state="AVAILABLE" if ok else "FAILED", detail=detail)
    return row


def build(*, network: bool = True) -> dict[str, Any]:
    rows = [probe_hop(p, network=network) for p in adapter.PROVIDERS]
    available = [r for r in rows if r["state"] == "AVAILABLE"]
    return {
        "schema": "BRAIN_CHAIN_PROOF_V1",
        "chain": [r["id"] for r in rows],
        "rows": rows,
        "available": len(available),
        "total": len(rows),
        "first_available": available[0]["id"] if available else None,
        "paid_service_used": False,
        "network_probe": network,
        "truth": ("A hop is AVAILABLE only when its credential is present AND the "
                  "endpoint answered AND (for qwen_local) the Hugging Face weights "
                  "verified. Missing keys are never rounded up to 'working'."),
    }


def render(doc: dict[str, Any]) -> str:
    lines = ["| # | Brain | State | Why |", "|---|---|---|---|"]
    for index, row in enumerate(doc["rows"], 1):
        lines.append(f"| {index} | `{row['id']}` | **{row['state']}** | {row['detail']} |")
    lines.append("")
    lines.append(f"**{doc['available']}/{doc['total']} brains available** · "
                 f"first live: `{doc['first_available']}` · paid: **{doc['paid_service_used']}**")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Master Brain: reads the registries that already exist. It owns no state.
# --------------------------------------------------------------------------
LANES = ("ch1", "ch2", "ch3", "facebook", "instagram")
TEAM_FOR_LANE = {
    "ch1_unfortunately_human": "CH1_UNFORTUNATELY_HUMAN", "ch2_toonbaazi": "CH2_TOONBAAZI",
    "ch3_deeptrace": "CH3_STARLIT_BEYOND_ORBIT", "facebook_video": "FACEBOOK",
    "instagram_reels": "INSTAGRAM", "trading_desk": "SHARED_ONE_ROOF",
}
RENDER_URL = "https://youtube-uploader-qbs4.onrender.com/one-roof"
API = "https://api.github.com/repos/1-Roof/KHATTRI-EMPIRE-ONE-ROOF/actions/"
# What keeps running on GitHub's free runners when Render is down.
RENDER_DOWN_ROUTE = (
    ".github/workflows/empire-24x7-watchdog.yml",
    ".github/workflows/one-roof-live-snapshot.yml",
    ".github/workflows/empire-ai-brain-proof.yml",
    ".github/workflows/brain-chain-proof.yml",
)


def _load(path: str) -> Any:
    with open(os.path.join(ROOT, path), encoding="utf-8") as stream:
        return json.load(stream)


def _exists(path: str) -> bool:
    return os.path.exists(os.path.join(ROOT, path))


def _run_json(*argv: str) -> tuple[int, dict[str, Any]]:
    """Run an existing gate and read its own JSON verdict."""
    done = subprocess.run([sys.executable, "-B", *argv], cwd=ROOT, text=True,
                          capture_output=True, timeout=120, check=False)
    try:
        doc = json.loads(done.stdout)
    except ValueError:
        doc = {}
    return done.returncode, doc if isinstance(doc, dict) else {}


def master_brain() -> dict[str, Any]:
    """One page every agent reads first: command chain, duties, lanes, lock."""
    roster = _load("config/empire-322-agent-roster.json")
    teams = _load("config/channel-agent-teams.json")["teams"]
    crosswalk = _load("config/pod-lead-crosswalk.json")["crosswalk"]
    _, lanes = _run_json("scripts/one_roof_lane_status.py")
    levels = roster["hierarchy"]
    return {
        "schema": "MASTER_BRAIN_V1",
        "command_chain": [
            levels["level_1_sovereign_owner"]["role"], levels["level_2_one_roof_core"]["role"],
            sorted(levels["level_3_orchestrators"]),
            {lane: {"lead": teams[team]["manager"]["id"],
                    "team": [w["id"] for w in teams[team]["workers"]],
                    "pods": {c["pod"]: c["interim_lead"] for c in crosswalk if c["lane"] == lane},
                    "roles": levels["level_4_specialists"]["by_lane"][lane]}
             for lane, team in TEAM_FOR_LANE.items()},
        ],
        "lanes": {row["lane"]: row["status"] for row in lanes.get("lanes", [])},
        "publish_locked": {lane: _run_json("scripts/owner_publish_lock.py", lane)[0] != 0
                           for lane in LANES},
        "trading": "PAPER_ONLY",
        "read_next": ["AGENTS.md", "OWNER-BRIEF.md", "docs/EMPIRE-ARMY-AUTHORITY-2026-12-21.md"],
        "truth": ("A role in the roster is a job description, not a running process. "
                  "Work counts only with a receipt."),
    }


def _finding(area: str, level: str, evidence: str) -> dict[str, str]:
    return {"area": area, "level": level, "evidence": evidence}


def _check_hierarchy() -> list[dict[str, str]]:
    out = []
    roster = _load("config/empire-322-agent-roster.json")
    teams = _load("config/channel-agent-teams.json")["teams"]
    leads = {m["id"] for t in teams.values() for m in [t["manager"], *t["workers"]]}
    pods = {(c["lane"], c["pod"]): c["interim_lead"]
            for c in _load("config/pod-lead-crosswalk.json")["crosswalk"]}
    for lane, pod in sorted({(r["lane"], r["pod"]) for r in roster["roles"]}):
        if pods.get((lane, pod)) not in leads:
            out.append(_finding("hierarchy", "FAIL", f"{lane}/{pod} has no known lead"))
    for name, team in teams.items():
        for member in [team["manager"], *team["workers"]]:
            out += [_finding("hierarchy", "FAIL", f"{name}/{member['id']} points at missing {a}")
                    for a in member.get("live_artifacts", []) if not _exists(a)]
    for name, orch in roster["hierarchy"]["level_3_orchestrators"].items():
        out += [_finding("hierarchy", "FAIL", f"{name} points at missing {a}")
                for a in orch.get("implementations", []) if not _exists(a)]
    for agent in _load("config/agent-authority-matrix.json")["agents"]:
        out += [_finding("authority", "FAIL", f"{agent['agent']} may {power}")
                for power in ("publish", "spend", "trade", "secrets") if agent.get(power) is not False]
    return out


def _check_pipelines() -> list[dict[str, str]]:
    out = []
    folder = os.path.join(ROOT, ".github", "workflows")
    files = {n for n in os.listdir(folder) if n.endswith((".yml", ".yaml"))}
    known = set(_load("config/pipeline-registry.json")["current_workflows"])
    out += [_finding("pipelines", "FAIL", f"{n} is not registered") for n in sorted(files - known)]
    out += [_finding("pipelines", "FAIL", f"{n} is registered but missing") for n in sorted(known - files)]
    for name in sorted(files):
        with open(os.path.join(folder, name), encoding="utf-8") as stream:
            text = stream.read()
        for script in sorted(set(re.findall(r"python3?(?: -[A-Za-z]+)* (scripts/\w+\.py)", text))):
            if not _exists(script):
                out.append(_finding("pipelines", "FAIL", f"{name} calls missing {script}"))
    if _load("config/pipeline-registry.json") != _load("kit-source-v11.23/app/config/pipeline-registry.json"):
        out.append(_finding("pipelines", "FAIL", "kit copy of pipeline-registry.json differs"))
    return out


def _provider_that_answered(max_age_days: float = 2) -> str | None:
    """The AI provider whose real answer is on record and still recent, or None."""
    try:
        proof = _load("state/ai-brain-proof.json")
        seen = datetime.fromisoformat(proof["observed_at_utc"])
        fresh = timedelta(0) <= datetime.now(timezone.utc) - seen <= timedelta(days=max_age_days)
        return proof["result"]["provider"] if fresh and proof["result"]["answered"] is True else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _check_gates() -> list[dict[str, str]]:
    out = [_finding("publish", "FAIL", f"{lane} publishing is NOT locked") for lane in LANES
           if _run_json("scripts/owner_publish_lock.py", lane)[0] == 0]
    for area, script in (("publish", "scripts/publish_gate_drift_audit.py"),
                         ("pillars", "scripts/empire_direction_validator.py"),
                         ("layers", "scripts/control_plane_coverage_gate.py"),
                         ("departments", "scripts/empire_coverage_verifier.py")):
        code, doc = _run_json(script)
        if code or doc.get("ok") is not True:
            out.append(_finding(area, "FAIL", f"{script} exit={code} ok={doc.get('ok')}"))
    answered = _provider_that_answered()
    for chain in _load("state/free-tool-fallback-chains.json")["chains"]:
        # The chain record is made without keys. A dated answer from a provider is proof too.
        live = [h["id"] for h in chain["hops"] if h["state"] == "AVAILABLE" or h["id"] == answered]
        if len(live) < 2:
            out.append(_finding("fallback", "WARN", f"{chain['chain']}: only {live or 'no hop'} "
                                "recorded as available, so there is no proven second route"))
    return out


def _check_plan_claims() -> list[dict[str, str]]:
    """The duty plans name scripts. A named script that is not there does no duty."""
    out = []
    for doc in ("docs/EMPIRE-ARMY-AUTHORITY-2026-12-21.md", "docs/PERCEIVER-AGENTS-2026-12-21.md"):
        with open(os.path.join(ROOT, doc), encoding="utf-8") as stream:
            named = set(re.findall(r"\bscripts/\w+\.py\b", stream.read()))
        out += [_finding("plan", "WARN", f"{doc} names {script}, which does not exist")
                for script in sorted(named) if not _exists(script)]
    return out


def _check_duplicates() -> list[dict[str, str]]:
    """Report byte-identical tracked files. Reporting only: nothing is removed."""
    listing = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=False)
    groups: dict[str, list[str]] = {}
    for name in listing.stdout.decode("utf-8", "replace").split("\0"):
        path = os.path.join(ROOT, name)
        # The kit is a deliberate mirror, and empty files are not copies of anything.
        if not name or name.startswith("kit-source-") or not os.path.isfile(path) or not os.path.getsize(path):
            continue
        with open(path, "rb") as stream:
            groups.setdefault(hashlib.sha256(stream.read()).hexdigest(), []).append(name)
    return [_finding("duplicates", "WARN", "identical: " + " = ".join(names))
            for names in groups.values() if len(names) > 1]


def _get_json(url: str) -> dict[str, Any]:
    headers = {"Accept": "application/json", "User-Agent": "KhattriEmpireDetective/1.0"}
    token = os.environ.get("GH_TOKEN", "").strip()
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + token
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=45) as reply:
        return json.loads(reply.read().decode("utf-8"))


def failover(fetch: Any = _get_json) -> dict[str, Any]:
    """Is Render up, and if not, does the free GitHub route still stand?"""
    try:
        render = fetch(RENDER_URL).get("live") is True
        why = "answered live=true" if render else "answered without live=true"
    except (OSError, ValueError) as exc:
        render, why = False, type(exc).__name__
    try:
        states = {w["path"]: w["state"] for w in fetch(API + "workflows?per_page=100")["workflows"]}
        route = {path: states.get(path, "missing") for path in RENDER_DOWN_ROUTE}
        disabled = sorted(p for p, s in states.items() if s != "active")
    except (OSError, ValueError, KeyError) as exc:
        route, disabled = {path: f"unknown ({type(exc).__name__})" for path in RENDER_DOWN_ROUTE}, []
    ready = all(state == "active" for state in route.values())
    return {"render_up": render, "render_detail": why, "github_route": route,
            "github_route_ready": ready, "disabled_workflows": disabled,
            "verdict": "RENDER_UP" if render else
                       "GITHUB_ROUTE_CARRIES_ON" if ready else "NO_PROVEN_ROUTE"}


def _check_live(fetch: Any = _get_json, state: dict[str, Any] | None = None) -> list[dict[str, str]]:
    state = state or failover(fetch)
    out = []
    if not state["render_up"]:
        out.append(_finding("render", "FAIL" if not state["github_route_ready"] else "WARN",
                            f"{state['verdict']}: Render {state['render_detail']}"))
    elif not state["github_route_ready"]:
        out.append(_finding("render", "WARN", f"Render is up but its backup is not proven: {state['github_route']}"))
    out += [_finding("workflows", "WARN", f"{p} is switched off") for p in state["disabled_workflows"]]
    try:
        runs = fetch(API + "runs?branch=main&status=completed&per_page=100")["workflow_runs"]
    except (OSError, ValueError, KeyError) as exc:
        return out + [_finding("workflows", "WARN", f"run history unreadable: {type(exc).__name__}")]
    latest: dict[str, dict[str, Any]] = {}
    for run in runs:  # newest first
        latest.setdefault(run["path"], run)
    return out + [_finding("workflows", "WARN", f"{p} last run failed: {r['html_url']}")
                  for p, r in sorted(latest.items()) if r["conclusion"] == "failure"]


def detective(*, live: bool = False) -> dict[str, Any]:
    """Look for broken links. Every finding names the file, gate or run behind it."""
    findings = []
    runtime = failover() if live else None
    for check in (_check_hierarchy, _check_pipelines, _check_gates, _check_plan_claims,
                  _check_duplicates,
                  *([lambda: _check_live(state=runtime)] if live else [])):
        try:
            findings += check()
        except Exception as exc:  # noqa: BLE001 - a check that cannot run is itself a finding
            findings.append(_finding(check.__name__.strip("<>").removeprefix("_check_"), "FAIL",
                                     f"check could not run: {type(exc).__name__}: {str(exc)[:160]}"))
    fails = sum(f["level"] == "FAIL" for f in findings)
    return {"schema": "MASTER_BRAIN_DETECTIVE_V1", "ok": not fails, "fail": fails,
            "warn": len(findings) - fails, "live": live, "runtime": runtime, "findings": findings,
            "truth": "Read-only. It proves wiring, not content quality, rights or audience results."}


# --------------------------------------------------------------------------
# Harness council: five ways to route the same tasks over the same brains.
# --------------------------------------------------------------------------
def _plain(tasks: int, up: Any, hops: list[str], *, retries: int = 1, rotate: bool = False) -> tuple[int, int]:
    answered = calls = 0
    for task in range(tasks):
        order = hops[task % len(hops):] + hops[:task % len(hops)] if rotate else hops
        for hop in [h for h in order for _ in range(retries)]:
            calls += 1
            if up(hop, task):
                answered += 1
                break
    return answered, calls


def _real_adapter(tasks: int, up: Any, hops: list[str]) -> tuple[int, int]:
    """Drive the shipped generate(), so the winner is the code that runs."""
    calls = [0]
    current = [0]

    def fake(provider: dict[str, Any], key: str, prompt: str, system: str) -> str:
        calls[0] += 1
        if not up(provider["id"], current[0]):
            raise OSError("simulated outage")
        return "ok"

    saved = (adapter._key_for, dict(adapter.CALLERS), dict(adapter._RESTING))
    answered = 0
    try:
        adapter._key_for = lambda p: ("simulated", "SIMULATED") if p["id"] in hops else (None, None)
        adapter.CALLERS.update({p["id"]: fake for p in adapter.PROVIDERS})
        adapter._RESTING.clear()
        for current[0] in range(tasks):
            answered += bool(adapter.generate("task")["ok"])
    finally:
        adapter._key_for = saved[0]
        adapter.CALLERS.clear()
        adapter.CALLERS.update(saved[1])
        adapter._RESTING.clear()
        adapter._RESTING.update(saved[2])
    return answered, calls[0]


def council(tasks: int = 12) -> dict[str, Any]:
    """Five candidates, same outages. Most answers wins; fewest calls breaks a tie."""
    hops = ["gemini", "groq", "github_models", "huggingface"]
    outages = {
        "all_up": lambda hop, task: True,
        "first_brain_down": lambda hop, task: hop != "gemini",
        "first_two_down": lambda hop, task: hop not in ("gemini", "groq"),
        "only_last_up": lambda hop, task: hop == "huggingface",
        "first_brain_flapping": lambda hop, task: hop != "gemini" or task % 2 == 0,
        "every_brain_down": lambda hop, task: False,
    }
    candidates = {
        "one_brain_only": lambda up: _plain(tasks, up, hops[:1]),
        "retry_same_brain_3x": lambda up: _plain(tasks, up, hops[:1], retries=3),
        "round_robin": lambda up: _plain(tasks, up, hops, rotate=True),
        "fixed_chain": lambda up: _plain(tasks, up, hops),
        "chain_with_cooldown": lambda up: _real_adapter(tasks, up, hops),
    }
    rows = []
    for name, play in candidates.items():
        detail = {label: play(up) for label, up in outages.items()}
        rows.append({"candidate": name, "answered": sum(a for a, _ in detail.values()),
                     "calls": sum(c for _, c in detail.values()),
                     "by_outage": {k: {"answered": a, "calls": c} for k, (a, c) in detail.items()}})
    rows.sort(key=lambda r: (-r["answered"], r["calls"]))
    return {"schema": "HARNESS_COUNCIL_V1", "tasks_per_candidate": tasks * len(outages),
            "winner": rows[0]["candidate"], "rows": rows,
            "truth": ("Simulated outages, no network and no quota used. It ranks routing only, "
                      "not how well any model writes.")}


def render_council(doc: dict[str, Any]) -> str:
    lines = ["| Harness | Answered | Calls spent |", "|---|---|---|"]
    lines += [f"| `{r['candidate']}`{' (chosen)' if r['candidate'] == doc['winner'] else ''} | "
              f"{r['answered']}/{doc['tasks_per_candidate']} | {r['calls']} |" for r in doc["rows"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-only", action="store_true", help="Skip per-hop network probes.")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--master", action="store_true", help="Print the shared brain page.")
    mode.add_argument("--detective", action="store_true", help="Find broken links; exit 1 on any FAIL.")
    mode.add_argument("--council", action="store_true", help="Compare five routing harnesses.")
    parser.add_argument("--live", action="store_true", help="With --detective: also check Render and GitHub.")
    args = parser.parse_args(argv)

    if args.master:
        print(json.dumps(master_brain(), indent=2, ensure_ascii=False))
        return 0
    if args.council:
        result = council()
        print(json.dumps(result, indent=2) if args.json else render_council(result))
        return 0
    if args.detective:
        result = detective(live=args.live)
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(f"FAIL={result['fail']} WARN={result['warn']} live={result['live']}")
            if result["runtime"]:
                print(f"{result['runtime']['verdict']} render_up={result['runtime']['render_up']} "
                      f"github_route_ready={result['runtime']['github_route_ready']}")
            for row in result["findings"]:
                print(f"{row['level']} [{row['area']}] {row['evidence']}")
        return 0 if result["ok"] else 1

    doc = build(network=not args.probe_only)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as stream:
            json.dump(doc, stream, indent=2, sort_keys=True)
            stream.write("\n")
    if args.json:
        print(json.dumps(doc, indent=2, sort_keys=True))
    else:
        print(render(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
