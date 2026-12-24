#!/usr/bin/env python3
"""Start a second, keyless brain on this runner: llama.cpp with a small Qwen.

Every hosted free provider needs a key that can be revoked or a service that can
close. This one needs neither: two public files, checked against fixed SHA-256
values, served on localhost only. It is small, so it is the spare wheel that
keeps triage going, not a better writer.

  python3 scripts/runner_brain.py >> "$GITHUB_ENV"

The adapter's qwen_local hop then finds it through QWEN_LOCAL_URL.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

ENGINE = ("https://github.com/ggml-org/llama.cpp/releases/download/b13678/llama-b13678-bin-ubuntu-x64.tar.gz",
          "8b2d4ac1c4d03bf7b31e847bc091919c155cc63f5ec5f1d0d744651b6c680316")
MODEL = ("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
         "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e")
MODEL_NAME = "Qwen2.5-1.5B-Instruct (this runner, no key)"
PORT = 8089


def download(url: str, sha256: str, folder: Path) -> Path:
    """Fetch one file; anything but the exact expected bytes is thrown away."""
    target = folder / url.rsplit("/", 1)[1]
    digest = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "khattri-empire-runner-brain/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response, target.open("wb") as out:
        while block := response.read(1 << 20):
            digest.update(block)
            out.write(block)
    if digest.hexdigest() != sha256:
        target.unlink()
        raise ValueError(f"sha256_mismatch:{target.name}")
    return target


def start(folder: Path) -> str:
    with tarfile.open(download(*ENGINE, folder)) as archive:
        archive.extractall(folder / "engine", filter="data")
    server = next((folder / "engine").rglob("llama-server"))
    model = download(*MODEL, folder)
    log = (folder / "server.log").open("wb")
    child = subprocess.Popen(
        [str(server), "-m", str(model), "--host", "127.0.0.1", "--port", str(PORT), "-c", "16384", "-np", "1"],
        cwd=server.parent, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
        env={"PATH": os.environ.get("PATH", ""), "LD_LIBRARY_PATH": str(server.parent)})
    url = f"http://127.0.0.1:{PORT}"
    for _ in range(90):
        if child.poll() is not None:
            break
        try:
            with urllib.request.urlopen(url + "/health", timeout=2) as response:
                if response.status == 200:
                    return url
        except OSError:
            pass
        time.sleep(1)
    child.kill()
    raise RuntimeError("runner_brain_did_not_start: " + (folder / "server.log").read_text(errors="replace")[-300:])


def main() -> int:
    try:
        url = start(Path(tempfile.mkdtemp(prefix="runner-brain-")))
    except (OSError, ValueError, RuntimeError, StopIteration, tarfile.TarError) as exc:
        reason = " ".join(str(exc).split())[:300] or type(exc).__name__
        print(f"::warning title=Runner brain::{reason}", file=sys.stderr)
        return 1
    print(f"QWEN_LOCAL_URL={url}\nQWEN_LOCAL_MODEL={MODEL_NAME}\nQWEN_LOCAL_TIMEOUT=300")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
