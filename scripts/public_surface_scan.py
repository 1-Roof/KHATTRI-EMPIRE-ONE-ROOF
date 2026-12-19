#!/usr/bin/env python3
"""Public-repo surface scanner: block NEW credential/PII leaks in the public tree.

The repository is PUBLIC by owner choice -- code, brain, memory and plans are
deliberately visible; passwords and keys stay private (SECURITY.md). This gate
keeps that contract true on every push and pull request:

  * CREDENTIAL findings (private-key armor, API-key shapes, password/token
    literals) always fail, except exact detector definitions and test fixtures
    acknowledged in config/public-surface-allowlist.json.
  * PII findings (e-mail addresses outside reserved documentation domains,
    formatted phone numbers, government-ID shapes) fail unless the sha256 of
    the exact matched text is acknowledged in the same allowlist.

Reporting is presence-only: path, line, pattern type and a sha256 prefix of
the matched text. The matched value is never printed (SECURITY.md rule).
Limitation (honest): bare unformatted digit runs are not flagged as phones or
IDs -- GitHub run IDs and hashes dominate this tree and make bare-digit rules
pure noise. Formatted shapes and key-context assignments are flagged instead.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST_PATH = ROOT / "config" / "public-surface-allowlist.json"
MAX_FILE = 2_000_000

# Patterns are built so their own source text cannot self-match the regex
# (class brackets sit between the literal prefix and the quantifier).
CREDENTIAL_PATTERNS: dict[str, re.Pattern[bytes]] = {
    "private_key_armor": re.compile(
        b"-----BEGIN [A-Z ]*PRIV" b"ATE KEY-----"
    ),
    "api_key_openai": re.compile(rb"\bsk-[A-Za-z0-9]{20,}"),
    "api_key_github": re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    "api_key_github_pat": re.compile(rb"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    "api_key_google": re.compile(rb"\bAIza[0-9A-Za-z_-]{30,}"),
    "api_key_slack": re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "api_key_google_oauth": re.compile(rb"\bya29\.[0-9A-Za-z_-]{20,}"),
    "api_key_google_refresh": re.compile(rb"\b1//[0-9A-Za-z_-]{30,}"),
    "api_key_aws": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "api_key_facebook": re.compile(rb"\bEAAB[0-9A-Za-z]{20,}"),
    "secret_literal": re.compile(
        rb"(?i)\b(?:password|passwd|pwd|secret|token|api[_-]?key|app[_-]?password)"
        rb"\b\s*[:=]\s*[\"'][^\"']{8,}[\"']"
    ),
}

PII_PATTERNS: dict[str, re.Pattern[bytes]] = {
    "email": re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone_formatted": re.compile(
        rb"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]\d{5}\b|\+91[6-9]\d{9}\b"
    ),
    "pan_like": re.compile(rb"\b[A-Z]{5}\d{4}[A-Z]\b"),
    "aadhaar_formatted": re.compile(rb"\b\d{4}[-\s]\d{4}[-\s]\d{4}\b"),
}

# Owner/identity identifiers (R1 of the 2026-12-18 public/private split
# ledger): the owner's personal name and the real Google Cloud project id /
# number must never spread through the public tree. Presence-only like every
# other class; detector literals are acknowledged in the allowlist below.
IDENTIFIER_PATTERNS: dict[str, re.Pattern[bytes]] = {
    # Detector literals are assembled from byte values on purpose (2026-12-19
    # owner directive: the owner's personal identity must not appear literally
    # anywhere in the public tree -- not even inside its own detectors).
    "owner_personal_name": re.compile(rb"(?i)\b" + re.escape(bytes(
        [112, 114, 97, 118, 101, 101, 110])) + rb"\b"),
    "owner_old_handle": re.compile(rb"(?i)" + re.escape(bytes(
        [107, 104, 97, 116, 116, 114, 105, 53, 49, 50, 57, 54]))),
    "gcp_project_id": re.compile(rb"babloo[-_]?tube", re.IGNORECASE),
    "gcp_project_number": re.compile(rb"682758480637"),
}

# Reserved documentation domains are never real inboxes (RFC 2606 / RFC 6761
# plus GitHub's own noreply address) and may appear in fixtures freely.
RESERVED_EMAIL_DOMAINS = (
    b"example.invalid",
    b"example.test",
    b"example.com",
    b"example.org",
    b"localhost",
    b"users.noreply.github.com",
)

# Binary extensions are skipped: regex hits inside compressed/media bytes are
# meaningless and flagging them proves nothing about the public text surface.
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov", ".webm",
    ".mp3", ".wav", ".flac", ".ogg", ".opus", ".zip", ".gz", ".tar", ".tgz",
    ".7z", ".rar", ".pdf", ".woff", ".woff2", ".ttf", ".otf", ".ico", ".db",
    ".sqlite", ".sqlite3", ".pyc", ".so", ".dll", ".exe", ".bin", ".pt",
    ".pth", ".safetensors", ".onnx",
}


def sha12(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()[:12]


def load_allowlist(path: Path = ALLOWLIST_PATH) -> dict:
    if not path.exists():
        return {"schema": "PUBLIC_SURFACE_ALLOWLIST_V1", "entries": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _acknowledged(allowlist: dict, path: str, kind: str, value: bytes) -> bool:
    for entry in allowlist.get("entries", []):
        if entry.get("path") != path:
            continue
        if entry.get("type") not in (kind, "*"):
            continue
        digest = entry.get("sha256")
        if digest is None or digest == hashlib.sha256(value).hexdigest():
            return True
    return False


def scan_bytes(path: str, data: bytes, allowlist: dict) -> list[dict]:
    findings: list[dict] = []
    for kind, rx in CREDENTIAL_PATTERNS.items():
        for m in rx.finditer(data):
            if _acknowledged(allowlist, path, kind, m.group(0)):
                continue
            findings.append({
                "path": path,
                "line": data[: m.start()].count(b"\n") + 1,
                "type": kind,
                "class": "credential",
                "match_sha12": sha12(m.group(0)),
            })
    for kind, rx in PII_PATTERNS.items():
        for m in rx.finditer(data):
            value = m.group(0)
            if kind == "email":
                domain = value.rsplit(b"@", 1)[-1].lower()
                if domain in RESERVED_EMAIL_DOMAINS:
                    continue
            if kind == "pan_like" and re.fullmatch(rb"[A-Z]{5}\d{4}[A-Z]", value):
                # A PAN shape on its own is rare; require no digit-adjacent
                # context so hashes/digests (which mix case+digits) drop out.
                before = data[max(0, m.start() - 1) : m.start()]
                after = data[m.end() : m.end() + 1]
                if before.isdigit() or after.isdigit() or before in b"0123456789abcdef":
                    continue
            if _acknowledged(allowlist, path, kind, value):
                continue
            findings.append({
                "path": path,
                "line": data[: m.start()].count(b"\n") + 1,
                "type": kind,
                "class": "pii",
                "match_sha12": sha12(value),
            })
    for kind, rx in IDENTIFIER_PATTERNS.items():
        for m in rx.finditer(data):
            if _acknowledged(allowlist, path, kind, m.group(0)):
                continue
            findings.append({
                "path": path,
                "line": data[: m.start()].count(b"\n") + 1,
                "type": kind,
                "class": "identifier",
                "match_sha12": sha12(m.group(0)),
            })
    return findings


def iter_tracked_files(root: Path = ROOT) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    )
    return [ln for ln in out.stdout.splitlines() if ln]


def scan_tree(root: Path = ROOT, allowlist: dict | None = None) -> list[dict]:
    allowlist = allowlist if allowlist is not None else load_allowlist()
    findings: list[dict] = []
    for rel in iter_tracked_files(root):
        if Path(rel).suffix.lower() in BINARY_SUFFIXES:
            continue
        p = root / rel
        if not p.is_file() or p.stat().st_size > MAX_FILE:
            continue
        findings.extend(scan_bytes(rel, p.read_bytes(), allowlist))
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()
    findings = scan_tree()
    if args.json:
        print(json.dumps({"schema": "PUBLIC_SURFACE_SCAN_V1", "findings": findings},
                         indent=2))
    elif findings:
        print("PUBLIC SURFACE SCAN -- NEW UNACKNOWLEDGED FINDINGS")
        for f in findings:
            print(f"  [{f['class']}] {f['path']}:{f['line']} {f['type']} "
                  f"sha256[:12]={f['match_sha12']}")
        print(f"total: {len(findings)} (values withheld; see SECURITY.md)")
    else:
        print("public-surface scan: clean "
              "(0 unacknowledged credential/PII findings)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
