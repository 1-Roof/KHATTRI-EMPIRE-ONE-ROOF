#!/usr/bin/env python3
"""Start the FreeLLMAPI router on this runner and hand its address to the brain chain.

FreeLLMAPI (MIT, github.com/tashfeenahmed/freellmapi) puts many free providers
behind one OpenAI-style address and moves on by itself when one fails. It lives
only as long as the job, on localhost, from one pinned commit and its lockfile.

  python3 scripts/free_router.py >> "$GITHUB_ENV"

Only the providers that officially allow use without an account are switched on,
so it needs no key and none of ours is given to it. What is asked does travel to
those providers: never put a secret in a prompt. The adapter's freellmapi hop
then finds the router through FREELLMAPI_URL and FREELLMAPI_KEY.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

SOURCE = "https://github.com/tashfeenahmed/freellmapi.git"
COMMIT = "065ea94338edc4e84f9dd6c3c72fa118e2278d6c"
# OVHcloud documents anonymous use; AI Horde is a volunteer commons with an anonymous queue.
NO_ACCOUNT_PROVIDERS = ("ovh", "aihorde")
PORT = 3001


def _run(folder: Path, *command: str) -> None:
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=300, check=False,
                          env={k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ})
    if done.returncode:
        raise RuntimeError(f"{command[0]} {command[1]}: " + (done.stderr or done.stdout)[-300:])


def _ask(path: str, body: dict | None = None, token: str = "") -> dict:
    request = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}", data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or b"{}")


def start(folder: Path) -> tuple[str, str]:
    """Build the pinned router, switch the no-account providers on, return address and key."""
    source = folder / "router"
    source.mkdir()
    _run(source, "git", "init", "-q")
    _run(source, "git", "fetch", "-q", "--depth", "1", SOURCE, COMMIT)
    _run(source, "git", "checkout", "-q", COMMIT)
    _run(source, "npm", "ci", "--no-audit", "--no-fund", "-w", "shared", "-w", "server")
    _run(source, "npm", "run", "build:server")
    log = (folder / "router.log").open("wb")
    child = subprocess.Popen(
        ["node", "server/dist/index.js"], cwd=source, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        start_new_session=True,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(folder), "NODE_ENV": "production",
             "HOST": "127.0.0.1", "PORT": str(PORT), "ENCRYPTION_KEY": secrets.token_hex(32),
             "FREEAPI_DB_PATH": str(folder / "router.db")})
    try:
        for _ in range(60):
            if child.poll() is not None:
                raise RuntimeError("router stopped: " + (folder / "router.log").read_text(errors="replace")[-300:])
            try:
                _ask("/api/ping")
                break
            except OSError:
                time.sleep(1)
        # The account exists only in this job's temporary database.
        session = _ask("/api/auth/setup", {"email": "runner@localhost.local",
                                           "password": secrets.token_urlsafe(24)})["token"]
        for provider in NO_ACCOUNT_PROVIDERS:
            _ask("/api/keys", {"platform": provider}, session)
        return f"http://127.0.0.1:{PORT}", _ask("/api/settings/api-key", token=session)["apiKey"]
    except BaseException:
        child.kill()
        raise


def main() -> int:
    try:
        url, key = start(Path(tempfile.mkdtemp(prefix="free-router-")))
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        reason = " ".join(str(exc).split())[:300] or type(exc).__name__
        print(f"::warning title=Free router::{reason}", file=sys.stderr)
        return 1
    print(f"FREELLMAPI_URL={url}\nFREELLMAPI_KEY={key}\nFREELLMAPI_TIMEOUT=120")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
