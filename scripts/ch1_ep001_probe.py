#!/usr/bin/env python3
"""ch1 MEMORIA ep001 "PANKHA" composition probe — Section 13.8 test on copies.

Validates the memory-room keyframe: warm summer afternoon interior, curtain light
stripes + dust in the light shaft, boy at wooden desk under a ceiling fan (blurred
blades), mother's hand with steel glass entering frame (hands-carry-emotion beat).
One keyframe only — planning probe, NOT a render or delivery. All visuals synthetic
(PIL/numpy) original artwork.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.the_visit_rig import (  # noqa: E402
    lin_grad, soft_shape, radial_glow, bloom, vignette, grain, grade,
)

W, H = 1080, 1920
OUT = ROOT / "runtime/ch1-memoria/ep001-probe"


def to_img(a) -> Image.Image:
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def to_arr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    # warm afternoon interior: ochre wall -> darker amber floor
    a = lin_grad(W, H, (96, 62, 34), (58, 36, 20), angle=90).astype(np.float32)
    # window light mass (left, tall): hot amber daylight
    a = soft_shape(a, [(60, 300), (400, 270), (400, 1180), (60, 1220)], (224, 168, 96), blur=22, alpha=0.55)
    a = soft_shape(a, [(95, 330), (365, 305), (365, 1150), (95, 1185)], (244, 200, 130), blur=10, alpha=0.50)
    # curtain (soft folds over window right half)
    a = soft_shape(a, [(300, 290), (420, 285), (420, 1210), (300, 1230)], (206, 150, 92), blur=14, alpha=0.45)
    # light shaft to floor + curtain stripes on floor (diagonal bright bars)
    img = to_img(a)
    d = ImageDraw.Draw(img)
    for i in range(6):
        x0 = 90 + i * 88
        d.polygon([(x0, 1240), (x0 + 52, 1240), (x0 + 210, 1760), (x0 + 130, 1760)], fill=(214, 158, 92))
    a = to_arr(img)
    a = soft_shape(a, [(120, 1240), (560, 1240), (700, 1800), (60, 1800)], (196, 140, 82), blur=26, alpha=0.30)
    # dust motes in the shaft (deterministic)
    img = to_img(a)
    d = ImageDraw.Draw(img)
    rng = np.random.default_rng(11)
    for _ in range(90):
        x = int(rng.uniform(120, 620)); y = int(rng.uniform(360, 1500))
        r = float(rng.uniform(1.0, 2.6))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(250, 226, 178))
    # wall details: calendar + switchboard (specific place anchors)
    d.rectangle([640, 420, 780, 560], fill=(178, 132, 84))          # calendar
    d.rectangle([652, 432, 768, 548], fill=(206, 162, 108))
    d.line([(652, 470), (768, 470)], fill=(150, 104, 62), width=4)
    d.rectangle([880, 700, 930, 760], fill=(150, 104, 62))          # switchboard
    # ceiling fan (top center) with motion-blurred blades (arc strokes + blur pass)
    fan = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fan)
    fd.ellipse([470, 60, 610, 130], fill=(70, 44, 24, 255))          # motor hub
    fd.line([(540, 95), (300, 150)], fill=(86, 56, 30, 220), width=26)
    fd.line([(540, 95), (790, 150)], fill=(86, 56, 30, 220), width=26)
    fd.line([(540, 95), (540, 200)], fill=(86, 56, 30, 180), width=22)
    fd.arc([240, 60, 850, 240], start=200, end=340, fill=(96, 64, 34, 90), width=10)  # blur hint arcs
    fan = fan.filter(ImageFilter.GaussianBlur(7))
    img = Image.alpha_composite(img.convert("RGBA"), fan).convert("RGB")
    a = to_arr(img)
    # wooden desk (mid-low), boy seated — subject-readable: dark mass + warm window-side rim
    img = to_img(a)
    d = ImageDraw.Draw(img)
    d.polygon([(240, 1420), (720, 1380), (760, 1720), (200, 1760)], fill=(92, 58, 30))   # desk top
    d.polygon([(240, 1720), (760, 1680), (770, 1920), (230, 1920)], fill=(66, 40, 22))   # desk front
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(lay)
    BOY = (44, 28, 18, 255)
    dd.ellipse([390, 1150, 480, 1240], fill=BOY)                                          # head
    dd.polygon([(360, 1440), (382, 1236), (500, 1236), (530, 1440)], fill=BOY)            # torso
    dd.polygon([(500, 1300), (590, 1370), (570, 1400), (488, 1336)], fill=BOY)            # arm to desk
    img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
    a = to_arr(img)
    # window-side warm rim on the boy + soft cool accent from curtain gap
    a = soft_shape(a, [(368, 1210), (392, 1206), (392, 1430), (366, 1436)], (236, 186, 116), blur=5, alpha=0.55)
    a = soft_shape(a, [(486, 1170), (508, 1166), (516, 1250), (492, 1256)], (196, 150, 100), blur=5, alpha=0.35)
    a = radial_glow(a, 230, 760, 300, (238, 190, 122), strength=0.22, power=2.2)
    # mother's hand + steel glass entering from right edge (hands carry emotion)
    # ORDER: glass first, then palm+fingers OVER it = reads as held, not floating
    img = to_img(a)
    d = ImageDraw.Draw(img)
    # forearm from right edge (sleeve mass)
    d.polygon([(1080, 1190), (884, 1232), (876, 1338), (1080, 1366)], fill=(52, 32, 20))
    # steel glass sitting against the palm
    d.polygon([(736, 1168), (822, 1160), (830, 1330), (744, 1338)], fill=(120, 122, 128))
    d.polygon([(748, 1180), (782, 1176), (788, 1322), (754, 1326)], fill=(186, 190, 196))
    d.ellipse([736, 1148, 822, 1184], fill=(160, 164, 170))
    d.ellipse([748, 1155, 806, 1180], fill=(84, 88, 96))
    for dx, dy in [(752, 1226), (772, 1258), (796, 1238), (806, 1288), (758, 1296)]:
        d.ellipse([dx, dy, dx + 7, dy + 10], fill=(198, 202, 208))
    # palm + thumb + fingers wrapping over the glass front (drawn AFTER glass)
    d.polygon([(822, 1196), (892, 1224), (888, 1330), (820, 1336)], fill=(52, 32, 20))   # palm
    d.ellipse([742, 1188, 826, 1224], fill=(52, 32, 20))                                # thumb over top-front
    for fx in (748, 772, 796):                                                          # fingers
        d.rounded_rectangle([fx, 1242, fx + 30, 1272], radius=12, fill=(58, 36, 22))
    d.rounded_rectangle([758, 1282, 788, 1312], radius=12, fill=(58, 36, 22))            # lower finger
    a = to_arr(img)
    # hand warm rim (window side) + glass highlight
    a = soft_shape(a, [(738, 1170), (752, 1166), (758, 1330), (742, 1334)], (226, 170, 104), blur=5, alpha=0.50)
    a = soft_shape(a, [(790, 1210), (812, 1206), (818, 1330), (794, 1334)], (216, 158, 96), blur=5, alpha=0.34)
    # finish
    fim = to_img(a)
    fim = bloom(fim, strength=0.26)
    fim = vignette(fim, strength=0.30)
    fim = grain(fim, amount=3.0)
    fim = grade(fim, lift=(0.016, 0.010, 0.006), gamma=1.0, gain=(1.04, 1.01, 0.98))
    out = OUT / "pankha-probe.png"
    fim.save(out)
    chk = np.asarray(fim.convert("L"), dtype=np.float32)
    assert fim.size == (W, H), f"bad size {fim.size}"
    assert chk.max() > 190, "no bright window highlight"
    assert chk.min() < 45, "no deep base shadow"
    assert 70 < float(chk.mean()) < 150, f"mean luminance out of warm-daylight band: {chk.mean():.1f}"
    print(f"PROBE VALIDATED -> {out} size={fim.size} lum mean={chk.mean():.1f} max={chk.max():.0f} min={chk.min():.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
