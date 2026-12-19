"""Desi-lofi music bed (owner direction 2026-12-19: Bollywood/Pakistani/
Punjabi lofi vibes, 'sab matching', synthesized originals only)."""
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np


class DesiLofiMusicBedTests(unittest.TestCase):
    def _render(self, style: str, seconds: float = 4.0) -> tuple[Path, np.ndarray]:
        import sys
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root))
        from scripts.instagram_asset_render_engine import _generate_ambient_pad_wav
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / f"{style}.wav"
        _generate_ambient_pad_wav(out, seconds, music_style=style)
        with wave.open(str(out), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            rate = wf.getframerate()
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32767.0
        self.assertGreater(rate, 0)
        return out, audio

    def test_desi_lofi_bed_renders_non_silent_and_right_length(self):
        out, audio = self._render("desi_lofi")
        self.assertTrue(out.exists())
        self.assertGreater(out.stat().st_size, 100_000)
        self.assertGreater(float(np.abs(audio).mean()), 0.005)
        self.assertGreaterEqual(len(audio) / 2 / 48000, 3.9)

    def test_desi_lofi_is_distinct_from_soft_piano(self):
        _, desi = self._render("desi_lofi")
        _, piano = self._render("soft_piano_lofi")
        diff = float(np.abs(desi[: len(piano)] - piano[: len(desi)]).mean())
        self.assertGreater(diff, 0.001)


if __name__ == "__main__":
    unittest.main()
