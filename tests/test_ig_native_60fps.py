"""Instagram must be *really* 60 fps, not a 30 fps file wearing a 60 label.

The channel table has listed "asli 60 fps: Missing" for every channel, and the
owner's rule is explicit: interpolated or duplicated frames do not count as 60.
So the painted engine now renders sixty distinct frames per second (FPS = 60),
every motion driven by seconds -- the speed the owner sees is unchanged, only the
smoothness doubles.

These tests encode real frames through real ffmpeg and then prove the file has
sixty *different* frames per second, plus a control: a frame-doubled 60 fps file
(what interpolation would look like) must fail the same measurement.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("imageio_ffmpeg")
import imageio_ffmpeg  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import ig_framebyframe_engine as engine  # noqa: E402

SCENES = ROOT / "instagram" / "production" / "keyframes" / "ig-healing-paperboat-01"


def _ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


# A real 60 fps frame moves this much against its neighbour; a duplicated
# frame differs only by encoder noise (measured: 0.10 against 0.61).
UNIQUE_DELTA = 0.25


def _probe(path: Path) -> tuple[float, float]:
    text = subprocess.run([_ffmpeg(), "-i", str(path)], capture_output=True, text=True).stderr
    match = re.search(r"(\d+(?:\.\d+)?) fps", text)
    fps = float(match.group(1)) if match else 0.0
    clock = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", text)
    seconds = (int(clock.group(1)) * 3600 + int(clock.group(2)) * 60 + float(clock.group(3))
               if clock else 0.0)
    return fps, round(seconds, 2)


def _frames_per_second(path: Path, seconds: float = 2.0, start: float = 1.0) -> dict:
    """Decode a window and count how many adjacent pairs actually differ."""
    raw = subprocess.run(
        [_ffmpeg(), "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", str(path),
         "-vf", "scale=160:284", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True,
    ).stdout
    size = 160 * 284
    frames = [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]
    diffs = [sum(abs(a - b) for a, b in zip(frames[i], frames[i + 1])) / size
             for i in range(len(frames) - 1)]
    if not diffs:
        return {"frames": len(frames), "per_second": 0.0, "unique_ratio": 0.0,
                "median_diff": 0.0}
    return {
        "frames": len(frames),
        "per_second": round(len(frames) / seconds, 1),
        "unique_ratio": round(sum(1 for d in diffs if d >= UNIQUE_DELTA) / len(diffs), 3),
        "median_diff": round(sorted(diffs)[len(diffs) // 2], 3),
    }


def _render(tmp_path: Path, poses: int = 2, hold: float = 1.2) -> tuple[Path, float]:
    frames = [SCENES / f"a{i}.jpg" for i in range(1, poses + 1)]
    if not all(f.is_file() for f in frames):
        pytest.skip("painted poses not in checkout")
    out = tmp_path / "sixty.mp4"
    scenes = [{"steam": [0.55, 0.58], "rain": 1.2}] * poses
    engine.render(frames, [hold] * poses, False, out, scenes)
    return out, hold * poses


class TestNativeSixty:
    def test_engine_constant_is_sixty(self):
        assert engine.FPS == 60

    def test_real_render_probes_as_sixty(self, tmp_path):
        out, expected_seconds = _render(tmp_path)
        fps, seconds = _probe(out)
        assert fps == pytest.approx(60.0, abs=0.05), fps
        assert seconds == pytest.approx(expected_seconds, abs=0.35), (seconds, expected_seconds)

    def test_sixty_distinct_frames_per_second(self, tmp_path):
        out, _ = _render(tmp_path, poses=1, hold=1.6)
        measured = _frames_per_second(out, seconds=1.0, start=0.3)
        assert measured["per_second"] >= 58, measured
        assert measured["unique_ratio"] >= 0.98, measured
        assert measured["median_diff"] > 0.0, measured


class TestTheCheckIsNotVacuous:
    def test_a_frame_doubled_sixty_fails_the_same_measurement(self, tmp_path):
        """What interpolation/duplication looks like: half the pairs are identical."""
        out, _ = _render(tmp_path, poses=1, hold=1.6)
        doubled = tmp_path / "doubled.mp4"
        subprocess.run(
            [_ffmpeg(), "-y", "-v", "error", "-i", str(out), "-vf", "fps=60",
             "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
             "-pix_fmt", "yuv420p", str(doubled)],
            check=True, capture_output=True,
        )
        # A 60 fps source duplicated to 60 fps stays smooth; force the bad case by
        # dropping to 30 first and doubling back, exactly what 30->60 does.
        half = tmp_path / "half.mp4"
        subprocess.run(
            [_ffmpeg(), "-y", "-v", "error", "-i", str(doubled), "-vf", "fps=30",
             "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
             "-pix_fmt", "yuv420p", str(half)],
            check=True, capture_output=True,
        )
        redoubled = tmp_path / "redoubled.mp4"
        subprocess.run(
            [_ffmpeg(), "-y", "-v", "error", "-i", str(half), "-vf", "fps=60",
             "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
             "-pix_fmt", "yuv420p", str(redoubled)],
            check=True, capture_output=True,
        )
        measured = _frames_per_second(redoubled, seconds=1.0, start=0.3)
        assert measured["per_second"] >= 58, measured
        assert measured["unique_ratio"] < 0.75, measured
