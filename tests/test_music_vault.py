"""Tests for the procedural music vault (2026-12-19)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.music_vault import MOODS, build_vault, render_cue


class TestMusicVault(unittest.TestCase):
    def test_cues_are_deterministic(self):
        a = render_cue("hopeful", seed=0)
        b = render_cue("hopeful", seed=0)
        self.assertEqual(a, b)

    def test_different_seed_differs(self):
        self.assertNotEqual(render_cue("tense", seed=0), render_cue("tense", seed=1))

    def test_all_moods_render_wav_headers(self):
        for mood in MOODS:
            data = render_cue(mood, beats=2)
            self.assertEqual(data[:4], b"RIFF")
            self.assertEqual(data[8:12], b"WAVE")

    def test_unknown_mood_fail_closed(self):
        with self.assertRaises(ValueError):
            render_cue("nope")

    def test_build_vault_writes_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            m = build_vault(Path(td))
            self.assertEqual(m["total_cues"], len(MOODS) * 2)
            self.assertTrue((Path(td) / "manifest.json").is_file())
            self.assertTrue(all(c["license"] == "procedural-zero-copyright"
                                for c in m["cues"]))


if __name__ == "__main__":
    unittest.main()
