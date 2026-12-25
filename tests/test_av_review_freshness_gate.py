"""An A/V verdict must be about the video the Empire actually ships.

On 2026-12-25 the A/V record said CH3 was "already refused" for a cut hashing
`890f0ae9…` while the repository ships `dad74088…`; Instagram had the same drift.
Worse than a wrong report: a refused video is deliberately given no further
Flash calls, so a receipt bound to the wrong cut stops the shipped file from ever
being reviewed.

These tests pin the binding rule with real files and real hashes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import av_review_freshness_gate as gate  # noqa: E402


def _write(path: Path, data: bytes = b"video-bytes") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _setup(tmp_path: Path, *, reviewed: bytes, tracked: bytes) -> tuple[Path, Path]:
    artifact = _write(tmp_path / "ch3" / "rendered" / "LATEST.mp4", tracked)
    config = tmp_path / "lanes.json"
    config.write_text(json.dumps({
        "schema": "AV_REVIEW_LANE_ARTIFACTS_V1",
        "lanes": {"ch3": {"artifact": str(artifact.relative_to(tmp_path))}},
    }))
    av = tmp_path / "av.json"
    av.write_text(json.dumps({
        "schema": "AV_AUTO_REVIEW_V1",
        "updated_at_utc": "2026-12-25T08:00:00Z",
        "latest": {"ch3": {"video_sha256": gate.sha256_file(_write(tmp_path / "copy.mp4", reviewed)),
                           "review_state": "INCOMPLETE", "ok": False}},
    }))
    return av, config


class TestBinding:
    def test_receipt_about_the_tracked_file_is_current(self, tmp_path):
        av, config = _setup(tmp_path, reviewed=b"same", tracked=b"same")
        report = gate.evaluate(av, config, tmp_path)
        assert report["ok"] is True, report
        assert report["rows"][0]["verdict"] == "CURRENT"
        assert report["stale_lanes"] == []

    def test_receipt_about_another_cut_is_stale_and_fails(self, tmp_path):
        av, config = _setup(tmp_path, reviewed=b"old-cut", tracked=b"shipped-cut")
        report = gate.evaluate(av, config, tmp_path)
        assert report["ok"] is False
        assert report["verdict"] == "STALE_RECEIPTS_PRESENT"
        assert report["stale_lanes"] == ["ch3"]
        row = report["rows"][0]
        assert row["reviewed_sha256"] != row["tracked_sha256"]
        assert "still needs a review" in row["why"]

    def test_missing_tracked_artifact_is_not_a_pass(self, tmp_path):
        av, config = _setup(tmp_path, reviewed=b"x", tracked=b"x")
        (tmp_path / "ch3" / "rendered" / "LATEST.mp4").unlink()
        report = gate.evaluate(av, config, tmp_path)
        assert report["rows"][0]["verdict"] == "MISSING"
        assert report["ok"] is True  # nothing stale to distrust, but nothing verified either

    def test_lane_without_tracked_artifact_is_unverifiable(self, tmp_path):
        config = tmp_path / "lanes.json"
        config.write_text(json.dumps({"lanes": {"ch1": {"artifact": None}}}))
        av = tmp_path / "av.json"
        av.write_text(json.dumps({"latest": {"ch1": {"video_sha256": "a" * 64,
                                                     "review_state": "INCOMPLETE"}}}))
        report = gate.evaluate(av, config, tmp_path)
        assert report["rows"][0]["verdict"] == "UNVERIFIABLE"
        assert report["ok"] is True

    def test_no_receipt_is_reported_not_invented(self, tmp_path):
        av, config = _setup(tmp_path, reviewed=b"z", tracked=b"z")
        av.write_text(json.dumps({"latest": {}}))
        report = gate.evaluate(av, config, tmp_path)
        assert report["rows"][0]["verdict"] == "NO_RECEIPT"


class TestShippedRecord:
    def test_every_configured_lane_is_judged(self):
        report = gate.evaluate()
        lanes = gate.load_config()["lanes"]
        assert {row["lane"] for row in report["rows"]} == set(lanes)
        assert set(report["counts"]) <= {"CURRENT", "STALE", "MISSING", "UNVERIFIABLE", "NO_RECEIPT"}

    def test_stale_lane_is_named_in_the_report(self):
        """The 2026-12-25 drift must stay visible, not be rounded away."""
        report = gate.evaluate()
        for row in report["rows"]:
            if row["verdict"] == "STALE":
                assert row["lane"] in report["stale_lanes"]
                assert row["reviewed_sha256"] != row["tracked_sha256"]

    def test_cli_exit_code_follows_the_verdict(self, tmp_path, capsys):
        av, config = _setup(tmp_path, reviewed=b"one", tracked=b"two")
        args = ["--av", str(av), "--config", str(config), "--root", str(tmp_path)]
        assert gate.main(args) == 1
        assert gate.main([*args, "--allow-stale"]) == 0
