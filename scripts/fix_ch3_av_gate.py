#!/usr/bin/env python3
"""Reproducible technical gate-fix on a COPY of the committed CH3 daily preview.

Fixes the measured CH3 A/V machine-gate failure(s) of
ch3/production/rendered/CH3-DAILY-LATEST.mp4 (sha 16bfaea1...):
  size [540, 960] expected [1080, 1920] (workflow persists a 540p repo copy;
  the 1080x1920 cinema master lives only as a CI run artifact)
  plus adds ~1.5 dB true-peak headroom so the -1.0 dBFS peak is not riding the
  -0.9 dBFS gate ceiling.

Never modifies the canonical original, never touches cloud storage, and refuses
to write into ch3/production/rendered. Output is a technical gate-fix copy,
NOT a creative final master or approval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / "ch3/production/rendered/CH3-DAILY-LATEST.mp4"
CANONICAL_SHA = "16bfaea1125552cf5969fef5a945c052681878e5dac11c31eb9ae9352946ff80"


def ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        found = shutil.which("ffmpeg")
        if not found:
            raise RuntimeError("no ffmpeg; run: python3 -m pip install --target /tmp/av_agent_deps imageio-ffmpeg")
        return found


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runtime/ch3-av-fix/CH3-DAILY-LATEST-GATE-FIXED.mp4")
    ap.add_argument("--crf", type=int, default=28)
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if out == CANONICAL.resolve() or out.is_relative_to((ROOT / "ch3/production/rendered").resolve()):
        print(json.dumps({"ok": False, "error": "refuse to overwrite or add to ch3/production/rendered"}))
        return 2
    if not CANONICAL.is_file():
        print(json.dumps({"ok": False, "error": "canonical source missing in skeleton repo (private backup; restore required before use)"}))
        return 2
    if sha256(CANONICAL) != CANONICAL_SHA:
        print(json.dumps({"ok": False, "error": "canonical source hash drift; aborting"}))
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    ff = ffmpeg()
    fc = (
        "[0:v]scale=1080:1920:flags=lanczos,fps=24,format=yuv420p[v];"
        "[0:a]aresample=48000,volume=-1.5dB,alimiter=limit=0.72:attack=1:release=50:level=false[a]"
    )
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(CANONICAL),
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "slow", "-crf", str(a.crf), "-profile:v", "high",
           "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
    if r.returncode != 0:
        print(json.dumps({"ok": False, "error": r.stderr[-1200:]}))
        return 2
    print(json.dumps({"ok": True, "source_sha256": CANONICAL_SHA,
                      "fixed_copy": out.relative_to(ROOT).as_posix(),
                      "fixed_sha256": sha256(out), "bytes": out.stat().st_size,
                      "changes": ["1080x1920 Lanczos upscale from the 540x960 repo preview (no invented detail; 1080p native master remains CI artifact-only)",
                                  "-1.5 dB + alimiter=0.72 for true-peak headroom"]},
                     indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
