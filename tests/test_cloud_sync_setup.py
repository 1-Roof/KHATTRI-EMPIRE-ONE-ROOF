"""The setup stores a working login without ever showing it."""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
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

HIDDEN = ("client-hidden", "refresh-hidden", "access-hidden", "code-hidden")
FAKE_GH = """#!/bin/sh
echo "$@" >> "$GH_LOG/args"
[ "$1" = auth ] && exit 0
[ -n "$GH_DENY" ] && exit 1
cat > "$GH_LOG/$3"
"""


class Provider(BaseHTTPRequestHandler):
    """Stands in for Google and Dropbox on this machine."""

    folders: list[dict] = []
    extra: dict = {}
    calls: list[tuple[str, dict]] = []

    def _reply(self, doc):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(doc).encode())

    def do_GET(self):  # noqa: N802
        self._reply({"files": Provider.folders})

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if self.path.startswith("/token"):
            Provider.calls.append(("token", dict(urllib.parse.parse_qsl(body))))
            self._reply({"access_token": "access-hidden", "refresh_token": "refresh-hidden",
                         **Provider.extra})
        else:
            Provider.calls.append(("folder", json.loads(body)))
            self._reply({"id": "new-folder"})

    def log_message(self, *a):
        return


@unittest.skipIf(os.name == "nt", "the fake gh is a shell script")
class SetupTests(unittest.TestCase):
    def setUp(self):
        Provider.folders, Provider.extra, Provider.calls = [], {}, []
        server = HTTPServer(("127.0.0.1", 0), Provider)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.gh_log = Path(tmp.name)
        gh = self.gh_log / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        for patch in (mock.patch.dict(os.environ, {"GH_LOG": tmp.name}),
                      mock.patch.object(setup.shutil, "which", return_value=str(gh)),
                      mock.patch.object(cs, "TOKEN_URL", base + "/token"),
                      mock.patch.object(cs, "DROPBOX_TOKEN_URL", base + "/token"),
                      mock.patch.object(cs, "DRIVE_FILES", base + "/files")):
            patch.start()
            self.addCleanup(patch.stop)

    @staticmethod
    def browser(url):
        """Press Allow: Google sends the browser back to the loopback address."""
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if "redirect_uri" in query:
            back = query["redirect_uri"] + "?" + urllib.parse.urlencode(
                {"state": query["state"], "code": "code-hidden"})
            threading.Thread(target=lambda: urllib.request.urlopen(back, timeout=10).read(),
                             daemon=True).start()
        SetupTests.asked = query

    def run_setup(self, provider, *hidden):
        out = StringIO()
        with mock.patch("builtins.input", return_value="public-id"), \
                mock.patch.object(setup.getpass, "getpass", side_effect=hidden), \
                mock.patch.object(setup.webbrowser, "open", side_effect=self.browser), \
                redirect_stdout(out), redirect_stderr(out):
            code = setup.main([provider])
        shown = out.getvalue() + (self.gh_log / "args").read_text()
        for value in HIDDEN:
            self.assertNotIn(value, shown)
        return code, out.getvalue()

    def stored(self, name):
        return (self.gh_log / name).read_text()

    def test_drive_login_is_stored_in_the_form_the_sync_reads(self):
        self.assertEqual(self.run_setup("drive", "client-hidden")[0], 0)
        self.assertEqual(self.asked["scope"], "https://www.googleapis.com/auth/drive.file")
        self.assertEqual(self.asked["access_type"], "offline")
        self.assertEqual(self.stored("GOOGLE_DRIVE_FOLDER_ID"), "new-folder")
        self.assertEqual(cs._drive_token(self.stored("GOOGLE_DRIVE_SA_JSON")), ("access-hidden", {}))
        self.assertEqual(Provider.calls[-1][1]["refresh_token"], "refresh-hidden")

    def test_second_drive_run_reuses_the_folder(self):
        Provider.folders = [{"id": "old-folder"}]
        self.assertEqual(self.run_setup("drive", "client-hidden")[0], 0)
        self.assertEqual(self.stored("GOOGLE_DRIVE_FOLDER_ID"), "old-folder")
        self.assertNotIn("folder", [kind for kind, _ in Provider.calls])

    def test_dropbox_login_is_stored_in_the_form_the_sync_reads(self):
        self.assertEqual(self.run_setup("dropbox", "client-hidden", "code-hidden")[0], 0)
        self.assertEqual(self.asked["token_access_type"], "offline")
        self.assertEqual(cs._dropbox_token(self.stored("DROPBOX_TOKEN")), ("access-hidden", {}))

    def test_login_that_dies_in_seven_days_is_refused(self):
        Provider.extra = {"refresh_token_expires_in": 604800}
        code, shown = self.run_setup("drive", "client-hidden")
        self.assertEqual(code, 1)
        self.assertIn("Publish app", shown)
        self.assertFalse((self.gh_log / "GOOGLE_DRIVE_SA_JSON").exists())

    def test_github_refusal_is_reported_not_hidden(self):
        with mock.patch.dict(os.environ, {"GH_DENY": "1"}):
            code, shown = self.run_setup("dropbox", "client-hidden", "code-hidden")
        self.assertEqual(code, 1)
        self.assertIn("GitHub refused DROPBOX_TOKEN", shown)
        self.assertNotIn("saved on GitHub", shown)


if __name__ == "__main__":
    unittest.main()
