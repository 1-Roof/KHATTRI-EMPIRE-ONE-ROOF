"""Tests for the channel thumbnail toolkit (2026-12-19)."""
from __future__ import annotations

import unittest
from pathlib import Path

from scripts.channel_thumbnail_toolkit import THUMB_SPECS, compose_thumbnail, pick_strong_frame


class TestThumbnailSpecs(unittest.TestCase):
    def test_specs_cover_all_channels_with_canvas(self):
        for ch in ("CH1", "CH2", "CH3"):
            self.assertIn(ch, THUMB_SPECS)
            self.assertEqual(THUMB_SPECS[ch]["canvas"], [1280, 720])

    def test_no_ai_or_watermark_words_in_brand_lines(self):
        for ch, spec in THUMB_SPECS.items():
            lowered = spec["brand"].lower()
            for banned in ("ai ", "ai-generated", "generated", "watermark"):
                self.assertNotIn(banned, lowered)


class TestThumbnailCompose(unittest.TestCase):
    def test_frame_pick_and_compose_on_real_render(self):
        video = Path("toonbaazi/output/tb-s01e01/tb-s01e01-sample-20s-RELEASE.mp4")
        if not video.is_file():
            self.skipTest("no sample render in checkout")
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            frame = pick_strong_frame(video, Path(td) / "f.jpg", samples=4)
            self.assertTrue(Path(frame["frame"]).is_file())
            comp = compose_thumbnail(Path(frame["frame"]), Path(td) / "t.jpg",
                                     focal_text="SECRET SIGNAL", channel="CH3")
            self.assertTrue(Path(comp["thumbnail"]).is_file())
            self.assertLessEqual(len(comp["focal_text"].split()), 3)
            from PIL import Image
            self.assertEqual(Image.open(comp["thumbnail"]).size, (1280, 720))


if __name__ == "__main__":
    unittest.main()
