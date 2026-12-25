"""The percentage may only move when the thing it counts is really there.

Three cells read false on 2026-12-25 while the channels behind them were fine:

* CH1 "scripted" looked at `runtime/ch1-autopilot/*-draft.json`, and `runtime/`
  is gitignored -- a draft written there never reaches the checkout the score is
  computed from, so the cell could stay false while CH1 wrote every day.
* Instagram and Facebook "qc receipts" ran their own quality gates through
  `_run`, which spawned `python scripts/<gate>.py` without the repository root on
  PYTHONPATH. Those gates start with `from scripts.x import y`, so they died with
  ModuleNotFoundError, `_run` returned `{}`, and the cell scored false. The gates
  themselves pass with zero failures.
* Facebook was graded on `FB-DRAFT-001.json`, the pipeline's placeholder slot,
  rather than the draft the lane ships.

Each guard below fails if one of those blind spots comes back.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import overall_empire_score as score  # noqa: E402

DRAFT = "instagram/production/drafts/IG-DAILY-LATEST.json"
FB_SHIPPED = "facebook/production/drafts/FB-FIRST-POST.json"
FB_PLACEHOLDER = "facebook/production/drafts/FB-DRAFT-001.json"


class TestTheRunnerCanRunItsGates:
    def test_a_gate_that_imports_scripts_is_actually_executed(self):
        """The blind spot: an import error is not a failed gate."""
        report = score._run("instagram_quality_gate.py", str(ROOT / DRAFT), timeout=180)
        assert report, "gate produced no JSON: it could not run (import path broken?)"
        assert report.get("ok") is True, report.get("failures")

    def test_the_runner_puts_the_repository_root_on_the_path(self):
        report = score._run("facebook_quality_gate.py", str(ROOT / FB_SHIPPED), timeout=180)
        assert report.get("ok") is True, report.get("failures")


class TestQualityReceipts:
    def test_instagram_receipts_come_from_its_own_gate(self):
        assert score.CHANNELS["Instagram"]["qc_receipts"]() is True

    def test_facebook_is_graded_on_the_draft_it_ships(self):
        shipped = score._run("facebook_quality_gate.py", str(ROOT / FB_SHIPPED), timeout=180)
        placeholder = score._run("facebook_quality_gate.py", str(ROOT / FB_PLACEHOLDER), timeout=180)
        assert shipped.get("ok") is True
        # The placeholder is not content; grading it said the wrong thing about the lane.
        assert placeholder.get("ok") is not True
        assert score.CHANNELS["Facebook"]["qc_receipts"]() is True


class TestCh1IsScripted:
    def test_a_committed_draft_with_real_narration_counts(self):
        assert score._ch1_committed_script_words() >= 120
        assert score.CHANNELS["CH1"]["script"]() is True

    def test_a_stub_draft_proves_nothing(self, tmp_path, monkeypatch):
        stub_dir = tmp_path / "ch1" / "production" / "drafts"
        stub_dir.mkdir(parents=True)
        (stub_dir / "CH1-nothing-scripts.json").write_text(json.dumps({
            "schema": "KHATTRI_CH1_SCRIPTS_V1",
            "topic_id": "nothing",
            "long": {"kind": "long", "narration_text": "   ", "word_count": 0},
            "shorts": [],
        }), encoding="utf-8")
        monkeypatch.setattr(score, "ROOT", tmp_path)
        assert score._ch1_committed_script_words() == 0

    def test_the_topic_bank_can_still_feed_the_lane(self):
        """The bank was exhausted (83 topics used, all of them), which is why
        rotation wrapped and the writer re-produced used subjects."""
        bank = json.loads((ROOT / "config" / "ch1-topic-bank.json").read_text(encoding="utf-8"))
        topics = bank["topics"]
        ids = [t["id"] for t in topics]
        assert len(ids) == len(set(ids)), "duplicate topic id in the bank"
        required = {"id", "title", "hook", "core_concept", "mechanism_points", "real_world_cue", "cta_line"}
        for topic in topics:
            missing = required - set(topic)
            assert not missing, f"{topic.get('id')} missing {missing}"
            assert len(topic["mechanism_points"]) >= 3, topic["id"]
        assert len(topics) >= 38, "the eight original topics added on 2026-12-25 are gone"
