#!/usr/bin/env python3
"""Fetch release media from the private Drive folder into the CI workspace.

Since Run 51 the public repo is a minimal skeleton: release renders live only
in private Drive storage (owner GO: storage/skeleton, publish stays OFF).
Consumers that need the real bytes (tests, A/V gates, cloud-sync verify) run
this script first. Fail-closed: missing credentials, a missing or ambiguous
Drive file, or an md5 mismatch all exit non-zero and write nothing final.
Every failure also emits a GitHub `::error::` annotation with the stage and
reason (never any credential value), so CI logs show exactly what failed.

Credentials (env only, never printed), tried in order:
  GOOGLE_DRIVE_SA_JSON      service-account JSON or authorized_user JSON
  DRIVE_OAUTH_TOKEN         authorized_user JSON, or a raw OAuth access token
  GOOGLE_DRIVE_FOLDER_ID    preferred private folder holding the release files

Token minting mirrors scripts/one_roof_cloud_sync.py (proven in CI):
authorized_user -> refresh-token grant; service_account -> RS256 JWT bearer.
Lookup: folder-scoped first; if that finds nothing, a global exact-name
search must still return exactly one file — ambiguity always fails closed.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive.file"


def _announce(level: str, title: str, message: str) -> None:
    safe = str(message).replace("%", "%25").replace("\r", " ").replace("\n", " ")
    print(f"::{level} title=DriveFetch::{title}: {safe}")


def _post(url: str, data: bytes, timeout: int = 120) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except OSError:
        return 0, b""


def _get(url: str, token: str, timeout: int = 600) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except OSError:
        return 0, b""


def _token_from_json(doc: dict) -> str | None:
    if doc.get("type") == "authorized_user":
        form = {"grant_type": "refresh_token", "refresh_token": doc.get("refresh_token", ""),
                "client_id": doc.get("client_id", ""), "client_secret": doc.get("client_secret", "")}
    else:
        try:
            import time
            now = int(time.time())
            header = base64.urlsafe_b64encode(
                json.dumps({"alg": "RS256", "typ": "JWT"}).encode()).rstrip(b"=")
            claim = base64.urlsafe_b64encode(json.dumps({
                "iss": doc["client_email"], "scope": SCOPE, "aud": TOKEN_URL,
                "iat": now, "exp": now + 3600}).encode()).rstrip(b"=")
            signing_input = header + b"." + claim
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import padding
            key = serialization.load_pem_private_key(doc["private_key"].encode(), password=None)
            signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
            assertion = (signing_input + b"." +
                         base64.urlsafe_b64encode(signature).rstrip(b"=")).decode()
        except (KeyError, ValueError, ImportError):
            return None
        form = {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion}
    status, body = _post(TOKEN_URL, urllib.parse.urlencode(form).encode())
    if status != 200:
        return None
    try:
        token = json.loads(body).get("access_token")
    except ValueError:
        return None
    return token if isinstance(token, str) and token else None


def _access_token() -> tuple[str | None, str]:
    """Return (token, credential source name). Never returns secret material."""
    for env_name in ("GOOGLE_DRIVE_SA_JSON", "DRIVE_OAUTH_TOKEN"):
        secret = os.environ.get(env_name, "").strip()
        if not secret:
            continue
        if secret.startswith("{"):
            try:
                doc = json.loads(secret)
            except ValueError:
                continue
            if isinstance(doc, dict):
                token = _token_from_json(doc)
                if token:
                    return token, env_name
        else:
            # Raw OAuth access token (the DRIVE_OAUTH_TOKEN shape ch2 ingest uses).
            return secret, env_name
    return None, "none"


def _query(token: str, q: str) -> tuple[int, list]:
    query = urllib.parse.urlencode({
        "q": q, "fields": "files(id,name,md5Checksum,size,parents)", "pageSize": 20})
    status, body = _get(f"{DRIVE_FILES}?{query}", token)
    if status != 200:
        return status, []
    try:
        files = json.loads(body).get("files") or []
    except ValueError:
        return status, []
    return status, [f for f in files if isinstance(f, dict)]


def _find_one(token: str, folder_id: str, name: str) -> tuple[dict | None, str]:
    candidates: list = []
    stage = "none"
    if folder_id:
        status, files = _query(token, f"'{folder_id}' in parents and name = '{name}' and trashed = false")
        stage = f"folder query status={status}"
        candidates = [f for f in files if f.get("name") == name]
    if len(candidates) != 1:
        status, files = _query(token, f"name = '{name}' and trashed = false")
        stage += f"; global query status={status}"
        global_hits = [f for f in files if f.get("name") == name]
        if len(global_hits) == 1 and len(candidates) != 1:
            candidates = global_hits
            stage += "; resolved via global exact-name search"
    if len(candidates) == 1:
        return candidates[0], stage
    return None, f"{stage}; matches={len(candidates)}"


def fetch_one(token: str, folder_id: str, name: str, out: Path) -> dict:
    meta, stage = _find_one(token, folder_id, name)
    if meta is None:
        return {"file": name, "ok": False, "reason": f"not found exactly once ({stage})"}
    status, body = _get(f"{DRIVE_FILES}/{meta['id']}?alt=media", token)
    if status != 200 or not body:
        return {"file": name, "ok": False, "reason": f"download failed status={status} ({stage})"}
    digest = hashlib.md5(body).hexdigest()
    if digest != meta.get("md5Checksum"):
        return {"file": name, "ok": False, "reason": "md5 mismatch after download"}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    tmp.write_bytes(body)
    tmp.replace(out)
    return {"file": name, "ok": True, "path": str(out), "size": len(body), "md5": digest}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", action="append", required=True,
                        metavar="NAME=OUTPATH", help="Drive file name and local output path")
    parser.add_argument("--folder-id", default=os.environ.get("GOOGLE_DRIVE_FOLDER_ID", ""))
    args = parser.parse_args(argv)

    token, source = _access_token()
    if token is None:
        _announce("error", "no credential", "GOOGLE_DRIVE_SA_JSON and DRIVE_OAUTH_TOKEN both absent or unusable")
        print(json.dumps({"ok": False, "reason": "no usable Drive credential in env"}))
        return 1
    folder_note = f"folder_id_set={bool(args.folder_id)} credential={source}"

    failed = 0
    for spec in args.file:
        name, sep, outpath = spec.partition("=")
        if not sep or not name or not outpath:
            print(json.dumps({"file": spec, "ok": False, "reason": "bad --file spec"}))
            failed += 1
            continue
        result = fetch_one(token, args.folder_id, name, Path(outpath))
        print(json.dumps(result))
        if result["ok"]:
            _announce("notice", "fetched", f"{name} size={result['size']} md5={result['md5']} ({folder_note})")
        else:
            _announce("error", "fetch failed", f"{name}: {result['reason']} ({folder_note})")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
