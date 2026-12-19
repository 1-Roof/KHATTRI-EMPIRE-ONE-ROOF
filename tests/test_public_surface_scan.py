"""Tests for the public-repo surface scanner (presence-only leak gate)."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import public_surface_scan as pss  # noqa: E402

# Synthetic needles, built in parts so this source file's raw text only trips
# the scanner via the acknowledged tests/test_public_surface_scan.py entry.
NEEDLE_SK = "sk-" + "a" * 24
NEEDLE_GHP = "ghp_" + "b" * 36
NEEDLE_PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"


def _ack(path: str, kind: str, value: bytes) -> dict:
    return {"entries": [{"path": path, "type": kind,
                         "sha256": hashlib.sha256(value).hexdigest()}]}


def test_detects_private_key_armor():
    f = pss.scan_bytes("x.txt", NEEDLE_PEM.encode(), {"entries": []})
    assert [x["type"] for x in f] == ["private_key_armor"]
    assert f[0]["class"] == "credential"


def test_detects_api_key_shapes():
    data = f"key={NEEDLE_SK} other {NEEDLE_GHP}".encode()
    kinds = {x["type"] for x in pss.scan_bytes("k.txt", data, {"entries": []})}
    assert {"api_key_openai", "api_key_github"} <= kinds


def test_presence_only_values_never_printed():
    findings = pss.scan_bytes("x.txt", NEEDLE_SK.encode(), {"entries": []})
    dumped = json.dumps(findings)
    assert NEEDLE_SK not in dumped
    assert findings[0]["match_sha12"] == hashlib.sha256(NEEDLE_SK.encode()).hexdigest()[:12]


def test_reserved_email_domains_pass():
    data = b"contact me at owner@example.test or ci@users.noreply.github.com"
    assert pss.scan_bytes("m.txt", data, {"entries": []}) == []


def test_real_email_flagged_and_allowlist_acknowledges_exact_value():
    data = b"reply to person@real-domain.com please"
    f1 = pss.scan_bytes("m.txt", data, {"entries": []})
    assert [x["type"] for x in f1] == ["email"]
    ack = _ack("m.txt", "email", b"person@real-domain.com")
    assert pss.scan_bytes("m.txt", data, ack) == []


def test_formatted_phone_flagged_bare_run_ids_are_not():
    assert pss.scan_bytes("p.txt", b"call +91 98765 43210 now", {"entries": []})
    assert pss.scan_bytes("p.txt", b"run 9876543210 completed", {"entries": []}) == []


def test_secret_literal_flagged():
    f = pss.scan_bytes("cfg.txt", b'app_password = "hunter2hunter2"', {"entries": []})
    assert [x["type"] for x in f] == ["secret_literal"]


def test_wildcard_entry_covers_own_test_file():
    data = NEEDLE_SK.encode()
    ack = {"entries": [{"path": "tests/test_public_surface_scan.py", "type": "*",
                        "sha256": None}]}
    assert pss.scan_bytes("tests/test_public_surface_scan.py", data, ack) == []


def test_shipped_allowlist_keeps_public_tree_clean():
    """Integration: the committed tree plus the shipped allowlist = zero findings,
    so this gate cannot regress CI while the inventory stays accurate."""
    findings = pss.scan_tree(ROOT)
    assert findings == [], f"unacknowledged public-surface findings: {findings}"


def test_trading_surface_stays_owner_authorized_and_scan_clean():
    # Owner-authorized reality (PR #750 + OWNER_AUTHORIZED_NAME_FENCE_EXCEPTIONS):
    # the read-only trading paper desk IS tracked behind the name-fence exception
    # list below (growing only with owner-authorized paper-track work: the desk,
    # its test modules, the session ledger the keeper persists, and the two
    # topic banks). No other trading-named path may enter the tracked surface,
    # and the tracked trading surface must stay free of secret findings (the
    # scanner walks git ls-files).
    import re

    tracked = set(pss.iter_tracked_files(ROOT))
    fence = re.compile(r"trading|finance|financial|money|bank|jarvis", re.I)
    authorized = {
        "scripts/trading_paper_desk.py",
        "tests/test_trading_paper_desk.py",
        "tests/test_trading_paper_desk_skillbar.py",
        "state/trading-go-ping.json",
        "state/trading-paper-monitor.json",
        "state/trading-paper-ledger.jsonl",
        "config/ch1-topic-bank.json",
        "config/instagram-topic-bank.json",
    }
    hits = {path for path in tracked if fence.search(path)}
    assert hits <= authorized, sorted(hits - authorized)
    findings = [item for item in pss.scan_tree(ROOT)
                if fence.search(str(item.get("path", "")))]
    assert findings == []


NEEDLE_NAME = "Prav" + "een"
NEEDLE_PROJNUM = "6827" + "58480637"
NEEDLE_PROJID = "bab" + "loo" + "-" + "tube"


def test_detects_owner_personal_name():
    f = pss.scan_bytes("o.txt", b"by " + NEEDLE_NAME.encode() + b" K", {"entries": []})
    assert [x["type"] for x in f] == ["owner_personal_name"]
    assert f[0]["class"] == "identifier"


def test_detects_gcp_project_identifiers():
    data = (NEEDLE_PROJNUM + " " + NEEDLE_PROJID).encode()
    kinds = {x["type"] for x in pss.scan_bytes("p.txt", data, {"entries": []})}
    assert {"gcp_project_number", "gcp_project_id"} <= kinds


def test_identifier_values_never_printed():
    f = pss.scan_bytes("x.txt", NEEDLE_NAME.encode(), {"entries": []})
    dumped = json.dumps(f)
    assert NEEDLE_NAME not in dumped
    assert f[0]["match_sha12"] == hashlib.sha256(NEEDLE_NAME.encode()).hexdigest()[:12]
