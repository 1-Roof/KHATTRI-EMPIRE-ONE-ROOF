import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]


def _have_agent_deps() -> bool:
    return all(importlib.util.find_spec(name) is not None
               for name in ("numpy", "PIL", "imageio_ffmpeg"))


class DisplayPathTests(unittest.TestCase):
    @unittest.skipUnless(_have_agent_deps(), "av_review_agent deps not installed")
    def test_display_path_relative_inside_root_absolute_outside(self):
        from scripts import av_review_agent as agent

        inside = agent._display_path(ROOT / "some" / "sheet.jpg")
        self.assertEqual(inside, "some/sheet.jpg")
        outside = agent._display_path(Path("/tmp/elsewhere/sheet.jpg"))
        self.assertEqual(outside, "/tmp/elsewhere/sheet.jpg")


@unittest.skipUnless(_have_agent_deps(), "av_review_agent deps not installed")
class OutOfRootOutputTests(unittest.TestCase):
    """Regression: --out outside the repo must not crash evidence assembly.

    The agent relativized sheet/audio/evidence paths against ROOT without a
    guard, so any CI temp dir as --out died with ValueError after the sheets
    were already written (measured 2026-12-25 on the IG canonical render).
    """

    def test_agent_completes_with_output_outside_repo(self):
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            video = tmp / "tiny.mp4"
            gen = subprocess.run(
                [ffmpeg, "-y", "-v", "error",
                 "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=7",
                 "-f", "lavfi", "-i", "sine=frequency=440:duration=7",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                 "-shortest", str(video)],
                capture_output=True, timeout=180)
            self.assertEqual(gen.returncode, 0, gen.stderr.decode(errors="replace")[-400:])
            out = tmp / "sheets"
            run = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "av_review_agent.py"),
                 str(video), "--lane", "instagram", "--out", str(out)],
                capture_output=True, text=True, timeout=600, cwd=str(ROOT))
            combined = run.stdout + run.stderr
            self.assertNotIn("ValueError", combined)
            self.assertIn(run.returncode, (0, 1))
            evidence = json.loads((out / "evidence.json").read_text(encoding="utf-8"))
            self.assertTrue(evidence["visual_sheets"], "expected at least one visual sheet")
            for sheet in evidence["visual_sheets"]:
                self.assertTrue(Path(sheet["path"]).is_absolute(), sheet["path"])


if __name__ == "__main__":
    unittest.main()
