"""The publish guard on its own, and the workflows that rely on it.

This file imports no publisher, so it also runs in the scoped pull request
check. test_publish_guard_lanes.py runs the real publishers with the guard.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts import publish_guard

MINE = "UC_mine"
LANES = ("ch1", "ch2", "ch3", "instagram", "facebook")
CHANNEL_ENV = {"ch1": "EXPECTED_CHANNEL_ID", "ch2": "CH2_EXPECTED_CHANNEL_ID",
               "ch3": "CH3_EXPECTED_CHANNEL_ID"}


class Reply(io.BytesIO):
    def __init__(self, body=None, headers=None):
        super().__init__(json.dumps(body or {}).encode())
        self.headers = headers or {}


class FakeInternet:
    """YouTube, Meta and the GitHub file API, reduced to what publishers use."""

    def __init__(self):
        self.on_channel: list[str] = []   # every video that appeared somewhere
        self.sessions = 0
        self.files: dict[str, dict] = {}  # publish records on main
        self.channel = MINE
        self.final = None                 # what happens on the request that posts
        self.github_down = False
        self.lose_github_reply = 0
        self.lose_git_race = 0

    def error(self, url, code, body=""):
        return urllib.error.HTTPError(url, code, "error", {}, io.BytesIO(body.encode()))

    def post(self, url, reply):
        """The request after which the video is visible."""
        if isinstance(self.final, tuple):
            raise self.error(url, *self.final)
        self.on_channel.append(self.channel)
        if self.final == "lost":
            raise TimeoutError("reply lost")
        if self.final == "http500":
            raise self.error(url, 503)
        if self.final == "garbage":
            return io.BytesIO(b"<html>")
        if self.final == "no-id":
            return Reply({})
        if self.final == "killed":
            raise SystemExit("runner cancelled")
        return Reply(reply)

    def github(self, req, url):
        path = url.split("/contents/")[1].split("?")[0]
        if self.github_down:
            raise urllib.error.URLError("no route")
        if req.get_method() == "GET":
            if path not in self.files:
                raise self.error(url, 404)
            raw = json.dumps(self.files[path]).encode()
            return Reply({"content": base64.b64encode(raw).decode(), "sha": self.sha(path)})
        body = json.loads(req.data)
        assert body["branch"] == "main" and "[skip ci]" in body["message"]
        if self.lose_git_race:
            self.lose_git_race -= 1
            raise self.error(url, 409)
        if path in self.files and body.get("sha") != self.sha(path):
            raise self.error(url, 409 if "sha" in body else 422)
        self.files[path] = json.loads(base64.b64decode(body["content"]))
        if self.lose_github_reply:
            self.lose_github_reply -= 1
            raise TimeoutError("reply lost")
        return Reply({"content": {"sha": self.sha(path)}})

    def sha(self, path):
        return hashlib.sha1(json.dumps(self.files[path], sort_keys=True).encode()).hexdigest()

    def __call__(self, req, timeout=None):
        url = req if isinstance(req, str) else req.full_url
        host = urllib.parse.urlsplit(url).hostname
        if host == "api.github.com":
            return self.github(req, url)
        if host == "oauth2.googleapis.com":
            return Reply({"access_token": "tok"})
        if "/youtube/v3/channels" in url:
            return Reply({"items": [{"id": self.channel}]})
        if "uploadType=resumable" in url:
            self.sessions += 1
            return Reply({}, {"Location": "https://upload.invalid/session"})
        if host == "upload.invalid":
            return self.post(url, {"id": "vid1", "snippet": {"channelId": self.channel}})
        if url.endswith("/ig1/media"):
            return Reply({"id": "container1"})
        if host == "rupload.facebook.com":
            return Reply({"success": True})
        if "fields=status_code" in url:
            return Reply({"status_code": "FINISHED"})
        if url.endswith("/media_publish") or url.endswith("/page1/videos"):
            return self.post(url, {"id": "vid1"})
        raise AssertionError(f"unexpected request: {url}")


class TestPrivateLedger(unittest.TestCase):
    """Private mode: records are files committed to the private origin."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.bare = root / "origin.git"
        self.work = root / "work"
        # The scoped runner sets GIT_ALLOW_PROTOCOL='' (no transports at all),
        # which also blocks this test's local clone/push; a real publish job
        # runs with the default protocol policy, so mirror that here.
        env = mock.patch.dict(os.environ, {
            "PRIVATE_WORKSPACE_ORIGIN": str(self.bare),
            "PUBLISH_LEDGER_ROOT": str(self.work),
            "GITHUB_RUN_ID": "4242",
            "GIT_ALLOW_PROTOCOL": "file",
        })
        env.start(); self.addCleanup(env.stop)
        import subprocess
        def git(*args, cwd):
            subprocess.run(["git", "-c", "protocol.file.allow=always", *args],
                           cwd=cwd, check=True, capture_output=True)
        git("init", "-q", "-b", "main", "--bare", str(self.bare), cwd=root)
        git("clone", "-q", str(self.bare), str(self.work), cwd=root)
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q",
            "--allow-empty", "-m", "base", cwd=self.work)
        git("push", "-q", "origin", "HEAD:main", cwd=self.work)

    def record_path(self):
        digest = hashlib.sha256(b"private-video").hexdigest()
        return self.work / "state" / "publish-attempts" / "ch3" / f"file-{digest}.json"

    def test_claim_writes_commits_and_blocks_the_second_claim(self):
        import subprocess
        with publish_guard.claim("ch3", video_sha256=hashlib.sha256(b"private-video").hexdigest()) as attempt:
            attempt.ref = "yt:vid1"
            attempt.sent()
        saved = json.loads(self.record_path().read_text(encoding="utf-8"))
        self.assertEqual(saved["state"], "SENT")
        self.assertEqual(saved["provider_ref"], "yt:vid1")
        # The commit reached the bare private origin: the post-step can save it.
        log = subprocess.run(["git", "-C", str(self.bare), "log", "--format=%s", "main"],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("publish record: ch3 SENT", log)
        with self.assertRaises(publish_guard.AlreadySent):
            publish_guard.claim("ch3", video_sha256=hashlib.sha256(b"private-video").hexdigest())
        # The refused second claim did not rewrite the settled record.
        self.assertEqual(json.loads(self.record_path().read_text()).get("state"), "SENT")

    def test_record_path_cannot_escape_the_ledger_root(self):
        with self.assertRaises(publish_guard.PublishRefused):
            publish_guard._read("../outside.json")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.net = FakeInternet()
        self.start(mock.patch("urllib.request.urlopen", side_effect=self.net))
        self.start(mock.patch("time.sleep"))
        oauth = json.dumps({"client_id": "id", "client_secret": "secret"})
        env = {
            "GH_TOKEN": "gh", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "run-1",
            "CH3_PUBLISH_AUTHORIZED": "true", "IG_PUBLISH_AUTHORIZED": "true",
            "FB_PUBLISH_AUTHORIZED": "true",
            "IG_GRAPH_ACCESS_TOKEN": "t", "IG_BUSINESS_ACCOUNT_ID": "ig1",
            "FB_PAGE_ACCESS_TOKEN": "t", "FB_PAGE_ID": "page1",
            "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": "", "IG_VIDEO_PUBLIC_URL": "",
        }
        for prefix in ("", "CH2_", "CH3_"):
            env[f"{prefix}YT_CREDENTIALS"] = oauth
            env[f"{prefix}YT_TOKENS_MAIN"] = "refresh"
        env.update({name: MINE for name in CHANNEL_ENV.values()})
        self.start(mock.patch.dict(os.environ, env))
        self.new_runner()

    def start(self, patcher):
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def new_runner(self):
        """Each workflow run starts with an empty temp folder."""
        folder = tempfile.mkdtemp(dir=self.dir)
        self.start(mock.patch("tempfile.tempdir", folder))

    def states(self, lane):
        return {doc["state"] for path, doc in self.net.files.items() if f"/{lane}/" in path}

    def each(self, lanes=LANES):
        for lane in lanes:
            with self.subTest(lane=lane):
                self.net.__init__()
                self.new_runner()
                yield lane


class ClaimTests(Case):
    def claim(self, sha="a" * 64, **kwargs):
        return publish_guard.claim("ch1", video_sha256=sha, **kwargs)

    def test_of_two_runs_that_both_saw_no_record_one_wins(self):
        self.claim()
        with mock.patch.object(publish_guard, "_read", side_effect=[(None, None)] * 5):
            with self.assertRaises(publish_guard.PublishRefused):
                self.claim()

    def test_a_lost_race_and_a_lost_reply_are_retried(self):
        self.net.lose_git_race = 2
        self.net.lose_github_reply = 1
        self.claim().sent()
        self.assertEqual(self.states("ch1"), {"SENT"})

    def test_an_unreadable_record_blocks(self):
        self.claim()
        for path in self.net.files:
            self.net.files[path] = {"schema": "other"}
        with self.assertRaises(publish_guard.PublishRefused):
            self.claim()

    def test_a_refused_claim_releases_its_first_record(self):
        self.claim(content="same words")
        with self.assertRaises(publish_guard.AlreadySent):
            self.claim("b" * 64, content="Same   WORDS")
        self.assertTrue(self.claim("b" * 64, content="other words"))

    def test_a_record_that_cannot_be_updated_still_blocks(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            with self.claim() as attempt:
                attempt.sending()
                self.net.github_down = True
                attempt.sent()
        self.net.github_down = False
        self.assertIn("::warning", err.getvalue())
        with self.assertRaises(publish_guard.AlreadySent):
            self.claim()

    def test_resolve_needs_evidence_and_an_old_enough_record(self):
        path = next(iter(self.claim(content="words").blobs))
        with self.assertRaises(publish_guard.PublishRefused):
            publish_guard.resolve(path, "NOT_SENT", " ")
        with self.assertRaises(publish_guard.PublishRefused):
            publish_guard.resolve(path, "NOT_SENT", "looked at Studio")
        old = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        for doc in self.net.files.values():
            doc["claimed_at"] = old
        with contextlib.redirect_stdout(io.StringIO()):
            code = publish_guard.main(["resolve", path, "not-sent", "--evidence", "looked at Studio"])
        self.assertEqual((code, self.states("ch1")), (0, {"NOT_SENT"}))
        self.assertTrue(self.claim(content="words"))


class ChannelTests(Case):
    def test_only_the_expected_channel_is_accepted(self):
        def check():
            return publish_guard.require_youtube_channel("tok", "EXPECTED_CHANNEL_ID")

        self.assertEqual(check(), MINE)
        with mock.patch.dict(os.environ, {"EXPECTED_CHANNEL_ID": " "}):
            self.assertRaisesRegex(publish_guard.PublishRefused, "is not set", check)
        self.net.channel = "UC_someone_else"
        self.assertRaisesRegex(publish_guard.PublishRefused, "wrong channel", check)

    def test_an_unanswered_channel_check_refuses(self):
        for answer in (urllib.error.URLError("x"), self.net.error("u", 403), io.BytesIO(b"[]"),
                       Reply({"items": []}), Reply({"items": [{"id": MINE}, {"id": "UC_2"}]})):
            with mock.patch("urllib.request.urlopen", side_effect=[answer]):
                with self.assertRaises(publish_guard.PublishRefused):
                    publish_guard.require_youtube_channel("tok", "EXPECTED_CHANNEL_ID")


class WorkflowTests(unittest.TestCase):
    def test_no_publish_workflow_cancels_itself_or_lacks_the_record_token(self):
        folder = Path(__file__).resolve().parents[1] / ".github" / "workflows"
        steps = {
            "ch1-publish-approved.yml": "--publish-approved",
            "ch1-daily-produce.yml": "--publish-approved",
            "ch2-master-release.yml": "scripts/ch2_youtube_publish.py",
            "ch3-daily-produce.yml": "ch3_youtube_publish.py --draft \"$DRAFT_PATH\" --video \"$VIDEO_PATH\" --privacy",
            "instagram-daily-produce.yml": "\"$VIDEO_PATH\" > runtime/instagram-autopilot/publish-result.json",
            "facebook-daily-produce.yml": "> runtime/facebook-autopilot/publish-result.json",
        }
        for name, marker in steps.items():
            text = (folder / name).read_text(encoding="utf-8")
            with self.subTest(workflow=name):
                self.assertIn("cancel-in-progress: false", text)
                self.assertNotIn("cancel-in-progress: true", text)
                self.assertIn("contents: write", text)
                found = [step for step in text.split("\n      - ") if marker in step]
                self.assertTrue(found)
                for step in found:
                    # The poller gives the token to its whole job instead.
                    self.assertIn("GH_TOKEN:", text if name == "ch1-publish-approved.yml" else step)


if __name__ == "__main__":
    unittest.main()
