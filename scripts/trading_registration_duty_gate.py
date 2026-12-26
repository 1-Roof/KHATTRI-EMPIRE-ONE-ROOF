#!/usr/bin/env python3
"""Trading desk: registration duties, gates and tiers verified from evidence.

Owner order 2026-12-25: "registration duties trading platforms ... verify/confirm
every ... duty from evidence, fix every kami in-repo, duties/gates/tiers 100%,
zero orphan/mismatch. Do not invent verified status, credentials or accounts."

What this gate proves, and nothing more:

1. ``duties``       every trading_desk role in the 322 roster carries a real
                    duty, the two canon locks, deny-only limits, paper-only
                    execution backing, and a tier_ref that RESOLVES to the
                    trading lane's own tier list (which says Canon L0 locked).
2. ``lock``         config/canon-execution-lock.json and the workflow job it
                    names agree: no checkout, no secret, no write scope.
3. ``no_broker``    no trading/broker/exchange integration is registered and no
                    broker SDK is imported anywhere in scripts/.
4. ``paper_evidence`` the desk shows paper work (fresh data, ledger entries) and
                    says in the same file that it places no orders.
5. ``name_fence``   scoped_pr_validation still bans trading|finance|money|bank
                    and still grants only its two owner-authorized exceptions.
6. ``publish``      the owner publish lock is still LOCKED.

It never reads a credential value, never calls a network endpoint, never opens
an account and never claims one exists. A registration that needs a human or an
account is reported as ``OWNER_GATED`` with the exact next step, because an
agent cannot create one and must not pretend it did.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "state" / "trading-registration-duty-gate.json"

ROSTER = ROOT / "config" / "empire-322-agent-roster.json"
MAPPING = ROOT / "config" / "platform-plan-mapping.json"
LOCK = ROOT / "config" / "canon-execution-lock.json"
INTEGRATIONS = ROOT / "config" / "integrations.json"
PUBLISH = ROOT / "config" / "owner-publish-lock.json"
MONITOR = ROOT / "state" / "trading-paper-monitor.json"
LEDGER = ROOT / "state" / "trading-paper-ledger.jsonl"
FENCE = ROOT / "scripts" / "scoped_pr_validation.py"

REQUIRED_GATES = ("canon_l0_real_money_lock", "paper_read_only_no_order_path")
REQUIRED_LIMITS = ("no_real_money_authority", "no_money_or_trading_authority")
BROKER_NAMES = re.compile(r"broker|exchange|trading|kite|alpaca|binance|zerodha|ccxt|demat|upstox|ibkr|angel", re.I)
BROKER_SDK = re.compile(r"^\s*(?:import|from)\s+(ccxt|kiteconnect|alpaca|alpaca_trade_api|binance|pybit|ib_insync)\b", re.M)


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve(doc: Any, ref: str) -> Any:
    """Resolve a ``file.json#dotted.path`` reference. Returns None if it does not land."""
    path = ref.split("#", 1)[1] if "#" in ref else ""
    node = doc
    for part in [p for p in path.replace("[", ".").replace("]", "").split(".") if p]:
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return None
    return node


