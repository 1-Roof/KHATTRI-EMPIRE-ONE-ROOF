"""OWNER RULE 2026-12-19: notification governor — 30-min gap for routine pings,
instant delivery for important/majedar events (errors, approvals, publish, money)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.notification_governor import gate, is_important  # noqa: E402


def test_routine_ping_first_sends_then_buffers(tmp_path, monkeypatch):
    import scripts.notification_governor as ng

    monkeypatch.setattr(ng, "STATE_PATH", tmp_path / "gov.json")
    monkeypatch.setattr(ng, "MIN_GAP_SECONDS", 1800)

    r1 = ng.gate("telegram", "✅ SYNC OK", "OK", now_ts=100800.0)   # slot start
    r2 = ng.gate("telegram", "✅ RENDER OK", "OK", now_ts=100860.0)
    r3 = ng.gate("telegram", "✅ WATCHDOG OK", "OK", now_ts=101100.0)
    assert r1["action"] == "send"
    assert r2["action"] == "buffer"
    assert r3["action"] == "buffer"


def test_error_bypasses_gap_with_digest(tmp_path, monkeypatch):
    import scripts.notification_governor as ng

    monkeypatch.setattr(ng, "STATE_PATH", tmp_path / "gov.json")
    monkeypatch.setattr(ng, "MIN_GAP_SECONDS", 1800)

    ng.gate("telegram", "✅ SYNC OK", "OK", now_ts=100800.0)   # slot start
    ng.gate("telegram", "✅ RENDER OK", "OK", now_ts=100860.0)
    r = ng.gate("telegram", "🚨 CH2 ERROR: render failed", "ERROR", now_ts=100920.0)
    assert r["action"] == "send"
    assert r["important"] is True
    assert "Digest" in r["digest_prefix"]
    assert "✅ RENDER OK" in r["digest_prefix"]


def test_gmail_channel_has_own_clock(tmp_path, monkeypatch):
    import scripts.notification_governor as ng

    monkeypatch.setattr(ng, "STATE_PATH", tmp_path / "gov.json")
    monkeypatch.setattr(ng, "MIN_GAP_SECONDS", 1800)

    assert ng.gate("telegram", "✅ A", "OK", now_ts=100800.0)["action"] == "send"   # slot start
    # gmail first send is independent of telegram clock (fresh slot = OK)
    assert ng.gate("gmail", "✅ B", "OK", now_ts=100830.0)["action"] == "send"
    # second gmail inside gap buffers
    assert ng.gate("gmail", "✅ C", "OK", now_ts=100860.0)["action"] == "buffer"


def test_is_important_classification():
    assert is_important("🚨 ERROR boom", "ERROR")
    assert is_important("revenue milestone crossed", "OK")
    assert is_important("STRIKE received on video", "OK")
    # routine words must NOT bypass the gap (spam fix 2026-12-19)
    assert not is_important("publish gate OK • auto-approved", "OK")
    assert not is_important("✅ sync ok • owner dashboard updated", "OK")
    assert not is_important("✅ upload complete", "OK")
    # Routine warning banners are paced; actual errors/blocks remain immediate.
    assert not is_important("⚠️ render warning", "WARN")
    assert is_important("🚨 render failed", "ERROR")


def test_fresh_state_slot_window(tmp_path, monkeypatch):
    import scripts.notification_governor as ng

    monkeypatch.setattr(ng, "STATE_PATH", tmp_path / "gov.json")
    monkeypatch.setattr(ng, "MIN_GAP_SECONDS", 1800)

    # fresh state, routine ping OUTSIDE slot window (minute 9 of the slot)
    outside = 100800.0 + 9 * 60  # 100800 % 1800 == 0 -> slot start
    assert ng.gate("telegram", "✅ WATCHDOG OK", "OK", now_ts=outside)["action"] == "buffer"
    # inside slot window (minute 2 of slot) -> send
    inside = 100800.0 + 2 * 60
    assert ng.gate("telegram", "✅ AUTO OPS OK", "OK", now_ts=inside)["action"] == "send"
