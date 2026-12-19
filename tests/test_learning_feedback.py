"""Tests for the learning feedback loop (2026-12-19)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.learning_feedback import attach_to_draft, content_guidance


class TestLearningFeedback(unittest.TestCase):
    def test_missing_files_yield_empty_guidance_fail_soft(self):
        with tempfile.TemporaryDirectory() as td:
            result = content_guidance(learnings_path=Path(td) / "nope.json")
            self.assertEqual(result["guidance"], [])
            self.assertEqual(result["total_lessons_seen"], 0)

    def test_recurring_lessons_rank_first(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "learnings.json"
            p.write_text(json.dumps({
                "learnings": [
                    "Tighten first 15s hook",
                    "Tighten first 15s hook",
                    "Upgrade thumbnail contrast",
                    "Tighten first 15s hook",
                ]}))
            result = content_guidance(learnings_path=p, max_items=2)
            self.assertEqual(result["guidance"][0], "Tighten first 15s hook")
            self.assertEqual(len(result["guidance"]), 2)
            self.assertEqual(result["total_lessons_seen"], 4)

    def test_corrupt_file_is_fail_soft(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "learnings.json"
            p.write_text("{not json")
            result = content_guidance(learnings_path=p)
            self.assertEqual(result["guidance"], [])

    def test_attach_to_draft_never_raises(self):
        draft = {"title": "Test"}
        out = attach_to_draft(draft)
        self.assertIn("learnings_guidance", out)
        self.assertEqual(out["title"], "Test")


if __name__ == "__main__":
    unittest.main()
