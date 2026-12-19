"""The notifier is the one place that could leak a token into a chat message."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import empire_event_notifier as n  # noqa: E402


class SanitizeTests(unittest.TestCase):
    def test_a_google_oauth_token_is_redacted(self):
        out = n._sanitize("token ya29.a0AfH6SMabcdefghij leaked")
        self.assertNotIn("ya29.", out)

    def test_a_facebook_token_is_redacted(self):
        self.assertNotIn("EAAG", n._sanitize("EAAGabcdefghijklm failed"))

    def test_a_google_refresh_token_is_redacted(self):
        self.assertNotIn("1//", n._sanitize("1//0gAbCdEfGhIj stored"))

    def test_a_github_token_is_redacted(self):
        for prefix in ("ghp_", "ghs_"):
            with self.subTest(prefix=prefix):
                out = n._sanitize(f"{prefix}abcdefghijklmnop")
                self.assertNotIn(prefix, out)

    def test_plain_text_survives(self):
        self.assertIn("render", n._sanitize("render failed on EP01"))

    def test_empty_stays_empty(self):
        self.assertEqual(n._sanitize(""), "")


class PatternTests(unittest.TestCase):
    def test_a_real_shaped_bot_token_matches(self):
        self.assertTrue(n.TOKEN_RE.fullmatch("123456789:AAH-abc_def_Ghijklmnopqrstu"))

    def test_a_short_token_does_not_match(self):
        self.assertIsNone(n.TOKEN_RE.fullmatch("123:abc"))

    def test_a_chat_id_matches(self):
        self.assertTrue(n.CHAT_ID_RE.fullmatch("-1001234567890"))

    def test_a_word_is_not_a_chat_id(self):
        self.assertIsNone(n.CHAT_ID_RE.fullmatch("general"))

    def test_dedup_state_is_repo_local(self):
        self.assertEqual(n.EVENT_DEDUP_STATE_PATH.parent, n.ROOT / "state")

    def test_cooldown_is_six_hours(self):
        self.assertEqual(n.DEFAULT_DEDUP_COOLDOWN_SECONDS, 6 * 3600)


class SendFallbackTests(unittest.TestCase):
    """A Telegram Markdown parse error must retry as plain text, not drop."""

    VALID_TOKEN = "123456789:AAFakeTokenForUnitTestsabcdefghijklmnopqrstuv"
    VALID_CHAT = "-1001234567890"

    def _env(self, patch):
        patch.setenv("TELEGRAM_BOT_TOKEN", self.VALID_TOKEN)
        patch.setenv("TELEGRAM_CHAT_ID", self.VALID_CHAT)
        patch.setenv("NOTIFICATION_GOV_DISABLED", "1")  # transport tests exercise transport, not the 30-min governor

    def test_parse_entity_400_retries_plain_and_delivers(self):
        from unittest import mock
        import urllib.error
        import io as _io

        calls = {"n": 0}

        class _Resp:
            status = 200

            def read(self):
                return b'{"ok": true}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=0):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", {},
                    _io.BytesIO(b'{"ok":false,"error_code":400,'
                                b'"description":"parse entities"}'))
            return _Resp()

        with mock.patch.dict(os.environ, {
                "TELEGRAM_BOT_TOKEN": self.VALID_TOKEN,
                "TELEGRAM_CHAT_ID": self.VALID_CHAT,
                "NOTIFICATION_GOV_DISABLED": "1",
        }), mock.patch.object(n.urllib.request, "urlopen", fake_urlopen):
            result = n.send_telegram("Plain report line | with _ stray underscore")

        self.assertTrue(result.get("sent"))
        self.assertEqual(result.get("fallback"), "plain_text")
        self.assertEqual(calls["n"], 2)

    def test_transport_error_reports_status_and_body(self):
        from unittest import mock
        import urllib.error
        import io as _io

        def fake_urlopen(req, timeout=0):
            raise urllib.error.HTTPError(
                req.full_url, 401, "Unauthorized", {},
                _io.BytesIO(b'{"ok":false,"error_code":401,'
                            b'"description":"Unauthorized"}'))

        with mock.patch.dict(os.environ, {
                "TELEGRAM_BOT_TOKEN": self.VALID_TOKEN,
                "TELEGRAM_CHAT_ID": self.VALID_CHAT,
                "NOTIFICATION_GOV_DISABLED": "1",
        }), mock.patch.object(n.urllib.request, "urlopen", fake_urlopen):
            result = n.send_telegram("hello")

        self.assertFalse(result.get("sent"))
        self.assertEqual(result.get("http_status"), 401)
        self.assertIn("Unauthorized", result.get("body", ""))


if __name__ == "__main__":
    unittest.main()