def check_duties(roster: dict[str, Any], mapping: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    problems: list[str] = []
    roles = roster.get("roles", [])
    trading = [r for r in roles if r.get("lane") == "trading_desk"]
    if len(trading) != 72:
        problems.append(f"trading roles {len(trading)}, expected 72")
    tiers: dict[str, int] = {}
    for role in trading:
        rid = role.get("role_id", "?")
        if not str(role.get("plan_kaam", "")).strip():
            problems.append(f"{rid} has no duty")
        for gate in REQUIRED_GATES:
            if gate not in role.get("gates", []):
                problems.append(f"{rid} missing gate {gate}")
        for limit in REQUIRED_LIMITS:
            if limit not in role.get("authority_limits", []):
                problems.append(f"{rid} missing limit {limit}")
        if role.get("execution_backing") != "paper_read_only_automation":
            problems.append(f"{rid} execution_backing is {role.get('execution_backing')}")
        ref = str(role.get("tier_ref", ""))
        tiers[ref] = tiers.get(ref, 0) + 1
        node = resolve(mapping, ref)
        if node is None:
            problems.append(f"{rid} tier_ref does not resolve: {ref}")
        elif not any("canon l0" in str(x).lower() for x in node):
            problems.append(f"{rid} tier_ref does not point at the trading Canon L0 tier")
    lane = mapping.get("platforms", {}).get("TRADING", {})
    if "LOCKED" not in str(lane.get("status", "")).upper() and "LOCKED" not in str(
            lane.get("tiers", [])).upper():
        problems.append("plan-mapping TRADING row no longer records the L0 lock")
    return problems, {"trading_roles": len(trading), "tier_refs": tiers}


def check_lock(lock: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for key in ("live_access", "agent_access", "credentials_in_repo"):
        if lock.get(key) is not False:
            problems.append(f"canon-execution-lock {key} is {lock.get(key)!r}")
    name = str(lock.get("enforcement_workflow", ""))
    workflow = next((c for c in (ROOT / name, ROOT / ".github/workflows" / name) if c.is_file()), ROOT / name)
    if not workflow.is_file():
        problems.append(f"enforcement workflow missing: {workflow.name}")
        return problems
    text = workflow.read_text(encoding="utf-8")
    job = str(lock.get("enforcement_job", ""))
    match = re.search(rf"^  {re.escape(job)}:\n(.*?)(?=^  \S|\Z)", text, re.M | re.S)
    if not match:
        problems.append(f"job {job} not found in {workflow.name}")
        return problems
    block = match.group(1)
    for banned, why in (("actions/checkout", "checks the code out"),
                        ("secrets.", "reads a secret"),
                        ("contents: write", "can write to the repo")):
        if banned in block:
            problems.append(f"job {job} {why} ({banned})")
    if "permissions: {}" not in block:
        problems.append(f"job {job} does not run with an empty permissions map")
    return problems


def check_paper_evidence(monitor: dict[str, Any], ledger_lines: list[str]) -> list[str]:
    """The desk must be able to show paper work AND that it places no orders."""
    problems: list[str] = []
    if monitor.get("paper_only") is not True:
        problems.append(f"monitor paper_only is {monitor.get('paper_only')!r}")
    if monitor.get("places_no_orders") is not True:
        problems.append(f"monitor places_no_orders is {monitor.get('places_no_orders')!r}")
    if monitor.get("real_money_authorized") is not False:
        problems.append(f"monitor real_money_authorized is {monitor.get('real_money_authorized')!r}")
    freshness = monitor.get("engine", {}).get("freshness", {})
    if freshness.get("ok") is not True:
        problems.append(f"backtest data freshness not ok: {freshness.get('reason')}")
    if not ledger_lines:
        problems.append("paper ledger has no entries, so there is no paper duty evidence")
    for line in ledger_lines:
        try:
            row = json.loads(line)
        except ValueError:
            problems.append("paper ledger has a line that is not JSON")
            break
        if any(k in row for k in ("order_id", "broker_order", "fill_price", "live_order")):
            problems.append("paper ledger carries a live order field")
            break
    return problems


def check_no_broker(integrations: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for name, spec in integrations.items():
        if BROKER_NAMES.search(name):
            problems.append(f"a trading/broker integration is registered: {name}")
        for value in spec.values() if isinstance(spec, dict) else []:
            if isinstance(value, str) and re.search(r"(sk-|api[_-]?key\s*=|-----BEGIN)", value, re.I):
                problems.append(f"{name} looks like it stores a credential value")
    for path in sorted((ROOT / "scripts").glob("*.py")):
        hit = BROKER_SDK.search(path.read_text(encoding="utf-8", errors="replace"))
        if hit:
            problems.append(f"{path.name} imports broker SDK {hit.group(1)}")
    return problems


def check_fence(text: str) -> list[str]:
    problems: list[str] = []
    line = next((ln for ln in text.splitlines() if ln.startswith("FORBIDDEN_NAMES")), "")
    for word in ("trading", "finance", "money", "bank", "jarvis"):
        if word not in line:
            problems.append(f"name fence no longer bans {word}")
    block = re.search(r"OWNER_AUTHORIZED_NAME_FENCE_EXCEPTIONS\s*=\s*(?:frozenset|set|tuple|list)?\(?\s*[({](.*?)[)}]", text, re.S)
    if not block:
        problems.append("owner-authorized fence exceptions not found (fence may have been relaxed)")
    else:
        paths = re.findall(r"[\"']([^\"']+\.py)[\"']", block.group(1))
        if len(paths) != 2:
            problems.append(f"fence exceptions {len(paths)}, owner authorized exactly 2")
    return problems


def registrations(integrations: dict[str, Any]) -> list[dict[str, str]]:
    """Every external registration the repo expects. Owner creates the account."""
    rows: list[dict[str, str]] = []
    for name, spec in integrations.items():
        if not isinstance(spec, dict):
            continue
        required = ", ".join(spec.get("required", []))
        rows.append({
            "platform": name,
            "mode": str(spec.get("mode", "")),
            "state": "CONNECTED" if spec.get("enabled") else "OWNER_GATED",
            "next_step": ("live" if spec.get("enabled")
                          else f"owner adds the account/secrets ({required}) in GitHub Secrets; agent verifies names only"),
        })
    rows.append({
        "platform": "trading_broker_or_exchange",
        "mode": "none",
        "state": "OWNER_GATED",
        "next_step": ("no broker/exchange registration exists by design (Canon L0). To open one the owner must "
                      "give a separate explicit GO, create the account outside this repo, and keep the credential "
                      "outside the repo; the agent then verifies the name only and never the value"),
    })
    return rows


def verify() -> dict[str, Any]:
    roster, mapping, lock, integrations = load(ROSTER), load(MAPPING), load(LOCK), load(INTEGRATIONS)
    publish = load(PUBLISH)
    monitor = load(MONITOR)
    ledger = [ln for ln in LEDGER.read_text(encoding="utf-8").splitlines() if ln.strip()]
    duty_problems, duty_facts = check_duties(roster, mapping)
    lock_problems = check_lock(lock)
    broker_problems = check_no_broker(integrations)
    fence_problems = check_fence(FENCE.read_text(encoding="utf-8"))
    paper_problems = check_paper_evidence(monitor, ledger)
    publish_problems = [] if publish.get("state") == "LOCKED" else [
        f"owner publish lock is {publish.get('state')!r}"]

    checks = {
        "duties": {"ok": not duty_problems, "failures": duty_problems, **duty_facts},
        "lock": {"ok": not lock_problems, "failures": lock_problems,
                 "workflow": lock.get("enforcement_workflow"), "job": lock.get("enforcement_job")},
        "no_broker": {"ok": not broker_problems, "failures": broker_problems,
                      "registered_integrations": sorted(integrations)},
        "paper_evidence": {"ok": not paper_problems, "failures": paper_problems,
                           "ledger_entries": len(ledger), "bars": monitor.get("bars")},
        "name_fence": {"ok": not fence_problems, "failures": fence_problems},
        "publish": {"ok": not publish_problems, "failures": publish_problems},
    }
    failures = [f"{name}: {f}" for name, body in checks.items() for f in body["failures"]]
    rows = registrations(integrations)
    return {
        "schema": "TRADING_REGISTRATION_DUTY_GATE_V1",
        "ok": not failures,
        "failures": failures,
        "checks": checks,
        "registrations": rows,
        "owner_gated": sorted(r["platform"] for r in rows if r["state"] == "OWNER_GATED"),
        "truth": ("This gate verifies in-repo duties, locks, tiers and the absence of any live trading "
                  "registration. It cannot create or verify an account, so every account stays OWNER_GATED "
                  "with the next step written down."),
    }


def main() -> int:
    report = verify()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("ok", "owner_gated")}, indent=2))
    for failure in report["failures"]:
        print(f"FAIL: {failure}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
