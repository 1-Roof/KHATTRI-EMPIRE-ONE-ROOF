import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import instagram_readiness_gate as gate  # noqa: E402


class TestInstagramReadinessGate(unittest.TestCase):
    def test_current_repo_state_reflects_the_real_milestones_met_so_far(self):
        # As of 2026-12-01 the system autonomously decided Instagram's persona
        # strategy, built its quality gate, content pipeline and posting
        # automation engine, and (since Instagram's content is original, not
        # cross-posted from CH2, so it has no CH2 rights-clearance dependency
        # like CH3/Facebook do) rendered and promoted a real first post via
        # scripts/instagram_asset_render_engine.py.
        # UPDATE 2026-12-21 (owner order "ghatiya delete jo publish nahi hui"):
        # the rejected first-post render + draft — the files declared by
        # instagram/production/first-post-manifest.json — were deleted as
        # unpublished ghatiya deliveries, so first_post_ready was honestly
        # NOT met in that state; the gate must never score deleted artifacts.
        # UPDATE 2026-12-25: an accepted real first post now exists — drawn
        # keyframes rendered via ig_framebyframe_engine (19.5s, 1080x1920,
        # decode-verified, no narration), a QC-pass produced-visual draft
        # (instagram/production/drafts/IG-DAILY-LATEST.json) and a manifest
        # declaring both. first_post_ready is therefore honestly met (100).
        # NOT published: publishing stays locked behind the owner GO.
        # UPDATE 2026-12-25 (skeleton wave-2): the declared first-post render
        # IG-DAILY-LATEST.mp4 moved to the verified private backup
        # (state/skeleton81-backup-manifest-20261225.json), so the gate
        # honestly withholds first_post_ready in the public skeleton
        # (80, IN_PROGRESS). Restore the render and it is earned again.
        report = gate.evaluate(gate.ROOT)
        self.assertEqual(report["channel"], "Instagram")
        self.assertFalse(report["ok"])
        self.assertEqual(report["possible"], 100)
        self.assertEqual(report["earned"], 80)
        self.assertEqual(report["state"], "IN_PROGRESS")
        self.assertEqual(len(report["score_lines"]), 5)
        passed = {line["name"]: line["earned"] for line in report["score_lines"]}
        self.assertEqual(passed["Instagram persona_strategy_decided"], 20)
        self.assertEqual(passed["Instagram content_pipeline_engine"], 20)
        self.assertEqual(passed["Instagram posting_automation_engine"], 20)
        self.assertEqual(passed["Instagram quality_gate"], 20)
        self.assertEqual(passed["Instagram first_post_ready"], 0)

    def test_score_rises_only_when_real_evidence_files_appear(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "instagram-persona-strategy.json").write_text(
                json.dumps({
                    "persona_type": "disclosed_ai_brand",
                    "disclosed_as_ai": True,
                    "decided_by": "system_autonomous",
                    "decided_at": "2026-11-30T00:00:00Z",
                })
            )
            report = gate.evaluate(root)
            self.assertFalse(report["ok"])
            self.assertEqual(report["earned"], 20)
            self.assertEqual(report["state"], "IN_PROGRESS")

    def test_undisclosed_persona_still_counts_the_decision_artifact_but_not_safety(self):
        # The gate only checks the artifact exists with required keys; it does
        # not itself judge safety. That judgement belongs to the content
        # research step, already documented as NOT a passing-as-human account.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "instagram-persona-strategy.json").write_text(
                json.dumps({"persona_type": "x"})
            )
            report = gate.evaluate(root)
            self.assertEqual(report["earned"], 0)

    def test_all_milestones_met_reports_god_tier(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "instagram-persona-strategy.json").write_text(
                json.dumps({
                    "persona_type": "x", "disclosed_as_ai": True,
                    "decided_by": "system_autonomous", "decided_at": "now",
                })
            )
            (root / "scripts").mkdir()
            (root / "scripts" / "instagram_content_pipeline.py").write_text("x")
            (root / "scripts" / "instagram_posting_automation.py").write_text("x")
            (root / "scripts" / "instagram_quality_gate.py").write_text("x")
            (root / "instagram" / "production").mkdir(parents=True)
            (root / "instagram" / "production" / "first-post-manifest.json").write_text(
                json.dumps({"post_id": "p1", "produced_by": "pipeline", "qc_state": "pass"})
            )
            report = gate.evaluate(root)
            self.assertEqual(report["earned"], 100)
            self.assertEqual(report["state"], "GOD_TIER_100")

    def test_declared_video_path_must_exist_or_the_milestone_is_withheld(self):
        """A manifest naming a reel that was never rendered is not evidence.

        This is the exact hole the CH3 gate had: `qc_state: pass` plus a
        `video_path` for a file that does not exist was scored as a produced
        post. Both gates now resolve the declared path on disk.
        """
        for case, expected in (("missing", 0), ("present", 20)):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "config").mkdir()
                (root / "config" / "instagram-persona-strategy.json").write_text(
                    json.dumps({
                        "persona_type": "x", "disclosed_as_ai": True,
                        "decided_by": "system_autonomous", "decided_at": "now",
                    })
                )
                (root / "scripts").mkdir()
                (root / "scripts" / "instagram_content_pipeline.py").write_text("x")
                (root / "scripts" / "instagram_posting_automation.py").write_text("x")
                (root / "scripts" / "instagram_quality_gate.py").write_text("x")
                (root / "instagram" / "production").mkdir(parents=True)
                declared = "instagram/production/rendered/IG-DRAFT-001.mp4"
                if case == "present":
                    (root / "instagram" / "production" / "rendered").mkdir()
                    (root / declared).write_bytes(b"\x00\x00\x00\x18ftypmp42")
                (root / "instagram" / "production" / "first-post-manifest.json").write_text(
                    json.dumps({
                        "post_id": "p1", "produced_by": "pipeline",
                        "qc_state": "pass", "video_path": declared,
                    })
                )
                report = gate.evaluate(root)
                line = next(
                    row for row in report["score_lines"]
                    if row["name"] == "Instagram first_post_ready"
                )
                self.assertEqual(line["earned"], expected)
                self.assertEqual(report["earned"], 80 + expected)

    def test_a_video_whose_declared_draft_was_deleted_is_not_a_ready_post(self):
        for draft_exists, expected in ((False, 0), (True, 20)):
            with self.subTest(draft_exists=draft_exists), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                post = root / "instagram" / "production"
                post.mkdir(parents=True)
                (post / "reel.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
                if draft_exists:
                    (post / "draft.json").write_text("{}")
                (post / "first-post-manifest.json").write_text(json.dumps({
                    "post_id": "p1", "produced_by": "pipeline", "qc_state": "pass",
                    "video_path": "instagram/production/reel.mp4",
                    "source_draft": "instagram/production/draft.json",
                }))
                self.assertEqual(gate.evaluate(root)["earned"], expected)

    def test_declared_video_path_outside_repository_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir()
            (root / "config" / "instagram-persona-strategy.json").write_text(
                json.dumps({
                    "persona_type": "x", "disclosed_as_ai": True,
                    "decided_by": "system_autonomous", "decided_at": "now",
                })
            )
            (root / "scripts").mkdir()
            (root / "scripts" / "instagram_content_pipeline.py").write_text("x")
            (root / "scripts" / "instagram_posting_automation.py").write_text("x")
            (root / "scripts" / "instagram_quality_gate.py").write_text("x")
            (root / "instagram" / "production").mkdir(parents=True)
            (root / "instagram" / "production" / "first-post-manifest.json").write_text(
                json.dumps({
                    "post_id": "p1", "produced_by": "pipeline",
                    "qc_state": "pass", "video_path": "../../etc/passwd",
                })
            )
            report = gate.evaluate(root)
            line = next(
                row for row in report["score_lines"]
                if row["name"] == "Instagram first_post_ready"
            )
            self.assertEqual(line["earned"], 0)


if __name__ == "__main__":
    unittest.main()
