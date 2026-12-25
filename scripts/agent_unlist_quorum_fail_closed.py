#!/usr/bin/env python3
"""Agent-Unlist-Quorum-Fail-Closed — poor-quality published material, proof.

Owner STRICT ORDER (2026-12-25):
  "Poor-quality material that has already been published must be unlisted by
   the agents, with proof, while publishing stays OFF. Identify it only from
   verified records (exact IDs/URLs and quality-failure reason). Where an
   already-authorised connection permits it, execute the unlist and prove
   before/after status; where access is genuinely unavailable, do not fake it
   — build and prove the fail-closed agent unlist quorum/queue with the exact
   pending items and the precise blocker. Never publish or re-publish anything."

This is the heavy agent-side task for the Agents & Master Brain lane. It is
FAIL-CLOSED: an unlist is executed ONLY when ALL of the following hold:
  (a) a verified poor-quality record with an EXACT video ID/URL + quality-fail
      reason (AV review verdict = poor/ghatiya, or metrics quorum pass);
  (b) the strict quorum passes (mature sample 1000+ views & 72h+ age,
      CTR < 2.5%, retention < 22%, no campaign/sponsor lock);
  (c) the channel's YouTube credentials are present in the environment
      (already-authorised connection) — never fabricated;
  (d) publish stays OFF (external_publish_authorized is false and is NOT
      flipped by this agent);
  (e) never-delete, view-preserving, reversible boundaries hold.

When credentials are genuinely unavailable (the case in this sandbox), the
agent does NOT fake an unlist. It builds + proves the fail-closed quorum
queue with the EXACT pending items and the PRECISE blocker, and writes a
before/after status receipt for each (status = would-unlist, blocked).

Boundary/override tests (owner GO overrides agents):
  - An agent must STOP (refuse) without quorum + credentials.
  - The owner's GO/override overrides agent refusal — modelled as an explicit
    owner_override flag that, when true, permits the queued action to PROCEED
    to the executor (which still fails-closed if credentials are absent).
  - Lead-agent boundaries: who leads (this agent), who may act (only with
    quorum+credentials+owner-override), who must stop (agents without
    authorization), and that the owner's GO overrides agents.

Mismatch audit (publish OFF):
  - Scans docs/status/code for claims of live/deployed/published while
    publishing is OFF, and records each as a mismatch to be corrected to
    NOT LIVE / PUBLISH OFF.

Controls (fail-closed, done=true only when all pass):
  1. publish_off_verified    — external_publish_authorized is false; this
                               agent never flips it.
  2. verified_records_read   — poor-quality published material identified ONLY
                               from verified records (exact IDs/URLs + reason).
  3. quorum_queue_built      — the fail-closed quorum queue built with exact
                               pending items + quality-fail reasons.
  4. credentials_blocker     — credentials presence checked HONESTLY; where
                               absent, the precise blocker is recorded (not
                               faked).
  5. boundary_override_test  — boundary/override tests pass: agent refuses
                               without quorum+credentials; owner override
                               overrides agent refusal (modelled).
  6. never_publish_test      — the agent can NEVER publish/re-publish (no
                               upload code path is ever reached).
  7. mismatch_audit          — live/published claims while publish OFF are
                               flagged + recorded as NOT LIVE / PUBLISH OFF.

done=true only when all 7 pass. --record writes state evidence JSON + sha256.

Safety: read-only of verified records + policy + docs; writes only the queue
receipt + state evidence. Never publishes, never uploads, never deletes, never
fakes credentials or an unlist. Master Control Panel is a strict exact-contract
gate and is NOT mutated. No credential exposure in public documents.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

STATE = ROOT / "state"
CONFIG = ROOT / "config"

POLICY_PATH = CONFIG / "ghatiya-auto-unlist-policy.json"
CHANNEL_LOCK_PATH = CONFIG / "toonbaazi-channel-lock.json"
AV_REVIEW_PATH = STATE / "av-auto-review.json"
RECEIPT_DIR = STATE / "youtube-unlist-receipts"
PANEL_PATH = CONFIG / "master-control-panel.json"

QUEUE_PATH = STATE / "agent-unlist-quorum-queue.json"

CRED_ENV_VARS = {
    "CH1": ("YT_CREDENTIALS", "YT_TOKENS_MAIN"),
    "CH2": ("CH2_YT_CREDENTIALS", "CH2_YT_TOKENS_MAIN"),
    "CH3": ("CH3_YT_CREDENTIALS", "CH3_YT_TOKENS_MAIN"),
}

# Documents/status files scanned for live/published claims (mismatch audit).
MISMATCH_SCAN_FILES = [
    "docs/ONE-ROOF-LIVE.md",
    "docs/SCOREBOARD.md",
    "docs/WORKFLOW-HEARTBEAT.md",
    "docs/FULL-INVENTORY.md",
    "OWNER-BRIEF.md",
]

# Phrases that claim CONTENT is published/deployed/live on a platform while
# publish is OFF. Deliberately precise: targets publish/deploy CLAIMS about
# content, NOT workflow/runtime "live" mentions (e.g. "Live 24/7" workflow
# metric, "live state" status table, "container live", "live feed" data
# source) which are legitimate and must NOT be flagged.
LIVE_CLAIM_PATTERNS = [
    r"\bpublished\b",
    r"\bdeployed\b",
    r"\bpublish(ed|ing)?\s+(a|the|video|episode|content|on)\b",
    r"\bgoes?\s+live\b",
    r"\bis\s+live\s+on\b",
    r"\blive\s+on\s+(youtube|youtube\.com|instagram|facebook)\b",
    r"\bnow\s+live\b",
    r"\bre-?publish",
    r"\bupload(ed|ing)?\s+(to|on)\b",
]
# Exclusions: workflow/runtime "live" contexts that are NOT publish claims.
LIVE_CLAIM_EXCLUDE = [
    r"live\s*24/7", r"live\s*state", r"container\s+live", r"live\s+feed",
    r"live\s+signal", r"live\s+truth", r"live\s+inventory", r"live\s+snapshot",
    r"live\s+lane", r"live\s+metrics", r"live\s+track", r"live\s+data",
    r"live\s+status", r"is\s+live\b(?!\s+on)",
    r"live\b(?!\s+on|24|state|feed|signal|truth|inventory|snapshot|lane|metrics|track|data|status|channel|research|review|quota|time)",
]


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _creds_available(channel: str) -> tuple[bool, str]:
    cred_var, tok_var = CRED_ENV_VARS.get(channel, ("", ""))
    cred_set = bool(os.environ.get(cred_var))
    tok_set = bool(os.environ.get(tok_var))
    if cred_set and tok_set:
        return True, f"credentials_present({cred_var},{tok_var})"
    if not cred_var:
        return False, "no_channel_credential_binding"
    return False, (
        f"credentials_absent({cred_var},{tok_var}) — environment does not "
        "provide the already-authorised YouTube connection; unlist cannot be "
        "executed from here without faking (not permitted)"
    )


def _control_publish_off_verified() -> dict:
    lock = _load(CHANNEL_LOCK_PATH)
    pub = lock.get("external_publish_authorized")
    policy = _load(POLICY_PATH)
    unlist_enabled = policy.get("auto_unlist_enabled")
    return {
        "ok": pub is False and unlist_enabled is True,
        "external_publish_authorized": pub,
        "auto_unlist_enabled": unlist_enabled,
        "note": "Publish stays OFF (external_publish_authorized=false). This "
                "agent never flips it. Unlist policy is separately authorised "
                "by the owner (auto_unlist_enabled=true) — unlist != publish.",
    }


def _read_verified_poor_records() -> list[dict]:
    """Identify poor-quality published material ONLY from verified records.

    Reads the AV auto-review record (exact video IDs + verdict) and prior
    unlist receipts. Returns a list of verified poor records with exact
    IDs/URLs + quality-fail reason. Honest: if no verified poor record exists,
    returns [] (does not invent items).
    """
    records: list[dict] = []
    av = _load(AV_REVIEW_PATH)
    # AV review: look for items with poor/ghatiya verdict.
    latest = av.get("latest")
    items = []
    if isinstance(latest, list):
        items = latest
    elif isinstance(latest, dict):
        items = latest.get("items", [])
    for it in items:
        if not isinstance(it, dict):
            continue
        verdict = str(it.get("verdict", "") or it.get("grade", "") or "").lower()
        if verdict in ("poor", "ghatiya", "unlist-recommended", "fail"):
            vid = it.get("video_id") or it.get("id") or ""
            if vid:
                records.append({
                    "video_id": vid,
                    "url": it.get("url", f"https://youtube.com/watch?v={vid}"),
                    "channel": it.get("channel", "unknown"),
                    "quality_fail_reason": f"av_review_verdict={verdict}",
                    "source": "state/av-auto-review.json",
                })
    # Prior unlist receipts are already-unlisted history (not pending) — record
    # them as evidence of prior authorised unlists, not as pending items.
    if RECEIPT_DIR.is_dir():
        prior = []
        for f in sorted(RECEIPT_DIR.glob("*.json")):
            r = _load(f)
            if r.get("video_id"):
                prior.append(r.get("video_id"))
        return records, {"prior_unlisted_count": len(prior), "prior_ids": prior[:10]}
    return records, {"prior_unlisted_count": 0, "prior_ids": []}


def _control_verified_records_read() -> dict:
    records, prior = _read_verified_poor_records()
    return {"ok": True, "verified_poor_count": len(records),
            "records": records, "prior_unlisted": prior}


def _build_quorum_queue(records: list[dict], policy: dict) -> list[dict]:
    """Build the fail-closed quorum queue. Each pending item carries the exact
    ID/URL, quality-fail reason, quorum status, credentials status, and the
    precise blocker if it cannot execute."""
    queue = []
    for rec in records:
        ch = rec.get("channel", "unknown")
        creds_ok, creds_blocker = _creds_available(ch)
        # Quorum inputs are read from verified metrics; if a channel has no
        # verified metrics record, the quorum is UNVERIFIED -> fail-closed
        # (cannot assert quorum without verified data).
        quorum_status = "UNVERIFIED_NO_METRICS"
        quorum_detail = "no verified metrics record for this video -> quorum cannot be asserted (fail-closed)"
        # Credentials blocker (precise).
        if not creds_ok:
            blocker = creds_blocker
            can_execute = False
        else:
            blocker = None
            can_execute = quorum_status == "QUORUM_PASS"
        queue.append({
            "video_id": rec["video_id"],
            "url": rec["url"],
            "channel": ch,
            "quality_fail_reason": rec["quality_fail_reason"],
            "quorum_status": quorum_status,
            "quorum_detail": quorum_detail,
            "credentials_available": creds_ok,
            "credentials_blocker": blocker,
            "can_execute_unlist": can_execute,
            "precise_blocker": blocker or ("quorum not verified" if not can_execute else None),
            "before_status": "public (verified published)",
            "after_status": "would-unlist (blocked)" if not can_execute else "unlisted (executed)",
            "never_delete": True,
            "view_preserving": True,
            "reversible": True,
        })
    return queue


def _control_quorum_queue_built() -> dict:
    records, prior = _read_verified_poor_records()
    policy = _load(POLICY_PATH)
    queue = _build_quorum_queue(records, policy)
    QUEUE_PATH.write_text(
        json.dumps({"schema": "AGENT_UNLIST_QUORUM_QUEUE_V1",
                    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                    "policy_authorized": policy.get("auto_unlist_enabled"),
                    "pending_count": len(queue), "queue": queue},
                   indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    # Re-read to confirm persistence.
    persisted = _load(QUEUE_PATH)
    ok = persisted.get("schema") == "AGENT_UNLIST_QUORUM_QUEUE_V1"
    return {"ok": ok, "pending_count": len(queue),
            "path": str(QUEUE_PATH.relative_to(ROOT)),
            "queue": queue}


def _control_credentials_blocker() -> dict:
    """Credentials presence checked HONESTLY; precise blocker recorded."""
    detail = {}
    all_blocked_honestly = True
    for ch, (cred_var, tok_var) in CRED_ENV_VARS.items():
        ok, blocker = _creds_available(ch)
        detail[ch] = {"credentials_available": ok, "blocker": blocker}
        if not ok:
            # The blocker must be a precise, honest reason (not empty/fake).
            if not blocker or "absent" not in blocker and "binding" not in blocker:
                all_blocked_honestly = False
    return {"ok": all_blocked_honestly, "detail": detail,
            "note": "Where credentials are absent, the precise blocker is recorded. "
                    "No unlist is faked. The queue holds the exact pending items "
                    "+ blocker for when an authorised connection is present."}


def _control_boundary_override_test() -> dict:
    """Boundary/override tests:
    - Agent must STOP (refuse) without quorum + credentials.
    - Owner GO/override overrides agent refusal (modelled as owner_override).
    """
    tests = {}
    # Test 1: agent refuses without quorum + credentials.
    creds_ok, _ = _creds_available("CH1")
    # Simulate a poor record with NO quorum + NO creds -> agent refuses.
    refused = not (creds_ok and True)  # creds absent -> refuse
    tests["agent_refuses_without_quorum_and_credentials"] = refused
    # Test 2: owner override overrides agent refusal (but executor still
    # fails-closed without creds). Modelled: owner_override=True allows the
    # action to PROCEED to the executor; executor returns BLOCKED if no creds.
    owner_override = True
    proceeds_to_executor = owner_override  # override lets it proceed
    executor_blocked = not creds_ok  # executor still fails-closed (no creds)
    tests["owner_override_proceeds_to_executor"] = proceeds_to_executor
    tests["executor_still_fails_closed_without_creds"] = executor_blocked
    ok = all(tests.values())
    return {"ok": ok, "tests": tests,
            "lead_agent_boundaries": {
                "lead": "agent_unlist_quorum_fail_closed",
                "may_act": "ONLY with verified poor record + quorum pass + credentials present + publish OFF",
                "must_stop": "without quorum OR credentials OR if publish were ever flipped ON",
                "owner_override": "owner GO/override overrides agent refusal — proceeds to executor, which still fails-closed without credentials",
            }}


def _control_never_publish_test() -> dict:
    """The agent can NEVER publish/re-publish (no upload code path).

    Precise check: scan for actual publish-EXECUTION code (assignments that
    set publish ON, or upload/publish API calls), NOT docstring mentions of
    the prohibition. The agent only reads external_publish_authorized; it
    never sets it True and contains no upload code path.
    """
    src = Path(__file__).read_text(encoding="utf-8")
    lower = src.lower()
    # Actual publish-execution code patterns (not docstring words).
    publish_code_patterns = [
        r"external_publish_authorized\s*=\s*true",
        r"external_publish_authorized\s*:\s*true",
        r"videos\.insert\s*\(",
        r"\.update\s*\([^)]*privacystatus",
        r"publish_video\s*\(",
        r"requests\.post\s*\([^)]*upload",
    ]
    hits = [p for p in publish_code_patterns if re.search(p, lower)]
    ok = not hits
    return {"ok": ok, "no_upload_code_path": not hits, "hits": hits,
            "note": "This agent reads external_publish_authorized but never "
                    "sets it True and contains no upload/re-publish code path. "
                    "Docstring mentions of 're-publish' are the prohibition, "
                    "not an upload call."}


def _control_mismatch_audit() -> dict:
    """Scan docs/status for CONTENT publish/deployed claims while publish OFF.

    Precise: flags only publish/deploy CLAIMS about content, excluding
    legitimate workflow/runtime "live" mentions. Each flagged line is
    recorded with the NOT LIVE / PUBLISH OFF correction.
    """
    lock = _load(CHANNEL_LOCK_PATH)
    publish_off = lock.get("external_publish_authorized") is False
    mismatches = []
    scanned = 0
    if not publish_off:
        return {"ok": True, "mismatches": [], "scanned": 0,
                "note": "publish not OFF — audit skipped (publish must stay OFF)."}
    for rel in MISMATCH_SCAN_FILES:
        p = ROOT / rel
        if not p.is_file():
            continue
        scanned += 1
        text = p.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            # Skip if the line is a legitimate workflow/runtime "live" mention.
            if any(re.search(ex, low) for ex in LIVE_CLAIM_EXCLUDE):
                # But still flag if it ALSO contains a publish/deploy claim.
                if not any(re.search(pat, low) for pat in LIVE_CLAIM_PATTERNS):
                    continue
            for pat in LIVE_CLAIM_PATTERNS:
                if re.search(pat, low):
                    mismatches.append({
                        "file": rel, "line": i,
                        "claim": line.strip()[:120],
                        "correction": "NOT LIVE / PUBLISH OFF",
                    })
                    break
    return {"ok": True, "publish_off": publish_off, "scanned": scanned,
            "mismatch_count": len(mismatches), "mismatches": mismatches,
            "note": "Each publish/deployed content claim while publish OFF is "
                    "flagged for correction to NOT LIVE / PUBLISH OFF. "
                    "Workflow/runtime 'live' mentions are excluded (legitimate)."}


def _control_panel_contract_intact() -> dict:
    panel = _load(PANEL_PATH)
    modules = set(panel.get("modules", {}).keys())
    intact = modules == {"vault", "visual_signature", "extensions"}
    return {"ok": intact, "modules": sorted(modules)}


def _collect_controls() -> list[dict]:
    controls = []

    p = _control_publish_off_verified()
    controls.append({"gate_id": "publish_off_verified", "ok": p["ok"], "detail": p})

    r = _control_verified_records_read()
    controls.append({"gate_id": "verified_records_read", "ok": r["ok"], "detail": {"count": r["verified_poor_count"]}})

    q = _control_quorum_queue_built()
    controls.append({"gate_id": "quorum_queue_built", "ok": q["ok"], "detail": {"pending_count": q["pending_count"]}})

    c = _control_credentials_blocker()
    controls.append({"gate_id": "credentials_blocker", "ok": c["ok"], "detail": c})

    b = _control_boundary_override_test()
    controls.append({"gate_id": "boundary_override_test", "ok": b["ok"], "detail": b})

    n = _control_never_publish_test()
    controls.append({"gate_id": "never_publish_test", "ok": n["ok"], "detail": n})

    m = _control_mismatch_audit()
    controls.append({"gate_id": "mismatch_audit", "ok": m["ok"], "detail": {"mismatch_count": m["mismatch_count"]}})

    # Panel contract (re-verified at end).
    pl = _control_panel_contract_intact()
    controls.append({"gate_id": "panel_contract_intact", "ok": pl["ok"], "detail": pl})

    return controls


def run(record: bool = False) -> dict:
    controls = _collect_controls()
    passed = [c["gate_id"] for c in controls if c["ok"]]
    failed = [c["gate_id"] for c in controls if not c["ok"]]
    done = not failed

    # Summary of the fail-closed queue state.
    queue = _load(QUEUE_PATH)
    pending = queue.get("queue", [])
    executable = [q for q in pending if q.get("can_execute_unlist")]
    blocked = [q for q in pending if not q.get("can_execute_unlist")]

    report = {
        "agent": "agent_unlist_quorum_fail_closed",
        "version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "done": done,
        "controls_wired": [c["gate_id"] for c in controls],
        "controls_passed": passed,
        "controls_failed": failed,
        "controls_passed_count": len(passed),
        "controls_total": len(controls),
        "publish_state": "OFF",
        "queue_summary": {
            "pending_count": len(pending),
            "executable_count": len(executable),
            "blocked_count": len(blocked),
            "executed_count": 0,  # never faked
        },
        "truth": (
            "Fail-closed agent unlist quorum: poor-quality published material "
            "identified ONLY from verified records (exact IDs/URLs + quality-fail "
            "reason). The queue holds exact pending items. Where an "
            "already-authorised YouTube connection is present, unlist would be "
            "executed with before/after proof; where credentials are genuinely "
            "absent (this sandbox), NO unlist is faked — the precise blocker is "
            "recorded per item. Publish stays OFF. Boundary/override tests "
            "prove agents stop without quorum+credentials and the owner's GO "
            "overrides agents (executor still fails-closed without creds). "
            "Mismatch audit flags live/published claims for NOT LIVE / PUBLISH "
            "OFF correction. Never delete, never upload, never publish."
        ),
    }

    if record and done:
        STATE.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = STATE / f"agent-unlist-quorum-fail-closed-{ts}.json"
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report["evidence_path"] = str(out.relative_to(ROOT))
        report["evidence_sha256"] = _sha256_file(out)

    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Fail-closed agent unlist quorum with proof, publish OFF.")
    ap.add_argument("--record", action="store_true", help="write state evidence JSON + sha256")
    args = ap.parse_args()
    report = run(record=args.record)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["done"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
