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

    def test_repeated_pipeline_errors_ignore_changing_run_id(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            state = Path(tmp) / "events.json"
            first = n.is_duplicate_event(
                lane="Instagram", event="Pipeline Error",
                summary="Run 50769941749 fail hua — Watchdog auto-heal check kar raha hai.",
                status="ERROR", state_path=state, now_ts=1000,
            )
            n.record_event_sent(
                first[1], lane="Instagram", event="Pipeline Error",
                status="ERROR", state_path=state, now_ts=1000,
            )
            repeated = n.is_duplicate_event(
                lane="Instagram", event="Pipeline Error",
                summary="Run 50788305721 fail hua — Watchdog auto-heal check kar raha hai.",
                status="ERROR", state_path=state, now_ts=1001,
            )
            self.assertFalse(first[0])
            self.assertTrue(repeated[0])
            self.assertEqual(first[1], repeated[1])

    def test_distinct_pipeline_failure_details_still_alert(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            state = Path(tmp) / "events.json"
            first = n.is_duplicate_event(
                lane="Instagram", event="Pipeline Error",
                summary="Run 1001 failed: render timeout", status="ERROR",
                state_path=state, now_ts=1000,
            )
            n.record_event_sent(first[1], lane="Instagram", event="Pipeline Error",
                                status="ERROR", state_path=state, now_ts=1000)
            other = n.is_duplicate_event(
                lane="Instagram", event="Pipeline Error",
                summary="Run 1002 failed: publish authorization missing", status="ERROR",
                state_path=state, now_ts=1001,
            )
            self.assertFalse(other[0])

    def test_repeated_auto_audit_attention_counters_share_cooldown_key(self):
        first = n._dedup_summary(
            "Auto-Audit Attention Required", "96% Sync 75/75 Tests 336 CI 11/11", "ERROR")
        retry = n._dedup_summary(
            "Auto-Audit Attention Required", "97% Sync 76/76 Tests 340 CI 12/12", "ERROR")
        self.assertEqual(first, retry)

    def test_repeated_auto_update_errors_ignore_new_run_id(self):
        first = n._dedup_summary("Auto-Update Error", "Run 123 failed", "ERROR")
        retry = n._dedup_summary("Auto-Update Error", "Run 456 failed", "ERROR")
        self.assertEqual(first, retry)

    def test_routine_success_is_suppressed_for_both_channels(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        with (
            TemporaryDirectory() as tmp,
            patch.object(n, "send_telegram") as telegram,
            patch.object(n, "send_gmail") as gmail,
        ):
            result = n.notify_event(
                lane="CH3", event="Upload Complete", summary="Published successfully",
                status="OK", dedup_state_path=Path(tmp) / "events.json",
            )
        self.assertTrue(result["suppressed"])
        telegram.assert_not_called()
        gmail.assert_not_called()

    def test_notifications_disabled_suppresses_even_critical_test_alerts(self):
        from unittest.mock import patch
        with (
            patch.dict(os.environ, {"NOTIFICATIONS_DISABLED": "1"}),
            patch.object(n, "send_telegram") as telegram,
            patch.object(n, "send_gmail") as gmail,
        ):
            result = n.notify_event(
                lane="CI", event="Pipeline Error", summary="test failure", status="ERROR")
        self.assertEqual(result["reason"], "notifications_disabled_by_environment")
        telegram.assert_not_called()
        gmail.assert_not_called()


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
