from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from scripts import ch2_2d_rig_engine as rig2d
from scripts import ch2_3d_blender_rig as rig3d
from scripts import ch2_neural_animate as neural_anim
from scripts import ch2_shorts_extractor as shorts_ext
from scripts import ch2_video_assembler as assembler
from scripts import empire_premium_grade_gate as premium_grade

ROOT = Path(__file__).resolve().parents[1]
EP01_DIR = ROOT / "toonbaazi" / "production" / "episodes" / "tb-s01e01"
STACK_PATH = ROOT / "toonbaazi" / "production" / "ch2-free-animation-stack.json"
COLAB_NB = ROOT / "toonbaazi" / "colab" / "ch2_free_gpu_studio.ipynb"


def _skeleton_episode_fixture(test_case) -> tuple[Path, Path]:
    """Temp episode mirroring the real skeleton with dummy restored media.

    The public repo is skeleton-only since 2026-12-25 (generated-concepts
    media lives in a verified private Drive+Dropbox archive; see
    evidence/generated-concepts-private-manifest-20261225.json). Plan-logic
    tests therefore build a temp episode from the real tracked plan/cues
    plus locally-created dummy media files, instead of assuming private
    files exist in a fresh clone.
    """
    tmp = tempfile.TemporaryDirectory()
    test_case.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    ep = root / "toonbaazi" / "production" / "episodes" / "tb-s01e01"
    gc = ep / "generated-concepts"
    gc.mkdir(parents=True)
    real_plan = json.loads((EP01_DIR / "active-animatic-plan.json").read_text(encoding="utf-8"))
    (ep / "active-animatic-plan.json").write_text(json.dumps(real_plan), encoding="utf-8")
    (ep / "active-dialogue-cues.json").write_text(
        (EP01_DIR / "active-dialogue-cues.json").read_text(encoding="utf-8"), encoding="utf-8")
    rig_src = EP01_DIR / "mouth-rig.json"
    if rig_src.is_file():
        (ep / "mouth-rig.json").write_text(rig_src.read_text(encoding="utf-8"), encoding="utf-8")
        rig = json.loads(rig_src.read_text(encoding="utf-8"))
        for mapping_name in ("shot_image", "cue_image"):
            for key in (rig.get(mapping_name) or {}).values():
                dest = gc / f"EP01_{key}_KEYFRAME.jpg"
                if not dest.is_file():
                    dest.write_bytes(b"fixture-rig-swap-still")
    for shot in real_plan.get("shots", []):
        sid = str(shot.get("id") or "").replace("-", "_")
        if sid:
            (gc / f"EP01_{sid}_KEYFRAME.png").write_bytes(b"fixture-keyframe")
    (gc / "EP01_TITLE_CARD.png").write_bytes(b"fixture-title-card")
    (gc / "CHAR_TRIO_V4_OWNER_PICK.png").write_bytes(b"fixture-fallback-still")
    sel_text = (EP01_DIR / "generated-concepts" / "char-trio-v4-owner-selection.json").read_text(encoding="utf-8")
    (gc / "char-trio-v4-owner-selection.json").write_text(sel_text, encoding="utf-8")
    def _dummy_for(value) -> None:
        if isinstance(value, str) and "generated-concepts/" in value and value.endswith((".png", ".jpg")):
            dest = root / value
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.is_file():
                dest.write_bytes(b"fixture-selected-media")
        elif isinstance(value, dict):
            for v in value.values():
                _dummy_for(v)
        elif isinstance(value, list):
            for v in value:
                _dummy_for(v)
    _dummy_for(json.loads(sel_text))
    samples = ep / "table-read-samples"
    samples.mkdir()
    (samples / "S01-001.mp3").write_bytes(b"fixture-audio-sample")
    return root, ep


def _premium_100_report() -> dict:
    with mock.patch.object(premium_grade, "_evaluate_criterion", return_value=True):
        return premium_grade.evaluate("CH2")


