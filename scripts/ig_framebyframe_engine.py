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


def _rain_layer(rng: np.random.Generator, t: int, n: int = 170) -> np.ndarray:
    """Vectorised rain streak layer (H, W, alpha 0..1), moving per frame."""
    H, W = SIZE[1], SIZE[0]
    layer = np.zeros((H, W), dtype=np.float32)
    xs = rng.integers(0, W, n)
    ys = (rng.integers(0, H, n) + t * 26) % H
    lens = rng.integers(22, 90, n)
    alphas = rng.uniform(0.05, 0.16, n)
    for x, y, ln, a in zip(xs, ys, lens, alphas):
        yy = (y + np.arange(ln)) % H
        xx = (x + (np.arange(ln) * 0.12).astype(int)) % W
        layer[yy, xx] = np.maximum(layer[yy, xx], a)
    return layer


def _steam_sprite(size: int = 260) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    wave = np.sin(yy / 26.0 + xx / 34.0) * 26.0
    blob = np.exp(-(((xx - size / 2 - wave) / 34.0) ** 2)) * np.exp(-((yy / size - 0.15) ** 2) / 0.45)
    return np.clip(blob, 0, 1) * 0.16


def render(frames: list[Path], holds: list[float], bounce: bool, out: Path) -> None:
    poses = [_load(p) for p in frames]
    # timeline: [(pose_idx, hold_frames)]
    timeline: list[tuple[int, int]] = []
    order = list(range(len(poses)))
    if bounce:
        order = order + order[-2::-1]
        holds = holds + holds[-2::-1]
    for idx, hold in zip(order, holds):
        timeline.append((idx, max(1, round(hold * FPS))))
    total = sum(h[1] for h in timeline)
    xf = round(XFADE * FPS)

    rng = np.random.default_rng(7)
    steam = _steam_sprite()
    out_dir = out.parent / "_ff_frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()

    t = 0
    for seg_i, (idx, hold) in enumerate(timeline):
        base = np.asarray(poses[idx], dtype=np.float32)
        nxt = np.asarray(poses[timeline[(seg_i + 1) % len(timeline)][0]], dtype=np.float32)
        for k in range(hold):
            fr = base.copy()
            # pose dissolve into the next pose at the end of the hold
            if k >= hold - xf and xf > 0:
                a = (k - (hold - xf) + 1) / (xf + 1)
                fr = fr * (1 - a) + nxt * a
            # living environment: rain + steam (real per-frame motion)
            rain = _rain_layer(rng, t)
            fr = fr * (1 - rain[..., None]) + 255.0 * rain[..., None]
            sy = int(SIZE[1] * 0.47 - (t * 3) % 260)
            sx = int(SIZE[0] * 0.42)
            h, w = steam.shape
            y0, y1 = max(0, sy), min(SIZE[1], sy + h)
            x0, x1 = max(0, sx), min(SIZE[0], sx + w)
            if y1 > y0 and x1 > x0:
                sp = steam[: y1 - y0, : x1 - x0]
                fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - sp[..., None]) + 255.0 * sp[..., None]
            Image.fromarray(fr.astype(np.uint8)).save(out_dir / f"f_{t:05d}.png")
            t += 1

    # audio bed: soft piano (existing finisher) + procedural rain hiss
    from scripts.ig_reel_finisher import make_bed  # noqa: WPS433

    dur = total / FPS
    bed = make_bed(dur, "soft_piano")
    rain_wav = out.parent / "_rain.wav"
    _synth_rain(rain_wav, dur)

    ff = _ffmpeg()
    mix = f"amix=inputs=2:duration=longest:weights=1 0.5,loudnorm=I=-14:TP=-1.2:LRA=11"
    cmd = [
        ff, "-y",
        "-framerate", str(FPS), "-i", str(out_dir / "f_%05d.png"),
        "-i", str(bed), "-i", str(rain_wav),
        "-filter_complex", f"[1:a][2:a]{mix}[a]",
        "-map", "0:v", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-t", f"{dur:.3f}", str(out),
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=900)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode()[-600:])
    _decode_verify(out)


def _synth_rain(path: Path, dur: float) -> None:
    sr = 48000
    n = int(sr * dur)
    rng = np.random.default_rng(11)
    noise = rng.normal(0, 0.16, n).astype(np.float32)
    # cheap lowpass: moving average -> rain-like hiss
    k = 24
    kernel = np.ones(k, dtype=np.float32) / k
    noise = np.convolve(noise, kernel, mode="same")
    ff = _ffmpeg()
    raw = path.with_suffix(".f32")
    raw.write_bytes(noise.tobytes())
    subprocess.run([ff, "-y", "-f", "f32le", "-ar", str(sr), "-ac", "1",
                    "-i", str(raw), str(path)], capture_output=True, timeout=120)
    raw.unlink(missing_ok=True)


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
    ap.add_argument("--frames", nargs="+", required=True)
    ap.add_argument("--holds", nargs="+", type=float, required=True)
    ap.add_argument("--loop-bounce", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    frames = [Path(f) for f in args.frames]
    for f in frames:
        if not f.is_file():
            print(f"missing frame: {f}", file=sys.stderr)
            return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    render(frames, list(args.holds), args.loop_bounce, out)
    print(f"OK decode-verified: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
