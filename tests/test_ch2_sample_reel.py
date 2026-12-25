"""CH2's review sample must move, cut and fit — and it must not lie about variety.

What was measured on 2026-12-25 before this file existed:

  * the tracked CH2 sample (``tb-s01e01-sample-20s-RELEASE.mp4``) was **24 fps**
    while ``ch2_video_assembler.DEFAULT_FPS`` had been 60 — a stale artifact, the
    same class of bug as the Instagram reel;
  * ``--sample-clip --sample-seconds 35`` walked the plan in order, so a 35 s cut
    showed **four** 10–11 s holds from one scene: four distinct pictures at
    6.86 cuts/min. That is the "slideshow" the owner keeps rejecting;
  * every scene of the episode is the same café set, so even twelve different
    authored keyframes only measure **5 distinct pictures** on the gate's own
    8x8 grey scale. The variety limit is the art, not the frame rate.

``--sample-shots N`` builds an honest variety reel: N shots spread across the
plan, each an equal slice of the requested seconds, every entry from the real
plan with its own keyframe and cues. The guards below pin the plan shape and the
delivered reel.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import ch2_video_assembler as asm  # noqa: E402

BARS = json.loads((ROOT / "config" / "channel-craft-bars.json").read_text(encoding="utf-8"))["bars"]
EP_DIR = ROOT / "toonbaazi" / "production" / "episodes" / "tb-s01e01"
REEL = ROOT / "toonbaazi" / "output" / "tb-s01e01" / "tb-s01e01-sample-35s-60FPS-REEL.mp4"
MAX_FILE_BYTES = 10_000_000  # scripts/snapshot_budget_gate.py MAX_FILE_BYTES


def _plan(**kwargs):
    return asm.build_render_plan(EP_DIR, **kwargs)


class TestTheReelPlan:
    def test_the_default_sample_still_walks_the_plan_in_order(self):
        plan = _plan(sample_clip=True, sample_seconds=35)
        assert plan["sample_reel_shots"] == 0
        assert plan["total_duration_seconds"] <= 35 + 0.01
        assert plan["shot_count"] < 12  # four long holds: the slideshow problem

    def test_a_variety_reel_shows_the_requested_number_of_shots(self):
        plan = _plan(sample_clip=True, sample_seconds=35, sample_shots=12)
        assert plan["sample_reel_shots"] == 12
        assert plan["shot_count"] == 12
        images = [row["image"] for row in plan["shots"]]
        assert len(set(images)) == 12, "every reel shot must use its own keyframe"

    def test_a_variety_reel_meets_the_cut_bar(self):
        plan = _plan(sample_clip=True, sample_seconds=35, sample_shots=12)
        per_minute = plan["shot_count"] / (plan["total_duration_seconds"] / 60.0)
        assert per_minute >= BARS["ch2"]["cuts_per_minute_min"], per_minute

    def test_a_variety_reel_honours_the_requested_length(self):
        plan = _plan(sample_clip=True, sample_seconds=35, sample_shots=12)
        assert abs(plan["total_duration_seconds"] - 35) <= 1.0

    def test_the_reel_never_leaves_the_plan(self):
        plan = _plan(sample_clip=True, sample_seconds=35, sample_shots=12)
        known = {str(s.get("id")) for s in json.loads((EP_DIR / "active-animatic-plan.json").read_text())["shots"]}
        assert {row["shot_id"] for row in plan["shots"]} <= known

    def test_a_reel_shot_count_larger_than_the_plan_is_clamped(self):
        plan = _plan(sample_clip=True, sample_seconds=35, sample_shots=999)
        assert plan["shot_count"] <= 42


class TestTheDeliveryRate:
    def test_the_assembler_default_rate_is_the_bar_rate(self):
        assert asm.DEFAULT_FPS >= BARS["ch2"]["fps_min"]


class TestTheDeliveredReel:
    def _probe(self) -> dict:
        try:
            import imageio_ffmpeg
        except Exception:  # pragma: no cover
            pytest.skip("imageio_ffmpeg unavailable")
        ffmpeg = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
        err = subprocess.run([ffmpeg, "-i", str(REEL)], capture_output=True, text=True).stderr
        fps = re.search(r"(\d+(?:\.\d+)?) fps", err)
        dur = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
        return {
            "fps": float(fps.group(1)) if fps else None,
            "seconds": (int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3))) if dur else None,
        }

    def test_the_reel_is_tracked_and_inside_the_snapshot_budget(self):
        if not REEL.is_file():
            pytest.skip("no tracked CH2 reel in this checkout")
        assert REEL.stat().st_size <= MAX_FILE_BYTES, f"{REEL.stat().st_size / 1e6:.2f} MB"

    def test_the_reel_is_rendered_at_the_bar_rate(self):
        if not REEL.is_file():
            pytest.skip("no tracked CH2 reel in this checkout")
        facts = self._probe()
        assert facts["fps"] is not None and facts["fps"] >= BARS["ch2"]["fps_min"], facts

    def test_the_reel_is_a_review_sample_not_an_episode(self):
        """The ch2 bar's 300-420 s window is for the full episode artifact.

        This file is a 35 s review reel: it must stay a reel (20-60 s) and must
        never be mistaken for the episode the bar scores.
        """
        if not REEL.is_file():
            pytest.skip("no tracked CH2 reel in this checkout")
        seconds = self._probe()["seconds"]
        assert seconds is not None and 20 <= seconds <= 60, seconds
        low, high = BARS["ch2"]["duration_seconds"]
        assert not (low <= seconds <= high), "a 35s reel must not satisfy the episode length window"
