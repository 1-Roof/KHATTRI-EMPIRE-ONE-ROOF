from __future__ import annotations

import base64
import json
import math
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts import (
    instagram_content_pipeline,
    instagram_graph_publish,
    instagram_quality_gate,
    instagram_readiness_gate,
    viral_caption_seo_framework,
)

ROOT = Path(__file__).resolve().parents[1]


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _owner_open():
    """Open the owner lock for cases about a different gate.

    The shipped LOCKED state is pinned by tests/test_owner_publish_lock.py;
    without this every case here would stop at the lock instead of testing the
    caption/SEO or resumable-upload behaviour it is named for.
    """
    from scripts import owner_publish_lock
    return patch.object(
        owner_publish_lock, "evaluate",
        return_value={"authorized": True, "state": "OWNER_AUTHORIZED", "reason": None},
    )


class InstagramCinemaAndResumableTests(unittest.TestCase):
    def test_topic_bank_entries_all_pass_instagram_quality_gate(self) -> None:
        bank = json.loads((ROOT / "config" / "instagram-topic-bank.json").read_text(encoding="utf-8"))
        topics = bank.get("topics") or []
        self.assertGreaterEqual(len(topics), 8)
        for topic in topics:
            caption_seo = viral_caption_seo_framework.build_caption_seo(
                "Instagram",
                title=topic.get("title") or topic["id"],
                hook=topic.get("hook") or "",
                caption=topic["caption"],
            )
            asset = {
                "slot_id": f"TEST-{topic['id']}",
                "topic_id": topic["id"],
                "draft_placeholder": False,
                "disclosed_as_ai": True,
                "caption": caption_seo["caption"],
                "caption_seo": caption_seo,
                "shots": topic["shots"],
            }
            qc = instagram_quality_gate.evaluate_asset(asset)
            self.assertTrue(qc["ok"], f"{topic['id']} failed QC: {qc['failures']}")

    def test_nostalgia_pov_draft_has_original_style_and_search_package(self) -> None:
        result = instagram_content_pipeline.build_daily_production_draft(
            topic_id="ig-nostalgia-pov-01",
            advance_rotation=False,
        )
        self.assertIsNotNone(result)
        asset = result["asset"]
        self.assertTrue(result["qc"]["ok"], result["qc"])
        self.assertEqual(asset["visual_theme"], "nostalgia_golden_hour")
        self.assertEqual(asset["render_profile"], "nostalgia_pov")
        self.assertEqual(asset["render_pacing"], "slow_dreamy")
        self.assertEqual(asset["seconds_per_shot"], 5.2)
        self.assertEqual(asset["music_style"], "soft_piano_lofi")
        self.assertEqual(asset["voiceover_mode"], "music_only")
        self.assertFalse(asset["show_captions"])
        self.assertTrue(asset["title_card_only"])
        self.assertEqual(asset["title_card"], "THOSE QUIET DAYS")
        self.assertEqual(len(asset["title_card"].splitlines()), 1)
        self.assertEqual(asset["rights_clearance"], "not_assessed")
        self.assertIn("mood-only inspiration", asset["creative_guardrail"])

        seo = asset["caption_seo"]
        self.assertGreaterEqual(len(seo["search_terms"]), 20)
        self.assertLessEqual(len(seo["search_terms"]), 25)
        self.assertEqual(seo["primary_keyword"], "nostalgia POV")
        self.assertEqual(
            [tag.casefold() for tag in seo["hashtags"][:4]],
            ["#ai", "#nostalgia", "#pov", "#memories"],
        )
        self.assertTrue(all(tag in asset["caption"] for tag in ("#ai", "#nostalgia", "#pov", "#memories")))
        self.assertFalse(seo["publish_authorized"])
        self.assertTrue(seo["review_required"])
        self.assertTrue(all("Original" in shot["image_prompt"] for shot in asset["shots"]))

    def test_nostalgia_pov_renders_music_only_with_one_title_card(self) -> None:
        from scripts import instagram_asset_render_engine

        if instagram_asset_render_engine._ffmpeg_exe() is None:
            self.skipTest("ffmpeg is unavailable")
        result = instagram_content_pipeline.build_daily_production_draft(
            topic_id="ig-nostalgia-pov-01",
            advance_rotation=False,
        )
        self.assertIsNotNone(result)
        asset = result["asset"]
        frame_calls: list[dict] = []
        original_frame = instagram_asset_render_engine._render_cinema_frame

        def capture_frame(**kwargs):
            frame_calls.append(kwargs)
            return original_frame(**kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "ig-reel-playbook.json").write_text(
                (ROOT / "config" / "ig-reel-playbook.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            output = root / "nostalgia-preview.mp4"
            windows = [(i * 5.2, (i + 1) * 5.2) for i in range(len(asset["shots"]))]
            with (
                patch.object(instagram_asset_render_engine, "_synthesize_reel_audio", return_value=(None, windows, False, "none")),
                patch.object(instagram_asset_render_engine, "_render_cinema_frame", side_effect=capture_frame),
            ):
                rendered = instagram_asset_render_engine.render_cinema_reel(
                    asset,
                    output,
                    root=root,
                    width=160,
                    height=284,
                    fps=2,
                    enable_tts=True,
                )
            self.assertTrue(rendered["ok"], rendered)
            self.assertTrue(output.is_file())
            self.assertFalse(rendered["used_tts"])
            self.assertEqual(rendered["voiceover_mode"], "music_only")
            self.assertEqual(rendered["music_style"], "soft_piano_lofi")
            self.assertEqual(rendered["render_pacing"], "slow_dreamy")
            self.assertTrue(rendered["title_card_only"])
            self.assertGreaterEqual(rendered["duration_seconds"], 25.0)
            self.assertTrue(frame_calls)
            self.assertEqual(frame_calls[0]["on_screen"], asset["title_card"])
            self.assertTrue(frame_calls[0]["one_line_title"])
            self.assertFalse(frame_calls[0]["show_captions"])
            later_shots = [call for call in frame_calls if call["shot_index"] > 0]
            self.assertTrue(later_shots)
            self.assertTrue(all(call["on_screen"] == "" for call in later_shots))
            self.assertTrue(all(not call["one_line_title"] for call in later_shots))
            self.assertTrue(all(call["motion_style"] == "slow_dreamy" for call in frame_calls))

    def test_reel_uses_configured_three_second_text_cards_and_safe_zones(self) -> None:
        from scripts import instagram_asset_render_engine

        if instagram_asset_render_engine._ffmpeg_exe() is None:
            self.skipTest("ffmpeg is unavailable")
        frame_calls: list[dict] = []
        original_frame = instagram_asset_render_engine._render_cinema_frame

        def capture_frame(**kwargs):
            frame_calls.append(kwargs)
            return original_frame(**kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "ig-reel-playbook.json").write_text(
                (ROOT / "config" / "ig-reel-playbook.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            draft = {
                "slot_id": "IG-TEXT-CARD-TEST",
                "topic_id": "ig-text-card-test",
                "show_captions": False,
                "voiceover_mode": "music_only",
                "shots": [{
                    "shot_id": 1,
                    "beat": "hook",
                    "on_screen": "BUILD A BETTER REEL",
                    "caption": "Build a clearer visual story.",
                }],
            }
            output = root / "card-preview.mp4"
            with (
                patch.object(instagram_asset_render_engine, "_synthesize_reel_audio", return_value=(None, [(0.0, 4.0)], False, "none")),
                patch.object(instagram_asset_render_engine, "_render_cinema_frame", side_effect=capture_frame),
            ):
                rendered = instagram_asset_render_engine.render_cinema_reel(
                    draft,
                    output,
                    root=root,
                    width=160,
                    height=284,
                    fps=1,
                    enable_tts=False,
                    seconds_per_shot=4.0,
                )
                output_exists = output.is_file()

        self.assertTrue(rendered["ok"], rendered)
        self.assertTrue(output_exists)
        self.assertTrue(rendered["design_cards_enabled"])
        self.assertEqual(rendered["design_card_duration_seconds"], 3.0)
        self.assertEqual(rendered["design_card_color_source"], "derived_from_visual_theme")
        self.assertEqual([call["card_label"] for call in frame_calls], ["HOOK", "HOOK", "HOOK", ""])
        self.assertEqual([call["on_screen"] for call in frame_calls], ["BUILD A BETTER REEL"] * 3 + [""])
        self.assertTrue(all(call["text_card_style"]["safe_zone_percent"] == {"horizontal_margin": 7.0, "top": 16.0, "bottom": 46.0} for call in frame_calls))
        self.assertFalse(rendered["authorizes_publish"])

    def test_studio_unavailable_stops_render_instead_of_zoom_pan_fallback(self) -> None:
        """Owner rule (2026-12-16): IG reels must never fall back to zoom-pan
        or stills slideshow — missing animation capability stops the render."""
        from scripts import instagram_asset_render_engine

        if instagram_asset_render_engine._ffmpeg_exe() is None:
            self.skipTest("ffmpeg is unavailable")
        result = instagram_content_pipeline.build_daily_production_draft(
            topic_id="ig-ban-fallback-01",
            advance_rotation=False,
        )
        self.assertIsNotNone(result)
        asset = result["asset"]
        windows = [(i * 5.2, (i + 1) * 5.2) for i in range(len(asset["shots"]))]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "ig-reel-playbook.json").write_text(
                (ROOT / "config" / "ig-reel-playbook.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with (
                patch.object(instagram_asset_render_engine, "_synthesize_reel_audio", return_value=(None, windows, False, "none")),
                patch.object(instagram_asset_render_engine, "_ig_studio_mod", return_value=None),
            ):
                rendered = instagram_asset_render_engine.render_cinema_reel(
                    asset,
                    root / "stopped.mp4",
                    root=root,
                    width=160,
                    height=284,
                    fps=2,
                )
        self.assertFalse(rendered["ok"])
        self.assertIn("zoom-pan fallback banned", rendered["reason"])
        self.assertIs(rendered["authorizes_publish"], False)

    def test_keyframe_frame_without_studio_raises_instead_of_zoom_pan(self) -> None:
        """The per-frame keyframe path may never silently zoom-pan a still."""
        from PIL import Image

        from scripts import instagram_asset_render_engine

        with patch.object(instagram_asset_render_engine, "_ig_studio_mod", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                instagram_asset_render_engine._render_cinema_frame(
                    width=64,
                    height=64,
                    theme_name="cyber_gold",
                    shot_index=1,
                    shot_total=1,
                    shot_progress=0.5,
                    global_progress=0.5,
                    on_screen="",
                    caption="",
                    beat_label="",
                    energy=0.5,
                    keyframe_img=Image.new("RGB", (128, 128), (10, 10, 10)),
                )
        self.assertIn("zoom-pan keyframe fallback banned", str(ctx.exception))

    def test_daily_production_draft_rotates_and_wraps_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "state").mkdir()
            (root / "config" / "instagram-persona-strategy.json").write_text(
                (ROOT / "config" / "instagram-persona-strategy.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (root / "config" / "instagram-topic-bank.json").write_text(
                (ROOT / "config" / "instagram-topic-bank.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (root / "config" / "ig-reel-playbook.json").write_text(
                (ROOT / "config" / "ig-reel-playbook.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            seen: list[str] = []
            bank = json.loads((root / "config" / "instagram-topic-bank.json").read_text(encoding="utf-8"))
            overlay_rel = Path("config") / "instagram-memory-flix-topics.json"
            (root / overlay_rel).write_text((ROOT / overlay_rel).read_text(encoding="utf-8"), encoding="utf-8")
            overlay = json.loads((root / overlay_rel).read_text(encoding="utf-8"))
            bank_ids = {t["id"] for t in bank["topics"]}
            self.assertLessEqual(set(overlay["retired_topic_ids"]), bank_ids)
            active = (bank_ids | {t["id"] for t in overlay["topics"]}) - set(overlay["retired_topic_ids"])
            self.assertFalse([t for t in active if t.startswith("ig-ai-workflow")])
            self.assertIn("ig-healing-paperboat-01", active)
            total = len(active)
            for _ in range(total + 1):
                res = instagram_content_pipeline.build_daily_production_draft(root, advance_rotation=True)
                self.assertIsNotNone(res)
                self.assertTrue(res["qc"]["ok"], res["qc"])
                self.assertFalse(res["asset"]["draft_placeholder"])
                package = res["asset"]["caption_seo"]
                self.assertEqual(package["channel_id"], "Instagram")
                self.assertEqual(package["caption"], res["asset"]["caption"])
                self.assertTrue(package["search_terms"])
                seen.append(res["topic_id"])
            self.assertEqual(len(set(seen[:total])), total)
            self.assertEqual(seen[-1], seen[0])

    def test_resumable_upload_used_when_no_public_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft_path = root / "draft.json"
            video_path = root / "reel.mp4"
            caption_seo = viral_caption_seo_framework.build_caption_seo(
                "Instagram",
                title="Automated test reel",
                caption="Automated test reel built with disclosed AI tools.",
            )
            draft_path.write_text(
                json.dumps(
                    {
                        "slot_id": "IG-TEST-RESUMABLE",
                        "draft_placeholder": False,
                        "disclosed_as_ai": True,
                        "caption": caption_seo["caption"],
                        "caption_seo": caption_seo,
                        "shots": [{"beat": "hook", "on_screen": "A CLEANER CREATOR STORY", "caption": "A clearer, calmer visual story."}],
                    }
                ),
                encoding="utf-8",
            )
            video_path.write_bytes(b"fake-mp4-binary-payload-123456")

            calls: list[tuple[str, str]] = []

            def fake_urlopen(req, timeout=30):
                url = req.full_url if hasattr(req, "full_url") else str(req)
                method = req.get_method() if hasattr(req, "get_method") else "GET"
                calls.append((method, url))
                if url.endswith("/ig_123/media"):
                    body = req.data.decode("utf-8")
                    params = parse_qs(body)
                    self.assertEqual(params.get("caption"), [caption_seo["caption"]])
                    self.assertIn("upload_type=resumable", body)
                    self.assertNotIn("video_url=", body)
                    return _FakeResponse({"id": "cont_999"})
                if "rupload.facebook.com/ig-api-upload/v21.0/cont_999" in url:
                    self.assertEqual(req.headers.get("Authorization"), "OAuth tok_abc")
                    self.assertEqual(req.headers.get("Offset"), "0")
                    return _FakeResponse({"success": True})
                if "cont_999?fields=status_code" in url:
                    return _FakeResponse({"status_code": "FINISHED"})
                if url.endswith("/ig_123/media_publish"):
                    return _FakeResponse({"id": "media_777"})
                raise AssertionError(f"Unexpected URL: {url}")

            # Populate real Instagram readiness artifacts in tmp root so real instagram_readiness_gate.evaluate passes unmocked
            (root / "config").mkdir()
            (root / "config" / "instagram-persona-strategy.json").write_text(
                (ROOT / "config" / "instagram-persona-strategy.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (root / "scripts").mkdir()
            for sname in ("instagram_content_pipeline.py", "instagram_posting_automation.py", "instagram_quality_gate.py"):
                (root / "scripts" / sname).write_text((ROOT / "scripts" / sname).read_text(encoding="utf-8"), encoding="utf-8")
            (root / "instagram" / "production").mkdir(parents=True)
            # The readiness gate refuses a manifest whose declared render or draft
            # is absent, so this fixture materializes the files the manifest
            # points at -- the assertions below are about resumable
            # transport, which is only reached once readiness honestly passes.
            manifest_doc = json.loads(
                (ROOT / "instagram" / "production" / "first-post-manifest.json").read_text(encoding="utf-8")
            )
            for key in ("video_path", "source_draft"):
                declared = root / manifest_doc[key]
                declared.parent.mkdir(parents=True, exist_ok=True)
                declared.write_bytes(b"rendered-ig-fixture")
            (root / "instagram" / "production" / "first-post-manifest.json").write_text(
                json.dumps(manifest_doc), encoding="utf-8"
            )

            records: list[dict] = []

            def fake_record_store(method, path, body=None):
                if method == "GET":
                    return None
                records.append(json.loads(base64.b64decode(body["content"])))
                return {"content": {"sha": "blob"}}

            with _owner_open(), patch.dict(
                os.environ,
                {
                    "IG_PUBLISH_AUTHORIZED": "true",
                    "IG_GRAPH_ACCESS_TOKEN": "tok_abc",
                    "IG_BUSINESS_ACCOUNT_ID": "ig_123",
                    "IG_VIDEO_PUBLIC_URL": "",
                },
                clear=False,
            ), patch("scripts.publish_guard._github", side_effect=fake_record_store), \
                 patch("scripts.instagram_graph_publish.urllib.request.urlopen", side_effect=fake_urlopen):
                res = instagram_graph_publish.publish_reel(
                    draft_path, video_path, dry_run=False, root=root, require_strict_qc=False
                )

            self.assertTrue(res["ok"])
            self.assertTrue(res["published"])
            self.assertEqual(res["media_id"], "media_777")
            self.assertEqual(res["upload_mode"], "resumable_binary")
            self.assertEqual(records[0]["state"], "SENDING")
            self.assertEqual((records[-1]["state"], records[-1]["provider_ref"]), ("SENT", "ig:media_777"))
            self.assertTrue(any(urlsplit(u).hostname == "rupload.facebook.com" for _, u in calls))

    def test_graph_publisher_refuses_drafts_without_the_caption_seo_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft_path = root / "draft.json"
            video_path = root / "reel.mp4"
            draft_path.write_text(
                json.dumps({
                    "slot_id": "IG-LEGACY-DRAFT",
                    "draft_placeholder": False,
                    "disclosed_as_ai": True,
                    "caption": "An original AI-generated visual story.",
                    "shots": [{"beat": "hook", "on_screen": "A CLEANER CREATOR STORY", "caption": "A clearer, calmer visual story."}],
                }),
                encoding="utf-8",
            )
            video_path.write_bytes(b"synthetic test video")
            with _owner_open(), patch.object(instagram_readiness_gate, "evaluate", return_value={"ok": True}):
                with self.assertRaisesRegex(
                    instagram_graph_publish.InstagramPublishRefused,
                    "caption/SEO package failed",
                ):
                    instagram_graph_publish.publish_reel(draft_path, video_path, root=root)

    def test_edition_progression_and_disjoint_director_modes(self) -> None:
        from scripts import ch3_asset_render_engine, instagram_asset_render_engine, instagram_content_pipeline

        # Zero visual overlap between IG luxury editorial and CH3 forensic documentary modes
        self.assertTrue(set(instagram_asset_render_engine.IG_DIRECTOR_MODES).isdisjoint(set(ch3_asset_render_engine.CH3_FORENSIC_MODES)))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "state").mkdir()
            for fname in ("instagram-persona-strategy.json", "instagram-topic-bank.json", "ig-reel-playbook.json"):
                (root / "config" / fname).write_text((ROOT / "config" / fname).read_text(encoding="utf-8"), encoding="utf-8")

            d1 = instagram_content_pipeline.build_daily_production_draft(root, advance_rotation=True)
            d2 = instagram_content_pipeline.build_daily_production_draft(root, advance_rotation=True)
            self.assertEqual(d1["asset"]["edition_index"], 1)
            self.assertEqual(d2["asset"]["edition_index"], 2)
            self.assertEqual(d1["asset"]["studio_brand"], "VELOCE DESK")


class IdentityMigrationAndRedLineTests(unittest.TestCase):
    """Owner red lines (2026-12-18) + identity migration fail-closed tests.

    The identity NAME is the owner's pick and lives only in
    scripts.instagram_quality_gate.ACTIVE_IDENTITY -- these tests assert the
    MACHINERY (migration, refusal, gates) against a patched test name, never
    a specific real name string, and pin the shipped pending fail-closed
    state while the owner's pick is outstanding.
    """

    def _approved(self):
        from unittest import mock
        from scripts.instagram_quality_gate import ACTIVE_IDENTITY
        return mock.patch.dict(
            ACTIVE_IDENTITY,
            {"owner_approved": True, "brand_name": "Test Brand Desk"})

    def _generated_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "state").mkdir()
            for fname in ("instagram-persona-strategy.json", "instagram-topic-bank.json", "ig-reel-playbook.json"):
                (root / "config").mkdir(exist_ok=True)
                (root / "config" / fname).write_text(
                    (ROOT / "config" / fname).read_text(encoding="utf-8"), encoding="utf-8")
            return instagram_content_pipeline.build_daily_production_draft(
                root, advance_rotation=True).get("asset")

    def test_shipped_state_carries_the_owner_pick_and_gate_stays_fail_closed_without_it(self):
        from unittest import mock
        from scripts.instagram_quality_gate import ACTIVE_IDENTITY, _active_brand
        from scripts.instagram_asset_render_engine import apply_active_identity
        # Shipped state now carries the owner's explicit pick (2026-12-19).
        self.assertIs(ACTIVE_IDENTITY.get("owner_approved"), True)
        self.assertEqual(ACTIVE_IDENTITY.get("brand_name"), "Memory Flix")
        self.assertEqual(_active_brand(), "Memory Flix")
        # The fail-closed machinery stays: without an approved name nothing
        # promotes, renders or publishes.
        with mock.patch.dict(ACTIVE_IDENTITY, {"owner_approved": False, "brand_name": ""}):
            with self.assertRaises(ValueError):
                apply_active_identity({"caption": "hello"})

    def test_migration_rebrands_and_leaves_no_cancelled_token(self):
        from scripts.instagram_asset_render_engine import apply_active_identity
        with self._approved():
            brand = "Test Brand Desk"
            draft = self._generated_draft()
            self.assertIn("veloce", json.dumps(draft).casefold())  # raw generator stamps it
            migrated = apply_active_identity(draft)
            # caption_seo.profile_id is a machine provenance stamp (which
            # SEO package built the copy) -- kept verbatim by design; every
            # real identity string is scrubbed.
            self.assertEqual(migrated["caption_seo"]["profile_id"],
                             draft["caption_seo"]["profile_id"])
            probe = json.loads(json.dumps(migrated))
            probe["caption_seo"]["profile_id"] = ""
            self.assertNotIn("veloce", json.dumps(probe).casefold())
            self.assertEqual(migrated["studio_brand"], brand.upper())
            self.assertIs(migrated["identity_bound"], True)
            cap = migrated["caption"]
            self.assertTrue(brand in cap or brand.replace(" ", "") in cap)

    def test_migration_refuses_when_a_cancelled_token_survives(self):
        from scripts.instagram_asset_render_engine import apply_active_identity
        with self._approved():
            draft = {"caption": "hello", "weird_key_Veloce_Ref": "x"}
            with self.assertRaises(ValueError):
                apply_active_identity(draft)

    def test_quality_gate_binds_identity_and_rejects_unmigrated_cancelled_draft(self):
        draft = self._generated_draft()
        raw = instagram_quality_gate.evaluate_asset(draft)
        self.assertTrue(raw["ok"], raw.get("failures"))  # generator self-QC contract (unbound)
        draft["identity_bound"] = True
        with self._approved():
            bound = instagram_quality_gate.evaluate_asset(draft)
        self.assertFalse(bound["ok"])
        self.assertTrue(any(f.startswith("cancelled_identity_token:") for f in bound["failures"]))
        self.assertTrue(any(f.startswith("unapproved_visual_branding:") for f in bound["failures"]))

    def test_quality_gate_rejects_banned_visual_fallback_keys(self):
        with self._approved():
            asset = {
                "draft_placeholder": False,
                "identity_bound": True,
                "caption": "Disclosed AI visual storydesk by Test Brand Desk.",
                "disclosed_as_ai": True,
                "studio_brand": "TEST BRAND DESK",
                "shots": [{"on_screen": "A CLEAN CREATOR STORY", "slideshow": True}],
            }
            report = instagram_quality_gate.evaluate_asset(asset)
        self.assertFalse(report["ok"])
        self.assertTrue(any(f.startswith("banned_visual_fallback_key:") for f in report["failures"]))

    def test_quality_gate_passes_the_migrated_identity_draft(self):
        from scripts.instagram_asset_render_engine import apply_active_identity
        with self._approved():
            migrated = apply_active_identity(self._generated_draft())
            report = instagram_quality_gate.evaluate_asset(migrated)
        self.assertTrue(report["ok"], report.get("failures"))


if __name__ == "__main__":
    unittest.main()


class PaintedReelRoutingTests(unittest.TestCase):
    TOPIC = "ig-healing-paperboat-01"

    def test_only_topics_with_painted_stills_reach_the_rotation(self):
        bank = json.loads((ROOT / "config" / "instagram-topic-bank.json").read_text(encoding="utf-8"))
        ids = [t["id"] for t in instagram_content_pipeline._rotation_topics(bank["topics"], ROOT)]
        self.assertIn(self.TOPIC, ids)
        for tid in ids:
            self.assertIsNotNone(ig_engine().painted_scenes_path(ROOT, tid), tid)

    def test_missing_still_or_odd_topic_id_is_not_ready(self):
        engine = ig_engine()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "instagram" / "production" / "keyframes" / "t1"
            folder.mkdir(parents=True)
            (folder / "scenes.json").write_text('[{"frame": "a.jpg", "hold": 1}]', encoding="utf-8")
            self.assertIsNone(engine.painted_scenes_path(root, "t1"))
            (folder / "a.jpg").write_bytes(b"x")
            self.assertIsNotNone(engine.painted_scenes_path(root, "t1"))
            self.assertIsNone(engine.painted_scenes_path(root, "../t1"))

    def test_painted_topic_uses_the_painted_engine_and_is_still_gated(self):
        from unittest import mock

        engine = ig_engine()
        draft = ROOT / "instagram" / "production" / "drafts" / "IG-DRAFT-001.json"
        with tempfile.TemporaryDirectory() as tmp:
            qc = mock.Mock()
            qc.evaluate_channel_media_qc.return_value = {"ok": False, "failures": ["x"]}
            gate = mock.Mock()
            gate.evaluate_asset.return_value = {"ok": True}
            pick = {"instagram_quality_gate.py": gate, "ch2_render_technical_qc.py": qc}
            with mock.patch.object(engine, "_load_sibling", side_effect=pick.__getitem__), \
                    mock.patch.object(engine, "render_painted_reel", return_value={"ok": True}) as painted, \
                    mock.patch.object(engine, "render_cinema_reel") as cinema:
                res = engine.produce_cinema_post(draft, out_video=Path(tmp) / "o.mp4", enable_tts=False)
        painted.assert_called_once()
        cinema.assert_not_called()
        self.assertEqual(res["reason"], "media_qc_failed")


class DialogueMixTests(unittest.TestCase):
    def test_every_painted_reel_moves_and_its_people_speak(self):
        from scripts.ig_framebyframe_engine import SPEAKERS

        for story in sorted((ROOT / "instagram/production/keyframes").glob("*/scenes.json")):
            scenes = json.loads(story.read_text(encoding="utf-8"))
            with self.subTest(story.parent.name):
                lines = [s["voice"] for s in scenes if s.get("voice")]
                self.assertGreaterEqual(len(lines), 2)
                self.assertTrue(all(v["speaker"] in SPEAKERS for v in lines))
                self.assertTrue(all(s.get("sway") for s in scenes), "a painting may not stand still")
                self.assertTrue(all((story.parent / s["frame"]).is_file() for s in scenes))

    def test_land_passes_the_window_and_the_people_stay(self):
        import importlib.util

        import numpy as np

        from scripts.ig_framebyframe_engine import SIZE, _Ride

        if importlib.util.find_spec("scipy") is None:
            self.skipTest("scipy is unavailable")
        frame = np.random.default_rng(1).uniform(0, 255, (SIZE[1], SIZE[0], 3)).astype(np.float32)
        frame[:, :600] = 90
        ride = _Ride({"panes": [[[700, 200], [1079, 200], [1079, 900], [700, 900]]],
                      "bands": [[0, 0], [400, 60], [650, 240]]}, frame)
        a, b = ride.paint(frame, 0), ride.paint(frame, 45)
        self.assertLess(np.abs(a[:, :600] - b[:, :600]).max(), 1)
        self.assertLess(np.abs(a[250:370, 720:1060] - b[250:370, 720:1060]).max(), 1, "the far sky stays")
        self.assertGreater(np.abs(a[700:850, 720:1060] - b[700:850, 720:1060]).mean(), 5, "near land moves")

    def test_scene_voice_clip_is_mixed_into_the_reel(self):
        import importlib.util
        import math
        import struct
        import wave

        from PIL import Image

        from scripts import instagram_asset_render_engine
        from scripts.ig_framebyframe_engine import render

        if instagram_asset_render_engine._ffmpeg_exe() is None:
            self.skipTest("ffmpeg is unavailable")
        if importlib.util.find_spec("scipy") is None:
            self.skipTest("scipy is unavailable (rain synth needs it)")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frames = []
            for name, color in (("a.jpg", (120, 80, 40)), ("b.jpg", (40, 60, 120))):
                path = root / name
                Image.new("RGB", (270, 480), color).save(path)
                frames.append(path)
            # A real tone, not silence: the engine measures the finished mix
            # and refuses to guess loudness for a silent one.
            voice = root / "v.wav"
            samples = [int(9000 * math.sin(2 * math.pi * 220 * i / 48000))
                       for i in range(48000 // 2)]
            with wave.open(str(voice), "wb") as fh:
                fh.setnchannels(1)
                fh.setsampwidth(2)
                fh.setframerate(48000)
                fh.writeframes(struct.pack("<%dh" % len(samples), *samples))
            out = root / "out.mp4"
            render(frames, [1.0, 1.0], False, out, [{"voice": "v.wav"}, {}])
            self.assertTrue(out.is_file() and out.stat().st_size > 50_000)

    def test_spoken_line_holds_the_pose_until_it_is_said(self):
        """A {"line", "speaker"} voice is recorded at render time and the pose waits for it."""
        import wave
        from unittest import mock
        from PIL import Image
        from scripts import ig_framebyframe_engine as engine

        said = []

        def fake_voice(line, speaker, out):
            said.append((line, speaker))
            tone = b"".join(struct.pack("<h", int(9000 * math.sin(i / 35))) for i in range(48000 * 2))
            with wave.open(str(out), "wb") as fh:
                fh.setnchannels(1)
                fh.setsampwidth(2)
                fh.setframerate(48000)
                fh.writeframes(tone)
            return "edge_tts:test"

        with tempfile.TemporaryDirectory() as tmp:
            frame = Path(tmp) / "a.jpg"
            Image.new("RGB", (270, 480), (120, 80, 40)).save(frame)
            out = Path(tmp) / "out.mp4"
            with mock.patch.object(engine, "_speak", side_effect=fake_voice):
                made = engine.render([frame], [0.5], False, out, [{"voice": {"line": "Chal meri naav", "speaker": "boy"}}])
            self.assertEqual(said, [("Chal meri naav", "boy")])
            self.assertGreaterEqual(made["duration_seconds"], 2.4)
            self.assertEqual(made["dialogue"], ["edge_tts:test"])
            self.assertEqual(list(Path(tmp).glob("_line*")), [])

    def test_no_voice_means_no_reel(self):
        """The owner wants dialogue in the scene: a missing voice stops the render."""
        from unittest import mock
        from scripts import ig_framebyframe_engine as engine

        class Dead:
            def __init__(self, *args, **kwargs):
                raise OSError("offline")

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {"edge_tts": mock.Mock(Communicate=Dead)}):
                with self.assertRaises(RuntimeError):
                    engine._speak("Arre", "man", Path(tmp) / "x.mp3")

    def test_boat_leaves_clean_water_behind_and_travels(self):
        import numpy as np
        from scripts import ig_framebyframe_engine as engine

        folder = ROOT / "instagram/production/keyframes/ig-healing-paperboat-01"
        scene = next(s for s in json.loads((folder / "scenes.json").read_text(encoding="utf-8")) if s["frame"] == "b2.jpg")
        boat = engine._Afloat(scene["float"], folder, scene["hold"])
        pose = np.asarray(engine._load(folder / "b2.jpg"), dtype=np.float32)
        clean = boat.clear(pose.copy())
        middle = (slice(1465, 1505), slice(600, 660))
        self.assertGreater(np.abs(clean[middle] - pose[middle]).mean(), 25, "the painted boat is still there")
        start = np.abs(boat.draw(clean.copy(), 0, 0) - clean).sum(axis=(1, 2))
        end = np.abs(boat.draw(clean.copy(), 10_000, 0) - clean).sum(axis=(1, 2))
        self.assertGreater(end.argmax() - start.argmax(), 40, "the boat did not travel")

    def test_sway_moves_one_spot_and_nothing_else(self):
        import numpy as np
        from scripts import ig_framebyframe_engine as engine

        rng = np.random.default_rng(1)
        frame = rng.uniform(0, 255, (engine.SIZE[1], engine.SIZE[0], 3)).astype(np.float32)
        moved = engine._sway(frame, 20, [[0.5, 0.5, 0.05, 4, 4, 3.0]])
        self.assertGreater(np.abs(moved - frame)[940:980, 520:560].mean(), 5)
        self.assertEqual(np.abs(moved - frame)[:600].max(), 0)
        self.assertEqual(np.abs(moved - frame)[:, :300].max(), 0)

    def test_every_painted_topic_speaks_inside_the_scene(self):

        for plan in sorted((ROOT / "instagram/production/keyframes").glob("*/scenes.json")):
            with self.subTest(plan.parent.name):
                spoken = [s for s in json.loads(plan.read_text(encoding="utf-8")) if s.get("voice")]
                self.assertGreaterEqual(len(spoken), 3)
                self.assertTrue(all(s.get("caption") for s in spoken), "a spoken line needs its caption")

    def test_no_text_tells_the_story_that_nobody_speaks(self):
        # Owner: no narration on Instagram. Written narration is narration too.
        for plan in sorted((ROOT / "instagram/production/keyframes").glob("*/scenes.json")):
            said = None
            for scene in json.loads(plan.read_text(encoding="utf-8")):
                said = scene["caption"] if scene.get("voice") else said
                with self.subTest(plan.parent.name, caption=scene.get("caption")):
                    self.assertIn(scene.get("caption"), (None, said))


def ig_engine():
    from scripts import instagram_asset_render_engine
    return instagram_asset_render_engine


class PatternLanguagePolicyPins(unittest.TestCase):
    """Owner's content-direction locks (2026-12-18): mixed pattern + smooth
    country-wise language policy."""

    def test_pattern_rotation_is_the_three_part_mix(self):
        from scripts.instagram_quality_gate import ACTIVE_IDENTITY
        rotation = ACTIVE_IDENTITY["pattern_rotation"]
        self.assertIn("nostalgia", rotation)
        self.assertIn("dark_emotional", rotation)
        self.assertIn("hybrid", rotation)
        self.assertGreaterEqual(rotation.count("nostalgia"), 2)

    def test_language_policy_is_english_first_smooth_and_country_aware(self):
        from scripts.instagram_quality_gate import ACTIVE_IDENTITY
        policy = ACTIVE_IDENTITY["language_policy"].lower()
        self.assertIn("english-first", policy)
        self.assertIn("country-wise", policy)
        self.assertIn("robotic", policy)
        self.assertIn("smooth", policy)

    def test_brand_assets_come_last_and_wait_for_owner(self):
        from scripts.instagram_quality_gate import ACTIVE_IDENTITY
        stage = ACTIVE_IDENTITY["brand_assets_stage"].lower()
        self.assertIn("final name", stage)
        self.assertIn("last", stage)
        self.assertIn("owner", stage)


class IgFps60Tests(unittest.TestCase):
    """Run 47: asli 60fps. render_cinema_reel draws every frame from
    continuous time, so fps=60 must be 60 distinct pictures per second."""

    def test_fps_resolution_order(self):
        import os
        from scripts import instagram_asset_render_engine as engine

        saved = os.environ.pop("IG_RENDER_FPS", None)
        try:
            self.assertEqual(engine._ig_resolve_fps(None), 24)
            self.assertEqual(engine._ig_resolve_fps(60), 60)
            self.assertEqual(engine._ig_resolve_fps(2), 2)  # existing tests use fps=1/2
            os.environ["IG_RENDER_FPS"] = "60"
            self.assertEqual(engine._ig_resolve_fps(None), 60)
            self.assertEqual(engine._ig_resolve_fps(30), 30)
            os.environ["IG_RENDER_FPS"] = "garbage"
            self.assertEqual(engine._ig_resolve_fps(None), 24)
        finally:
            if saved is None:
                os.environ.pop("IG_RENDER_FPS", None)
            else:
                os.environ["IG_RENDER_FPS"] = saved

    def test_cinema_reel_at_60fps_is_fully_distinct(self):
        import hashlib as _hashlib
        import re as _re
        import subprocess as _sp
        from scripts import instagram_asset_render_engine as engine

        if engine._ffmpeg_exe() is None:
            self.skipTest("ffmpeg is unavailable")
        result = instagram_content_pipeline.build_daily_production_draft(
            topic_id="ig-nostalgia-pov-01", advance_rotation=False,
        )
        self.assertIsNotNone(result)
        asset = dict(result["asset"])
        asset["shots"] = asset["shots"][:2]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "ig-reel-playbook.json").write_text(
                (ROOT / "config" / "ig-reel-playbook.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            output = root / "ig60.mp4"
            windows = [(0.0, 2.0), (2.0, 4.0)]
            with patch.object(engine, "_synthesize_reel_audio",
                              return_value=(None, windows, False, "none")):
                rendered = engine.render_cinema_reel(
                    asset, output, root=root, width=270, height=480,
                    fps=60, enable_tts=False, seconds_per_shot=2.0,
                )
            self.assertTrue(rendered["ok"], rendered)
            self.assertEqual(rendered["fps"], 60)
            self.assertEqual(rendered["frames"], 240)  # 4s x 60
            ffmpeg = engine._ffmpeg_exe()
            probe = _sp.run([ffmpeg, "-i", str(output)], capture_output=True, text=True, timeout=120)
            self.assertIn("60 fps", probe.stderr, probe.stderr[-400:])
            raw = _sp.run([ffmpeg, "-i", str(output), "-vf", "scale=90:160,format=gray",
                           "-f", "rawvideo", "-"], capture_output=True, timeout=300)
            fs = 90 * 160
            hashes = [_hashlib.sha256(raw.stdout[i * fs:(i + 1) * fs]).hexdigest()[:12]
                      for i in range(len(raw.stdout) // fs)]
            self.assertEqual(len(hashes), 240)
            distinct = sum(1 for a, b in zip(hashes, hashes[1:]) if a != b)
            self.assertGreaterEqual(distinct / (len(hashes) - 1), 0.95)
            self.assertIsNotNone(_re.search(r"\d+ fps", probe.stderr))
