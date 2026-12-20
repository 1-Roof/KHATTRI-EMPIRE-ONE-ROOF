#!/usr/bin/env python3
"""Dense review grids + audio stats (review Phase 0/1 evidence builder).

Produces:
  <prefix>-grid-1.jpg / -grid-2.jpg : 28 frames at delivery size (324px+),
      evenly spaced across FULL duration (T4: never head-only).
  <prefix>-audio.json : loudnorm stats + peak/mean (evidence only).

HONEST LIMITS (T8): audio stats = technical evidence, NEVER a substitute for
listening. Human listen = UNVERIFIED in sandbox. No verdict is emitted here.

Usage: python3 scripts/dense_review_grids.py video.mp4 --prefix /tmp/v5b
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def duration(video: Path) -> float | None:
    r = subprocess.run([_ffmpeg(), "-i", str(video)], capture_output=True, text=True, timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    return (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--frames", type=int, default=28)
    ap.add_argument("--cell", type=int, default=324)
    a = ap.parse_args()
    video = Path(a.video)
    prefix = Path(a.prefix)
    if not video.exists():
        print(json.dumps({"error": f"missing media: {video}"}))
        return 0
    dur = duration(video)
    if not dur:
        print(json.dumps({"error": "undecodable"}))
        return 0

    tmp = Path(tempfile.mkdtemp(prefix="dense-"))
    frames = []
    for i in range(a.frames):
        ts = dur * (0.005 + 0.99 * i / max(1, a.frames - 1))
        p = tmp / f"f{i:02d}.png"
        r = subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-ss", f"{ts:.3f}",
                            "-i", str(video), "-frames:v", "1", str(p)],
                           capture_output=True, text=True, timeout=120)
        if r.returncode == 0 and p.exists():
            frames.append((ts, Image.open(p).convert("RGB")))

    per_sheet = (len(frames) + 1) // 2
    for sheet_i in range(2):
        chunk = frames[sheet_i * per_sheet:(sheet_i + 1) * per_sheet]
        if not chunk:
            continue
        cols = 4
        rows = (len(chunk) + cols - 1) // cols
        w0, h0 = chunk[0][1].size
        ch = int(a.cell * h0 / w0)
        sheet = Image.new("RGB", (cols * a.cell, rows * (ch + 18)), (18, 18, 18))
        dr = ImageDraw.Draw(sheet)
        for j, (ts, im) in enumerate(chunk):
            x, y = (j % cols) * a.cell, (j // cols) * (ch + 18)
            sheet.paste(im.resize((a.cell, ch)), (x, y + 18))
            dr.text((x + 4, y + 2), f"t={ts:.2f}s", fill=(255, 220, 120))
        out = Path(f"{prefix}-grid-{sheet_i + 1}.jpg")
        sheet.save(out, quality=92)
        print(f"grid: {out} ({len(chunk)} frames @{a.cell}px)")

    # audio technical stats (NOT listening)
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(video), "-af",
                        "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300)
    m = re.search(r"\{[^{}]*input_i[^{}]*\}", r.stderr, re.S)
    stats = {"limits": "technical stats only — NOT listening (T8); listen = UNVERIFIED",
             "duration_s": round(dur, 2)}
    if m:
        try:
            stats["loudnorm"] = json.loads(m.group(0))
        except Exception:
            stats["loudnorm_parse"] = "failed"
    else:
        r2 = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(video), "-af",
                             "volumedetect", "-f", "null", "-"],
                            capture_output=True, text=True, timeout=300)
        for key in ("max_volume", "mean_volume"):
            mm = re.search(key + r": (\S+) dB", r2.stderr)
            if mm:
                stats[key + "_db"] = mm.group(1)
    out = Path(f"{prefix}-audio.json")
    out.write_text(json.dumps(stats, indent=2))
    print(f"audio stats: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
