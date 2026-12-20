#!/usr/bin/env python3
"""ep002 "Bicycle POV" (Nostalgia) composition probe — Section 13.8 test on copies.

Validates the painterly bicycle-handlebar POV composition (rainy dusk street,
wet-road reflections, warm lamps) reusing the_visit_rig v5b painterly helpers.
One keyframe only — this is a planning probe, NOT a render or a delivery.
Internal convention: float32 ndarray 0-255 for scene ops; PIL Image for
bloom/vignette/grain/grade (matching the_visit_rig signatures).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.the_visit_rig import (  # noqa: E402
    lin_grad, radial, soft_shape, radial_glow, bloom, vignette, grain, grade,
)

W, H = 1080, 1920
OUT = ROOT / "runtime/ig-memory-flix/reel-ep002-probe"


def to_img(a) -> Image.Image:
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def to_arr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32)


def rain_streaks(img: Image.Image, seed: int = 7, n: int = 220) -> Image.Image:
    rng = np.random.default_rng(seed)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x = int(rng.uniform(0, W)); y = int(rng.uniform(0, H))
        ln = int(rng.uniform(26, 90)); slant = int(ln * 0.18)
        alpha = int(rng.uniform(28, 70))
        d.line([(x, y), (x - slant, y + ln)], fill=(190, 210, 235, alpha), width=2)
    layer = layer.filter(ImageFilter.GaussianBlur(1.2))
    out = img.convert("RGBA"); out.alpha_composite(layer)
    return out.convert("RGB")


def draw_handlebar(a: np.ndarray) -> np.ndarray:
    """POV bicycle handlebar: dark silhouette bottom + warm rim from headlight."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    dark = (14, 13, 22, 245)
    d.polygon([(W // 2 - 60, H), (W // 2 + 60, H), (W // 2 + 26, H - 300), (W // 2 - 26, H - 300)], fill=dark)
    d.line([(140, H - 268), (W // 2, H - 318), (W - 140, H - 268)], fill=dark, width=34)
    d.line([(60, H - 238), (150, H - 266)], fill=(24, 20, 32, 250), width=58)
    d.line([(W - 60, H - 238), (W - 150, H - 266)], fill=(24, 20, 32, 250), width=58)
    layer = layer.filter(ImageFilter.GaussianBlur(2.5))
    img = to_img(a).convert("RGBA"); img.alpha_composite(layer)
    out = to_arr(img)
    glow = radial(W, H, W // 2, H - 330, 340, (255, 200, 130), (0, 0, 0), power=2.2)
    g = np.asarray(glow, dtype=np.float32) / 255.0
    bar_zone = np.zeros((H, W), dtype=np.float32)
    bar_zone[H - 360:H, :] = 1.0
    return np.clip(out + g * bar_zone[..., None] * (0.16 * 255), 0, 255)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    # sky: cool rain-blue top -> warm dusk horizon
    a = lin_grad(W, H, (36, 48, 84), (214, 150, 96), angle=90).astype(np.float32)
    a = soft_shape(a, [(0, 980), (W, 980), (W, 760), (0, 760)], (222, 150, 92), blur=40, alpha=0.55)
    # distant tree silhouettes
    tree = Image.new("L", (W, H), 0)
    td = ImageDraw.Draw(tree)
    rng = np.random.default_rng(11)
    for _ in range(7):
        cx = int(rng.uniform(60, W - 60)); cy = 1010
        r = int(rng.uniform(90, 170))
        td.ellipse([cx - r, cy - int(r * 1.35), cx + r, cy + 40], fill=210)
    tree = tree.filter(ImageFilter.GaussianBlur(6))
    tmask = np.asarray(tree, dtype=np.float32)[..., None] / 255.0
    a = a * (1 - tmask * 0.72) + np.array([22, 26, 44], np.float32) * (tmask * 0.72)
    # road: wet asphalt with perspective
    a = soft_shape(a, [(0, H), (W, H), (W - 40, 1010), (40, 1010)], (26, 30, 52), blur=8, alpha=1.0)
    # street lamps: warm globs + poles + wet-road reflection streaks
    for i, lx in enumerate([150, 420, 700, 960]):
        ly = 940 - (i % 2) * 30
        a = radial_glow(a, lx, ly, 150 + 20 * i, (255, 186, 110), strength=0.55, power=2.0)
        img = to_img(a)
        d = ImageDraw.Draw(img)
        d.line([(lx, ly), (lx, 1080)], fill=(40, 38, 56), width=8)
        a = to_arr(img)
        for k in range(14):
            yy = 1080 + k * 58
            wdt = int(26 * (1 - k / 18)) + 8
            amp = 0.24 * (1 - k / 16)
            patch = radial(wdt * 2, 90, wdt, 45, wdt, (255, 190, 120), (0, 0, 0), power=1.8)
            p = np.asarray(patch, dtype=np.float32) / 255.0
            y0 = min(yy, H - 90); x0 = max(0, lx - wdt)
            h0 = min(90, H - y0); w0 = min(wdt * 2, W - x0)
            region = a[y0:y0 + h0, x0:x0 + w0] / 255.0
            a[y0:y0 + h0, x0:x0 + w0] = np.clip(region + p[:h0, :w0] * (amp * 255), 0, 1) * 255
    # headlight pool on road
    a = radial_glow(a, W // 2, H - 560, 360, (255, 205, 140), strength=0.34, power=2.2)
    # distant umbrella figure (nostalgia beat, back view)
    fig = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fig)
    fx, fy = 780, 1060
    fd.polygon([(fx - 70, fy), (fx + 70, fy), (fx + 26, fy - 96), (fx - 26, fy - 96)], fill=(30, 28, 46, 235))
    fd.ellipse([fx - 78, fy - 178, fx + 78, fy - 96], fill=(44, 38, 66, 235))
    fd.line([(fx, fy - 100), (fx, fy - 60)], fill=(30, 28, 46, 235), width=6)
    fig = fig.filter(ImageFilter.GaussianBlur(2.0))
    img = to_img(a).convert("RGBA"); img.alpha_composite(fig)
    a = to_arr(img)
    # handlebar POV foreground
    a = draw_handlebar(a)
    # finish: rain, bloom, vignette, grain, grade
    img = rain_streaks(to_img(a))
    img = bloom(img, thresh=170, blur=26, strength=0.5)
    img = vignette(img, strength=0.34)
    img = grain(img, amount=6.0, seed=3)
    img = grade(img, gain=(1.03, 1.0, 1.06), gamma=1.02)
    out = OUT / "bicycle-pov-probe.png"
    img.save(out)
    print("probe frame:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
