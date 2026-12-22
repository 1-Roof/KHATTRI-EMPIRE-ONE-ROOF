"""One video is sent once, and only to the expected channel.

Every publisher runs against a fake internet that counts the videos that really
appear on a channel. No request leaves this process.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_publish_guard as guard_tests  # noqa: E402

from scripts import (  # noqa: E402
    ch1_daily_autopilot,
    ch1_telegram_publish_gate,
    ch1_youtube_publish,
    ch2_youtube_publish,
    ch3_youtube_publish,
    facebook_graph_publish,
    instagram_graph_publish,
    owner_publish_lock,
    publish_guard,
)

MINE, LANES, CHANNEL_ENV = guard_tests.MINE, guard_tests.LANES, guard_tests.CHANNEL_ENV
YOUTUBE = tuple(CHANNEL_ENV)
PUBLISH_CH1 = ch1_youtube_publish.publish  # the queue test patches the name


class LaneCase(guard_tests.Case):
    def setUp(self):
        super().setUp()
        self.start(mock.patch.object(owner_publish_lock, "evaluate",
                                     return_value={"authorized": True, "state": "TEST", "reason": ""}))

    def send(self, lane, *, script="First script", render=b"render-1"):
        """Run one lane's real publish code. Only its content gates are stubbed."""
        video = self.dir / "video.mp4"
        video.write_bytes(render)
        ok = mock.patch.object
        with contextlib.ExitStack() as stack, contextlib.redirect_stderr(io.StringIO()):
            if lane == "ch1":
                pub = ch1_youtube_publish
                video.with_suffix(".draft.json").write_text(
                    json.dumps({"voice_id": "v", "narration": script}))
                for patch in (
                    ok(pub, "upload_refusal_reason", return_value=None),
                    ok(pub, "_speech_content_report", return_value={"ok": True}),
                    ok(pub.ch1_control_gate, "evaluate", return_value=({"readonly_control_ready": True}, [])),
                    ok(pub.approval_gate, "is_approved", return_value=True),
                    ok(pub.approval_gate, "mark_consumed"),
                    ok(pub.voice_theme_heal, "verify_voice_render"),
                    mock.patch("scripts.ch1_voiceover.is_bucket_voice", return_value=True),
                    mock.patch("scripts.ch1_voiceover.already_published", return_value=None),
                    mock.patch("scripts.ch1_voiceover.already_published_phrase", return_value=None),
                    mock.patch("scripts.ch1_voiceover.record_published"),
                ):
                    stack.enter_context(patch)
                return PUBLISH_CH1(video, title="T", description="d", tags=[])
            if lane == "ch2":
                pub = ch2_youtube_publish
                for patch in (
                    ok(pub.ch2_control_gate, "evaluate", return_value=({"readonly_control_ready": True}, [])),
                    ok(pub.approval_gate, "is_approved", return_value=True),
                    ok(pub.approval_gate, "mark_consumed"),
                    ok(pub.final_output_checklist, "refusal_reason", return_value=None),
                ):
                    stack.enter_context(patch)
                return pub.publish(video, title=script, description="d", tags=[])
            if lane == "ch3":
                pub = ch3_youtube_publish
                draft = {"topic_id": script, "caption_seo": {
                    "seo_title": "T", "caption": script, "search_terms": ["a"]}}
                digest = pub.sha256_file(video)
                stack.enter_context(ok(pub, "check_preflight",
                                       return_value={"draft": draft, "video_sha256": digest}))
                stack.enter_context(ok(pub, "_send_telegram_fyi"))
                stack.enter_context(mock.patch(
                    "scripts.channel_thumbnail_toolkit.pick_strong_frame", side_effect=RuntimeError))
                with contextlib.redirect_stdout(io.StringIO()):
                    return pub._publish_video_core(Path("d"), video, require_strict_qc=False)
            if lane == "instagram":
                pub = instagram_graph_publish
                draft_path = self.dir / "draft.json"
                draft_path.write_text(json.dumps(
                    {"topic_id": script, "caption": script, "disclosed_as_ai": True}))
                for patch in (
                    ok(pub.instagram_readiness_gate, "evaluate", return_value={"ok": True}),
                    ok(pub.instagram_quality_gate, "evaluate_asset", return_value={"ok": True}),
                    ok(pub, "validate_caption_seo_package", return_value={"ok": True}),
                    ok(pub.telegram_render_dedup, "check_render_eligibility", return_value={"ok": True}),
                    ok(pub, "_send_telegram_fyi"),
                ):
                    stack.enter_context(patch)
                return pub.publish_reel(draft_path, video, root=self.dir, require_strict_qc=False)
            pub = facebook_graph_publish
            digest = pub.sha256_file(video)
            row = {"variant": {"rendered_video_sha256": digest}}
            seo = {"profile_id": "p", "source_sha256": "s", "search_terms": [], "hashtags": []}
            for patch in (
                ok(pub.facebook_readiness_gate, "evaluate", return_value={}),
                ok(pub.facebook_crosspost_engine, "build_manifest", return_value={"eligible_count": 1}),
                ok(pub, "_owner_page_binding_approved", return_value=True),
                ok(pub, "_select_publish_variant", return_value=(row, video, "m")),
                ok(pub, "_upload_metadata", return_value=("T", script, seo)),
                ok(pub.telegram_render_dedup, "load_state", return_value={}),
                ok(pub.telegram_render_dedup, "record_sent_render"),
                ok(pub, "_send_telegram_fyi"),
            ):
                stack.enter_context(patch)
            return pub.publish_video(root=self.dir, require_strict_qc=False)

    def try_send(self, lane, **kwargs):
        """Like a workflow run: whatever goes wrong, the next run still starts."""
        try:
            return self.send(lane, **kwargs)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            return exc


