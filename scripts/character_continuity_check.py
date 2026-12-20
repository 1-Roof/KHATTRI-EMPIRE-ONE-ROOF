#!/usr/bin/env python3
"""Character continuity drift check (evidence aid for review round R2).

Compares the character face-region color signature across sampled frames of an
MP4 to flag possible identity/wardrobe drift (skin tone shift, hoodie hue shift).

HONEST LIMITS (T3 lesson — this is NOT "character detection"):
- Histogram drift catches COLOR drift only; it cannot judge identity, anatomy,
  or expression. A clean result NEVER substitutes for the visual review.
- Missing media / unreadable frames => UNVERIFIED, never PASS.

Usage: python3 scripts/character_continuity_check.py <video.mp4> [--samples 14]
Output: JSON verdict on stdout + evidence file next to the video.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def video_duration(video: Path) -> float | None:
    r = subprocess.run([_ffmpeg(), "-i", str(video)], capture_output=True, text=True, timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def sample_frames(video: Path, n: int) -> list[Path]:
    tmp = Path(tempfile.mkdtemp(prefix="cont-"))
    dur = video_duration(video)
    if not dur or dur <= 0:
        return []
    out = []
    for i in range(n):
        p = tmp / f"f{i:02d}.png"
        # sample across full duration (start..end), never only the head (T4 lesson)
        ts = dur * (0.02 + 0.96 * i / max(1, n - 1))
        r = subprocess.run(
            [_ffmpeg(), "-y", "-loglevel", "error", "-ss", f"{ts:.3f}", "-i", str(video),
             "-frames:v", "1", str(p)],
            capture_output=True, text=True, timeout=120)
        if r.returncode == 0 and p.exists():
            out.append(p)
    return out


def face_signature(img: Image.Image) -> np.ndarray:
    """Center-upper crop (face zone for 9:16 medium shots) -> HSV-ish signature."""
    w, h = img.size
    box = (int(w * 0.32), int(h * 0.18), int(w * 0.68), int(h * 0.52))
    crop = img.crop(box).convert("RGB").resize((32, 32))
    a = np.asarray(crop, np.float32) / 255.0
    # 4x4 spatial grid of mean RGB = 48-dim signature
    sig = []
    for gy in range(4):
        for gx in range(4):
            cell = a[gy * 8:(gy + 1) * 8, gx * 8:(gx + 1) * 8]
            sig.extend(cell.reshape(-1, 3).mean(axis=0).tolist())
    return np.array(sig, np.float32)


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: character_continuity_check.py <video.mp4> [--samples N]")
        return 2
    video = Path(sys.argv[1])
    n = 14
    if "--samples" in sys.argv:
        n = int(sys.argv[sys.argv.index("--samples") + 1])
    if not video.exists():
        print(json.dumps({"verdict": "UNVERIFIED", "reason": f"missing media: {video}"}))
        return 0
    frames = sample_frames(video, n)
    if len(frames) < max(4, n // 3):
        print(json.dumps({"verdict": "UNVERIFIED",
                          "reason": f"only {len(frames)}/{n} frames decodable"}))
        return 0
    sigs = [face_signature(Image.open(f)) for f in frames]
    base = sigs[0]
    dists = [float(np.abs(s - base).mean()) for s in sigs]
    maxd = max(dists)
    flagged = [i for i, d in enumerate(dists) if d > 0.12]
    verdict = "NO_COLOR_DRIFT_DETECTED" if not flagged else "COLOR_DRIFT_SUSPECTED"
    result = {
        "verdict": verdict,
        "limits": "color-signature aid only — NOT identity/anatomy judgment (T3); "
                  "clean result never substitutes for visual review",
        "frames_sampled": len(frames),
        "max_distance": round(maxd, 4),
        "threshold": 0.12,
        "flagged_frame_indices": flagged,
        "distances": [round(d, 4) for d in dists],
    }
    out = video.with_suffix(video.suffix + ".continuity.json")
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
