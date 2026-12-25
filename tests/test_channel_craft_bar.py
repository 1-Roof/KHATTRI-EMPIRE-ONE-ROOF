"""Every channel must reach its own craft bar -- measured, not assumed.

The owner's line: the reference's quality level on every channel, each channel in
its own style, original, nothing copied. A bar that lives only in prose cannot be
met or missed, so `config/channel-craft-bars.json` states it in numbers and
`scripts/channel_craft_bar.py` measures the file each channel ships.

These tests pin three things: the bar exists for all five channels and stays
per-channel (not one bar copied five times), the measurement really fails a file
that misses the numbers, and the gate exit code follows the verdict.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("imageio_ffmpeg")
import imageio_ffmpeg  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import channel_craft_bar as bar  # noqa: E402

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
CHANNELS = {"ch1", "ch2", "ch3", "instagram", "facebook"}


def _clip(path: Path, *, fps: int = 60, seconds: float = 1.2,
          size: str = "160x284", audio: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
           "-i", f"testsrc=size={size}:rate={fps}:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                "-c:a", "aac", "-b:a", "96k"]
    cmd += ["-c:v", "libx264", "-crf", "26", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)
    return path


def _config(tmp_path: Path, artifact: Path, **overrides) -> Path:
    bars = {
        lane: {"artifact": None, "fps_min": 60, "duration_seconds": [0.5, 5]}
        for lane in CHANNELS
    }
    bars["instagram"] = {
        "artifact": str(artifact), "fps_min": 60, "duration_seconds": [0.5, 5],
        "style": "test style", **overrides,
    }
    path = tmp_path / "bars.json"
    path.write_text(json.dumps({"schema": "CHANNEL_CRAFT_BARS_V1", "bars": bars}))
    return path


class TestTheBarExists:
    def test_all_five_channels_have_a_bar(self):
        config = json.loads(bar.CONFIG.read_text(encoding="utf-8"))
        assert set(config["bars"]) == CHANNELS

    def test_each_channel_has_its_own_numbers(self):
        bars = json.loads(bar.CONFIG.read_text(encoding="utf-8"))["bars"]
        # Short-form and long-form cannot share a length rule.
        assert bars["instagram"]["duration_seconds"] != bars["ch2"]["duration_seconds"]
        for lane, spec in bars.items():
            assert spec["fps_min"] >= 24, lane
            assert spec["duration_seconds"][0] < spec["duration_seconds"][1], lane
            assert spec.get("style"), lane

    def test_the_bar_carries_the_do_not_copy_rule(self):
        config = json.loads(bar.CONFIG.read_text(encoding="utf-8"))
        assert "copy" in config["do_not_copy"].lower()
        assert config["authorizes_publish"] is False


class TestMeasurement:
    def test_a_file_that_meets_the_bar_passes(self, tmp_path):
        clip = _clip(tmp_path / "sixty.mp4", fps=60)
        report = bar.evaluate(_config(tmp_path, clip), tmp_path)
        row = next(r for r in report["channels"] if r["lane"] == "instagram")
        assert row["verdict"] == "PASS", row["failures"]
        assert row["facts"]["fps"] == pytest.approx(60.0)
        assert row["criteria"]["fps"]["ok"] is True

    def test_a_thirty_fps_file_is_named_and_fails(self, tmp_path):
        clip = _clip(tmp_path / "thirty.mp4", fps=30)
        report = bar.evaluate(_config(tmp_path, clip), tmp_path)
        row = next(r for r in report["channels"] if r["lane"] == "instagram")
        assert row["verdict"] == "BELOW_BAR"
        assert any(f.startswith("fps:") for f in row["failures"]), row["failures"]

    def test_missing_audio_is_a_failure_when_the_bar_asks_for_sound(self, tmp_path):
        clip = _clip(tmp_path / "silent.mp4", fps=60, audio=False)
        report = bar.evaluate(_config(tmp_path, clip, audio_required=True), tmp_path)
        row = next(r for r in report["channels"] if r["lane"] == "instagram")
        assert any(f.startswith("audio_track:") for f in row["failures"]), row["failures"]

    def test_a_long_clip_outside_the_length_band_fails(self, tmp_path):
        clip = _clip(tmp_path / "long.mp4", fps=60, seconds=1.2)
        config = _config(tmp_path, clip, duration_seconds=[5, 9])
        report = bar.evaluate(config, tmp_path)
        row = next(r for r in report["channels"] if r["lane"] == "instagram")
        assert any(f.startswith("duration:") for f in row["failures"]), row["failures"]

    def test_a_channel_without_a_tracked_artifact_is_not_scored(self, tmp_path):
        clip = _clip(tmp_path / "sixty.mp4", fps=60)
        report = bar.evaluate(_config(tmp_path, clip), tmp_path)
        ch1 = next(r for r in report["channels"] if r["lane"] == "ch1")
        assert ch1["verdict"] == "NO_ARTIFACT"
        assert ch1["lane"] in report["unmeasurable"]


class TestGate:
    def test_gate_exits_non_zero_below_the_bar(self, tmp_path, capsys):
        clip = _clip(tmp_path / "thirty.mp4", fps=30)
        config = _config(tmp_path, clip)
        assert bar.main(["--config", str(config), "--lane", "instagram", "--gate"]) == 1
        assert bar.main(["--config", str(config), "--lane", "instagram"]) == 0

    def test_report_is_honest_about_publishing(self, tmp_path):
        clip = _clip(tmp_path / "sixty.mp4", fps=60)
        report = bar.evaluate(_config(tmp_path, clip), tmp_path)
        assert report["authorizes_publish"] is False
        assert set(report["channels"][0]) >= {"lane", "verdict", "criteria", "failures"}