class SentOnceTests(LaneCase):
    def test_a_normal_upload_is_recorded_before_and_after(self):
        for lane in self.each():
            self.assertTrue(self.send(lane)["ok"])
            self.assertEqual(self.net.on_channel, [MINE])
            self.assertEqual(self.states(lane), {"SENT"})

    def test_a_video_whose_outcome_is_unclear_is_not_sent_again(self):
        for final in ("lost", "http500", "garbage", "no-id"):
            for lane in self.each():
                with self.subTest(final=final):
                    self.net.final = final
                    self.assertIsInstance(self.try_send(lane), Exception)
                    self.assertEqual(self.states(lane), {"UNKNOWN"})
                    self.net.final = None
                    self.new_runner()
                    self.assertIsInstance(self.try_send(lane), publish_guard.AlreadySent)
                    self.assertEqual(len(self.net.on_channel), 1)

    def test_a_new_render_of_the_same_script_is_not_sent_again(self):
        for lane in self.each():
            self.net.final = "lost"
            self.try_send(lane)
            self.net.final = None
            self.new_runner()
            self.assertIsInstance(self.try_send(lane, render=b"render-2"), publish_guard.AlreadySent)
            self.assertEqual(len(self.net.on_channel), 1)

    def test_a_killed_job_leaves_a_record_that_blocks(self):
        for lane in self.each():
            self.net.final = "killed"
            # A killed process never gets to record an outcome.
            with mock.patch.object(publish_guard.Attempt, "__exit__", return_value=None):
                self.assertIsInstance(self.try_send(lane), SystemExit)
            self.assertEqual(self.states(lane), {"SENDING"})
            self.net.final = None
            self.new_runner()
            self.assertIsInstance(self.try_send(lane), publish_guard.AlreadySent)
            self.assertEqual(len(self.net.on_channel), 1)

    def test_a_clear_rejection_may_be_tried_again(self):
        for lane in self.each():
            self.net.final = (400, '{"error": {"code": 100, "message": "bad title"}}')
            self.assertIsInstance(self.try_send(lane), Exception)
            self.assertEqual(self.states(lane), {"NOT_SENT"})
            self.net.final = None
            self.assertTrue(self.send(lane)["ok"])
            self.assertEqual(len(self.net.on_channel), 1)

    def test_meta_temporary_faults_are_not_a_rejection(self):
        # The flag sits past the 400 characters that error messages keep.
        body = json.dumps({"error": {"message": "x" * 500, "code": 2, "is_transient": True}})
        for lane in self.each(("instagram", "facebook")):
            self.net.final = (400, body)
            self.try_send(lane)
            self.assertEqual(self.states(lane), {"UNKNOWN"})

    def test_nothing_is_sent_when_the_record_cannot_be_saved(self):
        for lane in self.each():
            self.net.github_down = True
            self.assertIsInstance(self.try_send(lane), publish_guard.PublishRefused)
            self.assertEqual((self.net.on_channel, self.net.sessions), ([], 0))
        for lane in self.each():
            with mock.patch.dict(os.environ, {"GH_TOKEN": ""}):
                self.assertIsInstance(self.try_send(lane), publish_guard.PublishRefused)
            self.assertEqual(self.net.on_channel, [])

    def test_a_repeated_topic_is_allowed_only_where_it_is_planned(self):
        for lane in self.each():
            self.send(lane)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "run-2"}):
                later = self.try_send(lane, render=b"render-2")
            if lane in ("ch1", "ch3"):
                self.assertIsInstance(later, publish_guard.AlreadySent)
            else:
                self.assertTrue(later["ok"])

    def test_a_rerun_of_the_same_workflow_run_never_posts_twice(self):
        for lane in self.each():
            self.send(lane)
            self.assertIsInstance(self.try_send(lane, render=b"render-2"), publish_guard.AlreadySent)

    def test_the_record_holds_no_provider_text(self):
        for lane in self.each():
            self.net.final = (400, '{"error": {"code": 100, "message": "SECRET"}}')
            self.try_send(lane)
            self.assertNotIn("SECRET", json.dumps(self.net.files))


