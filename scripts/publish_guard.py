#!/usr/bin/env python3
"""Two checks every publisher makes before it sends a video.

``require_youtube_channel`` asks YouTube which channel the token belongs to and
refuses unless it is the expected one. An upload reply names the channel too,
but by then the video is already on it.

``claim`` makes sure one video is sent once. Before anything is sent it creates
a small record on ``main`` under ``state/publish-attempts/<lane>/``. GitHub
creates a file only if it does not exist yet, so of two runs claiming the same
video exactly one wins, on any runner. A record that cannot be saved means no
upload. The record then says how the attempt ended:

  SENDING    claimed; also what a cancelled or killed job leaves behind
  SENT       the platform returned an id
  UNKNOWN    the video was sent but no usable reply came back
  NOT_SENT   nothing was sent, or the platform rejected it

Only NOT_SENT may be tried again. SENDING and UNKNOWN wait for a person to look
at the channel and record what they saw:

  python3 scripts/publish_guard.py resolve <record path> sent --evidence "..."
  python3 scripts/publish_guard.py resolve <record path> not-sent --evidence "..."

In the private workspace the public repository holds no records, so they
live as files in the loaded tree instead: each write is committed and pushed
to the job's private origin, and the workspace post-step carries that commit
to the owner's Drive like every other saved change. A record that cannot be
committed there refuses the claim exactly like a failed GitHub write.
Honest limit: two runners claiming the same video at the same moment each
have their own private origin, so the file alone cannot stop that pair the
way GitHub's create-only file can; sequential runs are fully protected.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCHEMA = "PUBLISH_ATTEMPT_V1"
LEDGER_DIR = "state/publish-attempts"
LEDGER_BRANCH = "main"
LANES = ("ch1", "ch2", "ch3", "instagram", "facebook")
SENDING, SENT, UNKNOWN, NOT_SENT = "SENDING", "SENT", "UNKNOWN", "NOT_SENT"
CHANNELS_ENDPOINT = "https://www.googleapis.com/youtube/v3/channels?part=id&mine=true"
MAX_TRIES = 5
# Longer than any publish job may run, so a live upload is never "resolved".
MIN_AGE_TO_RESOLVE = timedelta(hours=2)


class PublishRefused(Exception):
    """The one refusal type; the publishers use it under their own names."""


class AlreadySent(PublishRefused):
    """A record on file does not allow this video to be sent again."""

    def __init__(self, path: str, state: str) -> None:
        self.path = path
        self.state = state
        if state == SENT:
            message = f"already published; see {path}"
        else:
            message = (
                f"an earlier attempt may have published this video (state {state}); "
                f"check the channel, then resolve {path}"
            )
        super().__init__(message)


class _Retry(Exception):
    """The ledger write did not go through this time."""


def require_youtube_channel(access_token: str, expected_env: str) -> str:
    """Return the expected channel id, or refuse before anything is uploaded."""
    expected = os.environ.get(expected_env, "").strip()
    if not expected:
        raise PublishRefused(f"{expected_env} is not set; cannot confirm the channel before upload")
    req = urllib.request.Request(
        CHANNELS_ENDPOINT, headers={"Authorization": f"Bearer {access_token}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            items = json.loads(resp.read().decode("utf-8")).get("items") or []
        found = [str(item["id"]) for item in items]
    except urllib.error.HTTPError as exc:
        raise PublishRefused(f"channel check before upload failed: HTTP {exc.code}") from None
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError,
            AttributeError) as exc:
        raise PublishRefused(f"channel check before upload failed: {type(exc).__name__}") from None
    if found != [expected]:
        raise PublishRefused(
            f"wrong channel: the token belongs to {found or 'no channel'}, "
            f"expected {expected!r}; nothing was uploaded"
        )
    return expected


def is_rejection(code: int, body: str = "") -> bool:
    """True only when an HTTP error proves the platform did not post the video.

    Pass Meta's full reply as ``body``: it reports its own temporary faults
    (codes 1 and 2) as HTTP 400 too, and those prove nothing.
    """
    if not 400 <= code < 500 or code in (408, 409, 425):
        return False
    if not body:
        return True
    try:
        error = json.loads(body)["error"]
        return not (error.get("is_transient") or error.get("code") in (1, 2))
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _private_mode() -> bool:
    """True when running on the private files loaded from the owner's Drive."""
    return bool(os.environ.get("PRIVATE_WORKSPACE_ORIGIN", "").strip())


def _ledger_root() -> Path:
    """Where local (private-mode) records live; tests point this at a temp repo."""
    override = os.environ.get("PUBLISH_LEDGER_ROOT", "").strip()
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[1]


