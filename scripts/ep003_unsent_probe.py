#!/usr/bin/env python3
"""ep003 "Unsent Messages" (Heartbreak) composition probe — Section 13.8 test on copies.

Validates the 2AM phone-CU composition: teal night interior, cool window light vs
warm door-light strip, phone glow spilling on hand, typed-then-deleted message beat.
One keyframe only — planning probe, NOT a render or delivery.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.the_visit_rig import (  # noqa: E402
    lin_grad, soft_shape, radial, radial_glow, bloom, vignette, grain, grade,
)

W, H = 1080, 1920
OUT = ROOT / "runtime/ig-memory-flix/reel-ep003-probe"


def to_img(a) -> Image.Image:
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def to_arr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    # teal night interior, darker at edges
    a = lin_grad(W, H, (14, 30, 38), (34, 66, 76), angle=90).astype(np.float32)
    # cool window light (left, tall rectangle, moonlit blue)
    a = soft_shape(a, [(80, 380), (360, 340), (360, 940), (80, 980)], (86, 132, 168), blur=26, alpha=0.5)
    a = soft_shape(a, [(110, 410), (330, 376), (330, 910), (110, 944)], (120, 168, 204), blur=12, alpha=0.55)
    # window frame cross bars
    img = to_img(a)
    d = ImageDraw.Draw(img)
    d.line([(220, 355), (220, 955)], fill=(24, 42, 52), width=16)
    d.line([(85, 655), (355, 625)], fill=(24, 42, 52), width=16)
    a = to_arr(img)
    # warm door-light strip (right, door ajar)
    a = soft_shape(a, [(860, 420), (1010, 400), (1010, 1420), (860, 1450)], (196, 138, 82), blur=20, alpha=0.44)
    a = soft_shape(a, [(900, 470), (985, 455), (985, 1370), (900, 1396)], (236, 186, 120), blur=10, alpha=0.5)
    a = radial_glow(a, 940, 900, 320, (232, 170, 104), strength=0.30, power=2.0)
    # bed edge foreground (dark mass, lower left)
    a = soft_shape(a, [(0, 1560), (620, 1440), (620, 1920), (0, 1920)], (16, 26, 34), blur=18, alpha=0.9)
    # hand + phone CU (center-low): dark silhouette hand, glowing screen
    img = to_img(a)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(lay)
    # forearm + hand mass
    dd.polygon([(360, 1920), (420, 1520), (700, 1470), (760, 1920)], fill=(22, 24, 34, 250))
    # thumb over screen edge
    dd.polygon([(620, 1520), (720, 1470), (770, 1560), (660, 1620)], fill=(28, 30, 42, 250))
    # phone body (slightly tilted)
    dd.polygon([(430, 1560), (700, 1470), (760, 1770), (490, 1870)], fill=(12, 14, 22, 255))
    lay = lay.filter(ImageFilter.GaussianBlur(2.2))
    img = img.convert("RGBA")
    img.alpha_composite(lay)
    a = to_arr(img)
    # phone screen (bright cool glow) + typed paragraph lines + one deleted line ghost
    screen = [(452, 1572), (688, 1492), (738, 1742), (510, 1832)]
    a = soft_shape(a, screen, (158, 196, 214), blur=4, alpha=0.92)
    img = to_img(a)
    d = ImageDraw.Draw(img)
    # typed text lines (abstract, not readable UI text)
    for i in range(5):
        y0 = 1560 + i * 52 - int(i * 26)
        x0 = 480 + int(i * 10)
        x1 = x0 + (170 if i < 4 else 90)
        d.line([(x0, y0), (x1, y0 - 22)], fill=(46, 74, 92), width=11)
    # ghost deleted line (dimmer, strike-through feel)
    d.line([(488, 1690), (660, 1632)], fill=(110, 138, 152), width=10)
    d.line([(482, 1662), (672, 1598)], fill=(96, 122, 138), width=5)
    # "ok" on last line — the heartbreak beat (two short strokes)
    d.line([(520, 1786), (548, 1775)], fill=(40, 66, 84), width=13)
    d.line([(566, 1772), (596, 1761)], fill=(40, 66, 84), width=13)
    a = to_arr(img)
    # phone glow spilling onto hand + room
    a = radial_glow(a, 596, 1660, 330, (146, 196, 224), strength=0.42, power=1.9)
    a = radial_glow(a, 596, 1660, 120, (196, 226, 240), strength=0.30, power=1.7)
    # eye light-ref sparkle on screen (wet-eye feel via tiny glints near thumb)
    img = to_img(a)
    d = ImageDraw.Draw(img)
    d.ellipse([706, 1494, 722, 1510], fill=(214, 236, 246))
    a = to_arr(img)
    # finish: bloom, vignette, grain, teal-leaning grade
    img = bloom(to_img(a), thresh=150, blur=26, strength=0.55)
    img = vignette(img, strength=0.38)
    img = grain(img, amount=6.5, seed=5)
    img = grade(img, gain=(0.97, 1.02, 1.08), gamma=1.04)
    out = OUT / "unsent-phone-cu-probe.png"
    img.save(out)
    print("probe frame:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
