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
    content. The kit/panel/gate governance records are control-frozen
    (TEST_SUPPORT_PATHS) and change only through the owner-bootstrap path;
    the sanctioned runtime carrier is the reviewed ch3 workflow's direction
    sync step (same class as ch3-trend-signals persistence). These tests pin
    that carrier plus the de-branded scope. The superseded "Research Desk"
    name must never return to published text (test_ch3_live_feed.py).
    """

    OWNER_NAME = "Starlit Beyond Orbit"
    OWNER_SHORT_DESCRIPTION = "Infinite space sci-fi stories"

    def _sync_step_text(self):
        return (ROOT / ".github" / "workflows" / "ch3-daily-produce.yml").read_text(
            encoding="utf-8"
        )

    def test_the_owner_name_lands_in_the_reviewed_direction_sync(self):
        text = self._sync_step_text()
        self.assertIn('d["display_name"] = "Starlit Beyond Orbit"', text)
        self.assertIn('d["short_description"] = "Infinite space sci-fi stories"', text)
        self.assertIn('d["content_language"] = "en-pure"', text)

    def test_owner_provenance_is_recorded(self):
        text = self._sync_step_text()
        self.assertIn('"decided_by": "owner"', text)
        self.assertIn('"decided_at": "2026-12-18"', text)
        self.assertIn("owner combined the offered options into 'Starlit Beyond Orbit'", text)

    def test_scope_is_space_scifi_with_nasa_debranded_and_pure_english(self):
        text = self._sync_step_text()
        self.assertIn(r"space/sci-fi \u2705, NASA \u274c", text)
        self.assertIn("Pure-English content", text)
        self.assertIn("Space Between Stars reference bar, 80/20 creative", text)

    def test_the_governance_records_stay_control_frozen(self):
        # The name lock must never be enforced by editing control-frozen
        # files from a scoped PR; the kit/panel/gate keep their frozen
        # content until the owner-bootstrap path revises them. This test
        # pins the frozen state as the reviewed acknowledgment.
        import json

        from scripts import master_control_panel_gate as panel_gate

        self.assertEqual(panel_gate.EXPECTED_DISPLAY_NAMES["CH3"], "CH3 Research Desk")
        panel = json.loads(
            (ROOT / "config" / "master-control-panel.json").read_text(encoding="utf-8")
        )
        row = [r for r in panel["units"] if r.get("id") == "CH3"][0]
        self.assertEqual(row["display_name"], "CH3 Research Desk")
        kit = json.loads(
            (ROOT / "channel-kits" / "ch3" / "kit.json").read_text(encoding="utf-8")
        )
        self.assertEqual(kit["display_name"], "CH3 Research Desk")


if __name__ == "__main__":
    unittest.main()


class BrandAssetsStagePin(unittest.TestCase):
    """Owner 2026-12-18: DP/banner artwork is the FINAL stage on every channel;
    the ch3 direction sync step must keep carrying the lock."""

    def test_ch3_sync_step_carries_brand_assets_stage(self):
        text = open('.github/workflows/ch3-daily-produce.yml', encoding='utf-8').read()
        self.assertIn('brand_assets_stage', text)
        self.assertIn('FINAL production stage', text)