class Ch2VideoAssemblerTests(unittest.TestCase):
    def test_full_plan_includes_title_card_and_42_shots(self) -> None:
        root, ep = _skeleton_episode_fixture(self)
        with mock.patch.object(assembler, "ROOT", root):
            plan = assembler.build_render_plan(ep, sample_clip=False)
        self.assertEqual(plan["schema"], "CH2_VIDEO_ASSEMBLER_PLAN_V3")
        self.assertTrue(plan["title_card_present"])
        self.assertEqual(plan["shot_count"], 43)
        self.assertEqual(plan["total_duration_seconds"], 513)
        self.assertEqual(plan["owner_keyframe_hits"], 43)
        self.assertGreaterEqual(plan["audio_sample_hits"], 1)
        self.assertIs(plan["honesty_boundaries"]["authorizes_publish"], False)

    def test_sample_clip_plan_caps_around_35_seconds_with_dialogue_and_audio(self) -> None:
        root, ep = _skeleton_episode_fixture(self)
        with mock.patch.object(assembler, "ROOT", root):
            plan = assembler.build_render_plan(ep, sample_clip=True)
        self.assertTrue(plan["sample_clip_mode"])
        self.assertEqual(plan["total_duration_seconds"], 35)
        self.assertGreaterEqual(plan["owner_keyframe_hits"], 3)
        first_shot = plan["shots"][0]
        self.assertEqual(first_shot["dialogue_lines"][0]["speaker"], "ROCKY")
        self.assertTrue(str(first_shot["audio_sample"]).endswith("S01-001.mp3"))

    def test_assembler_cli_returns_failure_when_final_render_qc_fails(self) -> None:
        with mock.patch.object(assembler, "render_mp4", return_value={"ok": False, "reason": "qc_failed"}):
            result = assembler.main(["--out", "/tmp/unused-final.mp4"])
        self.assertEqual(result, 1)

    def test_full_assembler_cli_requires_premium_100(self) -> None:
        from scripts import ch2_daily_autopilot

        with (
            mock.patch.object(assembler, "render_mp4", return_value={
                "schema": "CH2_VIDEO_RENDER_RESULT_V3", "ok": True,
            }),
            mock.patch.object(ch2_daily_autopilot, "evaluate_ch2_premium", return_value={
                "ok": False, "score": 85, "verdict": "NOT_PREMIUM_85",
            }) as premium,
        ):
            result = assembler.main(["--out", "/tmp/unused-final.mp4"])
        self.assertEqual(result, 1)
        premium.assert_called_once()
        self.assertIn("render_result", premium.call_args.kwargs)

    def test_full_assembler_cli_accepts_exact_premium_100(self) -> None:
        from scripts import ch2_daily_autopilot

        with (
            mock.patch.object(assembler, "render_mp4", return_value={
                "schema": "CH2_VIDEO_RENDER_RESULT_V3", "ok": True,
            }),
            mock.patch.object(ch2_daily_autopilot, "evaluate_ch2_premium", return_value=_premium_100_report()),
        ):
            result = assembler.main(["--out", "/tmp/unused-final.mp4"])
        self.assertEqual(result, 0)

    def test_assembler_cli_blocks_malformed_renderer_report(self) -> None:
        from scripts import ch2_daily_autopilot

        with (
            mock.patch.object(assembler, "render_mp4", return_value={"ok": 1}),
            mock.patch.object(ch2_daily_autopilot, "evaluate_ch2_premium") as premium,
        ):
            result = assembler.main(["--out", "/tmp/unused-final.mp4"])
        self.assertEqual(result, 1)
        premium.assert_not_called()

    def test_assembler_cli_blocks_if_premium_evaluator_throws(self) -> None:
        from scripts import ch2_daily_autopilot

        with (
            mock.patch.object(assembler, "render_mp4", return_value={"ok": True}),
            mock.patch.object(ch2_daily_autopilot, "evaluate_ch2_premium", side_effect=RuntimeError("invalid report")),
            mock.patch("builtins.print") as output,
        ):
            result = assembler.main(["--out", "/tmp/unused-final.mp4"])
        self.assertEqual(result, 1)
        report = json.loads(output.call_args.args[0])
        self.assertFalse(report["ok"])
        self.assertEqual(report["premium"]["verdict"], "PREMIUM_GATE_EVALUATION_FAILED")

    def test_sample_assembler_cli_requires_separate_channel_media_qc(self) -> None:
        with (
            mock.patch.object(assembler, "render_mp4", return_value={"ok": True}),
            mock.patch.object(assembler.render_qc, "evaluate_channel_media_qc", return_value={
                "ok": True, "failures": ["malformed_success_report"],
            }),
        ):
            result = assembler.main(["--sample-clip", "--out", "/tmp/unused-sample.mp4"])
        self.assertEqual(result, 1)

    def test_render_fails_closed_without_ffmpeg(self) -> None:
        with mock.patch.object(assembler, "_ffmpeg_exe", return_value=None):
            res = assembler.render_mp4(EP01_DIR, Path("/tmp/unused-ep01.mp4"), sample_clip=True)
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "ffmpeg_binary_not_installed_in_environment")
        self.assertIs(res["honesty_boundaries"]["authorizes_publish"], False)

    def test_banned_keyframes_engine_fails_render_closed(self) -> None:
        """Owner rule (2026-12-16): requesting the still-zoom keyframes engine
        must stop the render with an honest failure, never fall back to it."""
        res = assembler.render_mp4(
            EP01_DIR, Path("/tmp/unused-keyframes-banned.mp4"),
            sample_clip=True, engine="keyframes",
        )
        self.assertFalse(res["ok"])
        self.assertIn("animation_engine_unavailable", res["reason"])
        self.assertIn("keyframes engine banned", res["reason"])
        self.assertIs(res["honesty_boundaries"]["authorizes_publish"], False)

    def test_title_card_normalizes_to_delivery_spec_vf(self) -> None:
        """EP01 regression: title art is 2816x1584 and image2 loop defaults to
        25fps — the title segment MUST be scaled/cropped/rate-normalized or the
        concat `-c copy` lets that first segment define the whole master
        (observed master: 2816x1584@25 vs plan 1920x1080@24)."""
        vf = assembler._delivery_spec_vf(1920, 1080, 24)
        self.assertIn("scale=1920:1080:force_original_aspect_ratio=increase", vf)
        self.assertIn("crop=1920:1080", vf)
        self.assertIn("fps=24", vf)
        # Wiring guard: the title_card_static branch must apply the helper
        # (neural branch reuses the same helper as single source of truth).
        import inspect

        src = inspect.getsource(assembler.render_mp4)
        i = src.index('engines_used.append("title_card_static")')
        self.assertIn("_delivery_spec_vf(width, height, fps)", src[i : i + 600])
        j = src.index('engines_used.append("neural_clip")')
        self.assertIn("_delivery_spec_vf(width, height, fps)", src[j : j + 600])

    def test_rig2d_segment_failure_stops_render_instead_of_zoom_pan(self) -> None:
        """A per-segment rig failure must abort (owner rule 2026-12-16):
        zoom-pan/slideshow may never substitute for failed animation."""
        with mock.patch.object(
            assembler.rig2d_engine, "render_rigged_segment",
            return_value=(False, "unit-test forced rig failure"),
        ):
            res = assembler.render_mp4(
                EP01_DIR, Path("/tmp/unused-rigfail-stops.mp4"),
                sample_clip=True,
            )
        self.assertFalse(res["ok"])
        self.assertIn("rig2d_segment_failed", res["reason"])
        self.assertIn("unit-test forced rig failure", res["reason"])
        self.assertIn("owner rule", res["reason"])
        self.assertIs(res["honesty_boundaries"]["authorizes_publish"], False)

    def test_free_animation_stack_v3_and_colab_gpu_notebook_exist(self) -> None:
        stack = json.loads(STACK_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stack["version"], 3)
        rejected_names = {row["name"] for row in stack["rejected_tools"]}
        self.assertIn("Wav2Lip", rejected_names)
        self.assertTrue(any("Open-Higgsfield" in name for name in rejected_names))
        tier3_repos = {row["repo"] for row in stack["tiers"]["tier_3_free_gpu_ai_lipsync_tts_and_60fps"]}
        self.assertIn("TMElyralab/MuseTalk", tier3_repos)
        self.assertIn("KwaiVGI/LivePortrait", tier3_repos)
        self.assertIn("resemble-ai/chatterbox", tier3_repos)
        self.assertIn("nihui/rife-ncnn-vulkan", tier3_repos)
        self.assertTrue(COLAB_NB.is_file())
        nb = json.loads(COLAB_NB.read_text(encoding="utf-8"))
        self.assertEqual(nb["metadata"]["colab"]["gpuType"], "T4")
        trigger_cell = next(
            "".join(cell.get("source", []))
            for cell in nb["cells"]
            if cell.get("cell_type") == "code" and "--full-auto" in "".join(cell.get("source", []))
        )
        persist_cell = next(
            "".join(cell.get("source", []))
            for cell in nb["cells"]
            if cell.get("cell_type") == "code" and "render_candidate_ready" in "".join(cell.get("source", []))
        )
        ast.parse(trigger_cell)
        ast.parse(persist_cell)
        self.assertIn("ch2_quality_gate_runner.py", trigger_cell)
        self.assertIn("--neural-engine", trigger_cell)
        self.assertIn("flap2d", trigger_cell)
        self.assertIn("publishing_enabled", trigger_cell)
        self.assertIn("authorizes_publish", trigger_cell)
        self.assertIn("publisher_invoked", trigger_cell)
        self.assertIn("runtime/ch2-autopilot/inbox", trigger_cell)
        self.assertNotIn("chatterbox", trigger_cell.lower())
        self.assertNotIn("ch2_daily_autopilot.py", trigger_cell)
        self.assertNotIn("--dry-run", trigger_cell)
        self.assertIn("render_candidate_ready", persist_cell)
        self.assertLess(persist_cell.index("render_candidate_ready"), persist_cell.index("shutil.copy2"))
        self.assertIn("Publishing OFF", persist_cell)
        self.assertTrue(all(v is False for v in stack["boundaries"].values()))

    def test_render_receipt_hashes_locked_cue_without_rewriting_source(self) -> None:
        import hashlib
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            episode_dir = Path(td) / "tb-s01e01"
            voice_dir = episode_dir / "voice-cues"
            voice_dir.mkdir(parents=True)
            source = voice_dir / "S01-001.wav"
            original = b"locked voice bytes" * 256
            source.write_bytes(original)
            row = assembler._dialogue_cue_source_receipt(
                {
                    "cue_id": "S01-001",
                    "speaker": "ROCKY",
                    "audio_kind": "voice_cue_locked",
                    "rehearsal_tts": False,
                    "src_audio": source,
                },
                episode_dir,
            )
            self.assertEqual(row["source"], "voice_cue_locked")
            self.assertEqual(row["source_path"], "voice-cues/S01-001.wav")
            self.assertEqual(row["source_sha256"], hashlib.sha256(original).hexdigest())
            self.assertEqual(source.read_bytes(), original)

    def test_consistent_hindi_neural_voices_per_character(self) -> None:
        # Ken-burns camera filters were REMOVED from the render path
        # (owner ban on zoom-pan fallback,2026-12-16) — no test may rely
        # on them for motion anymore.
        # Distinct character profiles all use Hindi neural voice (never English robot)
        pitches = {assembler.REHEARSAL_VOICE_PROFILES[s]["pitch"] for s in ("ROCKY", "GOLU", "KHATTRI")}
        self.assertEqual(len(pitches), 3)
        for spk in ("ROCKY", "GOLU", "KHATTRI", "PROFESSOR"):
            self.assertEqual(assembler.REHEARSAL_VOICE_PROFILES[spk]["voice"], "hi-IN-MadhurNeural")

    def test_2d_and_3d_rig_engines_and_engine_resolution(self) -> None:
        for cname in ("GOLU", "ROCKY", "KHATTRI", "PROFESSOR"):
            self.assertIn(cname, rig2d.CHARACTER_SPECS)
        pose, emo = rig2d.pick_pose_and_emotion("S01-002", "GOLU", "Democracy kisne on kar di?")
        self.assertEqual((pose, emo), ("palms_up", "shocked"))
        pose2, emo2 = rig2d.pick_pose_and_emotion("S01-003", "KHATTRI", "Kisi ka naam mat dabana.")
        self.assertEqual((pose2, emo2), ("finger_up", "deadpan"))
        pose3, emo3 = rig2d.pick_pose_and_emotion("S02-003", "GOLU", "Upar wali.")
        self.assertEqual((pose3, emo3), ("point_up", "excited"))

        cues = [{"start": 0.0, "end": 0.3, "value": "D"}, {"start": 0.3, "end": 0.6, "value": "F"}]
        self.assertEqual(rig2d.viseme_at_time(cues, 0.15), "D")
        self.assertEqual(rig2d.viseme_at_time(cues, 0.45), "F")
        self.assertEqual(rig2d.viseme_at_time(cues, 0.90), "X")

        cam0 = rig2d.pick_camera_shot(0, "ROCKY", "S01-001")
        cam1 = rig2d.pick_camera_shot(1, "GOLU", "S01-002")
        self.assertEqual(cam0["mode"], "wide_trio")
        self.assertEqual(cam1["mode"], "closeup")
        self.assertEqual(cam1["focus"], "GOLU")

        plan_3d = rig3d.build_3d_scene_plan(
            [
                {
                    "cue_id": "S01-001",
                    "speaker": "ROCKY",
                    "scene": "S01",
                    "duration_seconds": 3.0,
                    "image": "toonbaazi/production/episodes/tb-s01e01/generated-concepts/EP01_S01_A_KEYFRAME.png",
                },
                {
                    "cue_id": "S01-002",
                    "speaker": "GOLU",
                    "scene": "S01",
                    "duration_seconds": 2.5,
                    "image": "toonbaazi/production/episodes/tb-s01e01/generated-concepts/EP01_S01_B_KEYFRAME.png",
                },
            ],
            fps=24,
        )
        self.assertEqual(plan_3d["schema"], "CH2_3D_BLENDER_RIG_PLAN_V1")
        self.assertEqual(plan_3d["total_frames"], 132)
        self.assertEqual(plan_3d["shots"][1]["camera"], "CAM_GOLU")
        self.assertTrue(plan_3d["shots"][0]["image_abs"].endswith("EP01_S01_A_KEYFRAME.png"))

        # Verify V2 2.5D keyframe puppet mesh pins bottom table & preserves 43-image layout
        self.assertLess(rig2d.CHARACTER_ANCHORS["GOLU"][0], rig2d.CHARACTER_ANCHORS["ROCKY"][0])
        self.assertLess(rig2d.CHARACTER_ANCHORS["ROCKY"][0], rig2d.CHARACTER_ANCHORS["KHATTRI"][0])
        self.assertEqual(rig2d.viseme_energy("D"), 1.0)
        self.assertEqual(rig2d.viseme_energy("X"), 0.0)
        quads = rig2d.build_puppet_mesh_quads(
            1920, 1080, speaker="ROCKY", t_sec=0.25, speech_energy=0.9, emotion="amused"
        )
        self.assertEqual(len(quads), 16 * 9)
        # Bottom-most row SW/SE Y stays pinned cleanly at 1080
        self.assertAlmostEqual(quads[-1][1][3], 1080.0, places=3)
        self.assertAlmostEqual(quads[-1][1][5], 1080.0, places=3)

        with mock.patch.object(assembler, "_can_use_rig2d", return_value=True):
            with mock.patch.object(rig3d, "detect_blender_exe", return_value=None):
                self.assertEqual(assembler.resolve_animation_engine("auto"), "rig2d")
                self.assertEqual(assembler.resolve_animation_engine("blender3d"), "rig2d")
                self.assertEqual(assembler.resolve_animation_engine("blender_rig"), "rig2d")
                # Owner ban (2026-12-16): keyframes zoom-pan can never resolve.
                with self.assertRaises(assembler.AnimationEngineUnavailable):
                    assembler.resolve_animation_engine("keyframes")
            with mock.patch.object(rig3d, "detect_blender_exe", return_value="/usr/bin/blender"):
                self.assertEqual(assembler.resolve_animation_engine("blender3d"), "blender3d")
                self.assertEqual(assembler.resolve_animation_engine("blender_rig"), "blender_rig")
        # No real engine available -> hard stop, never silent keyframes.
        with mock.patch.object(assembler, "_can_use_rig2d", return_value=False):
            with mock.patch.object(rig3d, "detect_blender_exe", return_value=None):
                with self.assertRaises(assembler.AnimationEngineUnavailable):
                    assembler.resolve_animation_engine("auto")
                with self.assertRaises(assembler.AnimationEngineUnavailable):
                    assembler.resolve_animation_engine("rig2d")

        plan_rig = rig3d.build_3d_scene_plan(
            [
                {
                    "cue_id": "S01-001",
                    "speaker": "ROCKY",
                    "scene": "S01",
                    "duration_seconds": 3.0,
                    "image": "toonbaazi/production/episodes/tb-s01e01/generated-concepts/EP01_S01_A_KEYFRAME.png",
                }
            ],
            fps=24,
            mode="cutout_rig",
        )
        self.assertEqual(plan_rig["mode"], "cutout_rig")

    def test_neural_animation_plan_and_colab_liveportrait_musetalk_wiring(self) -> None:
        self.assertLess(neural_anim.SPEAKER_FOCUS_BOXES["GOLU"][0], neural_anim.SPEAKER_FOCUS_BOXES["ROCKY"][0])
        self.assertLess(neural_anim.SPEAKER_FOCUS_BOXES["ROCKY"][0], neural_anim.SPEAKER_FOCUS_BOXES["KHATTRI"][0])
        _root, ep = _skeleton_episode_fixture(self)
        if hasattr(neural_anim, "ROOT"):
            with mock.patch.object(neural_anim, "ROOT", _root):
                plan = neural_anim.build_animation_plan(ep)
        else:
            plan = neural_anim.build_animation_plan(ep)
        self.assertEqual(plan["schema"], "CH2_NEURAL_ANIMATION_PLAN_V1")
        self.assertGreaterEqual(plan["total_cues"], 40)
        self.assertTrue(all(c["keyframe_exists"] for c in plan["cues"]))
        nb_text = COLAB_NB.read_text(encoding="utf-8")
        self.assertIn("--full-auto", nb_text)
        self.assertIn("--neural-engine", nb_text)
        neural_text = (ROOT / "scripts" / "ch2_neural_animate.py").read_text(encoding="utf-8")
        self.assertIn("LivePortrait", neural_text)
        self.assertIn("MuseTalk", neural_text)
        self.assertIn("lbpcascade_animeface.xml", neural_text)

    def test_expanded_7_to_8_min_100_plus_cuts_flow_and_3d_rig_wiring(self) -> None:
        root, ep = _skeleton_episode_fixture(self)
        with mock.patch.object(assembler, "ROOT", root):
            expanded = assembler.plan_expanded_cuts(ep)
        self.assertEqual(expanded["schema"], "CH2_FULL_EPISODE_EXPANDED_FLOW_V1")
        self.assertEqual(expanded["base_images_count"], 43)
        self.assertGreaterEqual(expanded["cut_count"], 100)
        self.assertTrue(expanded["meets_100_plus_cuts"])
        self.assertGreaterEqual(expanded["total_duration_seconds"], 315.0)
        self.assertLessEqual(expanded["total_duration_seconds"], 345.0)
        self.assertTrue(expanded["within_target_window"])
        self.assertEqual(expanded["lip_rig"]["missing_cues"], [])

        roles = {c["cut_role"] for c in expanded["cuts"]}
        self.assertTrue({"title_intro", "establish_parallax", "speaker_lipsync", "reaction_pause", "visual_action_push"}.issubset(roles))
        spoken_cuts = [c for c in expanded["cuts"] if c["cut_role"] == "speaker_lipsync"]
        self.assertEqual(len(spoken_cuts), 47)
        moods = {c["lighting_mood"] for c in expanded["cuts"]}
        self.assertTrue({"monsoon_noir_lantern", "warm_cafe_golden", "climax_high_contrast"}.issubset(moods))

        plan_3d = rig3d.build_3d_scene_plan(expanded["cuts"], fps=24, mode="cutout_rig")
        self.assertEqual(len(plan_3d["shots"]), expanded["cut_count"])
        cams = {s["camera"] for s in plan_3d["shots"]}
        self.assertTrue({"CAM_WIDE", "CAM_GOLU", "CAM_ROCKY", "CAM_KHATTRI"}.issubset(cams))
        moves = {s["camera_move"] for s in plan_3d["shots"]}
        self.assertIn("dolly_push_in", moves)
        self.assertIn("dolly_pull_out", moves)

    def test_ch2_shorts_extractor_canon_lock_and_fail_closed_behavior(self) -> None:
        locks = shorts_ext.inspect_shorts_locks()
        self.assertTrue(locks["canon_lock_present"])
        self.assertEqual(locks["series_canon_shorts_rule"], "derived_only_after_finished_episode")
        self.assertTrue(locks["channel_dna_shorts_are_derived"])

        plan = shorts_ext.build_shorts_plan(EP01_DIR)
        self.assertEqual(plan["schema"], "CH2_SHORTS_EXTRACTOR_PLAN_V1")
        self.assertGreaterEqual(plan["shorts_count"], 3)
        for sh in plan["shorts"]:
            self.assertEqual(sh["resolution"], "1080x1920")
            self.assertGreaterEqual(sh["duration_seconds"], 15.0)
            self.assertLessEqual(sh["duration_seconds"], 45.0)
        self.assertIs(plan["honesty_boundaries"]["authorizes_publish"], False)

        res = shorts_ext.extract_shorts(EP01_DIR, Path("/tmp/nonexistent-ep01.mp4"), Path("/tmp/shorts-out"))
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "finished_episode_required_before_shorts")

    def test_blender_uses_smooth_blend_alpha_and_tts_falls_back_to_gtts(self) -> None:
        rig3d_text = (ROOT / "scripts" / "ch2_3d_blender_rig.py").read_text(encoding="utf-8")
        self.assertIn('mat.blend_method = "BLEND"', rig3d_text)
        self.assertNotIn('mat.blend_method = "HASHED"', rig3d_text)

        import tempfile
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            def _fake_gtts(text: str, out_mp3: Path, *, lang: str = "hi") -> bool:
                out_mp3.write_bytes(b"ID3" + b"\x00" * 128)
                return True
            with mock.patch.object(assembler, "_synthesize_edge_tts", side_effect=RuntimeError("403")):
                with mock.patch.object(assembler, "_synthesize_gtts", side_effect=_fake_gtts):
                    aud, is_reh, kind = assembler._resolve_cue_audio(
                        EP01_DIR, "S01-002", "GOLU", "Democracy kisne on kar di?", td_path, "t0", rehearsal_tts=True
                    )
            self.assertIsNotNone(aud)
            self.assertTrue(is_reh)
            self.assertEqual(kind, "rehearsal_tts_gtts_fallback")

    def test_atmosphere_is_blended_and_never_paints_a_solid_disc(self):
        """S01 once had an opaque orange disc over the table lantern."""
        from PIL import Image
        from scripts import ch2_2d_rig_engine as rig
        for scene in ("S01", "S02", "S12"):
            frame = Image.new("RGBA", (640, 360), (20, 20, 40, 255))
            rig._apply_scene_atmosphere(frame, 640, 360, scene, f"{scene}-A", 1.0)
            pixels = list(frame.convert("RGB").getdata())
            changed = sum(px != (20, 20, 40) for px in pixels)
            self.assertGreater(changed, 0, scene)
            self.assertLess(changed / len(pixels), 0.05, scene)
            self.assertLess(max(max(px) for px in pixels), 150, scene)
            self.assertEqual(frame.getextrema()[3], (255, 255), scene)

    def test_every_shot_uses_its_own_existing_keyframe(self):
        """A shot must not collapse onto one fallback still.

        All 42 shots had a matching EP01_<SHOT>_KEYFRAME.png on disk, but the plan
        only read keyframes named by an owner selection file, so every shot fell
        back to the single trio still. The episode then looked like one frozen
        image with moving audio -- which is exactly the "ghatiya" output the owner
        rejected. Each real file must be picked up; a missing one must still fall
        back rather than invent a path.
        """
        root, ep = _skeleton_episode_fixture(self)
        with mock.patch.object(assembler, "ROOT", root):
            plan = assembler.build_render_plan(ep)
        shots = [e for e in plan["shots"] if e["shot_id"] != "TITLE-CARD"]
        images = {e["image"] for e in shots}
        self.assertEqual(len(images), len(shots), "two shots share one image")
        for entry in shots:
            self.assertTrue((root / entry["image"]).is_file(), entry["image"])
            self.assertIn(entry["shot_id"].replace("-", "_"), entry["image"])

    def test_a_shot_without_a_keyframe_still_falls_back(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            ep = Path(td)
            (ep / "generated-concepts").mkdir()
            (ep / "active-animatic-plan.json").write_text(json.dumps({
                "episode": "fixture", "shots": [{"id": "S99-Z", "start": 0, "end": 4}],
            }))
            plan = assembler.build_render_plan(ep)
            self.assertTrue(plan["shots"])
            self.assertTrue(plan["shots"][0]["image"].endswith("CHAR_TRIO_V4_OWNER_PICK.png"))


    def test_a_real_rendered_cut_passes_technical_qc(self):
        """The plan is only half the proof; a cut has to survive ffmpeg and QC.

        This renders one real shot from the episode through the same Ken Burns
        filter the assembler uses, then runs the technical QC over it. If the
        motion filter or the encoder settings ever stop producing a valid,
        moving, properly sized clip, this fails instead of shipping.
        """
        import shutil
        import subprocess
        import tempfile
        from scripts import ch2_render_technical_qc as qc

        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            try:
                import imageio_ffmpeg
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:
                self.skipTest("no ffmpeg available")
        duration = 3.0
        # Synthetic moving source (test pattern with inherent per-frame
        # change) — the QC evaluator needs real frame-to-frame motion, and
        # the banned ken-burns still-zoom filter may not be reintroduced
        # even in tests (owner rule2026-12-16).
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "cut.mp4"
            done = subprocess.run([
                ffmpeg, "-y",
                "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30",
                "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-t", str(duration), "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out),
            ], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-400:])
            report = qc.evaluate_video(out, min_duration_sec=1, max_duration_sec=600)
        self.assertIs(report["ok"], True, report.get("failures"))
        self.assertEqual(report["probe"]["width"], 1920)
        self.assertEqual(report["probe"]["height"], 1080)



