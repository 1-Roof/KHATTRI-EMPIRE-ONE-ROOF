#!/usr/bin/env python3
"""IG frame-by-frame engine — hand-drawn keyframe animation + living environment.

Owner §9 (2026-12-19): evaluate expressive hand-drawn/frame-by-frame character
animation alongside 2.5D. This engine plays AI-drawn keyframe poses (each frame
is a DRAWN frame, never a photo) as limited-animation timing, with genuine
per-frame environment motion (animated rain streaks, drifting steam) so both
character AND environment move — slideshow and zoom-pan are banned and unused.

Usage:
  python3 -m scripts.ig_framebyframe_engine \
      --frames k1a.png kb1.png k2a.png kb2.png k3a.png \
      --holds 3 1 2 1 4 --loop-bounce \
      --out runtime/ig-memory-flix/series/out.mp4

The render is decode-verified before ANY success claim (background renders
corrupted once — owner rule).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
# Native 60 fps, not interpolation. The channel table has carried "asli 60 fps
# Missing" for every channel and the owner banned counting interpolated frames
# as 60: so the engine renders sixty distinct painted frames per second. Every
# motion in this file is driven by seconds (t / FPS), so the speed the owner
# sees is unchanged -- only the smoothness doubles.
FPS = 60
XFADE = 0.28  # seconds of dissolve at each pose change
AMBIENT_BREATH = 0.020  # +-2% exposure breath on every held pose
AMBIENT_WAVE = 7.2      # additive luma of the travelling light wave
AMBIENT_MOTES_GAIN = 34.0  # additive luma at the centre of a dust mote
AMBIENT_MOTES = 18      # rising dust motes
SIZE = (1080, 1920)  # IG reels
# Encoder quality. The same 1080x1920/60 fps 19.5 s reel measured 22.05 MB at CRF 18
# and 12.45 MB at CRF 23 -- both over the repo's own snapshot_budget_gate
# (max_file_bytes 10,000,000). CRF 26 lands it at 8.64 MB with the painterly plate
# and the measured motion intact (median 2.8, frozen 0.0), so that is the default.
CRF = 26


def _load(path: Path) -> Image.Image:
    im = Image.open(path).convert("RGB")
    # cover-fit into 1080x1920
    tw, th = SIZE
    s = max(tw / im.width, th / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x = (im.width - tw) // 2
    y = (im.height - th) // 2
    return im.crop((x, y, x + tw, y + th))


class _Rain:
    """Persistent drops: each one keeps falling from frame to frame.

    The earlier version drew new random positions on every frame, which looked
    like flickering static instead of rain.
    """

    def __init__(self, rng: np.random.Generator, n: int = 170) -> None:
        self.xs = rng.integers(0, SIZE[0], n)
        self.ys = rng.integers(0, SIZE[1], n)
        self.lens = rng.integers(22, 90, n)
        self.alphas = rng.uniform(0.05, 0.16, n)
        self.speed = self.lens * 0.5 + 18  # longer (nearer) streaks fall faster

    def layer(self, t: int, strength: float = 1.0) -> np.ndarray:
        W, H = SIZE
        out = np.zeros((H, W), dtype=np.float32)
        for x, y, ln, a, v in zip(self.xs, self.ys, self.lens, self.alphas, self.speed):
            run = np.arange(ln)
            fall = y + t * v
            yy = (fall + run).astype(int) % H
            xx = (x + (fall + run) * 0.12).astype(int) % W
            out[yy, xx] = np.maximum(out[yy, xx], a * strength)
            if ln > 55:  # near drops are two pixels wide
                xx = (xx + 1) % W
                out[yy, xx] = np.maximum(out[yy, xx], a * strength * 0.7)
        return out


def _ripple(frame: np.ndarray, t: int, top: float, amount: float = 5.0) -> np.ndarray:
    """Moving water: rows below `top` (0..1) sway, growing towards the camera."""
    H, W = frame.shape[:2]
    y0 = int(H * top)
    if y0 >= H:
        return frame
    rows = np.arange(y0, H)
    depth = (rows - y0) / max(1, H - y0)
    shift = np.sin(rows / 11.0 - t * 0.28) * amount * depth
    xs = np.arange(W)
    lo = np.floor(shift).astype(int)
    frac = (shift - lo)[:, None, None]
    left = frame[rows[:, None], np.clip(xs[None, :] + lo[:, None], 0, W - 1)]
    right = frame[rows[:, None], np.clip(xs[None, :] + lo[:, None] + 1, 0, W - 1)]
    out = frame.copy()
    out[y0:] = left * (1 - frac) + right * frac
    return out


def _lamp(frame: np.ndarray, t: int, x: float, y: float) -> np.ndarray:
    """Soft lamp flicker around one bulb (fractions of the frame)."""
    H, W = frame.shape[:2]
    cx, cy, r = int(W * x), int(H * y), 330
    y0, y1, x0, x1 = max(0, cy - r), min(H, cy + r), max(0, cx - r), min(W, cx + r)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    glow = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 120.0 ** 2))
    k = 0.10 * (np.sin(t * 0.31) + 0.6 * np.sin(t * 0.83 + 1.0))
    frame[y0:y1, x0:x1] *= (1 + k * glow)[..., None]
    return np.clip(frame, 0, 255)


def _sway(frame: np.ndarray, t: int, spots: list[list[float]]) -> np.ndarray:
    """Let parts of the drawing move on their own: a breath, hair, leaves in the wind.

    Each spot is [x, y, radius, move_x, move_y, seconds]: centre and radius as fractions
    of the width/height, the movement in pixels, and how long one swing takes. The rest of
    the picture stays where it is, so this is not a camera move.
    """
    from scipy.ndimage import map_coordinates

    H, W = frame.shape[:2]
    out = frame.copy()
    for n, (x, y, radius, move_x, move_y, seconds) in enumerate(spots):
        cx, cy, r = W * x, H * y, W * radius
        y0, y1 = max(0, int(cy - 2.4 * r)), min(H, int(cy + 2.4 * r))
        x0, x1 = max(0, int(cx - 2.4 * r)), min(W, int(cx + 2.4 * r))
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        k = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (r * r))
        edge = np.minimum(np.minimum(xx - x0, x1 - 1 - xx), np.minimum(yy - y0, y1 - 1 - yy)) / 12
        clock = 2 * np.pi * t / FPS / seconds + n * 1.7
        k *= np.clip(edge, 0, 1) * (np.sin(clock) + 0.3 * np.sin(clock * 2.3 + 1))
        at = [yy - k * move_y, xx - k * move_x]
        for c in range(3):
            out[y0:y1, x0:x1, c] = map_coordinates(frame[..., c], at, order=1, mode="nearest")
    return out


class _Afloat:
    """A drawn thing (the paper boat) cut from its pose and carried by the water.

    Spec: {"from": pose, "outline": [[x, y], ...], "anchor": [x, y] at the waterline,
    "clean": [[pose, x0, y0, x1, y1], ...] where the water without it is taken from,
    "start"/"end": [x, y, scale]}. All in pixels of the finished frame.
    """

    def __init__(self, spec: dict, folder: Path, seconds: float) -> None:
        from PIL import ImageDraw, ImageFilter

        self.spec, self.seconds = spec, seconds
        mask = Image.new("L", SIZE, 0)
        ImageDraw.Draw(mask).polygon([tuple(p) for p in spec["outline"]], fill=255)
        cut = _load(folder / spec["from"]).convert("RGBA")
        cut.putalpha(mask.filter(ImageFilter.GaussianBlur(1.2)))
        ax, ay = spec["anchor"]
        self.sprite = cut.crop((ax - 160, ay - 160, ax + 160, ay + 160))
        self.patches = []
        for pose, x0, y0, x1, y1 in spec.get("clean", []):
            soft = Image.new("L", (x1 - x0, y1 - y0), 0)
            ImageDraw.Draw(soft).rectangle((14, 14, x1 - x0 - 15, y1 - y0 - 15), fill=255)
            soft = np.asarray(soft.filter(ImageFilter.GaussianBlur(7)), dtype=np.float32)[..., None] / 255
            water = np.asarray(_load(folder / pose).crop((x0, y0, x1, y1)), dtype=np.float32)
            self.patches.append((x0, y0, x1, y1, soft, water))

    def clear(self, frame: np.ndarray) -> np.ndarray:
        for x0, y0, x1, y1, soft, water in self.patches:
            frame[y0:y1, x0:x1] = frame[y0:y1, x0:x1] * (1 - soft) + water * soft
        return frame

    def draw(self, frame: np.ndarray, local: int, t: int) -> np.ndarray:
        k = min(1.0, local / FPS / self.seconds)
        (x0, y0, s0), (x1, y1, s1) = self.spec["start"], self.spec["end"]
        size = s0 + (s1 - s0) * k
        clock = t / FPS
        x = x0 + (x1 - x0) * k + 5 * size * np.sin(clock * 1.7)
        y = y0 + (y1 - y0) * k + 3.5 * size * np.sin(clock * 3.1)
        side = round(320 * size)
        boat = self.sprite.rotate(4.5 * np.sin(clock * 2.3), resample=Image.BICUBIC).resize((side, side), Image.LANCZOS)
        mirror = boat.transpose(Image.FLIP_TOP_BOTTOM)
        mirror.putalpha(mirror.getchannel("A").point(lambda a: int(a * 0.26)))
        canvas = Image.fromarray(np.clip(frame, 0, 255).astype(np.uint8))
        corner = (round(x - side / 2), round(y - side / 2))
        canvas.paste(mirror, corner, mirror)
        canvas.paste(boat, corner, boat)
        return np.asarray(canvas, dtype=np.float32)


class _Ride:
    """A moving bus or train: the land goes past the window while the cabin rattles.

    Spec: {"panes": [[[x, y], ...], ...] in pixels of the finished frame, traced around the
    people; "bands": [[y, speed], ...] from the far land to the near, speed in pixels a
    second}. Near land passes faster than far land, so it is depth and not a sliding photo.
    """

    def __init__(self, spec: dict, frame: np.ndarray) -> None:
        from PIL import ImageDraw, ImageFilter
        from scipy.ndimage import uniform_filter1d

        mask = Image.new("L", SIZE, 0)
        for pane in spec["panes"]:
            ImageDraw.Draw(mask).polygon([tuple(p) for p in pane], fill=255)
        glass = np.asarray(mask) > 0
        self.mask = np.asarray(mask.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32) / 255
        rows, cols = np.nonzero(glass)
        self.y0, self.y1, self.x0 = int(rows.min()), int(rows.max()) + 1, int(cols.min())
        land = frame[self.y0:self.y1, self.x0:].copy()
        seen = glass[self.y0:self.y1, self.x0:]
        for y in range(land.shape[0]):
            # Behind the people and the bars the land goes on: mirror what is visible in this row.
            xs = np.nonzero(seen[y])[0]
            if len(xs) > 1:
                at = np.abs((np.arange(land.shape[1]) - xs[-1])) % (2 * (len(xs) - 1))
                land[y] = land[y][xs[len(xs) - 1 - np.minimum(at, 2 * (len(xs) - 1) - at)]]
        filled = np.nonzero(seen.sum(1) > 1)[0]
        for y in np.nonzero(seen.sum(1) <= 1)[0]:
            land[y] = land[filled[np.argmin(np.abs(filled - y))]]
        loop = np.concatenate([land, land[:, ::-1]], axis=1)
        self.bands = []
        ys = np.arange(self.y0, self.y1)
        edges = [float(b[0]) for b in spec["bands"]] + [1e9]
        for n, (_, speed) in enumerate(spec["bands"]):
            near = np.clip((edges[n + 1] + 14 - ys) / 28, 0, 1)
            far = np.ones(len(ys)) if n == 0 else np.clip((ys - edges[n] + 14) / 28, 0, 1)
            blur = max(1, int(speed / FPS))
            strip = uniform_filter1d(loop, blur, axis=1, mode="wrap") if blur > 1 else loop
            self.bands.append((float(speed), strip, (near * far)[:, None, None].astype(np.float32)))

    def paint(self, frame: np.ndarray, t: int) -> np.ndarray:
        clock = t / FPS
        jolt = 1.3 * np.sin(clock * 11) + 1.1 * np.sin(clock * 17.3 + 1) + 2.2 * max(0.0, np.sin(clock * 1.9)) ** 12 * np.sin(clock * 23)
        up = int(np.floor(jolt))
        part = jolt - up

        def rattle(a: np.ndarray) -> np.ndarray:
            rows = np.arange(a.shape[0])
            return a[np.clip(rows + up, 0, len(rows) - 1)] * (1 - part) + a[np.clip(rows + up + 1, 0, len(rows) - 1)] * part

        cabin, mask = rattle(frame), rattle(self.mask)[self.y0:self.y1, self.x0:, None]
        width = cabin.shape[1] - self.x0
        land = 0.0
        for speed, strip, share in self.bands:
            gone = speed * clock
            first = int(gone)
            at = (first + np.arange(width + 1)) % strip.shape[1]
            piece = strip[:, at]
            land = land + share * (piece[:, :-1] * (1 - gone + first) + piece[:, 1:] * (gone - first))
        cabin[self.y0:self.y1, self.x0:] = cabin[self.y0:self.y1, self.x0:] * (1 - mask) + land * mask
        return cabin.astype(np.float32)


# Free neural voices for a line a character says inside the scene.
SPEAKERS = {
    "man": ("hi-IN-MadhurNeural", "-8%", "-4Hz"),
    "boy": ("hi-IN-SwaraNeural", "+8%", "+38Hz"),
    "woman": ("hi-IN-SwaraNeural", "-4%", "+0Hz"),
    "girl": ("hi-IN-SwaraNeural", "+6%", "+30Hz"),
    "grandmother": ("hi-IN-SwaraNeural", "-16%", "-16Hz"),
}


def _speak(line: str, speaker: str, out: Path) -> str:
    """Record one spoken line. Raises when no free voice answers: a scene never goes out mute."""
    import asyncio

    voice, rate, pitch = SPEAKERS[speaker]
    for _ in range(3):
        try:
            import edge_tts

            asyncio.run(edge_tts.Communicate(line, voice, rate=rate, pitch=pitch).save(str(out)))
            if out.is_file() and out.stat().st_size > 2000:
                return f"edge_tts:{voice}"
        except Exception as exc:  # noqa: BLE001 - try again, then say so
            print(f"[ig_framebyframe] voice {voice} failed: {type(exc).__name__}", file=sys.stderr)
    raise RuntimeError(f"dialogue voice unavailable: {speaker}")


def _seconds(clip: Path) -> float:
    probe = subprocess.run([_ffmpeg(), "-i", str(clip)], capture_output=True, timeout=60)
    m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", probe.stderr)
    if m is None:
        raise RuntimeError(f"unreadable dialogue clip: {clip.name}")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def _dialogue(scenes: list[dict], folders: list[Path], work: Path,
              allow_caption_only: bool = False) -> tuple[dict[int, Path], list[str]]:
    """Clip for every scene that speaks: a recorded file, or {"line", "speaker"} spoken now.

    `allow_caption_only` (opt-in, never a default) covers the machines where no free
    voice answers at all — a locked-down sandbox or a CI runner without network. The
    line is then shown as the scene's on-screen caption and recorded as
    ``caption_only`` so no caller can ever report it as spoken audio. Without the
    flag the old fail-closed behaviour stands: a speaking scene never goes out mute.
    """
    clips, providers = {}, []
    for i, sc in enumerate(scenes):
        voice = sc.get("voice")
        if not voice:
            continue
        if isinstance(voice, dict):
            clip = work / f"_line{i}.mp3"
            try:
                clips[i] = clip
                providers.append(_speak(str(voice["line"]), str(voice["speaker"]), clip))
            except Exception:  # noqa: BLE001 - no free voice answered
                if not allow_caption_only:
                    raise
                clips.pop(i, None)
                providers.append("caption_only")
                print(f"[ig_framebyframe] scene {i}: no voice, line stays a caption",
                      file=sys.stderr)
        else:
            clips[i] = folders[i] / str(voice)
            if not clips[i].is_file():
                raise RuntimeError(f"dialogue clip missing: {clips[i]}")
            providers.append("recorded")
    return clips, providers


def _caption_layer(text: str, top: float = 0.20) -> np.ndarray:
    """RGBA caption inside the reels safe zone, wrapped to the frame width."""
    from PIL import ImageDraw, ImageFont

    im = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", 58)
    room = SIZE[0] - 220
    full = draw.textlength(text, font=font)
    count = int(full // room) + 1
    target = full / count  # balanced lines: no single word alone on the last row
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        width = draw.textlength(trial, font=font)
        if line and (width > room or (width > target * 1.12 and len(lines) < count - 1)):
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    y = int(SIZE[1] * top)
    for row in lines:
        x = (SIZE[0] - draw.textlength(row, font=font)) / 2
        draw.text((x, y), row, font=font, fill=(255, 246, 226, 255),
                  stroke_width=5, stroke_fill=(20, 14, 10, 210))
        y += 78
    return np.asarray(im, dtype=np.float32)


def _steam_sprite(size: int = 260) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    wave = np.sin(yy / 26.0 + xx / 34.0) * 26.0
    blob = np.exp(-(((xx - size / 2 - wave) / 34.0) ** 2)) * np.exp(-((yy / size - 0.15) ** 2) / 0.45)
    return np.clip(blob, 0, 1) * 0.16


def _ambient_shape(height: int, width: int) -> tuple[np.ndarray, list[tuple[int, int, int, int]]]:
    """Per-row light wave plus a fixed set of dust motes (deterministic seeds)."""
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    motes = []
    for m in range(AMBIENT_MOTES):
        seed = (m * 7919) % 1000 / 1000.0
        seed2 = (m * 104729) % 1000 / 1000.0
        motes.append((int(width * seed), int(height * seed2), m))
    return yy, motes


_AMBIENT_CACHE: dict[tuple[int, int], tuple[np.ndarray, list]] = {}
_AMBIENT_SPRITE: np.ndarray | None = None


def _ambient_state(height: int, width: int) -> tuple[np.ndarray, list]:
    key = (height, width)
    if key not in _AMBIENT_CACHE:
        _AMBIENT_CACHE[key] = _ambient_shape(height, width)
    return _AMBIENT_CACHE[key]


def _ambient_sprite(size: int = 13) -> np.ndarray:
    global _AMBIENT_SPRITE
    if _AMBIENT_SPRITE is None:
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        r = (size - 1) / 2.0
        _AMBIENT_SPRITE = np.exp(-(((xx - r) ** 2 + (yy - r) ** 2) / (2.2 * (size / 4.0) ** 2)))
    return _AMBIENT_SPRITE


def _ambient_light(fr: np.ndarray, t: int) -> np.ndarray:
    """A held pose must still be lit by something that moves.

    Owner complaint (audit line 63): the Reel reads as a slideshow. The painted
    poses already carry rain/sway/steam, but measured on a real encode those
    land at median 1.98 / p10 0.89 interframe motion -- under the floor. This
    adds the two cheapest honest things: a slow exposure breath and a light
    wave travelling down the frame, plus rising dust motes. No pose is scaled,
    cropped or panned (owner keyframe-camera ban stays intact); only light
    moves. Verified end-to-end by `scripts/instagram_slideshow_gate.py`.
    """
    height, width = fr.shape[0], fr.shape[1]
    yy, motes = _ambient_state(height, width)
    phase = t / FPS
    breath = 1.0 + AMBIENT_BREATH * math.sin(phase / 2.6 * math.tau)
    # Additive, not multiplicative: on a night scene a 2% gain moves almost no
    # luma at all, so the light has to add absolute brightness to be seen (and
    # to be measured) on dark poses as well as bright ones.
    wave = AMBIENT_WAVE * (0.5 + 0.5 * np.sin(math.tau * (yy * 1.15 - phase / 3.7)))
    out = fr * breath + wave.astype(np.float32)[:, :, None]

    sprite = _ambient_sprite()
    h, w = sprite.shape
    for mx, my, m in motes:
        speed = 0.05 + 0.05 * ((m * 37) % 11) / 11.0
        y = int((my - speed * t) % height)
        x = int((mx + 9 * math.sin(phase * 0.7 + m)) % width)
        pulse = 0.5 + 0.5 * math.sin(phase * (1.2 + 0.05 * m) + m)
        y0, x0 = y - h // 2, x - w // 2
        if y0 < 0 or x0 < 0 or y0 + h > height or x0 + w > width:
            continue
        out[y0:y0 + h, x0:x0 + w] += (sprite * (0.5 + 0.5 * pulse) * AMBIENT_MOTES_GAIN)[:, :, None]
    return out


def render(frames: list[Path], holds: list[float], bounce: bool, out: Path,
           scenes: list[dict] | None = None, *,
           allow_caption_only: bool = False,
           reused_audio: Path | None = None,
           crf: int = CRF) -> dict:
    """Render the poses. `scenes` optionally gives one dict per pose with
    caption, caption_top, xfade, rain, ripple_top, lamp [x, y], steam [x, y],
    sway, float (see _Afloat) and voice.

    `allow_caption_only` lets a speaking scene ship with its line as an on-screen
    caption when no free voice answers (recorded as ``caption_only``, never as
    speech). `reused_audio` re-muxes an already-finished audio track — used to
    re-render the same reel at the current frame rate without losing the voice
    performance that was recorded when the track was first produced.
    """
    scenes = list(scenes or [{} for _ in frames])
    if not len(frames) == len(holds) == len(scenes):
        raise ValueError("frames, holds and scenes must have the same length")
    if bounce:
        frames = frames + frames[-2::-1]
        holds = holds + holds[-2::-1]
        scenes = scenes + scenes[-2::-1]
    cache = {p: np.asarray(_load(p), dtype=np.float32) for p in set(frames)}
    out.parent.mkdir(parents=True, exist_ok=True)
    if reused_audio is not None:
        clips, providers = {}, []
    else:
        clips, providers = _dialogue(scenes, [p.parent for p in frames], out.parent,
                                     allow_caption_only=allow_caption_only)
    # A pose stays until its line has been spoken.
    holds = [max(h, 8 / FPS + _seconds(clips[i]) + 0.35) if i in clips else h for i, h in enumerate(holds)]
    afloat = [_Afloat(sc["float"], p.parent, h) if sc.get("float") else None
              for sc, p, h in zip(scenes, frames, holds)]
    rides = [_Ride(sc["ride"], cache[p]) if sc.get("ride") else None for sc, p in zip(scenes, frames)]
    counts = [max(1, round(h * FPS)) for h in holds]
    total = sum(counts)
    rain = _Rain(np.random.default_rng(7))
    steam = _steam_sprite()

    def living(i: int, t: int, local: int = 0) -> np.ndarray:
        sc = scenes[i]
        fr = cache[frames[i]].copy()
        if afloat[i]:
            fr = afloat[i].clear(fr)
        if rides[i]:
            fr = rides[i].paint(fr, t)
        if sc.get("sway"):
            fr = _sway(fr, t, sc["sway"])
        if sc.get("ripple_top") is not None:
            fr = _ripple(fr, t, float(sc["ripple_top"]))
        if sc.get("lamp"):
            fr = _lamp(fr, t, *sc["lamp"])
        if afloat[i]:
            fr = afloat[i].draw(fr, local, t)
        spot = sc.get("steam", [0.42, 0.47])
        if spot:
            h, w = steam.shape
            fade = 0.65 + 0.35 * np.sin(t * 0.09)
            sway = int(8 * np.sin(t * 0.06))
            y1 = int(SIZE[1] * spot[1])
            x0 = int(SIZE[0] * spot[0]) - w // 2 + sway
            y0, x1 = y1 - h, x0 + w
            if 0 <= y0 and 0 <= x0 and x1 <= SIZE[0]:
                # wisps travel upwards through a fixed envelope
                rise = np.roll(steam, -(t * 3) % h, axis=0)
                env = np.sin(np.linspace(0, np.pi, h))[:, None]
                sp = (rise * env * fade)[..., None]
                fr[y0:y1, x0:x1] = fr[y0:y1, x0:x1] * (1 - sp) + 255.0 * sp
        streaks = rain.layer(t, float(sc.get("rain", 1.0)))[..., None]
        fr = fr * (1 - streaks) + 255.0 * streaks
        return _ambient_light(fr, t)

    silent = out.parent / f"_{out.stem}_silent.mp4"
    proc = subprocess.Popen(
        [_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-an",
         "-c:v", "libx264", "-preset", "medium", "-crf", str(int(crf)),
         "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    t = 0
    for i, hold in enumerate(counts):
        text = str(scenes[i].get("caption") or "")
        label = _caption_layer(text, float(scenes[i].get("caption_top", 0.20))) if text else None
        same_before = i > 0 and scenes[i - 1].get("caption") == text
        same_after = i + 1 < len(counts) and scenes[i + 1].get("caption") == text
        xf = min(hold - 1, round(float(scenes[i].get("xfade", XFADE)) * FPS))
        for k in range(hold):
            fr = living(i, t, k)
            # dissolve into the next pose at the end of the hold
            if i + 1 < len(counts) and k >= hold - xf:
                a = (k - (hold - xf) + 1) / (xf + 1)
                a = a * a * (3 - 2 * a)
                fr = fr * (1 - a) + living(i + 1, t) * a
            if label is not None:
                fade = min(1.0, 1.0 if same_before else (k + 1) / 10,
                           1.0 if same_after else (hold - k) / 10)
                al = label[..., 3:] / 255.0 * fade
                fr = fr * (1 - al) + label[..., :3] * al
            proc.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())
            t += 1
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("frame encode failed")

    # audio bed: soft piano (existing finisher) + procedural rain hiss
    from scripts.ig_reel_finisher import make_bed  # noqa: WPS433

    dur = total / FPS
    ff = _ffmpeg()
    caption_only_lines = sum(1 for p in providers if p == "caption_only")
    if reused_audio is not None:
        # Same reel, same performance, current frame rate: the finished audio
        # track is kept and only the picture is rebuilt.
        source = Path(reused_audio)
        if not source.is_file():
            raise RuntimeError(f"reused audio missing: {source}")
        done = subprocess.run(
            [ff, "-y", "-v", "error", "-i", str(silent), "-i", str(source),
             "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
             "-movflags", "+faststart", "-shortest", str(out)],
            capture_output=True, timeout=900)
        if done.returncode != 0:
            raise RuntimeError(done.stderr.decode()[-600:])
        silent.unlink(missing_ok=True)
        _decode_verify(out)
        return {"duration_seconds": round(dur, 3), "dialogue": providers,
                "audio": "reused_source", "audio_source": str(source),
                "caption_only_lines": caption_only_lines}
    bed = make_bed(dur, "soft_piano_lofi")
    rain_wav = out.parent / "_rain.wav"
    _synth_rain(rain_wav, dur)
    # Optional in-scene dialogue ("voice" on a scene, see _dialogue): a character
    # speaks inside the scene over a ducked music bed, starting a few frames
    # after the pose lands. Scenes without it keep the plain bed+rain mix.
    voices: list[tuple[int, Path]] = []
    starts = [0]
    for c in counts:
        starts.append(starts[-1] + c)
    for i, clip in clips.items():
        voices.append((starts[i] + 8, clip))
    mix_wav: Path | None = None
    mix2_wav: Path | None = None
    if voices:
        parts = ["[0:a]volume=0.8[bed]", "[1:a]volume=0.45[rain]"]
        labels = ["[bed]", "[rain]"]
        for n, (start_frame, _clip) in enumerate(voices):
            ms = round(start_frame * 1000 / FPS)
            parts.append(
                f"[{n + 2}:a]aresample=48000,aformat=channel_layouts=stereo,"
                f"adelay={ms}|{ms},volume=1.3[v{n}]"
            )
            labels.append(f"[v{n}]")
        weights = " ".join(["1"] * len(labels))
        mix_filt = ";".join(parts + [
            f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:"
            f"weights={weights}:normalize=0[a]"
        ])
        mix_wav = out.parent / f"_{out.stem}_mix.wav"
        mix_cmd = [ff, "-y"]
        for src in [bed, rain_wav] + [c for _s, c in voices]:
            mix_cmd += ["-i", str(src)]
        mix_cmd += ["-filter_complex", mix_filt, "-map", "[a]",
                    "-ar", "48000", "-ac", "2", str(mix_wav)]
        made = subprocess.run(mix_cmd, capture_output=True, timeout=900)
        if made.returncode != 0:
            raise RuntimeError(made.stderr.decode()[-600:])
        # Measure this exact mix with ebur128 (the same meter the A/V gate
        # uses), then apply one steady makeup gain into a peak limiter.
        # Loudnorm's own target lands low when dialogue is sparse in a long
        # quiet bed (measured -18.4 and -16.7 LUFS against a -14 target),
        # so guessing from its offset is not reliable here.
        probe = subprocess.run(
            [ff, "-i", str(mix_wav), "-af", "ebur128=peak=true",
             "-f", "null", "-"],
            capture_output=True, timeout=900)
        tail = probe.stderr.decode("utf-8", "replace")
        tail = tail[tail.rfind("Summary:"):] if "Summary:" in tail else ""
        mi = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
        if mi is None or float(mi.group(1)) <= -60:
            raise RuntimeError("dialogue mix measured silent; refusing to guess loudness")
        gain = -13.5 - float(mi.group(1))
        mix2_wav = out.parent / f"_{out.stem}_mix2.wav"
        stage = subprocess.run(
            [ff, "-y", "-i", str(mix_wav),
             "-af", f"volume={gain:.2f}dB,alimiter=limit=0.78:level=false",
             "-ar", "48000", "-ac", "2", str(mix2_wav)],
            capture_output=True, timeout=900)
        if stage.returncode != 0:
            raise RuntimeError(stage.stderr.decode()[-600:])
        # The limiter eats some loudness on peaky dialogue; measure once
        # more and top up so the finished reel lands on target.
        probe2 = subprocess.run(
            [ff, "-i", str(mix2_wav), "-af", "ebur128=peak=true",
             "-f", "null", "-"],
            capture_output=True, timeout=900)
        tail2 = probe2.stderr.decode("utf-8", "replace")
        tail2 = tail2[tail2.rfind("Summary:"):] if "Summary:" in tail2 else ""
        mi2 = re.search(r"I:\s+(-?[\d.]+) LUFS", tail2)
        gain2 = -13.5 - float(mi2.group(1)) if mi2 else 0.0
        filt = f"[1:a]volume={gain2:.2f}dB,alimiter=limit=0.78:level=false[a]"
        cmd = [ff, "-y", "-i", str(silent), "-i", str(mix2_wav),
               "-filter_complex", filt]
    else:
        filt = ("[1:a][2:a]amix=inputs=2:duration=longest:weights=1 1:"
                "normalize=0,loudnorm=I=-14:TP=-1.2:LRA=11[a]")
        cmd = [ff, "-y"]
        for src in [silent, bed, rain_wav]:
            cmd += ["-i", str(src)]
        cmd += ["-filter_complex", filt]
    cmd += [
        "-map", "0:v", "-map", "[a]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-t", f"{dur:.3f}", str(out),
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=900)
    if mix_wav is not None:
        mix_wav.unlink(missing_ok=True)
    if mix2_wav is not None:
        mix2_wav.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode()[-600:])
    silent.unlink(missing_ok=True)
    rain_wav.unlink(missing_ok=True)
    for clip in out.parent.glob("_line*.mp3"):
        clip.unlink(missing_ok=True)
    _decode_verify(out)
    return {"duration_seconds": round(dur, 3), "dialogue": providers,
            "audio": "generated_bed_and_rain",
            "caption_only_lines": caption_only_lines}


def _synth_rain(path: Path, dur: float) -> None:
    """Quiet rain: a soft wash that swells slowly, plus separate drops.

    Plain filtered noise at full level covered the piano completely.
    """
    import wave

    from scipy.signal import butter, sosfilt

    sr = 48000
    n = int(sr * dur)
    rng = np.random.default_rng(11)
    wash = sosfilt(butter(2, [350, 5200], "band", fs=sr, output="sos"), rng.normal(0, 1, n))
    wash /= np.sqrt(np.mean(wash ** 2)) + 1e-9
    clock = np.arange(n) / sr
    swell = 0.8 + 0.2 * np.sin(2 * np.pi * clock / 6.5)
    out = 0.010 * wash * swell
    grain = np.exp(-np.arange(int(sr * 0.03)) / (sr * 0.005))
    ring = np.arange(grain.size) / sr
    for start in rng.integers(0, max(1, n - grain.size), int(dur * 14)):
        pitch = rng.uniform(900, 3200)
        out[start:start + grain.size] += (rng.uniform(0.004, 0.022)
                                          * grain * np.sin(2 * np.pi * pitch * ring))
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(sr)
        fh.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())


def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _decode_verify(out: Path) -> None:
    ff = _ffmpeg()
    probe = subprocess.run([ff, "-v", "error", "-i", str(out), "-f", "null", "-"],
                           capture_output=True, timeout=300)
    if probe.returncode != 0 or out.stat().st_size < 50_000:
        raise RuntimeError("DECODE_VERIFY_FAILED: " + probe.stderr.decode()[-300:])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--frames", nargs="+", default=[])
    ap.add_argument("--holds", nargs="+", type=float, default=[])
    ap.add_argument("--scenes", help="JSON list, one dict per pose: frame, hold, "
                    "caption, caption_top, xfade, rain, ripple_top, lamp, steam, sway, float, voice")
    ap.add_argument("--loop-bounce", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    frames, holds, scenes = [Path(f) for f in args.frames], list(args.holds), None
    if args.scenes:
        spec = Path(args.scenes)
        scenes = json.loads(spec.read_text(encoding="utf-8"))
        frames = [spec.parent / s["frame"] for s in scenes]
        holds = [float(s["hold"]) for s in scenes]
    if not frames:
        ap.error("give --frames/--holds or --scenes")
    for f in frames:
        if not f.is_file():
            print(f"missing frame: {f}", file=sys.stderr)
            return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    render(frames, holds, args.loop_bounce, out, scenes)
    print(f"OK decode-verified: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
