#!/usr/bin/env python3
"""IG-Memory-Flix — REAL 2.5D MULTIPLANE ENGINE (free tools only: PIL/numpy/FFmpeg).

2.5D = clean depth-separated planes (foreground person/umbrella, mid street, far
buildings) drifting at DEPTH-PROPORTIONAL speeds = true parallax depth, plus live
elements (2-depth rain, mist, neon flicker, splash rings, breath-sway). Camera does a
slow multiplane arc (NOT a flat zoom-pan slideshow of one image). No watermark.

Scene configs are hand-tuned per source image (see SCENES).

Usage:
  python3 scripts/ig_2_5d_engine.py rain runtime/ig-memory-flix/setB-3-rain-umbrella.png out.mp4
  python3 scripts/ig_2_5d_engine.py SCENE INPUT.png OUTPUT.mp4 [--seconds 7] [--seed N]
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
IMG_H = 805
Y0 = (H - IMG_H) // 2
S = W / 1188.0  # source 1188x881 -> canvas


def o2c(x: float, y: float) -> tuple[float, float]:
    return x * S, y * S + Y0


def poly_mask(pts, blur=22) -> np.ndarray:
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon([o2c(x, y) for x, y in pts], fill=255)
    return np.asarray(m.filter(ImageFilter.GaussianBlur(blur))).astype(np.float32) / 255.0


def to_canvas(img: Image.Image) -> Image.Image:
    img = img.convert("RGB").resize((W, IMG_H), Image.LANCZOS)
    bg = img.resize((W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(45))
    bg.paste(img, (0, Y0))
    return bg


def warp_layer(rgb: np.ndarray, mask: np.ndarray, dx: float, dy: float,
               rot: float, pivot: tuple[float, float]) -> tuple[np.ndarray, np.ndarray]:
    P = 56
    rgbp = np.pad(rgb, ((P, P), (P, P), (0, 0)), mode="edge")
    mp = np.pad(mask, ((P, P), (P, P)), mode="edge")
    img = Image.fromarray(np.clip(rgbp, 0, 255).astype(np.uint8))
    m = Image.fromarray((mp * 255).astype(np.uint8))
    if abs(rot) > 1e-3:
        img = img.rotate(rot, resample=Image.BILINEAR, center=(pivot[0] + P, pivot[1] + P))
        m = m.rotate(rot, resample=Image.BILINEAR, center=(pivot[0] + P, pivot[1] + P))
    # integer translate via edge-safe shift
    a = np.asarray(img).astype(np.float32)
    b = np.asarray(m).astype(np.float32) / 255.0
    sx, sy = int(round(dx)), int(round(dy))
    y0, x0 = P - sy, P - sx
    a = a[y0:y0 + H, x0:x0 + W]
    b = b[y0:y0 + H, x0:x0 + W]
    return a, b


class Rain:
    def __init__(self, seed, count, sp_lo, sp_hi, ln_lo, ln_hi, width):
        rng = np.random.default_rng(seed)
        self.x = rng.uniform(-140, W + 140, count)
        self.y = rng.uniform(0, H + 400, count)
        self.sp = rng.uniform(sp_lo, sp_hi, count)
        self.ln = rng.uniform(ln_lo, ln_hi, count)
        self.w = width

    def draw(self, d, t, camx):
        ys = (self.y + self.sp * t) % (H + 400) - 200
        for x, y, ln in zip(self.x + camx, ys, self.ln):
            d.line((x, y, x - ln * 0.13, y + ln), fill=(205, 220, 238), width=self.w)


SCENES = {
    # setB-3 rain umbrella (1188x881): person + transparent umbrella over Tokyo street
    "rain": {
        "person": [(565, 60), (835, 50), (895, 150), (892, 340), (858, 520), (790, 625),
                   (700, 672), (592, 655), (538, 722), (482, 800), (342, 836), (332, 881),
                   (1188, 881), (1188, 618), (1002, 572), (932, 432), (916, 252)],
        "umbrella": [(315, 0), (1188, 0), (1188, 556), (1052, 532), (832, 472), (662, 416),
                     (522, 332), (397, 197), (332, 62),
                     (625, 408), (700, 424), (508, 866), (418, 846)],
        "split_y": 465.0,
        "fx": "rain",
    },
    # polish-1-rooftop (1188x881): V1 with steaming tea, starry skyline (quiet mood)
    "rooftop": {
        "person": [(520, 25), (770, 30), (845, 95), (870, 300), (890, 430), (1015, 530),
                   (1055, 881), (115, 881), (175, 555), (325, 480), (395, 300),
                   (412, 145), (468, 52)],
        "umbrella": [(0, 0), (0, 1), (1, 0), (1, 1)],
        "split_y": 470.0,
        "fx": "night",
    },
    # polish-4-bike (1188x881): V1 laughing on bike, sakura road at sunset (joy)
    "bike": {
        "person": [(505, 38), (768, 52), (802, 175), (788, 335), (832, 472), (882, 602),
                   (888, 668), (872, 881), (238, 881), (252, 762), (302, 690), (172, 642),
                   (152, 558), (242, 470), (332, 418), (432, 332), (468, 172), (482, 72)],
        "umbrella": [(0, 0), (0, 1), (1, 0), (1, 1)],
        "split_y": 505.0,
        "fx": "petals",
    },
    # setB-5-carnival (1188x881): V1 laughing with cotton candy, neon carnival (fun)
    "carnival": {
        "person": [(432, 30), (818, 45), (865, 182), (848, 422), (802, 548), (968, 612),
                   (978, 881), (102, 881), (122, 702), (198, 598), (332, 548),
                   (398, 422), (392, 182)],
        "umbrella": [(0, 0), (0, 1), (1, 0), (1, 1)],
        "split_y": 560.0,
        "fx": "bokeh",
    },
}


def render(scene: str, src: str, out: str, seconds: float, seed: int, fps: int = FPS) -> None:
    cfg = SCENES[scene]
    base_img = to_canvas(Image.open(src))
    base = np.asarray(base_img).astype(np.float32)

    person_m = poly_mask(cfg["person"], 22)
    umb_m = poly_mask(cfg["umbrella"], 18)
    fg = np.clip(person_m + umb_m, 0, 1)

    yy = np.linspace(0, 1, H)[:, None]
    split = 1.0 / (1.0 + np.exp((yy * H - cfg["split_y"]) / 42.0))  # 1=top(far), 0=bottom
    far_m = split * (1 - fg)
    mid_m = (1 - split) * (1 - fg)
    s = far_m + mid_m + fg + 1e-6
    far_m, mid_m = far_m / s, mid_m / s

    # inpainted background (fg holes -> soft blur fill, no ghosting)
    blur_bg = np.asarray(base_img.filter(ImageFilter.GaussianBlur(58))).astype(np.float32)
    bg_full = base * (1 - fg[..., None]) + blur_bg * fg[..., None]

    far_rgb = np.asarray(Image.fromarray(base.astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(3.2))).astype(np.float32)  # depth-of-field on far plane

    n_frames = int(round(seconds * fps))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    proc = subprocess.Popen(
        [ffmpeg, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-crf", "17", "-preset", "medium", "-movflags", "+faststart", out],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    p_pivot = o2c(760, 640)      # person neck
    u_pivot = o2c(445, 848)      # hand grip
    rain_far = Rain(seed + 1, 120, 620, 820, 26, 52, 2)
    rain_near = Rain(seed + 2, 52, 1150, 1450, 70, 125, 3)
    rng = np.random.default_rng(seed)
    ys = np.arange(H, dtype=np.float32)[:, None]
    x0s, y0s = o2c(0, 500); x1s, y1s = o2c(520, 881)
    sp_rng = np.random.default_rng(seed + 4)
    sp_x = sp_rng.uniform(x0s + 30, x1s - 30, 13)
    sp_y = sp_rng.uniform(y0s + 40, y1s - 30, 13)
    sp_ph = sp_rng.uniform(0, 1, 13)

    for i in range(n_frames):
        t = i / fps
        # multiplane arc camera: slow sinusoidal drift = parallax depth (no zoom-pan!)
        camx = 30.0 * math.sin(2 * math.pi * 0.085 * t) + 11.0 * math.sin(2 * math.pi * 0.041 * t + 1.2)
        camy = 13.0 * math.sin(2 * math.pi * 0.062 * t + 0.4)

        fr = bg_full.copy()
        # ---- depth planes drift at depth speeds: far 0.18x, mid 0.55x, person 1.0x, umbrella 1.1x ----
        a, m = warp_layer(far_rgb, far_m, -camx * 0.18, -camy * 0.18, 0.0, (W / 2, H / 2))
        fr = a * m[..., None] + fr * (1 - m[..., None])
        a, m = warp_layer(base, mid_m, -camx * 0.55, -camy * 0.55, 0.0, (W / 2, H / 2))
        fr = a * m[..., None] + fr * (1 - m[..., None])
        p_sway = 0.55 * math.sin(2 * math.pi * 0.32 * t)
        a, m = warp_layer(base, person_m, -camx * 1.0, -camy * 1.0 + 6.5 * math.sin(2 * math.pi * 0.32 * t),
                          p_sway, p_pivot)
        fr = a * m[..., None] + fr * (1 - m[..., None])
        u_sway = 1.7 * math.sin(2 * math.pi * 0.32 * t + 0.8) + 0.7 * math.sin(2 * math.pi * 0.9 * t)
        a, m = warp_layer(base, umb_m, -camx * 1.1 + 4.0 * math.sin(2 * math.pi * 0.32 * t + 0.8),
                          -camy * 1.1, u_sway, u_pivot)
        fr = a * m[..., None] + fr * (1 - m[..., None])

        # ---- neon flicker on mid plane ----
        f1 = 1.0 + 0.055 * math.sin(2 * math.pi * 1.7 * t) + 0.025 * math.sin(2 * math.pi * 7.3 * t)
        fr *= 1 + (f1 - 1) * mid_m[..., None] * 0.5

        # ---- street reflection shimmer (only bottom-left street) ----
        shift = (6.0 * np.sin(2 * np.pi * 0.55 * t + ys * 0.020)).astype(np.int32)
        idx = np.clip(np.arange(W)[None, :] + shift - int(round(camx * 0.55)), 0, W - 1)
        shim = base[np.arange(H)[:, None], idx]
        street = np.asarray(Image.new("L", (W, H), 0))
        stm = Image.new("L", (W, H), 0)
        ImageDraw.Draw(stm).rectangle([x0s, y0s, x1s, y1s], fill=255)
        stm = np.asarray(stm.filter(ImageFilter.GaussianBlur(30))).astype(np.float32) / 255.0 * mid_m
        fr = fr * (1 - stm[..., None]) + shim * stm[..., None]

        fx = cfg.get("fx", "rain")
        if fx == "rain":
            # ---- rain at 2 depths (drifts with camera = parallax rain!) ----
            rain = Image.new("RGB", (W, H), (0, 0, 0))
            rd = ImageDraw.Draw(rain)
            rain_far.draw(rd, t, -camx * 0.35)
            rain_near.draw(rd, t, -camx * 1.15)
            rain = rain.filter(ImageFilter.GaussianBlur(0.7))
            fr = np.clip(fr * 0.94 + np.asarray(rain).astype(np.float32) * 0.85, 0, 255)

            # ---- splash rings on street ----
            rings = Image.new("RGB", (W, H), (0, 0, 0))
            rg = ImageDraw.Draw(rings)
            for x, y, ph in zip(sp_x - camx * 0.55, sp_y, sp_ph):
                p = ((t * 0.8 + ph) % 1.0)
                r = 4 + 26 * p
                rg.ellipse((x - r, y - r * 0.34, x + r, y + r * 0.34), outline=(190, 210, 232), width=2)
            rings = rings.filter(ImageFilter.GaussianBlur(1.6))
            fr = np.clip(fr + np.asarray(rings).astype(np.float32) * 0.8, 0, 255)
        elif fx == "petals":
            # ---- sakura petals at 2 depths (pink, swaying = parallax petals!) ----
            petals = Image.new("RGB", (W, H), (0, 0, 0))
            pd = ImageDraw.Draw(petals)
            for depth, layer in enumerate((rain_far, rain_near)):
                for x, y in zip(layer.x + (-camx * (0.4 + 0.8 * depth)),
                                (layer.y + layer.sp * t * 0.35) % (H + 300) - 150):
                    sway = 18 * np.sin(t * 1.4 + x * 0.02 + depth)
                    r = 4 + depth * 3
                    pd.ellipse((x + sway - r, y - r * 0.6, x + sway + r, y + r * 0.6),
                               fill=(232, 170, 196))
            petals = petals.filter(ImageFilter.GaussianBlur(1.1))
            fr = np.clip(fr * 0.97 + np.asarray(petals).astype(np.float32) * 0.75, 0, 255)
        elif fx == "bokeh":
            # ---- carnival bokeh: warm glow dots twinkling up (parallax!) ----
            bok = Image.new("RGB", (W, H), (0, 0, 0))
            bd = ImageDraw.Draw(bok)
            for i, (x, y, ln) in enumerate(zip(rain_near.x + (-camx * 0.9),
                                               (rain_near.y + rain_near.sp * t * 0.22) % (H + 300) - 150,
                                               rain_near.ln)):
                tw = 0.55 + 0.45 * np.sin(t * 2.2 + i * 1.7)
                r = (5 + (i % 4) * 3) * tw
                col = (255, int(190 + 50 * tw), int(110 + 60 * tw))
                bd.ellipse((x - r, y - r, x + r, y + r), fill=col)
            bok = bok.filter(ImageFilter.GaussianBlur(4.5))
            fr = np.clip(fr * 0.92 + np.asarray(bok).astype(np.float32) * 0.9, 0, 255)
        elif fx == "night":
            # ---- 3AM mood: stars twinkle + city windows flicker + steam wisp ----
            night = Image.new("RGB", (W, H), (0, 0, 0))
            nd = ImageDraw.Draw(night)
            for i in range(46):
                sx = (rain_far.x[i] * 0.9 + camx * 0.18) % W
                sy = (rain_far.y[i] * 0.42) % int(H * 0.42)
                tw = 0.35 + 0.65 * abs(np.sin(t * 1.1 + i * 2.3))
                r = 1.2 + 1.6 * tw
                v = int(150 + 105 * tw)
                nd.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(v, v, min(255, v + 30)))
            # window flicker (city lights!)
            for i in range(14):
                wx = (rain_near.x[i] * 0.8 + camx * 0.55) % W
                wy = H * 0.52 + (rain_near.y[i] % int(H * 0.34))
                fl = 0.45 + 0.55 * (np.sin(t * 2.7 + i * 3.1) > -0.2)
                nd.rectangle((wx, wy, wx + 9, wy + 13), fill=(int(255 * fl), int(205 * fl), int(120 * fl)))
            # steam wisp above cup (right-center)
            for k in range(26):
                p = k / 26.0
                sy = H * 0.66 - p * H * 0.20 + 6 * np.sin(t * 1.8 + p * 7)
                sx = W * 0.62 + 22 * np.sin(t * 1.2 + p * 5.2) + p * 12
                r = 3 + 8 * p
                nd.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(int(120 + 70 * (1 - p)),) * 3)
            night = night.filter(ImageFilter.GaussianBlur(1.4))
            fr = np.clip(fr * 0.92 + np.asarray(night).astype(np.float32) * 0.85, 0, 255)

        fr += (rng.random((H, W, 1)).astype(np.float32) - 0.5) * 8.0
        proc.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed")
    # self-verify: output must exist AND decode (owner rule: never claim unverified!)
    chk = subprocess.run([ffmpeg, "-v", "error", "-i", out, "-frames:v", "1", "-f", "null", "-"],
                         capture_output=True, text=True)
    if chk.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 10000:
        raise SystemExit(f"OUTPUT UNVERIFIED (decode rc={chk.returncode}) — do not deliver")
    print(f"OK {out} 2.5D multiplane | {W}x{H} {n_frames}f {seconds}s @{fps}fps seed={seed} [decode-verified]")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scene", choices=sorted(SCENES))
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--seconds", type=float, default=7.0)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--fps", type=int, default=FPS)
    args = ap.parse_args()
    render(args.scene, args.input, args.output, args.seconds, args.seed, fps=args.fps)


if __name__ == "__main__":
    main()
