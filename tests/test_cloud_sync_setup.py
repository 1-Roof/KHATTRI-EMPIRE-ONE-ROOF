"""The phone login: a tap, a pasted code, and a lasting login nobody can see."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import cloud_sync_setup as setup  # noqa: E402
from scripts import one_roof_cloud_sync as cs  # noqa: E402

HIDDEN = ("client-hidden", "refresh-hidden", "access-hidden", "4/code-hidden", "pat-hidden")
API_OFF = {"error": {"code": 403, "message": "m" * 600, "errors": [{"reason": "accessNotConfigured"}]}}


class Provider(BaseHTTPRequestHandler):
    """Google and Dropbox on this machine. Checks PKCE the way they do."""

    def _reply(self, doc, status=200):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(doc).encode())

    def do_GET(self):  # noqa: N802
        state = self.server.state
        self._reply(API_OFF, 403) if state["api_off"] else self._reply({"files": state["folders"]})

    def do_POST(self):  # noqa: N802
        state = self.server.state
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if not self.path.startswith("/token"):
            state["folders"].append({"id": f"folder-{len(state['folders']) + 1}"})
            return self._reply(state["folders"][-1])
        form = dict(urllib.parse.parse_qsl(body))
        if form["grant_type"] == "refresh_token":
            good = form["refresh_token"] == "refresh-hidden"
        else:
            digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
            good = (form["code"] == "4/code-hidden" and state["challenge"]
                    == base64.urlsafe_b64encode(digest).rstrip(b"=").decode())
        if not good:
            return self._reply({"error": "invalid_grant", "error_description": "refresh-hidden"}, 400)
        self._reply({"access_token": "access-hidden", "refresh_token": "refresh-hidden", **state["extra"]})

    def log_message(self, *a):
        return


class PhoneLoginTests(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Provider)
        self.state = self.server.state = {"challenge": None, "folders": [], "api_off": False, "extra": {}}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        base = f"http://127.0.0.1:{self.server.server_port}"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.saved: dict[str, str] = {}
        self.github_accepts = True

        def store(value, name):
            if self.github_accepts:
                self.saved[name] = value
            return self.github_accepts

        for patch in (mock.patch.object(cs, "TOKEN_URL", base + "/token"),
                      mock.patch.object(cs, "DROPBOX_TOKEN_URL", base + "/token"),
                      mock.patch.object(cs, "DRIVE_FILES", base + "/files"),
                      mock.patch.object(setup.handoff, "store_refresh_token", side_effect=store)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_workflow(self, provider, inputs=None, **env):
        """One run of the workflow step: new process state, same GitHub secrets."""
        event, summary, output = (self.tmp / n for n in ("event", "summary", "output"))
        event.write_text(json.dumps({"inputs": inputs} if inputs is not None else {"schedule": "x"}))
        summary.write_text("")
        output.write_text("")
        env = {"GITHUB_EVENT_PATH": str(event), "GITHUB_STEP_SUMMARY": str(summary),
               "GITHUB_OUTPUT": str(output), "GH_SECRETS_SYNC_TOKEN": "pat-hidden",
               "YT_CREDENTIALS": json.dumps({"installed": {
                   "client_id": "1234-abc.apps.googleusercontent.com", "client_secret": "client-hidden"}}),
               **self.saved, **env}
        out = StringIO()
        clean = {k: v for k, v in os.environ.items() if k not in setup.STORED_AS.values()}
        with mock.patch.dict(os.environ, {**clean, **env}, clear=True), \
                redirect_stdout(out), redirect_stderr(out):
            code = setup.main([provider])
        shown = out.getvalue() + summary.read_text() + output.read_text()
        for value in HIDDEN:
            self.assertNotIn(value, shown)
        return code, shown

    def tap(self, shown):
        """Open the link from the run and press Allow."""
        link = re.search(r"Link: (\S+)", shown).group(1)
        asked = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(link).query))
        self.assertEqual(asked["code_challenge_method"], "S256")
        self.state["challenge"] = asked["code_challenge"]
        return asked

    def test_drive_from_first_red_run_to_a_working_login(self):
        code, shown = self.run_workflow("drive")
        self.assertEqual(code, 1)
        asked = self.tap(shown)
        self.assertEqual(asked["scope"], "https://www.googleapis.com/auth/drive.file")
        self.assertEqual(asked["access_type"], "offline")
        self.assertIn("drive.googleapis.com?project=1234", shown)
        landed = asked["redirect_uri"] + "?" + urllib.parse.urlencode(
            {"code": "4/code-hidden", "scope": asked["scope"]})
        code, shown = self.run_workflow("drive", {"code": landed})
        self.assertEqual(code, 0, shown)
        self.assertIn("saved=true", shown)
        self.assertEqual(list(self.saved), ["GOOGLE_DRIVE_SA_JSON"])
        code, shown = self.run_workflow("drive")
        self.assertEqual((code, shown), (0, ""))

    def test_dropbox_asks_for_the_app_then_the_code(self):
        code, shown = self.run_workflow("dropbox")
        self.assertEqual(code, 1)
        self.assertIn("developers/apps/create", shown)
        asked = self.tap(self.run_workflow("dropbox", {"app_key": "key1", "code": ""})[1])
        self.assertEqual((asked["client_id"], asked["token_access_type"]), ("key1", "offline"))
        code, shown = self.run_workflow("dropbox", {"app_key": "key1", "code": " 4/code-hidden\n"})
        self.assertEqual(code, 0, shown)
        self.assertEqual(json.loads(self.saved["DROPBOX_TOKEN"]),
                         {"app_key": "key1", "refresh_token": "refresh-hidden"})
        self.assertEqual(self.run_workflow("dropbox")[0], 0)

    def test_code_is_useless_to_anyone_without_the_runner_secret(self):
        self.tap(self.run_workflow("drive")[1])
        code, shown = self.run_workflow("drive", {"code": "4/code-hidden"}, GH_SECRETS_SYNC_TOKEN="other")
        self.assertEqual(code, 1)
        self.assertIn("http=400 invalid_grant", shown)
        self.assertEqual(self.saved, {})

    def test_login_that_stopped_working_shows_a_new_link(self):
        for provider, dead in (("drive", {"type": "authorized_user", "client_id": "c", "client_secret": "s",
                                          "refresh_token": "dead"}),
                               ("dropbox", {"app_key": "key1", "refresh_token": "dead"})):
            with self.subTest(provider=provider):
                self.saved = {setup.STORED_AS[provider]: json.dumps(dead)}
                code, shown = self.run_workflow(provider)
                self.assertEqual(code, 1)
                self.assertIn("http=400 token exchange failed invalid_grant", shown)
                self.tap(shown)

    def test_drive_api_off_keeps_the_login_and_says_what_to_tap(self):
        self.tap(self.run_workflow("drive")[1])
        self.state["api_off"] = True
        code, shown = self.run_workflow("drive", {"code": "4%2Fcode-hidden"})
        self.assertEqual(code, 1)
        self.assertIn("accessNotConfigured", shown)
        self.assertIn("project=1234", shown)
        self.assertNotIn("saved=true", shown)
        self.assertIn("GOOGLE_DRIVE_SA_JSON", self.saved)

    def test_login_that_cannot_last_or_be_saved_is_not_called_saved(self):
        self.tap(self.run_workflow("drive")[1])
        self.state["extra"] = {"refresh_token_expires_in": 604800}
        code, shown = self.run_workflow("drive", {"code": "4/code-hidden"})
        self.assertEqual((code, self.saved), (1, {}))
        self.assertIn("Publish app", shown)
        self.state["extra"], self.github_accepts = {}, False
        code, shown = self.run_workflow("drive", {"code": "4/code-hidden"})
        self.assertEqual(code, 1)
        self.assertIn("GitHub refused to save", shown)
        self.assertNotIn("saved=true", shown)

    def test_missing_sync_token_is_named(self):
        code, shown = self.run_workflow("drive", GH_SECRETS_SYNC_TOKEN="")
        self.assertEqual(code, 1)
        self.assertIn("GH_SECRETS_SYNC_TOKEN secret is missing", shown)

    def test_second_upload_uses_the_same_folder(self):
        self.assertEqual(cs._drive_folder("t"), ("folder-1", {}))
        self.assertEqual(cs._drive_folder("t"), ("folder-1", {}))
        self.state["api_off"] = True
        self.assertIsNone(cs._drive_folder("t")[0])
        self.assertEqual(len(self.state["folders"]), 1)

    def test_workflows_never_put_the_form_in_the_public_log(self):
        for provider in setup.STORED_AS:
            text = (ROOT / f".github/workflows/one-roof-{provider}-sync.yml").read_text(encoding="utf-8")
            used = re.findall(r"\$\{\{[^}]*(?:inputs|github\.event)[^}]*\}\}", text)
            self.assertEqual(used, ["${{ inputs.code != '' }}"])


if __name__ == "__main__":
    unittest.main()
