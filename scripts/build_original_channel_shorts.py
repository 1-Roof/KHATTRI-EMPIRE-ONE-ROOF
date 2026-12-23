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


def paint(shot_i: int, kind: str, t: float, local_p: float, headline: str,
          caption: str, brand: str, accent: tuple[int, int, int],
          cool: tuple[int, int, int]) -> bytes:
    """Original procedural 2.5D plate + in-scene motion + safe captions."""
    img = Image.new("RGB", (W, H), (10, 13, 24))
    d = ImageDraw.Draw(img)
    # Vertical sky/room gradient
    for y in range(0, H, 8):
        u = y / H
        col = tuple(int(cool[k] * (1 - u) + (8, 10, 18)[k] * u) for k in range(3))
        d.rectangle((0, y, W, y + 8), fill=col)
    if kind.startswith("bus"):
        # Bus window frame + dusk fields + warm interior practical
        d.rectangle((90, 340, W - 90, 1260), outline=(190, 145, 92), width=22)
        for y in range(360, 1240, 10):
            u = (y - 360) / 880
            sky = (int(220 - 90 * u), int(140 - 60 * u), int(95 - 20 * u))
            d.rectangle((110, y, W - 110, y + 10), fill=sky)
        # Passing horizon lights (in-scene motion, no camera move)
        for j in range(14):
            x = int((W + 200) - ((t * 130 + j * 137) % (W + 300)))
            d.ellipse((x, 1010 - (j % 3) * 45, x + 9, 1019 - (j % 3) * 45),
                      fill=(255, 205, 120))
        if kind == "bus_two":
            d.ellipse((250, 900, 490, 1140), fill=(40, 55, 78), outline=accent, width=6)
            d.ellipse((590, 880, 830, 1120), fill=(52, 68, 92), outline=accent, width=6)
        else:
            d.ellipse((430, 830, 650, 1050), fill=(36, 48, 70), outline=accent, width=6)
            if kind == "bus_stop":
                d.rectangle((650, 1120, 900, 1180), fill=(26, 32, 48))
        d.rounded_rectangle((120, 1280, W - 120, 1380), radius=20, fill=(28, 34, 50))
    elif kind == "city_night":
        for j in range(8):
            bx = 70 + j * 125
            bh = 260 + (j * 97) % 340
            d.rectangle((bx, 1200 - bh, bx + 105, 1200), fill=(22, 30, 48))
            for wy in range(1220 - bh, 1180, 55):
                for wx in range(bx + 18, bx + 90, 32):
                    if (j + wy // 55 + wx // 32) % 3 == 0:
                        glow = 160 + int(50 * math.sin(t * 2 + wx))
                        d.rectangle((wx, wy, wx + 12, wy + 20), fill=(glow, int(glow * 0.75), 90))
        d.ellipse((780, 320, 920, 460), fill=(235, 225, 190))
    elif kind == "phone_warm":
        cx, cy = W // 2, 920
        d.rounded_rectangle((cx - 150, cy - 270, cx + 150, cy + 270), radius=42,
                            fill=(22, 26, 40), outline=accent, width=8)
        d.rounded_rectangle((cx - 120, cy - 220, cx + 120, cy + 210), radius=20, fill=(235, 210, 165))
        d.ellipse((cx - 55, cy - 70, cx + 55, cy + 40), fill=(60, 70, 95))
    elif kind == "board":
        d.rounded_rectangle((110, 360, W - 110, 1320), radius=18,
                            fill=(38, 44, 58), outline=(185, 150, 95), width=14)
        for row in range(5):
            y = 460 + row * 145
            d.line((180, y, W - 180, y), fill=(150, 145, 135), width=5)
            d.rectangle((190, y + 22, 500 + (row % 2) * 120, y + 48), fill=(195, 185, 160))
        d.ellipse((690, 1060, 830, 1200), fill=(158, 92, 58), outline=(235, 180, 110), width=8)
        d.line((700, 980, 830, 1070), fill=(120, 200, 140), width=16)
    elif kind == "table":
        d.polygon([(80, 1100), (W - 80, 1100), (W, H), (0, H)], fill=(58, 46, 38))
        for j in range(3):
            x = 220 + j * 320
            d.rounded_rectangle((x, 720, x + 220, 900), radius=12,
                                fill=(225, 214, 190), outline=(120, 110, 95), width=4)
        d.ellipse((470, 560, 610, 700), fill=(70, 84, 108), outline=accent, width=6)
    elif kind == "pot":
        d.polygon([(0, 1180), (W, 1180), (W, H), (0, H)], fill=(66, 54, 44))
        d.polygon([(430, 820), (680, 790), (650, 1180), (460, 1180)],
                  fill=(172, 98, 62), outline=(235, 180, 110), width=8)
        d.line((520, 820, 560, 620), fill=(120, 195, 135), width=18)
        d.line((590, 810, 700, 660), fill=(105, 175, 125), width=14)
    else:  # question
        for i in range(6):
            a = int((t * 40 + i * 60) % 360)
            d.ellipse((100 + i * 150, 500 + int(80 * math.sin(math.radians(a))),
                       130 + i * 150, 530 + int(80 * math.sin(math.radians(a)))), fill=accent)

    # In-scene drifting motes / rain (guarantees genuine per-frame motion)
    for j in range(36):
        x = int((j * 197 + t * (40 + (j % 5) * 18)) % W)
        y = int((j * 271 + t * (60 + (j % 7) * 22)) % 1500)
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
