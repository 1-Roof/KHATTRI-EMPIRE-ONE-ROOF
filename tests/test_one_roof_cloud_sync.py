"""Cloud sync must never claim an upload it did not perform."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import one_roof_cloud_sync as cs  # noqa: E402


class CloudSyncTests(unittest.TestCase):
    def setUp(self):
        # No test may reach the real Drive listing.
        patcher = mock.patch.object(cs, "_drive_existing", return_value=None)
        self.existing = patcher.start()
        self.addCleanup(patcher.stop)

    def test_drive_never_uploads_a_second_identical_copy(self):
        self.existing.return_value = {"id": "old", "name": "render.yaml", "size": "1"}
        with mock.patch.object(cs, "_post") as post:
            result = cs.drive_sync(ROOT / "render.yaml", "fake", "folder-id")
        post.assert_not_called()
        self.assertEqual((result["ok"], result["state"], result["id"]), (True, "ALREADY_SYNCED", "old"))

    def test_failure_code_is_short_and_never_the_raw_body(self):
        self.assertEqual(cs._reason_code({"reason": '{"error_summary": "expired_access_token/..", "error": {".tag": "x"}}'}),
                         "expired_access_token/..")
        self.assertEqual(cs._reason_code({"reason": '{"error": {"code": 403, "errors": [{"reason": "storageQuotaExceeded"}]}}'}),
                         "storageQuotaExceeded")
        self.assertEqual(cs._reason_code({"reason": '{"error": {"message": "who@x", "errors": [{"reason": "notFound", "mess'}),
                         "notFound")

    def run_sync(self, args, env=None):
        clean = {k: v for k, v in os.environ.items()
                 if k not in ("DROPBOX_TOKEN", "GOOGLE_DRIVE_SA_JSON",
                              "GOOGLE_DRIVE_FOLDER_ID")}
        clean.update(env or {})
        return subprocess.run([sys.executable, "-B", "scripts/one_roof_cloud_sync.py", *args],
                              cwd=ROOT, capture_output=True, text=True,
                              timeout=180, env=clean)

    def run_sync_with_temp_file(self, args, env=None):
        """Use self-contained input so scoped sparse checkouts need no media blobs."""
        with tempfile.TemporaryDirectory(prefix="cloud-sync-test-") as temp_dir:
            media = Path(temp_dir) / "sample.mp4"
            media.write_bytes(b"test media bytes")
            args = [str(media) if item == "__TEST_MEDIA__" else item for item in args]
            return self.run_sync(args, env)

    def test_missing_file_refuses(self):
        done = self.run_sync(["--file", "nope.mp4"])
        self.assertEqual(done.returncode, 2)
        self.assertFalse(json.loads(done.stdout)["ok"])

    def test_absent_credentials_report_not_configured_and_never_upload(self):
        done = self.run_sync_with_temp_file(["--file", "__TEST_MEDIA__"])
        report = json.loads(done.stdout)
        providers = {r["provider"]: r for r in report["results"]}
        self.assertEqual(providers["dropbox"]["state"], "NOT_CONFIGURED")
        self.assertEqual(providers["google_drive"]["state"], "NOT_CONFIGURED")
        self.assertNotIn("rev", providers["dropbox"])
        self.assertNotIn("id", providers["google_drive"])

    def test_automation_mode_fails_closed_when_credentials_are_missing(self):
        done = self.run_sync_with_temp_file(["--file", "__TEST_MEDIA__",
                                             "--dropbox", "--require-configured", "--json"])
        self.assertEqual(done.returncode, 1)
        report = json.loads(done.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["results"][0]["state"], "NOT_CONFIGURED")

    def test_dropbox_rejects_a_bad_token_without_lying(self):
        with mock.patch.object(cs, "_post", return_value=(401, b'{"error":"invalid_access_token"}')):
            result = cs.dropbox_sync(ROOT / "render.yaml", "fake")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 401)

    def test_dropbox_success_requires_matching_size(self):
        payload = json.dumps({"size": 999, "path_display": "/x", "rev": "r"}).encode()
        with mock.patch.object(cs, "_post", return_value=(200, payload)):
            result = cs.dropbox_sync(ROOT / "render.yaml", "fake")
        self.assertFalse(result["ok"], "size mismatch must not be success")

    def test_dropbox_keeps_a_different_file_that_already_holds_the_name(self):
        source = ROOT / "render.yaml"
        size = source.stat().st_size
        calls = []

        def post(url, data, headers, timeout=120):
            calls.append(json.loads(headers["Dropbox-API-Arg"]))
            if len(calls) == 1:
                return 409, b'{"error_summary": "path/conflict/file/..."}'
            return 200, json.dumps({"size": size, "path_display": calls[-1]["path"]}).encode()

        with mock.patch.object(cs, "_post", side_effect=post):
            result = cs.dropbox_sync(source, "fake")
        self.assertTrue(result["ok"], result)
        self.assertEqual([c["mode"] for c in calls], ["add", "add"], "never overwrite")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
        self.assertEqual(result["path"], f"{cs.DROPBOX_ROOT}/render-{digest}.yaml")

    def test_drive_failed_duplicate_check_uploads_nothing(self):
        for error in (urllib.error.HTTPError("u", 503, "busy", None, None), TimeoutError(), ValueError()):
            self.existing.side_effect = error
            with self.subTest(error=error), mock.patch.object(cs, "_post") as post:
                result = cs.drive_sync(ROOT / "render.yaml", "fake", "folder-id")
                post.assert_not_called()
                self.assertFalse(result["ok"])

    def test_a_file_deleted_in_the_repo_is_never_deleted_in_the_cloud(self):
        # One direction only: the sync knows no delete request, and a missing
        # source stops before any network call.
        env = {"DROPBOX_TOKEN": "t", "GOOGLE_DRIVE_SA_JSON": "{}", "GOOGLE_DRIVE_FOLDER_ID": "f"}
        with mock.patch.dict(os.environ, env), mock.patch.object(cs.urllib.request, "urlopen") as net, \
                mock.patch.object(sys, "argv", ["sync", "--file", "deleted-test-file.mp4"]), \
                redirect_stdout(StringIO()):
            self.assertEqual(cs.main(), 2)
        net.assert_not_called()
        source = (ROOT / "scripts" / "one_roof_cloud_sync.py").read_text(encoding="utf-8")
        for word in ("files/delete", "DELETE", '"trashed": True', "overwrite"):
            self.assertNotIn(word, source)

    def test_drive_success_requires_provider_name_and_exact_size(self):
        payload = json.dumps({"id": "drive-id", "name": "render.yaml",
                              "size": str((ROOT / "render.yaml").stat().st_size)}).encode()
        with mock.patch.object(cs, "_post", return_value=(200, payload)):
            result = cs.drive_sync(ROOT / "render.yaml", "fake", "folder-id")
        self.assertTrue(result["ok"])
        self.assertEqual(result["size_bytes"], int(result["provider_size_bytes"]))

    def test_drive_size_mismatch_is_not_success(self):
        payload = json.dumps({"id": "drive-id", "name": "render.yaml", "size": "999"}).encode()
        with mock.patch.object(cs, "_post", return_value=(200, payload)):
            result = cs.drive_sync(ROOT / "render.yaml", "fake", "folder-id")
        self.assertFalse(result["ok"])
        self.assertIn("reason", result)

    def test_upload_targets_the_owner_folder(self):
        self.assertEqual(cs.DROPBOX_ROOT, "/KHATTRI-EMPIRE-ONE-ROOF")

    def test_drive_requires_both_secret_and_folder(self):
        done = self.run_sync(["--file", "render.yaml", "--drive"],
                             env={"GOOGLE_DRIVE_SA_JSON": "{}"})
        report = json.loads(done.stdout)
        self.assertEqual(report["results"][0]["state"], "NOT_CONFIGURED")


class TokenTests(unittest.TestCase):
    """The access token is fetched fresh, and a refusal never prints a secret."""

    DROPBOX = json.dumps({"app_key": "k", "app_secret": "s-secret", "refresh_token": "r-secret"})
    DRIVE = json.dumps({"type": "authorized_user", "client_id": "c",
                        "client_secret": "s-secret", "refresh_token": "r-secret"})

    def test_refresh_token_is_exchanged_at_the_provider(self):
        for exchange, secret, url in ((cs._dropbox_token, self.DROPBOX, cs.DROPBOX_TOKEN_URL),
                                      (cs._drive_token, self.DRIVE, cs.TOKEN_URL)):
            with self.subTest(url=url), mock.patch.object(
                    cs, "_post", return_value=(200, b'{"access_token": "fresh"}')) as post:
                self.assertEqual(exchange(secret), ("fresh", {}))
                self.assertEqual(post.call_args.args[0], url)
                form = urllib.parse.parse_qs(post.call_args.args[1].decode())
                self.assertEqual(form["grant_type"], ["refresh_token"])
                self.assertEqual(form["refresh_token"], ["r-secret"])

    def test_phone_made_dropbox_login_needs_no_app_secret(self):
        with mock.patch.object(cs, "_post", return_value=(200, b'{"access_token": "fresh"}')) as post:
            self.assertEqual(cs._dropbox_token('{"app_key": "k", "refresh_token": "r"}'), ("fresh", {}))
        self.assertEqual(urllib.parse.parse_qs(post.call_args.args[1].decode()),
                         {"grant_type": ["refresh_token"], "refresh_token": ["r"], "client_id": ["k"]})

    def test_plain_dropbox_token_still_works_without_an_exchange(self):
        with mock.patch.object(cs, "_post") as post:
            self.assertEqual(cs._dropbox_token("sl.abc"), ("sl.abc", {}))
        post.assert_not_called()

    def test_service_account_key_still_signs_its_own_request(self):
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
        except ImportError:
            self.skipTest("cryptography is not installed")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()).decode()
        secret = json.dumps({"type": "service_account", "client_email": "a@b", "private_key": key})
        with mock.patch.object(cs, "_post", return_value=(200, b'{"access_token": "fresh"}')) as post:
            self.assertEqual(cs._drive_token(secret), ("fresh", {}))
        self.assertIn(b"jwt-bearer", post.call_args.args[1])

    def test_unusable_secret_is_refused_before_any_request(self):
        with mock.patch.object(cs, "_post") as post:
            for exchange, secret in ((cs._dropbox_token, "{}"), (cs._dropbox_token, "{broken"),
                                     (cs._drive_token, "{}"), (cs._drive_token, "not json"),
                                     (cs._drive_token, "[]"),
                                     (cs._drive_token, '{"type": "authorized_user"}'),
                                     (cs._drive_token,
                                      '{"client_email": "a@b", "private_key": "broken"}')):
                with self.subTest(secret=secret):
                    token, why = exchange(secret)
                    self.assertIsNone(token)
                    self.assertTrue(why["reason"])
        post.assert_not_called()

    def test_refused_exchange_fails_the_run_and_hides_every_secret(self):
        reply = b'{"error": "invalid_grant", "error_description": "r-secret s-secret"}'
        env = {"DROPBOX_TOKEN": self.DROPBOX, "GOOGLE_DRIVE_SA_JSON": self.DRIVE,
               "GOOGLE_DRIVE_FOLDER_ID": "f", "GITHUB_ACTIONS": "true"}
        out, err = StringIO(), StringIO()
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(sys, "argv", ["sync", "--file", str(ROOT / "render.yaml")]), \
                mock.patch.object(cs, "_post", return_value=(400, reply)) as post, \
                redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(cs.main(), 1)
        self.assertEqual(post.call_count, 2, "a refused token must not be followed by an upload")
        self.assertEqual([r["ok"] for r in json.loads(out.getvalue())["results"]], [False, False])
        self.assertEqual(err.getvalue().count("http=400 token exchange failed invalid_grant"), 2)
        self.assertNotIn("secret", (out.getvalue() + err.getvalue()).lower())


class DriveLookupTests(unittest.TestCase):
    def lookup(self, md5):
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = json.dumps(
            {"files": [{"id": "a", "name": "render.yaml", "md5Checksum": md5}]}).encode()
        with mock.patch.object(cs.urllib.request, "urlopen", return_value=reply):
            return cs._drive_existing(ROOT / "render.yaml", "fake", "folder-id")

    def test_only_identical_bytes_count_as_already_there(self):
        digest = hashlib.md5((ROOT / "render.yaml").read_bytes(), usedforsecurity=False).hexdigest()
        self.assertEqual(self.lookup(digest)["id"], "a")
        self.assertIsNone(self.lookup("0" * 32), "same name, other content must still upload")


if __name__ == "__main__":
    unittest.main()
