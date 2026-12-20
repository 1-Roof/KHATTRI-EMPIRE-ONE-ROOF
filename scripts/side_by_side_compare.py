#!/usr/bin/env python3
"""Side-by-side regression comparison sheet (review criterion A4).

Builds a labeled grid: same-beat frames from 2-3 videos aligned row-wise, so
"is the new version genuinely better than the rejected ones" is judged from ONE
sheet at delivery size, not memory.

Usage:
  python3 scripts/side_by_side_compare.py v5.mp4 v4.mp4 v3.mp4 \
      --labels "v5-NEW","v4-REJECTED","v3-REJECTED" --samples 5 --out /tmp/cmp.jpg

Honest note: the sheet is evidence FOR the review; the verdict still requires
the reviewer to examine it (and full AV). A sheet is not a verdict.
"""
from __future__ import annotations

import argparse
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


def grab(video: Path, ts: float, out: Path) -> bool:
    r = subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-ss", f"{ts:.3f}",
                        "-i", str(video), "-frames:v", "1", str(out)],
                       capture_output=True, text=True, timeout=120)
    return r.returncode == 0 and out.exists()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--labels", default="")
    ap.add_argument("--samples", type=int, default=5)
    ap.add_argument("--width", type=int, default=324)  # delivery-size floor
    ap.add_argument("--out", default="compare-sheet.jpg")
    a = ap.parse_args()
    vids = [Path(v) for v in a.videos]
    labels = [s.strip() for s in a.labels.split(",")] if a.labels else [v.stem for v in vids]
    labels += [""] * (len(vids) - len(labels))

    tmp = Path(tempfile.mkdtemp(prefix="cmp-"))
    thumbs = []
    for vi, v in enumerate(vids):
        d = duration(v) or 0
        row = []
        if d <= 0:
            print(f"WARN: unreadable {v} -> blank column (UNVERIFIED evidence)")
        for i in range(a.samples):
            ts = d * (0.02 + 0.96 * i / max(1, a.samples - 1))
            p = tmp / f"v{vi}_{i:02d}.png"
            im = None
            if d > 0 and grab(v, ts, p):
                im = Image.open(p).convert("RGB")
                w, h = im.size
                im = im.resize((a.width, int(h * a.width / w)))
            row.append(im)
        thumbs.append(row)

    row_h = max((im.height for r in thumbs for im in r if im), default=180)
    sheet = Image.new("RGB", (a.width * a.samples, row_h * len(vids) + 24 * len(vids)), (20, 20, 20))
    dr = ImageDraw.Draw(sheet)
    for vi, row in enumerate(thumbs):
        y0 = vi * (row_h + 24)
        dr.text((4, y0 + 4), labels[vi], fill=(255, 220, 120))
        for i, im in enumerate(row):
            if im:
                sheet.paste(im, (i * a.width, y0 + 24))
    sheet.save(a.out, quality=92)
    print(f"sheet: {a.out} ({len(vids)} videos x {a.samples} beats @ {a.width}px rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
