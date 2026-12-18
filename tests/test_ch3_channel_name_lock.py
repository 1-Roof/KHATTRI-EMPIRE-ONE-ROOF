"""CH3 channel-name lock -- owner pick 2026-12-18.

Owner combined the offered options into "Starlit Beyond Orbit" and set the
short description to "infinite space scifi stories" with pure-English
content. The superseded "CH3 Research Desk" name must never return to any
published text (pinned separately in test_ch3_live_feed.py), and the three
registry-visible name carriers must agree exactly.

This is a scoped-registry-safe lock: it only pins content inside files that
are themselves in the scoped PR registry (channel-kits/ch3/kit.json,
config/master-control-panel.json, scripts/master_control_panel_gate.py).
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OWNER_NAME = "Starlit Beyond Orbit"
OWNER_SHORT_DESCRIPTION = "Infinite space sci-fi stories"


class CH3ChannelNameLockTests(unittest.TestCase):
    def _kit(self) -> dict:
        return json.loads(
            (ROOT / "channel-kits/ch3/kit.json").read_text(encoding="utf-8")
        )

    def _panel_row(self) -> dict:
        panel = json.loads(
            (ROOT / "config/master-control-panel.json").read_text(encoding="utf-8")
        )
        rows = [row for row in panel["units"] if row.get("id") == "CH3"]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_the_owner_picked_starlit_beyond_orbit(self):
        self.assertEqual(self._kit()["display_name"], OWNER_NAME)
        self.assertEqual(self._panel_row()["display_name"], OWNER_NAME)
        provenance = self._kit()["name_provenance"]
        self.assertEqual(provenance["decided_by"], "owner")
        self.assertEqual(provenance["decided_at"], "2026-12-18")
        self.assertIn("Starlit Beyond Orbit", provenance["decision"])

    def test_short_description_and_pure_english_content_are_pinned(self):
        kit = self._kit()
        self.assertEqual(kit["short_description"], OWNER_SHORT_DESCRIPTION)
        self.assertEqual(kit["content_language"], "en-pure")

    def test_panel_gate_expectation_matches_the_owner_name(self):
        from scripts import master_control_panel_gate as panel_gate

        self.assertEqual(panel_gate.EXPECTED_DISPLAY_NAMES["CH3"], OWNER_NAME)
        self.assertEqual(panel_gate.EXPECTED_DISPLAY_NAMES["CH1"], "Unfortunately Human")
        self.assertEqual(panel_gate.EXPECTED_DISPLAY_NAMES["CH2"], "Toonbaazi")

    def test_the_superseded_research_desk_name_is_gone_from_the_kit(self):
        blob = json.dumps(self._kit(), ensure_ascii=False)
        # The provenance record may mention the superseded name once, as
        # history; the live identity fields must not carry it.
        self.assertNotIn("Research Desk", self._kit()["display_name"])
        self.assertNotIn("Research Desk", self._kit()["short_description"])
        self.assertNotIn("Research Desk", self._panel_row()["display_name"])
        self.assertNotIn("research desk", blob.casefold().replace(
            '"previous_name": "ch3 research desk (superseded; never in published text)"', ""))

    def test_no_research_desk_token_in_panel_display_rows(self):
        panel = json.loads(
            (ROOT / "config/master-control-panel.json").read_text(encoding="utf-8")
        )
        for row in panel["units"]:
            self.assertNotIn("Research Desk", str(row.get("display_name") or ""))


if __name__ == "__main__":
    unittest.main()
