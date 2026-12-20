#!/usr/bin/env python3
"""THE VISIT ("Raat Ke Mehman") — procedural character-animation rig.

Learning source (2026-12-20): IG reel DgzaHXSITD- (V/@vivek_dobarlya) — "Python
code drew every frame" (30 shots / 61s on a laptop). Technique-learn ONLY.

Why procedural: AI keyframe chaining caused identity drift (owner: "ghatiya").
A drawn rig renders the SAME character every frame by construction, gives true
unique per-frame drawings (frame/loop ban compliant — every displayed frame is
drawn from live parameters, never a repeated fixed set), and supports rigged /
hybrid technique (owner-approved options).

Usage:
  python3 -m scripts.the_visit_rig            # full render + audio + verify
  python3 -m scripts.the_visit_rig --test     # 6 probe frames only

Pipeline: draw frames (2x supersampled) -> ffmpeg encode -> synth audio
(rain + music-box piano) -> mux -> decode-verify before any success claim.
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
SS = 2  # supersample factor

# ----------------------------------------------------------------- timeline
# 28s @24fps = 672 frames.  Shots: V01..V06 (production package).
SHOTS = [
    ("V01", 0, 96),     # 0-4s   restless overthinking (floor by window)
    ("V02", 96, 168),   # 4-7s   warm glow noticed
    ("V03", 168, 288),  # 7-12s  friend enters
    ("V04", 288, 432),  # 12-18s first real smile (two-shot)
    ("V05", 432, 576),  # 18-24s rain together — peace peak
    ("V06", 576, 672),  # 24-28s dawn fade, hand on heart
]
TOTAL = 672


# ----------------------------------------------------------------- helpers
def lerp(a, b, t):
    return a + (b - a) * max(0.0, min(1.0, t))


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ramp(f, f0, f1):
    return ease((f - f0) / max(1, (f1 - f0)))


def shade(color, k):
    return tuple(max(0, min(255, int(c * k))) for c in color[:3])


def mix(c1, c2, t):
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1[:3], c2[:3]))


# palette (matched grading: cold blue night -> warm gold -> pale dawn)
SKIN = (216, 165, 133)
SKIN_SH = (176, 128, 100)
BEARD = (36, 27, 22)
HAIR = (30, 22, 18)
HOODIE = (28, 30, 38)
HOODIE_HI = (52, 56, 70)
JEANS = (34, 38, 52)
INK = (26, 20, 16)          # tattoo ink
GOLD = (255, 210, 138)
GOLD_SOFT = (255, 226, 176)
NIGHT_TOP = (18, 28, 44)
NIGHT_BOT = (30, 46, 70)
BOKEH = [(255, 180, 120), (140, 190, 255), (255, 150, 170), (255, 220, 150)]


def smooth_poly(pts, n=None):
    """Catmull-Rom smoothing for painterly-soft shapes."""
    n = n or max(12, len(pts) * 8)
    p = np.asarray(pts, dtype=float)
    ext = np.vstack([p[-1], p, p[0], p[1]])
    out = []
    segs = len(p)
    per = max(2, n // segs)
    for i in range(segs):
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
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3),
            ))
    return out


# ----------------------------------------------------------------- scene
def draw_scene(dr: ImageDraw.ImageDraw, f: int, dawn: float, glow: float):
    """Background: room, rain window w/ city bokeh, bed/floor. Layer order up."""
    W2, H2 = W * SS, H * SS
    # wall gradient
    top = mix(NIGHT_TOP, (226, 196, 176), dawn * 0.85)
    bot = mix(NIGHT_BOT, (240, 214, 192), dawn * 0.85)
    for y in range(0, H2, 8 * SS):
        t = y / H2
        dr.rectangle([0, y, W2, y + 8 * SS], fill=mix(top, bot, t * t))

    # window (right side)
    wx0, wy0, wx1, wy1 = int(W2 * 0.42), int(H2 * 0.06), int(W2 * 0.97), int(H2 * 0.52)
    sky = mix((22, 34, 56), (232, 206, 188), dawn * 0.9)
    dr.rectangle([wx0, wy0, wx1, wy1], fill=sky)
    # skyline silhouettes
    rng = np.random.default_rng(7)
    bx = wx0
    while bx < wx1:
        bw = int(rng.integers(28, 90) * SS)
        bh = int(rng.integers(40, 150) * SS)
        dr.rectangle([bx, wy1 - bh, bx + bw, wy1],
                     fill=mix((30, 44, 70), (150, 130, 128), dawn * 0.8))
        bx += bw + int(rng.integers(4, 18) * SS)
    # bokeh lights
    rngb = np.random.default_rng(21)
    for i in range(46):
        cx = int(rngb.uniform(wx0 + 12 * SS, wx1 - 12 * SS))
        cy = int(rngb.uniform(wy1 - 150 * SS, wy1 - 6 * SS))
        r = int(rngb.uniform(4, 16) * SS)
        c = BOKEH[i % len(BOKEH)]
        a = 0.85 * (1 - dawn * 0.75)
        dr.ellipse([cx - r, cy - r, cx + r, cy + r],
                   fill=mix(sky, c, a))
    # rain streaks on glass (per-frame unique)
    rng2 = np.random.default_rng(1000 + f)
    for i in range(70):
        x = int(rng2.uniform(wx0, wx1))
        y = int((rng2.uniform(wy0, wy1) + f * 30 * SS) % (wy1 - wy0)) + wy0
        ln = int(rng2.uniform(24, 110) * SS)
        dr.line([x, y, x + int(ln * 0.14), y + ln],
                fill=mix(sky, (220, 232, 255), 0.32), width=max(1, 2 * SS))
    # window frame
    fw = 6 * SS
    dr.rectangle([wx0 - fw, wy0 - fw, wx1 + fw, wy1 + fw],
                 outline=mix((70, 78, 96), (170, 150, 140), dawn), width=fw)
    dr.line([((wx0 + wx1) // 2, wy0), ((wx0 + wx1) // 2, wy1)],
            fill=mix((70, 78, 96), (170, 150, 140), dawn), width=fw // 2)

    # floor / bed edge (he sits on floor against bed)
    fy = int(H2 * 0.72)
    dr.rectangle([0, fy, W2, H2], fill=mix((26, 32, 46), (206, 178, 160), dawn * 0.8))
    dr.rectangle([0, fy - 60 * SS, W2, fy], fill=mix((38, 46, 66), (216, 188, 168), dawn * 0.8))
    # soft lamp glow left
    if glow > 0:
        for r in range(int(240 * SS), 0, -int(24 * SS)):
            dr.ellipse([int(W2 * 0.02) - r, int(H2 * 0.40) - r,
                        int(W2 * 0.02) + r, int(H2 * 0.40) + r],
                       fill=mix((20, 28, 44), (255, 200, 130), 0.045 * glow))


# ----------------------------------------------------------------- HIM
def draw_him(dr: ImageDraw.ImageDraw, f: int, p: dict):
    """Parametric rig — same geometry every frame (identity by construction).
    p keys: x, y, scale, head_tilt, head_turn, eyes, brow, smile, mouth,
            arm_phone, arm_heart, phone_glow, looking, leg_bob, dawn
    """
    s = p["scale"] * SS
    x, y = p["x"] * SS, p["y"] * SS
    tilt = p.get("head_tilt", 0.0)
    turn = p.get("head_turn", 0.0)
    eyes = p.get("eyes", 0.8)
    brow = p.get("brow", 0.0)          # -1 sad .. 0 neutral .. 1 raised
    smile = p.get("smile", 0.3)
    arm_phone = p.get("arm_phone", 1.0)
    arm_heart = p.get("arm_heart", 0.0)
    dawn = p.get("dawn", 0.0)

    skin = mix(SKIN, (226, 196, 172), dawn * 0.5)
    skin_sh = mix(SKIN_SH, (196, 164, 142), dawn * 0.5)

    # ---- legs (crossed, sitting on floor)
    lb = p.get("leg_bob", 0.0) * 10 * s
    dr.polygon(smooth_poly([
        (x - 260 * s, y + 330 * s + lb), (x - 60 * s, y + 250 * s),
        (x + 180 * s, y + 285 * s), (x + 320 * s, y + 345 * s),
        (x + 300 * s, y + 415 * s), (x - 250 * s, y + 415 * s),
    ]), fill=JEANS)

    # ---- hoodie torso
    dr.polygon(smooth_poly([
        (x - 250 * s, y + 40 * s), (x - 215 * s, y - 120 * s),
        (x - 110 * s, y - 195 * s), (x + 110 * s, y - 195 * s),
        (x + 215 * s, y - 120 * s), (x + 250 * s, y + 40 * s),
        (x + 235 * s, y + 330 * s), (x - 235 * s, y + 330 * s),
    ]), fill=HOODIE)
    # hoodie shading + folds
    dr.polygon(smooth_poly([
        (x - 215 * s, y - 110 * s), (x - 120 * s, y - 175 * s),
        (x - 60 * s, y + 300 * s), (x - 230 * s, y + 300 * s),
    ]), fill=shade(HOODIE, 0.82))
    for i in range(4):
        fx = x - 120 * s + i * 90 * s
        dr.line([fx, y + 60 * s, fx + 20 * s, y + 280 * s],
                fill=HOODIE_HI, width=max(1, int(2.5 * s)))
    # hood collar
    dr.polygon(smooth_poly([
        (x - 150 * s, y - 165 * s), (x, y - 235 * s), (x + 150 * s, y - 165 * s),
        (x + 95 * s, y - 120 * s), (x, y - 155 * s), (x - 95 * s, y - 120 * s),
    ]), fill=shade(HOODIE, 0.72))

    # ---- arms (right arm: phone; left arm: heart)
    # right arm
    ra0 = (x + 175 * s, y - 95 * s)
    ra1 = (x + (255 - 120 * arm_phone) * s, y + (95 + 130 * (1 - arm_phone)) * s)
    ra2 = (x + (35 - 25 * arm_heart) * s, y + (185 - 60 * arm_heart) * s)
    dr.line([ra0, ra1], fill=HOODIE, width=int(78 * s))
    dr.line([ra1, ra2], fill=HOODIE, width=int(66 * s))
    # left arm
    la0 = (x - 175 * s, y - 95 * s)
    la1 = (x - 250 * s, y + 110 * s)
    la2 = (x - (35 + 5 * arm_heart) * s, y + (185 - 60 * arm_heart) * s)
    dr.line([la0, la1], fill=shade(HOODIE, 0.9), width=int(78 * s))
    dr.line([la1, la2], fill=shade(HOODIE, 0.9), width=int(66 * s))

    # forearm tattoos (pilot-exact style: dark ornamental bands + mandala dots)
    def tattoo(ax, ay, ang):
        for k in range(3):
            ox = ax + math.cos(ang) * k * 16 * s
            oy = ay + math.sin(ang) * k * 16 * s
            dr.ellipse([ox - 9 * s, oy - 9 * s, ox + 9 * s, oy + 9 * s],
                       outline=INK, width=max(1, int(3 * s)))
        dr.line([ax - 22 * s, ay - 8 * s, ax + 22 * s, ay + 8 * s],
                fill=INK, width=max(1, int(4 * s)))

    tattoo(*ra1, 0.9)
    tattoo(*la1, -0.9)

    # ---- hands (CLEAN — no finger tattoos) + phone
    for hx, hy in (ra2, la2):
        dr.ellipse([hx - 30 * s, hy - 24 * s, hx + 30 * s, hy + 24 * s], fill=skin)
    # phone in right hand
    phx, phy = ra2[0] - 10 * s, ra2[1] - 55 * s
    dr.rounded_rectangle([phx - 34 * s, phy - 62 * s, phx + 34 * s, phy + 62 * s],
                         radius=int(10 * s), fill=(232, 234, 240))
    dr.rounded_rectangle([phx - 27 * s, phy - 54 * s, phx + 27 * s, phy + 54 * s],
                         radius=int(7 * s), fill=(255, 190, 210))
    pg = p.get("phone_glow", 1.0)
    if pg > 0:
        for r in range(int(150 * s), 0, int(-18 * s)):
            dr.ellipse([phx - r, phy - r, phx + r, phy + r],
                       fill=(255, 170, 200, 10))

    # ---- neck (CLEAN) + head
    hx, hy = x + turn * 45 * s, y - 275 * s
    dr.polygon([(x - 52 * s, y - 175 * s), (x + 52 * s, y - 175 * s),
                (x + 46 * s, y - 245 * s), (x - 46 * s, y - 245 * s)], fill=skin_sh)
    # face (oval-ish, tilt via rotated bbox trick: draw on layer then rotate)
    fw, fh = 118 * s, 142 * s
    face = [(hx + math.cos(a) * fw * (0.92 + 0.08 * math.sin(a)),
             hy + math.sin(a) * fh) for a in np.linspace(-math.pi / 2, math.pi * 1.5, 60)]
    dr.polygon(smooth_poly([(hx - fw, hy - 20 * s), (hx - fw * 0.8, hy - fh * 0.8),
                            (hx, hy - fh), (hx + fw * 0.8, hy - fh * 0.8),
                            (hx + fw, hy - 20 * s), (hx + fw * 0.75, hy + fh * 0.65),
                            (hx, hy + fh), (hx - fw * 0.75, hy + fh * 0.65)]), fill=skin)
    # ears + earring (left ear)
    dr.ellipse([hx - fw - 16 * s, hy - 18 * s, hx - fw + 16 * s, hy + 26 * s], fill=skin_sh)
    dr.ellipse([hx + fw - 16 * s, hy - 18 * s, hx + fw + 16 * s, hy + 26 * s], fill=skin_sh)
    dr.ellipse([hx - fw - 8 * s, hy + 22 * s, hx - fw + 8 * s, hy + 46 * s],
               outline=(230, 200, 140), width=max(1, int(4 * s)))

    # beard (full, dark)
    dr.polygon(smooth_poly([
        (hx - fw * 0.92, hy - 6 * s), (hx - fw * 0.6, hy + fh * 0.62),
        (hx, hy + fh * 1.02), (hx + fw * 0.6, hy + fh * 0.62),
        (hx + fw * 0.92, hy - 6 * s), (hx + fw * 0.8, hy + fh * 0.12),
        (hx, hy + fh * 0.42), (hx - fw * 0.8, hy + fh * 0.12),
    ]), fill=BEARD)
    # mustache + mouth (smile: raised-upper-lip style)
    dr.polygon(smooth_poly([
        (hx - 46 * s, hy + 30 * s), (hx, hy + 20 * s), (hx + 46 * s, hy + 30 * s),
        (hx, hy + 46 * s),
    ]), fill=shade(BEARD, 1.12))
    mcurve = smile * 22 * s
    dr.arc([hx - 40 * s, hy + 18 * s - mcurve, hx + 40 * s, hy + 62 * s + mcurve],
           start=15 + int(smile * 20), end=165 - int(smile * 20),
           fill=(150, 92, 88), width=max(2, int(5 * s)))
    # nose
    dr.line([hx + turn * 12 * s, hy - 8 * s, hx + turn * 16 * s, hy + 22 * s],
            fill=skin_sh, width=max(2, int(5 * s)))
    # eyes (openness param) + brows
    for side in (-1, 1):
        ex = hx + side * 46 * s + turn * 16 * s
        ey = hy - 32 * s
        eo = max(0.06, eyes)
        dr.ellipse([ex - 32 * s, ey - 19 * s * eo, ex + 32 * s, ey + 19 * s * eo],
                   fill=(250, 246, 242))
        px = ex + turn * 10 * s + (p.get("looking", 0.0)) * 10 * s
        dr.ellipse([px - 13 * s, ey - 13 * s * eo, px + 13 * s, ey + 13 * s * eo],
                   fill=(46, 32, 26))
        dr.ellipse([px - 6 * s, ey - 11 * s * eo, px + 0 * s, ey - 4 * s * eo],
                   fill=(240, 240, 245))
        # lid line
        dr.arc([ex - 26 * s, ey - 17 * s * eo, ex + 26 * s, ey + 12 * s * eo],
               start=185, end=355, fill=BEARD, width=max(2, int(5 * s)))
        # brow
        b0 = ey - 34 * s - brow * 12 * s
        dr.line([ex - 30 * s, b0 + side * 4 * s, ex + 28 * s, b0 - side * 8 * s - brow * 6 * s],
                fill=BEARD, width=max(2, int(7 * s)))
    # hair (swept, dark)
    dr.polygon(smooth_poly([
        (hx - fw * 1.02, hy - 30 * s), (hx - fw * 0.72, hy - fh * 0.92),
        (hx - 10 * s, hy - fh * 1.22), (hx + fw * 0.8, hy - fh * 0.86),
        (hx + fw * 1.04, hy - 26 * s), (hx + fw * 0.86, hy - fh * 0.32),
        (hx + 10 * s, hy - fh * 0.62), (hx - fw * 0.86, hy - fh * 0.3),
    ]), fill=HAIR)
    dr.polygon(smooth_poly([
        (hx - fw * 0.5, hy - fh * 1.08), (hx + fw * 0.2, hy - fh * 1.2),
        (hx + fw * 0.85, hy - fh * 0.7), (hx + fw * 0.55, hy - fh * 0.72),
    ]), fill=shade(HAIR, 1.25))


# ----------------------------------------------------------------- FRIEND
def draw_friend(dr: ImageDraw.ImageDraw, f: int, p: dict):
    s = p.get("scale", 1.0) * SS
    x, y = p["x"] * SS, p["y"] * SS
    bob = math.sin(f * 0.09) * 12 * s
    y += bob
    alpha_fade = p.get("fade", 0.0)   # 0 solid .. 1 gone
    glow = p.get("glow", 1.0) * (1 - alpha_fade * 0.85)
    if glow < 0.02:
        return  # not arrived yet — the warm glow IS the arrival (story beat V02)
    smile = p.get("smile", 0.7)
    eyes = p.get("eyes", 0.9)

    # glow halo (it IS the light source)
    for r in range(int(300 * s), 0, int(-22 * s)):
        k = 0.011 * glow * (1 - r / (300 * s))
        dr.ellipse([x - r, y - r, x + r, y + r], fill=(255, 205, 130))

    body = mix(GOLD, (255, 245, 225), 0.25)
    if alpha_fade > 0.5:
        body = mix(body, (255, 250, 240), (alpha_fade - 0.5) * 2)
    # teardrop-round body
    dr.polygon(smooth_poly([
        (x - 118 * s, y + 60 * s), (x - 110 * s, y - 60 * s),
        (x - 52 * s, y - 150 * s), (x + 52 * s, y - 150 * s),
        (x + 110 * s, y - 60 * s), (x + 118 * s, y + 60 * s),
        (x + 70 * s, y + 130 * s), (x, y + 150 * s), (x - 70 * s, y + 130 * s),
    ]), fill=body)
    # tiny ears
    for side in (-1, 1):
        dr.polygon([(x + side * 62 * s, y - 132 * s),
                    (x + side * 108 * s, y - 196 * s),
                    (x + side * 96 * s, y - 108 * s)], fill=body)
    # stubby paws
    for side in (-1, 1):
        dr.ellipse([x + side * 132 * s - 30 * s, y + 40 * s,
                    x + side * 132 * s + 30 * s, y + 105 * s], fill=body)
    # face
    for side in (-1, 1):
        ex = x + side * 44 * s
        ey = y - 34 * s
        eo = max(0.08, eyes)
        dr.ellipse([ex - 20 * s, ey - 24 * s * eo, ex + 20 * s, ey + 24 * s * eo],
                   fill=(62, 40, 26))
        dr.ellipse([ex - 8 * s, ey - 18 * s * eo, ex + 2 * s, ey - 6 * s * eo],
                   fill=(255, 255, 250))
    mcurve = smile * 16 * s
    dr.arc([x - 30 * s, y + 4 * s - mcurve, x + 30 * s, y + 44 * s + mcurve],
           start=10, end=170, fill=(120, 72, 44), width=max(2, int(5 * s)))
    # cheek warmth
    for side in (-1, 1):
        dr.ellipse([x + side * 66 * s - 14 * s, y - 6 * s,
                    x + side * 66 * s + 14 * s, y + 18 * s], fill=(255, 170, 130))
    # sparkles (per-frame unique)
    rng = np.random.default_rng(500 + f)
    for i in range(int(9 * (1 - alpha_fade) + 14 * alpha_fade)):
        a = rng.uniform(0, 2 * math.pi)
        rad = rng.uniform(120, 260) * s
        sx, sy = x + math.cos(a) * rad, y + math.sin(a) * rad
        r = rng.uniform(3, 9) * s
        dr.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 236, 190))


# ----------------------------------------------------------------- shot params
def shot_params(f: int):
    """Acting curves per frame — the 'directing' layer."""
    name = "V06"
    for n, a, b in SHOTS:
        if a <= f < b:
            name = n
            break
    dawn = ramp(f, 576, 660)
    glow_friend = 0.0

    base = dict(x=0.34, y=0.565, scale=0.95, head_tilt=0.0, head_turn=-0.15,
                eyes=0.75, brow=0.0, smile=0.25, arm_phone=1.0, arm_heart=0.0,
                phone_glow=1.0, looking=0.0, leg_bob=0.0, dawn=dawn)

    if name == "V01":
        t = ramp(f, 0, 96)
        base.update(eyes=lerp(0.42, 0.38, t), brow=lerp(-0.65, -0.55, t),
                    smile=lerp(-0.35, -0.28, t), head_tilt=lerp(0.10, 0.14, t),
                    head_turn=-0.2, leg_bob=0.5 + 0.5 * math.sin(f * 0.35),
                    phone_glow=0.75, looking=-0.4)
        cam = (0.16, 0.34, 1.30)
    elif name == "V02":
        t = ramp(f, 96, 168)
        base.update(eyes=lerp(0.42, 0.95, t), brow=lerp(-0.5, 0.5, t),
                    smile=lerp(-0.28, 0.12, t), head_turn=lerp(-0.2, 0.25, t),
                    head_tilt=lerp(0.12, 0.02, t), looking=0.5, phone_glow=0.5)
        glow_friend = t * 0.45
        cam = (0.12, 0.30, 1.42)
    elif name == "V03":
        t = ramp(f, 168, 288)
        base.update(eyes=lerp(0.9, 0.72, t), brow=lerp(0.5, 0.1, t),
                    smile=lerp(0.12, 0.42, t), head_turn=lerp(0.25, 0.32, t),
                    looking=0.7, phone_glow=0.35)
        glow_friend = 0.5 + 0.5 * t
        cam = (0.10, 0.30, 1.36)
    elif name == "V04":
        t = ramp(f, 288, 432)
        base.update(eyes=lerp(0.72, 0.66, t), brow=0.05,
                    smile=lerp(0.42, 0.85, t), head_turn=lerp(0.32, 0.15, t),
                    looking=0.2, phone_glow=0.25)
        glow_friend = 1.0
        cam = (0.08, 0.30, 1.52)
    elif name == "V05":
        t = ramp(f, 432, 576)
        base.update(eyes=lerp(0.66, 0.6, t), smile=lerp(0.85, 0.55, t),
                    head_turn=lerp(0.15, -0.05, t), looking=-0.15,
                    phone_glow=0.15)
        glow_friend = 1.0
        cam = (0.10, 0.30, 1.46 + 0.012 * math.sin(f * 0.02))
    else:  # V06
        t = ramp(f, 576, 672)
        base.update(eyes=lerp(0.6, 0.78, t), smile=lerp(0.55, 0.62, t),
                    head_turn=lerp(-0.05, 0.05, t), arm_phone=lerp(1.0, 0.45, t),
                    arm_heart=lerp(0.0, 1.0, t), phone_glow=0.1, looking=0.0)
        glow_friend = 1.0
        cam = (0.12, 0.32, 1.34 + 0.03 * t)

    friend = dict(x=0.62, y=0.34, scale=0.52, glow=glow_friend,
                  fade=ramp(f, 576, 655), smile=0.75, eyes=0.9)
    if name == "V02":
        friend.update(x=lerp(0.97, 0.70, ramp(f, 96, 168)))
    if name == "V03":
        friend.update(x=lerp(0.70, 0.60, ramp(f, 168, 260)), y=0.36)
    if name in ("V04",):
        friend.update(x=0.60, y=0.345)
    if name == "V05":
        friend.update(x=0.585, y=0.30, scale=0.40)   # on his shoulder
    if name == "V06":
        friend.update(x=0.60, y=lerp(0.30, 0.24, ramp(f, 576, 660)))
    return name, base, friend, cam, dawn


# ----------------------------------------------------------------- render
def render_frame(f: int) -> Image.Image:
    name, him, friend, cam, dawn = shot_params(f)
    img = Image.new("RGB", (W * SS, H * SS), NIGHT_TOP)
    dr = ImageDraw.Draw(img, "RGBA")
    draw_scene(dr, f, dawn, 0.6)
    # camera crop (subtle move WITH acting)
    cx, cy, zoom = cam
    # draw actors in scene space
    him_px = dict(him)
    him_px["x"] = him["x"] * W
    him_px["y"] = him["y"] * H
    draw_him(dr, f, him_px)
    draw_friend(dr, f, dict(friend, x=friend["x"] * W, y=friend["y"] * H))
    # camera
    iw, ih = img.size
    cw, ch = int(iw / zoom), int(ih / zoom)
    x0 = int((iw - cw) * cx)
    y0 = int((ih - ch) * cy)
    img = img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)
    return img


# ----------------------------------------------------------------- audio
def synth_audio(path: Path, dur: float) -> None:
    """Rain ambience + sparse music-box piano; original synthesis only."""
    sr = 44100
    n = int(sr * dur)
    t = np.arange(n) / sr
    audio = np.zeros(n, dtype=np.float64)
    # rain: filtered noise, gentle
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 1, n)
    kernel = np.ones(24) / 24
    rain = np.convolve(noise, kernel, mode="same") * 0.055
    audio += rain
    # music-box notes: A minor-ish progression, synced to beats
    notes = [(0.3, 220.0, 1.8), (3.0, 261.6, 1.6), (5.4, 329.6, 1.4),
             (7.2, 392.0, 2.2), (9.6, 329.6, 1.8), (11.8, 261.6, 2.0),
             (14.2, 220.0, 1.6), (16.4, 329.6, 2.2), (18.6, 392.0, 2.6),
             (21.0, 329.6, 2.4), (23.2, 294.0, 2.0), (25.0, 220.0, 2.6),
             (26.4, 329.6, 2.8)]
    for start, freq, ln in notes:
        i0 = int(start * sr)
        i1 = min(n, i0 + int(ln * sr))
        if i0 >= n:
            continue
        tt = np.arange(i1 - i0) / sr
        env = np.exp(-tt * 1.5) * (1 - np.exp(-tt * 60))
        tone = (np.sin(2 * np.pi * freq * tt) * 0.75 +
                np.sin(2 * np.pi * freq * 2 * tt) * 0.18 +
                np.sin(2 * np.pi * freq * 3.01 * tt) * 0.07)
        audio[i0:i1] += tone * env * 0.16
    # soft warm pad swell at peace peak 18-24s
    i0, i1 = int(18 * sr), min(n, int(24.5 * sr))
    tt = np.arange(i1 - i0) / sr
    swell = np.sin(2 * np.pi * 110 * tt) * np.sin(2 * np.pi * 0.12 * tt) * 0.06
    audio[i0:i1] += swell
    # master: normalize toward approx -14 LUFS feel (RMS-based) + soft clip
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


# ----------------------------------------------------------------- main
def run(test: bool) -> int:
    import imageio_ffmpeg
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames_dir = OUT_DIR / "frames"
    frames_dir.mkdir(exist_ok=True)

    picks = [0, 48, 120, 220, 360, 500, 620, 671] if test else range(TOTAL)
    n = 0
    for f in picks:
        img = render_frame(f)
        img.save(frames_dir / f"f{f:04d}.png")
        n += 1
        if not test and n % 48 == 0:
            print(f"  frames {n}/{TOTAL}", flush=True)
    print(f"drew {n} unique procedural frames", flush=True)
    if test:
        return 0

    out = OUT_DIR / "RAAT-KE-MEHMAN-v1.mp4"
    seq = frames_dir / "f%04d.png"
    subprocess.run([exe, "-y", "-framerate", str(FPS), "-start_number", "0",
                    "-i", str(seq), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "17", str(OUT_DIR / "video_silent.mp4")], check=True)
    synth_audio(OUT_DIR / "bed.wav", TOTAL / FPS + 0.6)
    subprocess.run([exe, "-y", "-i", str(OUT_DIR / "video_silent.mp4"),
                    "-i", str(OUT_DIR / "bed.wav"), "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)],
                   check=True)
    # decode-verify before ANY success claim (owner rule)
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
    a = ap.parse_args()
    return run(a.test)


if __name__ == "__main__":
    sys.exit(main())
