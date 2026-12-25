"""Lane fps=60 engine paths (2026-12-25).

CH3 production default flipped 24 -> 60 (proven by default-path render,
receipt ch3/production/evidence/ch3-60fps-default-flip-proof-20261225.json).
CH1 and IG gained validated fps parameters (defaults unchanged); render-level
pilots are proven in per-lane evidence receipts. These tests pin the
code-level contract: constants, parameter defaults, and CH1 fps validation.
"""

import inspect
import tempfile
import unittest
import wave
from pathlib import Path

from scripts import ch1_video_assembler as ch1
from scripts import ch3_asset_render_engine as ch3
from scripts import ig_2_5d_engine as ig


class TestCH3Default60(unittest.TestCase):
    def test_cinema_fps_default_is_60(self):
        self.assertEqual(ch3.CH3_CINEMA_FPS, 60)

    def test_legacy_default_is_60(self):
        self.assertEqual(ch3.DEFAULT_FPS, 60)


class TestCH1FpsOverride(unittest.TestCase):
    def test_fps_parameter_defaults_to_none(self):
        sig = inspect.signature(ch1.assemble_video)
        self.assertIn("fps", sig.parameters)
        self.assertIsNone(sig.parameters["fps"].default)

    def test_invalid_fps_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            wav_path = tmp / "tone.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(b"\x00\x00" * 8000)
            for bad in (0, -1, 999, True, 60.5):
                with self.subTest(bad=bad), self.assertRaises(ch1.AssemblyError):
                    ch1.assemble_video(
                        wav_path, "pilot text", tmp / "out.mp4", fps=bad
                    )


class TestIGFpsOverride(unittest.TestCase):
    def test_fps_parameter_defaults_to_module_constant(self):
        sig = inspect.signature(ig.render)
        self.assertIn("fps", sig.parameters)
        self.assertEqual(sig.parameters["fps"].default, ig.FPS)

    def test_production_default_unchanged_24(self):
        self.assertEqual(ig.FPS, 24)


if __name__ == "__main__":
    unittest.main()
