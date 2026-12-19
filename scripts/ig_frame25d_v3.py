#!/usr/bin/env python3
"""IG-Memory-Flix 2.5D FRAME-BY-FRAME v3 -- REAL element animation. FILE 04 + new-rule compliant.

ZERO zoom-pan / slideshow (banned). Camera 100% static. Everything alive = ELEMENTS
animated frame by frame: 2-layer falling rain, sliding canopy drops, expanding splash
rings, street reflection shimmer, neon + window light flicker, drifting mist, earring
glint, torso breath-sway. Free tools only (PIL/numpy/FFmpeg), no watermark.

Usage:
  python3 scripts/ig_frame25d_v3.py INPUT.png OUTPUT.mp4 [--seconds 6] [--seed 7] [--mode rain|night]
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
IMG_H = 805           # 1188x881 source scaled to 1080 wide
Y0 = (H - IMG_H) // 2  # 558


def to_canvas(img: Image.Image) -> Image.Image:
    """Fit whole frame into 9:16: full image centered + blurred fill top/bottom."""
    img = img.convert("RGB").resize((W, IMG_H), Image.LANCZOS)
    bg = img.resize((W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(45))
    bg.paste(img, (0, Y0))
    return bg


def o2c(x: float, y: float) -> tuple[float, float]:
    """original-image coords (1188x881) -> canvas coords."""
    s = W / 1188.0
    return x * s, y * s + Y0


def soft_box(x0, y0, x1, y1, blur=26) -> Image.Image:
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).rectangle([x0, y0, x1, y1], fill=255)
    return m.filter(ImageFilter.GaussianBlur(blur))


class RainLayer:
    def __init__(self, seed, count, sp_lo, sp_hi, ln_lo, ln_hi, alpha, width):
        rng = np.random.default_rng(seed)
        self.x0 = rng.uniform(-120, W + 120, count)
        self.y0 = rng.uniform(0, H + 400, count)
        self.sp = rng.uniform(sp_lo, sp_hi, count)          # px/s
        self.ln = rng.uniform(ln_lo, ln_hi, count)
        self.a = alpha
        self.w = width

    def draw(self, d: ImageDraw.ImageDraw, t: float):
        ys = (self.y0 + self.sp * t) % (H + 400) - 200
        for x, y, ln in zip(self.x0, ys, self.ln):
            d.line((x, y, x - ln * 0.13, y + ln), fill=(205, 220, 238), width=self.w)


def render(src: str, out: str, seconds: float, seed: int, mode: str) -> None:
    base_img = to_canvas(Image.open(src))
    base = np.asarray(base_img).astype(np.float32)
    frame_n = int(round(seconds * FPS))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    proc = subprocess.Popen(
        [ffmpeg, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-crf", "17", "-preset", "medium", "-movflags", "+faststart", out],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    rng = np.random.default_rng(seed)
    # ---- static masks (all in canvas coords) ----
    x0s, y0s = o2c(0, 500);  x1s, y1s = o2c(520, 881)      # wet street
    street_mask = np.asarray(soft_box(x0s, y0s, x1s, y1s, 30)).astype(np.float32) / 255.0
    x0n, y0n = o2c(300, 150); x1n, y1n = o2c(520, 470)     # neon signs wall
    neon_mask = np.asarray(soft_box(x0n, y0n, x1n, y1n, 24)).astype(np.float32) / 255.0
    x0w, y0w = o2c(55, 25);  x1w, y1w = o2c(235, 265)      # warm window
    win_mask = np.asarray(soft_box(x0w, y0w, x1w, y1w, 18)).astype(np.float32) / 255.0
    x0b, y0b = o2c(515, 590); x1b, y1b = o2c(1188, 881)    # torso/jacket
    torso_mask = np.asarray(soft_box(x0b, y0b, x1b, y1b, 34)).astype(np.float32) / 255.0
    x0c, y0c = o2c(470, 40); x1c, y1c = o2c(930, 660)      # character glow
    char_mask = np.asarray(soft_box(x0c, y0c, x1c, y1c, 46)).astype(np.float32) / 255.0

    rain_far = RainLayer(seed + 1, 130, 620, 820, 26, 52, 62, 2)
    rain_near = RainLayer(seed + 2, 55, 1150, 1450, 70, 120, 100, 3)
    # canopy drops: slide along umbrella surface (down-left along canopy slope)
    cd_rng = np.random.default_rng(seed + 3)
    cd_u = cd_rng.uniform(0, 1, 26)                       # start position along canopy
    cd_v = cd_rng.uniform(0, 1, 26)
    cd_ph = cd_rng.uniform(0, 1, 26)
    cd_spd = cd_rng.uniform(0.55, 1.0, 26)
    # splashes on street
    sp_rng = np.random.default_rng(seed + 4)
    sp_x = sp_rng.uniform(x0s + 30, x1s - 30, 14)
    sp_y = sp_rng.uniform(y0s + 40, y1s - 30, 14)
    sp_ph = sp_rng.uniform(0, 1, 14)
    # mist blobs
    mist = [(rng.uniform(x0s, x1s), rng.uniform(y0s, y1s), rng.uniform(60, 150),
             rng.uniform(0, 1), rng.uniform(14, 30)) for _ in range(9)]

    ys = np.arange(H, dtype=np.float32)[:, None]
    earring = o2c(862, 532)

    for i in range(frame_n):
        t = i / FPS
        fr = base.copy()

        # --- street reflection shimmer: per-row horizontal sine shear (REAL motion) ---
        shift = (7.0 * np.sin(2 * np.pi * 0.55 * t + ys * 0.020) +
                 4.0 * np.sin(2 * np.pi * 0.23 * t - ys * 0.011)).astype(np.int32)
        idx = np.clip(np.arange(W)[None, :] + shift, 0, W - 1)
        shimmer = base[np.arange(H)[:, None], idx]
        wob = (1.0 + 0.05 * np.sin(2 * np.pi * 0.7 * t + ys * 0.013)).astype(np.float32)[:, :, None]
        fr = fr * (1 - street_mask[..., None]) + shimmer * wob * street_mask[..., None]

        # --- neon flicker (two independent signs) + window candle-flicker ---
        f1 = 1.0 + 0.07 * math.sin(2 * math.pi * 1.7 * t) + 0.03 * math.sin(2 * math.pi * 7.3 * t)
        f2 = 1.0 + 0.06 * math.sin(2 * math.pi * 2.3 * t + 1.7)
        fw = 1.0 + 0.045 * math.sin(2 * math.pi * 3.1 * t + 0.6) + 0.02 * math.sin(2 * math.pi * 11.0 * t)
        fr *= 1 + (f1 - 1) * neon_mask[..., None] * 0.6
        fr *= 1 + (f2 - 1) * neon_mask[..., None] * 0.4
        fr *= 1 + (fw - 1) * win_mask[..., None]

        # --- character breathing: torso sway around neck base + glow breath ---
        ang = 0.55 * math.sin(2 * math.pi * 0.32 * t)
        pil = Image.fromarray(np.clip(fr, 0, 255).astype(np.uint8))
        if abs(ang) > 1e-3:
            px, py = o2c(760, 620)
            tor = pil.rotate(ang, resample=Image.BILINEAR, center=(px, py))
            torm = torso_mask * np.clip(abs(ang) / 0.35, 0, 1)
            fr = np.asarray(tor).astype(np.float32) * torm[..., None] + fr * (1 - torm[..., None])
        breath = 1.0 + 0.011 * math.sin(2 * math.pi * 0.32 * t)
        fr *= 1 + (breath - 1) * char_mask[..., None]

        # --- drifting mist (soft blobs rising slowly) ---
        m_img = Image.new("RGB", (W, H), (0, 0, 0))
        md = ImageDraw.Draw(m_img)
        for (mx, my, mr, mph, msp) in mist:
            yy = my - msp * t - 26 * math.sin(2 * math.pi * 0.11 * t + mph * 6)
            xx = mx + 16 * math.sin(2 * math.pi * 0.07 * t + mph * 6)
            md.ellipse((xx - mr, yy - mr * 0.62, xx + mr, yy + mr * 0.62),
                       fill=(120, 150, 190))
        m_img = m_img.filter(ImageFilter.GaussianBlur(34))
        fr = np.clip(fr + np.asarray(m_img).astype(np.float32) * 0.16, 0, 255)

        # --- earring glint pulse (every ~2.8s) ---
        gp = (t % 2.8) / 2.8
        if gp < 0.16:
            k = math.sin(gp / 0.16 * math.pi) ** 2
            gl = Image.new("RGB", (W, H), (0, 0, 0))
            ImageDraw.Draw(gl).ellipse((earring[0] - 26, earring[1] - 26,
                                        earring[0] + 26, earring[1] + 26),
                                       fill=(int(200 * k), int(210 * k), int(230 * k)))
            gl = gl.filter(ImageFilter.GaussianBlur(13))
            fr = np.clip(fr + np.asarray(gl).astype(np.float32), 0, 255)

        # --- canopy drops sliding along umbrella surface ---
        drops = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(drops)
        ax0, ay0 = o2c(340, 10); ax1, ay1 = o2c(1160, 540)
        for u, v, ph, sp in zip(cd_u, cd_v, cd_ph, cd_spd):
            p = ((t * sp * 0.42 + ph) % 1.0)
            sx = ax0 + (ax1 - ax0) * u - 60 * p
            sy = ay0 + (ay1 - ay0) * v + 120 * p
            a = int(120 * math.sin(min(p / 0.12, 1.0) * math.pi / 2) * (1 - p))
            dd.line((sx, sy, sx - 7, sy + 16), fill=(215, 228, 242, a), width=2)
        fr = np.clip(fr + np.asarray(drops.convert("RGB")).astype(np.float32), 0, 255)

        # --- 2-layer falling rain (REAL falling motion, depth!) ---
        rain = Image.new("RGB", (W, H), (0, 0, 0))
        rd = ImageDraw.Draw(rain)
        rain_far.draw(rd, t)
        rain_near.draw(rd, t)
        rain = rain.filter(ImageFilter.GaussianBlur(0.7))
        fr = np.clip(fr * 0.94 + np.asarray(rain).astype(np.float32) * 0.85, 0, 255)

        # --- splash rings expanding on the street ---
        rings = Image.new("RGB", (W, H), (0, 0, 0))
        rgd = ImageDraw.Draw(rings)
        for x, y, ph in zip(sp_x, sp_y, sp_ph):
            p = ((t * 0.8 + ph) % 1.0)
            r = 4 + 26 * p
            a = int(95 * (1 - p))
            rgd.ellipse((x - r, y - r * 0.34, x + r, y + r * 0.34),
                        outline=(190, 210, 232), width=2)
        rings = rings.filter(ImageFilter.GaussianBlur(1.6))
        fr = np.clip(fr + np.asarray(rings).astype(np.float32) * 0.8, 0, 255)

        proc.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed")
    print(f"OK {out} {W}x{H} {frame_n}f {seconds}s @{FPS}fps mode={mode} seed={seed} [camera=STATIC]")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--mode", choices=["rain", "night"], default="rain")
    args = ap.parse_args()
    render(args.input, args.output, args.seconds, args.seed, args.mode)


if __name__ == "__main__":
    main()
