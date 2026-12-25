import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import production_scoreboard as sb
from scripts import production_scoreboard as scoreboard


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class ProductionScoreboardTests(unittest.TestCase):
    def _root(self, tmp: Path, *, live: dict | None = None) -> Path:
        _write(tmp / "state" / "one-roof-live.json", live or {
            "endpoint": "https://example.invalid/one-roof",
            "container_live": True,
            "contracts_valid": False,
            "one_roof_state": "NOT_PACKAGED_IN_CONTAINER",
            "observed_at_utc": "2026-12-07T18:50:14Z",
            "no_laptop_24x7_percent": 10.0,
            "no_laptop_24x7_passed": 1,
            "no_laptop_24x7_total": 10,
            "lane_states": {"CH1": "OWNER_PROTECTED_STATUS_ONLY", "CH2": "NOT_PACKAGED"},
        })
        _write(tmp / "state" / "ch2-autopilot-state.json", {
            "blocked_before_render": True,
            "reason": "duplicate_script_and_base_image_reuse",
            "stage": "render_dedup",
            "checked_at_utc": "2026-12-06T14:45:03Z",
        })
        _write(tmp / "state" / "ch1-publish-approvals.json", {
            "requests": {"a": {"status": "approved"}, "b": {"status": "pending"}},
        })
        return tmp

    def test_every_number_comes_from_a_source_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(Path(tmp))
            with mock.patch.object(sb, "_run_ultimate", return_value={}):
                score = sb.build(root)
        self.assertEqual(score["numbers"]["live_24x7_percent"], 10.0)
        self.assertIsNone(score["numbers"]["build_percent"])
        self.assertIsNone(score["numbers"]["mission_percent"])
        self.assertFalse(score["publish_authorized"])
        self.assertEqual(score["uploads_performed"], 0)

    def test_missing_verifier_is_unknown_never_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(Path(tmp))
            with mock.patch.object(sb, "_run_ultimate", return_value={}):
                score = sb.build(root)
        markdown = sb.render_markdown(score)
        self.assertIn("UNKNOWN", markdown)
        self.assertEqual(score["build_failed_checks"], [])

    def test_blocked_lane_carries_exact_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(Path(tmp))
            with mock.patch.object(sb, "_run_ultimate", return_value={}):
                score = sb.build(root)
        ch2 = next(row for row in score["lanes"] if row["lane"] == "CH2")
        self.assertEqual(ch2["reason"], "duplicate_script_and_base_image_reuse")
        self.assertEqual(ch2["live_state"], "NOT_PACKAGED")
        self.assertFalse(ch2["publish_authorized"])

    def test_missing_lane_state_file_is_reported_not_guessed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(Path(tmp))
            with mock.patch.object(sb, "_run_ultimate", return_value={}):
                score = sb.build(root)
        ch3 = next(row for row in score["lanes"] if row["lane"] == "CH3")
        self.assertEqual(ch3["reason"], "state_file_missing")
        self.assertEqual(ch3["live_state"], "UNKNOWN")

    def test_verifier_numbers_are_copied_verbatim(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(Path(tmp))
            report = {
                "system_integrity_score": 83,
                "mission_completion_score": 35,
                "integrity_checks": {"a": True, "b": False},
                "mission_breakdown": {"ch1": {"earned": 14, "possible": 30}},
                "blockers": ["one blocker"],
            }
            with mock.patch.object(sb, "_run_ultimate", return_value=report):
                score = sb.build(root)
        self.assertEqual(score["numbers"]["build_percent"], 83)
        self.assertEqual(score["numbers"]["mission_percent"], 35)
        self.assertEqual(score["build_failed_checks"], ["b"])
        self.assertIn("one blocker", sb.render_markdown(score))

    def test_markdown_has_one_row_per_lane(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._root(Path(tmp))
            with mock.patch.object(sb, "_run_ultimate", return_value={}):
                score = sb.build(root)
        markdown = sb.render_markdown(score)
        for _key, label, _path in sb.LANES:
            self.assertIn(label, markdown)
        self.assertEqual(score["lanes_total"], len(sb.LANES))

    def test_ch3_blocker_follows_feed_evidence_not_static_text(self):
        from scripts import empire_agent_dispatch as dispatch

        cases = [
            ({"code_present": True, "workflow_invokes_feed": True,
              "live_fetch_verified": True}, "citation coverage verified"),
            ({"code_present": True, "workflow_invokes_feed": True,
              "live_fetch_verified": True, "agent_source_review_recorded": True},
             "agent source review recorded"),
            ({"code_present": True, "workflow_invokes_feed": True,
              "live_fetch_verified": False}, "fresh fetch receipt missing/invalid"),
            ({"code_present": False, "workflow_invokes_feed": False,
              "live_fetch_verified": False}, "no live research feed wired yet"),
        ]
        for wiring, expected in cases:
            with self.subTest(wiring=wiring), tempfile.TemporaryDirectory() as tmp:
                root = self._root(Path(tmp))
                with mock.patch.object(sb, "_run_ultimate", return_value={}), \
                        mock.patch.object(dispatch, "ch3_feed_wiring",
                                          return_value=wiring):
                    score = sb.build(root)
                ch3 = next(row for row in score["lanes"] if row["lane"] == "CH3")
                self.assertIn(expected, ch3["blocker"])
                self.assertEqual(ch3["only_owner_can_clear"], "agent")
                self.assertFalse(ch3["publish_authorized"])

    def test_instagram_blocker_follows_produced_evidence_not_static_text(self):
        import hashlib

        def _ig_files(root: Path, *, placeholder: bool, gate: dict | None) -> None:
            media = root / "instagram" / "production" / "rendered" / "IG-DAILY-LATEST.mp4"
            media.parent.mkdir(parents=True, exist_ok=True)
            media.write_bytes(b"fake-render")
            _write(root / "instagram" / "production" / "drafts" / "IG-DAILY-LATEST.json", {
                "topic_id": "ig-healing-paperboat-01",
                "draft_placeholder": placeholder,
            })
            if gate is not None:
                _write(root / "instagram" / "production" / "evidence" / "IG-PAPERBOAT-01-av-gate.json", gate)

        cases = [
            ("no evidence keeps static text", False, None, None,
             "independent IG content not produced yet"),
            ("placeholder draft is not production", True, None, "skip",
             "independent IG content not produced yet"),
            ("produced without viewing gate", False, None, "skip",
             "cleared A/V pass not recorded"),
            ("bound viewing failed", False,
             {"verdict": "FAIL_VIEWING",
              "video_sha256": hashlib.sha256(b"fake-render").hexdigest()}, "gate",
             "A/V viewing failed (sound unheard"),
            ("unbound FAIL for another encode", False,
             {"verdict": "FAIL_VIEWING", "video_sha256": "0" * 64}, "gate",
             "no A/V verdict bound to the canonical render"),
            ("bound viewing recorded", False,
             {"verdict": "PASS",
              "video_sha256": hashlib.sha256(b"fake-render").hexdigest()}, "gate",
             "A/V viewing recorded"),
        ]
        for name, placeholder, gate, mode, expected in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = self._root(Path(tmp))
                if mode is not None:
                    _ig_files(root, placeholder=placeholder, gate=gate)
                with mock.patch.object(sb, "_run_ultimate", return_value={}):
                    score = sb.build(root)
                ig = next(row for row in score["lanes"] if row["lane"] == "INSTAGRAM")
                self.assertIn(expected, ig["blocker"])
                self.assertEqual(ig["only_owner_can_clear"], "agent")
                self.assertFalse(ig["publish_authorized"])

    def test_instagram_blocker_reads_rights_ledger_live(self):
        import hashlib

        sha = hashlib.sha256(b"fake-render").hexdigest()
        bound_fail = {"verdict": "FAIL_VIEWING", "video_sha256": sha}
        asset = {"asset_id": "v",
                 "path": "instagram/production/rendered/IG-DAILY-LATEST.mp4",
                 "sha256": sha, "size_bytes": 11}
        cases = [
            ("inventoried unverified ledger", False,
             [{**asset, "rights_state": "UNVERIFIED"}],
             "assets inventoried by sha"),
            ("cleared ledger", True,
             [{**asset, "rights_state": "VERIFIED"}],
             "rights recorded cleared in ledger"),
            ("empty template ledger", False, [], "rights unverified, publish GO pending"),
        ]
        for name, cleared_flag, assets, expected in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = self._root(Path(tmp))
                media = root / "instagram" / "production" / "rendered" / "IG-DAILY-LATEST.mp4"
                media.parent.mkdir(parents=True, exist_ok=True)
                media.write_bytes(b"fake-render")
                _write(root / "instagram" / "production" / "drafts" / "IG-DAILY-LATEST.json",
                       {"topic_id": "ig-healing-paperboat-01", "draft_placeholder": False})
                _write(root / "instagram" / "production" / "evidence" / "IG-DAILY-LATEST-av-gate.json",
                       bound_fail)
                _write(root / "instagram" / "production" / "rights-ledger.json",
                       {"all_assets_cleared": cleared_flag, "assets": assets})
                with mock.patch.object(sb, "_run_ultimate", return_value={}):
                    score = sb.build(root)
                ig = next(row for row in score["lanes"] if row["lane"] == "INSTAGRAM")
                self.assertIn(expected, ig["blocker"])
                self.assertFalse(ig["publish_authorized"])

    def test_facebook_blocker_follows_sha_bound_production_evidence(self):
        import hashlib

        rel = "facebook/production/rendered/FB-FIRST-POST.mp4"

        def _fb_files(root: Path, *, qc_state: str = "pass",
                      manifest_sha_ok: bool = True) -> None:
            raw = b"fake-fb-render-bytes"
            sha = hashlib.sha256(raw).hexdigest()
            media = root / rel
            media.parent.mkdir(parents=True, exist_ok=True)
            media.write_bytes(raw)
            _write(root / "facebook" / "production" / "first-post-manifest.json", {
                "post_id": "FB-FIRST-POST",
                "video_path": rel,
                "video_sha256": sha if manifest_sha_ok else "0" * 64,
                "video_size_bytes": len(raw),
                "qc_state": qc_state,
            })
            _write(root / "facebook" / "production" / "drafts" / "FB-FIRST-POST.json", {
                "draft_placeholder": False,
                "rendered_video_path": rel,
                "rendered_sha256": sha,
                "rendered_size_bytes": len(raw),
                "source_asset": "toonbaazi/output/tb-s01e01/tb-s01e01-EP01-PREVIEW-RELEASE.mp4",
            })

        cases = [
            ("no evidence keeps static text", None, "waits on a released CH2 master"),
            ("sha-bound QC pass names finished production", {}, "FB first-post cut produced"),
            ("manifest sha mismatch falls back", {"manifest_sha_ok": False},
             "waits on a released CH2 master"),
            ("qc not pass falls back", {"qc_state": "fail"},
             "waits on a released CH2 master"),
        ]
        for name, kwargs, expected in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = self._root(Path(tmp))
                if kwargs is not None:
                    _fb_files(root, **kwargs)
                with mock.patch.object(sb, "_run_ultimate", return_value={}):
                    score = sb.build(root)
                fb = next(row for row in score["lanes"] if row["lane"] == "FACEBOOK")
                self.assertIn(expected, fb["blocker"])
                self.assertEqual(fb["only_owner_can_clear"], "agent")
                self.assertFalse(fb["publish_authorized"])

    def test_ch2_blocker_counts_review_status_live(self):
        review_rel = "toonbaazi/production/episodes/tb-s01e01/review-status.json"

        def _review(root: Path, checks: dict) -> None:
            _write(root / review_rel, {"episode": "tb-s01e01", "checks": checks})

        passed = {f"check_{i}": "pass" for i in range(8)}
        creative_pending = {
            "animatic_retention": "waiting-evidence",
            "asset_rights": "waiting-evidence",
            "owner_story_approval": "not-approved",
        }
        cases = [
            ("tech passed, 3 creative pending",
             {**passed, **creative_pending, "render_technical_qc": "pass"},
             "3 creative/owner checks pending (technical QC passed)"),
            ("tech pending counted separately",
             {**passed, **creative_pending, "render_technical_qc": "waiting-evidence"},
             "3 creative/owner checks pending + 1 technical QC pending"),
            ("all pass", {**passed, "render_technical_qc": "pass"},
             "no review checks pending (technical QC passed)"),
            ("missing review file falls back to static", None,
             "7 creative/owner checks + 1 technical QC pending"),
        ]
        for name, checks, expected in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = self._root(Path(tmp))
                if checks is not None:
                    _review(root, checks)
                with mock.patch.object(sb, "_run_ultimate", return_value={}):
                    score = sb.build(root)
                ch2 = next(row for row in score["lanes"] if row["lane"] == "CH2")
                self.assertEqual(ch2["blocker"], expected)
                self.assertEqual(ch2["only_owner_can_clear"], "mixed")
                self.assertFalse(ch2["publish_authorized"])

    def test_ch1_blocker_counts_published_takes_ledger(self):
        def _takes(root: Path, entries: list) -> None:
            _write(root / "state" / "ch1-published-takes.json",
                   {"schema": "CH1_PUBLISHED_TAKES", "entries": entries})

        real = [{"video_id": f"vid{i}", "published_at_utc": f"2026-12-10T21:47:1{i}Z"}
                for i in range(3)]
        seeded = [{"video_id": "", "published_at_utc": "2026-12-07T00:00:00Z",
                   "seeded_from": "state/ch1-publish-approvals.json"}] * 2
        cases = [
            ("missing ledger falls back to static", None,
             "publish receipts (owner run) not recorded"),
            ("real receipts counted, seeded gap named", [*real, *seeded],
             "publish receipts recorded for 3 takes; 2 seeded entries lack video receipts"),
            ("seeded ledger only", seeded,
             "no video publish receipts recorded (seeded ledger only)"),
        ]
        for name, entries, expected in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = self._root(Path(tmp))
                if entries is not None:
                    _takes(root, entries)
                with mock.patch.object(sb, "_run_ultimate", return_value={}):
                    score = sb.build(root)
                ch1 = next(row for row in score["lanes"] if row["lane"] == "CH1")
                self.assertIn(expected, ch1["blocker"])
                if entries is not None:
                    self.assertIn("owner publish GO pending", ch1["blocker"])
                self.assertEqual(ch1["only_owner_can_clear"], "mixed")
                self.assertFalse(ch1["publish_authorized"])

    def test_telegram_blocker_counts_approval_queue_live(self):
        def _telegram(root: Path, lane: dict, statuses: list) -> None:
            _write(root / "state" / "token-lifecycle-status.json",
                   {"lanes": {"Telegram": lane},
                    "checked_at_utc": "2026-12-25T00:00:00+00:00"})
            _write(root / "state" / "ch1-publish-approvals.json",
                   {"requests": {f"r{i}": {"status": s} for i, s in enumerate(statuses)}})

        alive = {"ok": True, "configured": True, "mode": "BOT_ALIVE"}
        cases = [
            ("missing token attestation falls back", None, None,
             "bot token alive, approval gate waiting on the owner"),
            ("alive, queue empty", alive, ["approved", "approved", "approved"],
             "approval queue empty (approved=3, pending=0)"),
            ("alive, requests waiting", alive, ["approved", "pending", "pending"],
             "approval gate waiting on owner (2 pending, 1 approved)"),
            ("token not alive", {"ok": False, "mode": "DEAD"}, ["approved"],
             "bot token not alive (mode=DEAD)"),
        ]
        for name, lane, statuses, expected in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = self._root(Path(tmp))
                if lane is not None:
                    _telegram(root, lane, statuses or [])
                with mock.patch.object(sb, "_run_ultimate", return_value={}):
                    score = sb.build(root)
                tg = next(row for row in score["lanes"] if row["lane"] == "TELEGRAM")
                self.assertIn(expected, tg["blocker"])
                self.assertEqual(tg["only_owner_can_clear"], "mixed")
                self.assertFalse(tg["publish_authorized"])


if __name__ == "__main__":
    unittest.main()


class HonestLaneAndMasterTests(unittest.TestCase):
    """The scoreboard must never let a packaged lane look YouTube-live."""

    def test_blocked_lanes_are_counted_from_the_gate(self):
        counts = scoreboard.blocked_lane_count()
        self.assertEqual(counts["total"], 6)
        self.assertEqual(counts["blocked"], 6)
        self.assertEqual(set(counts["states"]), {"ch1", "ch2", "ch3", "facebook",
                                                 "instagram", "trading"})

    def test_audio_samples_are_not_a_release_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            samples = root / "toonbaazi" / "production" / "episodes" / "table-read-samples"
            samples.mkdir(parents=True)
            (samples / "S01-001.mp3").write_bytes(b"x")
            media = scoreboard.ch2_master_media(root)
            self.assertEqual(media["master_count"], 0)
            self.assertFalse(media["release_possible"])

    def test_exact_candidate_master_in_output_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "toonbaazi" / "output" / "tb-s01e01"
            target.mkdir(parents=True)
            (target / "tb-s01e01-master.mp4").write_bytes(b"x")
            media = scoreboard.ch2_master_media(root)
            self.assertEqual(media["master_count"], 1)
            self.assertTrue(media["release_possible"])

    def test_arbitrary_or_other_episode_video_does_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "toonbaazi" / "output" / "tb-s01e01"
            target.mkdir(parents=True)
            (target / "ep01-master.mp4").write_bytes(b"x")
            (target / "tb-s01e02-master.mp4").write_bytes(b"x")
            media = scoreboard.ch2_master_media(root)
            self.assertEqual(media["master_count"], 0)
            self.assertFalse(media["release_possible"])

    def test_preview_named_release_encode_is_not_a_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "toonbaazi" / "output" / "tb-s01e01"
            target.mkdir(parents=True)
            (target / "tb-s01e01-EP01-PREVIEW-RELEASE.mp4").write_bytes(b"x")
            media = scoreboard.ch2_master_media(root)
            self.assertEqual(media["master_count"], 0)
            self.assertFalse(media["release_possible"])

    def test_preview_directory_and_draft_name_do_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            previews = root / "toonbaazi" / "previews"
            previews.mkdir(parents=True)
            (previews / "ep01-final.mp4").write_bytes(b"x")
            drafts = root / "toonbaazi" / "episodes"
            drafts.mkdir()
            (drafts / "ep02-draft.mov").write_bytes(b"x")
            media = scoreboard.ch2_master_media(root)
            self.assertEqual(media["master_count"], 0)
            self.assertFalse(media["release_possible"])

    def test_other_channel_video_cannot_satisfy_ch2_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            other = root / "ch3" / "production" / "rendered"
            other.mkdir(parents=True)
            (other / "CH3-DAILY-LATEST.mp4").write_bytes(b"x")
            media = scoreboard.ch2_master_media(root)
            self.assertEqual(media["master_count"], 0)
            self.assertFalse(media["release_possible"])

    def test_next_action_points_at_the_missing_master(self):
        action = scoreboard.honest_next_action(
            {"toonbaazi": {"production_receipts": {"earned": 0, "possible": 24, "passed": False}}},
            {"release_possible": False},
            {"pending": ["render_technical_qc"]},
        )
        self.assertIn("render", action["action"])
        self.assertEqual(action["points_available"], 24)

    def test_scoreboard_never_authorizes_publishing(self):
        doc = scoreboard.build()
        self.assertIs(doc["publish_authorized"], False)
        self.assertEqual(doc["uploads_performed"], 0)
        self.assertIn("audio samples are not counted", doc["truth"])
