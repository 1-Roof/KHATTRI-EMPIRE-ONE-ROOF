"""The Instagram reel must move and must fit the repo it lives in.

Owner complaint that started this: the IG Reel looked like a slideshow ("hilna-dulna
kam"). Measured on 2026-12-25 before the fix, the tracked artifact was a 30 fps
19.5 s file: median_motion 1.697, p10 0.66, frozen windows 0.321 — 4/7 on the channel
craft bar. It was also stale: the painted frame-by-frame engine had been at 60 fps for
some time, but the committed artifact had never been re-rendered, so the bar kept
scoring the old picture.

These guards pin the parts that were wrong:
  * the painted engine renders at the bar rate (60) and not at some remembered default;
  * the encoder quality keeps a finished daily reel inside the repo's snapshot budget;
  * a line with no free voice is recorded as ``caption_only`` — never as speech — and
    only when the caller explicitly allows it.
"""
from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BARS = json.loads((ROOT / "config" / "channel-craft-bars.json").read_text(encoding="utf-8"))["bars"]
ARTIFACT = ROOT / "instagram" / "production" / "rendered" / "IG-DAILY-LATEST.mp4"
MAX_FILE_BYTES = 10_000_000  # scripts/snapshot_budget_gate.py MAX_FILE_BYTES


def _engine():
    return importlib.import_module("scripts.ig_framebyframe_engine")


def _probe(video: Path) -> dict:
    """Container facts with the bundled ffmpeg (no system ffprobe needed)."""
    try:
        import imageio_ffmpeg
    except Exception:  # pragma: no cover - environment without the render stack
        pytest.skip("imageio_ffmpeg unavailable")
    ffmpeg = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
    out = subprocess.run([ffmpeg, "-i", str(video)], capture_output=True, text=True).stderr
    import re

    fps = re.search(r"(\d+(?:\.\d+)?) fps", out)
    size = re.search(r"Video:.*?(\d{3,4})x(\d{3,4})", out)
    return {
        "fps": float(fps.group(1)) if fps else None,
        "width": int(size.group(1)) if size else None,
        "height": int(size.group(2)) if size else None,
    }


class TestThePaintedEngineRate:
    def test_the_engine_frame_rate_meets_the_bar(self):
        assert _engine().FPS >= BARS["instagram"]["fps_min"]
        assert _engine().FPS == 60


class TestTheEncoderStaysInsideTheRepoBudget:
    def test_crf_is_in_the_measured_band(self):
        # 18 -> 22.05 MB, 23 -> 12.45 MB, 26 -> 8.64 MB for the same 19.5 s reel.
        assert 26 <= _engine().CRF <= 30

    def test_the_tracked_reel_fits_one_snapshot_file(self):
        if not ARTIFACT.is_file():
            pytest.skip("no tracked IG reel in this checkout")
        assert ARTIFACT.stat().st_size <= MAX_FILE_BYTES, (
            f"{ARTIFACT.name} is {ARTIFACT.stat().st_size / 1e6:.2f} MB, over the "
            f"{MAX_FILE_BYTES / 1e6:.0f} MB snapshot budget"
        )

    def test_the_tracked_reel_is_rendered_at_the_bar_rate(self):
        if not ARTIFACT.is_file():
            pytest.skip("no tracked IG reel in this checkout")
        facts = _probe(ARTIFACT)
        assert facts["fps"] is not None and facts["fps"] >= BARS["instagram"]["fps_min"], facts


class TestSilentDialogueIsNeverCalledSpeech:
    @staticmethod
    def _scene():
        return [{"voice": {"line": "test line", "speaker": "man"}}]

    def test_caption_only_marks_the_line_and_records_no_clip(self, monkeypatch, tmp_path):
        engine = _engine()

        def no_voice(*_a, **_k):
            raise RuntimeError("dialogue voice unavailable: man")

        monkeypatch.setattr(engine, "_speak", no_voice)
        clips, providers = engine._dialogue(self._scene(), [tmp_path], tmp_path,
                                           allow_caption_only=True)
        assert clips == {}
        assert providers == ["caption_only"]

    def test_without_the_flag_a_speaking_scene_still_fails_closed(self, monkeypatch, tmp_path):
        engine = _engine()

        def no_voice(*_a, **_k):
            raise RuntimeError("dialogue voice unavailable: man")

        monkeypatch.setattr(engine, "_speak", no_voice)
        with pytest.raises(RuntimeError):
            engine._dialogue(self._scene(), [tmp_path], tmp_path)

    def test_render_exposes_the_caption_only_and_reuse_switches(self):
        import inspect

        params = inspect.signature(_engine().render).parameters
        assert params["allow_caption_only"].default is False
        assert params["reused_audio"].default is None
        assert params["crf"].default == _engine().CRF


class TestRequirementFloorsAreInstallable:
    """A floor above the newest release on PyPI can never resolve.

    Found 2026-12-25: requirements-render.txt asked for scipy>=1.18.1 and
    numpy>=2.5.5 while PyPI tops out at 1.17.1 and 2.4.6, so the render stack
    could not be installed at all — the IG painted reel died on a missing
    scipy.signal first.
    """

    @pytest.mark.parametrize("package", ["scipy", "numpy"])
    def test_the_floor_is_satisfied_by_the_installed_stack(self, package):
        module = pytest.importorskip(package)
        import re

        floors = []
        for name in ("requirements-render.txt", "requirements-test.txt", "requirements-render-core.txt"):
            text = (ROOT / name).read_text(encoding="utf-8")
            floors += [tuple(int(p) for p in m.split("."))
                       for m in re.findall(rf"^{package}>=([\d.]+)", text, flags=re.M)]
        assert floors, f"no {package} floor declared"
        installed = tuple(int(p) for p in re.match(r"([\d.]+)", module.__version__).group(1).split("."))
        for floor in floors:
            assert installed >= floor, f"installed {package} {module.__version__} < declared floor {floor}"