class WrongChannelTests(LaneCase):
    def test_a_token_for_another_channel_uploads_nothing(self):
        for lane in self.each(YOUTUBE):
            self.net.channel = "UC_someone_else"
            result = self.try_send(lane)
            self.assertIsInstance(result, publish_guard.PublishRefused)
            self.assertIn("wrong channel", str(result))
            self.assertEqual((self.net.on_channel, self.net.sessions, self.net.files), ([], 0, {}))

    def test_a_missing_expected_id_uploads_nothing(self):
        for lane in self.each(YOUTUBE):
            with mock.patch.dict(os.environ, {CHANNEL_ENV[lane]: " "}):
                result = self.try_send(lane)
            self.assertIn(f"{CHANNEL_ENV[lane]} is not set", str(result))
            self.assertEqual((self.net.on_channel, self.net.sessions), ([], 0))


class Ch1QueueTests(LaneCase):
    def run_queue(self):
        gate = ch1_telegram_publish_gate
        auto = ch1_daily_autopilot
        entry = {"video_path": str(self.dir / "video.mp4"), "title": "T", "description": "d", "tags": []}
        with contextlib.ExitStack() as stack:
            for patch in (
                mock.patch.object(auto, "_load_manifest", return_value={"pending": {"a" * 64: entry}}),
                mock.patch.object(auto, "_valid_manifest_visible", return_value=True),
                mock.patch.object(auto, "_save_manifest"),
                mock.patch.object(gate, "is_published", return_value=False),
                mock.patch.object(gate, "is_approved", return_value=True),
                mock.patch.object(gate, "auto_approve_enabled", return_value=False),
                mock.patch.object(auto, "_draft_source_variety", return_value={"ok": True}),
                mock.patch.object(auto, "_scene_variety_failure", return_value={}),
                mock.patch.object(auto, "_edit_verdict_evidence", return_value={"ok": True}),
                mock.patch.object(auto.voice_theme_heal, "verify_voice_render"),
                mock.patch.object(auto, "_anchor_style_failure", return_value=None),
                mock.patch.object(auto.publish_quota, "remaining_today", return_value=5),
                mock.patch.object(auto.publish_quota, "record_upload"),
                mock.patch.object(auto.publisher, "publish", side_effect=lambda *a, **k: self.send("ch1")),
            ):
                stack.enter_context(patch)
            with contextlib.redirect_stdout(io.StringIO()):
                return auto.publish_approved()

    def test_the_poller_reports_an_open_outcome_once_and_then_waits(self):
        self.net.final = "lost"
        first = self.run_queue()
        self.assertEqual((first["ok"], len(first["failed"])), (False, 1))
        self.assertEqual(self.net.on_channel, [MINE])
        self.net.final = None
        for _ in range(3):
            later = self.run_queue()
            self.assertEqual((later["ok"], len(later["outcome_unknown"])), (True, 1))
            shown = io.StringIO()
            with contextlib.redirect_stdout(shown):
                ch1_daily_autopilot._emit_verdict_annotation(later)
            self.assertIn("outcome_unknown=1", shown.getvalue())
        self.assertEqual(len(self.net.on_channel), 1)


class WorkflowCommandTests(unittest.TestCase):
    def test_every_publish_command_in_the_workflows_is_accepted_by_its_script(self):
        """An option the script does not know ends the step before anything is published."""
        publishers = {
            "ch3_youtube_publish": (ch3_youtube_publish, "publish_video"),
            "instagram_graph_publish": (instagram_graph_publish, "publish_reel"),
            "facebook_graph_publish": (facebook_graph_publish, "publish_video"),
        }
        folder = Path(__file__).resolve().parents[1] / ".github" / "workflows"
        seen = []
        for path in sorted(folder.glob("*-daily-produce.yml")):
            for name, options in re.findall(
                r"^ +python3 scripts/(\w+_publish)\.py([^>\n]*)", path.read_text(encoding="utf-8"), re.M
            ):
                module, function = publishers[name]
                with self.subTest(command=name + options), \
                        mock.patch.object(module, function, return_value={"ok": True}) as publish, \
                        mock.patch.object(module, "verify_credentials", return_value={}, create=True), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(module.main(shlex.split(options)), 0)
                    self.assertEqual(publish.call_args.kwargs["dry_run"], "--dry-run" in options)
                seen.append((name, "--dry-run" in options))
        self.assertEqual(sorted(seen), sorted((n, dry) for n in publishers for dry in (True, False)))


if __name__ == "__main__":
    unittest.main()
