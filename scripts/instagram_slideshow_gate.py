#!/usr/bin/env python3
"""Instagram slideshow gate: does the Reel actually move between its cuts?

Owner complaint (audit doc line 63): the IG Reel looks like a slideshow --
"hilna-dulna kam". A still held for a whole shot scores as *motion* on every
old metric, because sampling straddles cuts. This gate measures the thing the
owner sees instead:

  * dense windows inside the timeline (0.45s apart, 0.35s step) -- a held card
    produces a window delta near zero, however many cuts it has;
  * `frozen_window_ratio` -- share of windows below FROZEN_DELTA. A slideshow
    is mostly frozen; a living render is mostly not;
  * `median_motion` / `p10_motion` -- the floor of the distribution, not the
    average, so one cut cannot carry the whole score;
  * `depth_contrast_std` -- a flat gradient has no depth.

Calibration on the real artifacts (2026-12-25, before the fix):
  IG-DAILY-LATEST.mp4  median 1.66  p10 0.65  frozen 0.245  <- slideshow
  CH3-DAILY-LATEST.mp4 median 2.18  p10 1.23  frozen 0.063
  FB-FIRST-POST.mp4    median 5.45  p10 2.12  frozen 0.000
  held-card control    median 0.00  p10 0.00  frozen 0.879

The gate is fail-closed: a frozen control card must FAIL it (`--control`), so a
rubber-stamp threshold cannot pass a slideshow.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

# Sampling geometry (deliberately small frames: this runs per daily render).
SAMPLE_WIDTH = 160
SAMPLE_HEIGHT = 284
PAIR_LAG_SECONDS = 0.45
PAIR_STEP_SECONDS = 0.35
EDGE_SKIP_SECONDS = 0.25

# Verdict floors. A held card measures 0.0/0.0/0.88, the shipped slideshow
# measured 1.66/0.65/0.245, a moving render clears all three.
FROZEN_DELTA = 0.8
MIN_MEDIAN_MOTION = 2.0
MIN_P10_MOTION = 1.0
MAX_FROZEN_RATIO = 0.10
MIN_DEPTH_STD = 15.0


def _ffmpeg_exe() -> str | None:
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _duration_seconds(video: Path, ffmpeg: str) -> float:
    out = subprocess.run([ffmpeg, "-i", str(video)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", out)
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def _gray_frame(video: Path, ts: float, ffmpeg: str) -> bytes:
    cmd = [
        ffmpeg, "-v", "error", "-ss", f"{ts:.3f}", "-i", str(video),
        "-frames:v", "1", "-vf", f"scale={SAMPLE_WIDTH}:{SAMPLE_HEIGHT}",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    return subprocess.run(cmd, capture_output=True).stdout


def _mean_abs_diff(a: bytes, b: bytes) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def measure(video: Path, *, ffmpeg: str | None = None) -> dict[str, Any]:
    """Dense within-timeline motion profile of one rendered video."""
    ffmpeg = ffmpeg or _ffmpeg_exe()
    video = Path(video)
    if not ffmpeg:
        return {"ok": False, "reason": "ffmpeg_unavailable", "verdict": "UNMEASURABLE"}
    if not video.is_file() or video.stat().st_size == 0:
        return {"ok": False, "reason": "video_missing", "verdict": "UNMEASURABLE",
                "video": str(video)}

    duration = _duration_seconds(video, ffmpeg)
    if duration <= 0:
        return {"ok": False, "reason": "duration_unreadable", "verdict": "UNMEASURABLE",
                "video": str(video)}

    deltas: list[float] = []
    depth: list[float] = []
    t = EDGE_SKIP_SECONDS
    while t + PAIR_LAG_SECONDS < duration - EDGE_SKIP_SECONDS:
        f1 = _gray_frame(video, t, ffmpeg)
        f2 = _gray_frame(video, t + PAIR_LAG_SECONDS, ffmpeg)
        if f1 and f2 and len(f1) == len(f2):
            deltas.append(_mean_abs_diff(f1, f2))
            depth.append(statistics.pstdev(f1))
        t += PAIR_STEP_SECONDS

    if not deltas:
        return {"ok": False, "reason": "no_sample_pairs", "verdict": "UNMEASURABLE",
                "video": str(video)}

    ordered = sorted(deltas)
    median = statistics.median(ordered)
    p10 = ordered[int(0.10 * (len(ordered) - 1))]
    frozen_ratio = sum(1 for d in ordered if d < FROZEN_DELTA) / len(ordered)
    depth_std = statistics.mean(depth)

    failures: list[str] = []
    if median < MIN_MEDIAN_MOTION:
        failures.append(f"low_median_motion:{median:.2f}<{MIN_MEDIAN_MOTION}")
    if p10 < MIN_P10_MOTION:
        failures.append(f"low_p10_motion:{p10:.2f}<{MIN_P10_MOTION}")
    if frozen_ratio > MAX_FROZEN_RATIO:
        failures.append(f"slideshow_frozen_windows:{frozen_ratio:.3f}>{MAX_FROZEN_RATIO}")
    if depth_std < MIN_DEPTH_STD:
        failures.append(f"flat_depth:{depth_std:.1f}<{MIN_DEPTH_STD}")

    return {
        "ok": not failures,
        "verdict": "PASS" if not failures else "FAIL",
        "video": str(video.relative_to(ROOT) if video.is_relative_to(ROOT) else video),
        "duration_seconds": round(duration, 2),
        "windows": len(ordered),
        "median_motion": round(median, 3),
        "p10_motion": round(p10, 3),
        "mean_motion": round(statistics.mean(ordered), 3),
        "max_motion": round(ordered[-1], 3),
        "frozen_window_ratio": round(frozen_ratio, 3),
        "depth_contrast_std": round(depth_std, 2),
        "thresholds": {
            "min_median_motion": MIN_MEDIAN_MOTION,
            "min_p10_motion": MIN_P10_MOTION,
            "max_frozen_window_ratio": MAX_FROZEN_RATIO,
            "min_depth_contrast_std": MIN_DEPTH_STD,
            "frozen_delta": FROZEN_DELTA,
        },
        "failures": failures,
        "authorizes_publish": False,
    }


def render_held_card_control(out_path: Path, *, ffmpeg: str | None = None,
                             shots: int = 6, seconds_per_shot: float = 2.0,
                             fps: int = 12) -> Path:
    """Write the slideshow the owner rejected: one flat card held per shot.

    Used to prove the gate is not a rubber stamp -- this must FAIL.
    """
    from PIL import Image, ImageDraw

    ffmpeg = ffmpeg or _ffmpeg_exe()
    if not ffmpeg:
        raise RuntimeError("ffmpeg_unavailable")
    out_path = Path(out_path)
    proc = subprocess.Popen(
        [ffmpeg, "-y", "-f", "rawvideo", "-pixel_format", "rgb24",
         "-video_size", f"{SAMPLE_WIDTH}x{SAMPLE_HEIGHT}", "-framerate", str(fps),
         "-i", "-", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
         "-pix_fmt", "yuv420p", str(out_path)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    cards = []
    for i in range(shots):
        img = Image.new("RGB", (SAMPLE_WIDTH, SAMPLE_HEIGHT), (128 + 12 * i, 96, 140))
        draw = ImageDraw.Draw(img)
        draw.rectangle((12, 200, 148, 240), fill=(250, 250, 250))
        draw.text((16, 210), f"card {i + 1}", fill=(10, 10, 10))
        cards.append(img.tobytes())
    n = int(shots * seconds_per_shot * fps)
    for i in range(n):
        proc.stdin.write(cards[min(shots - 1, int(i // (seconds_per_shot * fps)))])
    proc.stdin.close()
    proc.wait(timeout=120)
    return out_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Instagram slideshow / frozen-plate gate")
    ap.add_argument("video", nargs="?", default=None, help="rendered MP4 to judge")
    ap.add_argument("--json", default=None, help="write the verdict JSON here")
    ap.add_argument("--control", action="store_true",
                    help="also render a held-card control and require it to FAIL")
    args = ap.parse_args(argv)

    ffmpeg = _ffmpeg_exe()
    from datetime import datetime, timezone

    report: dict[str, Any] = {
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "authorizes_publish": False,
    }

    if args.control:
        with tempfile.TemporaryDirectory() as tmp:
            control = render_held_card_control(Path(tmp) / "held_card.mp4", ffmpeg=ffmpeg)
            control_report = measure(control, ffmpeg=ffmpeg)
        report["held_card_control"] = control_report
        if control_report.get("verdict") != "FAIL":
            report.update({"ok": False,
                           "reason": "gate_is_vacuous: held card was not refused"})
            print(json.dumps(report, indent=2))
            return 1

    if args.video:
        report["result"] = measure(Path(args.video), ffmpeg=ffmpeg)
        report["ok"] = report["result"].get("verdict") == "PASS"
    elif not args.control:
        ap.error("give a video path (or --control)")

    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    if report.get("ok") is False:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
