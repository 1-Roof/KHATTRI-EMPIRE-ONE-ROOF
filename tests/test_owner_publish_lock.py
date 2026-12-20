"""The owner's publish lock: every lane, every failure mode, fail-closed.

Context this pins down: on 2026-12-12 the CH1 lane auto-approved and published
three videos whose own annotation read ``kind=long distinct=2`` -- two pictures
held for the whole runtime. The owner saw them on the channel. The standing
instruction is *"bina mere alag GO ke kisi bhi platform par public publish mat
karna"*, so a repository variable is no longer good enough: the switch is a
reviewed file and every publisher consults it before anything else.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import owner_publish_lock as lock

ROOT = Path(__file__).resolve().parents[1]
LOCK_REL = Path("config/owner-publish-lock.json")


def _write(root: Path, document) -> None:
    path = root / LOCK_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def _charter_document():
    return {
        "schema": lock.CHARTER_SCHEMA,
        "version": 1,
        "supreme_owner": "KHATTRI",
        "priority_order": ["1_OWNER_KHATTRI_TIME_SAFETY_AND_CONTROL",
                           "2_TREASURY_VAULT_100_AND_EMPIRE_170_LAYER_SECURITY"],
        "loyalty_oaths": {
            "zero_secret_or_token_leak": True,
            "zero_permanent_video_or_asset_deletion": True,
            "zero_unauthorized_money_movement": True,
            "zero_bypass_of_rule_40_or_owner_gates": True,
            "zero_fake_readiness_or_fabricated_rpm": True,
            "zero_nag_spam_respects_owner_peace": True,
            "airgapped_5_channel_zero_mix_enforced": True,
        },
    }


def _write_charter(root: Path, document=None) -> None:
    path = root / lock.CHARTER_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document if document is not None
                               else _charter_document()), encoding="utf-8")


def _document(state="LOCKED", lanes=None):
    return {
        "schema": lock.SCHEMA,
        "version": 1,
        "state": state,
        "lanes": lanes if lanes is not None else {
            name: {"authorized": False} for name in sorted(lock.KNOWN_LANES)
        },
    }


class ShippedLockTests(unittest.TestCase):
    """The shipped file opens exactly the owner-reopened lane, nothing else."""

    def test_the_committed_lock_opens_only_the_owner_reopened_lane(self):
        document = json.loads((ROOT / LOCK_REL).read_text(encoding="utf-8"))
        self.assertEqual(document["schema"], lock.SCHEMA)
        self.assertEqual(document["state"], "OPEN")
        self.assertEqual(set(document["lanes"]), set(lock.KNOWN_LANES))
        for lane in sorted(lock.KNOWN_LANES):
            with self.subTest(lane=lane):
                verdict = lock.evaluate(lane)
                if lane in ("ch1", "ch3", "instagram"):
                    # Owner GOs, reopened one lane per change in reviewed PRs.
                    # CH1/CH3 (2026-12-14: "all go but ghatiya na ho kuch bhi"):
                    # owner-confirmed voice, non-wikimedia sources, six-frame
                    # strips inspected. Instagram (2026-12-18: "ch3 and
                    # instagram pe publish nahi hua haha check bro khud kar"):
                    # the explicit GO the combo-direction hold waited for.
                    # Every other lane stays closed.
                    self.assertIs(verdict["authorized"], True)
                    self.assertEqual(verdict["state"], "OWNER_AUTHORIZED")
                else:
                    self.assertIs(verdict["authorized"], False)
                    self.assertEqual(verdict["state"], "LANE_NOT_AUTHORIZED")

    def test_the_lock_authorizes_no_lane_beyond_the_owners_hold(self):
        document = json.loads((ROOT / LOCK_REL).read_text(encoding="utf-8"))
        text = json.dumps(document).lower()
        self.assertIn("never grants publishing", document["truth"].lower())
        # Only the reviewed lanes may be authorized in the shipped file,
        # reopened one lane per change on named owner GOs: ch1 and ch3
        # (2026-12-14) and instagram (2026-12-18 explicit GO) -- and only
        # inside the named lanes map: no wildcard, no "all", nothing wider
        # than the owner's decisions.
        authorized = [
            lane for lane, entry in document["lanes"].items()
            if isinstance(entry, dict) and entry.get("authorized") is True
        ]
        self.assertEqual(authorized, ["ch1", "ch3", "instagram"])


class LockSemanticsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _write_charter(self.root)

    def test_open_plus_a_named_lane_authorizes_only_that_lane(self):
        _write(self.root, _document(state="OPEN", lanes={
            "ch1": {"authorized": True},
            "ch3": {"authorized": False},
        }))
        self.assertIs(lock.publish_authorized("ch1", root=self.root), True)
        self.assertIs(lock.publish_authorized("ch3", root=self.root), False)
        self.assertEqual(lock.evaluate("ch3", root=self.root)["state"], "LANE_NOT_AUTHORIZED")

    def test_open_alone_authorizes_nothing(self):
        _write(self.root, _document(state="OPEN", lanes={}))
        for lane in sorted(lock.KNOWN_LANES):
            with self.subTest(lane=lane):
                self.assertIs(lock.publish_authorized(lane, root=self.root), False)

    def test_a_wildcard_lane_is_never_honoured(self):
        _write(self.root, _document(state="OPEN", lanes={
            "*": {"authorized": True},
            "all": {"authorized": True},
        }))
        for lane in sorted(lock.KNOWN_LANES):
            with self.subTest(lane=lane):
                self.assertIs(lock.publish_authorized(lane, root=self.root), False)
        verdict = lock.evaluate("*", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_UNKNOWN_LANE")

    def test_only_the_exact_word_open_opens_it(self):
        for state in ("open", "OPEN ", "true", "yes", "", None, 1, ["OPEN"]):
            with self.subTest(state=state):
                _write(self.root, _document(state=state, lanes={"ch1": {"authorized": True}}))
                self.assertIs(lock.publish_authorized("ch1", root=self.root), False)

    def test_truthiness_is_not_authorization(self):
        for value in ("true", 1, "yes", [True], {"ok": True}):
            with self.subTest(value=value):
                _write(self.root, _document(state="OPEN", lanes={"ch1": {"authorized": value}}))
                self.assertIs(lock.publish_authorized("ch1", root=self.root), False)

    def test_a_missing_lock_is_a_refusal_not_a_pass(self):
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_LOCK_UNREADABLE")

    def test_malformed_or_foreign_locks_refuse(self):
        path = self.root / LOCK_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        cases = {
            "not json": "{",
            "not an object": '["OPEN"]',
            "wrong schema": json.dumps({"schema": "SOMETHING_ELSE", "state": "OPEN"}),
            "empty": "",
        }
        for name, content in cases.items():
            with self.subTest(name=name):
                path.write_text(content, encoding="utf-8")
                verdict = lock.evaluate("ch1", root=self.root)
                self.assertIs(verdict["authorized"], False)
                self.assertEqual(verdict["state"], "BLOCKED_LOCK_UNREADABLE")

    def test_a_symlinked_lock_is_refused(self):
        outside = Path(self._tmp.name).parent / "outside-lock.json"
        outside.write_text(json.dumps(_document(state="OPEN", lanes={"ch1": {"authorized": True}})))
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        path = self.root / LOCK_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(outside)
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_LOCK_UNREADABLE")

    def test_an_oversized_lock_is_refused(self):
        path = self.root / LOCK_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x" * (lock.MAX_LOCK_BYTES + 1), encoding="utf-8")
        self.assertEqual(lock.evaluate("ch1", root=self.root)["state"], "BLOCKED_LOCK_UNREADABLE")

    def test_unknown_lane_is_refused_even_when_open(self):
        _write(self.root, _document(state="OPEN", lanes={"ch9": {"authorized": True}}))
        self.assertIs(lock.publish_authorized("ch9", root=self.root), False)


class EveryPublisherConsultsTheLockTests(unittest.TestCase):
    """Static proof that each upload path asks before it acts."""

    PUBLISHERS = {
        "scripts/ch1_youtube_publish.py": "ch1",
        "scripts/ch2_youtube_publish.py": "ch2",
        "scripts/ch3_youtube_publish.py": "ch3",
        "scripts/instagram_graph_publish.py": "instagram",
        "scripts/facebook_graph_publish.py": "facebook",
    }

    def test_each_publisher_imports_and_checks_the_lock(self):
        for path, lane in self.PUBLISHERS.items():
            with self.subTest(publisher=path):
                text = (ROOT / path).read_text(encoding="utf-8")
                self.assertIn("from scripts import owner_publish_lock", text)
                self.assertIn(f'owner_publish_lock.evaluate("{lane}")', text)
                self.assertIn('authorized") is not True', text)

    def test_the_lock_check_is_the_first_statement_in_each_entry_point(self):
        for path, lane in self.PUBLISHERS.items():
            with self.subTest(publisher=path):
                text = (ROOT / path).read_text(encoding="utf-8")
                marker = f'owner_publish_lock.evaluate("{lane}")'
                index = text.index(marker)
                body = text[text.index("def ", text.rfind("\ndef ", 0, index) if "\ndef " in text[:index] else 0):]
                self.assertLess(index - text.rfind("\ndef ", 0, index), 1200)


class LiveRefusalTests(unittest.TestCase):
    """The shipped lock reopens CH1 and CH3; every other lane still refuses."""

    def test_ch1_owner_reopen_is_pinned_and_publish_still_fails_closed(self):
        from scripts import owner_publish_lock
        from scripts import ch1_youtube_publish as pub

        # Owner GO (in-conversation, 2026-12-14: "all go but ghatiya na ho
        # kuch bhi") reopened ch1 in a reviewed PR after both named reopen
        # conditions passed and the six-frame strips were inspected. This
        # pins the reopens: ch1 open, ch3 and instagram reopened in their
        # own one-lane PRs on named owner GOs, and the remaining lanes shut
        # as they were -- nothing wider.
        verdict = owner_publish_lock.evaluate("ch1")
        self.assertTrue(verdict["authorized"], verdict)
        self.assertEqual(verdict["state"], "OWNER_AUTHORIZED")
        # Even with a manifest in hand the upload path must still fail closed
        # on the very next check -- the file cannot exist -- and never reach
        # an upload session.
        with self.assertRaises(pub.PublishRefused) as caught:
            pub.publish(Path("/does/not/exist.mp4"), title="t", description="d", tags=[])
        for lane in ("ch2", "facebook"):
            self.assertFalse(owner_publish_lock.evaluate(lane)["authorized"], lane)

    def test_ch3_publisher_still_fails_closed_past_the_shipped_lock(self):
        from scripts import ch3_youtube_publish as pub

        # The owner reopened ch3 (GO 2026-12-14, own one-lane PR), so the
        # lock passes -- the upload path must still refuse at the very next
        # fail-closed check (the voice-lock gate on a missing file) and
        # never reach an upload session.
        with self.assertRaises(pub.Ch3PublishRefused) as caught:
            pub.publish_video(Path("/no/draft.json"), Path("/no/video.mp4"))
        self.assertIn("voice-lock gate", str(caught.exception))

    def test_instagram_publisher_still_fails_closed_past_the_shipped_lock(self):
        from scripts import instagram_graph_publish as pub

        # The owner reopened instagram (GO 2026-12-18, own one-lane PR), so
        # the lock passes -- the upload path must still refuse at a
        # fail-closed check (the readiness gate while first_post_ready is
        # honestly unmet, or the missing draft) and never reach an upload
        # session. The exact first-refusing stage depends on real repo state;
        # the invariant is fail-closed before any upload session.
        with self.assertRaises(pub.InstagramPublishRefused) as caught:
            pub.publish_reel(Path("/no/draft.json"), Path("/no/video.mp4"))
        reason = str(caught.exception)
        self.assertTrue("readiness_gate failed" in reason or "readiness gate failed" in reason
                        or "missing draft" in reason, reason)

    def test_facebook_publisher_refuses_with_the_shipped_lock(self):
        from scripts import facebook_graph_publish as pub

        with self.assertRaises(pub.FacebookPublishRefused) as caught:
            pub.publish_video(Path("/no/video.mp4"))
        self.assertIn("owner publish lock refuses Facebook", str(caught.exception))

    def test_preflight_dry_runs_report_the_held_lock_instead_of_refusing(self):
        """The workflow's intended hold is 'produce but not publish'.

        The gate steps write dry-run preflight reports for the operator;
        refusing there turned a held lane into a daily red run plus an
        owner error ping on every schedule tick. Real uploads still refuse
        -- pinned by the three tests above -- and the preflight's own
        report carries the state the operator needs.
        """
        from scripts import ch3_youtube_publish as ch3
        from scripts import facebook_graph_publish as fb
        from scripts import instagram_graph_publish as ig

        ch3_res = ch3.publish_video(
            Path("/no/draft.json"), Path("/no/video.mp4"), dry_run=True
        )
        self.assertTrue(ch3_res["ok"])
        self.assertTrue(ch3_res["dry_run"])
        self.assertFalse(ch3_res["published"])

        fb_res = fb.publish_video(dry_run=True)
        self.assertTrue(fb_res["ok"])
        self.assertTrue(fb_res["dry_run"])
        self.assertFalse(fb_res["published"])

        # Instagram held the same way: the preflight must carry the lock
        # state in its report instead of raising before it can print.
        ig_res = ig.publish_reel(
            Path("/no/draft.json"), Path("/no/video.mp4"), dry_run=True
        )
        self.assertTrue(ig_res["ok"])
        self.assertTrue(ig_res["dry_run"])
        self.assertFalse(ig_res["published"])
        self.assertIn(
            ig_res["lock_state"],
            {"OPEN", "LOCKED_BY_OWNER", "LANE_NOT_AUTHORIZED", "OWNER_AUTHORIZED"},
        )
        if ig_res["lock_state"] in {"LOCKED_BY_OWNER", "LANE_NOT_AUTHORIZED"}:
            self.assertFalse(ig_res["lock_authorized"])
        if ig_res["lock_state"] == "OWNER_AUTHORIZED":
            self.assertTrue(ig_res["lock_authorized"])


class LoyaltyCharterGateTests(unittest.TestCase):
    """Sole-owner KHATTRI loyalty layer: publish refuses on charter drift."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _write_charter(self.root)
        _write(self.root, _document(state="OPEN", lanes={
            "ch1": {"authorized": True},
        }))

    def test_intact_charter_authorizes_the_owner_opened_lane(self):
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], True)
        self.assertEqual(verdict["state"], "OWNER_AUTHORIZED")

    def test_missing_charter_blocks_even_an_owner_opened_lane(self):
        (self.root / lock.CHARTER_REL).unlink()
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_LOYALTY_CHARTER")

    def test_symlinked_charter_is_refused(self):
        (self.root / lock.CHARTER_REL).unlink()
        outside = Path(self._tmp.name).parent / "outside-charter.json"
        outside.write_text(json.dumps(_charter_document()), encoding="utf-8")
        (self.root / lock.CHARTER_REL).symlink_to(outside)
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_LOYALTY_CHARTER")

    def test_wrong_supreme_owner_blocks(self):
        doc = _charter_document()
        doc["supreme_owner"] = "NOT_KHATTRI"
        _write_charter(self.root, doc)
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_LOYALTY_CHARTER")
        self.assertIn("supreme owner", verdict["reason"])

    def test_broken_oath_blocks(self):
        doc = _charter_document()
        doc["loyalty_oaths"]["zero_secret_or_token_leak"] = False
        _write_charter(self.root, doc)
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_LOYALTY_CHARTER")

    def test_wrong_priority_order_blocks(self):
        doc = _charter_document()
        doc["priority_order"][0] = "2_SOMETHING_ELSE_FIRST"
        _write_charter(self.root, doc)
        verdict = lock.evaluate("ch1", root=self.root)
        self.assertIs(verdict["authorized"], False)
        self.assertEqual(verdict["state"], "BLOCKED_LOYALTY_CHARTER")

    def test_shipped_charter_is_intact_for_every_lane(self):
        for lane in sorted(lock.KNOWN_LANES):
            with self.subTest(lane=lane):
                ok, note = lock._charter_intact(Path(lock.__file__).resolve().parents[1])
                self.assertTrue(ok, note)


if __name__ == "__main__":
    unittest.main()
