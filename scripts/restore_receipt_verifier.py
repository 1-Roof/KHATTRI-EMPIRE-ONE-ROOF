#!/usr/bin/env python3
"""Independent verifier for the scoped restore receipt.

``owner_doctor.validate_restore_receipt`` is the single source of structural
truth for ``state/restore-receipt.json``. This verifier adds the two proofs a
receipt alone cannot carry:

  * freshness     -- the restore was performed recently (<= 90 days ago), and
  * completeness  -- every expected archive entry was opened, not just one.

It never contacts a provider and never mutates anything. Its output is data:
the exit code is always 0 and ``restore_ready`` is the verdict. A missing,
malformed, stale or partial receipt yields BLOCKED/false, never an exception
into the caller. Provider authentication stays explicitly False: local JSON
cannot prove origin, and this verifier does not pretend otherwise.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.owner_doctor import validate_restore_receipt  # noqa: E402

FRESH_WITHIN = timedelta(days=90)
SCOPE = "scoped-project-backup-restore-not-full-disaster-recovery"


def _parse(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=timezone.utc)


def _blocked(error: str) -> dict:
    return {
        "state": "BLOCKED",
        "restore_ready": False,
        "structure_valid": False,
        "failures": [error],
        "fresh": False,
        "tested_at": None,
        "full_entry_open": False,
        "expected_entry_count": None,
        "opened_entry_count": None,
        "declared_hashes_match": False,
        "archive_test_passed": None,
        "source_provider": None,
        "scope": None,
        "provider_or_restore_authenticated": False,
        "fields_are_self_asserted": True,
        "full_disaster_recovery_proven": False,
        "truth": "Scoped restore not proven: receipt missing, malformed, stale or partial.",
    }


def verify(path: Path | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    receipt, failures = validate_restore_receipt(path or ROOT / "state/restore-receipt.json")
    tested = _parse(receipt.get("tested_at"))
    fresh = tested is not None and timedelta(seconds=-600) <= (now - tested) <= FRESH_WITHIN
    expected = receipt.get("expected_entry_count")
    opened = receipt.get("opened_entry_count")
    full_open = (type(expected) is int and type(opened) is int
                 and expected > 0 and opened == expected)
    ready = bool(receipt.get("structure_valid") and not failures and fresh and full_open
                 and receipt.get("declared_hashes_match") is True
                 and receipt.get("receipt_claims_restore_opened") is True
                 and receipt.get("receipt_claims_archive_test_passed") is True)
    result = _blocked("restore not verified")
    result.update({
        "structure_valid": receipt.get("structure_valid") is True,
        "failures": failures,
        "fresh": fresh,
        "tested_at": receipt.get("tested_at"),
        "full_entry_open": full_open,
        "expected_entry_count": expected if type(expected) is int else None,
        "opened_entry_count": opened if type(opened) is int else None,
        "declared_hashes_match": receipt.get("declared_hashes_match") is True,
        "archive_test_passed": (True if receipt.get("receipt_claims_archive_test_passed") is True
                                and receipt.get("structure_valid") else None),
        "source_provider": receipt.get("source_provider"),
        "scope": receipt.get("scope") if receipt.get("scope") == SCOPE else None,
    })
    if ready:
        result.update({
            "state": "PASS",
            "restore_ready": True,
            "failures": [],
            "truth": (
                "Scoped restore verified: fresh receipt, hashes consistent, every "
                "expected entry opened. Receipt fields remain self-asserted "
                "(no provider signature); full disaster recovery is not proven."),
        })
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.receipt)
    except Exception as exc:  # noqa: BLE001 - fail closed as data, never crash upward
        result = _blocked(f"verifier error: {type(exc).__name__}")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
