#!/usr/bin/env python3
"""ig_cel_style_filter — Owner correction 2026-12-19: "jo select kiya tha vo 2.5D
tha... yeh 3D CGI hai ghatiya" -> the SELECTED art style is 2D-FLAT ANIMATION
(cel-shaded, clean lines, flat colors), NOT glossy 3D CGI.

Pipeline (PIL+numpy, free tools only):
  1. bilateral-ish smoothing (median) — kills 3D micro-shading noise;
  2. color quantization to N flats — cel bands instead of smooth gradients;
  3. DoG edge extraction -> clean dark lineart overlay;
  4. lightness normalization + saturation lift — flat-animation vibrance.

Usage: python3 scripts/ig_cel_style_filter.py IN.png OUT.png [--colors 14]
"""
from __future__ import annotations

import argparse

import numpy as np
from PIL import Image, ImageFilter


def toonify(img: Image.Image, colors: int = 14) -> Image.Image:
    # 1) smooth micro-shading
    sm = img.filter(ImageFilter.MedianFilter(7))
    arr = np.asarray(sm).astype(np.float32)

    # 2) quantize to flat cel bands (per-channel palette = stylized flats)
    q = sm.convert("P", palette=Image.ADAPTIVE, colors=colors).convert("RGB")
    qa = np.asarray(q).astype(np.float32)

    # blend: mostly flats, a touch of smoothed original = soft cel shading
    flat = 0.82 * qa + 0.18 * arr

    # 3) lineart: difference-of-Gaussians on luminance
    g = sm.convert("L")
    blur1 = np.asarray(g.filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32)
    blur2 = np.asarray(g.filter(ImageFilter.GaussianBlur(3.2))).astype(np.float32)
    dog = blur1 - blur2
    lines = np.clip((dog < -6.0) * 255.0, 0, 255)  # dark edges -> lineart
    line_alpha = (lines / 255.0) * 0.75
    out = flat * (1 - line_alpha[..., None]) + np.array([32.0, 28.0, 36.0]) * line_alpha[..., None]

    # 4) vibrance: saturation lift + gentle contrast = flat-animation punch
    mean = out.mean(axis=2, keepdims=True)
    out = np.clip(mean + (out - mean) * 1.22, 0, 255)
    out = np.clip((out - 128.0) * 1.06 + 128.0, 0, 255)
    return Image.fromarray(out.astype(np.uint8))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--colors", type=int, default=14)
    args = ap.parse_args()
    img = Image.open(args.input).convert("RGB")
    out = toonify(img, args.colors)
    out.save(args.output)
    print(f"OK {args.output} cel-style | colors={args.colors} | {out.size[0]}x{out.size[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
