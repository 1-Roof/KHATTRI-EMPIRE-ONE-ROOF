"""The phone login must save only the empire's own lasting Page login."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from scripts import meta_login

ROOT = Path(__file__).resolve().parents[1]
ENV = {"META_APP_ID": "111", "META_APP_SECRET": "app-hidden", "FB_PAGE_ID": "222",
       "IG_BUSINESS_ACCOUNT_ID": "333", "GH_SECRETS_SYNC_TOKEN": "pat-hidden",
       "FB_PAGE_ACCESS_TOKEN": "dead", "IG_GRAPH_ACCESS_TOKEN": "dead",
       "GITHUB_REPOSITORY": "owner/repo"}


class MetaLoginTests(unittest.TestCase):
    def setUp(self):
        self.asked, self.page, self.info = [], {
            "id": "222", "access_token": "page-hidden", "instagram_business_account": {"id": "333"},
        }, {"scopes": list(meta_login.SCOPES), "expires_at": 0}

    def _open(self, url, timeout=0):
        parts = urllib.parse.urlsplit(url)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
        path = parts.path.split("/", 2)[2]
        self.asked.append((path, query))
        if query.get("access_token") == "dead":
            raise urllib.error.HTTPError(url, 400, "", {}, io.BytesIO(
                b'{"error":{"code":190,"error_subcode":460,"message":"dead"}}'))
        if path == "oauth/access_token":
            body = {"access_token": "user-hidden"}
        elif path == "debug_token":
            body = {"data": self.info}
        else:
            body = self.page
        return io.BytesIO(json.dumps(body).encode())

    def run_main(self, address="", **env):
        with tempfile.TemporaryDirectory() as tmp:
            event, summary = Path(tmp, "event.json"), Path(tmp, "summary.md")
            event.write_text(json.dumps({"inputs": {"facebook_address": address}}))
            full = {**ENV, "GITHUB_EVENT_PATH": str(event), "GITHUB_STEP_SUMMARY": str(summary), **env}
            out = io.StringIO()
            with mock.patch.dict(os.environ, full, clear=True), redirect_stdout(out), \
                 mock.patch("urllib.request.urlopen", side_effect=self._open), \
                 mock.patch.object(meta_login.handoff, "store_refresh_token", return_value=True) as save:
                rc = meta_login.main()
            shown = out.getvalue() + (summary.read_text() if summary.exists() else "")
        for hidden in ("app-hidden", "pat-hidden", "user-hidden", "page-hidden", "code-hidden"):
            self.assertNotIn(hidden, shown)
        return rc, shown, save

    def address(self):
        return f"http://localhost/?code=code-hidden&state={meta_login.STATE}#_=_"

    def test_a_missing_key_is_named_before_any_link(self):
        rc, shown, _ = self.run_main(META_APP_SECRET="")
        self.assertEqual(rc, 1)
        self.assertIn("META_APP_SECRET", shown)
        self.assertNotIn("dialog/oauth", shown)

    def test_dead_login_gives_the_allow_link(self):
        rc, shown, save = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("https://www.facebook.com/v27.0/dialog/oauth?client_id=111", shown)
        self.assertIn("pages_manage_posts", shown)
        save.assert_not_called()

    def test_the_owner_app_is_used_when_no_app_id_is_saved(self):
        _, shown, _ = self.run_main(META_APP_ID="")
        self.assertIn("client_id=" + meta_login.APP_ID, shown)

    def test_allow_saves_the_lasting_page_login_for_both(self):
        rc, _, save = self.run_main(self.address())
        self.assertEqual(rc, 0)
        self.assertEqual([c.args for c in save.call_args_list],
                         [("page-hidden", "FB_PAGE_ACCESS_TOKEN"), ("page-hidden", "IG_GRAPH_ACCESS_TOKEN")])

    def test_foreign_or_short_logins_are_never_saved(self):
        def other_page(): self.page["id"] = "999"
        def other_instagram(): self.page["instagram_business_account"] = {"id": "999"}
        def runs_out(): self.info["expires_at"] = 1
        def not_ticked(): self.info["scopes"] = ["pages_show_list"]
        for change in (other_page, other_instagram, runs_out, not_ticked):
            with self.subTest(change.__name__):
                self.setUp()
                change()
                rc, _, save = self.run_main(self.address())
                self.assertEqual(rc, 1)
                save.assert_not_called()

    def test_a_pasted_address_from_another_login_is_refused(self):
        rc, _, save = self.run_main("http://localhost/?code=code-hidden&state=other")
        self.assertEqual(rc, 1)
        save.assert_not_called()

    def test_workflow_never_puts_the_address_in_env_or_a_command(self):
        text = (ROOT / ".github/workflows/empire-token-lifecycle.yml").read_text(encoding="utf-8")
        self.assertIn("facebook_address:", text)
        self.assertNotIn("inputs.facebook_address", text)


if __name__ == "__main__":
    unittest.main()