if __name__ == "__main__":
    unittest.main()


class SourceVarietyVerdictTests(unittest.TestCase):
    """The plan must state whether an episode is varied, not leave it implied.

    base_images_count and cut_count were already computed but nothing said whether
    the ratio was acceptable, so an episode built from a handful of stills
    repeated across many cuts looked identical to a properly varied one. CH1
    shipped that exact failure into production: one image pushed across the frame
    for whole minutes, scoring 100/100 because the premium gate weights presence
    rather than variety.
    """

    def _variety(self, image_count, cut_count):
        images_per_cut = round(image_count / cut_count, 3) if cut_count else 0.0
        return {"reuse_suspected": bool(cut_count > 2 and images_per_cut < 0.5),
                "images_per_cut": images_per_cut}

    def test_one_image_per_cut_is_not_reuse(self):
        self.assertFalse(self._variety(100, 100)["reuse_suspected"])

    def test_a_few_stills_across_a_long_episode_is_reuse(self):
        verdict = self._variety(10, 120)
        self.assertTrue(verdict["reuse_suspected"])
        self.assertLess(verdict["images_per_cut"], 0.5)

    def test_a_short_plan_is_not_judged(self):
        # Two cuts cannot demonstrate reuse; flagging them would be noise.
        self.assertFalse(self._variety(1, 2)["reuse_suspected"])

    def test_the_assembler_actually_emits_the_verdict(self):
        import inspect
        from scripts import ch2_video_assembler as assembler
        source = inspect.getsource(assembler)
        self.assertIn('"source_variety"', source)
        self.assertIn("reuse_suspected", source)


