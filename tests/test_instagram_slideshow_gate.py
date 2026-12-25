"""Instagram must move. These tests pin the owner's *actual* rejection.

Audit `docs/EMPIRE-AUDIT-STATUS.md` line 63 recorded the IG Reel as a FAIL:
"slideshow jaisa, hilna-dulna kam". The painted engine draws eight beautiful
poses, but measured on a real encode the held poses only produced median 1.98 /
p10 0.89 interframe motion -- under the slideshow floor, because rain, sway and
steam are all low-contrast.

So the rule is now measurable, not a matter of taste:

  * a held card (the thing the owner rejected) must FAIL the gate;
  * the ambient light layer must keep a still pose moving above the floor;
  * the shipped render path itself must clear the gate end to end.

Everything here encodes real frames through real ffmpeg -- a mocked encoder
would happily pass a frozen video.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("imageio_ffmpeg")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import ig_framebyframe_engine as engine  # noqa: E402
from scripts import instagram_slideshow_gate as gate  # noqa: E402

SCENES = ROOT / "instagram" / "production" / "keyframes" / "ig-healing-paperboat-01"


class TestGateIsNotAVacuum:
    def test_a_held_card_is_refused(self, tmp_path):
        """The exact artefact the owner called a slideshow must FAIL."""
        control = gate.render_held_card_control(tmp_path / "held_card.mp4")
        report = gate.measure(control)
        assert report["verdict"] == "FAIL", report
        assert report["frozen_window_ratio"] > gate.MAX_FROZEN_RATIO
        assert any(f.startswith("slideshow_frozen_windows") for f in report["failures"])

    def test_control_mode_refuses_to_pass_a_slideshow(self, tmp_path):
        """`--control` proves the gate itself, so a threshold edit cannot lie."""
        assert gate.main(["--control", "--json", str(tmp_path / "control.json")]) == 0
        import json

        report = json.loads((tmp_path / "control.json").read_text())
        assert report["held_card_control"]["verdict"] == "FAIL"

    def test_missing_video_is_unmeasurable_not_passed(self, tmp_path):
        report = gate.measure(tmp_path / "nope.mp4")
        assert report["ok"] is False
        assert report["verdict"] == "UNMEASURABLE"


class TestAmbientLightKeepsThePlateAlive:
    def test_still_pose_gains_real_interframe_motion(self):
        """A flat plate is exactly what a slideshow looks like; light must move it."""
        still = np.full((284, 160, 3), 180.0, dtype=np.float32)
        a = engine._ambient_light(still, 0)
        b = engine._ambient_light(still, 12)
        assert np.abs(a - b).mean() > gate.MIN_P10_MOTION, np.abs(a - b).mean()
        # slow breath: neighbouring frames must not flicker (that reads as a bug)
        near = engine._ambient_light(still, 1)
        assert np.abs(a - near).mean() < np.abs(a - b).mean()

    def test_ambient_light_never_tears_the_frame(self):
        still = np.random.default_rng(3).uniform(0, 255, (284, 160, 3)).astype(np.float32)
        out = engine._ambient_light(still, 25)
        assert out.shape == still.shape
        assert np.isfinite(out).all()
        # exposure breath stays within a couple of percent; the only additive
        # term is one dust mote, so highlights cannot blow out
        assert out.max() < 255 * 1.03 + engine.AMBIENT_MOTES_GAIN

    def test_ambient_light_is_deterministic(self):
        """Two renders of the same scene must look identical frame for frame."""
        still = np.full((284, 160, 3), 120.0, dtype=np.float32)
        assert np.array_equal(engine._ambient_light(still, 7), engine._ambient_light(still, 7))


class TestShippedRenderClearsTheGate:
    def test_one_held_pose_renders_above_the_slideshow_floor(self, tmp_path):
        """End to end: real painted pose, real ffmpeg, real measurement."""
        frame = SCENES / "a1.jpg"
        if not frame.is_file():
            pytest.skip("painted pose not in checkout")
        out = tmp_path / "pose.mp4"
        engine.render([frame], [1.6], False, out, [{"steam": [0.55, 0.58], "rain": 1.4}])
        report = gate.measure(out)
        assert report["verdict"] == "PASS", report
        assert report["frozen_window_ratio"] <= gate.MAX_FROZEN_RATIO, report
