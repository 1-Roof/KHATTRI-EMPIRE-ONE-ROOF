"""Empire agent dispatch = the hierarchy's execution layer (Owner: agents lagao)."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_dispatch_fast_all_lanes():
    p = subprocess.run([sys.executable, "scripts/empire_agent_dispatch.py", "--fast"],
                       capture_output=True, text=True, timeout=300, cwd=ROOT)
    # handoff file written + valid schema
    hands = sorted((ROOT / "state").glob("agent-dispatch-*.json"))
    assert hands, "no handoff written"
    d = json.loads(hands[-1].read_text(encoding="utf-8"))
    assert d["schema"] == "EMPIRE_AGENT_DISPATCH_V1"
    assert d["execution_scope"] == "LOCAL_CONTROL_CHECKS_NOT_INDEPENDENT_AGENT_EXECUTION"
    assert d["agent_workers_verified"] == 0
    assert d["lanes_total"] == 7
    assert d["lanes_ok"] == 7, f"control failures: {[k for k,v in d['results'].items() if not v['ok']]}"
    council = d["results"]["council"]["checks"]
    assert council["failure_investigator_tests_passed"] and council["failure_investigator_tests_count"] > 0
    assert council["executioner_refusal_tests_passed"] and council["executioner_tests_count"] > 0
    channels = d["results"]["channel_teams"]["production_status"]
    assert set(channels) == {"ch1", "ch2", "ch3", "facebook", "instagram"}
    assert any(row["publish_authorized"] is False for row in channels.values())
    assert channels["ch3"]["research_feed_wiring"]["code_present"] is True
    assert channels["ch3"]["research_feed_wiring"]["workflow_invokes_feed"] is True
    # The committed receipt is valid for 72 hours and for one exact draft, so either
    # answer can be true today. It must agree with its own failure list.
    wiring = channels["ch3"]["research_feed_wiring"]
    assert wiring["live_fetch_verified"] is (not wiring["receipt_failures"])
    assert channels["ch3"]["publish_authorized"] is False
    assert "account production blocked" in p.stdout
    assert p.returncode == 0


def test_dispatch_handoffs_never_overwrite_each_other():
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    first = ad.dispatch(fast=True)
    second = ad.dispatch(fast=True)
    first_path = ROOT / first["handoff_file"]
    second_path = ROOT / second["handoff_file"]
    assert first_path != second_path
    assert first_path.is_file() and second_path.is_file()


def test_council_fails_closed_if_behavioral_duties_do_not_run(monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    monkeypatch.setattr(ad, "_pytest_check", lambda _module: (False, 0, "test runner missing"))
    result = ad.council(fast=True)
    assert result["ok"] is False
    assert result["checks"]["failure_investigator_tests_passed"] is False
    assert result["checks"]["executioner_refusal_tests_passed"] is False


@pytest.mark.parametrize("verified, blocker", [
    (False, "fresh fetch receipt missing/invalid"),
    (True, "independent source truth review remains unverified"),
])
def test_ch3_stays_blocked_with_and_without_a_fetch_receipt(tmp_path, monkeypatch, verified, blocker):
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    (tmp_path / "production-readiness.json").write_text(json.dumps({
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "lanes": [{
        "lane": "CH3", "live_state": "BLOCKED_OPERATIONAL", "publish_authorized": False,
        "blocker": "no live research feed wired yet"}]}), encoding="utf-8")
    monkeypatch.setattr(ad, "STATE", tmp_path)
    monkeypatch.setattr(ad, "ch3_feed_wiring", lambda _root: {
        "code_present": True, "workflow_invokes_feed": True,
        "live_fetch_verified": verified, "receipt_failures": []})
    row = ad.channel_teams(fast=True)["production_status"]["ch3"]
    assert blocker in row["blocker"]
    assert row["publish_authorized"] is False


def test_ch3_feed_wiring_is_structural_not_live_fetch_proof(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    scripts = tmp_path / "scripts"
    workflows = tmp_path / ".github" / "workflows"
    scripts.mkdir()
    workflows.mkdir(parents=True)
    (scripts / "ch3_live_feed.py").write_text(
        "LIVE_FEEDS: tuple = ()\ndef fetch_live_items(): pass\n", encoding="utf-8"
    )
    (workflows / "ch3-daily-produce.yml").write_text(
        "run: python scripts/ch3_live_feed.py\nrun: python scripts/ch3_live_fetch_receipt.py\nstate/ch3-live-fetch-verification.json\n", encoding="utf-8"
    )
    proof = ad.ch3_feed_wiring(tmp_path)
    assert proof["code_present"] is True
    assert proof["workflow_invokes_feed"] is True
    assert proof["live_fetch_verified"] is False
    assert proof["receipt_failures"]


def test_ch3_live_fetch_requires_persisted_exact_candidate_receipt(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad
    from datetime import datetime, timedelta, timezone
    import hashlib
    from scripts.ch3_fact_check_gate import evaluate_asset
    from scripts.ch3_live_fetch_receipt import build_receipt

    scripts = tmp_path / "scripts"
    workflows = tmp_path / ".github" / "workflows"
    draft_path = tmp_path / "ch3" / "production" / "daily" / "CH3-DAILY-LATEST.json"
    state = tmp_path / "state"
    scripts.mkdir()
    workflows.mkdir(parents=True)
    state.mkdir()
    (scripts / "ch3_live_feed.py").write_text(
        "LIVE_FEEDS: tuple = ()\ndef fetch_live_items(): pass\n", encoding="utf-8"
    )
    (workflows / "ch3-daily-produce.yml").write_text(
        "run: python scripts/ch3_live_feed.py\nrun: python scripts/ch3_live_fetch_receipt.py\nstate/ch3-live-fetch-verification.json\n", encoding="utf-8"
    )
    now = datetime.now(timezone.utc)
    text = "Bound source snapshot text with a factual claim."
    draft = {"source_evidence": {"schema": "CH3_SOURCE_EVIDENCE_V1", "sources": [{
        "source_id": "SRC-1", "title": "Test source", "url": "https://science.nasa.gov/test",
        "captured_at_utc": (now - timedelta(minutes=5)).isoformat(),
        "snapshot_text": text, "content_sha256": hashlib.sha256(text.encode()).hexdigest(),
    }], "claims": [{"claim_id": "C-1", "text": text, "source_ids": ["SRC-1"]}]}}
    raw = json.dumps(draft, sort_keys=True).encode()
    draft_path.parent.mkdir(parents=True)
    draft_path.write_bytes(raw)
    preflight = {"ready_to_render": True, "fact_check": evaluate_asset(draft, now=now),
                 "quality_gate": {"ok": True}, "premium": {"ok": True}}
    receipt = build_receipt(draft, preflight, draft_bytes=raw, run_id="9876",
                            workflow_sha="b" * 40, event="schedule", now=now)
    (state / "ch3-live-fetch-verification.json").write_text(json.dumps(receipt))
    proof = ad.ch3_feed_wiring(tmp_path)
    assert proof["live_fetch_verified"] is True
    assert proof["receipt_failures"] == []


def _ch3_review_root(tmp_path, *, draft_sha=None, **overrides):
    """Tmp root with feed wiring + a draft + an agent review record."""
    import hashlib

    scripts = tmp_path / "scripts"
    workflows = tmp_path / ".github" / "workflows"
    draft_path = tmp_path / "ch3" / "production" / "daily" / "CH3-DAILY-LATEST.json"
    state = tmp_path / "state"
    scripts.mkdir(parents=True, exist_ok=True)
    workflows.mkdir(parents=True, exist_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    (scripts / "ch3_live_feed.py").write_text(
        "LIVE_FEEDS: tuple = ()\ndef fetch_live_items(): pass\n", encoding="utf-8"
    )
    (workflows / "ch3-daily-produce.yml").write_text(
        "run: python scripts/ch3_live_feed.py\nrun: python scripts/ch3_live_fetch_receipt.py\nstate/ch3-live-fetch-verification.json\n", encoding="utf-8"
    )
    raw = b'{"slot_id": "CH3-DAILY-LATEST"}'
    draft_path.parent.mkdir(parents=True, exist_ok=True)
    draft_path.write_bytes(raw)
    review = {
        "schema": "CH3_AGENT_SOURCE_REVIEW_V1",
        "verdict": "SUPPORTED_BY_LIVE_SOURCE",
        "reviewer_type": "AI_AGENT",
        "publish_authorized": False,
        "draft_sha256": draft_sha or hashlib.sha256(raw).hexdigest(),
        "reviewed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    review.update(overrides)
    (state / "ch3-agent-source-review.json").write_text(
        json.dumps(review), encoding="utf-8")
    return draft_path


def test_ch3_agent_review_requires_exact_draft_binding(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad
    from datetime import timedelta

    _ch3_review_root(tmp_path)
    assert ad.ch3_feed_wiring(tmp_path)["agent_source_review_recorded"] is True

    # A regenerated daily draft (different bytes) invalidates the review.
    _ch3_review_root(tmp_path, draft_sha="0" * 64)
    assert ad.ch3_feed_wiring(tmp_path)["agent_source_review_recorded"] is False

    # A record claiming publish authority is not this agent evidence.
    _ch3_review_root(tmp_path, publish_authorized=True)
    assert ad.ch3_feed_wiring(tmp_path)["agent_source_review_recorded"] is False

    # Stale reviews (past the 30-day bound) do not count either.
    _ch3_review_root(tmp_path, reviewed_at_utc=(
        datetime.now(timezone.utc) - timedelta(days=31)).isoformat())
    assert ad.ch3_feed_wiring(tmp_path)["agent_source_review_recorded"] is False


def test_ch3_blocker_names_agent_review_only_when_recorded(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    (tmp_path / "production-readiness.json").write_text(json.dumps({
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "lanes": [{
        "lane": "CH3", "live_state": "BLOCKED_OPERATIONAL", "publish_authorized": False,
        "blocker": "no live research feed wired yet"}]}), encoding="utf-8")
    monkeypatch.setattr(ad, "STATE", tmp_path)
    monkeypatch.setattr(ad, "ch3_feed_wiring", lambda _root: {
        "code_present": True, "workflow_invokes_feed": True,
        "live_fetch_verified": True, "agent_source_review_recorded": True,
        "receipt_failures": []})
    row = ad.channel_teams(fast=True)["production_status"]["ch3"]
    assert "agent source review recorded" in row["blocker"]
    assert "human independent review + publish GO pending" in row["blocker"]
    assert row["publish_authorized"] is False


def test_lanes_cover_hierarchy():
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    assert set(ad.LANES) == {"master_control", "content", "paper_trading",
                             "engineering_security", "council", "channel_teams",
                             "hygiene_sync"}
