"""Tests for the published content review (2026-12-19)."""
from __future__ import annotations

import unittest

from scripts.published_content_review import review_library, review_title, review_video


class TestContentReview(unittest.TestCase):
    def test_strong_title_passes(self):
        r = review_title("Why Your Memory Silently Rewrites The Truth")
        self.assertEqual(r["verdict"], "STRONG")

    def test_fear_bait_is_confirmed_ghatiya(self):
        r = review_title("The Terrifying Truth Nobody Dares Tell You")
        self.assertEqual(r["verdict"], "GHATIYA_CONTENT")
        self.assertIn("fear_bait", r["flags"])

    def test_missing_metadata_is_never_flagged(self):
        r = review_video({"video_id": "x", "title": ""})
        self.assertEqual(r["verdict"], "UNVERIFIED")
        self.assertFalse(r["touch"])

    def test_only_confirmed_ghatiya_touches(self):
        rows = [
            {"video_id": "good", "title": "Why Your Brain Lies To You Daily"},
            {"video_id": "bad", "title": "Terrifying Scary Truth Shocking Secret"},
            {"video_id": "unknown"},
        ]
        out = review_library(rows)
        self.assertEqual(out["confirmed_ghatiya"], ["bad"])
        self.assertTrue(out["never_touch_unverified"])

    def test_thin_description_plus_weak_title_flags(self):
        r = review_video({"video_id": "y", "title": "memory thing here", "description": "short"})
        self.assertIn(r["verdict"], ("WEAK", "GHATIYA_CONTENT"))


if __name__ == "__main__":
    unittest.main()
