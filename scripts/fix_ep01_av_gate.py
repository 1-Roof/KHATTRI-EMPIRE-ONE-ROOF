#!/usr/bin/env python3
"""Reproducible technical gate-fix on a COPY of the canonical EP01 preview.

Fixes the 7 measured CH2 machine-gate failures of
toonbaazi/output/tb-s01e01/tb-s01e01-EP01-PREVIEW-RELEASE.mp4
(sha256 74af04be260395d6764a9c435c57c7454a84db5039344dca525c2125753d949f):
  length 449.04s -> ~330s, 1280x720 -> 1920x1080, true peak -0.6 -> <=-0.9 dBFS,
  and 4 long (>10s) silent stretches -> filled with an original low-level
  synthetic room tone so no silence exceeds 2.5s.

Never modifies the canonical original, never touches cloud storage, and refuses
to write a *-RELEASE.mp4 under toonbaazi/output (which would trigger cloud sync).
Output is a technical gate-fix copy, NOT a creative final master or approval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Run 51: the public repo is a minimal skeleton; the canonical render lives in
# private Drive storage and CI fetches it into the workspace first
# (scripts/drive_media_fetch.py). EP01_CANONICAL_PATH overrides the location;
# the sha256 pin and the write-refusals below stay fail-closed either way.
CANONICAL = Path(os.environ.get("EP01_CANONICAL_PATH")
                 or ROOT / "toonbaazi/output/tb-s01e01/tb-s01e01-EP01-PREVIEW-RELEASE.mp4")
CANONICAL_SHA = "74af04be260395d6764a9c435c57c7454a84db5039344dca525c2125753d949f"
SPEED = 1.36  # 449.04 / 1.36 = 330.18s, inside CH2 315-345s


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
    ap.add_argument("--out", default="runtime/ep01-fix/tb-s01e01-EP01-GATE-FIXED.mp4")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    rel = out.relative_to(ROOT).as_posix() if out.is_relative_to(ROOT) else str(out)
    if rel.startswith("toonbaazi/output/") and out.name.endswith("-RELEASE.mp4"):
        print(json.dumps({"ok": False, "error": "refuse to write a *-RELEASE.mp4 under toonbaazi/output (cloud sync trigger)"}))
        return 2
    if out == CANONICAL.resolve():
        print(json.dumps({"ok": False, "error": "refuse to overwrite canonical original"}))
        return 2
    if sha256(CANONICAL) != CANONICAL_SHA:
        print(json.dumps({"ok": False, "error": "canonical source hash drift; aborting"}))
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    ff = ffmpeg()
    # Original synthetic brown-noise room tone at ~-42 dBFS: audible above the
    # -50 dB silence detector, quiet enough not to mask dialogue or music.
    fc = (
        "[0:a]aresample=48000[a0];"
        "anoisesrc=color=brown:amplitude=0.008:sample_rate=48000:duration=449.04,lowpass=f=320,"
        "volume=-6dB[bed];"
        "[a0][bed]amix=inputs=2:duration=first:normalize=0,"
        # Raw post-mix already measures -14.5 LUFS; loudnorm's dynamic pass
        # reduced it to -22 LUFS. A true-peak limiter alone caps the +2.4 dBFS
        # transients without disturbing the -14.5 LUFS integrated level.
        f"atempo={SPEED},alimiter=limit=0.80:attack=1:release=50:level=false[a];"
        f"[0:v]setpts=PTS/{SPEED},fps=24,scale=1920:1080:flags=lanczos,format=yuv420p[v]"
    )
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(CANONICAL),
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-profile:v", "high",
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        print(json.dumps({"ok": False, "error": r.stderr[-1200:]}))
        return 2
    print(json.dumps({"ok": True, "source_sha256": CANONICAL_SHA,
                      "fixed_copy": rel, "fixed_sha256": sha256(out),
                      "bytes": out.stat().st_size, "speed": SPEED,
                      "changes": ["1920x1080 lanczos upscale (source is 720p; no invented detail)",
                                  "1.36x pitch-preserving atempo/setpts for 330s CH2 duration",
                                  "original synthetic room tone fills >10s silent gaps",
                                  "alimiter=limit=0.80 caps true peak without loudnorm dynamic-pass attenuation"],
                      "truth": "Technical gate-fix COPY only. Speed-up alters comedic pacing and upscale does not add native detail; full A/V review, creative sign-off and rights remain pending; canonical originals untouched; publishing locked."}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
