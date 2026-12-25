"""The first-post manifest must describe *this* file, not a file like it.

Before 2026-12-25 the manifest carried a caption and a duration and nothing
checkable: no hash, no frame rate, no size. So it could describe any cut of the
reel and still read as true -- and when the engine moved to native 60 fps, the
manifest would have kept claiming 19.5s at nothing in particular.

These tests write manifests for real, encoded files and then try to break the
binding: change the bytes, remove the file, drop the disclosure.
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

from scripts import instagram_first_post_manifest as manifest_mod  # noqa: E402

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def _encode(path: Path, seconds: float = 1.2, size: str = "160x284", fps: int = 30) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
         "-i", f"testsrc=size={size}:rate={fps}:duration={seconds}",
         "-c:v", "libx264", "-crf", "28", "-preset", "ultrafast",
         "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True,
    )
    return path


def _draft(tmp_path: Path) -> Path:
    draft = tmp_path / "draft.json"
    draft.write_text(json.dumps({
        "slot_id": "IG-TEST", "generated_by": "test_engine",
        "caption": "POV: a test reel\nMade with AI visuals.",
        "disclosed_as_ai": True, "identity_bound": True, "studio_brand": "MEMORY FLIX",
    }))
    return draft


class TestBinding:
    def test_manifest_written_from_a_real_file_carries_its_numbers(self, tmp_path):
        video = _encode(tmp_path / "reel.mp4")
        built = manifest_mod.build(video, _draft(tmp_path))
        assert built["video_sha256"] == manifest_mod.sha256_file(video)
        assert built["video_bytes"] == video.stat().st_size
        assert built["fps"] == pytest.approx(30.0)
        assert built["duration_seconds"] == pytest.approx(1.2, abs=0.15)
        assert built["frame_count_derived"] == round(built["duration_seconds"] * built["fps"])
        assert built["disclosed_as_ai"] is True

    def test_check_passes_on_a_freshly_written_manifest(self, tmp_path):
        video = _encode(tmp_path / "reel.mp4")
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps(manifest_mod.build(video, _draft(tmp_path))))
        report = manifest_mod.check(manifest_path, video)
        assert report["ok"] is True, report
        assert report["bound"] is True

    def test_different_bytes_fail_even_at_the_same_duration(self, tmp_path):
        first = _encode(tmp_path / "a.mp4")
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps(manifest_mod.build(first, _draft(tmp_path))))
        second = _encode(tmp_path / "b.mp4", size="176x284")  # same length, different file
        report = manifest_mod.check(manifest_path, second)
        assert report["ok"] is False
        assert report["bound"] is False
        assert any("video_sha256" in failure for failure in report["failures"])

    def test_missing_artifact_is_unmeasurable_not_passed(self, tmp_path):
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps({
            "schema": "INSTAGRAM_FIRST_POST_MANIFEST_V1",
            "video_path": str(tmp_path / "gone.mp4"),
            "video_sha256": "a" * 64, "fps": 30.0, "duration_seconds": 1.2,
            "caption": "x", "disclosed_as_ai": True,
        }))
        report = manifest_mod.check(manifest_path, tmp_path / "gone.mp4")
        assert report["ok"] is False
        assert any("unmeasurable" in failure for failure in report["failures"]), report

    def test_unreadable_manifest_is_refused(self, tmp_path):
        report = manifest_mod.check(tmp_path / "absent.json")
        assert report["ok"] is False
        assert any("unreadable" in failure for failure in report["failures"])

    def test_a_manifest_without_hash_or_fps_is_refused(self, tmp_path):
        video = _encode(tmp_path / "reel.mp4")
        manifest_path = tmp_path / "legacy.json"
        manifest_path.write_text(json.dumps({
            "schema": "INSTAGRAM_FIRST_POST_MANIFEST_V1",
            "video_path": str(video), "duration_seconds": 1.2,
            "caption": "old style", "disclosed_as_ai": True,
        }))
        report = manifest_mod.check(manifest_path)
        assert report["ok"] is False
        assert any("video_sha256" in failure for failure in report["failures"])
        assert any("fps" in failure for failure in report["failures"])

    def test_undisclosed_ai_is_refused(self, tmp_path):
        video = _encode(tmp_path / "reel.mp4")
        built = manifest_mod.build(video, _draft(tmp_path))
        built["disclosed_as_ai"] = False
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps(built))
        report = manifest_mod.check(manifest_path, video)
        assert report["ok"] is False
        assert any("disclosed_as_ai" in failure for failure in report["failures"])


class TestShippedManifest:
    def test_the_repository_manifest_is_bound_to_its_render(self):
        report = manifest_mod.check()
        assert report["ok"] is True, report["failures"]
        assert report["bound"] is True
        assert report["artifact"]["fps"] > 0

    def test_the_repository_manifest_discloses_ai(self):
        shipped = json.loads(manifest_mod.MANIFEST.read_text(encoding="utf-8"))
        assert shipped["disclosed_as_ai"] is True
        assert shipped.get("authorizes_publish") is False
        assert shipped.get("generator") == manifest_mod.GENERATOR
