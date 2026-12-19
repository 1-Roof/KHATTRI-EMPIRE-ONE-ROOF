#!/usr/bin/env python3
"""IG-Memory-Flix 2.5D FRAME-BY-FRAME engine v2 -- free tools only (PIL + numpy + FFmpeg).

Real per-frame motion: layer boil (hand-drawn jitter), strong camera dolly + pan,
depth parallax, foreground bob, rain/particles FX, film grain. 1080x1920 24fps.
Rule-safe: no paid tools, no network, no watermarks (FILE 04 rules).

Usage:
  python3 scripts/ig_frame25d_v2.py INPUT.png OUTPUT.mp4 [--seconds 5.5] [--fx rain|bokeh|none] [--seed 7]
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920
FPS = 24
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
    return [m / s for m in ms]


def warp(arr: np.ndarray, mask: np.ndarray, zoom: float, dx: float, dy: float,
         rot: float, rnd: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Zoom + translate + tiny rotate one depth layer and its own mask (uint8-safe)."""
    nw, nh = int(round(W * zoom)), int(round(H * zoom))
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
    msk = Image.fromarray((mask * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
    x = int(round((W - nw) / 2 + dx))
    y = int(round((H - nh) / 2 + dy))
    canvas = Image.new("RGB", (W, H), (0, 0, 0))
    mc = Image.new("L", (W, H), 0)
    canvas.paste(img, (x, y))
    mc.paste(msk, (x, y))
    if abs(rot) > 1e-3:  # frame-by-frame boil: tiny rotation on the layer
        canvas = canvas.rotate(rot, resample=Image.BILINEAR)
        mc = mc.rotate(rot, resample=Image.BILINEAR)
    return (np.asarray(canvas).astype(np.float32),
            np.asarray(mc).astype(np.float32) / 255.0)


def vignette() -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
    v = 1.0 - 0.32 * np.clip(r - 0.34, 0, 1) ** 1.6
    return v[..., None].astype(np.float32)


def make_bokeh(seed: int):
    rng = np.random.default_rng(seed)
    return [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(16, 70),
             rng.uniform(0.45, 1.0), rng.uniform(40, 110), rng.uniform(0, 1))
            for _ in range(30)]


def make_rain(seed: int):
    rng = np.random.default_rng(seed + 99)
    return [(rng.uniform(-100, W + 100), rng.uniform(0, H + 200),
             rng.uniform(28, 70), rng.uniform(90, 190), rng.uniform(45, 95))
            for _ in range(170)]


def render(input_path: str, output_path: str, seconds: float, seed: int, fx: str) -> None:
    base = np.asarray(center_fit(Image.open(input_path).convert("RGB"))).astype(np.float32)
    masks = band_masks()
    layers = [base * m[..., None] for m in masks]
    vig = vignette()
    dots = make_bokeh(seed)
    rain = make_rain(seed) if fx == "rain" else []
    n_frames = int(round(seconds * FPS))
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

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

    rng = np.random.default_rng(seed)
    for i in range(n_frames):
        t = i / max(n_frames - 1, 1)
        tsec = t * seconds
        # strong camera: dolly-in + lateral pan (visible motion every frame)
        cam_zoom = 1.03 + 0.17 * (t * t * (3 - 2 * t))  # smoothstep ease
        pan = -0.11 * W * t
        tilt = -0.035 * H * t

        frame = np.zeros((H, W, 3), np.float32)
        weight = np.zeros((H, W, 1), np.float32)
        for (_, _, d), lay, m in zip(BANDS, layers, masks):
            zoom = 1.0 + (cam_zoom - 1.0) * (0.45 + 0.75 * d)  # depth parallax on zoom
            dx = pan * d + rng.uniform(-2.4, 2.4)  # frame-by-frame boil
            dy = tilt * d + rng.uniform(-2.4, 2.4)
            if d > 0.9:  # foreground: walk-bob + bigger boil rotation
                dy += 7.0 * math.sin(2 * math.pi * 1.15 * tsec)
            rot = rng.uniform(-0.5, 0.5) * (0.5 + d)
            warped, wm = warp(lay, m, zoom, dx, dy, rot, rng)
            frame += warped
            weight += wm[..., None]
        frame /= np.maximum(weight, 1e-4)
        frame *= vig

        # FX layer: rain streaks (frame-by-frame) or fast bokeh drift
        fx_img = Image.new("RGB", (W, H), (0, 0, 0))
        fd = ImageDraw.Draw(fx_img)
        if fx == "rain":
            for (x0, y0, ln, sp, a) in rain:
                y = (y0 + sp * tsec * 2.2) % (H + 300) - 150
                x = x0 + (y * 0.14)
                fd.line((x, y, x - ln * 0.16, y + ln), fill=(200, 215, 235), width=2)
            fx_img = fx_img.filter(ImageFilter.GaussianBlur(1.2))
            frame = np.clip(frame * 0.92 + np.asarray(fx_img).astype(np.float32) * 0.85, 0, 255)
        else:
            for (x, y, r, a, v, hue) in dots:
                yy = (y - v * tsec) % (H + 220) - 110
                xx = x + 18.0 * math.sin(2 * math.pi * (tsec * 0.5 + hue))
                col = (255, 205, 150) if hue < 0.6 else (170, 210, 255)
                k = a * 0.6
                fd.ellipse((xx - r, yy - r, xx + r, yy + r),
                           fill=tuple(int(c * k) for c in col))
            fx_img = fx_img.filter(ImageFilter.GaussianBlur(14))
            frame = np.clip(frame + np.asarray(fx_img).astype(np.float32), 0, 255)

        # per-frame film grain = alive
        frame += (rng.random((H, W, 1)).astype(np.float32) - 0.5) * 11.0
        proc.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed")
    print(f"OK {output_path} {W}x{H} {n_frames}f {seconds}s @{FPS}fps fx={fx} seed={seed}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--seconds", type=float, default=5.5)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--fx", choices=["rain", "bokeh", "none"], default="bokeh")
    args = ap.parse_args()
    render(args.input, args.output, args.seconds, args.seed, args.fx)


if __name__ == "__main__":
    main()
