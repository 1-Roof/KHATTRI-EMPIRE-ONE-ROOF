"""The 24/7 system must report what happened, not what was planned."""
from __future__ import annotations

import io
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import av_auto_review as review  # noqa: E402
from scripts import empire_24x7_watchdog as watchdog  # noqa: E402
from scripts import empire_agent_dispatch_cycle as cycle  # noqa: E402
from scripts import empire_ai_brain_proof as brain  # noqa: E402
from scripts import empire_auto_updater as updater  # noqa: E402
from scripts import empire_gate_sweep as sweep  # noqa: E402
from scripts import empire_live_truth as truth  # noqa: E402
from scripts import owner_one_time_go as go  # noqa: E402
from scripts import production_scoreboard as scoreboard  # noqa: E402
from scripts import ch3_live_feed, runner_brain  # noqa: E402

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
WORKFLOWS = ROOT / ".github/workflows"


def run(hours_ago: float, conclusion: str | None = "success") -> dict:
    stamp = (NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")
    return {"id": 999, "created_at": stamp, "conclusion": conclusion,
            "html_url": "https://example.test/run"}


class LiveTruthTests(unittest.TestCase):
    def doc(self, fresh=True):
        return {"lanes": [{"lane": "X", "workflow": ".github/workflows/x.yml", "fresh": fresh,
                           "status": "LIVE" if fresh else "WIRED-IDLE", "state_hint": "", "wired": True}]}

    def status(self, runs, fresh=True):
        with mock.patch.object(truth, "EXTRA", {}):
            return truth.amend(self.doc(fresh), lambda _wf: runs, NOW)["lanes"][0]

    def test_a_failed_last_run_is_never_live(self):
        self.assertEqual(self.status([run(1, "failure"), run(5)])["status"], "FAILING")

    def test_gate_blocked_failure_is_labelled_not_counted_live(self):
        # The run's own annotation is the receipt: gate stopped it by design.
        with mock.patch.object(truth, "EXTRA", {}):
            doc = truth.amend(self.doc(), lambda _wf: [run(1, "failure"), run(5)], NOW,
                              blocked_probe=lambda run_id: run_id == 999)
        self.assertEqual(doc["lanes"][0]["status"], "GATE_BLOCKED")
        self.assertEqual(doc["lanes_passed"], 0)  # relabel never inflates the percent

    def test_failure_without_gate_receipt_stays_failing(self):
        def boom(_run_id):
            raise OSError("annotations down")

        for probe in (lambda _rid: False, boom):
            with mock.patch.object(truth, "EXTRA", {}):
                doc = truth.amend(self.doc(), lambda _wf: [run(1, "failure"), run(5)], NOW,
                                  blocked_probe=probe)
            self.assertEqual(doc["lanes"][0]["status"], "FAILING")

    def test_success_with_fresh_evidence_is_live_and_a_running_job_does_not_hide_it(self):
        self.assertEqual(self.status([run(0, None), run(1)])["status"], "LIVE")
        # Poller lanes rewrite their state file only on events; a successful
        # finished run inside 24h is itself fresh evidence.
        self.assertEqual(self.status([run(1)], fresh=False)["status"], "LIVE")
        self.assertEqual(self.status([run(30)], fresh=False)["status"], "WIRED-IDLE")

    def test_unreadable_history_is_unconfirmed_not_live(self):
        def broken(_wf):
            raise OSError("down")
        with mock.patch.object(truth, "EXTRA", {}):
            doc = truth.amend(self.doc(), broken, NOW)
        self.assertEqual((doc["lanes"][0]["status"], doc["lanes_passed"]), ("UNCONFIRMED", 0))

    def test_a_busy_lane_is_read_to_the_start_of_the_day(self):
        now = datetime(2026, 12, 24, 2, tzinfo=timezone.utc)
        runs = [{"created_at": (now - timedelta(minutes=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "conclusion": "success"} for i in range(250)]
        with mock.patch.object(truth, "_page", side_effect=lambda w, t, p: runs[100 * (p - 1):100 * p]) as page:
            row = truth.summarise(truth.fetch_runs("x.yml", "t", now), now)
        self.assertEqual((row["longest_silence_24h_hours"], page.call_count), (0.2, 2))

    def test_silence_counts_from_the_last_real_run_and_ignores_cancelled_ones(self):
        row = self.status([run(1), run(9, "cancelled"), run(20), run(30)])
        self.assertEqual(row["longest_silence_24h_hours"], 19.0)

    def test_extra_lanes_point_at_real_scheduled_workflows(self):
        for name in truth.EXTRA.values():
            self.assertIn("cron:", (WORKFLOWS / name).read_text(encoding="utf-8"), name)


class CatchUpTests(unittest.TestCase):
    def test_every_lane_exists_and_can_be_dispatched_with_its_inputs(self):
        for name in updater.CATCH_UP_CADENCE_HOURS:
            doc = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
            triggers = doc.get("on") or doc.get(True)
            self.assertIn("workflow_dispatch", triggers, name)
            known = set(((triggers["workflow_dispatch"] or {}).get("inputs") or {}))
            self.assertLessEqual(set(updater.CATCH_UP_INPUTS.get(name, {})), known, name)

    def test_no_publish_workflow_is_ever_caught_up(self):
        self.assertNotIn("ch1-publish-approved.yml", updater.CATCH_UP_CADENCE_HOURS)
        self.assertNotIn("ch2-master-release.yml", updater.CATCH_UP_CADENCE_HOURS)

    def test_wake_up_names_match_real_workflows_and_never_loop_with_the_watchdog(self):
        doc = yaml.safe_load((WORKFLOWS / "empire-auto-update.yml").read_text(encoding="utf-8"))
        woken_by = (doc.get("on") or doc[True])["workflow_run"]["workflows"]
        names = {yaml.safe_load(p.read_text(encoding="utf-8")).get("name") for p in WORKFLOWS.glob("*.yml")}
        self.assertLessEqual(set(woken_by), names)
        watchdog_name = yaml.safe_load((WORKFLOWS / "empire-24x7-watchdog.yml").read_text(encoding="utf-8"))["name"]
        self.assertNotIn(watchdog_name, woken_by)
        self.assertNotIn(doc["name"], woken_by)

    def test_own_lane_is_judged_by_its_full_runs_and_caught_up_quietly(self):
        sent, asked = {}, []

        class Reply:
            def __init__(self, status, body=b""):
                self.status, self.body = status, body

            def read(self):
                return self.body

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def fake(req, timeout=None):
            name = req.full_url.split("/workflows/")[1].split("/")[0]
            if req.get_method() == "POST":
                sent[name] = json.loads(req.data)
                return Reply(204)
            asked.append(req.full_url)
            age = 30 if name == "empire-auto-update.yml" else 0.1
            return Reply(200, json.dumps({"workflow_runs": [dict(run(age), status="completed")]}).encode())

        with mock.patch("urllib.request.urlopen", side_effect=fake):
            updater.catch_up_stale_lanes(token="t", now=NOW)
        self.assertEqual(sent, {"empire-auto-update.yml": {"ref": "main", "inputs": {"notify_summary": "false"}}})
        own = [u for u in asked if "empire-auto-update.yml" in u]
        self.assertTrue(all("event=" in u for u in own) and len(own) == 2)


class WatchdogTests(unittest.TestCase):
    def test_not_being_able_to_look_is_not_healthy(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            res = watchdog.check_github_workflows(auto_heal=False)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["unverified"]), len(watchdog.WATCHED_WORKFLOWS))
        self.assertEqual(res["healthy_count"], 0)

    def test_a_skipped_check_claims_nothing(self):
        flow = watchdog.collect_snapshot(skip_network=True)["workflows"]
        self.assertIsNone(flow["ok"])
        self.assertEqual(flow["healthy_count"], 0)

    def test_every_watched_workflow_exists(self):
        for name in watchdog.WATCHED_WORKFLOWS:
            self.assertTrue((WORKFLOWS / name).is_file(), name)


class FallbackTests(unittest.TestCase):
    def test_each_provider_is_asked_and_the_key_never_leaks(self):
        def dead(_p, key, *_):
            raise OSError(f"http_401 for {key}")
        callers = dict.fromkeys(brain.adapter.CALLERS, dead)
        callers["groq"] = lambda *_: "GREEN"
        env = {"GEMINI_API_KEY": "gem-key", "GROQ_API_KEY": "groq-key"}
        with mock.patch.dict("os.environ", env, clear=True), mock.patch.object(brain.adapter, "CALLERS", callers):
            rows = brain.probe_each()
        state = {r["id"]: r["state"] for r in rows}
        self.assertEqual((state["gemini"], state["groq"], state["huggingface"]), ("FAILED", "ANSWERED", "NO_KEY"))
        self.assertNotIn("gem-key", json.dumps(rows))
        self.assertFalse(brain.failover(rows)["proven"], "one answer is not a fallback")


    def test_the_keyless_brain_refuses_a_changed_file(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(runner_brain.urllib.request, "urlopen", return_value=io.BytesIO(b"tampered")):
            with self.assertRaisesRegex(ValueError, "sha256_mismatch"):
                runner_brain.download(*runner_brain.MODEL, Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_the_orchestrator_starts_the_keyless_brain_when_no_hosted_one_answers(self):
        text = (WORKFLOWS / "empire-agent-dispatch.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("scripts/runner_brain.py"), text.rindex("empire_agent_dispatch_cycle.py"))
        self.assertNotIn("max_hops", (ROOT / "scripts/empire_agent_dispatch_cycle.py").read_text(encoding="utf-8"))


class GateSweepTests(unittest.TestCase):
    def test_no_rule_points_at_a_missing_script_and_every_skip_says_why(self):
        self.assertLessEqual(set(sweep.load_rules()), set(sweep.discover()))

    def test_every_gate_file_is_found(self):
        gates = {p.stem for p in (ROOT / "scripts").glob("*gate*.py")} - {"empire_gate_sweep"}
        self.assertLessEqual(gates, set(sweep.discover()))
        self.assertGreater(len(gates), 60)

    def test_maker_and_checker_are_different_agents(self):
        for lane in {lane for _, lane in sweep.LANES} | {"SHARED_ONE_ROOF"}:
            who = sweep.desk(lane)
            self.assertNotEqual(who["maker"], who["checker"], lane)

    def test_ok_false_with_exit_zero_is_a_fail(self):
        done = mock.Mock(returncode=0, stdout='{"ok": false, "state": "IN_PROGRESS"}', stderr="")
        with mock.patch.object(sweep.subprocess, "run", return_value=done):
            self.assertEqual(sweep.run_one("facebook_readiness_gate", {})["verdict"], "FAIL")

    def test_publish_lock_passes_only_while_it_refuses(self):
        rule = sweep.load_rules()["owner_publish_lock"]
        self.assertEqual(sweep.run_one("owner_publish_lock", rule)["verdict"], "PASS")
        opened = mock.Mock(returncode=0, stdout='{"authorized": true}', stderr="")
        with mock.patch.object(sweep.subprocess, "run", return_value=opened):
            self.assertEqual(sweep.run_one("owner_publish_lock", rule)["verdict"], "FAIL")

    def test_a_red_gate_reaches_the_orchestrator_with_maker_and_checker(self):
        rows = [{"gate": "a_gate", "verdict": "FAIL", "maker": "m", "checker": "c"}, {"gate": "b", "verdict": "PASS"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sweep.json"
            path.write_text(json.dumps({"rows": rows}), encoding="utf-8")
            self.assertEqual(cycle.red_gates(path), [{"gate": "a_gate", "maker": "m", "checker": "c"}])
            self.assertEqual(cycle.red_gates(Path(tmp) / "none.json"), [])

    def test_a_refused_video_reaches_the_orchestrator_too(self):
        row = {"views": {"story": {"verdict": "fail"}, "sound": {"verdict": "pass"}},
               "quality_gates": {"audio": {"ok": False}}, "maker": "m", "checker": "c"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "av.json"
            path.write_text(json.dumps({"latest": {"ch3": row}}), encoding="utf-8")
            self.assertEqual(cycle.red_videos(path), [
                {"video_of": "ch3", "failed": ["story", "audio_gate"], "maker": "m", "checker": "c"}])

    def test_one_bad_lane_hides_no_other_refusal(self):
        row = {"views": {"story": {"verdict": "fail"}}, "quality_gates": {}, "maker": "m", "checker": "c"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "av.json"
            path.write_text(json.dumps({"latest": {"facebook": "no review", "ch3": row}}), encoding="utf-8")
            self.assertEqual(cycle.red_videos(path), [
                {"video_of": "ch3", "failed": ["story"], "maker": "m", "checker": "c"}])

    def test_one_malformed_gate_row_hides_no_other_ticket(self):
        rows = [{"verdict": "FAIL"},
                {"gate": "g", "verdict": "FAIL", "maker": "m", "checker": "c"},
                {"gate": "h", "verdict": "PASS"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sweep.json"
            path.write_text(json.dumps({"rows": rows}), encoding="utf-8")
            self.assertEqual(cycle.red_gates(path), [{"gate": "g", "maker": "m", "checker": "c"}])

    def test_the_registry_tells_the_real_schedule(self):
        registry = json.loads((ROOT / "config/pipeline-registry.json").read_text(encoding="utf-8"))
        cron = r"[\d*,/-]+(?: [\d*,/-]+){4}"
        checked = 0
        for name, row in registry["current_workflows"].items():
            if re.fullmatch(cron, str(row.get("schedule"))):
                real = re.findall(rf"cron: [\"']({cron})[\"']", (WORKFLOWS / name).read_text(encoding="utf-8"))
                self.assertIn(row["schedule"], real, name)
                checked += 1
        self.assertGreater(checked, 5)

    def test_a_gate_runs_on_the_python_it_was_built_for(self):
        with mock.patch.object(sweep.shutil, "which", side_effect=lambda n: "/x/" + n if n else None), \
                mock.patch.object(sweep.subprocess, "run",
                                  return_value=mock.Mock(returncode=0, stdout="", stderr="")) as run:
            sweep.run_one("free_local_preflight", {"python": "python3.11"})
            self.assertEqual(run.call_args[0][0][0], "/x/python3.11")
            sweep.run_one("free_local_preflight", {})
            self.assertEqual(run.call_args[0][0][0], sys.executable)

    def test_gates_never_see_a_secret(self):
        seen = {}

        def fake(_cmd, **kw):
            seen.update(kw["env"])
            return mock.Mock(returncode=0, stdout="{}", stderr="")
        with mock.patch.dict("os.environ", {"GH_TOKEN": "x", "GEMINI_API_KEY": "y"}), \
                mock.patch.object(sweep.subprocess, "run", side_effect=fake):
            sweep.run_one("hygiene_gate", {})
        self.assertFalse({"GH_TOKEN", "GEMINI_API_KEY"} & set(seen))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        review.RESTING.clear()
        nap = mock.patch.object(review.time, "sleep")
        nap.start()
        self.addCleanup(nap.stop)

    GOOD = {"verdict": "pass", "sure": True, "finding": "The voice says hello and the picture moves.", "timestamps": [2]}

    def views(self, ask):
        with mock.patch.object(review, "control_clip", side_effect=lambda _v, out: out), \
                mock.patch.object(review, "small_copy", side_effect=lambda _v, out: out):
            return review.five_views(Path("x.mp4"), "ch3", 30.0, ask)

    def test_a_reviewer_that_passes_the_bad_control_clip_is_thrown_out(self):
        self.assertEqual(self.views(lambda *_: self.GOOD)["state"], "REVIEWER_NOT_TRUSTED")

    def test_only_a_model_that_catches_the_bad_clip_may_review(self):
        blind, good = review.FLASH

        def ask(clip, _question, _seconds, model):
            bad = clip.name == "control.mp4" and model != blind
            return dict(self.GOOD, model=model, verdict="fail" if bad else "pass")
        result = self.views(ask)
        self.assertEqual([f["model"] for f in result["fooled_models"]], [blind])
        self.assertEqual({v["model"] for v in result["views"].values()}, {good})

    def test_a_stand_in_reviewer_must_catch_the_bad_clip_too(self):
        first, second = review.FLASH
        used = []

        def ask(clip, _question, _seconds, model):
            if clip.name == "control.mp4":
                return {"verdict": "fail"}
            used.append(model)
            if model == first and used.count(first) > 2:
                raise RuntimeError(model + ": http_429 day limit")
            return dict(self.GOOD, model=model)
        result = self.views(ask)
        self.assertEqual(result["state"], "DONE")
        self.assertEqual([v["model"] for v in result["views"].values()], [first, first, second, second, second])

    def test_no_flash_is_spent_on_a_video_that_is_already_refused(self):
        def ask(clip, question, _seconds, model):
            self.assertNotIn(model, review.FLASH)
            bad = clip.name == "control.mp4" or "channel brief" in question
            return dict(self.GOOD, model=model, verdict="fail" if bad else "pass")
        result = self.views(ask)
        self.assertEqual(result["state"], "INCOMPLETE")
        self.assertIn("no Flash is spent", result["why"])
        self.assertEqual({v["verdict"] for v in result["views"].values()}, {"provisional", "fail"})
        with mock.patch.object(review, "control_clip", side_effect=lambda _v, out: out), \
                mock.patch.object(review, "small_copy", side_effect=lambda _v, out: out):
            busy = mock.Mock(side_effect=RuntimeError("m: http_429 day limit"))
            review.five_views(Path("x.mp4"), "ch3", 30.0, busy, refused=True)
        self.assertFalse({c.args[3] for c in busy.call_args_list} & set(review.FLASH))

    def test_a_minute_limit_is_waited_for_and_a_day_limit_is_not(self):
        for limit, state, naps in (("", "DONE", 1), (" day limit", "INCOMPLETE", 0)):
            review.RESTING.clear()
            tried = []

            def ask(clip, _question, _seconds, model):
                if model in review.FLASH and len(tried) < 2:
                    tried.append(model)
                    raise RuntimeError(f"{model}: http_429{limit}")
                return {"verdict": "fail"} if clip.name == "control.mp4" else dict(self.GOOD, model=model)
            clock = [1000.0]
            with mock.patch.object(review.time, "monotonic", side_effect=lambda: clock[0]), \
                    mock.patch.object(review.time, "sleep", side_effect=lambda s: clock.__setitem__(0, clock[0] + s)) as nap:
                self.assertEqual(self.views(ask)["state"], state)
            self.assertEqual(nap.call_count, naps)

    def test_google_says_which_limit_was_hit(self):
        for body, said in ((b'{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}', "m: http_429 day limit"),
                           (b'{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}', "m: http_429")):
            error = urllib.error.HTTPError("u", 429, "busy", {}, io.BytesIO(body))
            with tempfile.NamedTemporaryFile() as clip, mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k"}), \
                    mock.patch.object(review.urllib.request, "urlopen", side_effect=error), \
                    self.assertRaises(RuntimeError) as caught:
                review.ask_gemini(Path(clip.name), "q", 5, "m")
            self.assertEqual(str(caught.exception), said)

    def test_busy_models_cost_no_waiting_while_another_one_works(self):
        *busy, last = review.MODELS
        asked = []

        def ask(clip, _question, _seconds, model):
            asked.append(model)
            if model in busy:
                raise RuntimeError(model + ": http_503")
            return dict(self.GOOD, model=model, verdict="fail" if clip.name == "control.mp4" else "pass")
        with mock.patch.object(review.time, "sleep", side_effect=AssertionError("waited")):
            result = self.views(ask)
        self.assertEqual({v["model"] for v in result["views"].values()}, {last})
        self.assertEqual(len(asked), len(busy) + 6)  # each busy model once, then the clip and five views

    def test_an_interrupted_review_carries_on_where_it_stopped(self):
        kept = {"verdict": "pass", "finding": "seen in the earlier run", "timestamps": [], "model": "old"}
        asked = []

        def ask(clip, question, _seconds, model):
            asked.append(question)
            return {"verdict": "fail"} if clip.name == "control.mp4" else dict(self.GOOD, model=model)
        with mock.patch.object(review, "control_clip", side_effect=lambda _v, out: out), \
                mock.patch.object(review, "small_copy", side_effect=lambda _v, out: out):
            result = review.five_views(Path("x.mp4"), "ch3", 30.0, ask,
                                       {"picture": kept, "sound": {"verdict": "not_done", "finding": "quota"}})
        # Four open views: a Lite and then a Flash, each after its own look at the bad clip.
        self.assertEqual((result["state"], len(asked)), ("DONE", 10))
        self.assertEqual(result["views"]["picture"], kept)

    def test_answers_given_under_an_older_rule_do_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            video, state = Path(tmp) / "v.mp4", Path(tmp) / "s.json"
            video.write_bytes(b"x")
            sha = review.av.sha256_file(video)
            row = {"lane": "ch3", "video": "v", "video_sha256": sha, "ok": False, "review_state": "DONE", "review_note": None,
                   "views_passed": 5, "gates_passed": 5, "views": {}, "quality_gates": {}, "reviewed_at_utc": "t"}
            for rule, reused in ((review.RULE - 1, False), (review.RULE, True)):
                state.write_text(json.dumps({"latest": {"ch3": dict(row, review_rule=rule)}}), encoding="utf-8")
                with mock.patch.object(review, "review", return_value=dict(row)) as run:
                    review.one(video, "ch3", None, state)
                self.assertEqual("earlier" in run.call_args.kwargs, reused)

    def test_a_lite_pass_waits_for_a_flash(self):
        lite = review.MODELS[0]
        kept = {n: {"verdict": "pass", "finding": "the lite model liked it", "model": lite} for n in review.av.VIEWS}

        def ask(clip, question, _seconds, model):
            bad = clip.name == "control.mp4" or "channel brief" in question
            return dict(self.GOOD, model=model, verdict="fail" if bad else "pass")

        def run(answer):
            with mock.patch.object(review, "control_clip", side_effect=lambda _v, out: out), \
                    mock.patch.object(review, "small_copy", side_effect=lambda _v, out: out):
                return review.five_views(Path("x.mp4"), "instagram", 30.0, answer, kept)
        away = run(mock.Mock(side_effect=RuntimeError("m: http_429")))
        self.assertEqual(away["state"], "INCOMPLETE")
        self.assertEqual({v["verdict"] for v in away["views"].values()}, {"provisional"})
        review.RESTING.clear()
        # A Flash settles the views one by one until it finds a fault.
        self.assertEqual({n: v["verdict"] for n, v in run(ask)["views"].items()},
                         {"picture": "pass", "sound": "pass", "story": "pass", "reference_match": "fail", "outsider": "provisional"})

    def test_no_answer_is_not_called_an_untrusted_reviewer(self):
        result = self.views(mock.Mock(side_effect=RuntimeError("m: http_503")))
        self.assertEqual(result["state"], "INCOMPLETE")
        self.assertIn("http_503", result["why"])

    def test_five_blind_calls_after_the_control(self):
        asked = []

        def ask(clip, question, _seconds, _model):
            asked.append(question)
            return {"verdict": "fail"} if clip.name == "control.mp4" else dict(self.GOOD)
        result = self.views(ask)
        self.assertEqual(result["state"], "DONE")
        self.assertEqual(tuple(result["views"]), review.av.VIEWS)
        self.assertFalse([q for q in asked if re.search(r"score|maker|agent", q, re.I)])

    def test_a_guess_or_a_moment_outside_the_video_is_not_a_pass(self):
        self.assertEqual(review.clean_view(dict(self.GOOD, sure=False), 30)["verdict"], "unsure")
        self.assertEqual(review.clean_view(dict(self.GOOD, timestamps=[99]), 30)["verdict"], "unsure")
        self.assertEqual(review.clean_view(dict(self.GOOD), 30)["verdict"], "pass")

    def test_a_dead_model_is_not_a_pass(self):
        def ask(clip, *_):
            if clip.name == "control.mp4":
                return {"verdict": "fail"}
            raise RuntimeError("quota")
        result = self.views(ask)
        self.assertEqual(result["state"], "INCOMPLETE")
        self.assertTrue(review.av.review_failures({"video_sha256": "a", "views": result["views"]}, "a"))

    def test_the_same_file_is_not_watched_twice(self):
        views = {n: review.clean_view(dict(self.GOOD), 30) for n in review.av.VIEWS}
        first = {"video_sha256": "a", "measured": {"seconds": 30.0}, "machine_failures": []}
        with mock.patch.object(review.av, "evaluate", return_value=first), \
                mock.patch.object(review, "quality_gates", return_value={}):
            row = review.review(Path("x.mp4"), "ch3", ask=mock.Mock(side_effect=AssertionError), earlier={"views": views})
        self.assertEqual(row["views_passed"], 5)
        self.assertNotEqual(row["maker"], row["checker"])

    def test_producer_grade_counts_only_the_latest_pass_of_that_render(self):
        rows = [{"subject": "a", "ok": True, "graded_at_utc": "1"}, {"subject": "a", "ok": False, "graded_at_utc": "2"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps({"entries": rows}), encoding="utf-8")
            self.assertIsNone(review.producer_grade("a", path))
            path.write_text(json.dumps({"entries": rows[:1]}), encoding="utf-8")
            self.assertEqual(review.producer_grade("a", path), "1")

    def test_a_story_that_only_asks_is_not_picked(self):
        self.assertTrue(ch3_live_feed._unanswered_teaser({"summary": "A dust was tested. Did they succeed?\u2026"}))
        self.assertFalse(ch3_live_feed._unanswered_teaser({"summary": "Did they succeed? Yes, in nine labs."}))

    def test_every_lane_has_a_brief_and_a_machine_rule(self):
        self.assertEqual(set(review.CHANNEL), set(review.BRIEF))
        self.assertLessEqual(set(review.CHANNEL), set(review.av.LANES))


class ScoreboardTests(unittest.TestCase):
    def test_24x7_number_is_the_run_history_not_the_web_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "state").mkdir()
            (root / "state/one-roof-live.json").write_text('{"no_laptop_24x7_percent": 100.0}', encoding="utf-8")
            (root / "state/workflow-heartbeat.json").write_text(
                '{"run_history_checked_at_utc": "x", "percent": 73.7}', encoding="utf-8")
            with mock.patch.object(scoreboard, "_run_ultimate", return_value={}):
                score = scoreboard.build(root)
        self.assertEqual(score["numbers"]["live_24x7_percent"], 73.7)
        self.assertEqual(score["cloud"]["container_checkpoints_percent"], 100.0)


class OneTimeGoTests(unittest.TestCase):
    def test_the_real_record_is_empty_and_the_owner_is_not_asked(self):
        record = json.loads((ROOT / go.RECORD).read_text(encoding="utf-8"))
        self.assertEqual(go.record_state(record), "NOT_GIVEN")
        self.assertIn("Owner direction", record["source"])

    def test_a_go_without_limits_date_and_words_is_invalid(self):
        record = json.loads((ROOT / go.RECORD).read_text(encoding="utf-8"))
        self.assertEqual(go.record_state(dict(record, status="GIVEN")), "INVALID")
        full = dict(record, status="GIVEN", given_at_utc="2027-01-01T00:00:00Z", owner_words="GO",
                    limits={"publish": "CH1", "money": "none", "delete": "none"})
        self.assertEqual(go.record_state(full), "GIVEN")

    def test_no_evidence_means_not_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = go.evaluate(Path(tmp), NOW)
        self.assertFalse(report["ready"] or report["may_ask_owner"])
        self.assertEqual(report["passed"], 0)

    def ready_tree(self, root: Path):
        stamp = NOW.isoformat()
        lanes = [{"lane": n, "status": "LIVE", "longest_silence_24h_hours": 1.0} for n in go.ALWAYS_ON]
        files = {
            "state/workflow-heartbeat.json": {"run_history_checked_at_utc": stamp, "lanes": lanes},
            "state/empire-gate-sweep.json": {"generated_at_utc": stamp, "all_pass": True, "rows": []},
            "state/av-auto-review.json": {"latest": {n: {"views_passed": 5, "gates_passed": 5} for n in go.VIDEO_LANES}},
            "state/ai-brain-proof.json": {"observed_at_utc": stamp, "failover": {"proven": True}},
            "state/token-lifecycle-status.json": {"configured_count": 6, "healthy_count": 6},
            "config/owner-publish-lock.json": {"state": "LOCKED"},
            go.RECORD: json.loads((ROOT / go.RECORD).read_text(encoding="utf-8")),
        }
        for rel, doc in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(json.dumps(doc), encoding="utf-8")

    def test_one_missing_proof_keeps_the_question_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.ready_tree(root)
            self.assertTrue(go.evaluate(root, NOW)["may_ask_owner"])
            self.assertFalse(go.evaluate(root, NOW + timedelta(days=3))["ready"], "old proof is no proof")
            beat = json.loads((root / "state/workflow-heartbeat.json").read_text())
            beat["lanes"][0]["longest_silence_24h_hours"] = 6.1
            (root / "state/workflow-heartbeat.json").write_text(json.dumps(beat))
            self.assertFalse(go.evaluate(root, NOW)["may_ask_owner"])

    def test_trading_messages_wait_for_the_same_answer(self):
        text = (WORKFLOWS / "empire-auto-update.yml").read_text(encoding="utf-8")
        self.assertIn("owner-go-readiness.json", text)
        self.assertIn("owner_may_be_asked()", (ROOT / "scripts/go_readiness_alert.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
