#!/usr/bin/env python3
"""Start the FreeLLMAPI router on this runner and run one command with it in reach.

FreeLLMAPI (MIT, github.com/tashfeenahmed/freellmapi) puts many free providers
behind one OpenAI-style address and moves on by itself when one fails. It lives
only as long as the command, on localhost, from one pinned commit and its lockfile.

  python3 scripts/free_router.py python3 scripts/empire_agent_dispatch_cycle.py ...

Only OVHcloud is switched on: it officially allows use without an account, two
questions a minute for each model. So the router needs no key and none of ours is
given to it. What is asked does travel to OVHcloud: never put a secret in a prompt.
The command finds the router through FREELLMAPI_URL and FREELLMAPI_KEY, which are
handed to it alone and never printed or saved. Exit 3 = the router did not start.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

SOURCE = "https://github.com/tashfeenahmed/freellmapi.git"
COMMIT = "065ea94338edc4e84f9dd6c3c72fa118e2278d6c"
PROVIDER = "ovh"
MODELS = ("gpt-oss-120b", "Qwen3.5-397B-A17B", "Meta-Llama-3_3-70B-Instruct", "gpt-oss-20b")


def _run(folder: Path, *command: str) -> None:
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=300, check=False,
                          env={k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ})
    if done.returncode:
        raise RuntimeError(f"{command[0]} {command[1]}: " + (done.stderr or done.stdout)[-300:])


def _ask(base: str, path: str, body: dict | None = None, token: str = "") -> dict:
    request = urllib.request.Request(
        base + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or b"{}")


def start(folder: Path) -> tuple[subprocess.Popen, dict[str, str]]:
    """Build the pinned router, switch the no-account provider on, return it and its address."""
    source = folder / "router"
    source.mkdir()
    _run(source, "git", "init", "-q")
    _run(source, "git", "fetch", "-q", "--depth", "1", SOURCE, COMMIT)
    _run(source, "git", "checkout", "-q", COMMIT)
    _run(source, "npm", "ci", "--no-audit", "--no-fund", "-w", "shared", "-w", "server")
    _run(source, "npm", "run", "build:server")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    log = (folder / "router.log").open("wb")
    child = subprocess.Popen(
        ["node", "server/dist/index.js"], cwd=source, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        start_new_session=True,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(folder), "NODE_ENV": "production",
             "HOST": "127.0.0.1", "PORT": str(port), "ENCRYPTION_KEY": secrets.token_hex(32),
             "FREEAPI_DB_PATH": str(folder / "router.db")})
    try:
        for _ in range(60):
            if child.poll() is not None:
                raise RuntimeError("router stopped: " + (folder / "router.log").read_text(errors="replace")[-300:])
            try:
                _ask(base, "/api/ping")
                break
            except OSError:
                time.sleep(1)
        # The account exists only in this job's temporary database.
        session = _ask(base, "/api/auth/setup", {"email": "runner@example.com",
                                           "password": secrets.token_urlsafe(24)})["token"]
        _ask(base, "/api/keys", {"platform": PROVIDER}, session)
        for model in MODELS:
            _ask(base, "/api/models", {"platform": PROVIDER, "modelId": model, "rpmLimit": 2}, session)
        return child, {"FREELLMAPI_URL": base, "FREELLMAPI_TIMEOUT": "120",
                       "FREELLMAPI_KEY": _ask(base, "/api/settings/api-key", token=session)["apiKey"]}
    except BaseException:
        child.kill()
        raise


def main(command: list[str]) -> int:
    if not command:
        print("usage: free_router.py COMMAND [ARGUMENTS]", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="free-router-", ignore_cleanup_errors=True) as folder:
        try:
            child, address = start(Path(folder))
        except (OSError, KeyError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            reason = " ".join(str(exc).split())[:300] or type(exc).__name__
            print(f"::warning title=Free router::{reason}", file=sys.stderr)
            return 3
        try:
            return subprocess.run(command, env={**os.environ, **address}, check=False).returncode
        finally:
            child.kill()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
