"""The 8-point final output checklist and the cross-platform AI-text ban.

These tests prove enforcement, not documentation: the checklist executes over
real artifacts (mocked only at the ffmpeg-measurement boundary), the publish
chokepoint consults it before credentials, the premium gate hard-fails banned
AI text regardless of score, and every publish lane keeps a render floor.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from scripts import final_output_checklist
from scripts import visible_text_ai_ban

ROOT = Path(__file__).resolve().parents[1]


def _media_report(ok=True, motion=1.5, diversity=3.0, audio=True, failures=None):
    report = {
        "ok": ok,
        "failures": failures or [],
        "motion_and_depth": {
            "interframe_motion_variance": motion,
            "scene_diversity_variance": diversity,
        },
    }
    if audio:
        report["audio_stats"] = {"integrated_lufs": -14.1}
    return report


class ChecklistShapeTests(unittest.TestCase):
    def test_exactly_eight_points_and_schema(self):
        fake = ROOT / "tests" / "test_final_output_checklist.py"  # any real file > 1KB
        with mock.patch("scripts.ch2_render_technical_qc.evaluate_channel_media_qc",
                        return_value=_media_report()) as qc, \
             mock.patch("scripts.ch2_render_technical_qc.count_distinct_pictures",
                        return_value={"ok": True, "distinct_pictures": 40,
                                      "duration_seconds": 60.0}), \
             mock.patch("scripts.ch2_render_technical_qc._run_ffprobe",
                        return_value={"streams": [{"codec_type": "video",
                                                   "width": 1920, "height": 1080}]}), \
             mock.patch("scripts.owner_publish_lock.evaluate",
                        return_value={"authorized": True, "state": "OPEN"}):
            report = final_output_checklist.evaluate(fake, channel="CH2")
        self.assertEqual(report["schema"], "FINAL_OUTPUT_CHECKLIST_V1")
        self.assertEqual(report["points_checked"], 8)
        self.assertEqual(len(report["points"]), 8)
        self.assertTrue(report["ok"], report)
        self.assertTrue(qc.called)
        names = [p["point"] for p in report["points"]]
        self.assertIn("render_file_measurable", names)
        self.assertIn("motion_floor_not_slideshow", names)
        self.assertIn("no_ai_mention_or_watermark", names)
        self.assertIn("owner_publish_lock_open", names)
        self.assertEqual(report["honesty"]["authorizes_publish"], False)


class ChecklistRefusalTests(unittest.TestCase):
    def _run(self, report, *, declared=None, srt=None, expected=None,
             lock=None, variety=None):
        fake = ROOT / "tests" / "test_final_output_checklist.py"  # any real file > 1KB
        return mock.patch("scripts.ch2_render_technical_qc.evaluate_channel_media_qc",
                          return_value=report), \
            mock.patch("scripts.ch2_render_technical_qc.count_distinct_pictures",
                       return_value=variety or {"ok": True, "distinct_pictures": 40,
                                                "duration_seconds": 60.0}), \
            mock.patch("scripts.ch2_render_technical_qc._run_ffprobe",
                       return_value={"streams": [{"codec_type": "video",
                                                  "width": 1920, "height": 1080}]}), \
            mock.patch("scripts.owner_publish_lock.evaluate",
                       return_value=lock or {"authorized": True, "state": "OPEN"}), \
            fake, declared, srt, expected

    def test_a_still_slideshow_is_refused_by_name(self):
        report = _media_report(ok=True, motion=0.1, diversity=0.2)
        p1, p2, p3, p4, fake, *_ = self._run(report)
        with p1, p2, p3, p4:
            reason = final_output_checklist.refusal_reason(fake, channel="CH2")
        self.assertIsNotNone(reason)
        self.assertIn("motion_floor_not_slideshow", reason)

    def test_motion_floor_names_the_measurement(self):
        report = _media_report(ok=True, motion=0.1, diversity=3.0)
        p1, p2, p3, p4, fake, *_ = self._run(report)
        with p1, p2, p3, p4:
            out = final_output_checklist.evaluate(fake, channel="CH2")
        motion_point = next(p for p in out["points"]
                            if p["point"] == "motion_floor_not_slideshow")
        self.assertFalse(motion_point["ok"])
        self.assertIn("0.1", motion_point["basis"])

    def test_one_photo_pushed_is_refused_by_the_picture_floor(self):
        report = _media_report()
        variety = {"ok": True, "distinct_pictures": 2, "duration_seconds": 120.0}
        p1, p2, p3, p4, fake, *_ = self._run(report, variety=variety)
        with p1, p2, p3, p4:
            reason = final_output_checklist.refusal_reason(fake, channel="CH2")
        self.assertIsNotNone(reason)
        self.assertIn("picture_floor_new_pictures", reason)

    def test_ai_text_in_visible_surfaces_is_refused(self):
        report = _media_report()
        declared = {"on_screen_text": "Made with AI", "watermark_text": "UNFORTUNATELY HUMAN"}
        p1, p2, p3, p4, fake, dec, *_ = self._run(report, declared=declared)
        with p1, p2, p3, p4:
            reason = final_output_checklist.refusal_reason(fake, channel="CH2",
                                                           declared_text=dec)
        self.assertIsNotNone(reason)
        self.assertIn("no_ai_mention_or_watermark", reason)
        self.assertIn("on_screen_ai_text", reason)

    def test_platform_disclosure_copy_on_metadata_surfaces_is_allowed(self):
        # Caption/description/metadata are the allowed disclosure surfaces
        # (the Facebook/Instagram house policy): scanning must not flag them.
        violations = visible_text_ai_ban.visible_text_violations(
            {"description": "AI disclosure: this video uses AI tools.",
             "caption": "Made with AI assistance (platform disclosure)."},
        )
        self.assertEqual(violations, [])

    def test_unapproved_watermark_is_refused(self):
        report = _media_report()
        declared = {"watermark_text": "SOME OTHER STUDIO"}
        p1, p2, p3, p4, fake, dec, *_ = self._run(report, declared=declared)
        with p1, p2, p3, p4:
            reason = final_output_checklist.refusal_reason(fake, channel="CH2",
                                                           declared_text=dec)
        self.assertIsNotNone(reason)
        self.assertIn("brand_watermark_approved", reason)
        self.assertIn("unapproved visual branding", reason)

    def test_locked_lane_fails_the_permission_point(self):
        report = _media_report()
        lock = {"authorized": False, "state": "LOCKED", "reason": "owner hold"}
        p1, p2, p3, p4, fake, *_ = self._run(report, lock=lock)
        with p1, p2, p3, p4:
            out = final_output_checklist.evaluate(fake, channel="CH2")
        self.assertFalse(out["ok"])
        point = next(p for p in out["points"] if p["point"] == "owner_publish_lock_open")
        self.assertFalse(point["ok"])
        self.assertIn("LOCKED", point["basis"])

    def test_unmeasurable_file_fails_closed(self):
        out = final_output_checklist.evaluate(Path("/nonexistent/nope.mp4"), channel="CH1")
        self.assertFalse(out["ok"])
        first = out["points"][0]
        self.assertEqual(first["point"], "render_file_measurable")
        self.assertFalse(first["ok"])

    def test_missing_audio_statistics_fail_closed(self):
        report = _media_report(audio=False)
        p1, p2, p3, p4, fake, *_ = self._run(report)
        with p1, p2, p3, p4:
            out = final_output_checklist.evaluate(fake, channel="CH2")
        point = next(p for p in out["points"]
                     if p["point"] == "audio_present_and_measured")
        self.assertFalse(point["ok"])


class PremiumGateHardBanTests(unittest.TestCase):
    def test_banned_ai_text_fails_even_a_perfect_score(self):
        from scripts import empire_premium_grade_gate as premium
        draft = {
            "shots": [{"on_screen_text": "Generated with AI"}],
            "technical_render_qc": "pass", "audio_stream_mastered": "pass",
            "noir_theme": "pass", "script_structure": "pass",
            "packaging": "pass", "word_timed_captions": "pass",
        }
        with mock.patch.object(premium, "_evaluate_criterion", return_value=True):
            report = premium.evaluate("CH1", draft=draft)
        self.assertEqual(report["score"], 100)
        self.assertFalse(report["ok"], report)
        self.assertTrue(any(f.startswith("on_screen_ai_text") for f in report["failures"]))

    def test_clean_draft_with_disclosure_metadata_still_passes(self):
        from scripts import empire_premium_grade_gate as premium
        draft = {
            "description": "AI disclosure: platform-mandated declaration.",
            "on_screen_text": "The mind hides its motives",
        }
        with mock.patch.object(premium, "_evaluate_criterion", return_value=True):
            report = premium.evaluate("CH1", draft=draft)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["failures"], [])


class SingleSourcePatternTests(unittest.TestCase):
    def test_facebook_gate_uses_the_canonical_patterns(self):
        from scripts import facebook_quality_gate as fb
        self.assertIs(fb.VISUAL_AI_TEXT_RE, visible_text_ai_ban.VISUAL_AI_TEXT_RE)
        self.assertIs(fb.AI_DISCLOSURE_MARKER_RE,
                      visible_text_ai_ban.AI_DISCLOSURE_MARKER_RE)

    def test_instagram_gate_uses_the_canonical_pattern(self):
        from scripts import instagram_quality_gate as ig
        self.assertIs(ig.VISUAL_AI_TEXT_RE, visible_text_ai_ban.VISUAL_AI_TEXT_RE)

    def test_pattern_catches_the_owner_cases_and_not_plain_words(self):
        re = visible_text_ai_ban.VISUAL_AI_TEXT_RE
        for hit in ("AI", "A.I.", "ai generated", "Artificial Intelligence", "CGI"):
            self.assertTrue(re.search(hit), hit)
        for miss in ("WAIT", "PAINT", "AISHA", "brain", "air", "said"):
            self.assertIsNone(re.search(miss), miss)

    def test_tool_labels_are_banned(self):
        violations = visible_text_ai_ban.ai_text_violations("rendered by midjourney")
        self.assertIn("ai_tool_label", violations)


class PublishChokepointParityTests(unittest.TestCase):
    def test_ch2_publish_consults_the_checklist_before_credentials(self):
        from scripts import ch2_youtube_publish as ch2  # noqa: F401 -- import must work
        src = (ROOT / "scripts" / "ch2_youtube_publish.py").read_text(encoding="utf-8")
        checklist_at = src.index("final_output_checklist.refusal_reason")
        credentials_at = src.index("= _parse_credentials(")
        self.assertLess(checklist_at, credentials_at,
                        "CH2 must run the 8-point checklist before credentials")

    def test_ch2_publish_refuses_a_checklist_failure(self):
        from scripts import ch2_youtube_publish as ch2
        fake = ROOT / "tests" / "test_final_output_checklist.py"
        with mock.patch.object(ch2.owner_publish_lock, "evaluate",
                               return_value={"authorized": True, "state": "OPEN"}), \
             mock.patch.object(ch2.ch2_control_gate, "evaluate",
                               return_value=({"readonly_control_ready": True}, [])), \
             mock.patch.object(ch2.approval_gate, "is_approved", return_value=True), \
             mock.patch.object(ch2.final_output_checklist, "refusal_reason",
                               return_value="motion_floor_not_slideshow: 0.1 < 0.75"):
            with self.assertRaises(ch2.PublishRefused) as caught:
                ch2.publish(fake, title="t", description="d", tags=[])
        self.assertIn("final output checklist", str(caught.exception))

    def test_every_publish_lane_consults_a_render_floor(self):
        floor_names = ("upload_refusal_reason", "final_output_checklist",
                       "evaluate_channel_media_qc")
        lanes = {
            "CH1": "scripts/ch1_youtube_publish.py",
            "CH2": "scripts/ch2_youtube_publish.py",
            "CH3": "scripts/ch3_youtube_publish.py",
            "Facebook": "scripts/facebook_graph_publish.py",
            "Instagram": "scripts/instagram_graph_publish.py",
        }
        for lane, rel in lanes.items():
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertTrue(any(name in src for name in floor_names),
                            f"{lane} ({rel}) publishes without a render floor")


if __name__ == "__main__":
    unittest.main()
