#!/usr/bin/env python3
"""THE VISIT v2 — painterly procedural animation engine.

v1 lesson (owner: "ghatiya bani h"): flat blobby cartoon = below quality bar.
v2 = painterly rendering (gradient fills, soft shadow passes, rim light, bloom,
vignette, grain, per-beat color grade) + 14-shot cinematic structure (wides,
close-ups, inserts — learned from reference reel DgzaHXSITD: 30 shots/61s,
technique-learn ONLY) + proper character construction.

Zero identity drift (same geometry every frame), every displayed frame drawn
from live params (frame/loop ban compliant). Free tools only (PIL/numpy/ffmpeg).
"""
from __future__ import annotations

import argparse
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "runtime/ig-memory-flix/reel-the-visit/series"
FPS = 24
W, H = 1080, 1920
SS = 2
TOTAL = 672  # 28s

# ---------------------------------------------------------------- shots
# (name, f0, f1, cam_x, cam_y, zoom) — crop in scene space, drift added later
SHOTS = [
    ("S01_WIDE",     0,  48, 0.02, 0.10, 1.00),   # establish: room, rain, him small
    ("S02_CU_FACE", 48,  96, 0.178, 0.352, 2.05),   # tired face, phone glow
    ("S03_INS_PH",  96, 132, 0.232, 0.801, 2.60),   # insert: phone screen memory
    ("S04_CU_EYES",132, 168, 0.229, 0.342, 2.55),   # eyes widen, glow reflection
    ("S05_GLOW_IN",168, 216, 0.035, 0.286, 1.55),   # warm glow enters frame
    ("S06_FR_CU",  216, 264, 0.783, 0.182, 2.30),   # friend close-up peeking
    ("S07_TWO_MD", 264, 312, 0.035, 0.286, 1.55),   # friend lands beside him
    ("S08_CU_RECOG",312, 360, 0.185, 0.355, 2.10),  # recognition, softening
    ("S09_SMILE_PEAK", 360, 432, 0.106, 0.319, 1.72),  # first real smile exchange
    ("S10_WIDE_RAIN", 432, 480, 0.02, 0.10, 1.02),   # both watch rain (wide, warm pair)
    ("S11_SHOULDER", 480, 528, 0.367, 0.447, 1.95),    # friend on shoulder, peace
    ("S12_CU_DAWN", 528, 576, 0.178, 0.352, 2.05),     # dawn face, grateful smile
    ("S13_INS_FADE", 576, 624, 0.230, 0.430, 1.80),    # two-shot close: friend fading at chest, face soft
    ("S14_WIDE_END", 624, 672, 0.02, 0.10, 1.00),    # dawn room, hand on heart, peace
]


def shot_of(f):
    for s in SHOTS:
        if s[1] <= f < s[2]:
            return s
    return SHOTS[-1]


def lerp(a, b, t):
    return a + (b - a) * max(0.0, min(1.0, t))


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ramp(f, a, b):
    return ease((f - a) / max(1, b - a))


def mix(c1, c2, t):
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1[:3], c2[:3]))


def smooth(pts, per=10):
    p = np.asarray(pts, float)
    ext = np.vstack([p[-1], p, p[0], p[1]])
    out = []
    for i in range(len(p)):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            out.append((
                0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)))
    return out


# ============================================================ painterly core
def lin_grad(w, h, c0, c1, angle=90):
    a = math.radians(angle)
    xx, yy = np.meshgrid(np.linspace(0, 1, w), np.linspace(0, 1, h))
    t = xx * math.cos(a) + yy * math.sin(a)
    t = (t - t.min()) / (t.max() - t.min() + 1e-9)
    out = np.zeros((h, w, 3), np.float32)
    for i in range(3):
        out[..., i] = c0[i] * (1 - t) + c1[i] * t
    return out


def radial(w, h, cx, cy, rad, c_in, c_out, power=1.6):
    xx, yy = np.meshgrid(np.arange(w), np.arange(h))
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / max(1.0, rad)
    t = np.clip(d, 0, 1) ** power
    out = np.zeros((h, w, 3), np.float32)
    for i in range(3):
        out[..., i] = c_in[i] * (1 - t) + c_out[i] * t
    return out


def soft_shape(base: np.ndarray, pts, color, blur=14, alpha=1.0, op="over"):
    """Draw a soft-edged shape (painterly shading) onto float canvas."""
    layer = Image.new("L", (base.shape[1], base.shape[0]), 0)
    ImageDraw.Draw(layer).polygon(pts, fill=255)
    if blur > 0:
        layer = layer.filter(ImageFilter.GaussianBlur(blur))
    m = (np.asarray(layer, np.float32) / 255.0 * alpha)[..., None]
    col = np.array(color, np.float32)[None, None, :]
    if op == "over":
        return base * (1 - m) + col * m
    if op == "add":
        return base + col * m
    if op == "mul":
        return base * (1 - m) + base * col / 255.0 * m
    return base


def radial_glow(base, cx, cy, rad, color, strength=0.5, power=1.8):
    h, w = base.shape[:2]
    xx, yy = np.meshgrid(np.arange(w), np.arange(h))
    d = np.clip(np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / rad, 0, 1) ** power
    m = ((1 - d) * strength)[..., None]
    return base + np.array(color, np.float32)[None, None, :] * m


def bloom(img: Image.Image, thresh=170, blur=26, strength=0.55) -> Image.Image:
    a = np.asarray(img, np.float32)
    lum = a.mean(2, keepdims=True)
    bright = np.clip((lum - thresh) / (255 - thresh), 0, 1) * a
    b = np.asarray(Image.fromarray(bright.astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(blur)), np.float32)
    return Image.fromarray(np.clip(a + b * strength, 0, 255).astype(np.uint8))


def vignette(img, strength=0.32):
    a = np.asarray(img, np.float32)
    h, w = a.shape[:2]
    xx, yy = np.meshgrid(np.linspace(-1, 1, w), np.linspace(-1, 1, h))
    d = np.sqrt(xx ** 2 + yy ** 2)
    m = 1 - strength * np.clip(d - 0.45, 0, 1) ** 1.6
    return Image.fromarray(np.clip(a * m[..., None], 0, 255).astype(np.uint8))


def grain(img, amount=6.0, seed=0):
    a = np.asarray(img, np.float32)
    rng = np.random.default_rng(seed)
    n = rng.normal(0, amount, a.shape[:2])[..., None]
    return Image.fromarray(np.clip(a + n, 0, 255).astype(np.uint8))


def grade(img, lift=(0, 0, 0), gain=(1, 1, 1), gamma=1.0):
    a = np.asarray(img, np.float32) / 255.0
    a = np.clip(a, 0, 1) ** gamma
    for i in range(3):
        a[..., i] = a[..., i] * gain[i] + lift[i]
    return Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8))


