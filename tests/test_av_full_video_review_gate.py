import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import av_full_video_review_gate as gate  # noqa: E402

GOOD = dict(decoded=True, seconds=20.0, size=[1080, 1920], fps=30.0, has_audio=True,
            lufs=-14.1, true_peak_db=-1.5, silent=[], frozen=[], black=[])


def review(sha="abc", **changes):
    views = {v: {"verdict": "pass", "finding": "Watched the full video, nothing wrong here."}
             for v in gate.VIEWS}
    views.update(changes)
    return {"video_sha256": sha, "views": views}


class RuleTests(unittest.TestCase):
    def test_clean_measurement_has_no_failures(self):
        self.assertEqual(gate.machine_failures(GOOD, "instagram"), [])

    def test_each_fault_is_caught(self):
        for change, word in ((dict(seconds=2.0), "length"), (dict(size=[540, 960]), "size"),
                             (dict(fps=12.0), "fps"), (dict(has_audio=False), "no_audio"),
                             (dict(lufs=-30.0), "loudness"), (dict(true_peak_db=0.0), "true_peak"),
                             (dict(silent=[[1, 9]]), "silent"), (dict(frozen=[[1, 9]]), "frozen"),
                             (dict(black=[[1, 9]]), "black"), (dict(decoded=False), "decode")):
            found = gate.machine_failures({**GOOD, **change}, "instagram")
            self.assertEqual(len(found), 1, change)
            self.assertIn(word, found[0])

    def test_episode_window_is_five_thirty(self):
        long = {**GOOD, "size": [1920, 1080], "seconds": 448.7}
        self.assertIn("length", gate.machine_failures(long, "ch2")[0])
        self.assertEqual(gate.machine_failures({**long, "seconds": 332.4}, "ch2"), [])

    def test_viewing_record_is_required_and_bound_to_the_file(self):
        self.assertEqual(gate.review_failures(None, "abc"), ["viewing_review_missing"])
        self.assertEqual(gate.review_failures(review(), "abc"), [])
        self.assertIn("review_is_for_another_video", gate.review_failures(review("old"), "abc"))
        self.assertIn("view_sound_has_no_finding",
                      gate.review_failures(review(sound={"verdict": "pass", "finding": "ok"}), "abc"))
        self.assertIn("view_story_not_passed", gate.review_failures(
            review(story={"verdict": "fail", "finding": "The story stops halfway through."}), "abc"))


class RealFileTests(unittest.TestCase):
    def test_silent_still_video_fails_and_never_passes_by_machine_alone(self):
        try:
            ff = gate._ffmpeg()
        except ImportError:
            self.skipTest("ffmpeg not installed")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "x.mp4"
            subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
                            "color=red:s=1080x1920:r=30:d=8", "-f", "lavfi", "-i",
                            "anullsrc=r=48000:cl=mono", "-shortest", str(out)], check=True)
            report = gate.evaluate(out, "instagram", None)
        self.assertEqual(report["verdict"], "FAIL_MACHINE")
        joined = " ".join(report["machine_failures"])
        self.assertIn("silent", joined)
        self.assertIn("frozen", joined)
        self.assertFalse(report["publish_authorized"])


if __name__ == "__main__":
    unittest.main()
