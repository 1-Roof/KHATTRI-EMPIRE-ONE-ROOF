#!/usr/bin/env python3
"""IG-Memory-Flix 2.5D parallax clip maker -- free tools only (PIL + numpy + ffmpeg).

Turns a still frame into a 9:16 parallax clip: soft depth bands drift at
different speeds (bg slow -> fore fast) + slow zoom + bokeh + vignette.
No watermarks, no external assets, no network.

Usage:
  python3 scripts/ig_parallax_25d.py INPUT.png OUTPUT.mp4 [--seconds 5] [--seed 7]
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920  # 9:16 IG reels
FPS = 24
# soft depth bands: (centre frac, feather frac, depth 0..1)
BANDS = [(0.22, 0.42, 0.30), (0.52, 0.36, 0.62), (0.82, 0.40, 1.00)]


def center_fit(img: Image.Image) -> Image.Image:
    iw, ih = img.size
    ar_t = W / H
    if iw / ih > ar_t:
        nw = int(round(ih * ar_t))
        x0 = (iw - nw) // 2
        img = img.crop((x0, 0, x0 + nw, ih))
    else:
        nh = int(round(iw / ar_t))
        y0 = (ih - nh) // 2
        img = img.crop((0, y0, iw, y0 + nh))
    return img.resize((W, H), Image.LANCZOS)


def band_masks() -> list[np.ndarray]:
    yy = np.linspace(0.0, 1.0, H)[:, None]
    ms = []
    for c, f, _ in BANDS:
        m = np.clip(1.0 - np.abs(yy - c) / f, 0.0, 1.0) ** 1.15
        ms.append(np.repeat(m, W, axis=1).astype(np.float32))
    s = np.sum(np.stack(ms, axis=0), axis=0) + 1e-6
    return [m / s for m in ms]  # sum to 1 -> no ghosting on recombine


def warp(arr: np.ndarray, mask: np.ndarray, zoom: float, dx: float, dy: float):
    """Zoom about centre + translate one depth layer and its own mask."""
    nw, nh = int(round(W * zoom)), int(round(H * zoom))
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
    msk = Image.fromarray((mask * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
    canvas = Image.new("RGB", (W, H), (0, 0, 0))
    mc = Image.new("L", (W, H), 0)
    x = int(round((W - nw) / 2 + dx))
    y = int(round((H - nh) / 2 + dy))
    canvas.paste(img, (x, y))
    mc.paste(msk, (x, y))
    return (np.asarray(canvas).astype(np.float32),
            np.asarray(mc).astype(np.float32) / 255.0)


def vignette() -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
    v = 1.0 - 0.34 * np.clip(r - 0.34, 0, 1) ** 1.6
    return v[..., None].astype(np.float32)


def make_bokeh(seed: int):
    rng = np.random.default_rng(seed)
    return [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(14, 64),
             rng.uniform(0.35, 1.0), rng.uniform(10, 36), rng.uniform(0, 1))
            for _ in range(26)]


def render(input_path: str, output_path: str, seconds: float, seed: int) -> None:
    base = np.asarray(center_fit(Image.open(input_path).convert("RGB"))).astype(np.float32)
    masks = band_masks()
    layers = [base * m[..., None] for m in masks]
    vig = vignette()
    dots = make_bokeh(seed)
    n_frames = int(round(seconds * FPS))
    out_dir = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(out_dir, exist_ok=True)

    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"

    cmd = [ffmpeg, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", "18", "-preset", "medium", "-movflags", "+faststart",
           output_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    for i in range(n_frames):
        t = i / max(n_frames - 1, 1)  # 0..1
        z = 1.0 + 0.05 * t  # slow global zoom-in
        frame = np.zeros((H, W, 3), np.float32)
        weight = np.zeros((H, W, 1), np.float32)
        for (_, _, d), lay, m in zip(BANDS, layers, masks):
            zoom = z * (1.0 + 0.012 * d * (1 - t))  # fore starts a touch larger
            dx = math.sin(2 * math.pi * t) * 16.0 * d
            dy = -14.0 * d * t + math.sin(2 * math.pi * t + 1.2) * 5.0 * d
            warped, wm = warp(lay, m, zoom, dx, dy)
            frame += warped
            weight += wm[..., None]
        frame /= np.maximum(weight, 1e-4)
        frame *= vig

        # additive bokeh glow
        glow = Image.new("RGB", (W, H), (0, 0, 0))
        gd = ImageDraw.Draw(glow)
        tsec = t * seconds
        for (x, y, r, a, v, hue) in dots:
            yy = (y - v * tsec) % (H + 200) - 100
            col = (255, 205, 150) if hue < 0.6 else (170, 210, 255)
            k = a * 0.55
            gd.ellipse((x - r, yy - r, x + r, yy + r),
                       fill=tuple(int(c * k) for c in col))
        glow = glow.filter(ImageFilter.GaussianBlur(16))
        frame = np.clip(frame + np.asarray(glow).astype(np.float32), 0, 255)

        proc.stdin.write(frame.astype(np.uint8).tobytes())

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed")
    print(f"OK {output_path} {W}x{H} {n_frames}f {seconds}s @{FPS}fps seed={seed}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    render(args.input, args.output, args.seconds, args.seed)


if __name__ == "__main__":
    main()
