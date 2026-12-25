"""Tests for scripts/ch1_video_assembler.py.

Skips cleanly (unittest.SkipTest, not pytest.importorskip, so this stays
compatible with `python -m unittest discover`) when the render-only
dependencies from requirements-render.txt are not installed -- the core
control-plane test run never requires Pillow/imageio-ffmpeg.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    import PIL  # noqa: F401
    import imageio_ffmpeg  # noqa: F401
except ImportError:
    raise unittest.SkipTest(
        "Pillow/imageio-ffmpeg not installed -- see requirements-render.txt"
    )

from scripts import ch1_video_assembler as assembler


def _make_silent_audio(path: Path, seconds: float = 3.0) -> None:
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [exe, "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
         "-t", str(seconds), "-c:a", "libmp3lame", str(path)],
        check=True, capture_output=True,
    )


class WrapCaptionsTests(unittest.TestCase):
    def test_splits_into_expected_chunk_count(self):
        text = " ".join(f"word{i}" for i in range(27))
        chunks = assembler.wrap_captions(text, words_per_chunk=9)
        self.assertEqual(len(chunks), 3)

    def test_empty_text_returns_no_chunks(self):
        self.assertEqual(assembler.wrap_captions(""), [])

    def test_short_text_is_single_chunk(self):
        chunks = assembler.wrap_captions("just a few words")
        self.assertEqual(len(chunks), 1)


class ProbeDurationTests(unittest.TestCase):
    def test_probes_real_audio_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio_path = Path(tmp) / "a.mp3"
            _make_silent_audio(audio_path, seconds=4.0)
            duration = assembler.probe_duration_seconds(audio_path)
            self.assertAlmostEqual(duration, 4.0, delta=0.3)

    def test_missing_file_raises(self):
        with self.assertRaises(Exception):
            assembler.probe_duration_seconds(Path("/nonexistent/no.mp3"))


class RenderCaptionFrameTests(unittest.TestCase):
    def test_writes_image_at_requested_size(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "frame.png"
            assembler.render_caption_frame("Hello world caption text.", (640, 360), out_path)
            self.assertTrue(out_path.exists())
            with Image.open(out_path) as img:
                self.assertEqual(img.size, (640, 360))

    def test_long_text_wraps_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "frame.png"
            long_text = " ".join(["word"] * 40)
            assembler.render_caption_frame(long_text, (640, 360), out_path)
            self.assertTrue(out_path.exists())


class AssembleVideoTests(unittest.TestCase):
    def test_end_to_end_produces_playable_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            audio_path = tmp_path / "narration.mp3"
            _make_silent_audio(audio_path, seconds=5.0)
            out_path = tmp_path / "video.mp4"
            result = assembler.assemble_video(
                audio_path,
                "This is a short narration used only to validate the render pipeline end to end.",
                out_path,
                size=(640, 360),
            )
            self.assertTrue(result["ok"])
            self.assertTrue(out_path.exists())
            self.assertGreater(out_path.stat().st_size, 0)
            self.assertAlmostEqual(result["duration_seconds"], 5.0, delta=0.3)

    def test_missing_audio_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "video.mp4"
            with self.assertRaises(assembler.AssemblyError):
                assembler.assemble_video(Path("/nonexistent/a.mp3"), "some text", out_path)

    def test_empty_narration_text_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            audio_path = tmp_path / "narration.mp3"
            _make_silent_audio(audio_path, seconds=2.0)
            out_path = tmp_path / "video.mp4"
            with self.assertRaises(assembler.AssemblyError):
                assembler.assemble_video(audio_path, "   ", out_path)

    def test_short_orientation_produces_vertical_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            audio_path = tmp_path / "narration.mp3"
            _make_silent_audio(audio_path, seconds=3.0)
            out_path = tmp_path / "short.mp4"
            result = assembler.assemble_video(
                audio_path, "A short vertical caption test.", out_path,
                size=assembler.SHORT_SIZE,
            )
            self.assertEqual(result["size"], [1080, 1920])
            self.assertTrue(out_path.is_file() and out_path.stat().st_size > 0)


class SplitScenesTests(unittest.TestCase):
    """Scene count IS the luxury tier's picture rate.

    The fixed targets (5 vertical / 8 landscape) made the2.0-pictures-per-minute
    floor unreachable for any long over four minutes -- every long died at
    `same_picture_wall ~1.35/min` on 2026-12-13 (runs 49081798755,
    49083603926, 49085412071). The target must scale with the script, and the
    split must actually REACH it (the old uniform ceil() grouping undershot:
    20 sentences against a target of9 grouped by3 -> only7 scenes).
    """

    @staticmethod
    def _long_text(words: int) -> str:
        # ~14-word sentences, the shape real narration scripts have.
        sentence = "This sentence explains one small point about how people behave under pressure and why."
        n = max(1, words // len(sentence.split()))
        return " ".join([sentence] * n)

    def test_long_scene_count_clears_the_luxury_floor_at_slow_tts(self) -> None:
        for words in (450, 630, 900, 1200):
            text = self._long_text(words)
            scenes = assembler._split_scenes(text, is_vertical=False)
            # Worst realistic narration rate =110 wpm; the floor is2.0/min.
            duration_min = len(text.split()) / 110.0
            rate = len(scenes) / duration_min
            self.assertGreaterEqual(
                rate, 2.0,
                f"{len(text.split())} words -> {len(scenes)} scenes = {rate:.2f}/min "
                "below the2.0 luxury floor at110 wpm",
            )

    def test_long_target_scales_well_past_the_old_fixed_eight(self) -> None:
        text = self._long_text(900)
        scenes = assembler._split_scenes(text, is_vertical=False)
        self.assertGreater(len(scenes), 8, "a900-word long stuck at8 scenes is the exact bug")

    def test_split_reaches_the_target_instead_of_ceil_grouping_undershooting(self) -> None:
        #20 short sentences: target = max(8, ceil(80/45)) =8. The old uniform
        # grouping (ceil(20/8)=3 -> ceil(20/3)=7) delivered7; exact
        # distribution must deliver the target itself.
        text = " ".join(f"S{i} is short." for i in range(20))
        scenes = assembler._split_scenes(text, is_vertical=False)
        self.assertEqual(len(scenes), 8)
        self.assertTrue(all(s.strip() for s in scenes), "empty scene slice")

    def test_short_keeps_its_floor_and_scales_for_longer_shorts(self) -> None:
        # A short short stays at the old minimum; a longer one scales so the
        #4.0/min short floor stays reachable.
        tiny = assembler._split_scenes("One sentence for a tiny short.", is_vertical=True)
        self.assertEqual(len(tiny), 1)
        text = self._long_text(180)
        scenes = assembler._split_scenes(text, is_vertical=True)
        duration_min = len(text.split()) / 150.0
        self.assertGreaterEqual(len(scenes) / duration_min, 4.0)

    def test_empty_and_single_sentence_behaviour_is_unchanged(self) -> None:
        self.assertEqual(assembler._split_scenes("", is_vertical=False), [])
        self.assertEqual(assembler._split_scenes("Only one sentence here.", is_vertical=False),
                         ["Only one sentence here."])

    def test_few_long_sentences_split_at_clauses_to_reach_the_target(self) -> None:
        """A sentence-count cap must not silently floor the picture rate.

        Four120-word sentences give a480-word script a target of11 scenes;
        stopping at4 sentences would measure ~1.8 pictures/min against the
        2.0 floor (observed on a retry render). Clause boundaries are the
        only cut points that keep captions readable.
        """
        clause = "steady pressure builds, the room cools, no one speaks, the cost rises"
        long_sentence = (clause + ", ") * 15 + "and then it stops."
        text = " ".join([long_sentence] * 4)
        scenes = assembler._split_scenes(text, is_vertical=False)
        target = max(8, -(-len(text.split()) // 45))
        self.assertGreater(len(scenes), 4, "clause splitting never engaged")
        self.assertLessEqual(len(scenes), target, "split overshot the word-based target")
        self.assertTrue(all(s.strip() for s in scenes))

    def test_clause_split_does_not_engage_when_sentences_already_suffice(self) -> None:
        sentences = " ".join(f"Sentence number {i} is short and clear." for i in range(30))
        scenes = assembler._split_scenes(sentences, is_vertical=False)
        self.assertEqual(len(scenes), min(30, max(8, -(-len(sentences.split()) // 45))))
        # No mid-sentence cuts when the sentence count already meets target.
        self.assertTrue(all(s.rstrip().endswith(".") for s in scenes), scenes)


class ProceduralNoirSceneTests(unittest.TestCase):
    """Offline fallback frames must look like different pictures, not one plate.

    The old renderer moved a single spotlight: bytes hashed differently while
    an 8x8 luma comparison read min 1.5 (media-QC distinct-picture threshold
    is 26.0) and the exposure spread across seven scenes was 0.5 -- the viewer
    saw one picture and the evidence said seven. The archetype renderer must
    clear floors well above that on every metric, deterministically.
    """

    @staticmethod
    def _scenes(variation=4242, count=7):
        return [assembler._procedural_noir_scene((960, 540), i, variation=variation)
                for i in range(count)]

    @staticmethod
    def _qc8(img):
        # The media-QC distinct-picture shape: 8x8 greyscale, mean |delta|.
        return list(img.convert("L").resize((8, 8)).getdata())

    def _qc_dist(self, a, b):
        return sum(abs(x - y) for x, y in zip(self._qc8(a), self._qc8(b))) / 64

    @staticmethod
    def _block_means(img):
        grid = img.convert("L").resize((32, 16))
        data = list(grid.getdata())
        return [sum(data[(by * 4 + dy) * 32 + bx * 4 + dx]
                    for dy in range(4) for dx in range(4)) / 16
                for by in range(4) for bx in range(8)]

    def test_every_scene_is_a_different_picture(self):
        scenes = self._scenes()
        self.assertEqual(len({s.tobytes() for s in scenes}), 7)
        worst = min(self._qc_dist(a, b)
                    for i, a in enumerate(scenes) for b in scenes[i + 1:])
        # old renderer: 1.5; media-QC counts pictures at > 26.0 on real
        # footage -- fallbacks are refused by provenance before QC, so the
        # bar here is "clearly different to the eye and to a coarse grid".
        self.assertGreaterEqual(
            worst, 5.0, f"closest scene pair only {worst:.1f} on the QC metric")

    def test_scenes_spread_exposure_not_just_geometry(self):
        lumas = [sum(self._qc8(s)) / 64 for s in self._scenes()]
        # old renderer: 0.5 spread (every scene equally dark)
        self.assertGreaterEqual(max(lumas) - min(lumas), 15.0)

    def test_block_structure_differs_between_scenes(self):
        scenes = self._scenes()
        worst = min(
            sum((x - y) ** 2 for x, y in zip(self._block_means(a),
                                             self._block_means(b))) ** 0.5
            for i, a in enumerate(scenes) for b in scenes[i + 1:])
        # old renderer: 2.0 on the same coarse block grid
        self.assertGreaterEqual(worst, 4.5, f"block distance only {worst:.1f}")

    def test_render_is_deterministic(self):
        first = assembler._procedural_noir_scene((960, 540), 3, variation=4242)
        second = assembler._procedural_noir_scene((960, 540), 3, variation=4242)
        self.assertEqual(first.tobytes(), second.tobytes())

    def test_topics_get_different_geometry_for_the_same_scene(self):
        topic_a = assembler._procedural_noir_scene((960, 540), 1, variation=4242)
        topic_b = assembler._procedural_noir_scene((960, 540), 1, variation=999)
        self.assertNotEqual(topic_a.tobytes(), topic_b.tobytes())


class AnimatedSceneTests(unittest.TestCase):
    """CH1 pictures are computed and move by themselves. Nothing is downloaded, nothing is a still."""

    SIZE = (256, 144)

    def _body_track(self, name):
        scene = assembler.Scene(name, self.SIZE, 12.0, seed=3)
        return [np.array([list(p.hand.values()) + [p.head] for p in scene.act(t)[0]]) for t in (1.0, 4.0, 7.0)]

    def test_people_move_in_every_scene(self):
        for name in assembler.SCENES:
            with self.subTest(name):
                a, b, c = self._body_track(name)
                self.assertGreater(np.abs(a - b).max(), 0.03)
                self.assertGreater(np.abs(b - c).max(), 0.03)

    def test_camera_does_not_move_inside_a_shot(self):
        """A zoom or pan is not animation: only the people, lamps and air may change."""
        scene = assembler.Scene("ring", self.SIZE, 12.0, seed=3)
        eye, rays = scene.stage.eye.copy(), scene.stage.rays.copy()
        first, last = (np.asarray(scene.frame(t), float) for t in (1.0, 9.0))
        self.assertTrue(np.array_equal(eye, scene.stage.eye) and np.array_equal(rays, scene.stage.rays))
        self.assertGreater(np.abs(first - last).max(), 40)
        corner = np.abs(first - last)[:14, :20].mean()
        self.assertLess(corner, 3.0, "the empty corner of the room must stay where it is")

    def test_neighbouring_drawings_differ(self):
        for name in assembler.SCENES:
            with self.subTest(name):
                scene = assembler.Scene(name, self.SIZE, 12.0, seed=5, view="close")
                a, b = (np.asarray(scene.frame(t), float) for t in (4.0, 4.0 + assembler.SECONDS_PER_DRAWING))
                self.assertGreater(np.abs(a - b).max(), 4)

    def test_shadow_falls_away_from_the_lamp(self):
        """Lamp on the left of a pole: the floor to its right is dark, to its left it is lit."""
        pole = [(assembler.v(0, 0, 0), assembler.v(0, 1.8, 0), .15, .15, (0, 0, 0), True)]
        floor = np.array([[.8, 0, 0], [-.8, 0, 0]], dtype=np.float32)
        right, left = assembler._shadow(floor, assembler.v(-2, 3, 0), pole, .05)
        self.assertLess(right, .1)
        self.assertGreater(left, .9)

    def test_walking_feet_do_not_slide(self):
        """While a foot carries weight it stays on one spot of the ground."""
        planted = []
        for t in np.arange(0, 1.2, 1 / 24):
            p = assembler.walker(0, 0, 90, 1.1, float(t))
            planted.append([(p.foot[i][0], p.foot[i][1]) for i in (-1, 1)])
        track = np.array(planted)
        for i in range(2):
            down = track[:, i, 1] < .0701
            both = down[1:] & down[:-1]
            self.assertTrue(both.any())
            self.assertLess(np.abs(np.diff(track[:, i, 0]))[both].max(), .012)

    def test_no_scene_twice_in_a_row_and_words_pick_the_scene(self):
        texts = ["He pulls the strings and stays in control.", "Your phone shows no reply all night.",
                 "She looks in the mirror at yourself.", "A crowd of strangers walks past."] * 5
        picked = assembler.choose(texts, 11)
        self.assertEqual(picked[:2], ["puppet", "phone"])
        self.assertTrue(all(a != b for a, b in zip(picked, picked[1:])))
        self.assertEqual(set(picked), set(assembler.SCENES))
        self.assertEqual(picked, assembler.choose(texts, 11))

    def test_long_passages_cut_to_a_closer_camera(self):
        shots = assembler._plan_shots(["One two three.", "Four five six."], [(0.0, 20.0), (20.0, 24.0)])
        self.assertEqual([s["view"] for s in shots], ["wide", "close", "high", "close"])
        self.assertEqual(shots[0]["start"], 0.0)
        self.assertEqual(shots[-1]["end"], 24.0)
        for a, b in zip(shots, shots[1:]):
            self.assertAlmostEqual(a["end"], b["start"])
        self.assertTrue(all("noir" in s["prompt"] and "dark psychology visual metaphor" in s["prompt"] for s in shots))

    def test_a_returning_place_comes_back_at_another_hour(self):
        texts = [f"Passage number {i}." for i in range(24)]
        shots = assembler._plan_shots(texts, [(i * 5.0, i * 5.0 + 5.0) for i in range(24)])
        last = {}
        for shot in shots:
            self.assertNotEqual(shot["mood"], last.get(shot["scene"]))
            last[shot["scene"]] = shot["mood"]
        self.assertEqual({s["mood"] for s in shots}, set(assembler.MOODS))

    def test_every_place_and_hour_can_be_drawn(self):
        for name in assembler.SCENES:
            for i, mood in enumerate(assembler.MOODS):
                with self.subTest(f"{name}/{mood}"):
                    view = list(assembler.VIEWS)[i % 3]
                    frame = np.asarray(assembler.Scene(name, self.SIZE, 12.0, seed=i, view=view, mood=mood).frame(5.0), float)
                    self.assertGreater(frame.std(), 8, "a flat picture shows nothing")

    def test_assembler_cannot_download_a_picture(self):
        source = Path(assembler.__file__).read_text(encoding="utf-8")
        for word in ("fetch_cinematic", "fetch_video", "urllib", "requests.", "render_ken_burns"):
            self.assertNotIn(word, source)

    def test_every_shot_reports_its_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "a.mp3"
            _make_silent_audio(audio, seconds=4.0)
            result = assembler.assemble_video(audio, "They control you. Then your phone stays silent.",
                                              Path(tmp) / "v.mp4", size=(320, 180))
        self.assertEqual(set(result["scene_image_sources"]), {assembler.SOURCE})
        self.assertEqual(len(set(result["scene_image_sha256s"])), len(result["scene_image_sha256s"]))
        self.assertTrue(all(len(h) == 64 for h in result["scene_image_sha256s"]))


class TestCH1VisualPromptMemoriaStyling(unittest.TestCase):
    def test_memoria_noir_style_tail_declared_in_studio_assets(self):
        """memoria_noir style tail must specify 3D cinematic CGI styling."""
        tail = assembler.studio._POLLINATIONS_STYLE_TAILS.get("memoria_noir", "")
        self.assertTrue(tail, "memoria_noir style tail missing from _POLLINATIONS_STYLE_TAILS")
        self.assertIn("cinematic", tail)
        self.assertIn("3D", tail)
        self.assertIn("chiaroscuro", tail)



class AssemblerFps60Tests(unittest.TestCase):
    """Run 47: asli 60fps. At fps>=48 the assembler draws a new scene
    picture every frame (step=1/fps) instead of the on-twos 12Hz cadence,
    so 60fps means 60 drawn pictures per second, measured on the file."""

    def test_fps_resolution_order(self):
        import os
        from scripts import ch1_video_assembler as assembler

        saved = os.environ.pop("CH1_RENDER_FPS", None)
        try:
            self.assertEqual(assembler._ch1_resolve_fps(None, 1920, 1080), 24)
            self.assertEqual(assembler._ch1_resolve_fps(None, 360, 640), 8)
            self.assertEqual(assembler._ch1_resolve_fps(60, 360, 640), 60)
            os.environ["CH1_RENDER_FPS"] = "60"
            self.assertEqual(assembler._ch1_resolve_fps(None, 360, 640), 60)
            self.assertEqual(assembler._ch1_resolve_fps(30, 360, 640), 30)
            os.environ["CH1_RENDER_FPS"] = "garbage"
            self.assertEqual(assembler._ch1_resolve_fps(None, 1920, 1080), 24)
        finally:
            if saved is None:
                os.environ.pop("CH1_RENDER_FPS", None)
            else:
                os.environ["CH1_RENDER_FPS"] = saved

    def test_assemble_at_60fps_draws_every_frame(self):
        import hashlib as _hashlib
        import math as _math
        import struct as _struct
        import wave as _wave
        from scripts import ch1_video_assembler as assembler

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "voice.wav"
            with _wave.open(str(wav), "wb") as wf:
                wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(22050)
                wf.writeframes(b"".join(
                    _struct.pack("<h", int(8000 * _math.sin(2 * _math.pi * 220 * i / 22050)))
                    for i in range(22050 * 2)))
            out = root / "ch1-60.mp4"
            text = ("The corridor remembers every footstep long after the building "
                    "empties at night and the quietest rooms keep the loudest secrets")
            result = assembler.assemble_video(wav, text, out, size=(270, 480), fps=60)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["fps"], 60)
            ffmpeg = assembler._ffmpeg_exe()
            probe = subprocess.run([ffmpeg, "-i", str(out)], capture_output=True,
                                   text=True, timeout=120)
            self.assertIn("60 fps", probe.stderr, probe.stderr[-400:])
            raw = subprocess.run([ffmpeg, "-i", str(out), "-vf", "scale=90:160,format=gray",
                                  "-f", "rawvideo", "-"], capture_output=True, timeout=300)
            fs = 90 * 160
            hashes = [_hashlib.sha256(raw.stdout[i * fs:(i + 1) * fs]).hexdigest()[:12]
                      for i in range(len(raw.stdout) // fs)]
            self.assertEqual(len(hashes), 120)  # 2s x 60
            distinct = sum(1 for a, b in zip(hashes, hashes[1:]) if a != b)
            self.assertGreaterEqual(distinct / (len(hashes) - 1), 0.95)

if __name__ == "__main__":
    unittest.main()
