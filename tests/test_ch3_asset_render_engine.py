"""Tests for scripts/ch3_asset_render_engine.py -- the first real script-to-
pixels render step for CH3. These tests actually invoke the bundled
imageio-ffmpeg binary and really encode small MP4 files (kept tiny/fast via
low resolution, fps and shot count) rather than mocking ffmpeg, because the
whole point of this module is proving a real render happens -- a mocked
ffmpeg call would not catch the real subprocess/pipe bugs this module has to
get right (e.g. -shortest closing the pipe early).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import unittest
import wave
from datetime import datetime, timezone
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location(
    "ch3_asset_render_engine", ROOT / "scripts" / "ch3_asset_render_engine.py"
)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)

# Keep every render in this test file small and fast: tiny frame size, low
# fps, short shots. The production defaults (1080x1920 @ 12fps) are exercised
# separately by hand against the real repo, not in the hot test-suite path.
TINY_KW = dict(width=64, height=96, fps=4, seconds_per_shot=0.5)


def _passing_draft(slot_id="CH3-TEST-PASS", n_shots=6):
    snapshot = "Synthetic current source snapshot used only by the render-engine fixture."
    return {
        "slot_id": slot_id,
        "draft_placeholder": False,
        "source_evidence": {
            "schema": "CH3_SOURCE_EVIDENCE_V1",
            "sources": [{
                "source_id": "SRC-TEST-001",
                "title": "Synthetic test source",
                "url": "https://example.test/source",
                "captured_at_utc": datetime.now(timezone.utc).isoformat(),
                "snapshot_text": snapshot,
                "content_sha256": hashlib.sha256(snapshot.encode("utf-8")).hexdigest(),
            }],
            "claims": [{
                "claim_id": "CLAIM-TEST-001",
                "text": "A synthetic claim for render-gate testing.",
                "source_ids": ["SRC-TEST-001"],
            }],
        },
        "hook": "You won't believe what happens in this clip",
        "logline": "An AI-researched synthetic test draft.",
        "shots": [{"shot_id": i, "beat": f"beat {i}", "caption": f"caption {i}"} for i in range(1, n_shots + 1)],
        "voice_roles": ["CH3 RESEARCH DESK"],
        "rights_cleared": True,
        "disclosed_as_ai": True,
    }


def _locked_voice_identity():
    return {
        "host_name": "CH3 RESEARCH DESK",
        "voice_id": "kokoro_onnx:am_michael",
        "identity_state": "OWNER_CONFIRMED_LOCKED",
    }


def _write_wav(path: Path, seconds: float, sample_rate: int = 8000, amplitude: float = 0.7) -> None:
    t = np.linspace(0, seconds, int(sample_rate * seconds), endpoint=False)
    samples = (amplitude * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    pcm = (samples * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())



def _engine():
    """The renderer module, loaded the same way the rest of this file loads it."""
    spec = importlib.util.spec_from_file_location(
        "ch3_asset_render_engine_under_test",
        ROOT / "scripts" / "ch3_asset_render_engine.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRenderShotsVideo:
    def test_renders_a_real_playable_mp4_without_audio(self, tmp_path):
        draft = _passing_draft()
        out = tmp_path / "out.mp4"
        result = engine.render_shots_video(draft, out, **TINY_KW)
        assert result["ok"] is True
        assert out.is_file()
        assert out.stat().st_size > 0
        assert result["had_audio"] is False
        assert result["frames"] == result["frames_planned"]

    def test_renders_with_audio_and_trims_to_shortest_stream(self, tmp_path):
        draft = _passing_draft(n_shots=8)  # 8 * 0.5s = 4.0s of shots
        wav = tmp_path / "voice.wav"
        _write_wav(wav, seconds=1.0)  # audio much shorter than shot duration
        out = tmp_path / "out.mp4"
        result = engine.render_shots_video(draft, out, audio_wav_path=wav, **TINY_KW)
        assert result["ok"] is True
        assert result["had_audio"] is True
        assert result["had_viseme_timing"] is True
        # ffmpeg's -shortest must have trimmed the container to ~1s of audio,
        # not the full 4s of shot-implied video duration.
        probe = _ffprobe_duration(out)
        assert probe is not None
        assert probe < 2.0

    def test_no_shots_in_draft_fails_honestly(self, tmp_path):
        result = engine.render_shots_video({"slot_id": "x", "shots": []}, tmp_path / "o.mp4", **TINY_KW)
        assert result["ok"] is False
        assert result["reason"] == "no_shots_in_draft"

    def test_missing_audio_file_path_is_treated_as_no_audio(self, tmp_path):
        draft = _passing_draft()
        out = tmp_path / "out.mp4"
        result = engine.render_shots_video(
            draft, out, audio_wav_path=tmp_path / "does-not-exist.wav", **TINY_KW
        )
        assert result["ok"] is True
        assert result["had_audio"] is False

    def test_ffmpeg_unavailable_is_reported_not_crashed(self, tmp_path, monkeypatch):
        monkeypatch.setattr(engine, "_ffmpeg_exe", lambda: None)
        result = engine.render_shots_video(_passing_draft(), tmp_path / "o.mp4", **TINY_KW)
        assert result == {"ok": False, "reason": "ffmpeg_unavailable"}


class TestProduceFirstAsset:
    def test_qc_failing_draft_never_renders_or_writes_manifest(self, tmp_path):
        root = _make_root(tmp_path, voice_identity=_locked_voice_identity())
        draft = _passing_draft()
        draft["rights_cleared"] = False
        draft_path = _write_draft(root, draft)
        result = engine.produce_first_asset(draft_path, root=root)
        assert result["ok"] is False
        assert result["reason"] == "qc_failed"
        assert "rights_cleared" in " ".join(result["qc_failures"]) or any(
            "rights" in f for f in result["qc_failures"]
        )
        assert not (root / "ch3" / "production" / "first-asset-manifest.json").is_file()

    def test_qc_passing_draft_renders_and_writes_manifest(self, tmp_path):
        root = _make_root(tmp_path, voice_identity=_locked_voice_identity())
        draft_path = _write_draft(root, _passing_draft())
        result = engine.produce_first_asset(draft_path, root=root)
        assert result["ok"] is True
        manifest_path = root / "ch3" / "production" / "first-asset-manifest.json"
        assert manifest_path.is_file()
        manifest = json.loads(manifest_path.read_text())
        assert manifest["qc_state"] == "pass"
        assert manifest["asset_id"] == "CH3-TEST-PASS"
        # video_path is stored root-relative, same convention as Instagram's
        # render engine, not an absolute sandbox path.
        assert not Path(manifest["video_path"]).is_absolute()
        assert (root / manifest["video_path"]).is_file()

    def test_unselected_voice_identity_fails_qc_and_never_writes_manifest(self, tmp_path):
        pending = {**_locked_voice_identity(), "identity_state": "PENDING"}
        root = _make_root(tmp_path, voice_identity=pending)
        draft_path = _write_draft(root, _passing_draft())
        result = engine.produce_first_asset(draft_path, root=root)
        assert result["ok"] is False
        assert result["reason"] == "qc_failed"

    def test_unreadable_draft_reports_honest_failure(self, tmp_path):
        root = _make_root(tmp_path, voice_identity=_locked_voice_identity())
        bad = root / "bad.json"
        bad.write_text("not json at all {{{")
        result = engine.produce_first_asset(bad, root=root)
        assert result["ok"] is False
        assert result["reason"].startswith("unreadable_draft")

    def test_real_repo_placeholder_draft_is_not_production_ready(self):
        # The saved CH3 example is a structural scaffold, not a finished
        # research-backed script. Its presence must not be mistaken for a
        # production-ready pass. This direct check does not render or write.
        real_draft_path = ROOT / "ch3" / "production" / "drafts" / "CH3-DRAFT-001.json"
        real_voice_path = ROOT / "config" / "ch3-voice-identity.json"
        if not real_draft_path.is_file() or not real_voice_path.is_file():
            pytest.skip("real CH3 draft/voice identity not present in this checkout")
        quality_gate = engine._load_sibling("ch3_quality_gate.py")
        draft = json.loads(real_draft_path.read_text(encoding="utf-8"))
        voice_identity = json.loads(real_voice_path.read_text(encoding="utf-8"))
        report = quality_gate.evaluate_asset(draft, voice_identity=voice_identity)
        if draft.get("draft_placeholder") is True:
            assert report["ok"] is False
            assert any("placeholder" in failure for failure in report["failures"])
        else:
            # The CH3 autopilot persists its latest real draft at this path
            # ([skip ci] state commits). A real draft must not masquerade as
            # the placeholder example; the placeholder refusal itself is
            # covered by the synthetic cases above.
            assert draft.get("draft_placeholder") in (None, False)
            assert isinstance(report.get("ok"), bool)


def _ffprobe_duration(path: Path) -> float | None:
    import subprocess

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    proc = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True)
    for line in proc.stderr.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            # "Duration: 00:00:01.00, start: ..."
            hms = line.split(",")[0].split(":", 1)[1].strip()
            h, m, s = hms.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return None


def _make_root(tmp_path: Path, *, voice_identity: dict) -> Path:
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    for name in ("ch3_quality_gate.py", "ch3_fact_check_gate.py", "ch1_launch_schedule_gate.py"):
        (root / "scripts" / name).write_text((ROOT / "scripts" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "ch3-voice-identity.json").write_text(json.dumps(voice_identity), encoding="utf-8")
    rights_ledger = ROOT / "config" / "ch3-asset-rights-ledger.json"
    (root / "config" / "ch3-asset-rights-ledger.json").write_bytes(rights_ledger.read_bytes())
    return root


def _write_draft(root: Path, draft: dict) -> Path:
    draft_dir = root / "ch3" / "production" / "drafts"
    draft_dir.mkdir(parents=True, exist_ok=True)
    path = draft_dir / f"{draft['slot_id']}.json"
    path.write_text(json.dumps(draft), encoding="utf-8")
    return path


class TestCLI:
    def test_main_with_no_args_defaults_to_the_real_repo_draft_path(self, monkeypatch, capsys):
        # Verifies CLI wiring only (via a stub) -- does not actually render,
        # so this never writes into the real repo as a side effect.
        captured = {}

        def fake_produce(draft_path, **kwargs):
            captured["draft_path"] = draft_path
            return {"ok": True, "manifest_written": True, "manifest_path": "x"}

        monkeypatch.setattr(engine, "produce_first_asset", fake_produce)
        rc = engine.main([])
        assert rc == 0
        assert captured["draft_path"] == ROOT / "ch3" / "production" / "drafts" / "CH3-DRAFT-001.json"
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is True


class TestCameraLegsAreBannedAndMotionIsReal:
    """Owner ban, active-path fix 2026-12-17: zoom/pan on the plate is
    banned primary AND fallback; the in-scene layer must carry the
    motion honestly (it is pure PIL, so it never depended on the studio
    import). Replaces the old fallback-ken-burns tests, which asserted
    the now-banned behavior.
    """

    def test_static_plate_never_moves(self):
        """Same plate in -> byte-identical out: no progress, no camera."""
        from PIL import Image

        img = Image.new("RGB", (1080, 1920), (30, 30, 40))
        a = engine._ch3_static_plate(
            img, width=360, height=640, darken_top=0.42, darken_bottom=0.66)
        b = engine._ch3_static_plate(
            img, width=360, height=640, darken_top=0.42, darken_bottom=0.66)
        assert a.size == b.size == (360, 640)
        assert a.tobytes() == b.tobytes()
        # no camera parameters exist on the leg at all
        import inspect

        params = set(inspect.signature(engine._ch3_static_plate).parameters)
        for camera_param in ("progress", "zoom", "pan", "shot_index", "shot_progress"):
            assert camera_param not in params, camera_param

    def test_cinema_frame_has_no_camera_legs(self):
        """AST enforcement: the composer never calls a zoom/pan renderer,
        and the old inline fallback is gone from the module."""
        import ast
        import inspect

        tree = ast.parse(inspect.getsource(engine._ch3_cinema_frame))
        called = {
            node.func.attr if isinstance(node.func, ast.Attribute)
            else node.func.id if isinstance(node.func, ast.Name) else ""
            for node in ast.walk(tree) if isinstance(node, ast.Call)
        }
        for banned in ("render_ken_burns_frame", "_ch3_fallback_ken_burns"):
            assert banned not in called, f"{banned} must not be reachable from the composer"
        assert not hasattr(engine, "_ch3_fallback_ken_burns")

    def test_scene_motion_layer_clears_the_qc_floor_without_a_camera(self):
        """Honest motion contract: pairs 0.45s apart through the real
        composer layers must clear the media-QC floor (0.75) and the
        strict floor (1.25) on MAX pair delta, from scene motion alone."""
        from PIL import Image, ImageDraw

        size = (360, 640)

        def canvas(t):
            base = Image.new("RGBA", size, (10, 14, 22, 255))
            layer = Image.new("RGBA", size, (0, 0, 0, 0))
            engine._ch3_draw_scene_motion(
                ImageDraw.Draw(layer, "RGBA"), width=size[0], height=size[1],
                t=t, seed=7)
            return Image.alpha_composite(base, layer).convert("L")

        deltas = []
        for a, b in ((0.0, 0.45), (3.0, 3.45), (6.0, 6.45), (9.0, 9.45)):
            pa, pb = canvas(a).tobytes(), canvas(b).tobytes()
            deltas.append(sum(abs(x - y) for x, y in zip(pa, pb)) / len(pa))
        assert max(deltas) >= 1.25, deltas
        assert sum(deltas) / len(deltas) >= 0.75, deltas


class TheFallbackAudioIsLevelledLikeTheNarratedOneTests(unittest.TestCase):
    """Both audio paths must hand the encoder the same loudness contract.

    Measured on a real fallback render before this test existed: -36.0 dB mean
    and -26.6 dB peak, against a -34/-18 floor. Channel media QC rejected the
    file -- correctly. The cause was that only the narrated path ran loudnorm.
    """

    def test_a_fallback_pad_is_normalised_before_it_is_returned(self):
        import subprocess
        import tempfile

        engine = _engine()
        if not engine._ffmpeg_exe():
            raise unittest.SkipTest("ffmpeg unavailable")

        draft = {
            "shots": [{"narration": f"line {i}"} for i in range(6)],
            "edition_index": 1,
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fallback.mp4"
            result = engine.render_ch3_cinema_short(
                draft, out, enable_tts=False, require_tts=False,
            )
            self.assertTrue(result["ok"], result)
            self.assertFalse(result["used_tts"])

            ffmpeg = engine._ffmpeg_exe()
            probe = subprocess.run(
                [ffmpeg, "-i", str(out), "-af", "volumedetect", "-f", "null", "-"],
                capture_output=True, text=True, timeout=120,
            )
            self.assertIn("mean_volume", probe.stderr, probe.stderr[-400:])
            import re

            mean = float(re.search(r"mean_volume:\s*(-?[\d.]+) dB", probe.stderr).group(1))
            peak = float(re.search(r"max_volume:\s*(-?[\d.]+) dB", probe.stderr).group(1))
            # Same floors channel media QC applies.
            self.assertGreater(mean, -34.0, f"mean {mean} dB is too quiet")
            self.assertGreater(peak, -18.0, f"peak {peak} dB is too quiet")

    def test_the_silent_fallback_still_produces_a_playable_file(self):
        engine = _engine()
        if not engine._ffmpeg_exe():
            raise unittest.SkipTest("ffmpeg unavailable")
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fallback.mp4"
            result = engine.render_ch3_cinema_short(
                {"shots": [{"narration": "one"} for _ in range(6)], "edition_index": 1},
                out, enable_tts=False, require_tts=False,
            )
            self.assertTrue(result["ok"], result)
            self.assertGreater(out.stat().st_size, 1024)


class ScenePlateVarietyTests(unittest.TestCase):
    """CH3 draws a different plate per shot; nothing used to check that.

    `_scene_plate` indexes SCENE_PALETTES by `shot_index % len(...)`, so variety
    was a property of the code rather than something anyone measured. A property
    nobody measures can silently stop being true -- a palette list edited down to
    one entry, or a caller passing a constant index, would have produced a static
    slideshow and every existing test would still have passed.

    These tests hash the actual drawn pixels, which is the question a viewer asks:
    do consecutive shots show different pictures?
    """

    def _plates(self, n):
        from scripts import ch3_asset_render_engine as engine
        return engine._plate_fingerprints(
            {i: engine._scene_plate(80, 120, i) for i in range(n)}
        )

    def test_consecutive_shots_are_visually_distinct(self):
        digests = self._plates(8)
        self.assertEqual(len(digests), 8)
        self.assertEqual(len(set(digests)), 8)

    def test_fingerprints_are_stable_for_the_same_index(self):
        # Deterministic drawing: the same shot index must hash the same every run,
        # otherwise the evidence itself is noise.
        self.assertEqual(self._plates(4), self._plates(4))

    def test_variety_survives_the_palette_wrap(self):
        # Only 5 palettes, but the bloom position also depends on the index, so a
        # shot past the wrap must not be a pixel-copy of an earlier one.
        from scripts import ch3_asset_render_engine as engine
        digests = engine._plate_fingerprints({
            0: engine._scene_plate(80, 120, 0),
            1: engine._scene_plate(80, 120, len(engine.SCENE_PALETTES)),
        })
        self.assertNotEqual(digests[0], digests[1])

    def test_a_degenerate_palette_set_would_be_detected(self):
        # If every shot drew the same plate, the fingerprints must say so. This is
        # the failure the old tests could not see.
        from scripts import ch3_asset_render_engine as engine
        one = engine._scene_plate(80, 120, 0)
        digests = engine._plate_fingerprints({i: one for i in range(6)})
        self.assertEqual(len(set(digests)), 1)
        distinct = len(set(d for d in digests if d))
        self.assertLess(distinct / len(digests), 0.5)


class OwnerVisualDirectionTests(unittest.TestCase):
    """Owner direction 2026-12-14: no equalizer bars, no Wikimedia images.

    "wikimedia nhi ... na equiliser video k andar" -- source-level contracts
    so a future refactor cannot quietly bring either back.
    """

    def _engine_source(self) -> str:
        from pathlib import Path as _P
        from scripts import ch3_asset_render_engine as engine
        return _P(engine.__file__).read_text(encoding="utf-8")

    def test_no_equalizer_or_spectrum_bars_in_the_renderer(self):
        src = self._engine_source()
        self.assertNotIn("n_bars", src)
        self.assertNotIn("audio-reactive spectrum", src)
        self.assertNotIn("eq_max_h", src)

    def test_every_visual_fetch_disables_wikimedia(self):
        src = self._engine_source()
        self.assertIn("allow_wikimedia=False", src)
        # both the batch call and the single-fetch fallback must carry it
        self.assertGreaterEqual(src.count("allow_wikimedia=False"), 2)

    def test_duplicate_picture_dedupe_runs_before_compose(self):
        # NASA edition (run 49317935610): four shots shared one editorial
        # query -> one photo -> media QC refused at2 distinct/137. The
        # content-hash pass must stay in the renderer, and it must record
        # the replacement plate's hash too (or a plate collision slips
        # through as a duplicate).
        src = self._engine_source()
        self.assertIn("_seen_picture_hashes", src)
        self.assertIn("single_picture_video", src)  # the failure it prevents, cited
        # replacement hash is re-recorded inside the dup branch
        dup_branch = src.split("if _digest in _seen_picture_hashes:")[1]
        self.assertIn("_seen_picture_hashes.add(_digest)", dup_branch.split("# Build speech-weighted")[0])


class HeadlineWrapTests(unittest.TestCase):
    """Edition39 shipped headlines cropped mid-word at the right frame edge
    ("DRAGON'S BELLY MANGA" -> "MANG", "AT ANIME" -> "AT ANIM") because the
    wrap counted characters (textwrap width=20) instead of pixels. Every line
    the helper returns must fit the measured budget at production metrics."""

    def _font(self, size: int = 73):
        return engine._ch3_load_font(size)

    def test_production_headlines_never_exceed_the_pixel_budget(self):
        font = self._font(73)
        box = 902  # width1080 - tx105 - pad73 - stroke halo - margin
        for headline in (
            "K MANGA ADDS DOWNTIME IN THE DRAGON'S BELLY MANGA",
            "RESEARCHERS AT ANIME NEWS",
            "WATCH HOW ANIME NEWS REPORTED THE DISCOVERY",
            "THAT DISCOVERY SHIFTS HOW EXPERTS LOOK AT K MANGA",
        ):
            lines = engine._ch3_wrap_headline(headline, font, box)
            self.assertTrue(lines, headline)
            for line in lines:
                self.assertLessEqual(font.getlength(line), box, f"{line!r} overflows {headline!r}")
            # no word lost and no mid-word break
            self.assertEqual(" ".join(lines).split(), headline.split())

    def test_a_single_oversized_word_is_split_not_cropped(self):
        font = self._font(73)
        box = 200
        word = "SUPERCOLLIDERMEGASTRUCTURE"
        lines = engine._ch3_wrap_headline(word, font, box)
        self.assertGreater(len(lines), 1)
        for line in lines:
            self.assertLessEqual(font.getlength(line), box)
        self.assertEqual("".join(lines), word)

    def test_short_headline_stays_on_one_line(self):
        font = self._font(73)
        lines = engine._ch3_wrap_headline("FOLLOW DEEP TRACE", font, 902)
        self.assertEqual(lines, ["FOLLOW DEEP TRACE"])


class VisualSourceDiagnosticsTests(unittest.TestCase):
    """A CH3 run that fell back to procedural plates must say so where the
    API can read it back: the ::notice:: annotation and the result dict."""

    def test_summary_counts_sources_and_drains_fetch_failures_once(self):
        class _Studio:
            def __init__(self):
                self._failures = ["openverse:empty_results", "pollinations:http429"]

            def take_fetch_failures(self):
                drained, self._failures = self._failures, []
                return drained

        render = {
            "visual_sources": [
                "procedural_studio",
                "pollinations_flux",
                "procedural_studio",
            ]
        }
        studio = _Studio()
        summary = engine.visual_source_summary(render, studio)
        self.assertEqual(
            summary["visual_source_counts"],
            {"procedural_studio": 2, "pollinations_flux": 1},
        )
        self.assertEqual(summary["visual_sources"], render["visual_sources"])
        self.assertEqual(
            summary["fetch_failures"],
            ["openverse:empty_results", "pollinations:http429"],
        )
        # draining is one-shot: the next summary sees an empty ledger
        self.assertEqual(
            engine.visual_source_summary(render, studio)["fetch_failures"], []
        )

    def test_summary_tolerates_missing_studio_and_missing_sources(self):
        summary = engine.visual_source_summary({}, None)
        self.assertEqual(
            summary,
            {"visual_sources": [], "visual_source_counts": {}, "fetch_failures": []},
        )

    def test_cinema_path_surfaces_diagnostics_in_result_and_notice(self):
        source = (ROOT / "scripts" / "ch3_asset_render_engine.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("visual_source_summary(render, _ch3_studio_mod())", source)
        self.assertIn("::notice::CH3 visual sources counts=", source)
        self.assertIn('"visual_diagnostics": diagnostics', source)


class SceneMotionTests(unittest.TestCase):
    """Owner 2026-12-15: zoom/pan/transition are NOT scene movement.

    "Sirf still image par zoom, pan ya transition ko actual scene movement
    mat samajhna" -- the scene itself must move (dust in the air, light
    drifting through the room) independent of the camera. These tests pin
    the motion layer's three promises: it advances with time on a locked
    canvas, it is deterministic at a fixed instant, and its signature can
    never absorb a camera input.
    """

    def _canvas(self, t: float, seed: int = 7, size=(360, 640)):
        # mirrors the composer: motion on a transparent layer, then an
        # alpha composite (PIL's RGBA draw stores raw alpha; a bare
        # convert("RGB") would drop it and blast the bands at full strength)
        from PIL import Image, ImageDraw

        from scripts import ch3_asset_render_engine as engine

        base = Image.new("RGBA", size, (10, 14, 22, 255))
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        engine._ch3_draw_scene_motion(
            ImageDraw.Draw(layer, "RGBA"), width=size[0], height=size[1], t=t, seed=seed
        )
        return Image.alpha_composite(base, layer)

    def test_motion_advances_with_time_on_a_locked_canvas(self):
        early = self._canvas(0.0)
        later = self._canvas(1.5)
        self.assertNotEqual(
            early.tobytes(),
            later.tobytes(),
            "the scene must move while the camera argument stays absent",
        )

    def test_motion_is_deterministic_at_a_fixed_instant(self):
        self.assertEqual(self._canvas(2.0).tobytes(), self._canvas(2.0).tobytes())

    def test_signature_carries_no_camera_inputs(self):
        import inspect

        from scripts import ch3_asset_render_engine as engine

        params = set(inspect.signature(engine._ch3_draw_scene_motion).parameters)
        self.assertTrue({"draw", "width", "height", "t", "seed"} <= params)
        for camera_param in ("progress", "zoom", "scale", "pan", "crop", "shot_progress"):
            self.assertNotIn(camera_param, params)

    def test_adjacent_instants_change_gently_no_flicker(self):
        # half a second apart: the scene differs (motion is real) but only
        # slightly (atmosphere, not a strobe or a distracting effect)
        import statistics

        from PIL import ImageChops

        a = self._canvas(1.0).convert("L")
        b = self._canvas(1.5).convert("L")
        diff = ImageChops.difference(a, b)
        hist = diff.histogram()
        total = sum(hist)
        mean_delta = sum(i * c for i, c in enumerate(hist)) / total
        changed = sum(c for i, c in enumerate(hist) if i > 8) / total
        self.assertGreater(changed, 0.0, "half a second must show movement")
        self.assertLess(mean_delta, 12.0, "movement must stay gentle")
        self.assertLess(changed, 0.6, "no frame-wide strobe")

    def test_no_flicker_adjacent_frames_keep_the_motion_smooth(self):
        # a single video frame apart (1/24s): pixels may barely move, but
        # nothing may jump -- smooth by construction
        from PIL import ImageChops

        a = self._canvas(1.0).convert("L")
        b = self._canvas(1.0 + 1 / 24).convert("L")
        diff = ImageChops.difference(a, b)
        hist = diff.histogram()
        total = sum(hist)
        mean_delta = sum(i * c for i, c in enumerate(hist)) / total
        self.assertLess(mean_delta, 3.0)

    def test_motion_stays_subtle_over_the_backdrop(self):
        # owner bar: atmosphere, not an effect. Composited over a dark
        # plate the whole layer may lift luminance only slightly -- a loud
        # band or a strobe would blow this budget.
        from PIL import Image, ImageDraw

        from scripts import ch3_asset_render_engine as engine

        size = (360, 640)
        bare = Image.new("RGBA", size, (10, 14, 22, 255)).convert("L")
        with_motion = self._canvas(1.0).convert("L")
        hb, hm = bare.histogram(), with_motion.histogram()
        total = sum(hm)
        mean_bare = sum(i * c for i, c in enumerate(hb)) / sum(hb)
        mean_motion = sum(i * c for i, c in enumerate(hm)) / total
        lift = mean_motion - mean_bare
        self.assertGreater(lift, 0.0, "the layer must actually draw")
        self.assertLess(lift, 6.0, "atmosphere only: luminance lift stays tiny")


class VideoBrollFrameTests(unittest.TestCase):
    """Decoded b-roll frames: index math stays in shot time, and the
    extractor either returns a usable frame sequence or honestly [] (the
    still legs remain the fallback)."""

    def test_every_beat_is_anime_styled_and_lead_photo_is_dropped(self):
        """Owner direction 2026-12-16: animated start to finish, one
        consistent anime style, no photo looks. Since run 49733128218
        (an AI answer came back off-style) the animated channel never
        calls the remote batch at all -- decisive: batch spy must stay
        empty, every fill must be the anime plate, and the cinematic
        photo plate must stay unreachable (so no lead photo can ever
        be fetched)."""
        import shutil
        import subprocess as sp
        import tempfile as _tempfile
        from unittest import mock

        from PIL import Image

        from scripts import ch3_asset_render_engine as engine
        from scripts import empire_studio_assets as studio

        ffmpeg = engine._ffmpeg_exe()
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        tmp = Path(_tempfile.mkdtemp())
        # Run 56: painted plates moved to private Drive storage and
        # CI points CH3_PLATES_DIR at the fetched copy. This test
        # proves the library-absent contract (every beat anime),
        # so the override must not leak in.
        import os
        _plates_override = os.environ.pop("CH3_PLATES_DIR", None)
        try:
            captured: list[dict] = []

            def fake_batch(specs, **kw):
                captured.extend(dict(sp_) for sp_ in specs)
                return [{"ok": False, "reason": "must-not-run"} for _ in specs]

            draft = {
                "shots": [{"narration": f"line {i}"} for i in range(6)],
                "edition_index": 41,
                "lead_image_url": "https://www.nasa.gov/lead.jpg",
                "topic_id": "test-every-beat",
            }
            anime_calls: list[int] = []
            cinematic_calls: list[int] = []
            real_anime = engine._ch3_anime_backdrop
            real_cinematic = engine._ch3_cinematic_backdrop

            def spy_anime(w, h, s_idx, e_idx):
                anime_calls.append(s_idx)
                return real_anime(w, h, s_idx, e_idx)

            def spy_cinematic(w, h, s_idx, e_idx):
                cinematic_calls.append(s_idx)
                return real_cinematic(w, h, s_idx, e_idx)

            with mock.patch.object(studio, "fetch_cinematic_visuals_batch", side_effect=fake_batch),                     mock.patch.object(engine, "_ch3_anime_backdrop", side_effect=spy_anime),                     mock.patch.object(engine, "_ch3_cinematic_backdrop", side_effect=spy_cinematic):
                result = engine.render_ch3_cinema_short(
                    draft, tmp / "out.mp4", fps=12, width=540, height=960,
                    enable_tts=False, require_tts=False, root=tmp,
                )
            self.assertTrue(result.get("ok"), result)
            # No remote picture request at all: with the batch unreachable
            # there is nowhere for a real-photo lead to be fetched from.
            self.assertEqual(captured, [], captured)
            # Every beat (lead included) is drawn as the anime plate.
            self.assertEqual(sorted(anime_calls), list(range(6)), anime_calls)
            # The cinematic photo plate stays a photo-context-only path.
            self.assertEqual(cinematic_calls, [], cinematic_calls)
        finally:
            if _plates_override is not None:
                os.environ["CH3_PLATES_DIR"] = _plates_override
            shutil.rmtree(tmp, ignore_errors=True)

    def test_cinematic_backdrop_is_topic_matched_and_distinct(self):
        """Photo-beat backup: cinematic SPACE plate (owner bar: backups
        quality + topic-matching, never off-topic editorial cards on a
        space channel). Distinct across shots (8x8 min pairwise >=6) and
        never renders text."""
        from scripts import ch3_asset_render_engine as engine

        worst = 99
        for edition in (41, 7, 34):
            sigs = []
            for i in range(6):
                img = engine._ch3_cinematic_backdrop(540, 960, i, edition)
                self.assertEqual(img.size, (540, 960))
                sigs.append(list(img.convert("L").resize((8, 8)).getdata()))
            diffs = [
                sum(abs(a - b) for a, b in zip(sigs[i], sigs[j])) // 64
                for i in range(6)
                for j in range(i + 1, 6)
            ]
            worst = min(worst, min(diffs))
        self.assertGreaterEqual(worst, 6, worst)

    def test_animated_fill_never_reaches_the_cinematic_photo_plate(self):
        """When every source misses on a NON-anime beat, the fill must be
        the topic-matched cinematic plate -- the editorial document card
        is off-topic on the space channel (owner bar 2026-12-15)."""
        import shutil
        import tempfile as _tempfile
        from unittest import mock

        from PIL import Image

        from scripts import ch3_asset_render_engine as engine
        from scripts import empire_studio_assets as studio

        ffmpeg = engine._ffmpeg_exe()
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        tmp = Path(_tempfile.mkdtemp())
        try:
            def fake_batch(specs, **kw):
                # every source misses -> the fill path must carry the shot
                return [{"ok": False, "reason": "test"} for _ in specs]

            draft = {
                "shots": [{"narration": f"line {i}"} for i in range(6)],
                "edition_index": 41,
                "topic_id": "test-animated-fill",
            }
            captured = []
            real_cinematic = engine._ch3_cinematic_backdrop

            def spy(w, h, s_idx, e_idx):
                captured.append(s_idx)
                return real_cinematic(w, h, s_idx, e_idx)

            with mock.patch.object(studio, "fetch_cinematic_visuals_batch", side_effect=fake_batch), \
                    mock.patch.object(engine, "_ch3_cinematic_backdrop", side_effect=spy):
                result = engine.render_ch3_cinema_short(
                    draft, tmp / "out.mp4", fps=12, width=540, height=960,
                    enable_tts=False, require_tts=False, root=tmp,
                )
            self.assertTrue(result.get("ok"), result)
            # Every beat is anime-styled on CH3 now: the fill must route
            # ALL missing shots to the anime plate. The cinematic space
            # plate stays tested as a photo-context capability but is
            # unreachable from this channel's fill path.
            self.assertEqual(captured, [], captured)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_anime_plate_is_distinct_and_textless(self):
        """Media-QC contract (PR-B): CHANNEL_MEDIA_QC_V1 samples the
        RENDERED video, greyscales to 8x8, and counts a new picture only
        when mean-abs-diff > 26.0 -- run 49728010631 failed fail-closed
        with 4 < 6 because raw-plate variety collapsed after render.
        Post camera-ban (2026-12-17) the rendered plate leg is the
        STATIC fit + scrim, so distinctness must come from the plates
        themselves: assert every cross-archetype rendered pair clears
        the gate with margin.
        """
        from scripts import ch3_asset_render_engine as engine

        def rendered_sig(idx):
            plate = engine._ch3_anime_backdrop(1080, 1920, idx, 41)
            frame = engine._ch3_static_plate(
                plate, width=1080, height=1920,
                darken_top=0.42, darken_bottom=0.66)
            return list(frame.convert("L").resize((8, 8)).getdata())

        # The plate leg is static now: progress no longer changes the
        # frame, so both historical sample points yield the same signature
        # (clustering still demands 6 genuinely distinct archetype plates).
        sigs = [(i, p, rendered_sig(i))
                for i in range(6) for p in (0.15, 0.85)]
        cross = [sum(abs(a - b) for a, b in zip(sigs[x][2], sigs[y][2])) / 64.0
                 for x in range(len(sigs)) for y in range(x + 1, len(sigs))
                 if sigs[x][0] != sigs[y][0]]
        # QC threshold is 26.0; >= 28 keeps render/edition jitter above it
        # (measured floor across editions: 30.5).
        self.assertGreaterEqual(min(cross), 28.0, cross)
        # Greedy clustering exactly as count_distinct_pictures does it.
        distinct = []
        for _, _, sig in sigs:
            nearest = min((sum(abs(a - b) for a, b in zip(sig, d)) / 64.0
                           for d in distinct), default=999.0)
            if nearest > 26.0:
                distinct.append(sig)
        self.assertGreaterEqual(len(distinct), 6, len(distinct))
        # size sanity + RGB
        img = engine._ch3_anime_backdrop(540, 960, 2, 41)
        self.assertEqual(img.size, (540, 960))

    def test_video_broll_is_gated_off_on_the_animated_channel(self):
        """Owner direction 2026-12-16: CH3 = animated start to finish,
        no real-person footage, no random video clips, no photo looks.
        The archive.org and remote-image machinery stays wired (future
        photo context) but an all-anime render must never call EITHER
        -- decisive: spy on both fetches. Run 49733128218 showed the
        AI leg answering off-style once (photoreal astronaut frame from
        pollinations_flux), so the batch gate matters as much as the
        video gate."""
        import shutil
        import subprocess as sp
        import tempfile as _tempfile
        from unittest import mock

        from PIL import Image

        from scripts import ch3_asset_render_engine as engine
        from scripts import empire_studio_assets as studio

        ffmpeg = engine._ffmpeg_exe()
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        tmp = Path(_tempfile.mkdtemp())
        try:
            red = tmp / "red.mp4"
            sp.run(
                [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi",
                 "-i", "color=c=red:size=320x180:rate=24:duration=3",
                 str(red)],
                check=True, timeout=60,
            )

            batch_calls = []

            def fake_batch(specs, **kw):
                batch_calls.append(len(specs))
                out = []
                for sp_spec in specs:
                    kp = Path(sp_spec["out_path"])
                    kp.parent.mkdir(parents=True, exist_ok=True)
                    Image.new("RGB", (360, 640), (0, 200, 0)).save(kp)
                    out.append({"ok": True, "source": "test_still", "path": str(kp)})
                return out

            video_calls = []

            def spy_video(query, out_path, **kw):
                video_calls.append(query)
                shutil.copy(red, out_path)
                return {"ok": True, "bytes": int(out_path.stat().st_size)}

            draft = {
                "shots": [{"narration": f"line {i}"} for i in range(4)],
                "edition_index": 1,
                "topic_id": "test-video-gate",
            }
            out_mp4 = tmp / "out.mp4"
            with mock.patch.object(studio, "fetch_cinematic_visuals_batch", side_effect=fake_batch), \
                    mock.patch.object(studio, "fetch_video_broll", side_effect=spy_video):
                # min(w,h) >= 500 gates allow_remote: this canvas runs
                # every remote leg the engine is willing to call
                result = engine.render_ch3_cinema_short(
                    draft, out_mp4, fps=12, width=540, height=960,
                    enable_tts=False, require_tts=False, root=tmp,
                )
            self.assertTrue(result.get("ok"), result)
            self.assertEqual(
                video_calls, [],
                "real-footage b-roll must never run on the animated channel",
            )
            self.assertEqual(
                batch_calls, [],
                "remote image batch must never run on the animated channel "
                "(an AI answer can come back off-style -- run 49733128218)",
            )
            self.assertTrue(out_mp4.is_file())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_frame_index_advances_and_loops(self):
        from scripts import ch3_asset_render_engine as engine

        self.assertEqual(engine._video_frame_index(0.0, 48), 0)
        self.assertEqual(engine._video_frame_index(0.5, 48), 12)
        # past the end wraps (looping clip), never IndexError
        self.assertEqual(engine._video_frame_index(99.0, 48), 99 * 24 % 48)
        self.assertEqual(engine._video_frame_index(-1.0, 48), 0)
        self.assertEqual(engine._video_frame_index(1.0, 0), 0)

    def test_extractor_returns_sized_frames_or_empty(self):
        import subprocess as sp
        import tempfile

        from scripts import ch3_asset_render_engine as engine

        ffmpeg = engine._ffmpeg_exe()
        if not ffmpeg:
            self.skipTest("ffmpeg unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "src.mp4"
            #2 seconds of test pattern at320x180 (landscape -> cover-crop)
            sp.run(
                [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi",
                 "-i", "testsrc2=duration=2:size=320x180:rate=24",
                 str(clip)],
                check=True, timeout=60,
            )
            frames = engine._extract_video_frames(
                clip, Path(tmp) / "seq", width=360, height=640
            )
            self.assertGreaterEqual(len(frames), 8)
            from PIL import Image

            im = Image.open(frames[0])
            self.assertEqual(im.size, (360, 640), "cover-crop must fill the canvas")

    def test_extractor_fails_closed_on_missing_clip(self):
        import tempfile

        from scripts import ch3_asset_render_engine as engine

        if not engine._ffmpeg_exe():
            self.skipTest("ffmpeg unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            frames = engine._extract_video_frames(
                Path(tmp) / "nope.mp4", Path(tmp) / "seq", width=360, height=640
            )
        self.assertEqual(frames, [])


class PaintedPlateLibraryTests(unittest.TestCase):
    def setUp(self):
        from scripts import ch3_asset_render_engine as engine

        self.engine = engine
        self.library = engine._ch3_plate_library(engine.ROOT)

    def _pick(self, headline, lines):
        return self.engine._ch3_choose_plates(
            {"source_headline": headline, "shots": [{"narration": x} for x in lines]},
            self.library)

    def test_manifest_matches_the_committed_files(self):
        import hashlib

        self.assertGreaterEqual(len(self.library), 10)
        for name, meta in self.library.items():
            self.assertEqual(hashlib.sha256(meta["path"].read_bytes()).hexdigest(),
                             meta["sha256"], name)

    def test_moon_story_gets_six_distinct_space_plates_and_no_mars(self):
        picked = self._pick("NASA Looks Ahead to Moon Base Mission Control",
                            ["Apollo flight director", "a", "b", "c", "d", "e"])
        self.assertEqual(len(set(picked)), 6)
        self.assertNotIn(None, picked)
        self.assertIn("moon_base", picked)
        self.assertIn("mission_control", picked)
        self.assertNotIn("mars", picked)

    def test_line_gets_the_plate_it_names(self):
        picked = self._pick("Ocean satellite tracks storms", ["The satellite passes over", "The ocean warms"])
        self.assertEqual(picked, ["earth_orbit", "climate_ocean"])

    def test_two_plates_that_look_the_same_never_share_a_video(self):
        # The story whose finished video was refused on 2026-12-24 with five pictures out of six.
        twins = self.engine._ch3_plate_twins(self.library)
        self.assertIn("rocket_launch", twins["science_lab"])
        picked = self._pick("Astronauts make spacewalk to replace station cooling pump",
                            ["A rocket launch carried the pump", "The laboratory on the station", "Mission control watched",
                             "a", "b", "c"])
        self.assertEqual(len(set(picked)), 6)
        self.assertNotIn(None, picked)
        for name in picked:
            self.assertFalse(twins[name] & set(picked), name)

    def test_unrelated_story_never_gets_space_art(self):
        picked = self._pick("Why people said yes", ["They paid for it", "Nothing else is known", "x"])
        self.assertEqual([p for p in picked if p], ["data_desk"])
        # whole words only: "said"/"paid" must not count as "AI"

    def test_missing_library_is_empty_not_an_error(self):
        import os
        import tempfile

        # The CI fetched-copy override must not leak into the
        # missing-library contract (Run 56: plates live in private
        # Drive storage; CH3_PLATES_DIR points at the fetched copy).
        override = os.environ.pop("CH3_PLATES_DIR", None)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(self.engine._ch3_plate_library(Path(tmp)), {})
        finally:
            if override is not None:
                os.environ["CH3_PLATES_DIR"] = override

    def test_plate_moves_locally_without_camera_travel(self):
        import numpy as np
        from PIL import Image

        meta = self.library["climate_ocean"]
        img = Image.open(meta["path"]).convert("RGB")
        living = self.engine._Ch3LivingPlate(img, meta, 540, 960)
        a = np.asarray(living.frame(0.0), dtype=np.int16)
        b = np.asarray(living.frame(1.2), dtype=np.int16)
        diff = np.abs(a - b).mean(axis=2)
        self.assertGreater(diff[620:].mean(), 0.75)   # the sea moves
        # The headland and ship above the sea are not bent or shifted.
        self.assertLess((diff[450:530] > 12).mean(), 0.05)


def _frame_hashes(ffmpeg: str, video: Path, w: int = 120, h: int = 213) -> list[str]:
    import subprocess as _sp
    raw = _sp.run([ffmpeg, "-i", str(video), "-vf", f"scale={w}:{h},format=gray",
                   "-f", "rawvideo", "-"], capture_output=True, timeout=300)
    fs = w * h
    data = raw.stdout
    return [hashlib.sha256(data[i * fs:(i + 1) * fs]).hexdigest()[:12]
            for i in range(len(data) // fs)]


class CinemaFps60Tests(unittest.TestCase):
    """Run 47: asli 60fps. The cinema renderer draws every frame from
    continuous time, so fps=60 must yield 60 genuinely distinct pictures
    per second -- measured on the encoded file, not the parameters."""

    def test_fps_resolution_order(self):
        import os
        engine = _engine()
        saved = os.environ.pop("CH3_RENDER_FPS", None)
        try:
            self.assertEqual(engine._ch3_resolve_fps(None, engine.CH3_CINEMA_FPS), 24)
            self.assertEqual(engine._ch3_resolve_fps(60, 24), 60)
            os.environ["CH3_RENDER_FPS"] = "60"
            self.assertEqual(engine._ch3_resolve_fps(None, 24), 60)
            self.assertEqual(engine._ch3_resolve_fps(30, 24), 30)  # explicit wins
            os.environ["CH3_RENDER_FPS"] = "garbage"
            self.assertEqual(engine._ch3_resolve_fps(None, 24), 24)
            os.environ["CH3_RENDER_FPS"] = "999"
            self.assertEqual(engine._ch3_resolve_fps(None, 24), 24)
        finally:
            if saved is None:
                os.environ.pop("CH3_RENDER_FPS", None)
            else:
                os.environ["CH3_RENDER_FPS"] = saved

    def test_cinema_render_at_60fps_is_fully_distinct(self):
        import subprocess as _sp
        import tempfile

        engine = _engine()
        if not engine._ffmpeg_exe():
            raise unittest.SkipTest("ffmpeg unavailable")
        draft = {
            "shots": [
                {"narration": "The signal arrived before dawn over the valley",
                 "caption": "Signal before dawn", "beat": "brief-one",
                 "on_screen": "SIGNAL BEFORE DAWN"},
                {"narration": "Instruments recorded a pattern no one expected",
                 "caption": "Pattern recorded", "beat": "brief-two",
                 "on_screen": "PATTERN RECORDED"},
            ],
            "edition_index": 1,
            "topic_id": "fps60-proof",
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "ch3-60.mp4"
            result = engine.render_ch3_cinema_short(
                draft, out, width=240, height=426, fps=60,
                enable_tts=False, require_tts=False,
            )
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["fps"], 60)
            self.assertEqual(result["frames"], 480)  # no-TTS fallback: 2 shots x 4s
            ffmpeg = engine._ffmpeg_exe()
            probe = _sp.run([ffmpeg, "-i", str(out)], capture_output=True, text=True, timeout=120)
            self.assertIn("60 fps", probe.stderr, probe.stderr[-400:])
            hashes = _frame_hashes(ffmpeg, out)
            self.assertEqual(len(hashes), 480)
            distinct = sum(1 for a, b in zip(hashes, hashes[1:]) if a != b)
            # Locally measured 479/479 (100%); 95% floor leaves encoder headroom
            # while still failing any duplicated-frame upsample.
            self.assertGreaterEqual(distinct / (len(hashes) - 1), 0.95)
