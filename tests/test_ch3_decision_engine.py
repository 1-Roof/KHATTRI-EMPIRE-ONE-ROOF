import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ch3_decision_engine as engine  # noqa: E402


def _write_direction(root: Path, **overrides) -> None:
    (root / "config").mkdir(exist_ok=True)
    doc = {"niche": "test niche", "style": "test style", "disclosed_as_ai": True}
    doc.update(overrides)
    (root / "config" / "ch3-content-direction.json").write_text(json.dumps(doc))


def _write_voice_identity(root: Path, **overrides) -> None:
    doc = {
        "host_name": "CH3 RESEARCH DESK",
        "voice_id": "kokoro_onnx:am_michael",
        "identity_state": "OWNER_CONFIRMED_LOCKED",
    }
    doc.update(overrides)
    (root / "config" / "ch3-voice-identity.json").write_text(json.dumps(doc))


def _write_rights_ledger(root: Path, **overrides) -> None:
    doc = {
        "schema": "CH3_ASSET_RIGHTS_LEDGER_V1",
        "channel": "CH3",
        "sources": [
            {
                "asset_type": "narration_voice",
                "source": "Synthetic CH3 narration fixture",
                "rights_basis": "synthetic test fixture only",
                "cleared": True,
            },
            {
                "asset_type": "on_screen_visuals_and_captions",
                "source": "Synthetic CH3 visual fixture",
                "rights_basis": "synthetic test fixture only",
                "cleared": True,
            },
        ],
        "all_sources_cleared": True,
    }
    doc.update(overrides)
    (root / "config" / "ch3-asset-rights-ledger.json").write_text(json.dumps(doc))


