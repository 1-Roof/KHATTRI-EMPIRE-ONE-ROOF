"""The CH1 writer must not claim a length it cannot reach.

For months `scripts/ch1_script_writer.py` said in its own docstring that it
produced a "~900-1500 word" long-form script. Measured on 2026-12-25 across the
whole 91-topic bank it produced 207-290 words every time: four mechanism points
of one sentence each, wrapped in an intro and a closer. The composer assembles
only words a human already wrote into the topic brief, so it cannot reach the
bar without padding -- and padding is not writing.

Two guards keep that honest now:

* the brief reports ``length_status`` against ``LONG_FORM_BAR`` instead of being
  counted as a finished long script, and
* the long-form script that actually ships is authored and committed at
  ``ch1/production/drafts/CH1-<topic>-scripts.json``; the writer prefers it only
  when it is genuinely long enough.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import ch1_daily_autopilot as autopilot  # noqa: E402
from scripts import ch1_script_writer as writer  # noqa: E402

AUTHORED = ROOT / "ch1/production/drafts/CH1-moving-goalposts-scripts.json"
BANNED_CTA = ("follow for more", "like and subscribe", "link in bio", "smash that",
              "tap the bell", "subscribe - new breakdowns", "subscribe — new breakdowns")


@pytest.fixture(scope="module")
def bank():
    return writer._load_topic_bank(ROOT)


class TestTheComposerTellsTheTruthAboutLength:
    def test_every_brief_is_labelled_below_bar(self, bank):
        """No topic in the bank reaches 900 words from a brief -- say so."""
        below = 0
        for topic in bank:
            doc = writer.build_long_script(topic)
            assert doc["word_count"] == len(doc["narration_text"].split())
            if doc["word_count"] < writer.LONG_FORM_BAR[0]:
                assert doc["length_status"] == "BRIEF_BELOW_BAR"
                below += 1
            else:
                assert doc["length_status"] == "MEETS_BAR"
        assert below == len(bank), "a brief silently claims the long-form bar"

    def test_the_brief_still_carries_every_authored_mechanism_point(self, bank):
        for topic in bank[:12]:
            text = writer.build_long_script(topic)["narration_text"]
            for point in topic["mechanism_points"]:
                assert point.strip() in text, "a mechanism point went missing from the brief"


class TestTheAuthoredScriptIsTheOneThatShips:
    def test_the_committed_draft_meets_the_channel_bar(self):
        doc = json.loads(AUTHORED.read_text(encoding="utf-8"))
        long_doc = doc["long"]
        words = len(long_doc["narration_text"].split())
        assert writer.LONG_FORM_BAR[0] <= words <= writer.LONG_FORM_BAR[1]
        assert long_doc["word_count"] == words

    def test_the_authored_script_passes_the_anchor_style_gate(self):
        text = json.loads(AUTHORED.read_text(encoding="utf-8"))["long"]["narration_text"]
        entry = {
            "title": "Why your standard keeps moving, and how to name it",
            "description": (
                "You meet the standard and the standard moves. This breakdown names the sequence "
                "so you can see it while it happens. Watch the fourth move, because that is the one "
                "that keeps you running."
            ),
            "tags": ["dark psychology"],
            "kind": "long",
            "narration_text": text,
        }
        assert autopilot._anchor_style_failure(entry) is None
        assert text.endswith((".", "!", "…")) and not text.rstrip().endswith("?")
        assert any(word in text[:160].lower() for word in ("you", "your"))

    def test_the_authored_script_closes_no_banned_cta(self):
        text = json.loads(AUTHORED.read_text(encoding="utf-8"))["long"]["narration_text"].lower()
        for phrase in BANNED_CTA:
            assert phrase not in text

    def test_the_writer_prefers_the_authored_draft(self, bank):
        topic = next(row for row in bank if row["id"] == "moving-goalposts")
        doc = writer.build_scripts_for_topic(topic)
        assert doc["long"]["source"] == "authored_draft"
        assert doc["long"]["length_status"] == "MEETS_BAR"
        # The thin brief stays visible instead of being hidden by the override.
        assert doc["long"]["brief_length_status"] == "BRIEF_BELOW_BAR"
        assert doc["long"]["brief_word_count"] < writer.LONG_FORM_BAR[0]

    def test_a_short_authored_file_is_refused(self, tmp_path):
        """A draft that is not really long must never masquerade as one."""
        draft_dir = tmp_path / writer.AUTHORED_SCRIPT_DIR_REL
        draft_dir.mkdir(parents=True)
        (draft_dir / "CH1-gaslighting-scripts.json").write_text(
            json.dumps({"long": {"topic_id": "gaslighting", "narration_text": "Short. Still short."}}),
            encoding="utf-8",
        )
        assert writer.load_authored_long(tmp_path, "gaslighting") is None

    def test_an_unmatched_topic_is_refused(self):
        assert writer.load_authored_long(ROOT, "no-such-topic") is None
