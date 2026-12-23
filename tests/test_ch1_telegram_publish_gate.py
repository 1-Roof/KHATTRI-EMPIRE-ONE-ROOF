"""Tests for the per-video Telegram approval gate (scripts/ch1_telegram_publish_gate.py)."""
from __future__ import annotations

import json
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import ch1_telegram_publish_gate as gate

VIDEO_A = "a" * 64
VIDEO_B = "b" * 64
OWNER_CHAT_ID = "123456789"
STRANGER_CHAT_ID = "999999999"
TOKEN = "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11"


def _send_message_result(message_id: int = 1) -> dict:
    return {"ok": True, "result": {"message_id": message_id, "chat": {"id": int(OWNER_CHAT_ID)}}}


def _callback_update(update_id: int, data: str, chat_id: str, callback_id: str = "cb1") -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": callback_id,
            "data": data,
            "from": {"id": 1},
            "message": {"chat": {"id": int(chat_id)}},
        },
    }


class Ch1TelegramPublishGateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = mock.patch.object(gate, "STATE_PATH", Path(self.id().replace(":", "_") + ".state.json"))
        self._tmp.start()
        self.addCleanup(self._tmp.stop)
        self.addCleanup(lambda: gate.STATE_PATH.unlink(missing_ok=True))

    def test_request_approval_sends_inline_buttons_and_records_pending(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()) as sent:
            ok = gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A,
                                        title="Ep 1", description_preview="hook line")
        self.assertTrue(ok)
        call = sent.call_args
        self.assertEqual(call.args[1], "sendMessage")
        payload = call.args[2]
        buttons = payload["reply_markup"]["inline_keyboard"][0]
        self.assertEqual(buttons[0]["callback_data"], f"ch1_approve:{VIDEO_A[:32]}")
        self.assertEqual(buttons[1]["callback_data"], f"ch1_reject:{VIDEO_A[:32]}")
        state = json.loads(gate.STATE_PATH.read_text())
        self.assertEqual(state["requests"][VIDEO_A]["status"], "pending")
        self.assertFalse(gate.is_approved(VIDEO_A))

    def test_duplicate_request_for_same_hash_does_not_resend(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()) as sent:
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        self.assertEqual(sent.call_count, 1)

    def test_owner_approve_tap_marks_approved_and_unlocks_is_approved(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")

        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            changed = gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertEqual(changed, 1)
        self.assertTrue(gate.is_approved(VIDEO_A))

    def test_owner_reject_tap_keeps_is_approved_false(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_reject:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertFalse(gate.is_approved(VIDEO_A))

    def test_tap_from_a_different_chat_is_ignored(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", STRANGER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            changed = gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertEqual(changed, 0)
        self.assertFalse(gate.is_approved(VIDEO_A))

    def test_approval_for_one_video_never_approves_a_different_video(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertTrue(gate.is_approved(VIDEO_A))
        self.assertFalse(gate.is_approved(VIDEO_B))

    def test_consumed_approval_cannot_be_reused(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertTrue(gate.is_approved(VIDEO_A))
        gate.mark_consumed(VIDEO_A)
        self.assertFalse(gate.is_approved(VIDEO_A))

    def test_expired_pending_request_cannot_be_approved_late(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        state = json.loads(gate.STATE_PATH.read_text())
        state["requests"][VIDEO_A]["requested_at"] = 0  # far in the past
        gate.STATE_PATH.write_text(json.dumps(state))
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertFalse(gate.is_approved(VIDEO_A))

    def test_malformed_callback_data_is_ignored(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        updates = {"ok": True, "result": [_callback_update(1, "not_a_real_action:" + VIDEO_A[:32], OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            changed = gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertEqual(changed, 0)

    def test_is_approved_rejects_non_hash_input(self):
        self.assertFalse(gate.is_approved("not-a-sha256"))
        self.assertFalse(gate.is_approved(""))

    def test_only_a_tap_approves_whatever_the_old_switch_says(self):
        """RULE 40: the removed auto-approve switch is still "true" as a repo variable."""
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        with mock.patch.dict("os.environ", {"CH1_AUTOPILOT_AUTO_APPROVE": "true"}):
            self.assertFalse(gate.is_approved(VIDEO_A))
            self.assertFalse(gate.is_approved(VIDEO_B))
        self.assertEqual(json.loads(gate.STATE_PATH.read_text())["requests"][VIDEO_A]["status"], "pending")

    def test_a_record_the_old_switch_approved_does_not_count(self):
        gate.STATE_PATH.write_text(json.dumps({"version": 1, "requests": {VIDEO_A: {
            "status": "approved", "auto_approved": True, "consumed": False,
            "decided_at": int(time.time())}}}))
        self.assertFalse(gate.is_approved(VIDEO_A))

    def test_approval_buttons_fit_the_telegram_limit_and_match_their_video(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()) as sent:
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        approve, reject = sent.call_args.args[2]["reply_markup"]["inline_keyboard"][0]
        for button in (approve, reject):
            self.assertLessEqual(len(button["callback_data"].encode()), 64)
        updates = {"ok": True, "result": [_callback_update(1, approve["callback_data"], OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertTrue(gate.is_approved(VIDEO_A))
        self.assertFalse(gate.is_approved(VIDEO_B))

    def test_a_button_that_fits_two_videos_approves_neither(self):
        twin = VIDEO_A[:32] + ("0" * 32 if VIDEO_A[32:] != "0" * 32 else "1" * 32)
        pending = {"status": "pending", "requested_at": int(time.time()), "consumed": False}
        gate.STATE_PATH.write_text(json.dumps({"version": 1, "requests": {VIDEO_A: pending, twin: pending}}))
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            self.assertEqual(gate.poll_approvals(TOKEN, OWNER_CHAT_ID), 0)
        self.assertFalse(gate.is_approved(VIDEO_A))
        self.assertFalse(gate.is_approved(twin))

    def test_notify_sends_a_plain_message_with_no_buttons(self):
        # The notification governor's 30-min buffer (state/notification-governor.json)
        # is time/order dependent and has its own tests — isolate it here so this
        # test always proves the sendMessage shape, never the governor timing.
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()) as sent, \
                mock.patch("scripts.notification_governor.gate",
                           return_value={"action": "send"}):
            gate.notify(TOKEN, OWNER_CHAT_ID, "Published: Ep 1")
        call = sent.call_args
        self.assertEqual(call.args[1], "sendMessage")
        self.assertNotIn("reply_markup", call.args[2])
        self.assertEqual(call.args[2]["text"], "Published: Ep 1")

    def test_network_failure_on_request_returns_false_and_records_nothing(self):
        with mock.patch.object(gate, "_telegram_call", return_value=None):
            ok = gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        self.assertFalse(ok)
        self.assertFalse(gate.STATE_PATH.exists())

    def test_resend_stale_pending_does_nothing_for_fresh_request(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()) as sent:
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
            sent.reset_mock()
            resent = gate.resend_stale_pending(TOKEN, OWNER_CHAT_ID)
        self.assertEqual(resent, 0)
        self.assertEqual(sent.call_count, 0)

    def test_resend_stale_pending_resends_and_resets_clock_for_owner_who_forgot(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result(message_id=1)):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="hook")
        state = json.loads(gate.STATE_PATH.read_text())
        state["requests"][VIDEO_A]["requested_at"] = 0  # owner went quiet long ago
        gate.STATE_PATH.write_text(json.dumps(state))

        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result(message_id=2)) as sent:
            resent = gate.resend_stale_pending(TOKEN, OWNER_CHAT_ID)
        self.assertEqual(resent, 1)
        self.assertEqual(sent.call_count, 1)
        payload = sent.call_args.args[2]
        buttons = payload["reply_markup"]["inline_keyboard"][0]
        self.assertEqual(buttons[0]["callback_data"], f"ch1_approve:{VIDEO_A[:32]}")

        state = json.loads(gate.STATE_PATH.read_text())
        record = state["requests"][VIDEO_A]
        self.assertEqual(record["status"], "pending")  # still just an ask, not an approval
        self.assertGreater(record["requested_at"], 0)
        self.assertEqual(record["message_id"], 2)

    def test_resend_then_late_owner_tap_now_approves_instead_of_expiring(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result(message_id=1)):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        state = json.loads(gate.STATE_PATH.read_text())
        state["requests"][VIDEO_A]["requested_at"] = 0
        gate.STATE_PATH.write_text(json.dumps(state))

        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result(message_id=2)):
            resent = gate.resend_stale_pending(TOKEN, OWNER_CHAT_ID)
        self.assertEqual(resent, 1)

        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertTrue(gate.is_approved(VIDEO_A))

    def test_resend_stale_pending_ignores_approved_and_rejected_records(self):
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        state = json.loads(gate.STATE_PATH.read_text())
        state["requests"][VIDEO_A]["requested_at"] = 0
        gate.STATE_PATH.write_text(json.dumps(state))

        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()) as sent:
            resent = gate.resend_stale_pending(TOKEN, OWNER_CHAT_ID)
        self.assertEqual(resent, 0)
        self.assertEqual(sent.call_count, 0)

    def test_is_published_reads_the_consumed_ledger(self):
        """Runbook section 11.2 cross-run dedup: a consumed record means an
        earlier run already uploaded these exact bytes; is_published() is the
        ledger query the poller checks before re-attempting anything."""
        self.assertFalse(gate.is_published(VIDEO_A))  # no record at all
        self.assertFalse(gate.is_published("not-a-sha256"))
        with mock.patch.object(gate, "_telegram_call", return_value=_send_message_result()):
            gate.request_approval(TOKEN, OWNER_CHAT_ID, video_sha256=VIDEO_A, title="Ep 1", description_preview="x")
        self.assertFalse(gate.is_published(VIDEO_A))  # pending != published
        updates = {"ok": True, "result": [_callback_update(1, f"ch1_approve:{VIDEO_A[:32]}", OWNER_CHAT_ID)]}
        with mock.patch.object(gate, "_telegram_call", return_value=updates):
            gate.poll_approvals(TOKEN, OWNER_CHAT_ID)
        self.assertFalse(gate.is_published(VIDEO_A))  # approved but not uploaded yet
        gate.mark_consumed(VIDEO_A)
        self.assertTrue(gate.is_published(VIDEO_A))   # consumed == already out


if __name__ == "__main__":
    unittest.main()
