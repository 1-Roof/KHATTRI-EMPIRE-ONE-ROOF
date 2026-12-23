#!/usr/bin/env python3
"""Full-video A/V review gate: measure the whole file, then require a viewing.

A video passes only when BOTH are true:
  1. every machine check over the full length passes (size, frame rate,
     length, loudness, peak, silent gaps, frozen or black stretches), and
  2. a review file, bound to this exact video by SHA-256, holds a "pass" with
     a written finding from each of the five views.

Machine checks cannot judge a wrong face, a bad mouth or a dull story, so the
machine result alone is never reported as a pass. Nothing here publishes.

  python3 scripts/av_full_video_review_gate.py VIDEO --lane ch2 --sheet S.png
  python3 scripts/av_full_video_review_gate.py VIDEO --lane ch2 --review R.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

VIEWS = ("picture", "sound", "story", "reference_match", "outsider")

# gap = longest allowed silent stretch, freeze = longest allowed still stretch
LANES: dict[str, dict[str, Any]] = {
    "ch1": dict(size=(1920, 1080), seconds=(60, 1800), gap=2.5, freeze=4.0),
    "ch1_short": dict(size=(1080, 1920), seconds=(15, 60), gap=1.5, freeze=2.0),
    "ch2": dict(size=(1920, 1080), seconds=(315, 345), gap=2.5, freeze=4.0),
    "ch3": dict(size=(1080, 1920), seconds=(15, 60), gap=1.5, freeze=2.0),
    "instagram": dict(size=(1080, 1920), seconds=(6, 90), gap=1.5, freeze=1.5),
    "facebook": dict(size=(1080, 1920), seconds=(6, 90), gap=1.5, freeze=1.5),
}
LOUDNESS = (-16.0, -12.0)
MAX_TRUE_PEAK = -0.9


def _ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _spans(log: str, name: str, total: float) -> list[list[float]]:
    """Start/end pairs from an ffmpeg *detect log; an open one runs to the end."""
    starts = [float(x) for x in re.findall(rf"{name}_start: ?(-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(rf"{name}_end: ?([\d.]+)", log)]
    ends += [total] * (len(starts) - len(ends))
    return [[round(max(0.0, a), 2), round(b, 2)] for a, b in zip(starts, ends)]


def measure(video: Path) -> dict[str, Any]:
    """Decode the complete file once and read the detectors."""
    probe = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(video)],
                           capture_output=True, text=True, errors="replace").stderr
    has_audio = "Audio:" in probe
    cmd = [_ffmpeg(), "-hide_banner", "-nostats", "-i", str(video),
           "-map", "0:v:0", "-vf",
           "scale=480:-2,freezedetect=n=-60dB:d=0.5,blackdetect=d=0.4:pix_th=0.06"]
    if has_audio:
        cmd += ["-map", "0:a:0", "-af",
                "silencedetect=n=-50dB:d=0.4,ebur128=peak=true"]
    run = subprocess.run(cmd + ["-f", "null", "-"], capture_output=True,
                         text=True, errors="replace")
    log = run.stderr
    clock = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe)
    total = (int(clock[1]) * 3600 + int(clock[2]) * 60 + float(clock[3])) if clock else 0.0
    size = re.search(r"Video:.*?\b(\d{3,5})x(\d{3,5})\b", probe)
    fps = re.search(r"([\d.]+) fps", probe)
    tail = log[log.rfind("Summary:"):] if "Summary:" in log else ""

    def number(pattern: str) -> float | None:
        hit = re.search(pattern, tail)
        return float(hit[1]) if hit else None

    return {
        "decoded": run.returncode == 0,
        "seconds": round(total, 2),
        "size": [int(size[1]), int(size[2])] if size else None,
        "fps": float(fps[1]) if fps else None,
        "has_audio": has_audio,
        "lufs": number(r"I:\s+(-?[\d.]+) LUFS"),
        "true_peak_db": number(r"Peak:\s+(-?[\d.]+) dBFS"),
        "silent": _spans(log, "silence", total),
        "frozen": _spans(log, "freeze", total),
        "black": [[float(a), float(b)] for a, b in
                  re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)],
    }


def machine_failures(m: dict[str, Any], lane: str) -> list[str]:
    rule = LANES[lane]
    out: list[str] = []
    if not m["decoded"]:
        out.append("full_decode_failed")
    lo, hi = rule["seconds"]
    if not lo <= m["seconds"] <= hi:
        out.append(f"length_{m['seconds']}s_outside_{lo}-{hi}s")
    if tuple(m["size"] or ()) != rule["size"]:
        out.append(f"size_{m['size']}_expected_{list(rule['size'])}")
    if not m["fps"] or m["fps"] < 23.9:
        out.append(f"fps_{m['fps']}_below_24")
    if not m["has_audio"]:
        out.append("no_audio_track")
    else:
        if m["lufs"] is None or not LOUDNESS[0] <= m["lufs"] <= LOUDNESS[1]:
            out.append(f"loudness_{m['lufs']}_outside_{LOUDNESS[0]}..{LOUDNESS[1]}")
        if m["true_peak_db"] is None or m["true_peak_db"] > MAX_TRUE_PEAK:
            out.append(f"true_peak_{m['true_peak_db']}_above_{MAX_TRUE_PEAK}")
    for key, limit in (("silent", rule["gap"]), ("frozen", rule["freeze"]), ("black", 1.0)):
        for a, b in m[key]:
            if b - a > limit:
                out.append(f"{key}_{a}-{b}s_over_{limit}s")
    return out


def review_failures(review: Any, sha256: str) -> list[str]:
    """The viewing record must be for this file and cover all five views."""
    if not isinstance(review, dict):
        return ["viewing_review_missing"]
    out: list[str] = []
    if review.get("video_sha256") != sha256:
        out.append("review_is_for_another_video")
    views = review.get("views") if isinstance(review.get("views"), dict) else {}
    for name in VIEWS:
        row = views.get(name) if isinstance(views.get(name), dict) else {}
        if len(str(row.get("finding") or "").strip()) < 20:
            out.append(f"view_{name}_has_no_finding")
        elif row.get("verdict") != "pass":
            out.append(f"view_{name}_not_passed")
    return out


def contact_sheet(video: Path, out: Path, seconds: float, columns: int = 6, rows: int = 5) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    rate = columns * rows / max(seconds, 0.1)
    subprocess.run([_ffmpeg(), "-v", "error", "-y", "-i", str(video), "-vf",
                    f"fps={rate:.6f},scale=324:-2,tile={columns}x{rows}",
                    "-frames:v", "1", str(out)], check=True)


def evaluate(video: Path, lane: str, review: Any = None) -> dict[str, Any]:
    digest = sha256_file(video)
    m = measure(video)
    machine = machine_failures(m, lane)
    viewing = review_failures(review, digest)
    if machine:
        verdict = "FAIL_MACHINE"
    elif viewing == ["viewing_review_missing"]:
        verdict = "VIEWING_REQUIRED"
    else:
        verdict = "FAIL_VIEWING" if viewing else "PASS"
    return {
        "schema": "AV_FULL_VIDEO_REVIEW_V1", "video": video.name, "lane": lane,
        "video_sha256": digest, "verdict": verdict, "ok": verdict == "PASS",
        "machine_failures": machine, "viewing_failures": viewing,
        "measured": m, "publish_authorized": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path)
    ap.add_argument("--lane", choices=sorted(LANES), required=True)
    ap.add_argument("--review", type=Path)
    ap.add_argument("--sheet", type=Path, help="write a 30-frame contact sheet")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if not args.video.is_file():
        ap.error(f"video not found: {args.video}")
    review = json.loads(args.review.read_text(encoding="utf-8")) if args.review else None
    report = evaluate(args.video, args.lane, review)
    if args.sheet:
        contact_sheet(args.video, args.sheet, report["measured"]["seconds"])
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
