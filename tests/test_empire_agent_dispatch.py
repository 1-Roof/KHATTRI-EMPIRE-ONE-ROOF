"""Empire agent dispatch = the hierarchy's execution layer (Owner: agents lagao)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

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
    assert channels["ch3"]["research_feed_wiring"]["live_fetch_verified"] is False
    assert "fresh fetch receipt missing/invalid" in channels["ch3"]["blocker"]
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


def test_lanes_cover_hierarchy():
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    assert set(ad.LANES) == {"master_control", "content", "paper_trading",
                             "engineering_security", "council", "channel_teams",
                             "hygiene_sync"}