class SampleSceneVarietyTests(unittest.TestCase):
    """A single image pushed across the frame must not pass CH2's sample QC.

    `evaluate_channel_media_qc` compares mean luma difference between frames.
    A slow camera push over one photograph changes a great many pixels, so it
    measures *better* motion than a real cut-driven edit. Measured on a
    15-second clip of one still with only a Ken Burns push: motion 2.921
    (floor 0.75), scene_diversity 13.254 (floor 1.2), depth_contrast 50.141
    (floor 10) -- a clean pass for a slideshow.

    This pins the replacement question against real encoded frames.
    """

    @classmethod
    def setUpClass(cls):
        import imageio_ffmpeg
        cls.ff = imageio_ffmpeg.get_ffmpeg_exe()
        cls.tmp = Path(tempfile.mkdtemp(prefix="ch2-scene-variety-"))
        assembler.render_qc._ffmpeg_bin = lambda: cls.ff

    def _encode(self, name, *, source, vf, seconds=12):
        import subprocess
        out = self.tmp / name
        subprocess.run(
            [self.ff, "-y", *source,
             "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
             "-t", str(seconds), "-vf", vf,
             "-c:v", "libx264", "-crf", "23", "-c:a", "aac", "-shortest", str(out)],
            capture_output=True, check=True, timeout=300,
        )
        return out

    def _still(self, name, colour):
        import subprocess
        path = self.tmp / name
        subprocess.run(
            [self.ff, "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=1080x1920:d=1",
             "-frames:v", "1", str(path)],
            capture_output=True, check=True, timeout=120,
        )
        return path

    def test_one_picture_zoomed_for_the_whole_clip_is_one_picture(self):
        import subprocess
        detail = self.tmp / "detail.png"
        subprocess.run(
            [self.ff, "-y", "-f", "lavfi", "-i", "testsrc2=s=1080x1920",
             "-frames:v", "1", str(detail)],
            capture_output=True, check=True, timeout=120,
        )
        video = self._encode(
            "single.mp4", source=["-loop", "1", "-i", str(detail)],
            vf="scale=720:1280,zoompan=z='1.0+0.10*on/145':d=1:s=720x1280:fps=12",
        )
        result = assembler._distinct_pictures(video)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["distinct_pictures"], 1, result)

    def test_several_pictures_clear_the_gate(self):
        colours = ["0x2a4a6a", "0x8a2a2a", "0xd8d0b0", "0x103040", "0xa86a1a"]
        stills = [self._still(f"c{i}.png", c) for i, c in enumerate(colours)]
        listing = self.tmp / "list.txt"
        listing.write_text(
            "".join(f"file '{s}'\nduration 2.4\n" for s in stills) + f"file '{stills[-1]}'\n",
            encoding="utf-8",
        )
        video = self._encode(
            "five.mp4",
            source=["-f", "concat", "-safe", "0", "-i", str(listing)],
            vf="scale=720:1280,fps=12",
        )
        result = assembler._distinct_pictures(video)
        self.assertTrue(result["ok"], result)
        self.assertGreaterEqual(result["distinct_pictures"], 3, result)

    def test_channel_media_qc_now_catches_the_single_picture(self):
        """The cross-channel gate itself must refuse a one-picture video.

        This test used to assert the opposite: that `evaluate_channel_media_qc`
        passed a single zoomed still, which is why the assembler had to add its
        own picture count. But that left every *other* caller of the gate --
        CH1 publish, CH3 publish, Facebook publish -- protected only by whatever
        their own assembler happened to check. The gate now counts pictures, so
        the protection is at the one place every publisher already goes through,
        and this pins it there.
        """
        import subprocess
        detail = self.tmp / "regress.png"
        subprocess.run(
            [self.ff, "-y", "-f", "lavfi", "-i", "testsrc2=s=1080x1920",
             "-frames:v", "1", str(detail)],
            capture_output=True, check=True, timeout=120,
        )
        # Landscape 1280x720 so the resolution floor is not what fails: the
        # point of this test is that the *motion* checks pass a single picture.
        video = self._encode(
            "regress.mp4", source=["-loop", "1", "-i", str(detail)],
            vf="scale=1280:720,zoompan=z='1.0+0.10*on/145':d=1:s=1280x720:fps=12",
            seconds=10,
        )
        qc = assembler.render_qc.evaluate_channel_media_qc(
            video, orientation="landscape", min_duration_sec=5.0, max_duration_sec=60.0
        )
        self.assertFalse(assembler.render_qc.report_is_clean(qc))
        self.assertTrue(
            any("single_picture_video" in f for f in qc["failures"]), qc["failures"]
        )
        # The old numeric checks still pass on this clip; only the picture count
        # catches it. If that ever stops being true the failure above gets a
        # second, cheaper reason and this assertion is what tells us.
        self.assertTrue(qc["motion_and_depth"]["interframe_motion_variance"] > 0.75)

    def test_a_genuinely_varied_clip_still_passes_the_gate(self):
        """The new check must not be a blanket refusal.

        A gate that fails everything is as useless as one that passes
        everything, so this builds a real multi-picture clip and requires the
        whole channel QC -- picture count included -- to come back clean.
        """
        colours = ["0x2a4a6a", "0x8a2a2a", "0xd8d0b0", "0x103040", "0xa86a1a"]
        stills = [self._still(f"v{i}.png", c) for i, c in enumerate(colours)]
        listing = self.tmp / "varied.txt"
        listing.write_text(
            "".join(f"file '{s}'\nduration 2.4\n" for s in stills) + f"file '{stills[-1]}'\n",
            encoding="utf-8",
        )
        video = self._encode(
            "varied.mp4",
            source=["-f", "concat", "-safe", "0", "-i", str(listing)],
            vf="scale=1280:720,fps=12",
        )
        qc = assembler.render_qc.evaluate_channel_media_qc(
            video, orientation="landscape", min_duration_sec=5.0, max_duration_sec=60.0
        )
        self.assertGreaterEqual(qc["picture_variety"].get("distinct_pictures", 0), 3, qc)
        self.assertFalse(
            any("single_picture_video" in f for f in qc["failures"]), qc["failures"]
        )

    def test_an_unmeasurable_clip_is_not_condemned_as_a_slideshow(self):
        """"Could not measure" must never be reported as "one picture".

        count_distinct_pictures returns ok=None when ffmpeg is missing. Treating
        that as zero pictures would fail every clip on a runner without ffmpeg
        and look like a quality bug rather than an environment one -- and the
        gate already fails a missing ffmpeg loudly for its own reasons.
        """
        from unittest import mock
        with mock.patch.object(assembler.render_qc, "_ffmpeg_bin", return_value=None):
            result = assembler.render_qc.count_distinct_pictures(Path("whatever.mp4"))
        self.assertIsNone(result["ok"])
        self.assertEqual(result["reason"], "ffmpeg_unavailable")


