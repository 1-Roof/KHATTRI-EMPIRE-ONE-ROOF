"""CH2 must have exactly one delivery rate, and it must be the bar's.

Three numbers disagreed on 2026-12-25: the animatic plan recorded 30 fps, the
assembler rendered 24 (`ch2_video_assembler.DEFAULT_FPS`) and the 2D rig engine
defaulted to 24 of its own. The craft bar asks every channel for 60, so the lane
could never be at the bar no matter how good the drawing was -- and a test even
pinned the old number (`assertEqual(rig.DEFAULT_FPS, 24)`), which is how a wrong
default becomes an expectation.

These tests render a real rigged segment and probe the file, so the rate is
measured on an artifact rather than trusted from a constant.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("imageio_ffmpeg")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import ch2_2d_rig_engine as rig  # noqa: E402
from scripts import ch2_video_assembler as assembler  # noqa: E402

EP = ROOT / "toonbaazi" / "production" / "episodes" / "tb-s01e01"


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or __import__("imageio_ffmpeg").get_ffmpeg_exe()


def _line_wav(tmp_path: Path) -> Path:
    """Any real recording from the episode, so the render has audio to time to."""
    mp3 = sorted((EP / "voice-references").glob("*.mp3"))[0]
    wav = tmp_path / "line.wav"
    subprocess.run([_ffmpeg(), "-y", "-i", str(mp3), "-t", "2",
                    "-ar", "48000", "-ac", "2", str(wav)], check=True, capture_output=True)
    return wav


def _unit() -> dict:
    return {
        "image": str((EP / "generated-concepts" / "EP01_S01_A_KEYFRAME.png").relative_to(ROOT)),
        "duration_seconds": 1.2,
        "scene": "S01",
        "speaker": "ROCKY",
        "dialogue": "line one",
        "cue_id": "S01-001",
        "shot_id": "S01-A",
        "cut_role": "",
    }


def _probe_fps(path: Path) -> float:
    text = subprocess.run([_ffmpeg(), "-i", str(path)], capture_output=True, text=True).stderr
    match = re.search(r"(\d+(?:\.\d+)?) fps", text)
    assert match is not None, text[-400:]
    return float(match.group(1))


class TestOneDeliveryNumber:
    def test_the_assembler_and_the_rig_agree_and_clear_the_bar(self):
        assert assembler.DEFAULT_FPS >= 60, assembler.DEFAULT_FPS
        assert rig.DEFAULT_FPS == assembler.DEFAULT_FPS, (rig.DEFAULT_FPS, assembler.DEFAULT_FPS)

    def test_a_default_rig_segment_is_sixty_frames_per_second(self, tmp_path):
        out = tmp_path / "default.mp4"
        ok, detail = rig.render_rigged_segment(
            _ffmpeg(), EP, _unit(), _line_wav(tmp_path), [], None, out,
            unit_idx=0, width=640, height=360,
        )
        assert ok, detail
        assert _probe_fps(out) == pytest.approx(float(assembler.DEFAULT_FPS), abs=0.05)

    def test_an_explicit_low_rate_is_still_honoured(self, tmp_path):
        out = tmp_path / "twentyfour.mp4"
        ok, detail = rig.render_rigged_segment(
            _ffmpeg(), EP, _unit(), _line_wav(tmp_path), [], None, out,
            unit_idx=0, width=640, height=360, fps=24,
        )
        assert ok, detail
        assert _probe_fps(out) == pytest.approx(24.0, abs=0.05)

    def test_the_bar_asks_for_what_we_now_render(self):
        import json

        bar = json.loads((ROOT / "config" / "channel-craft-bars.json").read_text(encoding="utf-8"))
        assert bar["bars"]["ch2"]["fps_min"] == assembler.DEFAULT_FPS
