"""Tests for the ghatiya auto-unlist agent: quorum-gated, view-preserving, never-delete."""
from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ghatiya_auto_unlist_agent as agent  # noqa: E402


def quorum_metric(video_id: str, channel: str = "CH1_UNFORTUNATELY_HUMAN", **over):
    row = {
        "video_id": video_id, "title": f"t-{video_id}", "channel": channel,
        "views": 1500, "age_hours": 96.0, "ctr_pct": 1.0,
        "avg_retention_pct": 10.0, "campaign_locked": False,
    }
    row.update(over)
    return row


class PolicyTests(unittest.TestCase):
    def test_shipped_policy_loads(self):
        policy = agent.load_policy()
        self.assertTrue(policy["auto_unlist_enabled"])
        self.assertTrue(policy["never_delete"])
        self.assertEqual(policy["platforms"]["facebook"], "REPORT_ONLY")

    def test_policy_without_never_delete_is_refused(self):
        doc = json.loads(agent.POLICY_PATH.read_text())
        doc["never_delete"] = False
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "policy.json"
            p.write_text(json.dumps(doc))
            with self.assertRaises(agent.UnlistRefused):
                agent.load_policy(p)

    def test_disabled_policy_blocks_apply(self):
        policy = {"auto_unlist_enabled": False}
        with self.assertRaises(agent.UnlistRefused):
            agent.require_apply_authorization(policy)

    def test_policy_covers_all_channels_and_scope_never_shrinks(self):
        """Owner directive 2026-12-18: ghatiya unlist across ALL channels
        ('sabhi channels'), never a fixed list of old videos. The coverage
        may never shrink below CH1+CH2+CH3 and the safety rails stay fixed."""
        policy = agent.load_policy()
        self.assertEqual(set(policy["channel_env"]), {"CH1", "CH2", "CH3"})
        for key in ("CH1", "CH2", "CH3"):
            spec = policy["channel_env"][key]
            self.assertIn("credentials_env", spec)
            self.assertIn("tokens_env", spec)
        self.assertTrue(policy["never_delete"])
        self.assertTrue(policy["view_preservation_required"])
        self.assertEqual(policy["view_loss_policy"], "HALT_LANE_AND_ALERT")
        self.assertEqual(policy["platforms"]["youtube"], "APPLY")
        self.assertEqual(policy["platforms"]["facebook"], "REPORT_ONLY")
        self.assertEqual(policy["platforms"]["instagram"], "REPORT_ONLY")