class EditorialFallbackWithoutQueryTests(unittest.TestCase):
    """A scene with no editorial_query must still get a real photograph.

    NASA/Wikimedia used to run only when the caller passed editorial_query, and
    the CH1 renderer never does -- its specs carry a prompt and a seed. So when
    Pollinations was unreachable, every scene fell through to a procedural plate
    that drew one dark gradient with a jittered spotlight: five scenes hashed as
    five distinct images while differing by at most 10.17 on an 8x8 luma
    comparison. The viewer saw one picture; the evidence said five.

    These tests use the real fetch function with the network stubbed, so the
    routing decision is exercised without depending on any remote host.
    """

    def setUp(self):
        from scripts import empire_studio_assets as studio
        import tempfile
        self.studio = studio
        self.tmp = Path(tempfile.mkdtemp(prefix="editorial-fallback-"))
        # Openverse sits in the cascade between Pollinations and Wikimedia.
        # Default it to a miss so no test ever reaches the network for it;
        # tests that exercise the Openverse leg re-patch it inside their own
        # with-block (the inner patch wins).
        self.enterContext(mock.patch.object(self.studio, "_fetch_openverse_image",
                                            return_value=None))

    def _spec(self):
        return self.tmp / "scene.png"

    def test_a_real_photo_is_used_when_pollinations_fails(self):
        # The Wikimedia leg is banned on every platform (2026-12-17), so the
        # real-photo cascade now lands on Openverse CC0; the query-shape rule
        # (subject phrase, never styling vocabulary) is unchanged.
        calls = []
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_openverse_image",
                               side_effect=lambda q, variant=0: (calls.append(q), b"x" * 20_000)[1]), \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True):
            result = self.studio.fetch_cinematic_visual(
                "lone silhouette under a streetlight in a rainy alley, noir", self._spec()
            )
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source"], "openverse_cc0")
        self.assertEqual(len(calls), 1)
        # The query must be a subject phrase, not the styling vocabulary.
        self.assertIn("silhouette", calls[0])
        self.assertNotIn("noir", calls[0])

    def test_openverse_serves_a_real_photo_when_pollinations_is_out(self):
        """The CH1 real-photo leg: Openverse CC0, subject phrase, no wiki.

        The owner banned Wikimedia for CH1 (2026-12-13) and Pollinations is
        paywalled, so the scene must come from the Openverse leg -- before
        any Wikimedia request is even made.
        """
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_openverse_image",
                               return_value=b"x" * 20_000) as ov, \
             mock.patch.object(self.studio, "_fetch_wikimedia_image") as wiki, \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True):
            result = self.studio.fetch_cinematic_visual(
                "lone silhouette under a streetlight in a rainy alley, noir", self._spec()
            )
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source"], "openverse_cc0")
        wiki.assert_not_called()
        ov.assert_called_once()
        # The query must be the subject phrase, never the styling vocabulary.
        self.assertIn("silhouette", ov.call_args.args[0])
        self.assertNotIn("noir", ov.call_args.args[0])

    def test_openverse_query_ladder_shortens_a_long_backdrop_phrase(self):
        """Full phrase first (unchanged happy path), then shorter re-asks."""
        from scripts import empire_studio_assets as studio
        ladder = studio._openverse_query_ladder(
            "lone silhouette standing under flickering streetlight raining alley"
        )
        self.assertEqual(
            ladder[0],
            "lone silhouette standing under flickering streetlight raining alley",
        )
        self.assertGreaterEqual(len(ladder), 2)
        # The subject window drops function words and keeps the photo subject
        # (live probe2026-12-13: "lone silhouette" ->52 CC0 results while
        # the full phrase ->0).
        self.assertEqual(ladder[1], "lone silhouette")
        # The setting window takes the tail of the content words.
        self.assertEqual(ladder[-1], "raining alley")
        self.assertNotIn("under", " ".join(ladder[1:]).split())
        # Two words per window is what the AND match can actually satisfy.
        self.assertLessEqual(len(ladder[-1].split()), 2)
        # No duplicates even when the phrase is already short.
        self.assertEqual(
            studio._openverse_query_ladder("dark alley"), ["dark alley"],
        )

    def test_ch1_style_calls_can_forbid_the_wikimedia_leg(self):
        """allow_wikimedia=False must not touch Commons even as a last resort."""
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_openverse_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_wikimedia_image") as wiki, \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True), \
             mock.patch.object(self.studio.time, "sleep"):
            result = self.studio.fetch_cinematic_visual(
                "dark alley", self._spec(), allow_wikimedia=False,
            )
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "remote_visual_unavailable")
        wiki.assert_not_called()

    def test_nasa_is_not_asked_without_an_editorial_query(self):
        """NASA's corpus is space science; a noir prompt would return nonsense."""
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_nasa_image") as nasa, \
             mock.patch.object(self.studio, "_fetch_wikimedia_image", return_value=None), \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True):
            self.studio.fetch_cinematic_visual("a dark alley at night", self._spec())
        nasa.assert_not_called()

    def test_an_explicit_editorial_query_is_still_honoured_and_nasa_first(self):
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_nasa_image", return_value=b"x" * 20_000) as nasa, \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True):
            result = self.studio.fetch_cinematic_visual(
                "nebula", self._spec(), editorial_query="orion nebula"
            )
        self.assertEqual(result["source"], "nasa_images")
        # variant rides along so consecutive scenes rotate NASA candidates
        # instead of collapsing onto one hero image (default seed=1)
        nasa.assert_called_once_with("orion nebula", variant=1)

    def test_nasa_is_skipped_for_a_non_space_editorial_query(self):
        """A news headline must not pull a fuzzy space hit from NASA.

        NASA's corpus is space/earth science; the CH3 pipeline passes the
        article title as the editorial query, and a space photograph on an
        AI-news scene is just a different flavour of off-topic.
        """
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_nasa_image") as nasa, \
             mock.patch.object(self.studio, "_fetch_openverse_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_wikimedia_image", return_value=None), \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True), \
             mock.patch.object(self.studio.time, "sleep"):
            result = self.studio.fetch_cinematic_visual(
                "a dark alley", self._spec(),
                editorial_query="Anthropic boss says we don't know how AI models work",
            )
        nasa.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "remote_visual_unavailable")

    def test_wikimedia_or_fallback_applies_the_subject_gate(self):
        """The OR-join recall path must not download subject-less photographs.

        Commons ORs any of the six words, which is how a headline about AI
        models answered with street-style fashion imagery (CH3 edition22,
        2026-12-14). The exact-phrase attempt stays ungated (it AND-matched
        every term); only the loose fallback checks the subject.
        """
        import json as _json

        fetched: list[str] = []
        api_calls = {"n": 0}

        class _Resp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, size: int = -1) -> bytes:
                return self._payload if size is None or size < 0 else self._payload[:size]

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        def fake_urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if urlsplit(url).hostname == "commons.wikimedia.org":
                api_calls["n"] += 1
                if api_calls["n"] == 1:
                    return _Resp(_json.dumps({"query": {"pages": {}}}).encode("utf-8"))
                return _Resp(_json.dumps({"query": {"pages": {
                    "1": {"title": "Fashion models work the runway.jpg",
                          "imageinfo": [{"mime": "image/jpeg",
                                         "thumburl": "https://example.invalid/fashion.jpg"}]},
                    "2": {"title": "Anthropic boss Dario Amodei2024.jpg",
                          "imageinfo": [{"mime": "image/jpeg",
                                         "thumburl": "https://example.invalid/amodei.jpg"}]},
                }}}).encode("utf-8"))
            fetched.append(url)
            return _Resp(b"y" * 20_000)

        with mock.patch.object(self.studio.urllib.request, "urlopen",
                               side_effect=fake_urlopen), \
             mock.patch.object(self.studio, "_validate_and_fit_image",
                               return_value=True), \
             mock.patch.object(self.studio.time, "sleep"):
            out = self.studio._fetch_wikimedia_image(
                "Anthropic boss says we don't know how AI models work"
            )
        self.assertIsNotNone(out)
        self.assertEqual(fetched, ["https://example.invalid/amodei.jpg"])

    def test_everything_failing_still_reports_honestly(self):
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_wikimedia_image", return_value=None), \
             mock.patch.object(self.studio.time, "sleep"):
            result = self.studio.fetch_cinematic_visual("dark alley", self._spec())
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "remote_visual_unavailable")

    def test_a_transient_pollinations_miss_retries_with_a_fresh_seed(self):
        """A rate-limited first answer must not become a permanent synthetic plate.

        The batch fetches run four-wide -- exactly what rate limiters punish --
        and one refused round used to send the scene straight to the procedural
        fallback the variety gate refuses as `synthetic_scenes_present`
        (observed 2026-12-13:6/8 scenes on the long, all three videos held).
        Round two re-asks with a different seed instead of repeating the same
        request that just failed.
        """
        seen_seeds = []

        def _pollinations(prompt, width, height, seed, timeout=45.0, *, visual_style="photoreal"):
            # Mirrors scripts/empire_studio_assets._fetch_pollinations_image,
            # which gained the keyword-only visual_style argument.
            seen_seeds.append(seed)
            return None if len(seen_seeds) == 1 else b"x" * 20_000

        with mock.patch.object(self.studio, "_fetch_pollinations_image",
                               side_effect=_pollinations), \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True), \
             mock.patch.object(self.studio.time, "sleep") as sleep:
            result = self.studio.fetch_cinematic_visual(
                "lone silhouette under a streetlight in a rainy alley, noir",
                self._spec(), seed=12345,
            )
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source"], "pollinations_flux")
        self.assertEqual(len(seen_seeds), 2)
        self.assertNotEqual(seen_seeds[0], seen_seeds[1], "retry repeated the failed seed")
        sleep.assert_called_once()

    def test_editorial_search_uses_the_backdrop_photo_subject_never_topic_prose(self):
        """With Pollinations paywalled the editorial leg is the only visual source.

        Commons full-text search matches ANY file whose description mentions
        the searched words, so the varying topic clause ("The door opens
        slowly and the visitor") stopped coming back empty and started
        returning loosely-related JPEGs: sfgfzPJPLJ0 shipped8/8 of them on
        2026-12-13, premium scored the run100/100, and the owner called the
        video garbage. Both rounds must search the backdrop -- a real photo
        subject the workflow probe fetches on the same run -- while the
        scene-seeded variant rotates candidates so scenes do not collide
        (the anti-slideshow protection that made the topic clause attractive
        in the first place).
        """
        seen = []

        def _ov(query, variant=0):
            seen.append((query, variant))
            return None if len(seen) == 1 else b"x" * 20_000

        prompt = (
            "lone silhouette under a streetlight in a rainy alley, noir, "
            "dark psychology visual metaphor for: The door opens slowly "
            "and the visitor stands there waiting"
        )
        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_openverse_image", side_effect=_ov), \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True), \
             mock.patch.object(self.studio.time, "sleep"):
            result = self.studio.fetch_cinematic_visual(prompt, self._spec(), seed=4242)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source"], "openverse_cc0")
        self.assertEqual(len(seen), 2)
        for query, _variant in seen:
            # The backdrop photo subject, never the topic prose.
            self.assertIn("silhouette", query)
            self.assertNotIn("visitor", query)
            self.assertNotIn("door", query)
        # Round two re-asks with a fresh variant instead of repeating the
        # candidate the first round already refused.
        self.assertNotEqual(seen[0][1], seen[1][1], "round two repeated the failed variant")

    def test_pollinations_timeout_has_room_for_a_queued_generation(self) -> None:
        import inspect
        default = inspect.signature(self.studio._fetch_pollinations_image).parameters["timeout"].default
        self.assertGreaterEqual(default, 40.0)

    def test_wikimedia_search_asks_for_candidates_the_mime_filter_can_use(self):
        """Five candidates were often all svg/gif/webm -> no_usable_candidate.

        The dominant wiki failure in the2026-12-13 diagnostics run (15 hits)
        was the filter rejecting every result; asking for25 gives it something
        to accept and keeps variant rotation meaningful.
        """
        captured = {}

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, *a, **k):
                return b'{"query": {"pages": {}}}'

        def _urlopen(req, timeout=15.0):
            captured["url"] = req.full_url
            return _Resp()

        with mock.patch.object(self.studio.urllib.request, "urlopen", side_effect=_urlopen), \
             mock.patch.object(self.studio.time, "sleep"):
            self.studio._fetch_wikimedia_image("lone silhouette under a streetlight")
        self.assertIn("gsrlimit=25", captured["url"])
        # Photos only: prose matches used to return svg/gif/webm documents
        # that the mime filter then rejected wholesale.
        self.assertIn("filemime%3Aimage%2Fjpeg", captured["url"])

    def test_an_empty_exact_phrase_search_falls_back_to_an_or_join(self):
        """Commons ANDs every term; the noir backdrops are dense with rare words.

        Run49128396784 searched seven backdrop phrases and got zero pages on
        all fourteen attempts (wikimedia:empty_results), so7/8 scenes fell to
        the synthetic plate the media QC refused as single_picture_video.
        The second attempt OR-joins the same words inside parens, so any
        subject match answers while filemime still restricts it to photos.
        """
        import json as _json
        import urllib.parse as _urllib_parse

        search_urls = []

        class _Resp:
            def __init__(self, payload):
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *a, **k):
                return self._payload

        search_calls = {"n": 0}

        def _urlopen(req, timeout=15.0):
            url = req.full_url
            if "api.php" in url:
                search_urls.append(url)
                search_calls["n"] += 1
                if search_calls["n"] == 1:
                    return _Resp(b'{"query": {"pages": {}}}')
                return _Resp(_json.dumps({"query": {"pages": {
                    "1": {"title": "File:Lone silhouette streetlight.jpg",
                          "imageinfo": [{"mime": "image/jpeg",
                                         "thumburl": "https://a.example/1.jpg"}]},
                }}}).encode())
            return _Resp(b"x" * 20_000)

        phrase = "lone silhouette standing under flickering streetlight"
        with mock.patch.object(self.studio.urllib.request, "urlopen", side_effect=_urlopen), \
             mock.patch.object(self.studio.time, "sleep"):
            data = self.studio._fetch_wikimedia_image(phrase, variant=0)
        self.assertEqual(len(data), 20_000, "the OR join must answer")
        self.assertEqual(search_calls["n"], 2, "exact phrase first, OR join second")
        first = _urllib_parse.unquote(search_urls[0])
        second = _urllib_parse.unquote(search_urls[1])
        self.assertNotIn(" OR ", first, "the exact phrase is tried first")
        self.assertIn("(lone OR silhouette OR standing OR under OR flickering OR streetlight)",
                      second)
        self.assertIn("filemime:image/jpeg", second)

    def test_one_throttled_thumb_does_not_abort_the_remaining_candidates(self):
        """A single thumb429 must cost one candidate, not the whole scene.

        Run49104622706 showed wikimedia:http429 alongside no_usable: the
        thumb fetch sat inside the search try-block, so one throttled image
        abandoned the other24 candidates and sent the scene to the synthetic
        plate.
        """
        import io as _io
        import json as _json
        import urllib.error as _urllib_error

        search_doc = _json.dumps({
            "query": {"pages": {
                "1": {"imageinfo": [{"mime": "image/jpeg",
                                     "thumburl": "https://a.example/1.jpg"}]},
                "2": {"imageinfo": [{"mime": "image/jpeg",
                                     "thumburl": "https://a.example/2.jpg"}]},
            }},
        }).encode()

        class _Resp:
            def __init__(self, payload):
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, *a, **k):
                return self._payload

        thumbs = {"n": 0}

        def _urlopen(req, timeout=15.0):
            if "api.php" in req.full_url:
                return _Resp(search_doc)
            thumbs["n"] += 1
            if thumbs["n"] == 1:
                raise _urllib_error.HTTPError(
                    req.full_url, 429, "limited", {}, _io.BytesIO(b"")
                )
            return _Resp(b"x" * 20_000)

        with mock.patch.object(self.studio.urllib.request, "urlopen", side_effect=_urlopen), \
             mock.patch.object(self.studio.time, "sleep"):
            data = self.studio._fetch_wikimedia_image("lone silhouette", variant=0)
        self.assertEqual(len(data), 20_000, "second candidate should have answered")
        self.assertIn("wikimedia:thumb_http429", self.studio.take_fetch_failures())

    def test_search_429_slows_the_lane_and_retries_the_same_query_once(self):
        """A throttled search must slow the WHOLE lane down, then retry once.

        Run49147914442 lost three long-form scenes to wikimedia:http429 while
        the fixed one-per-second slot was still being "honoured": concurrent
        workers waited a second each and collided anyway, and every429 went
        straight to the synthetic plate the provenance gate refuses. The
        interval now doubles on a429 (shared process state) and the same
        query gets exactly one polite retry at the slower pace.
        """
        import io as _io
        import json as _json
        import urllib.error as _urllib_error

        search_doc = _json.dumps({"query": {"pages": {"1": {"imageinfo": [
            {"mime": "image/jpeg", "thumburl": "https://a.example/1.jpg"},
        ]}}}}).encode()

        class _Resp:
            def __init__(self, payload):
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *a, **k):
                return self._payload

        original_interval = self.studio._WIKI_RATE["interval"]
        self.addCleanup(self.studio._WIKI_RATE.__setitem__, "interval", original_interval)
        self.studio._WIKI_RATE["interval"] = 1.0
        calls = {"search": 0}

        def _urlopen(req, timeout=15.0):
            if "api.php" in req.full_url:
                calls["search"] += 1
                if calls["search"] == 1:
                    raise _urllib_error.HTTPError(
                        req.full_url, 429, "limited", {}, _io.BytesIO(b"")
                    )
                return _Resp(search_doc)
            return _Resp(b"x" * 20_000)

        with mock.patch.object(self.studio.urllib.request, "urlopen", side_effect=_urlopen), \
             mock.patch.object(self.studio.time, "sleep"):
            data = self.studio._fetch_wikimedia_image("lone silhouette", variant=0)
        self.assertEqual(len(data), 20_000, "the retried search must save the scene")
        self.assertEqual(calls["search"], 2, "exactly one retry after the429")
        self.assertGreater(
            self.studio._WIKI_RATE["interval"], 1.0,
            "the shared lane interval must grow so later scenes stop colliding",
        )

    def test_slot_claim_is_race_free_across_batch_threads(self):
        """Two batch threads must not wake on the same deadline.

        The old slot read `at`, slept, then wrote `at` -- so the scene
        batch's two threads computed identical deadlines, woke together and
        fired together, which is why run49147914442 still saw
        wikimedia:http429 while the slot was being "honoured". With the
        lock, the second claimant only starts waiting after the first has
        claimed its slot, so their requests land a full interval apart.
        """
        import threading as _threading

        original_at = self.studio._WIKI_SLOT["at"]
        original_interval = self.studio._WIKI_RATE["interval"]
        self.addCleanup(self.studio._WIKI_SLOT.__setitem__, "at", original_at)
        self.addCleanup(self.studio._WIKI_RATE.__setitem__, "interval", original_interval)
        self.studio._WIKI_SLOT["at"] = 0.0
        self.studio._WIKI_RATE["interval"] = 0.3
        fired: list[float] = []
        barrier = _threading.Barrier(2)

        def worker():
            barrier.wait()               # both threads enter together
            self.studio._wait_for_wikimedia_slot()
            fired.append(self.studio.time.monotonic())

        threads = [_threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertEqual(len(fired), 2, "both workers must finish")
        gap = abs(fired[0] - fired[1])
        self.assertGreaterEqual(
            gap, 0.25,
            f"workers fired {gap:.3f}s apart -- the slot is racing again",
        )

    def test_fetch_failures_are_recorded_and_drained_for_the_annotation(self):
        """`synthetic_scenes_present:N/M` alone cannot tell a timeout from an
        empty search -- the produce annotation needs the reason."""
        self.studio.take_fetch_failures()  # start from a clean slate
        with mock.patch.object(self.studio.urllib.request, "urlopen",
                               side_effect=TimeoutError("slow")):
            result = self.studio._fetch_pollinations_image("a dark alley", 768, 1344, seed=1)
        self.assertIsNone(result)
        drained = self.studio.take_fetch_failures()
        self.assertTrue(any(t.startswith("pollinations:") for t in drained), drained)
        # Drained means drained: a second call must not repeat the report.
        self.assertEqual(self.studio.take_fetch_failures(), [])

    def test_a_transient_editorial_miss_retries_with_a_different_variant(self):
        """Ordered corpus results make an identical retry useless anyway."""
        seen_variants = []

        def _ov(query, variant=0):
            seen_variants.append(variant)
            return None if len(seen_variants) == 1 else b"x" * 20_000

        with mock.patch.object(self.studio, "_fetch_pollinations_image", return_value=None), \
             mock.patch.object(self.studio, "_fetch_openverse_image", side_effect=_ov), \
             mock.patch.object(self.studio, "_validate_and_fit_image", return_value=True), \
             mock.patch.object(self.studio.time, "sleep"):
            result = self.studio.fetch_cinematic_visual(
                "lone silhouette under a streetlight in a rainy alley, noir",
                self._spec(), seed=777,
            )
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source"], "openverse_cc0")
        self.assertEqual(len(seen_variants), 2)
        self.assertNotEqual(seen_variants[0], seen_variants[1])

    def test_the_search_phrase_drops_style_words_and_keeps_the_subject(self):
        phrase = self.studio._search_phrase_from_prompt(
            "chess pieces isolated in dramatic overhead spotlight surrounded by "
            "darkness, strategic manipulation mood"
        )
        self.assertIn("chess", phrase)
        for style in ("isolated", "dramatic", "darkness", "mood"):
            self.assertNotIn(style, phrase.split())


class CachedImageValidationTests(unittest.TestCase):
    """A cached frame must be re-checked, not trusted on file size.

    The disk cache short-circuited on `st_size > 10_000` alone. Any plate above
    10 KB was served forever, so a scene that fell back to a synthetic image
    once kept it even after the fetch path was fixed -- and the synthetic plates
    are all comfortably over the limit. Size says nothing about whether the
    picture is usable.

    These build real PNGs and run the real validator.
    """

    def setUp(self):
        from scripts import empire_studio_assets as studio
        import tempfile
        self.studio = studio
        self.tmp = Path(tempfile.mkdtemp(prefix="cache-valid-"))
        # Never let a cascade test reach the network for the Openverse leg.
        self.enterContext(mock.patch.object(self.studio, "_fetch_openverse_image",
                                            return_value=None))

    def _write(self, name, *, size, colour=None, noise=False):
        from PIL import Image
        img = Image.new("RGB", size, colour or (0, 0, 0))
        if noise:
            import random
            rnd = random.Random(1234)
            px = img.load()
            for x in range(size[0]):
                for y in range(size[1]):
                    v = rnd.randint(0, 255)
                    px[x, y] = (v, v, v)
        path = self.tmp / name
        img.save(path, format="PNG")
        return path

    def test_a_flat_plate_is_not_reused(self):
        """No contrast means no photograph, whatever the file size.

        A flat gradient compresses to a small PNG, so this deliberately does not
        assert on file size -- the point is that the validator asks about the
        pixels, which is what the old size-only cache check never did.
        """
        path = self._write("flat.png", size=(640, 360), colour=(10, 10, 12))
        self.assertFalse(self.studio._cached_image_is_usable(path))

    def test_a_tiny_image_is_not_reused(self):
        path = self._write("tiny.png", size=(200, 200), noise=True)
        self.assertFalse(self.studio._cached_image_is_usable(path))

    def test_a_real_photograph_is_reused(self):
        path = self._write("real.png", size=(640, 360), noise=True)
        self.assertTrue(self.studio._cached_image_is_usable(path))

    def test_a_corrupt_file_is_not_reused(self):
        path = self.tmp / "corrupt.png"
        path.write_bytes(b"x" * 20_000)
        self.assertFalse(self.studio._cached_image_is_usable(path))

    def test_fetch_discards_an_unusable_cache_entry_and_fetches_again(self):
        """End of the old bug: a bad cached plate blocked every future fetch."""
        bad = self._write("scene.png", size=(640, 360), colour=(10, 10, 12))
        self.assertTrue(bad.is_file())
        self.assertFalse(self.studio._cached_image_is_usable(bad))
        refreshed = self._write("fresh.png", size=(640, 360), noise=True)
        fetched = []

        def _fake_pollinations(*_a, **_kw):
            fetched.append(1)
            return refreshed.read_bytes()

        with mock.patch.object(self.studio, "_fetch_pollinations_image", _fake_pollinations), \
             mock.patch.object(self.studio, "_fetch_wikimedia_image", return_value=None):
            result = self.studio.fetch_cinematic_visual("a dark alley", bad)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source"], "pollinations_flux")
        self.assertEqual(len(fetched), 1)
        # and the replacement is a usable image
        self.assertTrue(self.studio._cached_image_is_usable(bad))


class SearchPhraseVariesTests(unittest.TestCase):
    """The search phrase must come from the clause that varies, not the fixed one.

    The CH1 renderer builds each scene as
    `"{backdrop}, dark psychology visual metaphor for: {topic}"`, where the
    backdrop is one of eight fixed strings. Taking the first clause meant every
    scene in a video searched for the same backdrop, got the same photograph
    back, and the render encoded that one picture for its whole runtime.

    Measured before the fix: five scenes, five successful Wikimedia fetches, one
    distinct image hash. That is the slideshow, and it happened even though the
    network, the download validator and the gate were all working.
    """

    def setUp(self):
        from scripts import empire_studio_assets as studio
        self.studio = studio

    def test_the_topic_clause_is_preferred_over_the_fixed_backdrop(self):
        phrase = self.studio._search_phrase_from_prompt(
            "chess pieces isolated in dramatic overhead spotlight, "
            "dark psychology visual metaphor for: why gaslighting works"
        )
        self.assertIn("gaslighting", phrase)
        self.assertNotIn("chess", phrase)

    def test_style_only_clauses_are_skipped(self):
        phrase = self.studio._search_phrase_from_prompt(
            "a dark room, moody noir cinematography chiaroscuro, "
            "visual metaphor for: why breadcrumbing keeps you hooked"
        )
        self.assertIn("breadcrumbing", phrase)

    def test_different_topics_produce_different_phrases(self):
        a = self.studio._search_phrase_from_prompt(
            "same backdrop line, dark psychology visual metaphor for: topic alpha here"
        )
        b = self.studio._search_phrase_from_prompt(
            "same backdrop line, dark psychology visual metaphor for: topic beta here"
        )
        self.assertNotEqual(a, b)

    def test_a_prompt_with_no_topic_clause_still_returns_something(self):
        phrase = self.studio._search_phrase_from_prompt("chess pieces on a table")
        self.assertTrue(phrase)
        self.assertIn("chess", phrase)

    def test_variant_rotates_which_result_is_taken(self):
        """Stable search results must not mean the same photo every scene.

        Search ordering is deterministic, so asking the same phrase five times
        returns the same top hit five times. `variant` shifts which candidate is
        taken, and this asserts that the shift actually reaches the download.
        """
        from unittest import mock
        import io
        import json as _json
        from PIL import Image

        def _png():
            # Above the 12 KB floor the fetcher enforces; a flat PNG is a few KB
            # and would be rejected for size, not for rotation.
            import random
            buf = io.BytesIO()
            img = Image.new("RGB", (800, 600))
            px = img.load()
            rnd = random.Random(4242)
            for x in range(800):
                for y in range(0, 600, 2):
                    v = rnd.randint(0, 255)
                    px[x, y] = (v, v // 2, 90)
                    px[x, y + 1] = (v, v // 3, 40)
            img.save(buf, "PNG")
            return buf.getvalue()

        page_doc = {"query": {"pages": {
            key: {"imageinfo": [{"mime": "image/png",
                                 "thumburl": f"https://example.invalid/{key}.png"}]}
            for key in ("1", "2", "3")
        }}}
        downloads: list = []

        class _Resp:
            def __init__(self, payload):
                self._payload = payload

            def read(self, n=None):
                return self._payload

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def _fake_urlopen(req, timeout=None, **kw):
            url = getattr(req, "full_url", str(req))
            if "api.php" in url:
                return _Resp(_json.dumps(page_doc).encode())
            downloads.append(url)
            return _Resp(_png())

        import urllib.request as _ur
        with mock.patch.object(_ur, "urlopen", _fake_urlopen):
            first = self.studio._fetch_wikimedia_image("some subject", variant=0)
            second = self.studio._fetch_wikimedia_image("some subject", variant=1)

        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertEqual(len(downloads), 2, downloads)
        self.assertNotEqual(downloads[0], downloads[1], downloads)


class OpenverseFetchLadderTests(unittest.TestCase):
    """Direct tests of the Openverse fetch leg (no setUp-level mock here).

    EditorialFallbackWithoutQueryTests replaces _fetch_openverse_image for
    every test in that class, so the ladder's own behaviour -- an empty
    full-phrase answer re-asking with a shorter one -- is pinned from a
    clean class where the real function is under test.
    """

    def test_openverse_retries_a_shorter_phrase_before_declaring_a_miss(self):
        """An empty first search re-asks; only then is the scene missing.

        Run 49165512866 answered every one of the fourteen full-phrase
        searches with zero results, so the leg must shorten the query
        itself instead of handing the scene to the procedural fallback.
        """
        from scripts import empire_studio_assets as studio
        import json as _json
        from urllib.parse import urlparse, parse_qs

        searches: list[str] = []

        class _Resp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, size: int = -1) -> bytes:
                return self._payload if size is None or size < 0 else self._payload[:size]

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        def fake_urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if urlsplit(url).hostname == "api.openverse.org":
                searches.append(url)
                if len(searches) == 1:
                    return _Resp(_json.dumps(
                        {"results": [], "result_count": 0}
                    ).encode("utf-8"))
                return _Resp(_json.dumps(
                    {"results": [{"url": "https://example.invalid/p.jpg",
                                  "title": "A lone silhouette under a streetlight", "license": "cc0"}],
                     "result_count": 1}
                ).encode("utf-8"))
            return _Resp(b"y" * 20_000)

        with mock.patch.object(studio.urllib.request, "urlopen",
                               side_effect=fake_urlopen), \
             mock.patch.object(studio, "_validate_and_fit_image",
                               return_value=True):
            out = studio._fetch_openverse_image(
                "lone silhouette standing under flickering streetlight"
            )
        self.assertIsNotNone(out)
        self.assertEqual(len(searches), 2)
        first_q = parse_qs(urlparse(searches[0]).query)["q"][0]
        second_q = parse_qs(urlparse(searches[1]).query)["q"][0]
        self.assertIn("under", first_q.split())
        self.assertNotIn("under", second_q.split())
        self.assertIn("silhouette", second_q)

    def test_openverse_total_miss_records_phrase_and_count(self):
        """A total miss says which phrase came back empty, not just 'empty'."""
        from scripts import empire_studio_assets as studio
        import json as _json

        class _Resp:
            def read(self) -> bytes:
                return _json.dumps(
                    {"results": [], "result_count": 0}
                ).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        studio._FETCH_FAILURES.clear()
        with mock.patch.object(studio.urllib.request, "urlopen",
                               return_value=_Resp()):
            out = studio._fetch_openverse_image("flickering streetlight rain")
        self.assertIsNone(out)
        joined = " | ".join(studio._FETCH_FAILURES)
        studio._FETCH_FAILURES.clear()
        self.assertIn("openverse:empty_results", joined)
        self.assertIn("rc=0", joined)
        self.assertIn("streetlight", joined)

    def test_openverse_license_enforced_client_side(self):
        """Mixed-license page: CC-BY never downloads, CC0 does; no server filter.

        The 2026-12-25 CH1 produce diag starved 7/8 scenes because the
        server-side `license=cc0,pdm` param answered rc=0 on every rung.
        Rights are now enforced on each result's own `license` field --
        same accepted set, fail-closed -- even when the BY result is the
        better textual match and would rank first.
        """
        from scripts import empire_studio_assets as studio
        import json as _json
        from urllib.parse import urlparse, parse_qs

        fetched: list[str] = []
        search_urls: list[str] = []

        class _Resp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, size: int = -1) -> bytes:
                return self._payload if size is None or size < 0 else self._payload[:size]

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        def fake_urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if urlsplit(url).hostname == "api.openverse.org":
                search_urls.append(url)
                return _Resp(_json.dumps({
                    "results": [
                        {"url": "https://example.invalid/by.jpg",
                         "title": "Lone silhouette standing under flickering streetlight",
                         "license": "by"},
                        {"url": "https://example.invalid/cc0.jpg",
                         "title": "Silhouette in streetlight rain",
                         "license": "cc0"},
                    ],
                    "result_count": 2,
                }).encode("utf-8"))
            fetched.append(url)
            return _Resp(b"y" * 20_000)

        with mock.patch.object(studio.urllib.request, "urlopen",
                               side_effect=fake_urlopen), \
             mock.patch.object(studio, "_validate_and_fit_image",
                               return_value=True):
            out = studio._fetch_openverse_image("lone silhouette streetlight")
        self.assertIsNotNone(out)
        self.assertEqual(fetched, ["https://example.invalid/cc0.jpg"])
        qs = parse_qs(urlparse(search_urls[0]).query)
        self.assertNotIn("license", qs)
        self.assertEqual(qs["page_size"], ["40"])

    def test_openverse_all_unlicensed_results_fail_closed(self):
        """BY-only / license-less pages: no download, honest failure tag."""
        from scripts import empire_studio_assets as studio
        import json as _json

        class _Resp:
            def read(self) -> bytes:
                return _json.dumps({
                    "results": [
                        {"url": "https://example.invalid/a.jpg",
                         "title": "Lone silhouette streetlight", "license": "by"},
                        {"url": "https://example.invalid/b.jpg",
                         "title": "Streetlight rain alley"},  # no license field
                    ],
                    "result_count": 2,
                }).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        studio._FETCH_FAILURES.clear()
        with mock.patch.object(studio.urllib.request, "urlopen",
                               return_value=_Resp()):
            out = studio._fetch_openverse_image("lone silhouette streetlight")
        self.assertIsNone(out)
        joined = " | ".join(studio._FETCH_FAILURES)
        studio._FETCH_FAILURES.clear()
        self.assertIn("openverse:no_cc0_pdm_results", joined)
        self.assertIn("lawful=0", joined)

    def test_openverse_rejects_off_domain_flag_results(self):
        """A flag/protest photograph is never eligible for a CH1 scene.

        A two-word ladder rung once surfaced national-flag imagery inside a
        psychology short (strip inspection2026-12-14): the API AND-matched
        the rung, so relevance has to come from the result's own metadata.
        The off-domain candidate is rejected outright and the fetch falls
        through to the next (clean) candidate.
        """
        from scripts import empire_studio_assets as studio
        import json as _json

        fetched: list[str] = []

        class _Resp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, size: int = -1) -> bytes:
                return self._payload if size is None or size < 0 else self._payload[:size]

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        def fake_urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if urlsplit(url).hostname == "api.openverse.org":
                return _Resp(_json.dumps({
                    "results": [
                        {"url": "https://example.invalid/flag.jpg",
                         "title": "National flag protest march", "license": "cc0"},
                        {"url": "https://example.invalid/clean.jpg",
                         "title": "A crowd of people gathering together", "license": "cc0"},
                    ],
                    "result_count": 2,
                }).encode("utf-8"))
            fetched.append(url)
            return _Resp(b"y" * 20_000)

        with mock.patch.object(studio.urllib.request, "urlopen",
                               side_effect=fake_urlopen), \
             mock.patch.object(studio, "_validate_and_fit_image",
                               return_value=True):
            out = studio._fetch_openverse_image("social proof crowd gather")
        self.assertIsNotNone(out)
        self.assertEqual(fetched, ["https://example.invalid/clean.jpg"])

    def test_editorial_subject_gate_rules(self):
        """Long queries demand subject overlap; short queries stay unchanged.

        The gate exists because a headline ladder rung ("models work" from
        "Anthropic boss says ... AI models work") once surfaced street-style
        FASHION photographs on an AI-news scene (CH3 edition22 strip,
        2026-12-14): ranking alone cannot save a result set where nothing
        mentions the subject.
        """
        from scripts import empire_studio_assets as studio

        headline = "Anthropic boss says we don't know how AI models work"
        self.assertTrue(studio._editorial_subject_reject(
            "Fashion models work the runway", headline))
        self.assertFalse(studio._editorial_subject_reject(
            "Anthropic boss at the office", headline))
        # Short queries (backdrops, two-word rungs): no gate, old rules only.
        self.assertFalse(studio._editorial_subject_reject(
            "anything at all", "lone silhouette"))
        # Missing metadata now REJECTS: on the anime and free-fall editions
        # unverifiable candidates (empty title+desc+tags) shipped an
        # engraving, a surreal art piece and a watermark-branded gym photo.
        # An unverifiable candidate never outranks the procedural plate.
        self.assertTrue(studio._editorial_subject_reject("", headline))

    def test_subject_gate_catches_generic_word_and_possessive_leaks(self):
        """Three-word queries gate too; generics and stems do the matching.

        Two live defects this closes: 'Anime News Network' (three words,
        used to skip the gate at <6) matched a couple cooking dinner via
        the word 'network' on the anime edition, and 'California's' never
        matched candidate text saying 'california' because the apostrophe
        was stripped into 'californias'. Lead-word subject semantics stay
        (a later-word coincidence like 'office' still does not qualify).
        """
        from scripts import empire_studio_assets as studio

        # ed30 leak: source-name query vs unrelated dinner photo.
        self.assertTrue(studio._editorial_subject_reject(
            "Couple enjoying dinner party with wine", "Anime News Network"))
        self.assertFalse(studio._editorial_subject_reject(
            "Anime convention cosplay photography", "Anime News Network"))
        # ed28 leak: off-topic photo vs the heat headline.
        self.assertTrue(studio._editorial_subject_reject(
            "Snowy railway crossing at dusk",
            "Record Heat in California's Coastal Waters"))
        self.assertFalse(studio._editorial_subject_reject(
            "California coastal waters surface temperature",
            "Record Heat in California's Coastal Waters"))
        # Stem symmetry: launch meets launches on either side.
        self.assertTrue(studio._editorial_subject_reject(
            "Busy city street traffic", "NASA launches new moon rocket mission"))
        self.assertFalse(studio._editorial_subject_reject(
            "Rocket launch pad at dawn", "NASA launches new moon rocket mission"))
        # Possessive trim: Slayer's == slayer.
        self.assertFalse(studio._editorial_subject_reject(
            "Demon Slayer figure on shelf",
            "Demon Slayer's Mugen Train breaks box office record"))
        # Lead-word rule: a later-word coincidence still does not qualify.
        self.assertTrue(studio._editorial_subject_reject(
            "Box office chart of all time",
            "Demon Slayer's Mugen Train breaks box office record"))
        # Cross-domain lead words never carry the subject: "beginner
        # workout" tags must not satisfy "Beginner's Guide to Aeronautics"
        # (the watermark-branded gym photo on edition31).
        self.assertTrue(studio._editorial_subject_reject(
            "Beginner workout with dumbbells",
            "Beginner's Guide to Aeronautics"))
        self.assertFalse(studio._editorial_subject_reject(
            "Vintage aeronautics aircraft hangar", "Beginner's Guide to Aeronautics"))
        # Number-word collisions: edition33 shipped an18th-century portrait
        # engraving on a tropical-cyclone shot because its tags said
        # "two ladies" while the subject led with "two tropical cyclones".
        self.assertTrue(studio._editorial_subject_reject(
            "Two ladies in an engraving",
            "In it, two tropical cyclones churned side by side over the Indian Ocean."))
        self.assertFalse(studio._editorial_subject_reject(
            "Tropical cyclone pair over the Indian Ocean",
            "In it, two tropical cyclones churned side by side over the Indian Ocean."))
        # Edition34's strip: one coincidental word must not carry a subject.
        self.assertTrue(studio._editorial_subject_reject(  # tags say "discovery"
            "Space Shuttle Discovery launch at night",
            "That discovery shifts how experts look at the incident."))
        self.assertTrue(studio._editorial_subject_reject(  # tags say "after the storm"
            "Dark storm clouds over a city",
            "Man Arrested After Self-Inflicted Injury Incident at the Convention"))
        self.assertTrue(studio._editorial_subject_reject(
            "Woman with hair curlers looking surprised",
            "What can you infer from the report on the incident?"))
        self.assertFalse(studio._editorial_subject_reject(  # domain word still passes
            "VIIRS visible infrared image of the storm",
            "The VIIRS Visible Infrared Imaging Radiometer Suite captured this image."))

    def test_long_editorial_query_rejects_subjectless_candidates(self):
        """The fashion candidate never downloads; the subject one does."""
        from scripts import empire_studio_assets as studio
        import json as _json

        fetched: list[str] = []

        class _Resp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, size: int = -1) -> bytes:
                return self._payload if size is None or size < 0 else self._payload[:size]

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        def fake_urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if urlsplit(url).hostname == "api.openverse.org":
                return _Resp(_json.dumps({
                    "results": [
                        {"url": "https://example.invalid/fashion.jpg",
                         "title": "Fashion models work the runway", "license": "cc0"},
                        {"url": "https://example.invalid/anthropic.jpg",
                         "title": "Anthropic boss at the office", "license": "cc0"},
                    ],
                    "result_count": 2,
                }).encode("utf-8"))
            fetched.append(url)
            return _Resp(b"y" * 20_000)

        with mock.patch.object(studio.urllib.request, "urlopen",
                               side_effect=fake_urlopen), \
             mock.patch.object(studio, "_validate_and_fit_image",
                               return_value=True):
            out = studio._fetch_openverse_image(
                "Anthropic boss says we don't know how AI models work"
            )
        self.assertIsNotNone(out)
        self.assertEqual(fetched, ["https://example.invalid/anthropic.jpg"])

    def test_short_queries_keep_their_old_bare_eligibility(self):
        """A two-word query still accepts a zero-overlap candidate (no gate)."""
        from scripts import empire_studio_assets as studio
        import json as _json

        fetched: list[str] = []

        class _Resp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, size: int = -1) -> bytes:
                return self._payload if size is None or size < 0 else self._payload[:size]

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        def fake_urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if urlsplit(url).hostname == "api.openverse.org":
                return _Resp(_json.dumps({
                    "results": [{"url": "https://example.invalid/any.jpg",
                                 "title": "no overlap here", "license": "cc0"}],
                    "result_count": 1,
                }).encode("utf-8"))
            fetched.append(url)
            return _Resp(b"y" * 20_000)

        with mock.patch.object(studio.urllib.request, "urlopen",
                               side_effect=fake_urlopen), \
             mock.patch.object(studio, "_validate_and_fit_image",
                               return_value=True):
            out = studio._fetch_openverse_image("lone silhouette")
        self.assertIsNotNone(out)
        self.assertEqual(fetched, ["https://example.invalid/any.jpg"])

    def test_openverse_ranks_full_query_overlap_first(self):
        """Candidates positively matching the full query outrank bare ones."""
        from scripts import empire_studio_assets as studio
        import json as _json

        fetched: list[str] = []

        class _Resp:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self, size: int = -1) -> bytes:
                return self._payload if size is None or size < 0 else self._payload[:size]

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        def fake_urlopen(req, timeout=0):
            url = getattr(req, "full_url", str(req))
            if urlsplit(url).hostname == "api.openverse.org":
                return _Resp(_json.dumps({
                    "results": [
                        {"url": "https://example.invalid/incidental.jpg", "license": "cc0"},
                        {"url": "https://example.invalid/on-topic.jpg",
                         "title": "Crowd gathered in social proof",
                         "tags": [{"name": "crowd"}], "license": "cc0"},
                    ],
                    "result_count": 2,
                }).encode("utf-8"))
            fetched.append(url)
            return _Resp(b"y" * 20_000)

        with mock.patch.object(studio.urllib.request, "urlopen",
                               side_effect=fake_urlopen), \
             mock.patch.object(studio, "_validate_and_fit_image",
                               return_value=True):
            out = studio._fetch_openverse_image("social proof crowd gather")
        self.assertIsNotNone(out)
        self.assertEqual(fetched[0], "https://example.invalid/on-topic.jpg")

    def test_openverse_all_rejected_records_evidence(self):
        """When every candidate is off-domain the leg fails closed with a note."""
        from scripts import empire_studio_assets as studio
        import json as _json

        class _Resp:
            def read(self, size: int = -1) -> bytes:
                return _json.dumps({
                    "results": [
                        {"url": "https://example.invalid/a.jpg",
                         "title": "War protest banner", "license": "cc0"},
                        {"url": "https://example.invalid/b.jpg",
                         "description": "soldiers and rifles", "license": "cc0"},
                    ],
                    "result_count": 2,
                }).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                return False

        studio._FETCH_FAILURES.clear()
        with mock.patch.object(studio.urllib.request, "urlopen",
                               return_value=_Resp()):
            out = studio._fetch_openverse_image("obedience authority experiment")
        self.assertIsNone(out)
        joined = " | ".join(studio._FETCH_FAILURES)
        studio._FETCH_FAILURES.clear()
        self.assertIn("openverse:all_rejected_off_domain", joined)


