#!/usr/bin/env python3
"""Create/validate a bounded receipt for CH3's real scheduled source-fetch path.

A receipt proves that the workflow fetched a recent source snapshot and passed
citation-coverage, creative QC, and premium preflight. It emphatically does not
prove that the source claims are true or authorize publishing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from scripts.ch3_fact_check_gate import evaluate_asset

SCHEMA = "CH3_LIVE_FETCH_RECEIPT_V1"
MAX_AGE = timedelta(hours=72)
MAX_FUTURE_SKEW = timedelta(minutes=5)
SHA256 = re.compile(r"^[a-f0-9]{64}$")
GIT_SHA = re.compile(r"^[a-f0-9]{40}$")


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def _load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object")
    return value


def build_receipt(
    draft: dict[str, Any],
    preflight: dict[str, Any],
    *,
    draft_bytes: bytes,
    run_id: str,
    workflow_sha: str,
    event: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("receipt time must be timezone-aware")
    if not run_id.isdigit() or not GIT_SHA.fullmatch(workflow_sha):
        raise ValueError("workflow run id or commit SHA is invalid")
    if event not in {"schedule", "workflow_dispatch"}:
        raise ValueError("only production workflow events can prove live fetch")
    fact = preflight.get("fact_check") if isinstance(preflight.get("fact_check"), dict) else {}
    quality = preflight.get("quality_gate") if isinstance(preflight.get("quality_gate"), dict) else {}
    premium = preflight.get("premium") if isinstance(preflight.get("premium"), dict) else {}
    if not (preflight.get("ready_to_render") is True and fact.get("ok") is True
            and quality.get("ok") is True and premium.get("ok") is True):
        raise ValueError("source, quality, and premium preflight must all pass")
    citation = evaluate_asset(draft, now=now)
    if citation.get("ok") is not True or citation.get("state") != "CITATION_COVERAGE_PASS_NOT_FACT_VERIFIED":
        raise ValueError("fresh source citation coverage did not pass")
    sources = draft.get("source_evidence", {}).get("sources", [])
    captured = [_time(item.get("captured_at_utc")) for item in sources if isinstance(item, dict)]
    if not captured or any(value is None for value in captured):
        raise ValueError("every source needs a valid captured_at_utc")
    age = now.astimezone(timezone.utc) - min(captured)
    if age < -MAX_FUTURE_SKEW or age > MAX_AGE:
        raise ValueError("source snapshot is outside the 72-hour live-fetch window")
    return {
        "schema": SCHEMA,
        "ok": True,
        "workflow_run_id": run_id,
        "workflow_sha": workflow_sha,
        "event": event,
        "created_at_utc": now.astimezone(timezone.utc).isoformat(),
        "draft_sha256": hashlib.sha256(draft_bytes).hexdigest(),
        "source_count": len(sources),
        "claim_count": citation.get("claim_count", 0),
        "citation_state": citation["state"],
        "quality_preflight_passed": True,
        "premium_preflight_passed": True,
        "fetch_step_successful": True,
        "fact_accuracy_verified": False,
        "publish_authorized": False,
        "truth": "Workflow fetch and citation coverage verified; source truth, independent fact-check, and publish authorization are not certified.",
    }


def validate_receipt(receipt: Any, draft_path: Path, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    failures: list[str] = []
    if not isinstance(receipt, dict) or receipt.get("schema") != SCHEMA:
        return {"ok": False, "failures": ["receipt schema invalid or missing"]}
    draft_path = Path(draft_path)
    try:
        raw = draft_path.read_bytes()
        draft = _load(draft_path)
    except (OSError, UnicodeDecodeError, ValueError):
        return {"ok": False, "failures": ["current CH3 draft unreadable"]}
    if receipt.get("ok") is not True or receipt.get("fetch_step_successful") is not True:
        failures.append("workflow fetch success not recorded")
    if receipt.get("publish_authorized") is not False or receipt.get("fact_accuracy_verified") is not False:
        failures.append("receipt crossed its non-authorizing evidence boundary")
    run_id = receipt.get("workflow_run_id")
    if not isinstance(run_id, str) or not run_id.isdigit():
        failures.append("workflow run id invalid")
    if not isinstance(receipt.get("workflow_sha"), str) or not GIT_SHA.fullmatch(receipt["workflow_sha"]):
        failures.append("workflow commit SHA invalid")
    if receipt.get("event") not in {"schedule", "workflow_dispatch"}:
        failures.append("event was not a scheduled/manual production workflow")
    if receipt.get("draft_sha256") != hashlib.sha256(raw).hexdigest():
        failures.append("receipt does not bind the current exact draft")
    created = _time(receipt.get("created_at_utc"))
    if created is None:
        failures.append("receipt timestamp invalid")
    else:
        age = now.astimezone(timezone.utc) - created
        if age < -MAX_FUTURE_SKEW or age > MAX_AGE:
            failures.append("receipt is outside the 72-hour freshness window")
    citation = evaluate_asset(draft, now=now)
    if citation.get("ok") is not True or citation.get("state") != "CITATION_COVERAGE_PASS_NOT_FACT_VERIFIED":
        failures.append("current draft citation coverage is not valid/fresh")
    return {"ok": not failures, "failures": failures,
            "fact_accuracy_verified": False, "publish_authorized": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--preflight", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--event", required=True)
    args = parser.parse_args()
    try:
        draft_path = Path(args.draft)
        raw = draft_path.read_bytes()
        receipt = build_receipt(_load(draft_path), _load(Path(args.preflight)),
                                draft_bytes=raw, run_id=args.run_id,
                                workflow_sha=args.workflow_sha, event=args.event)
        Path(args.out).write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": f"receipt refused: {type(exc).__name__}: {exc}"}))
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
