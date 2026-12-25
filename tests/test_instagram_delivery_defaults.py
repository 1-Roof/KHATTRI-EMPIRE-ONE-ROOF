"""The Instagram daily reel must ship at the bar without anyone remembering to ask.

Two defaults decided the lane's quality and neither was ever chosen on purpose:

* `DEFAULT_FPS = 24` -- the Cinema Reel that `instagram-daily-produce.yml` renders
  every three hours defaulted to twenty-four frames per second, so the lane could
  never reach the sixty the craft bar (`config/channel-craft-bars.json`) asks for.
* the music-only master was the raw procedural pad at -34.4 LUFS -- twenty
  decibels below the -14 the voiceover branch already mastered to, and outside the
  bar's -16..-12 band, so a phone speaker played the reel as silence.

Both are fixed at the source. These tests render real files and measure them, so a
future edit that quietly reintroduces either gets caught here instead of on the
owner's phone.
"""
from __future__ import annotations

import json
import math
import re
import struct
import subprocess
import sys
import wave
from pathlib import Path

import pytest

pytest.importorskip("imageio_ffmpeg")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import channel_craft_bar as bar  # noqa: E402
from scripts import instagram_asset_render_engine as engine  # noqa: E402


def _draft() -> dict:
    """A two-shot, music-only draft: renders with no network and no TTS."""
    base = json.loads((ROOT / "instagram" / "production" / "drafts" / "IG-DRAFT-001.json")
                      .read_text(encoding="utf-8"))
    draft = dict(base)
    draft["voiceover_mode"] = "music_only"
    draft["render_pacing"] = "standard"
    draft["title_card_only"] = False
    draft["shots"] = base["shots"][:2]
    return draft


def _probe_fps(path: Path) -> float:
    ffmpeg = engine._ffmpeg_exe()
    text = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True).stderr
    match = re.search(r"(\d+(?:\.\d+)?) fps", text)
    assert match is not None, text[-400:]
    return float(match.group(1))


def _quiet_wav(path: Path, *, seconds: float = 3.0, rate: int = 48000, gain: float = 0.02) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for i in range(int(seconds * rate)):
            value = int(32767 * gain * math.sin(2 * math.pi * 220.0 * i / rate))
            frames += struct.pack("<hh", value, value)
        handle.writeframes(bytes(frames))
    return path


class TestDeliveryRate:
    def test_default_is_the_bar_rate(self):
        assert engine.DEFAULT_FPS >= 60, engine.DEFAULT_FPS

    def test_a_default_render_is_sixty_frames_per_second(self, tmp_path):
        result = engine.render_cinema_reel(
            _draft(), tmp_path / "default.mp4", root=ROOT,
            width=480, height=854, enable_tts=False, seconds_per_shot=1.2,
        )
        assert result.get("ok"), result
        assert result["fps"] == engine.DEFAULT_FPS
        assert _probe_fps(tmp_path / "default.mp4") == pytest.approx(float(engine.DEFAULT_FPS), abs=0.05)

    def test_an_explicit_rate_is_still_honoured(self, tmp_path):
        result = engine.render_cinema_reel(
            _draft(), tmp_path / "twentyfour.mp4", root=ROOT,
            width=480, height=854, enable_tts=False, seconds_per_shot=1.2, fps=24,
        )
        assert result.get("ok"), result
        assert _probe_fps(tmp_path / "twentyfour.mp4") == pytest.approx(24.0, abs=0.05)


class TestMasterLoudness:
    def test_a_music_only_master_lands_on_the_target(self, tmp_path):
        quiet = _quiet_wav(tmp_path / "quiet.wav")
        before = bar.loudness(quiet, bar._ffmpeg()).get("integrated_lufs")
        assert before is not None and before < -25, before
        out = engine._normalize_master_wav(engine._ffmpeg_exe(), quiet, tmp_path / "master.wav")
        assert out is not None
        after = bar.loudness(out, bar._ffmpeg()).get("integrated_lufs")
        assert after == pytest.approx(-14.0, abs=1.0), after
        band = json.loads((ROOT / "config" / "channel-craft-bars.json").read_text())["bars"]["instagram"]["integrated_lufs_target"]
        assert band[0] <= after <= band[1], (after, band)

    def test_a_rendered_music_only_reel_is_audible(self, tmp_path):
        result = engine.render_cinema_reel(
            _draft(), tmp_path / "audible.mp4", root=ROOT,
            width=480, height=854, enable_tts=False, seconds_per_shot=1.2,
        )
        assert result.get("ok"), result
        lufs = bar.loudness(tmp_path / "audible.mp4", bar._ffmpeg()).get("integrated_lufs")
        assert lufs is not None
        assert -16.0 <= lufs <= -12.0, lufs

    def test_the_draft_still_authorizes_no_publish(self):
        result = engine.render_cinema_reel(
            _draft(), Path("/dev/null"), root=ROOT,
            width=480, height=854, enable_tts=False, seconds_per_shot=1.2, fps=24,
        )
        # /dev/null cannot be a video; whatever the verdict, it never claims a
        # publish right on the owner's behalf.
        assert result.get("authorizes_publish") is not True
