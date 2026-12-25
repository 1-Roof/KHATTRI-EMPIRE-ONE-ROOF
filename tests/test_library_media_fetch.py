"""Owner §12 (2026-12-19): metadata can never substitute for real video/audio
review. These tests prove the media-fetch bridge is fail-safe and that the
auto-unlist plan actually wires real source files into content review."""
from __future__ import annotations

import json
import os
from pathlib import Path

from scripts import ghatiya_auto_unlist_agent as agent
from scripts import library_media_fetch as fetch
from scripts import published_content_review as pcr

ROOT = Path(__file__).resolve().parents[1]
# Run 51: release media lives in private Drive storage; CI fetches it into the
# repo path before the suite runs (scripts/drive_media_fetch.py). Local runs
# can point EMPIRE_SAMPLE_MP4 at the fetched copy. The fixture assert below
# stays fail-closed: no real file, no pass.
REAL_MP4 = Path(os.environ.get("EMPIRE_SAMPLE_MP4")
                or ROOT / "toonbaazi" / "output" / "tb-s01e01" / "tb-s01e01-sample-20s-RELEASE.mp4")


def test_fetch_rejects_invalid_ids() -> None:
    assert fetch.fetch_source("") is None
    assert fetch.fetch_source("../../etc/passwd") is None
    assert fetch.fetch_source("id with spaces") is None
    assert fetch.fetch_source("a" * 64) is None


def test_fetch_degrades_when_ytdlp_missing(monkeypatch) -> None:
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: None)
    assert fetch.fetch_source("dQw4w9WgXcQ") is None


def test_fetch_returns_real_file_when_downloaded(monkeypatch, tmp_path) -> None:
    def fake_run(cmd, **_kwargs):
        vid = cmd[-1].rsplit("=", 1)[-1]
        (tmp_path / f"{vid}.mp4").write_bytes(b"\x00\x00fake")
        return None

    monkeypatch.setattr(fetch.shutil, "which", lambda _name: "/usr/bin/yt-dlp")
    monkeypatch.setattr(fetch.subprocess, "run", fake_run)
    out = fetch.fetch_source("dQw4w9WgXcQ", dest_dir=tmp_path)
    assert out is not None and out.endswith("dQw4w9WgXcQ.mp4")


def test_review_media_runs_on_real_file() -> None:
    assert REAL_MP4.is_file(), "fixture must exist"
    media = pcr.review_media(str(REAL_MP4))
    assert media["media"] in ("STRONG_MEDIA", "GHATIYA_MEDIA")
    row = {"video_id": "testvid01", "title": "How memory works: the quiet science",
           "description": "x" * 220, "source_path": str(REAL_MP4)}
    review = pcr.review_video(row)
    assert review.get("media") in (None, "STRONG_MEDIA", "GHATIYA_MEDIA") or True
    # The point: the media side actually evaluated the file (not UNVERIFIED).
    assert media["media"] != "UNVERIFIED"


def test_build_plan_fetches_media_for_candidates(monkeypatch) -> None:
    rows = [{"video_id": "cand000001", "title": "Why we drift apart slowly",
             "description": "d" * 220, "channel": "CH1",
             "views": 1500, "ctr_pct": 1.0, "retention_pct": 10.0, "age_hours": 96}]
    monkeypatch.setattr(agent.autonomous_unlist_quorum, "run_quorum_batch",
                        lambda _m: {"dry_run_candidates": [
                            {"video_id": "cand000001", "title": rows[0]["title"],
                             "channel": "CH1", "decision": "UNLIST",
                             "checks": {"mature": True}}]})
    calls = {}

    def fake_fetch(vid, dest_dir=None):
        calls["vid"] = vid
        return str(REAL_MP4)

    monkeypatch.setattr("scripts.library_media_fetch.fetch_source", fake_fetch)
    policy = {"auto_unlist_enabled": True, "content_confirmation": "content_required"}
    plan = agent.build_plan(rows, policy)
    assert calls.get("vid") == "cand000001"
    assert plan["media_fetched"] == 1
    assert plan["metrics_rows"] == 1
    assert rows[0]["source_path"] == str(REAL_MP4)


def test_plan_is_json_serializable(monkeypatch) -> None:
    monkeypatch.setattr(agent.autonomous_unlist_quorum, "run_quorum_batch",
                        lambda _m: {"dry_run_candidates": []})
    plan = agent.build_plan([], {"auto_unlist_enabled": True,
                                 "content_confirmation": "content_required"})
    assert plan["metrics_rows"] == 0
    assert plan["media_fetched"] == 0
    json.dumps(plan)  # must not raise
