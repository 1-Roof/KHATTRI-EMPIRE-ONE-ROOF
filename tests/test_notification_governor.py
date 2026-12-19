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

    r1 = ng.gate("telegram", "✅ SYNC OK", "OK", now_ts=100000.0)
    r2 = ng.gate("telegram", "✅ RENDER OK", "OK", now_ts=100060.0)
    r3 = ng.gate("telegram", "✅ WATCHDOG OK", "OK", now_ts=100300.0)
    assert r1["action"] == "send"
    assert r2["action"] == "buffer"
    assert r3["action"] == "buffer"


def test_error_bypasses_gap_with_digest(tmp_path, monkeypatch):
    import scripts.notification_governor as ng

    monkeypatch.setattr(ng, "STATE_PATH", tmp_path / "gov.json")
    monkeypatch.setattr(ng, "MIN_GAP_SECONDS", 1800)

    ng.gate("telegram", "✅ SYNC OK", "OK", now_ts=100000.0)
    ng.gate("telegram", "✅ RENDER OK", "OK", now_ts=100060.0)
    r = ng.gate("telegram", "🚨 CH2 ERROR: render failed", "ERROR", now_ts=100120.0)
    assert r["action"] == "send"
    assert r["important"] is True
    assert "Digest" in r["digest_prefix"]
    assert "✅ RENDER OK" in r["digest_prefix"]


def test_gmail_channel_has_own_clock(tmp_path, monkeypatch):
    import scripts.notification_governor as ng

    monkeypatch.setattr(ng, "STATE_PATH", tmp_path / "gov.json")
    monkeypatch.setattr(ng, "MIN_GAP_SECONDS", 1800)

    assert ng.gate("telegram", "✅ A", "OK", now_ts=100000.0)["action"] == "send"
    # gmail first send is independent of telegram clock
    assert ng.gate("gmail", "✅ B", "OK", now_ts=100030.0)["action"] == "send"
    # second gmail inside gap buffers
    assert ng.gate("gmail", "✅ C", "OK", now_ts=100060.0)["action"] == "buffer"


def test_is_important_classification():
    assert is_important("🚨 ERROR boom", "ERROR")
    assert is_important("publish approved by owner", "OK")
    assert is_important("revenue milestone crossed", "OK")
    assert not is_important("✅ sync ok", "OK")
