#!/usr/bin/env python3
"""Build original, non-publishable IG and FB vertical shorts (24fps + real audio).

Owner 2026-12-23: "Har channel parallel, reference dekh-sun seekho, khud ka
banao. Bars, gates, tiers, premium gate har cheez par lagao. Publish band rakho."

- IG: "THE WINDOW SEAT" (own daily draft, Memory Flix identity, dusk bus window)
- FB: "MINUTES ITEM 3" (own society notice-board cut, distinct from CH2 video)

Original procedural 2.5D painted frames + in-scene motion only (no Ken Burns /
keyframe zoom-pan, owner ban). Own-synth bed + session studio narration. Never
overwrites committed canon, never touches cloud storage, never publishes.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 1080, 1920, 24

IG_SHOTS = [
    ("THE WINDOW SEAT", "Nobody fights you for the window seat anymore.", "bus_dusk"),
    ("TWO KIDS, ONE SEAT", "You used to push each other for it.", "bus_two"),
    ("HE LET YOU WIN", "He always gave up just before the last stop.", "bus_stop"),
    ("DIFFERENT CITIES", "Now you live in different cities.", "city_night"),
    ("CALL HIM", "He would still let you win.", "phone_warm"),
    ("SAVE THIS", "Save this for someone you used to fight with.", "bus_dusk"),
]
FB_SHOTS = [
    ("MINUTES ITEM 3", "Item three: one crooked flower pot on the society notice board.", "board"),
    ("ONE RULE", "The committee has passed a rule about symmetry.", "table"),
    ("NOBODY SIGNED", "Nobody wrote down who moved it, or why.", "pot"),
    ("THIS MORNING", "The pot is still there this morning.", "board"),
    ("YOUR CALL", "Would you sign the minutes?", "question"),
]


def ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return "ffmpeg"


def font(size: int):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)


F_HEAD = font(64)
F_BODY = font(52)
F_SMALL = font(30)


def split_windows(speech_wav: Path, n_shots: int) -> list[tuple[float, float]]:
    with wave.open(str(speech_wav), "rb") as wf:
        total = wf.getnframes() / float(wf.getframerate() or 48000)
    ff = ffmpeg()
    r = subprocess.run([ff, "-hide_banner", "-i", str(speech_wav),
                        "-af", "silencedetect=n=-38dB:d=0.16", "-f", "null", "-"],
                       capture_output=True, text=True)
    cuts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    cuts = [0.0] + sorted(c for c in cuts if 0.8 < c < total - 0.8) + [total]
    if len(cuts) - 1 < n_shots:
        return [(i * total / n_shots, (i + 1) * total / n_shots) for i in range(n_shots)]
    # Pick n_shots-1 interior cuts closest to equal phrase spacing.
    targets = [total * i / n_shots for i in range(1, n_shots)]
    interior = cuts[1:-1]
    chosen: list[float] = []
    for t in targets:
        if interior:
            best = min(interior, key=lambda c: abs(c - t))
            if best not in chosen:
                chosen.append(best)
    chosen = sorted(chosen)
    while len(chosen) < n_shots - 1:
        t = (len(chosen) + 1) * total / n_shots
        chosen.append(min(t, total - 0.5))
        chosen = sorted(set(chosen))
    bounds = [0.0] + chosen[:n_shots - 1] + [total]
    return [(bounds[i], bounds[i + 1]) for i in range(n_shots)]


def _glow(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int,
          color: tuple[int, int, int], steps: int = 7) -> None:
    """Soft painterly practical-light halo (no photographic asset)."""
    for s in range(steps, 0, -1):
        rr = int(r * s / steps)
        k = 0.08 + 0.1 * (steps - s) / steps
        c = tuple(min(255, int(color[i] * k + (12, 14, 24)[i] * (1 - k))) for i in range(3))
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=c)


def _figure(d: ImageDraw.ImageDraw, cx: int, cy: int, scale: float,
            coat: tuple[int, int, int], hair: tuple[int, int, int],
            accent: tuple[int, int, int], facing: int = 1) -> None:
    """Original 2.5D silhouetted figure: hair, neck, shoulders, rim light."""
    s = scale
    d.ellipse((cx - 86 * s, cy - 110 * s, cx + 86 * s, cy + 62 * s), fill=hair)
    d.ellipse((cx - 68 * s + 8 * facing * s, cy - 82 * s,
               cx + 68 * s + 8 * facing * s, cy + 66 * s), fill=(214, 168, 132))
    d.pieslice((cx - 78 * s, cy - 118 * s, cx + 78 * s, cy + 20 * s), 180, 360, fill=hair)
    d.ellipse((cx + 14 * facing * s - 7 * s, cy - 18 * s,
               cx + 14 * facing * s + 7 * s, cy - 4 * s), fill=(30, 32, 42))
    d.rectangle((cx - 24 * s, cy + 48 * s, cx + 24 * s, cy + 118 * s), fill=(196, 150, 118))
    d.pieslice((cx - 150 * s, cy + 82 * s, cx + 150 * s, cy + 370 * s), 180, 360, fill=coat)
    d.arc((cx - 148 * s, cy + 82 * s, cx + 148 * s, cy + 370 * s), 185, 330, fill=accent, width=max(3, int(7 * s)))


def paint(shot_i: int, kind: str, t: float, local_p: float, headline: str,
          caption: str, brand: str, accent: tuple[int, int, int],
          cool: tuple[int, int, int]) -> bytes:
    """Original painterly 2.5D plate + in-scene motion + safe captions."""
    img = Image.new("RGB", (W, H), (10, 13, 24))
    d = ImageDraw.Draw(img)
    for y in range(0, H, 6):
        u = y / H
        col = tuple(int(cool[k] * (1 - u) + (10, 12, 20)[k] * u) for k in range(3))
        d.rectangle((0, y, W, y + 6), fill=col)
    if kind.startswith("bus"):
        _glow(d, 820, 430, 260, (250, 170, 96))
        d.rounded_rectangle((80, 330, W - 80, 1260), radius=30,
                            fill=(26, 30, 46), outline=(196, 150, 96), width=22)
        for y in range(355, 1235, 6):
            u = (y - 355) / 880
            sky = (int(232 - 105 * u), int(152 - 72 * u), int(98 - 24 * u))
            d.rectangle((104, y, W - 104, y + 6), fill=sky)
        # Distant hills + passing roadside lamps (in-scene motion)
        d.polygon([(104, 1040), (290, 950), (520, 1030), (760, 940), (976, 1020), (976, 1235), (104, 1235)],
                  fill=(78, 62, 74))
        for j in range(12):
            x = int((W + 180) - ((t * 145 + j * 151) % (W + 320)))
            d.line((x, 880, x, 1080), fill=(60, 52, 58), width=5)
            d.ellipse((x - 9, 862, x + 9, 880), fill=(255, 214, 140))
        if kind == "bus_two":
            _figure(d, 330, 900, 1.05, (42, 74, 106), (26, 24, 30), accent, 1)
            _figure(d, 740, 890, 1.0, (86, 58, 72), (34, 26, 28), accent, -1)
        else:
            _figure(d, 540, 870, 1.15, (42, 74, 106), (26, 24, 30), accent, 1)
            if kind == "bus_stop":
                d.rounded_rectangle((700, 1130, 940, 1190), radius=10, fill=(30, 36, 52))
        d.polygon([(0, 1260), (W, 1260), (W, 1390), (0, 1390)], fill=(28, 34, 50))
        d.line((0, 1260, W, 1260), fill=(190, 145, 92), width=6)
    elif kind == "city_night":
        _glow(d, 840, 380, 230, (230, 220, 180))
        d.ellipse((790, 330, 890, 430), fill=(238, 230, 196))
        for layer, shade in ((0, (32, 42, 66)), (1, (20, 28, 46))):
            for j in range(9):
                bx = -30 + j * 135 + layer * 55
                bh = (220 + (j * 97 + layer * 61) % 360) - layer * 40
                d.rectangle((bx, 1230 - bh, bx + 115, 1230), fill=shade)
                for wy in range(1250 - bh, 1190, 52):
                    for wx in range(bx + 16, bx + 100, 30):
                        if (j + wy // 52 + wx // 30 + layer) % 3 == 0:
                            glow = 155 + int(55 * math.sin(t * 2 + wx))
                            d.rectangle((wx, wy, wx + 12, wy + 20), fill=(glow, int(glow * 0.75), 92))
        d.rectangle((0, 1230, W, 1390), fill=(16, 22, 36))
    elif kind == "phone_warm":
        cx, cy = W // 2, 900
        _glow(d, cx, cy, 330, (240, 190, 120))
        d.rounded_rectangle((cx - 160, cy - 290, cx + 160, cy + 290), radius=48,
                            fill=(18, 22, 36), outline=(205, 165, 105), width=10)
        d.rounded_rectangle((cx - 128, cy - 240, cx + 128, cy + 230), radius=22, fill=(232, 204, 158))
        _figure(d, cx, cy - 10, 0.72, (48, 76, 104), (28, 24, 28), accent, 1)
        d.pieslice((cx - 140, cy + 260, cx + 140, cy + 450), 180, 360, fill=(206, 158, 122))
    elif kind == "board":
        _glow(d, 800, 460, 240, (210, 170, 110))
        d.rounded_rectangle((96, 350, W - 96, 1320), radius=20,
                            fill=(54, 52, 54), outline=(190, 148, 92), width=18)
        for row in range(5):
            y = 430 + row * 165
            d.polygon([(160, y), (690 + (row % 2) * 90, y - 8),
                       (690 + (row % 2) * 90, y + 110), (160, y + 116)], fill=(222, 212, 190))
            d.ellipse((410, y + 2, 430, y + 22), fill=(170, 70, 58))
            d.line((195, y + 40, 590 + (row % 2) * 70, y + 36), fill=(96, 92, 92), width=7)
            d.line((195, y + 70, 480 + (row % 3) * 90, y + 66), fill=(120, 114, 110), width=6)
        d.ellipse((690, 1070, 840, 1220), fill=(162, 92, 58), outline=(235, 180, 110), width=8)
        d.line((715, 980, 845, 1075), fill=(120, 200, 140), width=16)
    elif kind == "table":
        d.polygon([(0, 1140), (W, 1140), (W, H), (0, H)], fill=(68, 52, 42))
        for j in range(3):
            x = 180 + j * 310
            d.rounded_rectangle((x, 700, x + 230, 900), radius=12,
                                fill=(226, 216, 192), outline=(130, 118, 100), width=5)
            d.line((x + 26, 750, x + 190, 750), fill=(110, 104, 98), width=6)
            d.line((x + 26, 790, x + 150, 790), fill=(130, 124, 116), width=5)
        _figure(d, 540, 560, 0.95, (52, 72, 96), (28, 26, 30), accent, 1)
    elif kind == "pot":
        _glow(d, 560, 700, 260, (190, 150, 100))
        d.polygon([(0, 1180), (W, 1180), (W, H), (0, H)], fill=(66, 54, 44))
        d.ellipse((420, 1170, 700, 1210), fill=(36, 30, 28))
        d.polygon([(430, 820), (680, 790), (650, 1180), (460, 1180)],
                  fill=(172, 98, 62), outline=(235, 180, 110), width=8)
        for dx, dy in ((0, -220), (60, -170), (-55, -140)):
            d.line((545 + dx // 3, 820, 545 + dx, 820 + dy), fill=(110, 185, 128), width=14)
            d.ellipse((525 + dx, 790 + dy, 585 + dx, 835 + dy), fill=(126, 204, 142))
    else:  # question
        for i in range(8):
            a = int((t * 40 + i * 45) % 360)
            y = 560 + int(110 * math.sin(math.radians(a)))
            _glow(d, 110 + i * 120, y, 32, accent, 3)
            d.ellipse((100 + i * 120, y - 12, 124 + i * 120, y + 12), fill=accent)

    # In-scene drifting motes / rain (guarantees genuine per-frame motion)
    for j in range(48):
        x = int((j * 197 + t * (45 + (j % 5) * 19)) % W)
        y = int((j * 271 + t * (65 + (j % 7) * 24)) % 1450)
        r = 2 + (j % 3)
        d.ellipse((x, y, x + r, y + r), fill=(190, 195, 210) if j % 2 else accent)

    # Dark scrims for subtitle legibility
    d.rectangle((0, 0, W, 260), fill=(8, 10, 18))
    d.rectangle((0, 1400, W, H), fill=(8, 10, 18))
    d.text((70, 70), brand, font=F_SMALL, fill=(140, 205, 240))
    d.text((70, 135), headline, font=F_HEAD, fill=(245, 245, 240))
    d.line((70, 240, 70 + int(180 * local_p), 240), fill=accent, width=8)

    words = caption.split()
    shown = max(1, min(len(words), int(local_p * len(words)) + 1))
    line1, line2 = " ".join(words[:shown]), ""
    if len(line1) > 34:
        cut = line1.rfind(" ", 0, 34)
        line1, line2 = line1[:cut], line1[cut + 1:]
    d.text((70, 1500), line1, font=F_BODY, fill=(250, 250, 245))
    d.text((70, 1580), line2, font=F_BODY, fill=accent)
    d.text((70, 1790), "ORIGINAL CRAFT  •  REVIEW COPY  •  NOT PUBLISHED", font=F_SMALL, fill=(165, 170, 180))
    return img.tobytes()


def build(channel: str, speech_mp3: Path, shots: list[tuple[str, str, str]],
          brand: str, accent: tuple[int, int, int], cool: tuple[int, int, int],
          out: Path, crf: int = 28) -> dict:
    if out.is_relative_to((ROOT / "ch3/production/rendered").resolve()):
        raise RuntimeError("refuse to write to ch3/production/rendered")
    ff = ffmpeg()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / "build"
    work.mkdir(parents=True, exist_ok=True)
    speech_wav = work / "speech.wav"
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(speech_mp3),
                    "-ar", "48000", "-ac", "2", "-af", "apad=pad_dur=0.4", str(speech_wav)], check=True)
    windows = split_windows(speech_wav, len(shots))
    total = windows[-1][1]
    # Original synthetic bed: brown noise + low sine, no downloaded music
    bed = work / "bed.wav"
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=0.02:sample_rate=48000:duration={total:.2f}",
                    "-f", "lavfi", "-i", f"sine=frequency=110:sample_rate=48000:duration={total:.2f}",
                    "-filter_complex", "[0:a]lowpass=f=280,volume=0.35[n];[1:a]volume=0.03[s];[n][s]amix=inputs=2[a]",
                    "-map", "[a]", "-ar", "48000", "-ac", "2", str(bed)], check=True)
    master = work / "master.wav"
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(speech_wav), "-i", str(bed),
                    "-filter_complex",
                    "[0:a]loudnorm=I=-14:TP=-1.8:LRA=9[v];[1:a]volume=0.22[b];"
                    "[v][b]amix=inputs=2:duration=first:normalize=0,"
                    "alimiter=limit=0.72:attack=1:release=50:level=false[a]",
                    "-map", "[a]", "-ar", "48000", "-ac", "2", str(master)], check=True)

    n_frames = int(round(total * FPS))
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{W}x{H}",
           "-framerate", str(FPS), "-i", "-", "-i", str(master),
           "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-profile:v", "high",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", "-shortest", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for i in range(n_frames):
        t = i / FPS
        s_idx = len(windows) - 1
        for idx, (_, t1) in enumerate(windows):
            if t < t1:
                s_idx = idx
                break
        t0, t1 = windows[s_idx]
        headline, caption, kind = shots[s_idx]
        proc.stdin.write(paint(s_idx, kind, t, (t - t0) / max(t1 - t0, 0.01),
                               headline, caption, brand, accent, cool))
    proc.stdin.close()
    if proc.wait() != 0 or not out.is_file():
        raise RuntimeError(f"{channel} encode failed")
    import hashlib
    return {"ok": True, "channel": channel, "out": out.relative_to(ROOT).as_posix(),
            "sha256": hashlib.sha256(out.read_bytes()).hexdigest(), "bytes": out.stat().st_size,
            "seconds": round(total, 2), "windows": [[round(a, 2), round(b, 2)] for a, b in windows],
            "shots": len(shots), "publish_authorized": False}


def main() -> int:
    results = [
        build("instagram", ROOT / "runtime/ig-av-fix/narration/ig-full.mp3", IG_SHOTS,
              "MEMORY FLIX", (245, 185, 110), (58, 66, 104),
              ROOT / "runtime/ig-av-fix/IG-DAILY-LATEST-GATE-FIXED.mp4"),
        build("facebook", ROOT / "runtime/fb-av-fix/narration/fb-full.mp3", FB_SHOTS,
              "SOCIETY DESK", (110, 205, 160), (44, 66, 88),
              ROOT / "runtime/fb-av-fix/FB-DAILY-LATEST-ORIGINAL.mp4"),
    ]
    print(json.dumps({"ok": True, "candidates": results,
                      "truth": "Original procedural 2.5D shorts with own-synth bed and studio narration; no reference frames/songs copied; no zoom-pan; non-publishable review copies; canonical originals untouched."}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