def _local_record_path(path: str) -> Path:
    root = _ledger_root()
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise PublishRefused(f"publish record escapes the ledger root: {path}")
    return target


def _git(args: list[str], root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=120)


def _read_local(path: str) -> tuple[dict[str, Any] | None, str | None]:
    target = _local_record_path(path)
    if not target.is_file():
        return None, None
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
        if record["schema"] != SCHEMA:
            raise ValueError("schema")
        return record, hashlib.sha256(target.read_bytes()).hexdigest()
    except (KeyError, TypeError, ValueError, OSError):
        raise PublishRefused(f"publish record is unreadable: {path}") from None


def _write_local(path: str, record: dict[str, Any], blob: str | None) -> str:
    """Write the record file, then commit it to the private origin.

    The workspace post-step saves only what reached that origin ("nothing was
    pushed, nothing to save"), so the commit+push is part of the write: if it
    fails, the claim fails closed and nothing is uploaded.
    """
    target = _local_record_path(path)
    root = _ledger_root()
    data = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    if _git(["add", "--", path], root).returncode != 0:
        raise _Retry("local ledger git-add failed")
    staged = _git(["diff", "--cached", "--quiet", "--", path], root)
    if staged.returncode == 1:
        message = f"publish record: {record['lane']} {record['state']} [skip ci]"
        committed = _git(["-c", "user.name=publish-guard", "-c", "user.email=publish-guard@localhost",
                          "commit", "-q", "-m", message, "--", path], root)
        if committed.returncode != 0:
            raise _Retry("local ledger commit failed")
    elif staged.returncode != 0:
        raise _Retry("local ledger diff failed")
    if _git(["-c", "protocol.file.allow=always", "push", "-q", "origin", "HEAD:main"], root).returncode != 0:
        raise _Retry("local ledger push to private origin failed")
    return hashlib.sha256(data).hexdigest()


def _github(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any] | None:
    token = os.environ.get("GH_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        raise PublishRefused(
            "GH_TOKEN and GITHUB_REPOSITORY are needed to record the attempt; nothing was uploaded"
        )
    url = f"https://api.github.com/repos/{repo}/contents/{urllib.parse.quote(path)}"
    if method == "GET":
        url += f"?ref={LEDGER_BRANCH}"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if method == "GET" and exc.code == 404:
            return None
        # 409: main moved, or the record changed. 422: the record already exists.
        if exc.code in (409, 422, 429) or exc.code >= 500:
            raise _Retry(f"HTTP {exc.code}") from None
        raise PublishRefused(f"publish record: GitHub answered HTTP {exc.code}") from None
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise _Retry(type(exc).__name__) from None


def _read(path: str) -> tuple[dict[str, Any] | None, str | None]:
    if _private_mode():
        return _read_local(path)
    document = _github("GET", path)
    if document is None:
        return None, None
    try:
        record = json.loads(base64.b64decode(document["content"]))
        if record["schema"] != SCHEMA:
            raise ValueError("schema")
        return record, str(document["sha"])
    except (KeyError, TypeError, ValueError):
        raise PublishRefused(f"publish record is unreadable: {path}") from None