class TestCh3DecisionEngine(unittest.TestCase):
    def test_refuses_to_decide_without_an_existing_content_direction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(engine.decide_next_draft(root))

    def test_draft_uses_ch3s_own_voice_identity_not_ch2s_cast(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_direction(root)
            _write_voice_identity(root)
            decision = engine.decide_next_draft(root)
            self.assertIsNotNone(decision)
            self.assertEqual(decision["asset"]["voice_roles"], ["CH3 RESEARCH DESK"])

    def test_unselected_voice_identity_yields_no_voice_roles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_direction(root)
            _write_voice_identity(root, identity_state="PENDING")
            decision = engine.decide_next_draft(root)
            self.assertEqual(decision["asset"]["voice_roles"], [])
            self.assertFalse(decision["qc"]["ok"])

    def test_rights_cleared_is_read_from_real_ch3_ledger_not_assumed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_direction(root)
            _write_voice_identity(root)
            _write_rights_ledger(root, all_sources_cleared=False)
            decision = engine.decide_next_draft(root)
            self.assertFalse(decision["asset"]["rights_cleared"])
            self.assertFalse(decision["qc"]["ok"])

            _write_rights_ledger(root, all_sources_cleared=True)
            decision2 = engine.decide_next_draft(root)
            self.assertTrue(decision2["asset"]["rights_cleared"])

    def test_rights_ledger_with_any_uncleared_source_fails_even_if_flag_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_direction(root)
            _write_voice_identity(root)
            _write_rights_ledger(
                root,
                sources=[
                    {"asset_type": "narration_voice", "source": "voice", "rights_basis": "synthetic", "cleared": True},
                    {"asset_type": "music", "source": "music", "rights_basis": "test", "cleared": False},
                ],
                all_sources_cleared=True,
            )
            decision = engine.decide_next_draft(root)
            self.assertFalse(decision["asset"]["rights_cleared"])

    def test_hook_is_specific_curiosity_led_and_first_in_caption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_direction(root, niche="mystery shorts", style="fast-cut")
            decision = engine.decide_next_draft(root)
            hook = decision["asset"]["hook"]
            self.assertIn("you", hook.casefold())
            self.assertIn("signal a trend", hook)
            self.assertIn("source", hook)
            self.assertEqual(decision["asset"]["caption"].splitlines()[0], hook)
            self.assertNotIn("what can you verify about this topic", hook.casefold())

    def test_run_writes_draft_file_and_exits_nonzero_when_qc_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_direction(root)
            exit_code = engine.run(root, "CH3-DRAFT-001")
            self.assertEqual(exit_code, 1)
            self.assertTrue((root / "ch3" / "production" / "drafts" / "CH3-DRAFT-001.json").is_file())

    def test_structural_placeholder_stays_blocked_even_when_voice_and_rights_are_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_direction(root)
            _write_voice_identity(root)
            _write_rights_ledger(root)
            exit_code = engine.run(root, "CH3-DRAFT-001")
            self.assertEqual(exit_code, 1)
            draft = json.loads((root / "ch3" / "production" / "drafts" / "CH3-DRAFT-001.json").read_text())
            self.assertTrue(draft["draft_placeholder"])

    def test_run_returns_nonzero_when_no_direction_decided(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(engine.run(root), 1)


ROOT = Path(__file__).resolve().parents[1]


class CH3ChannelNameLockTests(unittest.TestCase):
    """CH3 channel-name lock -- owner pick 2026-12-18.

    Owner combined the offered options into "Starlit Beyond Orbit" and set
    the short description to "infinite space scifi stories" with pure-English
    content. The superseded "CH3 Research Desk" name must never return to any
    published text (pinned in test_ch3_live_feed.py), and the three
    registry-visible name carriers must agree exactly.
    """

    OWNER_NAME = "Starlit Beyond Orbit"
    OWNER_SHORT_DESCRIPTION = "Infinite space sci-fi stories"

    def _kit(self):
        return json.loads(
            (ROOT / "channel-kits" / "ch3" / "kit.json").read_text(encoding="utf-8")
        )

    def _panel_row(self):
        panel = json.loads(
            (ROOT / "config" / "master-control-panel.json").read_text(encoding="utf-8")
        )
        rows = [row for row in panel["units"] if row.get("id") == "CH3"]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_the_owner_picked_starlit_beyond_orbit(self):
        self.assertEqual(self._kit()["display_name"], self.OWNER_NAME)
        self.assertEqual(self._panel_row()["display_name"], self.OWNER_NAME)
        provenance = self._kit()["name_provenance"]
        self.assertEqual(provenance["decided_by"], "owner")
        self.assertEqual(provenance["decided_at"], "2026-12-18")
        self.assertIn("Starlit Beyond Orbit", provenance["decision"])

    def test_short_description_and_pure_english_content_are_pinned(self):
        kit = self._kit()
        self.assertEqual(kit["short_description"], self.OWNER_SHORT_DESCRIPTION)
        self.assertEqual(kit["content_language"], "en-pure")

    def test_panel_gate_expectation_matches_the_owner_name(self):
        from scripts import master_control_panel_gate as panel_gate

        self.assertEqual(panel_gate.EXPECTED_DISPLAY_NAMES["CH3"], self.OWNER_NAME)
        self.assertEqual(panel_gate.EXPECTED_DISPLAY_NAMES["CH1"], "Unfortunately Human")
        self.assertEqual(panel_gate.EXPECTED_DISPLAY_NAMES["CH2"], "Toonbaazi")

    def test_the_superseded_research_desk_name_is_gone_from_live_identity_fields(self):
        kit = self._kit()
        self.assertNotIn("Research Desk", kit["display_name"])
        self.assertNotIn("Research Desk", kit["short_description"])
        self.assertNotIn("Research Desk", self._panel_row()["display_name"])

    def test_no_research_desk_token_in_any_panel_display_row(self):
        panel = json.loads(
            (ROOT / "config" / "master-control-panel.json").read_text(encoding="utf-8")
        )
        for row in panel["units"]:
            self.assertNotIn("Research Desk", str(row.get("display_name") or ""))


if __name__ == "__main__":
    unittest.main()
