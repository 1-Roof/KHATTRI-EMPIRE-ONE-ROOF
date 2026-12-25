"""Tests for the channel thumbnail toolkit (2026-12-19)."""
from __future__ import annotations

import unittest
from unittest import mock
from pathlib import Path

from scripts import channel_thumbnail_toolkit as toolkit
from scripts import owner_publish_lock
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


class _Reply:
    def __init__(self, body): self._body = body
    def read(self): return self._body


class TestUploadThumbnailLock(unittest.TestCase):
    def _jpg(self, td):
        jpg = Path(td) / "t.jpg"; jpg.write_bytes(b"\xff\xd8\xff fake jpeg"); return jpg

    def test_refused_while_owner_lock_closed_and_no_network(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(owner_publish_lock, "evaluate",
                                   return_value={"authorized": False, "state": "LOCKED_BY_OWNER", "reason": "test"}), \
                 mock.patch.object(toolkit.urllib.request, "urlopen",
                                   side_effect=AssertionError("network must not be reached")):
                with self.assertRaises(RuntimeError) as ctx:
                    toolkit.upload_thumbnail("vid1", self._jpg(td), client_id="i",
                                             client_secret="s", refresh_token="r", channel="CH3")
            self.assertIn("owner publish lock refuses ch3", str(ctx.exception))

    def test_unknown_lane_is_refused_too(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(toolkit.urllib.request, "urlopen",
                                   side_effect=AssertionError("network must not be reached")):
                with self.assertRaises(RuntimeError):
                    toolkit.upload_thumbnail("vid1", self._jpg(td), client_id="i",
                                             client_secret="s", refresh_token="r", channel="NOPE")

    def test_uploads_when_the_lane_is_authorized(self):
        import json as _json, tempfile
        calls = []
        def fake_urlopen(req, timeout=None):
            calls.append(req.full_url)
            if "oauth2" in req.full_url:
                return _Reply(b'{"access_token": "tok"}')
            return _Reply(_json.dumps({"items": [{"url": "https://example.invalid/t.jpg"}]}).encode())
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(owner_publish_lock, "evaluate",
                                   return_value={"authorized": True, "state": "OPEN", "reason": ""}), \
                 mock.patch.object(toolkit.urllib.request, "urlopen", side_effect=fake_urlopen):
                out = toolkit.upload_thumbnail("vid1", self._jpg(td), client_id="i",
                                               client_secret="s", refresh_token="r", channel="CH3")
        self.assertTrue(out["ok"])
        self.assertEqual(out["thumbnail"], "https://example.invalid/t.jpg")
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
