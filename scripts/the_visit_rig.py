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
    top = mix((17, 26, 42), (196, 162, 142), dawn * 0.72)
    bot = mix((32, 48, 74), (214, 182, 160), dawn * 0.72)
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
        y = int((rng2.uniform(wy0, wy1) + f * 32 * SS) % (wy1 - wy0)) + wy0
        ln = int(rng2.uniform(26, 130) * SS)
        dr.line([x, y, x + int(ln * 0.14), y + ln], fill=(206, 224, 255, 70), width=max(1, 2 * SS))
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
    # hands (CLEAN) — v2.2: palm shape + finger seams + knuckle shading
    for hx, hy in (ra2, la2):
        dr.ellipse([hx - 38 * s, hy - 26 * s, hx + 38 * s, hy + 30 * s], fill=skin + (255,))
        th = 12 if hx > x else -12
        dr.ellipse([hx + th * s - 15 * s, hy - 12 * s,
                    hx + th * s + 15 * s, hy + 18 * s], fill=skin + (255,))
        dr.ellipse([hx + th * s - 11 * s, hy - 8 * s,
                    hx + th * s + 11 * s, hy + 14 * s], fill=skin_sh + (120,))
        for k in range(3):
            fx = hx + (k - 1) * 13 * s
            dr.line([fx, hy + 4 * s, fx + (1 if hx > x else -1) * 3 * s, hy + 26 * s],
                    fill=skin_sh + (255,), width=max(1, int(2.2 * s)))
        dr.ellipse([hx - 22 * s, hy + 10 * s, hx + 22 * s, hy + 28 * s], fill=skin_sh + (70,))
    # phone + glow
    phx, phy = ra2[0] - 12 * s, ra2[1] - 70 * s
    dr.rounded_rectangle([phx - 40 * s, phy - 72 * s, phx + 40 * s, phy + 72 * s],
                         radius=int(12 * s), fill=(226, 228, 236, 255))
    dr.rounded_rectangle([phx - 32 * s, phy - 63 * s, phx + 32 * s, phy + 63 * s],
                         radius=int(8 * s), fill=(255, 186, 208, 255))
    dr.rounded_rectangle([phx - 24 * s, phy - 40 * s, phx + 24 * s, phy + 22 * s],
                         radius=int(5 * s), fill=(255, 214, 168, 255))
    dr.ellipse([phx - 15 * s, phy - 18 * s, phx - 3 * s, phy - 6 * s], fill=(120, 84, 60, 255))
    dr.ellipse([phx + 3 * s, phy - 16 * s, phx + 15 * s, phy - 4 * s], fill=(140, 96, 68, 255))
    dr.ellipse([phx - 17 * s, phy - 4 * s, phx - 1 * s, phy + 18 * s], fill=(120, 84, 60, 255))
    dr.ellipse([phx + 1 * s, phy - 2 * s, phx + 17 * s, phy + 18 * s], fill=(140, 96, 68, 255))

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

    # beard (full dark, layered)
    dr.polygon(smooth([(hx - fw * 0.94, hy - 8 * s), (hx - fw * 0.62, hy + fh * 0.64),
                       (hx, hy + fh * 1.04), (hx + fw * 0.62, hy + fh * 0.64),
                       (hx + fw * 0.94, hy - 8 * s), (hx + fw * 0.8, hy + fh * 0.14),
                       (hx, hy + fh * 0.44), (hx - fw * 0.8, hy + fh * 0.14)]),
               fill=(34, 25, 20, 255))
    # mustache + mouth
    dr.polygon(smooth([(hx - 52 * s, hy + 32 * s), (hx, hy + 21 * s),
                       (hx + 52 * s, hy + 32 * s), (hx, hy + 50 * s)]),
               fill=(44, 33, 26, 255))
    mc = smile * 25 * s
    dr.arc([hx - 42 * s, hy + 22 * s - mc, hx + 50 * s, hy + 66 * s + mc],
           start=22 + int(smile * 16), end=158 - int(smile * 16),
           fill=(122, 66, 62, 255), width=max(2, int(7 * s)))
    dr.arc([hx - 30 * s, hy + 32 * s - mc * 0.5, hx + 38 * s, hy + 58 * s + mc * 0.5],
           start=30, end=132, fill=(238, 230, 224, 235), width=max(1, int(4 * s)))
    dr.ellipse([hx - 52 * s, hy + 42 * s, hx - 38 * s, hy + 54 * s], fill=(112, 58, 48, 120))
    dr.ellipse([hx + 44 * s, hy + 38 * s, hx + 56 * s, hy + 50 * s], fill=(100, 52, 44, 120))
    dr.arc([hx - 12 * s, hy + 24 * s - mc * 0.3, hx + 12 * s, hy + 40 * s],
           start=200, end=340, fill=(188, 122, 104, 200), width=max(1, int(3 * s)))
    # nose w/ shadow + tip light
    dr.line([hx + turn * 14 * s, hy - 10 * s, hx + turn * 18 * s, hy + 26 * s],
            fill=skin_sh + (255,), width=max(2, int(6 * s)))
    dr.ellipse([hx + turn * 18 * s - 8 * s, hy + 18 * s,
                hx + turn * 18 * s + 8 * s, hy + 32 * s], fill=mix(skin, (255, 230, 210), 0.5) + (140,))

    # eyes (proper construction)
    for side in (-1, 1):
        ex = hx + side * 52 * s + turn * 18 * s
        ey = hy - 36 * s
        eo = eyes
        dr.ellipse([ex - 36 * s, ey - 21 * s * eo, ex + 36 * s, ey + 21 * s * eo],
                   fill=(250, 246, 242, 255))
        px = ex + look * 12 * s + turn * 11 * s
        dr.ellipse([px - 13 * s, ey - 13 * s * eo, px + 13 * s, ey + 13 * s * eo],
                   fill=(58, 42, 34, 255))
        dr.ellipse([px - 6 * s, ey - 13 * s * eo, px + 2 * s, ey - 4 * s * eo],
                   fill=(250, 250, 252, 255))
        dr.ellipse([px + 5 * s, ey + 4 * s * eo, px + 10 * s, ey + 9 * s * eo],
                   fill=(210, 200, 200, 160))
        dr.arc([ex - 37 * s, ey - 23 * s * eo, ex + 37 * s, ey + 14 * s * eo],
               start=183, end=357, fill=(30, 22, 18, 255), width=max(2, int(6 * s)))
        dr.arc([ex - 30 * s, ey - 12 * s * eo, ex + 30 * s, ey + 20 * s * eo],
               start=10, end=170, fill=(120, 90, 78, 110), width=max(1, int(3 * s)))
        # brow (tapered)
        b0 = ey - 40 * s - brow * 13 * s
        dr.line([ex - 34 * s, b0 + side * 5 * s + brow * 4 * s,
                 ex + 31 * s, b0 - side * 9 * s - brow * 7 * s],
                fill=(30, 22, 18, 255), width=max(2, int(8 * s)))
        dr.line([ex - 34 * s, b0 + side * 5 * s + brow * 4 * s,
                 ex - 14 * s, b0 + side * 2 * s + brow * 3 * s],
                fill=(30, 22, 18, 255), width=max(2, int(10 * s)))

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

    him_layer, head = draw_him(f, him_p)
    scene = Image.alpha_composite(scene.convert("RGBA"), him_layer)
    fr_layer, fr_info = draw_friend(f, fr_p)
    scene = Image.alpha_composite(scene, fr_layer)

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

    picks = [0, 60, 110, 150, 240, 330, 396, 456, 504, 552, 600, 648, 671] if test else range(TOTAL)
    n = 0
    for f in picks:
        render_frame(f).save(frames_dir / f"f{f:04d}.png")
        n += 1
        if not test and n % 96 == 0:
            print(f"  {n}/{TOTAL}", flush=True)
    print(f"drew {n} painterly frames", flush=True)
    if test:
        return 0

    out = OUT_DIR / "RAAT-KE-MEHMAN-v2.mp4"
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