class PlanTests(unittest.TestCase):

    _AV_VIDS = {'AAAAAAAAAA', 'DDDDDDDDDD', 'GOODTITLE1', 'NOMETADAT'}

    def setUp(self):
        import json as _json
        self._av_dir = Path(__file__).resolve().parents[1] / "state" / "av-reviews"
        self._av_dir.mkdir(parents=True, exist_ok=True)
        self._av_written = []
        for _v in self._AV_VIDS:
            _p = self._av_dir / (str(_v) + ".json")
            _p.write_text(_json.dumps({
                "full_start_to_end": True,
                "verdict": "poor",
                "evidence": {"reviewed_frames": 672, "reviewed_audio_full": True,
                             "reviewer": "test-fixture (mandate-14 gate)"},
            }), encoding="utf-8")
            self._av_written.append(_p)

    def tearDown(self):
        for _p in self._av_written:
            _p.unlink(missing_ok=True)

    def test_quorum_candidate_is_staged_and_weak_rows_are_kept(self):
        policy = agent.load_policy()
        metrics = [
            # BOTH confirmations: performance quorum + content ghatiya (fear-bait).
            quorum_metric("AAAAAAAAAA", title="Terrifying Scary Truth Shocking Secret"),
            quorum_metric("BBBBBBBBBB", views=10),          # immature sample
            quorum_metric("CCCCCCCCCC", ctr_pct=None),        # CTR not measured
            quorum_metric("DDDDDDDDDD", channel="FACEBOOK_PAGE"),
        ]
        plan = agent.build_plan(metrics, policy)
        staged_ids = [r["video_id"] for r in plan["staged_youtube"]]
        self.assertEqual(staged_ids, ["AAAAAAAAAA"])
        report_ids = [r["video_id"] for r in plan["report_only"]]
        self.assertEqual(report_ids, ["DDDDDDDDDD"])
        self.assertTrue(plan["dry_run"])
        self.assertFalse(plan["external_unlist_performed"])

    def test_good_content_is_never_staged_even_when_metrics_fail(self):
        # Owner rule (2026-12-19): achhi ya unverified videos ko na chhein.
        policy = agent.load_policy()
        metrics = [
            # Quorum would flag it (mature + bad CTR/retention) but the title is
            # strong content -> content side withholds confirmation -> NOT staged.
            quorum_metric("GOODTITLE1", title="Why Your Memory Silently Rewrites The Truth"),
            # No metadata at all -> unverified -> NOT staged.
            quorum_metric("NOMETADAT", title=""),
        ]
        plan = agent.build_plan(metrics, policy)
        self.assertEqual(plan["staged_youtube"], [])
        reasons = {r["video_id"]: r.get("skip_reason") for r in plan["report_only"]}
        self.assertEqual(reasons.get("GOODTITLE1"), "content_not_confirmed")
        self.assertEqual(reasons.get("NOMETADAT"), "content_not_confirmed")

    def test_plan_is_network_free(self):
        # build_plan never touches the API layer: no client is constructed.
        source = ast.parse((ROOT / "scripts" / "ghatiya_auto_unlist_agent.py").read_text())
        plan_fn = next(n for n in source.body if isinstance(n, ast.FunctionDef)
                       and n.name == "build_plan")
        for node in ast.walk(plan_fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                self.assertNotIn(node.func.attr,
                                 ("my_channel_id", "get_video_state", "update_unlisted"))


class FakeApi:
    def __init__(self, views=500, after_views=None, channel="UC" + "a" * 22,
                 privacy="public"):
        self.views = views
        self.after_views = after_views if after_views is not None else views
        self.channel = channel
        self.privacy = privacy
        self.updates = []
        self.reads = 0

    def my_channel_id(self):
        return self.channel

    def get_video_state(self, video_id):
        self.reads += 1
        first = self.reads == 1
        return {
            "video_id": video_id, "channel_id": self.channel,
            "title": "t", "privacy_status": self.privacy,
            "etag": "etag-1", "view_count": self.views if first else self.after_views,
            "self_declared_made_for_kids": False,
        }

    def update_unlisted(self, video_id, etag):
        self.updates.append((video_id, etag))
        self.privacy = "unlisted"


class ApplyTests(unittest.TestCase):
    def test_unlist_receipt_records_views_before_and_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = FakeApi(views=500)
            result = agent.apply_one("AAAAAAAAAA", api, expected_channel_id=api.channel,
                                     run_id="20261218-000000-agent", root=root)
            self.assertTrue(result["ok"])
            self.assertEqual(result["privacy_after"], "unlisted")
            self.assertTrue(result["views_preserved"])
            receipts = list((root / "state" / "youtube-unlist-receipts").glob("*.json"))
            self.assertEqual(len(receipts), 1)
            receipt = json.loads(receipts[0].read_text())
            self.assertEqual(receipt["schema"], "GHATIYA_AUTO_UNLIST_RECEIPT_V1")
            self.assertEqual(receipt["views_before"], 500)

    def test_view_increase_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = FakeApi(views=500, after_views=503)
            result = agent.apply_one("AAAAAAAAAA", api, expected_channel_id=api.channel,
                                     run_id="20261218-000001-agent", root=root)
            self.assertTrue(result["views_preserved"])
            self.assertEqual(result["views_after"], 503)

    def test_view_loss_halts_with_anomaly_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = FakeApi(views=500, after_views=499)
            with self.assertRaises(agent.ViewPreservationAnomaly):
                agent.apply_one("AAAAAAAAAA", api, expected_channel_id=api.channel,
                                run_id="20261218-000002-agent", root=root)
            receipts = list((root / "state" / "youtube-unlist-receipts").glob("*.json"))
            receipt = json.loads(receipts[0].read_text())
            self.assertEqual(receipt["status"], "ANOMALY_VIEW_LOSS")
            self.assertFalse(receipt["views_preserved"])

    def test_ownership_mismatch_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = FakeApi(channel="UC" + "b" * 22)
            with self.assertRaises(agent.UnlistRefused):
                agent.apply_one("AAAAAAAAAA", api, expected_channel_id="UC" + "a" * 22,
                                run_id="20261218-000003-agent", root=root)

    def test_channel_without_credentials_is_skipped_not_guessed(self):
        policy = agent.load_policy()
        plan = {"staged_youtube": [{"video_id": "AAAAAAAAAA", "channel": "CH3_DEEPTRACE"}],
                "report_only": []}
        with tempfile.TemporaryDirectory() as tmp:
            report = agent.run_apply(plan, policy, run_id="20261218-000004-agent",
                                     env={}, root=Path(tmp))
            self.assertEqual(report["executed"], [])
            self.assertEqual(report["skipped"][0]["reason"], "channel_credentials_absent")
            self.assertFalse(report["deletes_performed"])


class NeverDeleteTests(unittest.TestCase):
    def test_module_exposes_no_delete_or_upload_operation(self):
        source = (ROOT / "scripts" / "ghatiya_auto_unlist_agent.py").read_text()
        tree = ast.parse(source)
        api_class = next(n for n in tree.body if isinstance(n, ast.ClassDef)
                         and n.name == "_AgentApi")
        methods = [n.name for n in api_class.body if isinstance(n, ast.FunctionDef)]
        self.assertEqual(sorted(methods),
                         ["__init__", "_call", "get_video_state", "my_channel_id",
                          "update_unlisted"])
        self.assertNotIn("delete", source.split("class _AgentApi")[1].split("class ")[0])
        # The only write verb in the whole module is the unlist update.
        write_calls = {node.func.attr for node in ast.walk(tree)
                       if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                       and node.func.attr in ("update_unlisted", "delete",
                                              "update", "remove")}
        self.assertEqual(write_calls, {"update_unlisted"})

    def test_policy_and_receipts_never_claim_deletion(self):
        policy = agent.load_policy()
        self.assertTrue(policy["boundaries"]["deletes_anything"] is False)
        self.assertEqual(policy["view_loss_policy"], "HALT_LANE_AND_ALERT")


if __name__ == "__main__":
    unittest.main()
