"""Real-path tests for character_continuity_check (T3 lesson: behavioral, not words)."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


class TestContinuityCheck(unittest.TestCase):
    def _make_video(self, path: Path, color: str, seconds: float = 1.2):
        subprocess.run(
            [_ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi",
             "-i", f"color=c={color}:s=324x576:d={seconds}:r=24",
             "-pix_fmt", "yuv420p", str(path)],
            capture_output=True, timeout=120)

    def test_missing_media_unverified(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts/character_continuity_check.py"),
                            "/nonexistent/video.mp4"], capture_output=True, text=True, timeout=60)
        d = json.loads(r.stdout)
        self.assertEqual(d["verdict"], "UNVERIFIED")

    def test_stable_color_no_drift(self):
        p = ROOT / "tests" / "_tmp_stable.mp4"
        try:
            self._make_video(p, "0x224466")
            r = subprocess.run([sys.executable, str(ROOT / "scripts/character_continuity_check.py"),
                                str(p), "--samples", "6"], capture_output=True, text=True, timeout=300)
            d = json.loads(r.stdout)
            self.assertEqual(d["verdict"], "NO_COLOR_DRIFT_DETECTED")
            self.assertIn("limits", d)  # honest-limits field mandatory
        finally:
            p.unlink(missing_ok=True)
            (Path(str(p) + ".continuity.json")).unlink(missing_ok=True)

    def test_two_scene_shift_flags_drift(self):
        p = ROOT / "tests" / "_tmp_shift.mp4"
        try:
            # scene A: dark blue for 1s, scene B: bright yellow for 1s
            subprocess.run(
                [_ffmpeg(), "-y", "-loglevel", "error",
                 "-f", "lavfi", "-i", "color=c=0x102040:s=324x576:d=1:r=24",
                 "-f", "lavfi", "-i", "color=c=0xE0C020:s=324x576:d=1:r=24",
                 "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-pix_fmt", "yuv420p", str(p)],
                capture_output=True, timeout=120)
            r = subprocess.run([sys.executable, str(ROOT / "scripts/character_continuity_check.py"),
                                str(p), "--samples", "8"], capture_output=True, text=True, timeout=300)
            d = json.loads(r.stdout)
            self.assertEqual(d["verdict"], "COLOR_DRIFT_SUSPECTED")
            self.assertTrue(len(d["flagged_frame_indices"]) > 0)
        finally:
            p.unlink(missing_ok=True)
            (Path(str(p) + ".continuity.json")).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
