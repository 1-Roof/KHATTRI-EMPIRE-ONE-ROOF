"""A default frame rate that nobody chose must not become the delivery rate.

`ch3_asset_render_engine.DEFAULT_FPS` was 12, taken from the viseme cue
resolution (~12.5 fps). Because it is a *default*, any caller that omitted `fps`
silently shipped a 12 fps video -- and one does:
`instagram_asset_render_engine.produce_first_post` calls `render_shots_video`
with `seconds_per_shot` only. The craft bar asks every channel for 60, so the
default is 60 now and a caller that wants less has to say so out loud.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("imageio_ffmpeg")
import imageio_ffmpeg  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import ch3_asset_render_engine as engine  # noqa: E402


def _draft(shots: int = 2) -> dict:
    return {
        "slot_id": "CH3-FPS-TEST",
        "shots": [{"shot_id": str(i + 1), "beat": f"beat {i + 1}",
                   "caption": f"caption number {i}"} for i in range(shots)],
    }


class TestDefaultFrameRate:
    def test_default_is_delivery_rate_not_cue_resolution(self):
        assert engine.DEFAULT_FPS >= 60, engine.DEFAULT_FPS

    def test_a_default_render_is_sixty_frames_per_second(self, tmp_path):
        out = tmp_path / "default.mp4"
        result = engine.render_shots_video(
            _draft(1), out, width=160, height=284, seconds_per_shot=0.6
        )
        assert result["ok"], result
        assert result["fps"] == engine.DEFAULT_FPS
        text = subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(out)],
            capture_output=True, text=True,
        ).stderr
        match = re.search(r"(\d+(?:\.\d+)?) fps", text)
        assert match is not None, text[-400:]
        assert float(match.group(1)) == pytest.approx(float(engine.DEFAULT_FPS), abs=0.05)

    def test_an_explicit_low_rate_is_still_honoured_for_tests(self, tmp_path):
        """Tests and previews may ask for less; the default must not decide it."""
        out = tmp_path / "twelve.mp4"
        result = engine.render_shots_video(
            _draft(1), out, width=160, height=284, seconds_per_shot=0.6, fps=12
        )
        assert result["ok"], result
        assert result["fps"] == 12