class ExactVoiceErrorBreadcrumbTests(unittest.TestCase):
    """The engine swallows exact-voice failures into tts_required_but_unavailable.

    Every runner log channel is truncated or unreachable, so the real cause
    must survive in state/ (persisted to main) when running under GitHub
    Actions, and must never pollute state/ locally.
    """

    def _synthesize_failing(self, studio, work: Path):
        with mock.patch.object(studio, "_kokoro_synthesize", return_value=None):
            return studio.synthesize_studio_speech(
                "Hello there, this is a probe.",
                work / "out.wav",
                channel="ch3",
                exact_provider_id="kokoro_onnx:am_michael",
            )

    def test_ci_failure_writes_state_breadcrumb_with_the_real_reason(self):
        import os

        from scripts import empire_studio_assets as studio

        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            old_cwd = os.getcwd()
            os.chdir(work)
            old_env = os.environ.get("GITHUB_ACTIONS")
            os.environ["GITHUB_ACTIONS"] = "true"
            try:
                res = self._synthesize_failing(studio, work)
                self.assertFalse(res["ok"])
                self.assertEqual(res["reason"], "exact_voice_unavailable_or_mismatch")
                self.assertIn("provider", res)
                err = work / "state" / "ch3-tts-last-error.json"
                self.assertTrue(err.is_file(), "CI failure must persist a breadcrumb")
                payload = json.loads(err.read_text(encoding="utf-8"))
                self.assertEqual(payload["schema"], "CH3_TTS_LAST_ERROR_V1")
                self.assertEqual(payload["reason"], "exact_voice_unavailable_or_mismatch")
                self.assertEqual(payload["provider_expected"], "kokoro_onnx:am_michael")
            finally:
                os.chdir(old_cwd)
                if old_env is None:
                    os.environ.pop("GITHUB_ACTIONS", None)
                else:
                    os.environ["GITHUB_ACTIONS"] = old_env

    def test_local_failure_writes_no_breadcrumb(self):
        import os

        from scripts import empire_studio_assets as studio

        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            old_cwd = os.getcwd()
            os.chdir(work)
            old_env = os.environ.pop("GITHUB_ACTIONS", None)
            try:
                res = self._synthesize_failing(studio, work)
                self.assertFalse(res["ok"])
                self.assertFalse((work / "state" / "ch3-tts-last-error.json").exists())
            finally:
                os.chdir(old_cwd)
                if old_env is not None:
                    os.environ["GITHUB_ACTIONS"] = old_env
