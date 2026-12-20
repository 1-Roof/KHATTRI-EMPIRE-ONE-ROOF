#!/usr/bin/env python3
"""ch3 ep001 "SITARA" composition probe — Section 13.8 test on copies.

Validates the rooftop-night keyframe composition: deep starfield + nebula glow,
hill-town silhouette (water tank/antenna/clothesline), girl silhouette with warm
lamp rim-light vs cool starlight, one bright warm "message" star with streak.
One keyframe only — planning probe, NOT a render or delivery. All visuals are
synthetic (PIL/numpy) original artwork; no NASA imagery, no photos.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.the_visit_rig import (  # noqa: E402
    lin_grad, soft_shape, radial, radial_glow, bloom, vignette, grain, grade,
)

W, H = 1080, 1920
OUT = ROOT / "runtime/ch3-starlit/ep001-probe"


def to_img(a) -> Image.Image:
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def to_arr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    # deep night sky: violet-blue zenith -> slightly warmer horizon haze
    a = lin_grad(W, H, (10, 14, 38), (28, 34, 66), angle=90).astype(np.float32)
    # nebula glows (soft, painterly — teal + magenta, very low alpha)
    a = radial_glow(a, 240, 420, 380, (60, 90, 140), strength=0.20, power=2.2)
    a = radial_glow(a, 820, 260, 300, (120, 70, 130), strength=0.16, power=2.4)
    # starfield: deterministic seed (varied size + warm/cool tint)
    rng = np.random.default_rng(7)
    img = to_img(a)
    d = ImageDraw.Draw(img)
    for _ in range(240):
        x = int(rng.uniform(0, W)); y = int(rng.uniform(0, 1180))
        r = float(rng.uniform(0.8, 2.6)); t = float(rng.uniform())
        col = (255, 236, 200) if t < 0.3 else ((214, 226, 255) if t < 0.8 else (255, 214, 226))
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    for _ in range(26):  # few brighter anchor stars
        x = int(rng.uniform(40, W - 40)); y = int(rng.uniform(60, 1000))
        r = float(rng.uniform(3.0, 5.2))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 246, 224))
        d.ellipse([x - r * 2.2, y - r * 2.2, x + r * 2.2, y + r * 2.2], outline=(255, 240, 210), width=1)
    a = to_arr(img)
    # the "message" star (upper right) + diagonal light streak (composition only)
    a = radial_glow(a, 830, 330, 120, (255, 226, 170), strength=0.85, power=1.6)
    img = to_img(a)
    d = ImageDraw.Draw(img)
    d.line([(830, 330), (430, 900)], fill=(120, 110, 120), width=3)  # subtle streak hint
    d.line([(812, 360), (470, 850)], fill=(70, 66, 82), width=2)
    a = to_arr(img)
    # far hills (layered silhouettes)
    a = soft_shape(a, [(0, 1230), (300, 1150), (620, 1210), (1080, 1140), (1080, 1420), (0, 1420)],
                   (22, 26, 48), blur=10, alpha=0.92)
    # hill-town rooftop line: parapet + water tank + antenna + clothesline
    img = to_img(a)
    d = ImageDraw.Draw(img)
    d.polygon([(0, 1420), (1080, 1380), (1080, 1920), (0, 1920)], fill=(16, 18, 34))   # roof slab
    d.polygon([(0, 1420), (1080, 1380), (1080, 1430), (0, 1470)], fill=(24, 26, 46))   # parapet lip
    d.rectangle([820, 1180, 960, 1385], fill=(18, 20, 38))                             # water tank
    d.rectangle([840, 1150, 940, 1182], fill=(26, 28, 50))                             # tank cap
    d.line([(180, 1380), (180, 1150)], fill=(20, 22, 42), width=8)                     # antenna pole
    for dx, dy in [(-40, 20), (0, 0), (40, 20)]:
        d.line([(180 + dx, 1150 + dy), (180 - dx, 1170 + dy)], fill=(20, 22, 42), width=4)
    d.line([(320, 1330), (720, 1310)], fill=(30, 32, 54), width=3)                     # clothesline
    for cx in (390, 500, 610):
        d.polygon([(cx, 1322), (cx + 26, 1318), (cx + 22, 1382), (cx - 2, 1384)], fill=(40, 42, 68))
    # girl silhouette (center-low, small on the roof = isolation scale)
    # values lifted off the roof slab + warm/cool rim edges so the subject READS
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(lay)
    GIRL = (26, 30, 52, 255)
    dd.ellipse([500, 1428, 566, 1494], fill=GIRL)                                       # head
    dd.polygon([(478, 1668), (496, 1492), (572, 1492), (592, 1668)], fill=GIRL)          # torso+shawl
    dd.polygon([(478, 1668), (592, 1668), (584, 1752), (488, 1752)], fill=(20, 23, 42, 255))  # legs mass
    dd.polygon([(566, 1522), (612, 1552), (602, 1578), (560, 1548)], fill=GIRL)          # arm raised slightly
    img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
    a = to_arr(img)
    # warm doorway lamp (right): defined door-ajar strip + glow, rims her right edge warm
    a = soft_shape(a, [(886, 1444), (992, 1436), (992, 1712), (886, 1720)], (238, 176, 104), blur=8, alpha=0.52)
    a = radial_glow(a, 944, 1580, 210, (232, 168, 96), strength=0.30, power=2.0)
    a = soft_shape(a, [(586, 1500), (604, 1494), (620, 1660), (596, 1672)], (226, 158, 92), blur=6, alpha=0.42)  # warm rim
    # cool starlight rim on her left edge
    a = soft_shape(a, [(470, 1470), (488, 1464), (494, 1668), (472, 1676)], (128, 162, 222), blur=6, alpha=0.38)
    # finish: painterly bloom/vignette/grain/grade (PIL ops)
    fim = to_img(a)
    fim = bloom(fim, strength=0.22)
    fim = vignette(fim, strength=0.34)
    fim = grain(fim, amount=3.0)
    fim = grade(fim, lift=(0.012, 0.012, 0.022), gamma=1.02, gain=(1.03, 1.03, 1.05))
    out = OUT / "sitara-probe.png"
    fim.save(out)
    # validation: non-trivial image, expected size, luminance range present
    chk = np.asarray(fim.convert("L"), dtype=np.float32)
    assert fim.size == (W, H), f"bad size {fim.size}"
    assert chk.max() > 180, "no bright star/rim highlights"
    assert chk.min() < 40, "no deep shadow base"
    assert 25 < float(chk.mean()) < 90, f"mean luminance out of band: {chk.mean():.1f}"
    print(f"PROBE VALIDATED -> {out} size={fim.size} lum mean={chk.mean():.1f} max={chk.max():.0f} min={chk.min():.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
