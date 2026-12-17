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


class TestCH1CameraLegsAreBannedAndMotionIsReal(unittest.TestCase):
    """Enforce the zoom-pan/slideshow ban on CH1 and verify real scene motion."""

    def test_static_plate_never_moves(self):
        from PIL import Image

        img = Image.new("RGB", (400, 400), (20, 24, 32))
        a = assembler._static_plate(img, width=360, height=640)
        b = assembler._static_plate(img, width=360, height=640)
        self.assertEqual(a.size, (360, 640))
        self.assertEqual(b.size, (360, 640))
        self.assertEqual(a.tobytes(), b.tobytes())

        import inspect

        params = set(inspect.signature(assembler._static_plate).parameters)
        for camera_param in ("progress", "zoom", "pan", "shot_index", "shot_progress"):
            self.assertNotIn(camera_param, params)

    def test_assemble_video_has_no_camera_legs(self):
        """AST enforcement: the CH1 assembler never calls render_ken_burns_frame."""
        import ast
        import inspect

        tree = ast.parse(inspect.getsource(assembler.assemble_video))
        called = {
            node.func.attr if isinstance(node.func, ast.Attribute)
            else node.func.id if isinstance(node.func, ast.Name) else ""
            for node in ast.walk(tree) if isinstance(node, ast.Call)
        }
        self.assertNotIn("render_ken_burns_frame", called)

    def test_scene_motion_layer_clears_the_qc_floor_without_a_camera(self):
        """Honest motion contract: pairs 0.45s apart through the real
        noir scene motion layer must clear the media-QC floor (0.75) and
        the strict floor (1.25) on MAX pair delta, from scene motion alone."""
        from PIL import Image, ImageDraw

        size = (360, 640)

        def canvas(t):
            base = Image.new("RGBA", size, (12, 15, 20, 255))
            layer = Image.new("RGBA", size, (0, 0, 0, 0))
            assembler._draw_noir_scene_motion(
                ImageDraw.Draw(layer, "RGBA"), width=size[0], height=size[1],
                t=t, seed=42)
            return Image.alpha_composite(base, layer).convert("L")

        deltas = []
        for a, b in ((0.0, 0.45), (3.0, 3.45), (6.0, 6.45), (9.0, 9.45)):
            pa, pb = canvas(a).tobytes(), canvas(b).tobytes()
            deltas.append(sum(abs(x - y) for x, y in zip(pa, pb)) / len(pa))
        self.assertGreaterEqual(max(deltas), 1.25, f"Max delta {max(deltas)} below strict floor 1.25")
        self.assertGreaterEqual(sum(deltas) / len(deltas), 0.75, f"Mean delta {sum(deltas)/len(deltas)} below floor 0.75")


class TestCH1VisualPromptMemoriaStyling(unittest.TestCase):
    def test_prepare_scenes_passes_memoria_noir_visual_style(self):
        """CH1 scene preparation must pass visual_style='memoria_noir' to batch fetch."""
        from unittest import mock
        captured_specs = []

        def _fake_batch(specs, **kwargs):
            captured_specs.extend(specs)
            return [{"ok": False} for _ in specs]

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(assembler.studio, "fetch_cinematic_visuals_batch", side_effect=_fake_batch):
                assembler._prepare_ch1_scenes(
                    ["Scene one narration.", "Scene two narration."], (1080, 1920), Path(tmp)
                )

        self.assertEqual(len(captured_specs), 2)
        for spec in captured_specs:
            self.assertEqual(spec.get("visual_style"), "memoria_noir")

    def test_memoria_noir_style_tail_declared_in_studio_assets(self):
        """memoria_noir style tail must specify 3D cinematic CGI styling."""
        tail = assembler.studio._POLLINATIONS_STYLE_TAILS.get("memoria_noir", "")
        self.assertTrue(tail, "memoria_noir style tail missing from _POLLINATIONS_STYLE_TAILS")
        self.assertIn("cinematic", tail)
        self.assertIn("3D", tail)
        self.assertIn("chiaroscuro", tail)


if __name__ == "__main__":
    unittest.main()
