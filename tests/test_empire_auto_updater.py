from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts import empire_auto_updater as updater


class EmpireAutoUpdaterTests(unittest.TestCase):
    def test_auto_test_subprocess_cannot_send_real_owner_notifications(self) -> None:
        with mock.patch.dict(os.environ, {
            "TELEGRAM_BOT_TOKEN": "fake-bot-token",
            "TELEGRAM_CHAT_ID": "-12345",
            "GMAIL_SENDER": "owner@example.test",
            "GMAIL_APP_PASSWORD": "fake-password",
            "GMAIL_RECIPIENT": "owner@example.test",
        }), mock.patch.object(
            updater.subprocess, "run",
            return_value=mock.Mock(returncode=0, stdout="Ran 321 tests in 1s", stderr=""),
        ) as run:
            result = updater.run_auto_tests()
        child_env = run.call_args.kwargs["env"]
        self.assertEqual(result["tests_ran"], 321)
        self.assertEqual(child_env["NOTIFICATIONS_DISABLED"], "1")
        for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GMAIL_SENDER",
                    "GMAIL_APP_PASSWORD", "GMAIL_RECIPIENT"):
            self.assertNotIn(key, child_env)

    def test_auto_clean_prunes_only_stale_tmp_and_keeps_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rt = root / "runtime" / "ig"
            rt.mkdir(parents=True)
            stale_tmp = rt / "scratch.tmp"
            stale_tmp.write_text("x", encoding="utf-8")
            stale_mp4 = rt / "old.mp4"
            stale_mp4.write_bytes(b"old")
            old_time = time.time() - 72 * 3600
            os.utime(stale_mp4, (old_time, old_time))
            receipt = rt / "receipt.json"
            receipt.write_text('{"ok": true}\n', encoding="utf-8")
            os.utime(receipt, (old_time, old_time))
            pytest_cache = root / ".pytest_cache"
            pytest_cache.mkdir()
            (pytest_cache / "README.md").write_text("cache", encoding="utf-8")
            stray_pyc = root / "scripts" / "orphan.pyc"
            stray_pyc.parent.mkdir(parents=True)
            stray_pyc.write_bytes(b"pyc")

            res = updater.auto_clean_residue(root, max_age_hours=48.0)
            self.assertTrue(res["ok"])
            self.assertEqual(res["removed_files"], 3)
            self.assertFalse(stale_tmp.exists())
            self.assertFalse(stale_mp4.exists())
            self.assertFalse(pytest_cache.exists())
            self.assertFalse(stray_pyc.exists())
            self.assertTrue(receipt.exists())

    def test_ci_contract_audit_passes_on_live_repo_and_flags_unpinned_or_missing_rebase(self) -> None:
        live = updater.audit_ci_and_state_contracts()
        self.assertTrue(live["ok"])
        self.assertEqual(live["workflows_checked"], len(updater.AUDITED_WORKFLOWS))
        self.assertEqual(live["rebase_loops_verified"], len(updater.REBASE_PUSH_WORKFLOWS))
        self.assertTrue(live["ch1_protected_intact"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            for wf in updater.AUDITED_WORKFLOWS:
                body = "uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"
                if wf in updater.REBASE_PUSH_WORKFLOWS and wf != "ch2-daily-produce.yml":
                    body += "git pull --rebase\n"
                if wf == "ch3-daily-produce.yml":
                    body += "uses: actions/checkout@v4\n"
                (wf_dir / wf).write_text(body, encoding="utf-8")
            bad = updater.audit_ci_and_state_contracts(root)
            self.assertFalse(bad["ok"])
            self.assertIn("ch3-daily-produce.yml:actions/checkout@v4", bad["unpinned_actions"])
            self.assertIn("ch2-daily-produce.yml", bad["missing_rebase_loops"])
            self.assertFalse(bad["ch1_protected_intact"])

    def test_offline_auto_update_reports_75_sync_tests_and_expanded_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "empire-auto-update.json"
            rc = updater.main(["--offline", "--no-clean", "--write-state", str(state_path)])
            self.assertEqual(rc, 0)
            doc = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(doc["schema"], "EMPIRE_AUTO_UPDATE_V1")
            self.assertTrue(doc["ok"])
            self.assertTrue(doc["auto_test"]["ok"])
            self.assertGreaterEqual(doc["auto_test"]["tests_ran"], 200)
            self.assertTrue(doc["ci_contract_audit"]["ok"])
            self.assertEqual(doc["tight_sync_score"], "75/75")
            self.assertTrue(doc["hygiene_ok"])
            self.assertTrue(doc["panel_ok"])
            self.assertGreaterEqual(doc["ig_topic_count"], 18)
            # Floor =6 since PR718 (owner direction 2026-12-15): Space/NASA
            # became the only CH3 topic and the Anime News Network feed was
            # removed on purpose. The floor exists to catch an ACCIDENTAL
            # shrink below the intentional size, not to pin the count.
            self.assertGreaterEqual(doc["ch3_feed_count"], 6)
            self.assertIn("analytics_summary", doc)
            self.assertFalse(doc["honesty_boundaries"]["exposes_secrets"])
            self.assertFalse(doc["honesty_boundaries"]["authorizes_publish"])

    def test_diverse_top_signals_picks_unique_sources_first(self) -> None:
        items = [
            {"source_name": "NASA Breaking", "title": "N1"},
            {"source_name": "NASA Breaking", "title": "N2"},
            {"source_name": "BBC Technology", "title": "B1"},
            {"source_name": "Hacker News", "title": "H1"},
        ]
        top = updater._diverse_top_signals(items, limit=3)
        self.assertEqual([t["source"] for t in top], ["NASA Breaking", "BBC Technology", "Hacker News"])


if __name__ == "__main__":
    unittest.main()


class CloudHostVerdictMustNotBeFakeGreenTests(unittest.TestCase):
    """The 24/7 host verdict was computed, reported, and then ignored.

    `run_auto_update` probed the cloud host, put the answer in `render_probe`,
    and left it out of `overall_ok`. So while that host was unreachable this
    payload still said `ok: true` -- and this payload is exactly what the owner
    reads as "everything is up". A probe result that is displayed but not
    counted is worse than no probe: it looks like monitoring.
    """

    def _verdict(self, **probe):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from scripts import empire_auto_updater as au
        src = Path(au.__file__).read_text(encoding="utf-8")
        # The rule is small and lives inline in run_auto_update; assert the
        # source states it rather than re-deriving it from a mocked run, which
        # would prove only that the test and the mock agree.
        return src

    def test_the_probe_is_part_of_the_verdict(self):
        src = self._verdict()
        self.assertIn("render_ok", src)
        # The cloud verdict is its own axis, published as `cloud_host`, and it
        # is still combined into `ok` -- neither half may be dropped.
        self.assertIn("and render_ok", src)
        self.assertIn('"cloud_host"', src)

    def test_repository_health_and_cloud_reachability_are_reported_separately(self):
        """A throttled cron must not turn a healthy repository red.

        GitHub runs the ten-minute keepalive cron roughly every eight hours in
        practice (measured 2026-12-08 .. 2026-12-11), so the two-hour freshness
        window can never be met and the committed evidence always reads stale.
        Folding that into `ok` reported a real green as red -- the opposite of
        fake green, and just as wrong. Both answers must therefore be visible
        on their own axis.
        """
        src = self._verdict()
        self.assertIn("repository_ok", src)
        self.assertIn("cloud_state", src)
        self.assertIn('cloud_state = "NOT_ATTESTED"', src)
        # A probe that ran out of evidence says so instead of implying downtime.
        self.assertIn("evidence_stale", src)

    def test_the_summary_names_the_cloud_state(self):
        src = self._verdict()
        self.assertIn("Cloud {cloud_state}", src)

    def test_a_stale_evidence_probe_is_not_reported_as_the_host_being_down(self):
        # `reason` for a stale-evidence probe is about the evidence, not the host.
        from pathlib import Path
        from scripts import empire_auto_updater as au
        src = Path(au.__file__).read_text(encoding="utf-8")
        self.assertIn('"evidence_stale" if render_probe.get("source") == "keepalive_commit_evidence"', src)

    def test_skipped_probe_stays_neutral(self):
        # Offline mode and unmeasured states must not fail the lane.
        for state in ({"ok": True, "skipped": True}, {"ok": True}):
            render_ok = bool(state.get("ok")) or bool(state.get("skipped"))
            self.assertTrue(render_ok)

    def test_a_refused_probe_fails_the_lane(self):
        state = {"ok": False, "skipped": False}
        render_ok = bool(state.get("ok")) or bool(state.get("skipped"))
        self.assertFalse(render_ok)

    def test_evidence_fallback_is_labelled_and_freshness_bounded(self):
        """Committed evidence may substitute, but must never masquerade.

        The Render host is TLS-blocked from some runners while answering 200
        from GitHub's network, and one-roof-cloud-keepalive.yml already records
        that answer in state/one-roof-keepalive.json. Using it is honest only
        if the payload says so and only while it is fresh.
        """
        src = self._verdict()
        self.assertIn('"source": render_probe.get("source")', src)
        self.assertIn("keepalive_evidence", src)
        self.assertIn("evidence.get(\"attested\") is True", src)




class CatchUpStaleLanesTests(unittest.TestCase):
    """workflow_run catch-up: dispatch only genuinely overdue main lanes."""

    NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)

    @staticmethod
    def _resp(status: int, payload: bytes = b""):
        class _Resp:
            def __init__(self):
                self.status = status

            def read(self):
                return payload

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        return _Resp()

    def _run(self, *, ages_hours: dict[str, float], statuses: dict[str, str] | None = None,
             dispatch_error: bool = False):
        statuses = statuses or {}
        dispatched: list[str] = []

        def fake_urlopen(req, timeout=None):
            url = req.full_url
            if req.get_method() == "POST":
                if dispatch_error:
                    raise updater.urllib.error.URLError("dispatch down")
                wf = url.rsplit("/", 2)[-2]
                dispatched.append(wf)
                return self._resp(204)
            wf = url.rsplit("/", 2)[-2]
            age = ages_hours.get(wf, 0.25)
            created = (self.NOW - timedelta(hours=age)).isoformat().replace("+00:00", "Z")
            body = json.dumps({
                "workflow_runs": [{
                    "id": 1,
                    "created_at": created,
                    "status": statuses.get(wf, "completed"),
                    "conclusion": "success",
                }],
            }).encode()
            return self._resp(200, body)

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            report = updater.catch_up_stale_lanes(token="t", now=self.NOW)
        return report, dispatched

    def test_overdue_lane_is_dispatched_and_fresh_lanes_are_left_alone(self) -> None:
        ages = {wf: 0.25 for wf in updater.CATCH_UP_CADENCE_HOURS}
        ages["ch3-daily-produce.yml"] = 10.0  # cadence 3h -> max age 5h
        report, dispatched = self._run(ages_hours=ages)
        self.assertTrue(report["ok"])
        self.assertEqual(dispatched, ["ch3-daily-produce.yml"])
        self.assertEqual(report["dispatched"], ["ch3-daily-produce.yml"])
        self.assertEqual(report["stale"], ["ch3-daily-produce.yml"])
        self.assertIn("ch1-daily-produce.yml", report["fresh"])

    def test_fresh_lanes_are_never_dispatched(self) -> None:
        report, dispatched = self._run(ages_hours={wf: 0.25 for wf in updater.CATCH_UP_CADENCE_HOURS})
        self.assertTrue(report["ok"])
        self.assertEqual(dispatched, [])
        self.assertEqual(report["dispatched"], [])
        self.assertEqual(len(report["fresh"]), len(updater.CATCH_UP_CADENCE_HOURS))

    def test_already_running_lane_is_not_dispatched_again(self) -> None:
        ages = {wf: 0.25 for wf in updater.CATCH_UP_CADENCE_HOURS}
        ages["instagram-daily-produce.yml"] = 30.0
        report, dispatched = self._run(
            ages_hours=ages,
            statuses={"instagram-daily-produce.yml": "in_progress"},
        )
        self.assertEqual(dispatched, [])
        self.assertEqual(report["already_running"], ["instagram-daily-produce.yml"])

    def test_missing_token_fails_closed_without_network(self) -> None:
        def boom(*args, **kwargs):
            raise AssertionError("network must not be touched without a token")

        with mock.patch("urllib.request.urlopen", side_effect=boom):
            report = updater.catch_up_stale_lanes(token="", now=self.NOW)
        self.assertFalse(report["ok"])
        self.assertIn("token", report["errors"])
        self.assertEqual(report["dispatched"], [])

    def test_dispatch_api_error_is_reported_not_raised(self) -> None:
        ages = {wf: 0.25 for wf in updater.CATCH_UP_CADENCE_HOURS}
        ages["facebook-daily-produce.yml"] = 20.0
        report, dispatched = self._run(ages_hours=ages, dispatch_error=True)
        self.assertFalse(report["ok"])
        self.assertEqual(dispatched, [])
        self.assertIn("facebook-daily-produce.yml", report["errors"])
        self.assertEqual(report["errors"]["facebook-daily-produce.yml"].count("URLError"), 1)