# ============================================================ scene (2x space)
def draw_scene(f, dawn):
    w, h = W * SS, H * SS
    top = mix((17, 26, 42), (186, 148, 126), dawn * 0.62)
    bot = mix((32, 48, 74), (206, 170, 146), dawn * 0.62)
    base = lin_grad(w, h, top, bot, angle=78)
    img = Image.fromarray(base.astype(np.uint8))
    dr = ImageDraw.Draw(img, "RGBA")

    # window
    wx0, wy0, wx1, wy1 = int(w * 0.40), int(h * 0.05), int(w * 0.98), int(h * 0.55)
    sky = mix((20, 32, 55), (222, 186, 158), dawn * 0.8)
    dr.rectangle([wx0, wy0, wx1, wy1], fill=sky)
    rng = np.random.default_rng(7)
    bx = wx0
    while bx < wx1:
        bw, bh = int(rng.integers(30, 100) * SS), int(rng.integers(50, 170) * SS)
        dr.rectangle([bx, wy1 - bh, bx + bw, wy1],
                     fill=mix((26, 40, 66), (146, 124, 122), dawn * 0.85))
        bx += bw + int(rng.integers(5, 20) * SS)
    rngb = np.random.default_rng(21)
    # v2.3: subtle window lights (warm/cool families, soft double-disc — not candy dots)
    light_cols = [(255, 196, 132), (170, 202, 255), (255, 172, 108)]
    for i in range(48):
        cx = int(rngb.uniform(wx0 + 12 * SS, wx1 - 12 * SS))
        cy = int(rngb.uniform(wy1 - 190 * SS, wy1 - 8 * SS))
        r = int(rngb.uniform(4, 12) * SS)
        c = light_cols[i % 3]
        body = mix(sky, c, 0.55 * (1 - dawn * 0.85))
        core = mix(sky, c, 0.92 * (1 - dawn * 0.85))
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=body + (200,))
        dr.ellipse([cx - r * 0.55, cy - r * 0.55, cx + r * 0.55, cy + r * 0.55], fill=core + (255,))
    # rain on glass (per-frame)
    rng2 = np.random.default_rng(1000 + f)
    for i in range(90):
        x = int(rng2.uniform(wx0, wx1))
        y = int((rng2.uniform(wy0, wy1) + f * (26 + (i % 5) * 9) * SS) % (wy1 - wy0)) + wy0
        ln = int(rng2.uniform(18, 150) * SS)
        drift = rng2.uniform(0.08, 0.30)
        alpha = int(rng2.uniform(38, 92))
        wdt = 1 * SS if i % 3 else 2 * SS
        dr.line([x, y, x + int(ln * drift), y + ln], fill=(206, 224, 255, alpha), width=max(1, wdt))
    fw = 7 * SS
    frame_c = mix((66, 74, 92), (168, 148, 138), dawn)
    dr.rectangle([wx0 - fw, wy0 - fw, wx1 + fw, wy1 + fw], outline=frame_c, width=fw)
    dr.line([((wx0 + wx1) // 2, wy0), ((wx0 + wx1) // 2, wy1)], fill=frame_c, width=fw // 2)

    # floor + bed
    fy = int(h * 0.70)
    dr.rectangle([0, fy, w, h], fill=mix((25, 31, 45), (204, 176, 158), dawn * 0.85))
    dr.rectangle([0, fy - 70 * SS, w, fy], fill=mix((37, 45, 65), (214, 186, 166), dawn * 0.85))
    return img


# ============================================================ HIM (painterly)
def draw_him(f, p):
    """Parametric painterly character — identity by construction."""
    w, h = W * SS, H * SS
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(layer)
    s = p["scale"] * SS
    x, y = p["x"] * w, p["y"] * h
    eyes = max(0.05, p.get("eyes", 0.8))
    brow = p.get("brow", 0.0)
    smile = p.get("smile", 0.3)
    turn = p.get("head_turn", 0.0)
    look = p.get("looking", 0.0)
    arm_heart = p.get("arm_heart", 0.0)
    dawn = p.get("dawn", 0.0)

    skin = mix((214, 163, 131), (228, 198, 174), dawn * 0.5)
    skin_sh = mix((168, 120, 94), (196, 162, 140), dawn * 0.5)
    hoodie = (26, 28, 37)

    # ---- legs
    dr.polygon(smooth([(x - 300 * s, y + 360 * s), (x - 80 * s, y + 280 * s),
                       (x + 200 * s, y + 315 * s), (x + 360 * s, y + 375 * s),
                       (x + 335 * s, y + 455 * s), (x - 290 * s, y + 455 * s)]),
               fill=(33, 37, 51, 255))
    # ---- hoodie torso (base + hood behind)
    dr.polygon(smooth([(x - 170 * s, y - 150 * s), (x, y - 240 * s),
                       (x + 170 * s, y - 150 * s), (x + 150 * s, y - 60 * s),
                       (x + 120 * s, y - 90 * s), (x - 120 * s, y - 90 * s),
                       (x - 150 * s, y - 60 * s)]), fill=(22, 24, 32, 255))  # hood
    dr.polygon(smooth([(x - 285 * s, y + 45 * s), (x - 245 * s, y - 125 * s),
                       (x - 125 * s, y - 215 * s), (x + 125 * s, y - 215 * s),
                       (x + 245 * s, y - 125 * s), (x + 285 * s, y + 45 * s),
                       (x + 268 * s, y + 365 * s), (x - 268 * s, y + 365 * s)]),
               fill=hoodie + (255,))
    # drawstrings
    for side in (-1, 1):
        dr.line([x + side * 46 * s, y - 150 * s, x + side * 58 * s, y - 30 * s],
                fill=(58, 62, 78, 255), width=max(2, int(6 * s)))
        dr.ellipse([x + side * 58 * s - 7 * s, y - 32 * s,
                    x + side * 58 * s + 7 * s, y - 16 * s], fill=(58, 62, 78, 255))
    # hoodie folds v4 (soft creases + shoulder rim light)
    for cx0, cy0, cx1, cy1, wdt, al in (
            (x - 190 * s, y + 20 * s, x - 130 * s, y + 320 * s, 16, 60),
            (x + 175 * s, y + 40 * s, x + 120 * s, y + 330 * s, 14, 55),
            (x - 60 * s, y + 60 * s, x - 30 * s, y + 200 * s, 12, 45),
            (x + 70 * s, y + 70 * s, x + 45 * s, y + 210 * s, 12, 45)):
        dr.arc([min(cx0, cx1) - 30 * s, min(cy0, cy1), max(cx0, cx1) + 30 * s, max(cy0, cy1)],
               start=250, end=290, fill=(12, 13, 19, al), width=max(2, int(wdt * s)))
    dr.line([x - 240 * s, y - 105 * s, x - 130 * s, y - 195 * s], fill=(72, 78, 98, 90), width=max(2, int(7 * s)))
    dr.line([x + 240 * s, y - 105 * s, x + 130 * s, y - 195 * s], fill=(72, 78, 98, 70), width=max(2, int(7 * s)))

    # ---- arms
    ra1 = (x + (285 - 120 * p.get("arm_phone", 1.0)) * s,
           y + (105 + 130 * (1 - p.get("arm_phone", 1.0))) * s)
    ra2 = (x + (45 - 30 * arm_heart) * s, y + (205 - 70 * arm_heart) * s)
    la1 = (x - 285 * s, y + 120 * s)
    la2 = (x - (45 + 10 * arm_heart) * s, y + (205 - 70 * arm_heart) * s)
    for a0, a1, a2, k in (((x + 195 * s, y - 110 * s), ra1, ra2, 1.0),
                          ((x - 195 * s, y - 110 * s), la1, la2, 0.88)):
        dr.line([a0, a1], fill=tuple(int(c * k) for c in hoodie) + (255,), width=int(86 * s))
        dr.line([a1, a2], fill=tuple(int(c * k) for c in hoodie) + (255,), width=int(72 * s))
        # cuffs
        dr.ellipse([a1[0] - 46 * s, a1[1] - 34 * s, a1[0] + 46 * s, a1[1] + 34 * s],
                   fill=(20, 22, 30, 255))
    # forearm tattoos (dark ornamental — pilot-exact style)
    for (ax, ay), ang in ((ra1, 0.9), (la1, -0.9)):
        for k in range(3):
            ox = ax + math.cos(ang) * k * 20 * s
            oy = ay + math.sin(ang) * k * 20 * s
            dr.ellipse([ox - 11 * s, oy - 11 * s, ox + 11 * s, oy + 11 * s],
                       outline=(24, 18, 14, 255), width=max(1, int(4 * s)))
        dr.line([ax - 28 * s, ay - 10 * s, ax + 28 * s, ay + 10 * s],
                fill=(24, 18, 14, 255), width=max(1, int(5 * s)))
    # hands v4: palm mitten + finger capsules OVER phone edge (reads as hands)
    for hx, hy in (ra2, la2):
        outward = 1 if hx > x else -1
        dr.ellipse([hx - 34 * s, hy - 22 * s, hx + 34 * s, hy + 30 * s], fill=skin_sh + (255,))
        dr.ellipse([hx - 28 * s, hy - 18 * s, hx + 28 * s, hy + 24 * s], fill=skin + (255,))
        dr.ellipse([hx + outward * 16 * s - 13 * s, hy - 16 * s,
                    hx + outward * 16 * s + 13 * s, hy + 14 * s], fill=skin + (255,))
        # knuckle shading
        dr.ellipse([hx - 18 * s, hy + 8 * s, hx + 18 * s, hy + 24 * s], fill=skin_sh + (90,))
    # phone + glow v4: bezel + chat screen (bubbles = readable chat)
    phx, phy = (ra2[0] + la2[0]) / 2 - 12 * s, ra2[1] - 78 * s
    dr.rounded_rectangle([phx - 42 * s, phy - 78 * s, phx + 42 * s, phy + 78 * s],
                         radius=int(14 * s), fill=(24, 22, 28, 255))
    dr.rounded_rectangle([phx - 35 * s, phy - 70 * s, phx + 35 * s, phy + 70 * s],
                         radius=int(10 * s), fill=(252, 236, 224, 255))
    # chat header
    dr.rounded_rectangle([phx - 35 * s, phy - 70 * s, phx + 35 * s, phy - 52 * s],
                         radius=int(8 * s), fill=(238, 214, 198, 255))
    dr.ellipse([phx - 30 * s, phy - 66 * s, phx - 18 * s, phy - 54 * s], fill=(196, 148, 116, 255))
    dr.rounded_rectangle([phx - 14 * s, phy - 64 * s, phx + 16 * s, phy - 56 * s],
                         radius=int(3 * s), fill=(170, 130, 110, 255))
    # message bubbles (left warm / right cool)
    dr.rounded_rectangle([phx - 30 * s, phy - 42 * s, phx + 4 * s, phy - 16 * s],
                         radius=int(7 * s), fill=(255, 196, 176, 255))
    dr.rounded_rectangle([phx - 26 * s, phy - 37 * s, phx - 2 * s, phy - 31 * s],
                         radius=int(2 * s), fill=(222, 158, 138, 255))
    dr.rounded_rectangle([phx - 26 * s, phy - 28 * s, phx - 8 * s, phy - 22 * s],
                         radius=int(2 * s), fill=(222, 158, 138, 255))
    dr.rounded_rectangle([phx - 8 * s, phy - 4 * s, phx + 30 * s, phy + 22 * s],
                         radius=int(7 * s), fill=(210, 226, 255, 255))
    dr.rounded_rectangle([phx - 4 * s, phy + 1 * s, phx + 26 * s, phy + 7 * s],
                         radius=int(2 * s), fill=(168, 190, 228, 255))
    dr.rounded_rectangle([phx - 4 * s, phy + 10 * s, phx + 14 * s, phy + 16 * s],
                         radius=int(2 * s), fill=(168, 190, 228, 255))
    # input bar
    dr.rounded_rectangle([phx - 30 * s, phy + 38 * s, phx + 18 * s, phy + 52 * s],
                         radius=int(7 * s), fill=(232, 210, 196, 255))
    dr.ellipse([phx + 22 * s, phy + 38 * s, phx + 32 * s, phy + 52 * s], fill=(255, 170, 150, 255))
    # fingers v4: capsules curling over phone's near corners (drawn after phone = over edge)
    for hx, hy in (ra2, la2):
        outward = 1 if hx > x else -1
        for k in range(4):
            fx = phx + outward * (32 - k * 10) * s
            fy = phy + 74 * s + (k % 2) * 4 * s
            fl = (26 - k * 3) * s
            dr.rounded_rectangle([fx - 8 * s, fy - fl, fx + 8 * s, fy + 12 * s],
                                 radius=int(8 * s), fill=skin + (255,))
            dr.rounded_rectangle([fx - 8 * s, fy - fl, fx + 8 * s, fy + 12 * s],
                                 radius=int(8 * s), outline=skin_sh + (160,),
                                 width=max(1, int(1.6 * s)))
        # thumb over near-side edge
        dr.rounded_rectangle([phx + outward * 42 * s - 9 * s, phy + 30 * s,
                              phx + outward * 42 * s + 9 * s, phy + 72 * s],
                             radius=int(9 * s), fill=skin + (255,))
    # ---- neck + head
    hx, hy = x + turn * 52 * s, y - 305 * s
    dr.polygon([(x - 58 * s, y - 195 * s), (x + 58 * s, y - 195 * s),
                (x + 50 * s, y - 272 * s), (x - 50 * s, y - 272 * s)], fill=skin_sh + (255,))
    fw, fh = 132 * s, 158 * s
    dr.polygon(smooth([(hx - fw, hy - 22 * s), (hx - fw * 0.82, hy - fh * 0.82),
                       (hx, hy - fh), (hx + fw * 0.82, hy - fh * 0.82),
                       (hx + fw, hy - 22 * s), (hx + fw * 0.76, hy + fh * 0.66),
                       (hx, hy + fh), (hx - fw * 0.76, hy + fh * 0.66)]),
               fill=skin + (255,))
    # --- v2.1 painterly face shading (concentric alpha rings = soft gradients) ---
    def shade(ell, col, rings=5):
        x0, y0, x1, y1 = ell
        for i in range(rings):
            k = 1.0 + i * 0.22
            ccx, ccy = (x0 + x1) / 2, (y0 + y1) / 2
            rx, ry = (x1 - x0) / 2 * k, (y1 - y0) / 2 * k
            dr.ellipse([ccx - rx, ccy - ry, ccx + rx, ccy + ry], fill=col + (int(26 / (i + 1)),))
    shade([hx - fw * 1.02, hy - fh * 0.28, hx - fw * 0.18, hy + fh * 0.72], (214, 158, 122))
    shade([hx + fw * 0.16, hy - fh * 0.22, hx + fw * 1.02, hy + fh * 0.78], (122, 86, 70))
    shade([hx - fw * 0.72, hy + fh * 0.12, hx - fw * 0.14, hy + fh * 0.5], (232, 146, 126))
    shade([hx + fw * 0.14, hy + fh * 0.12, hx + fw * 0.72, hy + fh * 0.5], (216, 134, 116))
    shade([hx - fw * 0.5, hy - fh * 0.92, hx + fw * 0.5, hy - fh * 0.42], (238, 196, 162))
    shade([hx - fw * 0.14, hy - fh * 0.3, hx + fw * 0.14, hy + fh * 0.12], (230, 182, 146))
    shade([hx - fw * 0.22, hy + fh * 0.28, hx + fw * 0.22, hy + fh * 0.46], (132, 88, 72))
    shade([hx - fw * 0.8, hy + fh * 0.72, hx + fw * 0.8, hy + fh * 1.02], (104, 70, 58))
    shade([hx - fw * 0.8, hy - fh * 1.02, hx + fw * 0.8, hy - fh * 0.72], (110, 76, 62))
    # ears + earring
    for side in (-1, 1):
        dr.ellipse([hx + side * fw - 18 * s, hy - 20 * s,
                    hx + side * fw + 18 * s, hy + 30 * s], fill=skin_sh + (255,))
    dr.ellipse([hx - fw - 9 * s, hy + 26 * s, hx - fw + 9 * s, hy + 52 * s],
               outline=(232, 202, 142, 255), width=max(1, int(5 * s)))

    # beard v4 (full dark, layered texture streaks)
    dr.polygon(smooth([(hx - fw * 0.94, hy - 8 * s), (hx - fw * 0.62, hy + fh * 0.64),
                       (hx, hy + fh * 1.04), (hx + fw * 0.62, hy + fh * 0.64),
                       (hx + fw * 0.94, hy - 8 * s), (hx + fw * 0.8, hy + fh * 0.14),
                       (hx, hy + fh * 0.44), (hx - fw * 0.8, hy + fh * 0.14)]),
               fill=(34, 25, 20, 255))
    for k in range(9):
        bx0 = hx - fw * 0.82 + k * fw * 0.205
        dark = (22, 16, 12, 90) if k % 2 else (58, 42, 32, 70)
        dr.polygon(smooth([(bx0, hy + fh * 0.10 + (k % 3) * 8 * s),
                           (bx0 + 14 * s, hy + fh * 0.12),
                           (bx0 + 10 * s, hy + fh * (0.62 + (k % 2) * 0.14)),
                           (bx0 - 4 * s, hy + fh * (0.58 + (k % 2) * 0.14))]), fill=dark)
    dr.polygon(smooth([(hx - fw * 0.9, hy - 6 * s), (hx, hy + fh * 0.32),
                       (hx + fw * 0.9, hy - 6 * s), (hx + fw * 0.86, hy + fh * 0.1),
                       (hx, hy + fh * 0.42), (hx - fw * 0.86, hy + fh * 0.1)]),
               fill=(46, 33, 25, 60))
    # mustache + mouth
    dr.polygon(smooth([(hx - 52 * s, hy + 32 * s), (hx, hy + 21 * s),
                       (hx + 52 * s, hy + 32 * s), (hx, hy + 50 * s)]),
               fill=(44, 33, 26, 255))
    mc = smile * 25 * s
    dr.arc([hx - 42 * s, hy + 22 * s - mc, hx + 50 * s, hy + 66 * s + mc],
           start=22 + int(smile * 16), end=158 - int(smile * 16),
           fill=(122, 66, 62, 255), width=max(2, int(7 * s)))
    dr.arc([hx - 30 * s, hy + 32 * s - mc * 0.5, hx + 38 * s, hy + 58 * s + mc * 0.5],
           start=34, end=128, fill=(236, 224, 216, 130), width=max(1, int(3 * s)))
    dr.ellipse([hx - 52 * s, hy + 42 * s, hx - 38 * s, hy + 54 * s], fill=(112, 58, 48, 120))
    dr.ellipse([hx + 44 * s, hy + 38 * s, hx + 56 * s, hy + 50 * s], fill=(100, 52, 44, 120))
    dr.arc([hx - 12 * s, hy + 24 * s - mc * 0.3, hx + 12 * s, hy + 40 * s],
           start=200, end=340, fill=(188, 122, 104, 200), width=max(1, int(3 * s)))
    # nose w/ shadow + tip light
    dr.line([hx + turn * 14 * s, hy - 10 * s, hx + turn * 18 * s, hy + 26 * s],
            fill=skin_sh + (255,), width=max(2, int(6 * s)))
    dr.ellipse([hx + turn * 18 * s - 8 * s, hy + 18 * s,
                hx + turn * 18 * s + 8 * s, hy + 32 * s], fill=mix(skin, (255, 230, 210), 0.5) + (140,))

    # eyes v4: smaller painted almonds (uncanny-mask fix) — warm iris, soft lids
    for side in (-1, 1):
        ex = hx + side * 50 * s + turn * 18 * s
        ey = hy - 34 * s
        eo = eyes
        ew, eh = 27 * s, 15 * s * eo
        # socket shadow (soft)
        dr.ellipse([ex - ew - 6 * s, ey - eh - 8 * s, ex + ew + 6 * s, ey + eh + 8 * s],
                   fill=skin_sh + (70,))
        # eye white (warm, slightly narrow)
        dr.ellipse([ex - ew, ey - eh, ex + ew, ey + eh], fill=(238, 230, 224, 255))
        # iris (warm brown, bigger relative to white)
        px = ex + look * 10 * s + turn * 10 * s
        ir = eh * 0.92
        dr.ellipse([px - ir, ey - ir, px + ir, ey + ir], fill=(96, 66, 44, 255))
        dr.ellipse([px - ir * 0.55, ey - ir * 0.55, px + ir * 0.55, ey + ir * 0.55],
                   fill=(66, 44, 30, 255))
        # pupil + catchlight (single soft)
        dr.ellipse([px - ir * 0.34, ey - ir * 0.34, px + ir * 0.34, ey + ir * 0.34],
                   fill=(22, 16, 12, 255))
        dr.ellipse([px - ir * 0.30, ey - ir * 0.36, px - ir * 0.02, ey - ir * 0.10],
                   fill=(252, 248, 244, 235))
        # upper lid (soft shadow line + lash weight) + lower lid light
        dr.arc([ex - ew - 2 * s, ey - eh - 4 * s, ex + ew + 2 * s, ey + eh * 0.5],
               start=190, end=350, fill=(46, 32, 24, 220), width=max(2, int(5 * s)))
        dr.arc([ex - ew * 0.8, ey - eh * 0.2, ex + ew * 0.8, ey + eh * 1.5],
               start=15, end=165, fill=skin_sh + (120,), width=max(1, int(2.4 * s)))
        # brow (soft tapered, lower + friendlier)
        b0 = ey - 33 * s - brow * 11 * s
        dr.line([ex - 32 * s, b0 + side * 4 * s + brow * 3 * s,
                 ex + 28 * s, b0 - side * 7 * s - brow * 6 * s],
                fill=(32, 24, 18, 235), width=max(2, int(7 * s)))

    # hair (swept volume + highlight)
    dr.polygon(smooth([(hx - fw * 1.04, hy - 34 * s), (hx - fw * 0.74, hy - fh * 0.94),
                       (hx - 12 * s, hy - fh * 1.26), (hx + fw * 0.82, hy - fh * 0.88),
                       (hx + fw * 1.06, hy - 28 * s), (hx + fw * 0.88, hy - fh * 0.34),
                       (hx + 12 * s, hy - fh * 0.64), (hx - fw * 0.88, hy - fh * 0.32)]),
               fill=(28, 21, 17, 255))
    dr.polygon(smooth([(hx - fw * 0.55, hy - fh * 1.1), (hx + fw * 0.22, hy - fh * 1.22),
                       (hx + fw * 0.9, hy - fh * 0.66), (hx + fw * 0.56, hy - fh * 0.7)]),
               fill=(62, 48, 38, 255))
    return layer, (hx, hy, fw, fh)


# ============================================================ FRIEND
def draw_friend(f, p):
    w, h = W * SS, H * SS
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(layer)
    alpha_fade = p.get("fade", 0.0)
    glow = p.get("glow", 1.0) * (1 - alpha_fade * 0.85)
    if glow < 0.02:
        return layer, None
    s = p.get("scale", 1.0) * SS
    x, y = p["x"] * w, p["y"] * h + math.sin(f * 0.09) * 14 * s
    body = mix((255, 214, 148), (255, 248, 232), 0.25 + alpha_fade * 0.6)
    smile = p.get("smile", 0.75)
    eyes = max(0.08, p.get("eyes", 0.9))

    dr.polygon(smooth([(x - 130 * s, y + 66 * s), (x - 121 * s, y - 66 * s),
                       (x - 57 * s, y - 165 * s), (x + 57 * s, y - 165 * s),
                       (x + 121 * s, y - 66 * s), (x + 130 * s, y + 66 * s),
                       (x + 77 * s, y + 143 * s), (x, y + 165 * s),
                       (x - 77 * s, y + 143 * s)]), fill=body + (255,))
    for side in (-1, 1):
        dr.polygon([(x + side * 68 * s, y - 145 * s),
                    (x + side * 119 * s, y - 216 * s),
                    (x + side * 106 * s, y - 119 * s)], fill=body + (255,))
        dr.ellipse([x + side * 145 * s - 33 * s, y + 44 * s,
                    x + side * 145 * s + 33 * s, y + 116 * s], fill=body + (255,))
    # face
    for side in (-1, 1):
        ex = x + side * 48 * s
        ey = y - 37 * s
        dr.ellipse([ex - 22 * s, ey - 27 * s * eyes, ex + 22 * s, ey + 27 * s * eyes],
                   fill=(66, 42, 27, 255))
        dr.ellipse([ex - 9 * s, ey - 21 * s * eyes, ex + 1 * s, ey - 8 * s * eyes],
                   fill=(255, 255, 252, 255))
    mc = smile * 18 * s
    dr.arc([x - 33 * s, y + 5 * s - mc, x + 33 * s, y + 49 * s + mc],
           start=8, end=172, fill=(122, 72, 42, 255), width=max(2, int(6 * s)))
    for side in (-1, 1):
        dr.ellipse([x + side * 72 * s - 16 * s, y - 7 * s,
                    x + side * 72 * s + 16 * s, y + 21 * s], fill=(255, 168, 128, 120))
    # sparkles
    rng = np.random.default_rng(500 + f)
    for i in range(int(10 * (1 - alpha_fade) + 16 * alpha_fade)):
        a = rng.uniform(0, 2 * math.pi)
        rad = rng.uniform(130, 290) * s
        sx, sy = x + math.cos(a) * rad, y + math.sin(a) * rad
        r = rng.uniform(3, 10) * s
        dr.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 238, 194, 220))
    return layer, (x, y, 150 * s, glow)


# ============================================================ per-frame acting
# ============================================================ V5 PAINTERLY ENGINE (2026-12-20)
# ROOT-CAUSE fix for flat-vector rejection: forms get VOLUME from radial light,
# soft edges, and light-interaction (phone glow lights the character; window = cool rim).

_GRID_CACHE = {}


def _get_grid(h, w):
    key = (h, w)
    if key not in _GRID_CACHE:
        _GRID_CACHE[key] = np.mgrid[0:h, 0:w].astype(np.float32)
    return _GRID_CACHE[key]


def _pmask(size, fn, blur=0.0):
    m = Image.new("L", size, 0)
    fn(ImageDraw.Draw(m))
    if blur > 0:
        half = m.resize((size[0] // 2, size[1] // 2), Image.BILINEAR)
        half = half.filter(ImageFilter.GaussianBlur(blur * 0.5))
        m = half.resize(size, Image.BILINEAR)
    return np.asarray(m, np.float32) / 255.0


def _lit(canvas, mask, base, lit, dark, lcx, lcy, rad, grid, power=1.25):
    xx, yy = grid
    d = np.clip(np.sqrt((xx - lcx) ** 2 + (yy - lcy) ** 2) / max(rad, 1.0), 0, 1) ** power
    col = (np.array(lit, np.float32) * (1.0 - d)[..., None] +
           np.array(dark, np.float32) * d[..., None])
    col = col * 0.84 + np.array(base, np.float32) * 0.16
    m3 = mask[..., None]
    return canvas * (1.0 - m3) + col * m3


def draw_him_v5(f, p):
    """Painterly character: every form lit by phone-warm + window-cool lights."""
    w, h = W * SS, H * SS
    s = p["scale"] * SS
    x, y = p["x"] * w, p["y"] * h
    eyes = max(0.05, p.get("eyes", 0.8))
    brow = p.get("brow", 0.0)
    smile = p.get("smile", 0.3)
    turn = p.get("head_turn", 0.0)
    look = p.get("looking", 0.0)
    arm_heart = p.get("arm_heart", 0.0)
    dawn = p.get("dawn", 0.0)
    grid = _get_grid(h, w)

    canvas = np.zeros((h, w, 3), np.float32)
    alpha = np.zeros((h, w), np.float32)

    def paint(mask_fn, base, lit, dark, lcx, lcy, rad, blur=1.2, power=1.25):
        nonlocal canvas, alpha
        m = _pmask((w, h), mask_fn, blur)
        # SPEED: operate only on the mask bounding box (v5 hot-path fix)
        ys, xs = np.nonzero(m > 0.004)
        if ys.size == 0:
            return
        y0, y1 = max(0, ys.min() - 2), min(h, ys.max() + 3)
        x0, x1 = max(0, xs.min() - 2), min(w, xs.max() + 3)
        sub_grid = (grid[0][y0:y1, x0:x1], grid[1][y0:y1, x0:x1])
        canvas[y0:y1, x0:x1] = _lit(canvas[y0:y1, x0:x1], m[y0:y1, x0:x1],
                                    base, lit, dark, lcx, lcy, rad, sub_grid, power)
        alpha[y0:y1, x0:x1] = np.maximum(alpha[y0:y1, x0:x1], m[y0:y1, x0:x1])

    phx_probe = x + 20 * s
    phone_c = (x + 20 * s, y + 120 * s)
    warm_l = mix((255, 196, 150), (255, 214, 178), dawn)
    skin_b = mix((198, 148, 116), (216, 178, 152), dawn * 0.5)

    # ---- legs + torso + hood (dark cloth: cool rim + warm phone bounce)
    paint(lambda d: d.polygon(smooth([(x - 300 * s, y + 360 * s), (x - 80 * s, y + 280 * s),
                                      (x + 200 * s, y + 315 * s), (x + 360 * s, y + 375 * s),
                                      (x + 335 * s, y + 455 * s), (x - 290 * s, y + 455 * s)]), fill=255),
          (30, 34, 48), (58, 66, 92), (16, 18, 28), x + 240 * s, y - 60 * s, 620 * s, blur=2.0)
    paint(lambda d: d.polygon(smooth([(x - 285 * s, y + 45 * s), (x - 245 * s, y - 125 * s),
                                      (x - 125 * s, y - 215 * s), (x + 125 * s, y - 215 * s),
                                      (x + 245 * s, y - 125 * s), (x + 285 * s, y + 45 * s),
                                      (x + 268 * s, y + 365 * s), (x - 268 * s, y + 365 * s)]), fill=255),
          (26, 29, 41), (74, 82, 110), (13, 15, 23), x + 210 * s, y - 130 * s, 560 * s, blur=2.2)
    for a, b in (((x - 190 * s, y + 30 * s), (x - 140 * s, y + 330 * s)),
                 ((x + 175 * s, y + 50 * s), (x + 125 * s, y + 340 * s)),
                 ((x - 55 * s, y + 70 * s), (x - 30 * s, y + 230 * s))):
        paint(lambda d, a=a, b=b: d.line([a, b], fill=255, width=int(26 * s)),
              (16, 18, 27), (22, 25, 36), (10, 11, 18), a[0], a[1], 260 * s, blur=6.0)
    paint(lambda d: d.polygon(smooth([(x - 170 * s, y - 150 * s), (x, y - 240 * s),
                                      (x + 170 * s, y - 150 * s), (x + 150 * s, y - 60 * s),
                                      (x + 120 * s, y - 90 * s), (x - 120 * s, y - 90 * s),
                                      (x - 150 * s, y - 60 * s)]), fill=255),
          (21, 23, 33), (56, 62, 86), (11, 12, 19), x + 180 * s, y - 200 * s, 420 * s, blur=2.0)

    # ---- arms
    ra1 = (x + (285 - 120 * p.get("arm_phone", 1.0)) * s,
           y + (105 + 130 * (1 - p.get("arm_phone", 1.0))) * s)
    ra2 = (x + (45 - 30 * arm_heart) * s, y + (205 - 70 * arm_heart) * s)
    la1 = (x - 285 * s, y + 120 * s)
    la2 = (x - (45 + 10 * arm_heart) * s, y + (205 - 70 * arm_heart) * s)
    for a0, a1, a2 in ((x + 195 * s, y - 110 * s), ra1, ra2), ((x - 195 * s, y - 110 * s), la1, la2):
        paint(lambda d, a=a0, b=a1: d.line([a, b], fill=255, width=int(92 * s)),
              (24, 27, 38), (66, 73, 98), (12, 13, 21), x + 200 * s, y - 120 * s, 520 * s, blur=3.0)
        paint(lambda d, a=a1, b=a2: d.line([a, b], fill=255, width=int(78 * s)),
              (24, 27, 38), (70, 77, 102), (12, 13, 21), phone_c[0], phone_c[1], 300 * s, blur=3.0)
    for (ax, ay), ang in ((ra1, 0.9), (la1, -0.9)):
        def tat(d, ax=ax, ay=ay, ang=ang):
            for k in range(3):
                ox = ax + math.cos(ang) * k * 20 * s
                oy = ay + math.sin(ang) * k * 20 * s
                d.ellipse([ox - 11 * s, oy - 11 * s, ox + 11 * s, oy + 11 * s],
                          outline=255, width=max(1, int(4 * s)))
            d.line([ax - 28 * s, ay - 10 * s, ax + 28 * s, ay + 10 * s], fill=255,
                   width=max(1, int(5 * s)))
        paint(tat, (20, 15, 12), (30, 22, 18), (12, 9, 7), phone_c[0], phone_c[1], 340 * s, blur=0.8)

    # ---- phone + hands (fingers over phone)
    phx, phy = (ra2[0] + la2[0]) / 2 - 12 * s, ra2[1] - 78 * s
    paint(lambda d: d.rounded_rectangle([phx - 42 * s, phy - 78 * s, phx + 42 * s, phy + 78 * s],
                                        radius=int(14 * s), fill=255),
          (26, 24, 30), (60, 58, 66), (12, 11, 15), phx, phy, 260 * s, blur=1.0)
    paint(lambda d: d.rounded_rectangle([phx - 35 * s, phy - 70 * s, phx + 35 * s, phy + 70 * s],
                                        radius=int(10 * s), fill=255),
          (250, 232, 218), (255, 248, 240), (214, 186, 170), phx, phy + 30 * s, 220 * s, blur=1.0, power=1.0)
    paint(lambda d: d.rounded_rectangle([phx - 28 * s, phy - 42 * s, phx + 2 * s, phy - 16 * s],
                                        radius=int(7 * s), fill=255),
          (250, 188, 168), (255, 214, 196), (214, 150, 132), phx, phy, 200 * s, blur=1.0)
    paint(lambda d: d.rounded_rectangle([phx - 8 * s, phy - 2 * s, phx + 28 * s, phy + 22 * s],
                                        radius=int(7 * s), fill=255),
          (196, 214, 246), (222, 236, 255), (156, 178, 216), phx, phy, 200 * s, blur=1.0)
    for hx, hy in (ra2, la2):
        outward = 1 if hx > x else -1
        paint(lambda d, hx=hx, hy=hy: d.ellipse([hx - 34 * s, hy - 22 * s, hx + 34 * s, hy + 30 * s], fill=255),
              skin_b, warm_l, (96, 62, 48), phx, phy, 190 * s, blur=1.6)
        for k in range(4):
            fx = phx + outward * (32 - k * 10) * s
            fy = phy + 74 * s + (k % 2) * 4 * s
            fl = (26 - k * 3) * s
            paint(lambda d, fx=fx, fy=fy, fl=fl: d.rounded_rectangle(
                [fx - 8 * s, fy - fl, fx + 8 * s, fy + 12 * s], radius=int(8 * s), fill=255),
                skin_b, warm_l, (110, 72, 56), phx, phy, 170 * s, blur=1.2)
        paint(lambda d: d.rounded_rectangle(
            [phx + outward * 42 * s - 9 * s, phy + 30 * s, phx + outward * 42 * s + 9 * s, phy + 72 * s],
            radius=int(9 * s), fill=255),
            skin_b, warm_l, (110, 72, 56), phx, phy, 170 * s, blur=1.2)

    # ---- neck + head (skin volume: warm phone below, cool window above)
    hx, hy = x + turn * 52 * s, y - 305 * s
    paint(lambda d: d.polygon([(x - 58 * s, y - 195 * s), (x + 58 * s, y - 195 * s),
                               (x + 50 * s, y - 272 * s), (x - 50 * s, y - 272 * s)], fill=255),
          skin_b, warm_l, (86, 60, 50), phx, phy, 240 * s, blur=3.0)
    fw, fh = 132 * s, 158 * s
    paint(lambda d: d.polygon(smooth([(hx - fw, hy - 22 * s), (hx - fw * 0.82, hy - fh * 0.82),
                                      (hx, hy - fh), (hx + fw * 0.82, hy - fh * 0.82),
                                      (hx + fw, hy - 22 * s), (hx + fw * 0.76, hy + fh * 0.66),
                                      (hx, hy + fh), (hx - fw * 0.76, hy + fh * 0.66)]), fill=255),
          skin_b, mix(warm_l, (255, 224, 196), 0.3), (92, 66, 62), phx, phy - 60 * s, 300 * s, blur=2.0, power=1.05)
    paint(lambda d: d.ellipse([hx - fw * 0.72, hy + fh * 0.10, hx - fw * 0.12, hy + fh * 0.52], fill=255),
          (226, 150, 124), (240, 176, 146), (168, 104, 92), phx, phy - 40 * s, 260 * s, blur=7.0)
    paint(lambda d: d.ellipse([hx + fw * 0.12, hy + fh * 0.10, hx + fw * 0.72, hy + fh * 0.52], fill=255),
          (212, 132, 112), (228, 160, 132), (150, 92, 84), phx, phy - 40 * s, 260 * s, blur=7.0)
    paint(lambda d: d.ellipse([hx - fw * 0.8, hy + fh * 0.66, hx + fw * 0.8, hy + fh * 1.02], fill=255),
          (118, 82, 68), (150, 108, 88), (72, 50, 44), phx, phy - 20 * s, 300 * s, blur=8.0)
    for side in (-1, 1):
        paint(lambda d, side=side: d.ellipse([hx + side * fw - 18 * s, hy - 20 * s,
                                              hx + side * fw + 18 * s, hy + 30 * s], fill=255),
              skin_b, warm_l, (120, 84, 70), phx, phy, 240 * s, blur=1.6)
    paint(lambda d: d.ellipse([hx - fw - 9 * s, hy + 26 * s, hx - fw + 9 * s, hy + 52 * s],
                              outline=255, width=max(1, int(5 * s))),
          (212, 178, 112), (244, 216, 156), (150, 118, 70), phx, phy, 260 * s, blur=1.0)

    # beard (soft-edged dark form, warm rim toward phone)
    paint(lambda d: d.polygon(smooth([(hx - fw * 0.94, hy - 8 * s), (hx - fw * 0.62, hy + fh * 0.64),
                                      (hx, hy + fh * 1.04), (hx + fw * 0.62, hy + fh * 0.64),
                                      (hx + fw * 0.94, hy - 8 * s), (hx + fw * 0.8, hy + fh * 0.14),
                                      (hx, hy + fh * 0.44), (hx - fw * 0.8, hy + fh * 0.14)]), fill=255),
          (40, 28, 22), (84, 58, 42), (18, 12, 10), phx, phy - 90 * s, 300 * s, blur=3.5)
    paint(lambda d: d.polygon(smooth([(hx - 52 * s, hy + 32 * s), (hx, hy + 21 * s),
                                      (hx + 52 * s, hy + 32 * s), (hx, hy + 50 * s)]), fill=255),
          (46, 32, 25), (82, 56, 40), (22, 15, 12), phx, phy - 90 * s, 300 * s, blur=3.0)
    mc = smile * 22 * s
    paint(lambda d: d.arc([hx - 40 * s, hy + 24 * s - mc, hx + 48 * s, hy + 62 * s + mc],
                          start=24 + int(smile * 14), end=156 - int(smile * 14), fill=255,
                          width=max(2, int(8 * s))),
          (128, 72, 62), (168, 98, 84), (84, 46, 42), phx, phy - 80 * s, 260 * s, blur=2.2)
    paint(lambda d: d.polygon([(hx + turn * 12 * s - 7 * s, hy - 8 * s),
                               (hx + turn * 18 * s - 9 * s, hy + 26 * s),
                               (hx + turn * 18 * s + 9 * s, hy + 26 * s),
                               (hx + turn * 12 * s + 7 * s, hy - 8 * s)], fill=255),
          (196, 138, 112), (226, 172, 140), (140, 94, 82), phx, phy - 70 * s, 240 * s, blur=4.5)

    # eyes: SMALL soft forms (v5 uncanny-fix) — warm sclera, radial iris, soft lids
    for side in (-1, 1):
        ex = hx + side * 50 * s + turn * 18 * s
        ey = hy - 34 * s
        eo = eyes
        ew, eh = 24 * s, 13.5 * s * eo
        paint(lambda d, ex=ex, ey=ey, ew=ew, eh=eh: d.ellipse([ex - ew, ey - eh, ex + ew, ey + eh], fill=255),
              (228, 216, 206), (244, 236, 228), (162, 144, 136), phx, phy - 130 * s, 330 * s, blur=1.0, power=1.0)
        px = ex + (look + turn * 0.7) * 7 * s
        ir = eh * 0.80  # anatomy fix: iris fits INSIDE sclera (v5 hollow-eye root cause)

        def iris_fn(d, px=px, ir=ir):
            d.ellipse([px - ir, ey - ir, px + ir, ey + ir], fill=255)          # iris
            d.ellipse([px - ir * 0.42, ey - ir * 0.42, px + ir * 0.42, ey + ir * 0.42], fill=255)  # pupil

        paint(iris_fn, (116, 80, 52), (162, 116, 74), (58, 38, 26), px, ey - ir * 0.45, ir * 2.2,
              blur=0.8, power=1.0)
        # iris bottom light (wet look) + big upper-left catchlight
        paint(lambda d, px=px, ir=ir: d.ellipse(
            [px - ir * 0.55, ey + ir * 0.05, px + ir * 0.55, ey + ir * 0.75], fill=255),
            (196, 150, 104), (224, 182, 132), (150, 108, 72), px, ey, ir * 3, blur=1.4)
        paint(lambda d, px=px, ir=ir: d.ellipse(
            [px - ir * 0.62, ey - ir * 0.68, px - ir * 0.10, ey - ir * 0.16], fill=255),
            (252, 249, 244), (255, 255, 255), (226, 218, 208), px, ey, ir * 3, blur=0.7)
        # upper lash line (top edge only) + soft lid shadow inside top of sclera
        paint(lambda d, ex=ex, ey=ey, ew=ew, eh=eh: d.arc(
            [ex - ew - 2 * s, ey - eh - 4 * s, ex + ew + 2 * s, ey + eh * 0.9],
            start=196, end=344, fill=255, width=max(2, int(5 * s))),
            (74, 52, 42), (108, 76, 60), (40, 28, 22), phx, phy - 130 * s, 330 * s, blur=1.6)
        paint(lambda d, ex=ex, ey=ey, ew=ew, eh=eh: d.ellipse(
            [ex - ew * 0.92, ey - eh * 1.05, ex + ew * 0.92, ey - eh * 0.12], fill=255),
            (150, 122, 108), (182, 152, 134), (112, 90, 80), phx, phy - 130 * s, 330 * s, blur=3.0)
        b0 = ey - 32 * s - brow * 11 * s
        paint(lambda d, ex=ex, b0=b0, side=side: d.line(
            [ex - 31 * s, b0 + side * 4 * s + brow * 3 * s, ex + 27 * s, b0 - side * 7 * s - brow * 6 * s],
            fill=255, width=max(2, int(8 * s))),
            (36, 26, 20), (66, 46, 34), (18, 12, 10), phx, phy - 130 * s, 330 * s, blur=2.2)

    # hair (dark volume + warm sheen)
    paint(lambda d: d.polygon(smooth([(hx - fw * 1.04, hy - 34 * s), (hx - fw * 0.74, hy - fh * 0.94),
                                      (hx - 12 * s, hy - fh * 1.26), (hx + fw * 0.82, hy - fh * 0.88),
                                      (hx + fw * 1.06, hy - 28 * s), (hx + fw * 0.88, hy - fh * 0.34),
                                      (hx + 12 * s, hy - fh * 0.64), (hx - fw * 0.88, hy - fh * 0.32)]), fill=255),
          (30, 22, 17), (86, 62, 42), (14, 10, 8), x + 220 * s, hy - fh * 0.9, 420 * s, blur=2.6)
    paint(lambda d: d.polygon(smooth([(hx - fw * 0.55, hy - fh * 1.1), (hx + fw * 0.22, hy - fh * 1.22),
                                      (hx + fw * 0.9, hy - fh * 0.66), (hx + fw * 0.56, hy - fh * 0.7)]), fill=255),
          (62, 44, 30), (116, 84, 54), (30, 21, 15), x + 220 * s, hy - fh * 0.95, 400 * s, blur=4.0)

    # LIGHT INTERACTION: phone glow falls on character + cool window rim
    xx, yy = grid
    gd = np.clip(np.sqrt((xx - phx) ** 2 + (yy - phy) ** 2) / (330 * s), 0, 1)
    warmfall = ((1.0 - gd) ** 2 * 26.0)[..., None] * np.array([1.0, 0.72, 0.5], np.float32)
    canvas = canvas + warmfall * alpha[..., None]
    rim = np.clip((xx - (x + 120 * s)) / (260 * s), 0, 1) * np.clip((yy - y + 340 * s) / (300 * s), 0, 1)
    canvas = canvas + (rim * (14.0 + 22.0 * dawn))[..., None] * np.array([0.6, 0.72, 1.0], np.float32) * alpha[..., None]

    out = np.dstack([np.clip(canvas, 0, 255), np.clip(alpha * 255, 0, 255)]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def draw_friend_v5(f, p):
    """Painterly spirit: soft radial light body (painted glow, not sticker)."""
    w, h = W * SS, H * SS
    s = p["scale"] * SS
    cx, cy = p["x"] * w, p["y"] * h
    r = 66 * s * (1.0 + 0.04 * math.sin(f * 0.12))
    fade = 1.0 - p.get("fade", 0.0) * 0.92
    glow = p.get("glow", 1.0)
    yy, xx = _get_grid(h, w)
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    body = np.clip(1.0 - (d - r * 0.72) / (r * 0.6), 0, 1) ** 1.5
    core = np.clip(1.0 - d / (r * 1.9), 0, 1) ** 2.2
    halo = np.clip(1.0 - d / (r * 3.4), 0, 1) ** 2.6
    rgb = (np.array([255, 250, 242], np.float32) * body[..., None] * 0.9 +
           np.array([255, 236, 214], np.float32) * core[..., None] * 0.35 +
           np.array([255, 224, 190], np.float32) * halo[..., None] * 0.28 * glow)
    a = np.clip(body * 0.96 + core * 0.3 + halo * 0.22 * glow, 0, 1) * fade
    out = np.dstack([np.clip(rgb, 0, 255), a * 255]).astype(np.uint8)
    img = Image.fromarray(out, "RGBA")
    dr = ImageDraw.Draw(img, "RGBA")
    if fade > 0.25:
        eo = int(11 * s)
        for side in (-1, 1):
            dr.ellipse([cx + side * 20 * s - eo, cy - 14 * s - eo * 0.7,
                        cx + side * 20 * s + eo, cy - 14 * s + eo * 0.7],
                       fill=(96, 62, 42, int(220 * fade)))
            dr.ellipse([cx + side * 20 * s - eo * 0.4, cy - 18 * s - eo * 0.7,
                        cx + side * 20 * s + eo * 0.15, cy - 16 * s - eo * 0.25],
                       fill=(255, 252, 246, int(200 * fade)))
        dr.arc([cx - 16 * s, cy + 2 * s, cx + 16 * s, cy + 26 * s], start=15, end=165,
               fill=(148, 92, 66, int(220 * fade)), width=max(2, int(5 * s)))
        for sx in (-1, 1):
            dr.ellipse([cx + sx * 34 * s - 10 * s, cy + 2 * s, cx + sx * 34 * s + 10 * s, cy + 18 * s],
                       fill=(255, 176, 150, int(120 * fade)))
        for side in (-1, 1):
            dr.ellipse([cx + side * 52 * s - 15 * s, cy + 26 * s, cx + side * 52 * s + 15 * s, cy + 58 * s],
                       fill=(255, 248, 238, int(180 * fade)))
        for side in (-1, 1):
            dr.polygon([(cx + side * 22 * s - 16 * s, cy - r * 0.82),
                        (cx + side * 22 * s + 4 * s, cy - r * 0.86),
                        (cx + side * 22 * s - 6 * s, cy - r * 1.18)],
                       fill=(255, 248, 238, int(190 * fade)))
    return img

def acting(f):
    """Return him params, friend params, dawn, grade-tint."""
    sname, f0, f1, cx, cy, z = shot_of(f)
    t = ramp(f, f0, f1)
    dawn = ramp(f, 576, 664)
    him = dict(x=0.335, y=0.575, scale=0.95, head_turn=-0.12, eyes=0.75,
               brow=0.0, smile=0.3, arm_phone=1.0, arm_heart=0.0,
               looking=0.0, dawn=dawn)
    fr = dict(x=0.62, y=0.33, scale=0.52, glow=0.0, fade=0.0, smile=0.75, eyes=0.9)

    if sname == "S01_WIDE":
        him.update(eyes=lerp(0.42, 0.38, t), brow=lerp(-0.65, -0.55, t),
                   smile=lerp(-0.35, -0.3, t), looking=-0.4)
    elif sname == "S02_CU_FACE":
        him.update(eyes=0.38, brow=-0.55, smile=-0.3, looking=-0.35,
                   head_turn=-0.18)
    elif sname == "S03_INS_PH":
        him.update(eyes=0.38, brow=-0.5, smile=-0.28)
    elif sname == "S04_CU_EYES":
        him.update(eyes=lerp(0.4, 0.95, t), brow=lerp(-0.5, 0.55, t),
                   smile=lerp(-0.28, 0.1, t), looking=0.5, head_turn=lerp(-0.18, 0.15, t))
    elif sname == "S05_GLOW_IN":
        him.update(eyes=0.92, brow=0.5, smile=0.12, looking=0.55, head_turn=0.22)
        fr.update(x=lerp(0.92, 0.72, t), y=0.30, glow=lerp(0.25, 0.7, t))
    elif sname == "S06_FR_CU":
        him.update(eyes=0.85, brow=0.3, smile=0.22, looking=0.6, head_turn=0.26)
        fr.update(x=0.66, y=0.32, scale=0.62, glow=0.85, smile=lerp(0.6, 0.9, t))
    elif sname == "S07_TWO_MD":
        him.update(eyes=0.8, brow=0.15, smile=lerp(0.22, 0.42, t),
                   looking=0.55, head_turn=lerp(0.26, 0.3, t))
        fr.update(x=lerp(0.66, 0.6, t), y=0.345, glow=1.0)
    elif sname == "S08_CU_RECOG":
        him.update(eyes=0.7, brow=0.05, smile=lerp(0.42, 0.68, t),
                   looking=0.35, head_turn=lerp(0.3, 0.18, t))
        fr.update(x=0.555, y=0.335, glow=1.0)
    elif sname == "S09_SMILE_PEAK":
        him.update(eyes=0.62, brow=0.02, smile=lerp(0.68, 0.9, t),
                   looking=0.2, head_turn=0.12)
        fr.update(x=0.585, y=0.335, scale=0.55, glow=1.0, smile=0.95)
    elif sname == "S10_WIDE_RAIN":
        him.update(eyes=0.6, smile=lerp(0.9, 0.55, t), head_turn=-0.05,
                   looking=-0.15)
        fr.update(x=0.575, y=0.30, glow=1.0)
    elif sname == "S11_SHOULDER":
        him.update(eyes=0.58, smile=0.55, head_turn=0.05, looking=0.05)
        fr.update(x=0.565, y=0.27, scale=0.5, glow=1.0, smile=0.85)
    elif sname == "S12_CU_DAWN":
        him.update(eyes=lerp(0.58, 0.78, t), smile=lerp(0.55, 0.66, t),
                   looking=0.0, head_turn=lerp(0.05, -0.04, t))
        fr.update(x=0.52, y=lerp(0.27, 0.24, t), glow=1.0, fade=lerp(0.0, 0.45, t))
    elif sname == "S13_INS_FADE":
        him.update(eyes=0.72, smile=0.62, arm_phone=0.3, arm_heart=0.55)
        fr.update(x=0.40, y=0.55, scale=0.60, glow=1.0, fade=lerp(0.30, 0.88, t))
    else:  # S14_WIDE_END
        him.update(eyes=0.78, smile=0.62, arm_phone=0.12, arm_heart=1.0)
        fr.update(glow=0.0, fade=1.0)

    cam = (cx, cy, z)
    return him, fr, dawn, cam, sname


# ============================================================ render frame
def render_frame(f: int) -> Image.Image:
    him_p, fr_p, dawn, cam, sname = acting(f)
    scene = draw_scene(f, dawn)

    him_layer = draw_him_v5(f, him_p)
    scene = Image.alpha_composite(scene.convert("RGBA"), him_layer)
    fr_on = fr_p.get("glow", 0) > 0 or fr_p.get("fade", 0) < 1
    if fr_on and fr_p.get("glow", 1.0) > 0.02:
        fr_layer = draw_friend_v5(f, fr_p)
        scene = Image.alpha_composite(scene, fr_layer)
        fr_info = (fr_p["x"] * W * SS, fr_p["y"] * H * SS,
                   66 * fr_p["scale"] * SS, fr_p.get("glow", 1.0))
    else:
        fr_info = None

    img = scene.convert("RGB")
    a = np.asarray(img, np.float32)
    # painterly light passes
    if fr_info is not None:
        fx, fy, frad, g = fr_info
        a = radial_glow(a, fx, fy, frad * 2.4, (255, 198, 120), 0.30 * g, 1.7)
    # phone glow light on him
    a = radial_glow(a, him_p["x"] * W * SS, (him_p["y"] + 0.11) * H * SS,
                    240 * SS, (255, 150, 185), 0.16, 1.9)
    # dawn ambience
    if dawn > 0:
        a = radial_glow(a, W * SS * 0.75, H * SS * 0.18, W * SS * 0.9,
                        (255, 214, 178), 0.22 * dawn, 1.4)
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

    # camera crop + gentle drift
    cx, cy, z = cam
    drift = 0.006 * math.sin(f * 0.03 + (0 if sname.startswith(("S01", "S10", "S14")) else 1))
    iw, ih = img.size
    cw, ch = int(iw / z), int(ih / z)
    x0 = int((iw - cw) * min(0.92, max(0.0, cx + drift)))
    y0 = int((ih - ch) * min(0.92, max(0.0, cy + drift * 0.6)))
    img = img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)

    # post: bloom, grade, vignette, grain (painterly finish)
    img = bloom(img, thresh=165, blur=24, strength=0.5)
    if dawn > 0:
        img = grade(img, lift=(0.02 * dawn, 0.012 * dawn, 0.0),
                    gain=(1.0, 0.985, 0.95), gamma=0.98)
    else:
        img = grade(img, lift=(0.008, 0.012, 0.03), gain=(1.02, 0.99, 1.03), gamma=1.02)
    img = vignette(img, 0.30)
    img = grain(img, 5.0, seed=f)
    return img


# ============================================================ audio (v2 richer)
def synth_audio(path: Path, dur: float) -> None:
    sr = 44100
    n = int(sr * dur)
    t = np.arange(n) / sr
    audio = np.zeros(n)
    rng = np.random.default_rng(3)
    rain = np.convolve(rng.normal(0, 1, n), np.ones(28) / 28, mode="same") * 0.05
    audio += rain
    # music-box melody (A minor), beats aligned to shots
    notes = [(0.4, 220, 2.0), (2.2, 220, 1.2), (3.4, 261.6, 1.6), (5.2, 246.9, 1.4),
             (6.6, 329.6, 1.8), (8.4, 392, 2.0), (10.2, 329.6, 1.6), (11.8, 294, 1.8),
             (13.6, 261.6, 1.6), (15.4, 329.6, 2.2), (17.2, 440, 2.4), (19.2, 392, 2.6),
             (21.2, 329.6, 2.2), (23.2, 294, 2.0), (25.0, 261.6, 2.2), (26.4, 220, 2.8)]
    for start, freq, ln in notes:
        i0 = int(start * sr)
        i1 = min(n, i0 + int(ln * sr))
        if i0 >= n:
            continue
        tt = np.arange(i1 - i0) / sr
        env = np.exp(-tt * 1.4) * (1 - np.exp(-tt * 70))
        tone = (np.sin(2 * np.pi * freq * tt) * 0.72 +
                np.sin(2 * np.pi * freq * 2 * tt) * 0.2 +
                np.sin(2 * np.pi * freq * 3.01 * tt) * 0.08)
        audio[i0:i1] += tone * env * 0.15
    # v2.3 audio warmth: continuous soft sub-drone (whole piece) — fixes thin low-end (was 0.06)
    tt_all = np.arange(n) / sr
    sub = (np.sin(2 * np.pi * 55 * tt_all) * 0.030 +
           np.sin(2 * np.pi * 110 * tt_all + 0.7) * 0.022 +
           np.sin(2 * np.pi * 82.4 * tt_all + 1.3) * 0.016)
    sub_env = 0.55 + 0.45 * np.sin(2 * np.pi * 0.06 * tt_all - 1.2)  # slow breathing swell
    audio += sub * sub_env
    # warm pad swell (peace peak 18-24s) + dawn shimmer (25-28s)
    i0, i1 = int(17.5 * sr), min(n, int(24.5 * sr))
    tt = np.arange(i1 - i0) / sr
    audio[i0:i1] += np.sin(2 * np.pi * 110 * tt) * np.sin(2 * np.pi * 0.12 * tt) * 0.075
    i0, i1 = int(24.5 * sr), n
    tt = np.arange(i1 - i0) / sr
    audio[i0:i1] += (np.sin(2 * np.pi * 880 * tt) * 0.02 + np.sin(2 * np.pi * 1320 * tt) * 0.012) * np.exp(-tt * 0.5)
    rms = np.sqrt(np.mean(audio ** 2)) + 1e-9
    audio *= 0.125 / rms
    audio = np.tanh(audio * 1.1) * 0.92
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


# ============================================================ main
def run(test: bool) -> int:
    import imageio_ffmpeg
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    frames_dir = OUT_DIR / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    # checkpoint-resume (2026-12-21): frames are the checkpoint — skip ones already
    # on disk IF the stamp matches this render code version (stale frames = wiped,
    # never mixed). Bump STAMP whenever draw code changes.
    STAMP = "v5b-eye-e7ea67f"
    stamp_file = frames_dir / ".stamp"
    resume = stamp_file.exists() and stamp_file.read_text().strip() == STAMP
    if not resume:
        for old in frames_dir.glob("f*.png"):
            old.unlink()
        stamp_file.write_text(STAMP)
        print("checkpoint: fresh frames dir (stamp reset)", flush=True)
    else:
        kept = len(list(frames_dir.glob("f*.png")))
        print(f"checkpoint: resuming, {kept} frames kept", flush=True)

    picks = [0, 60, 110, 150, 240, 330, 396, 456, 504, 552, 600, 648, 671] if test else range(TOTAL)
    n = 0
    skipped = 0
    for f in picks:
        fp = frames_dir / f"f{f:04d}.png"
        if resume and fp.exists() and fp.stat().st_size > 2000:
            skipped += 1
        else:
            render_frame(f).save(fp)
        n += 1
        if not test and n % 96 == 0:
            print(f"  {n}/{TOTAL} (skipped {skipped})", flush=True)
    print(f"drew {n - skipped} painterly frames ({skipped} resumed from checkpoint)", flush=True)
    print(f"drew {n} painterly frames", flush=True)
    if test:
        return 0

    out = OUT_DIR / "RAAT-KE-MEHMAN-v5.mp4"
    subprocess.run([exe, "-y", "-framerate", str(FPS), "-start_number", "0",
                    "-i", str(frames_dir / "f%04d.png"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-crf", "17",
                    str(OUT_DIR / "video_silent.mp4")], check=True)
    synth_audio(OUT_DIR / "bed.wav", TOTAL / FPS + 0.6)
    # v2.3 FREE mastering: loudnorm -14 LUFS (owner mandate 11, measured not approx)
    bed = OUT_DIR / "bed.wav"
    try:
        mastered = OUT_DIR / "bed-mastered.wav"
        subprocess.run([exe, "-y", "-i", str(bed), "-af",
                        "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "2",
                        str(mastered)], check=True, capture_output=True)
        bed = mastered
    except Exception as e:
        print("[master] loudnorm unavailable, raw bed used:", e)
    subprocess.run([exe, "-y", "-i", str(OUT_DIR / "video_silent.mp4"),
                    "-i", str(bed), "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-shortest", str(out)], check=True)
    v = subprocess.run([exe, "-v", "error", "-i", str(out), "-f", "null", "-"],
                       capture_output=True, text=True)
    if v.returncode != 0:
        print("DECODE VERIFY FAILED", v.stderr[-400:], file=sys.stderr)
        return 2
    print(f"OK {out} ({out.stat().st_size//1024} KB) — decode-verified")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    return run(ap.parse_args().test)


if __name__ == "__main__":
    sys.exit(main())