def _write(path: str, record: dict[str, Any], blob: str | None) -> str:
    if _private_mode():
        return _write_local(path, record, blob)
    body: dict[str, Any] = {
        "message": f"publish record: {record['lane']} {record['state']} [skip ci]",
        "branch": LEDGER_BRANCH,
        "content": base64.b64encode(
            (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
        ).decode("ascii"),
    }
    if blob:
        body["sha"] = blob
    reply = _github("PUT", path, body)
    try:
        return str(reply["content"]["sha"])  # type: ignore[index]
    except (KeyError, TypeError):
        raise _Retry("unexpected reply") from None


def _save_claim(path: str, record: dict[str, Any], *, repeat_ok: bool) -> str:
    problem = ""
    for attempt in range(MAX_TRIES):
        if attempt:
            time.sleep(attempt)
        try:
            current, blob = _read(path)
            if current is not None:
                if current.get("claim_id") == record["claim_id"]:
                    return str(blob)  # our write landed; only its reply was lost
                state = str(current.get("state"))
                repeat = repeat_ok and state == SENT and current.get("run_id") != record["run_id"]
                if state != NOT_SENT and not repeat:
                    raise AlreadySent(path, state)
            return _write(path, record, blob)
        except _Retry as exc:
            problem = str(exc)
    raise PublishRefused(f"publish record could not be saved ({problem}); nothing was uploaded")


class Attempt:
    """One claimed upload. Leaving the ``with`` block records how it ended."""

    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record
        self.blobs: dict[str, str] = {}
        self.ref = ""  # the platform's id for the video, once it is known
        self._sending = False
        self._outcome = ""

    @property
    def claim_id(self) -> str:
        return str(self.record["claim_id"])

    def sending(self) -> None:
        """Call right before the request that can make the video appear."""
        self._sending = True

    def rejected(self) -> None:
        """The platform's reply proves that the video was not posted."""
        self._outcome = NOT_SENT

    def sent(self) -> None:
        self._outcome = SENT
        self._settle(SENT, "")

    def __enter__(self) -> "Attempt":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._outcome == SENT:
            return
        outcome = self._outcome or (UNKNOWN if self._sending else NOT_SENT)
        # The type only: a provider's error text does not belong in the repository.
        self._settle(outcome, exc_type.__name__ if exc_type else "no result recorded")

    def _settle(self, state: str, evidence: str) -> None:
        self.record.update(state=state, provider_ref=self.ref, evidence=evidence, updated_at=_now())
        for path, blob in self.blobs.items():
            for attempt in range(MAX_TRIES):
                if attempt:
                    time.sleep(attempt)
                try:
                    _write(path, self.record, blob)
                    break
                except _Retry:
                    try:
                        current, latest = _read(path)
                    except (_Retry, PublishRefused):
                        continue
                    if current is None or current.get("claim_id") != self.claim_id:
                        continue
                    if current.get("state") == state:
                        break
                    blob = str(latest)
                except PublishRefused:
                    continue
            else:
                # The record stays SENDING, which already blocks a second upload.
                print(f"::warning title=Publish record not updated::{path} should say {state}",
                      file=sys.stderr)


def claim(lane: str, *, video_sha256: str, content: str = "", content_once: bool = False) -> Attempt:
    """Claim this video, or refuse because it was or may have been sent already.

    ``content`` says what the video is about, so a re-render of the same script
    (a new file) is caught as well. It blocks while the earlier outcome is open
    and for re-runs of the same workflow run; with ``content_once`` it also
    blocks forever after a success.
    """
    if lane not in LANES:
        raise PublishRefused(f"unknown publish lane {lane!r}")
    keys = [(f"file-{video_sha256}", False)]
    text = " ".join(content.split()).casefold()
    if text:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        keys.append((f"content-{digest}", not content_once))
    paths = [f"{LEDGER_DIR}/{lane}/{name}.json" for name, _ in keys]
    now = _now()
    attempt = Attempt({
        "schema": SCHEMA,
        "lane": lane,
        "video_sha256": video_sha256,
        "state": SENDING,
        "claim_id": uuid.uuid4().hex,
        "run_id": os.environ.get("GITHUB_RUN_ID", ""),
        "paths": paths,
        "provider_ref": "",
        "evidence": "",
        "claimed_at": now,
        "updated_at": now,
    })
    try:
        for path, (_, repeat_ok) in zip(paths, keys):
            attempt.blobs[path] = _save_claim(path, attempt.record, repeat_ok=repeat_ok)
    except PublishRefused:
        attempt._settle(NOT_SENT, "claim refused")
        raise
    return attempt


def resolve(path: str, outcome: str, evidence: str) -> list[str]:
    """Record what a person found on the platform for an open attempt."""
    if not evidence.strip():
        raise PublishRefused("say what was checked on the channel")
    record, _ = _read(path)
    if record is None:
        raise PublishRefused(f"no publish record at {path}")
    if record.get("state") not in (SENDING, UNKNOWN):
        raise PublishRefused(f"record is {record.get('state')}, there is nothing to resolve")
    age = datetime.now(timezone.utc) - datetime.fromisoformat(record["claimed_at"])
    if record["state"] == SENDING and age < MIN_AGE_TO_RESOLVE:
        raise PublishRefused("this upload may still be running; try again two hours after it started")
    done = []
    for item in record["paths"]:
        current, blob = _read(item)
        if current is None or current.get("claim_id") != record["claim_id"]:
            continue
        current.update(state=outcome, evidence=f"checked by hand: {evidence.strip()[:200]}",
                       updated_at=_now())
        _write(item, current, blob)
        done.append(item)
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Close a publish attempt whose outcome is open")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("resolve")
    cmd.add_argument("path")
    cmd.add_argument("outcome", choices=("sent", "not-sent"))
    cmd.add_argument("--evidence", required=True)
    args = parser.parse_args(argv)
    try:
        done = resolve(args.path, SENT if args.outcome == "sent" else NOT_SENT, args.evidence)
    except (PublishRefused, _Retry) as exc:
        print(json.dumps({"ok": False, "reason": str(exc)}))
        return 1
    print(json.dumps({"ok": True, "updated": done}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
