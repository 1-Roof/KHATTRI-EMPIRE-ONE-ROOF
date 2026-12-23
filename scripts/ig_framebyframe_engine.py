#!/usr/bin/env python3
"""IG frame-by-frame engine — hand-drawn keyframe animation + living environment.

Owner §9 (2026-12-19): evaluate expressive hand-drawn/frame-by-frame character
animation alongside 2.5D. This engine plays AI-drawn keyframe poses (each frame
is a DRAWN frame, never a photo) as limited-animation timing, with genuine
per-frame environment motion (animated rain streaks, drifting steam) so both
character AND environment move — slideshow and zoom-pan are banned and unused.

Usage:
  python3 -m scripts.ig_framebyframe_engine \
      --frames k1a.png kb1.png k2a.png kb2.png k3a.png \
      --holds 3 1 2 1 4 --loop-bounce \
      --out runtime/ig-memory-flix/series/out.mp4

The render is decode-verified before ANY success claim (background renders
corrupted once — owner rule).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FPS = 30
XFADE = 0.28  # seconds of dissolve at each pose change
SIZE = (1080, 1920)  # IG reels


def _load(path: Path) -> Image.Image:
    im = Image.open(path).convert("RGB")
    # cover-fit into 1080x1920
    tw, th = SIZE
    s = max(tw / im.width, th / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x = (im.width - tw) // 2
    y = (im.height - th) // 2
    return im.crop((x, y, x + tw, y + th))


class _Rain:
    """Persistent drops: each one keeps falling from frame to frame.

    The earlier version drew new random positions on every frame, which looked
    like flickering static instead of rain.
    """

    def __init__(self, rng: np.random.Generator, n: int = 170) -> None:
        self.xs = rng.integers(0, SIZE[0], n)
        self.ys = rng.integers(0, SIZE[1], n)
        self.lens = rng.integers(22, 90, n)
        self.alphas = rng.uniform(0.05, 0.16, n)
        self.speed = self.lens * 0.5 + 18  # longer (nearer) streaks fall faster

    def layer(self, t: int, strength: float = 1.0) -> np.ndarray:
        W, H = SIZE
        out = np.zeros((H, W), dtype=np.float32)
        for x, y, ln, a, v in zip(self.xs, self.ys, self.lens, self.alphas, self.speed):
            run = np.arange(ln)
            fall = y + t * v
            yy = (fall + run).astype(int) % H
            xx = (x + (fall + run) * 0.12).astype(int) % W
            out[yy, xx] = np.maximum(out[yy, xx], a * strength)
            if ln > 55:  # near drops are two pixels wide
                xx = (xx + 1) % W
                out[yy, xx] = np.maximum(out[yy, xx], a * strength * 0.7)
        return out


def _ripple(frame: np.ndarray, t: int, top: float, amount: float = 5.0) -> np.ndarray:
    """Moving water: rows below `top` (0..1) sway, growing towards the camera."""
    H, W = frame.shape[:2]
    y0 = int(H * top)
    if y0 >= H:
        return frame
    rows = np.arange(y0, H)
    depth = (rows - y0) / max(1, H - y0)
    shift = np.sin(rows / 11.0 - t * 0.28) * amount * depth
    xs = np.arange(W)
    lo = np.floor(shift).astype(int)
    frac = (shift - lo)[:, None, None]
    left = frame[rows[:, None], np.clip(xs[None, :] + lo[:, None], 0, W - 1)]
    right = frame[rows[:, None], np.clip(xs[None, :] + lo[:, None] + 1, 0, W - 1)]
    out = frame.copy()
    out[y0:] = left * (1 - frac) + right * frac
    return out


def _lamp(frame: np.ndarray, t: int, x: float, y: float) -> np.ndarray:
    """Soft lamp flicker around one bulb (fractions of the frame)."""
    H, W = frame.shape[:2]
    cx, cy, r = int(W * x), int(H * y), 330
    y0, y1, x0, x1 = max(0, cy - r), min(H, cy + r), max(0, cx - r), min(W, cx + r)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    glow = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 120.0 ** 2))
    k = 0.10 * (np.sin(t * 0.31) + 0.6 * np.sin(t * 0.83 + 1.0))
    frame[y0:y1, x0:x1] *= (1 + k * glow)[..., None]
    return np.clip(frame, 0, 255)


def _caption_layer(text: str, top: float = 0.20) -> np.ndarray:
    """RGBA caption inside the reels safe zone, wrapped to the frame width."""
    from PIL import ImageDraw, ImageFont

    im = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", 58)
    room = SIZE[0] - 220
    full = draw.textlength(text, font=font)
    count = int(full // room) + 1
    target = full / count  # balanced lines: no single word alone on the last row
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        width = draw.textlength(trial, font=font)
        if line and (width > room or (width > target * 1.12 and len(lines) < count - 1)):
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    y = int(SIZE[1] * top)
    for row in lines:
        x = (SIZE[0] - draw.textlength(row, font=font)) / 2
        draw.text((x, y), row, font=font, fill=(255, 246, 226, 255),
                  stroke_width=5, stroke_fill=(20, 14, 10, 210))
        y += 78
    return np.asarray(im, dtype=np.float32)


def _steam_sprite(size: int = 260) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    wave = np.sin(yy / 26.0 + xx / 34.0) * 26.0
    blob = np.exp(-(((xx - size / 2 - wave) / 34.0) ** 2)) * np.exp(-((yy / size - 0.15) ** 2) / 0.45)
    return np.clip(blob, 0, 1) * 0.16


def render(frames: list[Path], holds: list[float], bounce: bool, out: Path,
           scenes: list[dict] | None = None) -> None:
    """Render the poses. `scenes` optionally gives one dict per pose with
    caption, caption_top, xfade, rain, ripple_top, lamp [x, y] and steam [x, y]."""
    scenes = list(scenes or [{} for _ in frames])
    if not len(frames) == len(holds) == len(scenes):
        raise ValueError("frames, holds and scenes must have the same length")
    if bounce:
        frames = frames + frames[-2::-1]
        holds = holds + holds[-2::-1]
        scenes = scenes + scenes[-2::-1]
    cache = {p: np.asarray(_load(p), dtype=np.float32) for p in set(frames)}
    counts = [max(1, round(h * FPS)) for h in holds]
    total = sum(counts)
    rain = _Rain(np.random.default_rng(7))
    steam = _steam_sprite()

    def living(i: int, t: int) -> np.ndarray:
        sc = scenes[i]
        fr = cache[frames[i]].copy()
        if sc.get("ripple_top") is not None:
            fr = _ripple(fr, t, float(sc["ripple_top"]))
        if sc.get("lamp"):
            fr = _lamp(fr, t, *sc["lamp"])
        spot = sc.get("steam", [0.42, 0.47])
        if spot:
            h, w = steam.shape
            fade = 0.65 + 0.35 * np.sin(t * 0.09)
            sway = int(8 * np.sin(t * 0.06))
            y1 = int(SIZE[1] * spot[1])
            x0 = int(SIZE[0] * spot[0]) - w // 2 + sway
            y0, x1 = y1 - h, x0 + w
            if 0 <= y0 and 0 <= x0 and x1 <= SIZE[0]:
                # wisps travel upwards through a fixed envelope
                rise = np.roll(steam, -(t * 3) % h, axis=0)
                env = np.sin(np.linspace(0, np.pi, h))[:, None]
                sp = (rise * env * fade)[..., None]
                fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - sp) + 255.0 * sp
        streaks = rain.layer(t, float(sc.get("rain", 1.0)))[..., None]
        return fr * (1 - streaks) + 255.0 * streaks

    out.parent.mkdir(parents=True, exist_ok=True)
    silent = out.parent / f"_{out.stem}_silent.mp4"
    proc = subprocess.Popen(
        [_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-an",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    t = 0
    for i, hold in enumerate(counts):
        text = str(scenes[i].get("caption") or "")
        label = _caption_layer(text, float(scenes[i].get("caption_top", 0.20))) if text else None
        same_before = i > 0 and scenes[i - 1].get("caption") == text
        same_after = i + 1 < len(counts) and scenes[i + 1].get("caption") == text
        xf = min(hold - 1, round(float(scenes[i].get("xfade", XFADE)) * FPS))
        for k in range(hold):
            fr = living(i, t)
            # dissolve into the next pose at the end of the hold
            if i + 1 < len(counts) and k >= hold - xf:
                a = (k - (hold - xf) + 1) / (xf + 1)
                a = a * a * (3 - 2 * a)
                fr = fr * (1 - a) + living(i + 1, t) * a
            if label is not None:
                fade = min(1.0, 1.0 if same_before else (k + 1) / 10,
                           1.0 if same_after else (hold - k) / 10)
                al = label[..., 3:] / 255.0 * fade
                fr = fr * (1 - al) + label[..., :3] * al
            proc.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())
            t += 1
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("frame encode failed")

    # audio bed: soft piano (existing finisher) + procedural rain hiss
    from scripts.ig_reel_finisher import make_bed  # noqa: WPS433

    dur = total / FPS
    bed = make_bed(dur, "soft_piano_lofi")
    rain_wav = out.parent / "_rain.wav"
    _synth_rain(rain_wav, dur)

    ff = _ffmpeg()
    # Optional in-scene dialogue ("voice": "d1.mp3" on a scene): a character
    # speaks inside the scene over a ducked music bed, starting a few frames
    # after the pose lands. Scenes without it keep the plain bed+rain mix.
    voices: list[tuple[int, Path]] = []
    starts = [0]
    for c in counts:
        starts.append(starts[-1] + c)
    for i, sc in enumerate(scenes):
        if sc.get("voice"):
            clip = frames[i].parent / str(sc["voice"])
            if not clip.is_file():
                raise RuntimeError(f"dialogue clip missing: {clip}")
            voices.append((starts[i] + 8, clip))
    mix_wav: Path | None = None
    mix2_wav: Path | None = None
    if voices:
        parts = ["[0:a]volume=0.8[bed]", "[1:a]volume=0.45[rain]"]
        labels = ["[bed]", "[rain]"]
        for n, (start_frame, _clip) in enumerate(voices):
            ms = round(start_frame * 1000 / FPS)
            parts.append(
                f"[{n + 2}:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"adelay={ms}|{ms},volume=1.3[v{n}]"
            )
            labels.append(f"[v{n}]")
        weights = " ".join(["1"] * len(labels))
        mix_filt = ";".join(parts + [
            f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:"
            f"weights={weights}:normalize=0[a]"
        ])
        mix_wav = out.parent / f"_{out.stem}_mix.wav"
        mix_cmd = [ff, "-y"]
        for src in [bed, rain_wav] + [c for _s, c in voices]:
            mix_cmd += ["-i", str(src)]
        mix_cmd += ["-filter_complex", mix_filt, "-map", "[a]",
                    "-ar", "48000", "-ac", "2", str(mix_wav)]
        made = subprocess.run(mix_cmd, capture_output=True, timeout=900)
        if made.returncode != 0:
            raise RuntimeError(made.stderr.decode()[-600:])
        # Measure this exact mix with ebur128 (the same meter the A/V gate
        # uses), then apply one steady makeup gain into a peak limiter.
        # Loudnorm's own target lands low when dialogue is sparse in a long
        # quiet bed (measured -18.4 and -16.7 LUFS against a -14 target),
        # so guessing from its offset is not reliable here.
        probe = subprocess.run(
            [ff, "-i", str(mix_wav), "-af", "ebur128=peak=true",
             "-f", "null", "-"],
            capture_output=True, timeout=900)
        tail = probe.stderr.decode("utf-8", "replace")
        tail = tail[tail.rfind("Summary:"):] if "Summary:" in tail else ""
        mi = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
        if mi is None or float(mi.group(1)) <= -60:
            raise RuntimeError("dialogue mix measured silent; refusing to guess loudness")
        gain = -13.5 - float(mi.group(1))
        mix2_wav = out.parent / f"_{out.stem}_mix2.wav"
        stage = subprocess.run(
            [ff, "-y", "-i", str(mix_wav),
             "-af", f"volume={gain:.2f}dB,alimiter=limit=0.78:level=false",
             "-ar", "48000", "-ac", "2", str(mix2_wav)],
            capture_output=True, timeout=900)
        if stage.returncode != 0:
            raise RuntimeError(stage.stderr.decode()[-600:])
        # The limiter eats some loudness on peaky dialogue; measure once
        # more and top up so the finished reel lands on target.
        probe2 = subprocess.run(
            [ff, "-i", str(mix2_wav), "-af", "ebur128=peak=true",
             "-f", "null", "-"],
            capture_output=True, timeout=900)
        tail2 = probe2.stderr.decode("utf-8", "replace")
        tail2 = tail2[tail2.rfind("Summary:"):] if "Summary:" in tail2 else ""
        mi2 = re.search(r"I:\s+(-?[\d.]+) LUFS", tail2)
        gain2 = -13.5 - float(mi2.group(1)) if mi2 else 0.0
        filt = f"[1:a]volume={gain2:.2f}dB,alimiter=limit=0.78:level=false[a]"
        cmd = [ff, "-y", "-i", str(silent), "-i", str(mix2_wav),
               "-filter_complex", filt]
    else:
        filt = ("[1:a][2:a]amix=inputs=2:duration=longest:weights=1 1:"
                "normalize=0,loudnorm=I=-14:TP=-1.2:LRA=11[a]")
        cmd = [ff, "-y"]
        for src in [silent, bed, rain_wav]:
            cmd += ["-i", str(src)]
        cmd += ["-filter_complex", filt]
    cmd += [
        "-map", "0:v", "-map", "[a]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-t", f"{dur:.3f}", str(out),
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=900)
    if mix_wav is not None:
        mix_wav.unlink(missing_ok=True)
    if mix2_wav is not None:
        mix2_wav.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode()[-600:])
    silent.unlink(missing_ok=True)
    rain_wav.unlink(missing_ok=True)
    _decode_verify(out)


def _synth_rain(path: Path, dur: float) -> None:
    """Quiet rain: a soft wash that swells slowly, plus separate drops.

    Plain filtered noise at full level covered the piano completely.
    """
    import wave

    from scipy.signal import butter, sosfilt

    sr = 48000
    n = int(sr * dur)
    rng = np.random.default_rng(11)
    wash = sosfilt(butter(2, [350, 5200], "band", fs=sr, output="sos"), rng.normal(0, 1, n))
    wash /= np.sqrt(np.mean(wash ** 2)) + 1e-9
    clock = np.arange(n) / sr
    swell = 0.8 + 0.2 * np.sin(2 * np.pi * clock / 6.5)
    out = 0.010 * wash * swell
    grain = np.exp(-np.arange(int(sr * 0.03)) / (sr * 0.005))
    ring = np.arange(grain.size) / sr
    for start in rng.integers(0, max(1, n - grain.size), int(dur * 14)):
        pitch = rng.uniform(900, 3200)
        out[start:start + grain.size] += (rng.uniform(0.004, 0.022)
                                          * grain * np.sin(2 * np.pi * pitch * ring))
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(sr)
        fh.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _decode_verify(out: Path) -> None:
    ff = _ffmpeg()
    probe = subprocess.run([ff, "-v", "error", "-i", str(out), "-f", "null", "-"],
                           capture_output=True, timeout=300)
    if probe.returncode != 0 or out.stat().st_size < 50_000:
        raise RuntimeError("DECODE_VERIFY_FAILED: " + probe.stderr.decode()[-300:])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--frames", nargs="+", default=[])
    ap.add_argument("--holds", nargs="+", type=float, default=[])
    ap.add_argument("--scenes", help="JSON list, one dict per pose: frame, hold, "
                    "caption, caption_top, xfade, rain, ripple_top, lamp, steam")
    ap.add_argument("--loop-bounce", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    frames, holds, scenes = [Path(f) for f in args.frames], list(args.holds), None
    if args.scenes:
        spec = Path(args.scenes)
        scenes = json.loads(spec.read_text(encoding="utf-8"))
        frames = [spec.parent / s["frame"] for s in scenes]
        holds = [float(s["hold"]) for s in scenes]
    if not frames:
        ap.error("give --frames/--holds or --scenes")
    for f in frames:
        if not f.is_file():
            print(f"missing frame: {f}", file=sys.stderr)
            return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    render(frames, holds, args.loop_bounce, out, scenes)
    print(f"OK decode-verified: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
