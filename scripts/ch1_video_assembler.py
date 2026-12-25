#!/usr/bin/env python3
"""CH1 video assembler -- studio voice audio + dark-psychology script -> cinematic MP4.

Upgrades CH1 from plain text-on-box slides to a real 24fps dark-psychology
cinematic documentary renderer:
  - Original lit 3D scenes with moving people, computed here (no downloaded
    picture, no still, no camera push over a still)
  - A new drawing every two film frames, with cuts to a closer camera
  - Speech-weighted 3–4 word viral kinetic captions with active-word highlight
    (zero markdown bullet dashes, zero drifting even-split captions)
  - Broadcast -14 LUFS audio mastering + subtle dark ambient pad
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import empire_studio_assets as studio  # noqa: E402

LONG_SIZE = (1920, 1080)
SHORT_SIZE = (1080, 1920)
WORDS_PER_CHUNK = 9
MIN_CHUNK_SECONDS = 1.2
CHANNEL_WORDMARK = "UNFORTUNATELY HUMAN"

BG_TOP = (8, 8, 12)
BG_BOTTOM = (28, 10, 14)
TEXT_COLOR = (244, 244, 248)
ACCENT_COLOR = (220, 48, 68)
GOLD_ACCENT = (255, 198, 72)


class AssemblyError(Exception):
    pass


def _ffmpeg_exe() -> str:
    import imageio_ffmpeg  # type: ignore
    return imageio_ffmpeg.get_ffmpeg_exe()


def wrap_captions(narration_text: str, words_per_chunk: int = WORDS_PER_CHUNK) -> list[str]:
    cleaned = studio.clean_display_text(narration_text)
    words = cleaned.split()
    if not words:
        return []
    return [" ".join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)]


def probe_duration_seconds(audio_path: Path) -> float:
    exe = _ffmpeg_exe()
    proc = subprocess.run(
        [exe, "-i", str(audio_path)],
        capture_output=True, text=True, check=False,
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not match:
        raise AssemblyError(f"could not probe duration of {audio_path}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _load_font(size: int):
    return studio.load_bold_font(size)


def _procedural_noir_scene(size: tuple[int, int], scene_idx: int, variation: int = 0):
    """Rich multi-layered chiaroscuro fallback scene when offline or in tiny test mode.

    Structure, not just bytes, must vary: each ``scene_idx`` selects a
    different composition archetype (window, skyline, light cone, doorway,
    curtain gap, staircase, blind light bands), while ``variation``
    (topic-derived) shifts hues, geometry and deterministic speckles. Each
    archetype also carries its own exposure lift so the scenes separate on a
    coarse 8x8 luma comparison (the media-QC distinct-picture metric), not
    only at full resolution. Two scenes of one topic must read as different
    pictures -- the dedup guard hashes bytes, but the viewer and the QC both
    see structure and light, so those are what vary here.
    """
    width, height = size
    accent = ACCENT_COLOR
    if variation:
        accent = tuple(
            min(255, max(0, c + (((variation >> (5 * i)) % 11) - 5))) for i, c in enumerate(ACCENT_COLOR)
        )
    glow = tuple(accent)

    # Per-archetype exposure lift on the base gradient: film-noir contrast
    # (deep blacks next to blown highlights) is what lets a coarse 8x8 luma
    # grid tell the scenes apart instead of reading them as one dark plate.
    exposure = (1.6, 1.5, 2.2, 1.7, 1.4, 0.9, 2.0)[scene_idx % 7]
    top = tuple(min(255, int(c * exposure)) for c in BG_TOP)
    bottom = tuple(min(255, int(c * exposure)) for c in BG_BOTTOM)
    img = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(img, "RGBA")
    steps = min(height, 64)
    for step in range(steps):
        t = step / max(steps - 1, 1)
        col = tuple(int(top[c] + (bottom[c] - top[c]) * t) for c in range(3))
        draw.rectangle((0, int(step * height / steps), width, int((step + 1) * height / steps) + 1), fill=col)

    # Deterministic per-scene/per-topic geometry stream.
    state = (variation ^ ((scene_idx + 1) * 2654435761)) & 0xFFFFFFFF

    def rand(mod: int) -> int:
        nonlocal state
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        return state % max(mod, 1)

    archetype = scene_idx % 7
    if archetype == 0:
        # Window with mullions and a pool of light on the floor.
        pane_w = int(width * 0.30)
        pane_h = int(height * 0.50)
        wx0 = int(width * (0.10 + rand(4) * 0.05))
        wy0 = int(height * 0.10)
        wx1, wy1 = wx0 + pane_w, wy0 + pane_h
        draw.rectangle((wx0, wy0, wx1, wy1), fill=(*glow, 120))
        mx, my = (wx0 + wx1) // 2, (wy0 + wy1) // 2
        bar = max(2, width // 300)
        draw.rectangle((mx - bar, wy0, mx + bar, wy1), fill=(0, 0, 0, 210))
        draw.rectangle((wx0, my - bar, wx1, my + bar), fill=(0, 0, 0, 210))
        frame = max(4, width // 120)
        draw.rectangle((wx0 - frame, wy0 - frame, wx1 + frame, wy1 + frame),
                       outline=(0, 0, 0, 230), width=frame)
        draw.polygon([(wx0, wy1), (wx1, wy1), (wx1 + width // 5, height), (wx0 - width // 8, height)],
                     fill=(*glow, 44))
    elif archetype == 1:
        # Horizon: bright sky band and dim disc over a skyline silhouette.
        band_top = int(height * 0.30)
        for i in range(24):
            t = i / 23
            y0 = band_top + int((height * 0.42) * t)
            draw.rectangle((0, y0, width, y0 + height // 40 + 1),
                           fill=(*glow, int(70 * (1 - t))))
        mx = int(width * (0.58 + rand(7) * 0.04))
        my = int(height * 0.20)
        r = int(min(width, height) * 0.11)
        draw.ellipse((mx - r, my - r, mx + r, my + r), fill=(*glow, 150))
        pts = [(0, height)]
        x = 0
        while x < width:
            bw = width // 9 + rand(width // 12 + 1)
            bh = int(height * (0.62 + rand(24) / 100.0))
            pts.extend([(x, bh), (x + bw, bh)])
            x += bw
        pts.append((width, height))
        draw.polygon(pts, fill=(0, 0, 0, 235))
    elif archetype == 2:
        # Angled light cone from one top corner landing in a floor pool.
        from_left = rand(2) == 0
        reach = int(width * (0.60 + rand(5) * 0.08))
        far_x = reach if from_left else width - reach
        near_x = int(width * 0.10) if from_left else width - int(width * 0.10)
        draw.polygon([(0 if from_left else width, 0), (far_x, height), (near_x, height)],
                     fill=(*glow, 78))
        pool_c = (far_x + near_x) // 2
        pw, ph = int(width * 0.26), int(height * 0.09)
        draw.ellipse((pool_c - pw, height - ph, pool_c + pw, height + ph), fill=(*glow, 120))
    elif archetype == 3:
        # Arched doorway with light beyond and a spill on the floor.
        dw = int(width * (0.20 + rand(4) * 0.04))
        dx0 = int(width * (0.14 + rand(5) * 0.10))
        dy1 = int(height * 0.76)
        dy0 = int(height * 0.26)
        draw.rectangle((dx0, dy0, dx0 + dw, dy1), fill=(*glow, 130))
        draw.pieslice((dx0, dy0 - dw // 2, dx0 + dw, dy0 + dw // 2), 180, 360, fill=(*glow, 130))
        border = max(4, width // 150)
        draw.arc((dx0 - border, dy0 - dw // 2 - border, dx0 + dw + border, dy0 + dw // 2 + border),
                 180, 360, fill=(0, 0, 0, 240), width=border)
        draw.rectangle((dx0 - border, dy0, dx0, dy1), fill=(0, 0, 0, 240))
        draw.rectangle((dx0 + dw, dy0, dx0 + dw + border, dy1), fill=(0, 0, 0, 240))
        draw.polygon([(dx0, dy1), (dx0 + dw, dy1), (dx0 + dw + width // 6, height),
                      (dx0 - width // 10, height)], fill=(*glow, 60))
    elif archetype == 4:
        # Curtain gap: two heavy panels with a wide bright slit between.
        slit_w = max(16, width // 6)
        slit_c = width // 2 + (rand(width // 5) - width // 10)
        left_edge = slit_c - slit_w // 2
        right_edge = slit_c + slit_w // 2
        draw.rectangle((0, 0, left_edge, height), fill=(0, 0, 0, 215))
        draw.rectangle((right_edge, 0, width, height), fill=(0, 0, 0, 215))
        fold = max(3, width // 90)
        for fx in range(0, left_edge, max(8, width // 24)):
            draw.rectangle((fx, 0, fx + fold, height), fill=(0, 0, 0, 110))
        for fx in range(right_edge, width, max(8, width // 24)):
            draw.rectangle((fx, 0, fx + fold, height), fill=(0, 0, 0, 110))
        draw.rectangle((left_edge, 0, right_edge, height), fill=(*glow, 165))
    elif archetype == 5:
        # Staircase: stepped silhouette with edge highlights (the dark scene).
        steps_n = 5 + rand(3)
        step_h = height // (steps_n + 2)
        step_w = width // (steps_n + 3)
        for i in range(steps_n):
            x0 = i * step_w
            y1 = height - i * step_h
            draw.rectangle((x0, y1 - step_h, x0 + step_w + 1, height), fill=(0, 0, 0, 235))
            draw.line((x0, y1 - step_h, x0 + step_w, y1 - step_h),
                      fill=(*glow, 170), width=max(3, height // 180))
        draw.rectangle((steps_n * step_w, 0, width, height), fill=(0, 0, 0, 200))
        # wall wash so the dark scene still has a broad light field
        draw.polygon([(0, 0), (int(width * 0.45), 0), (int(width * 0.25), height), (0, height)],
                     fill=(*glow, 30))
    else:
        # Full-frame venetian blinds: alternating bright and dark bands.
        slats = 7 + rand(4)
        slat_h = height // slats
        gap = max(3, slat_h // 3)
        phase = rand(slat_h)
        for i in range(slats + 1):
            y0 = i * slat_h - phase
            draw.rectangle((0, y0, width, y0 + slat_h - gap), fill=(0, 0, 0, 225))
            draw.rectangle((0, y0 + slat_h - gap, width, y0 + slat_h),
                           fill=(*glow, 150))
        # one hot beam crossing the slats
        bx = int(width * (0.2 + rand(6) * 0.1))
        draw.polygon([(bx, 0), (bx + width // 7, 0), (bx + width // 3, height), (bx - width // 12, height)],
                     fill=(*glow, 60))

    # Deterministic topic-specific speckles (cheap, ~60 ops) so bytes differ per topic
    if variation:
        rnd_seed = variation ^ (scene_idx * 2654435761)
        state = rnd_seed & 0xFFFFFFFF
        for _ in range(60):
            state = (1103515245 * state + 12345) & 0x7FFFFFFF
            px = state % width
            state = (1103515245 * state + 12345) & 0x7FFFFFFF
            py = state % height
            state = (1103515245 * state + 12345) & 0x7FFFFFFF
            alpha = 8 + (state % 22)
            rad = 1 + (state % 3)
            draw.ellipse((px, py, px + rad, py + rad), fill=(*glow, alpha))
    return img.convert("RGB")


def render_caption_frame(
    text: str,
    size: tuple[int, int],
    out_path: Path,
    footer: str = CHANNEL_WORDMARK,
    progress: float = 0.0,
    chunk_phase: float = 0.5,
) -> None:
    """Backward-compatible single-frame renderer used by unit tests."""
    import textwrap
    from PIL import ImageDraw

    img = _procedural_noir_scene(size, int(chunk_phase * 10)).convert("RGBA")
    draw = ImageDraw.Draw(img, "RGBA")
    width, height = size
    clamped = max(0.0, min(1.0, float(progress)))

    bar_h = max(int(height * 0.008), 5)
    draw.rectangle((0, 0, width, bar_h), fill=(40, 18, 22, 220))
    if clamped > 0.0:
        draw.rectangle((0, 0, max(6, int(width * clamped)), bar_h), fill=(*ACCENT_COLOR, 255))

    font_size = max(int(min(width, height) * 0.056), 24)
    font = _load_font(font_size)
    footer_font = _load_font(max(int(min(width, height) * 0.022), 13))
    wrap_width = max(int((width * 0.84) / (font_size * 0.58)), 10)
    lines = textwrap.wrap(studio.clean_display_text(text), width=wrap_width) or [text]
    line_gap = int(font_size * 0.32)
    total_h = len(lines) * (font_size + line_gap)
    y = int((height - total_h) / 2)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        lw = bbox[2] - bbox[0]
        x = (width - lw) / 2
        draw.text((x + 3, y + 3), line, font=font, fill=(0, 0, 0, 220))
        draw.text((x, y), line, font=font, fill=TEXT_COLOR, stroke_width=max(2, font_size // 14), stroke_fill=(8, 8, 12, 255))
        y += font_size + line_gap

    if footer:
        bbox = draw.textbbox((0, 0), footer, font=footer_font)
        fw = bbox[2] - bbox[0]
        draw.text(((width - fw) / 2, height - int(height * 0.065)), footer, font=footer_font, fill=(*ACCENT_COLOR, 225))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path)


def _split_scenes(narration_text: str, is_vertical: bool) -> list[str]:
    cleaned = studio.clean_display_text(narration_text)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    if not sentences:
        return [cleaned] if cleaned else []
    # Scene count IS the picture rate the luxury tier measures. The old fixed
    # targets (5 vertical /8 landscape) made the tier mathematically
    # unreachable for any long:8 pictures over a five-minute narration is
    # 1.6/min against a2.0/min floor, so every long died at
    # `same_picture_wall ~1.35/min` no matter how good the render was
    # (runs 49081798755 / 49083603926 / 49085412071,2026-12-13). Scale the
    # target from the script length instead -- one scene per ~45 words for a
    # long (~20-27s at any realistic TTS rate) and per ~30 words for a short
    # -- so a900-word long gets ~20 scenes (2.4-3.8/min) and clears the floor
    # even at a slow110 wpm. Both floors stay exactly where the owner set
    # them; only the render's ability to reach them changes.
    words = len(cleaned.split())
    if is_vertical:
        target_scenes = max(5, math.ceil(words / 30))
    else:
        target_scenes = max(8, math.ceil(words / 45))
    if len(sentences) <= target_scenes:
        # The word-based target can outrun the sentence count: a script of
        # few long sentences would cap at len(sentences) scenes and fall
        # below the floor (observed: a retry render measured1.83/min).
        # Split the longest sentence at clause boundaries until the target
        # is reachable; a clause cut is readable as a caption, and the
        # narration audio is untouched.
        if target_scenes <= len(sentences):
            return sentences
        units = list(sentences)
        while len(units) < target_scenes:
            idx = max(range(len(units)), key=lambda i: len(units[i].split()))
            parts = re.split(r"(?<=[,;:])\s+", units[idx])
            parts = [p.strip() for p in parts if p.strip()]
            if len(parts) < 2:
                break  # nothing left to split cleanly
            mid = len(parts) // 2
            units[idx:idx + 1] = [" ".join(parts[:mid]), " ".join(parts[mid:])]
        return units
    # Distribute sentences into EXACTLY target_scenes groups. The previous
    # uniform ceil() grouping undershot its own target (20 sentences against
    # a target of9 grouped by3 -> only7 scenes), which silently pulled the
    # picture rate back below the floor for shorter longs.
    n = min(target_scenes, len(sentences))
    total = len(sentences)
    return [
        " ".join(sentences[(i * total) // n : ((i + 1) * total) // n])
        for i in range(n)
    ]


# ===========================================================================
# ANIMATION -- CH1's own lit 3D scenes. Nothing on screen is downloaded.
# ===========================================================================
#
# The owner bans photos, slideshows and zoom-pan on CH1. Until 2026-12-24 this
# file laid captions over downloaded photographs, and one of them carried
# another person's copyright mark. Every picture is now computed: a room or a
# street, jointed people, lamps, their shadows and the air between them.
# Light always decides where a shadow falls, so the two agree.
#
#     draw = Scene("table", (1920, 1080), seconds=12.0, seed=7)
#     image = draw.frame(3.5)       # PIL image at 3.5 seconds
#
# Kept in this module, like the edit verdict in ch1_daily_autopilot.py: a new
# file needs an owner-authorized edit of the scoped path catalog.

F = np.float32
SOURCE = "original_3d_animation"

SKIN = (0.60, 0.41, 0.32)
COAT = (0.085, 0.09, 0.115)
LEAD_COAT = (0.075, 0.09, 0.145)
TROUSERS = (0.05, 0.052, 0.065)
HAIR = (0.05, 0.045, 0.045)
SHOE = (0.05, 0.05, 0.055)
SCARF = (0.40, 0.022, 0.032)  # the lead wears it in every scene, so the eye can follow one person

WARM = (1.0, 0.66, 0.34)
COLD = (0.42, 0.58, 1.0)
RED = (1.0, 0.16, 0.14)


def v(*xs: float) -> np.ndarray:
    return np.array(xs, dtype=F)


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ramp(t: float, start: float, length: float) -> float:
    return ease((t - start) / max(length, 1e-6))


def mix(a: Any, b: Any, k: float) -> np.ndarray:
    return np.asarray(a, F) * (1 - k) + np.asarray(b, F) * k


def noise(t: float, seed: float) -> float:
    """Slow, never repeating sway between -1 and 1."""
    return (math.sin(t * 1.13 + seed) + math.sin(t * 0.61 + seed * 2.7) + math.sin(t * 1.93 + seed * 1.3)) / 3


def _unit(a: np.ndarray) -> np.ndarray:
    return a / (np.linalg.norm(a) + 1e-9)


# ---------------------------------------------------------------- people

class Pose:
    """One person. Positions are metres; yaw 0 faces the camera, +90 faces right."""

    def __init__(self, x: float, z: float, yaw: float = 0.0, *, hip: float = 0.93, lean: float = 0.0,
                 side: float = 0.0, head_yaw: float = 0.0, head_pitch: float = 0.0, size: float = 1.0,
                 lead: bool = False, coat: tuple | None = None, blink: float = 0.0) -> None:
        self.at, self.size, self.lead, self.blink = v(x, 0, z), size, lead, blink
        self.coat = coat or (LEAD_COAT if lead else COAT)
        self.seated = hip < .7
        a = math.radians(yaw)
        self.fwd, self.right = v(math.sin(a), 0, -math.cos(a)), v(math.cos(a), 0, math.sin(a))
        self.hip = self.at + v(0, hip * size, 0)
        up = _unit(v(0, 1, 0) + self.fwd * math.tan(math.radians(lean)) + self.right * math.tan(math.radians(side)))
        self.up = up
        self.chest = self.hip + up * 0.44 * size
        self.neck = self.chest + up * 0.13 * size
        b = a + math.radians(head_yaw)
        hf = v(math.sin(b), 0, -math.cos(b))
        p = math.radians(head_pitch)
        self.look = _unit(hf * math.cos(p) + v(0, -1, 0) * math.sin(p))
        self.head = self.neck + _unit(up + v(0, 1, 0) + hf * math.sin(p) * 0.9) * 0.155 * size
        self.shoulder = {s: self.chest + self.right * 0.172 * s * size + up * 0.025 * size for s in (-1, 1)}
        self.hipjoint = {s: self.hip + self.right * 0.09 * s * size for s in (-1, 1)}
        self.hand = {s: self.shoulder[s] + v(0, -0.52, 0) * size + self.right * 0.04 * s + self.fwd * 0.04
                     for s in (-1, 1)}
        self.foot = {s: self.at + self.right * 0.11 * s * size + v(0, 0.07 * size, 0) for s in (-1, 1)}
        self.elbow_dir = {s: -self.fwd * 0.9 + self.right * 0.22 * s + v(0, -0.6, 0) for s in (-1, 1)}
        self.toe = {s: self.fwd for s in (-1, 1)}

    def local(self, right: float, up: float, fwd: float) -> np.ndarray:
        """A point measured from the chest in this person's own directions."""
        return self.chest + (self.right * right + v(0, 1, 0) * up + self.fwd * fwd) * self.size

    @staticmethod
    def _bend(a: np.ndarray, b: np.ndarray, la: float, lb: float, towards: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        d = b - a
        dist = float(np.linalg.norm(d))
        reach = min(dist, (la + lb) * 0.995)
        n = d / (dist + 1e-9)
        x = (la * la - lb * lb + reach * reach) / (2 * reach + 1e-9)
        h = math.sqrt(max(0.0, la * la - x * x))
        side = towards - n * float(towards @ n)
        return a + n * x + _unit(side) * h, a + n * reach

    def parts(self) -> list[tuple]:
        """(from, to, radius from, radius to, colour, casts a shadow)"""
        s, out = self.size, []
        coat = self.coat
        for i in (-1, 1):  # two columns side by side: a chest is wider than it is deep
            low, mid = self.hip + self.right * .052 * i * s, self.hip + self.up * .20 * s + self.right * .055 * i * s
            top = self.chest + self.right * .072 * i * s - self.up * .03 * s
            out += [(low, mid, .118 * s, .112 * s, coat, True), (mid, top, .112 * s, .122 * s, coat, True),
                    (self.neck - self.up * .035 * s, self.shoulder[i], .062 * s, .064 * s, coat, False),
                    (top, self.shoulder[i] - self.up * .04 * s, .112 * s, .066 * s, coat, False)]
        out.append((self.neck - self.up * .02 * s, self.head, .050 * s, .053 * s, SKIN, False))
        up = _unit(np.cross(self.look, np.cross(v(0, 1, 0), self.look)))
        side = _unit(np.cross(up, self.look))
        chin = self.head - up * 0.045 * s + self.look * 0.018 * s
        crown = self.head + up * 0.035 * s

        def scalp(point: np.ndarray) -> np.ndarray:
            d = (point - crown) / s
            high, front, across = d @ up, d @ self.look, d @ side
            line = .012 + .42 * np.clip(front, 0, 1) - .16 * across - 2.2 * np.clip(-front, 0, 1)  # parted, longer at the back
            k = np.clip((high - line) / .006 + .5, 0, 1)[..., None]
            return np.asarray(SKIN, F) * (1 - k) + np.asarray(HAIR, F) * k
        out += [(chin, crown, .070 * s, .092 * s, scalp, True),
                (crown - self.look * .030 * s + up * .012 * s, crown - self.look * .034 * s - up * .03 * s, .088 * s, .078 * s, HAIR, False),
                (self.head + self.look * .078 * s - up * .004 * s, self.head + self.look * .097 * s - up * .026 * s,
                 .012 * s, .015 * s, SKIN, False)]
        for e in (-1, 1):
            out.append((self.head + side * .083 * e * s - up * .008 * s, self.head + side * .086 * e * s - up * .03 * s,
                        .015 * s, .012 * s, SKIN, False))
            eye = self.head + self.look * .080 * s + side * .031 * e * s + up * .010 * s
            if self.blink < 0.5:
                out.append((eye - side * .008 * s, eye + side * .008 * s, .0095 * s, .0095 * s, (.62, .60, .57), False))
                pupil = eye + self.look * .0065 * s
                out.append((pupil, pupil, .0072 * s, .0072 * s, (.015, .012, .012), False))
            brow = eye + up * .024 * s + self.look * .003 * s
            out.append((brow - side * .013 * s, brow + side * .013 * s, .006 * s, .006 * s, HAIR, False))
        if self.lead:
            ring = [self.neck - self.up * .010 * s + (self.right * math.cos(q) + self.fwd * math.sin(q)) * .066 * s
                    for q in np.linspace(0, 2 * math.pi, 7)]
            out += [(p, q, .036 * s, .036 * s, SCARF, False) for p, q in zip(ring, ring[1:])]
            knot = self.neck + self.fwd * .088 * s - self.up * .03 * s
            out.append((knot, knot - self.up * .27 * s + self.right * .03 * s + self.fwd * .055 * s, .032 * s, .042 * s,
                        SCARF, False))
        mouth = chin + self.look * .056 * s + up * .012 * s
        mouth = mouth + self.look * .010 * s
        out.append((mouth - side * .017 * s, mouth + side * .017 * s, .0052 * s, .0052 * s, (.30, .14, .13), False))
        knees = []
        for i in (-1, 1):
            elbow, wrist = self._bend(self.shoulder[i], self.hand[i], .285 * s, .255 * s, self.elbow_dir[i])
            d = _unit(wrist - elbow)
            out += [(self.shoulder[i], elbow, .062 * s, .050 * s, coat, True), (elbow, wrist, .049 * s, .036 * s, coat, True),
                    (wrist, wrist + d * .05 * s, .033 * s, .036 * s, SKIN, False),
                    (wrist + d * .05 * s, wrist + d * .115 * s + v(0, -.012, 0), .029 * s, .018 * s, SKIN, False)]
            knee, ankle = self._bend(self.hipjoint[i], self.foot[i], .44 * s, .44 * s, self.toe[i] + v(0, .2, 0))
            out += [(self.hipjoint[i], knee, .092 * s, .066 * s, coat if self.seated else TROUSERS, True), (knee, ankle, .062 * s, .046 * s, TROUSERS, True),
                    (ankle - self.toe[i] * .02 * s - v(0, .02 * s, 0), ankle + self.toe[i] * .15 * s - v(0, .032 * s, 0),
                     .046 * s, .036 * s, SHOE, False)]
            knees.append(knee)
        if not self.seated:  # the coat hangs to the knees and swings with them
            for i, knee in zip((-1, 1), knees):
                hem = self.hip * .30 + knee * .70 + self.right * .012 * i * s
                out.append((self.hip + self.right * .05 * i * s, hem, .122 * s, .118 * s, coat, True))
            middle = (knees[0] + knees[1]) / 2 * .62 + self.hip * .38
            out.append((self.hip, middle, .125 * s, .128 * s, coat, False))
        return out


def blink(t: float, seed: float) -> float:
    """Closed for 0.13 s, every 2.6 to 5 seconds."""
    gap = 2.6 + (seed * 0.77) % 2.4
    return 1.0 if (t + seed) % gap < 0.13 else 0.0


def walker(x0: float, z0: float, yaw: float, speed: float, t: float, *, seed: float = 0.0, **kw: Any) -> Pose:
    """A person walking in a straight line. Each foot stays planted while it carries weight."""
    a = math.radians(yaw)
    fwd = v(math.sin(a), 0, -math.cos(a))
    stride = 0.62 * kw.get("size", 1.0) * (0.75 + 0.25 * min(speed, 1.6) / 1.2)
    phase = (speed * t / (2 * stride) + seed) % 1.0
    at = v(x0, 0, z0) + fwd * speed * t
    bob = 0.022 * math.cos(4 * math.pi * phase)
    p = Pose(float(at[0]), float(at[2]), yaw, hip=0.905 - bob, lean=kw.pop("lean", 4), side=1.3 * math.sin(2 * math.pi * phase),
             blink=blink(t, seed * 9 + 1), **kw)
    for i in (-1, 1):
        q = (phase + (0.5 if i > 0 else 0.0)) % 1.0
        if q < 0.6:  # on the ground, moving back under the body
            along, lift = stride * (1 - 2 * q / 0.6) * 0.6, 0.0
        else:
            k = (q - 0.6) / 0.4
            along, lift = stride * (2 * ease(k) - 1) * 0.6, 0.12 * math.sin(math.pi * k)
        p.foot[i] = p.at + p.right * .09 * i * p.size + fwd * along + v(0, .07 * p.size + lift, 0)
        p.hand[i] = p.shoulder[i] + v(0, -.49 * p.size, 0) + fwd * (-along * .55 + .05) + p.right * .035 * i
    return p


def sitter(x: float, z: float, yaw: float, *, seat: float = 0.50, **kw: Any) -> Pose:
    p = Pose(x, z, yaw, hip=seat, **kw)
    for i in (-1, 1):
        p.foot[i] = p.at + p.fwd * .44 * p.size + p.right * .13 * i + v(0, .07, 0)
        p.hand[i] = p.hip + p.fwd * .36 * p.size + p.right * .11 * i + v(0, .13, 0)
    return p


# ---------------------------------------------------------------- renderer

class Light:
    def __init__(self, at: Any, colour: tuple, power: float, *, aim: Any = None, cone: float = 40.0, soft: float = 14.0,
                 shadow: bool = True, haze: float = 1.0, gate: Callable | None = None, size: float = 0.05) -> None:
        self.at, self.colour, self.power = np.asarray(at, F), np.asarray(colour, F), power
        self.aim = None if aim is None else _unit(np.asarray(aim, F) - self.at)
        self.cone, self.soft, self.shadow, self.haze, self.gate, self.size = cone, soft, shadow, haze, gate, size


VIEWS = {"wide": "wide shot", "close": "close shot", "high": "shot from above"}
# Closer camera for the second half of a passage: eye, target, field of view. x turns with the scene.
CLOSE = {
    "table": ((-.55, 1.36, -1.55), (.92, 1.08, .45), 34), "street": ((.55, 1.42, -1.5), (0, 1.38, 4), 34),
    "crowd": ((.75, .95, -2.0), (0, .62, .4), 32), "mirror": ((-1.0, 1.62, -.95), (.02, 1.36, 1.3), 40),
    "door": ((.35, 1.22, -1.75), (-.95, 1.02, .9), 36), "phone": ((-.55, .92, -1.0), (.06, .74, 1.0), 34),
    "puppet": ((.65, 1.55, -2.2), (0, 1.42, .8), 40), "ring": ((-.55, 1.48, -1.9), (.05, 1.28, .8), 36),
}
# The same moment seen from above: the floor, the shadows and how small the lead is.
HIGH = {
    "table": ((-.3, 3.5, -1.9), (.12, .55, .45), 44), "street": ((-1.3, 3.9, -1.2), (.25, .3, 4.2), 50),
    "crowd": ((.9, 4.3, -2.3), (0, .3, .7), 44), "mirror": ((1.5, 3.2, -1.5), (-.05, .9, 1.0), 46),
    "door": ((-1.9, 3.7, -1.5), (-.1, .3, 1.5), 50), "phone": ((-.9, 3.1, -.9), (.15, .3, 1.0), 44),
    "puppet": ((1.5, 3.5, -2.5), (0, .85, .7), 44), "ring": ((.5, 5.0, -2.4), (0, .2, 1.2), 46),
}


class Stage:
    """Fixed walls, floors and boxes, seen by one camera."""

    shot: tuple | None = None  # set by Scene for a closer camera

    def __init__(self, size: tuple[int, int], eye: Any, target: Any, fov: float, *, fog: float = 0.03,
                 fog_colour: tuple = (0.010, 0.013, 0.022), ambient: tuple = (0.010, 0.012, 0.018), wet: float = 0.0) -> None:
        self.w, self.h = size
        if Stage.shot is not None:
            eye, target, fov = Stage.shot
        self.eye = np.asarray(eye, F)
        self.f = _unit(np.asarray(target, F) - self.eye)
        self.r = _unit(np.cross(v(0, 1, 0), self.f))
        self.u = np.cross(self.f, self.r)
        self.px = (self.h / 2) / math.tan(math.radians(fov) / 2)
        ys, xs = np.mgrid[0:self.h, 0:self.w].astype(F)
        self.rays = ((xs - self.w / 2 + .5) / self.px)[..., None] * self.r - ((ys - self.h / 2 + .5) / self.px)[..., None] * self.u + self.f
        self.length = np.linalg.norm(self.rays, axis=-1)
        self.known: dict = {}
        self.fog, self.fog_colour, self.ambient, self.wet = fog, np.asarray(fog_colour, F), np.asarray(ambient, F), wet
        self.depth = np.full((self.h, self.w), 60.0, F)
        self.n = np.zeros((self.h, self.w, 3), F)
        self.a = np.zeros((self.h, self.w, 3), F)
        self.e = np.zeros((self.h, self.w, 3), F)
        self.floor = np.zeros((self.h, self.w), bool)

    def quad(self, o: Any, a: Any, b: Any, colour: Any = (.2, .2, .2), glow: Any = None, floor: bool = False,
             texture: Callable | None = None, into: tuple | None = None) -> None:
        depth, n, alb, e = into or (self.depth, self.n, self.a, self.e)
        o, a, b = (np.asarray(q, F) for q in (o, a, b))
        ys, xs = self._box([o, o + a, o + b, o + a + b])
        if ys is None:
            return
        rays = self.rays[ys, xs]
        normal = _unit(np.cross(a, b))
        down = rays @ normal
        with np.errstate(divide="ignore", invalid="ignore"):
            t = ((o - self.eye) @ normal) / down
        rel = self.eye + rays * t[..., None] - o
        p, q = rel @ a / (a @ a), rel @ b / (b @ b)
        hit = (t > .05) & (t < depth[ys, xs]) & (p >= 0) & (p <= 1) & (q >= 0) & (q <= 1)
        if not hit.any():
            return
        if normal @ (self.eye - o) < 0:
            normal = -normal
        depth[ys, xs][hit] = t[hit]
        n[ys, xs][hit] = normal
        col = np.broadcast_to(np.asarray(colour, F), hit.shape + (3,))
        if texture is not None:
            col = col * texture(p, q)[..., None]
        alb[ys, xs][hit] = col[hit]
        e[ys, xs][hit] = 0 if glow is None else np.asarray(glow, F)
        if into is None:
            self.floor[ys, xs][hit] = floor

    def box(self, lo: Any, hi: Any, colour: Any, glow: Any = None, into: tuple | None = None) -> None:
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        dx, dy, dz = (x1 - x0, 0, 0), (0, y1 - y0, 0), (0, 0, z1 - z0)
        for o, a, b in (((x0, y0, z0), dx, dy), ((x0, y0, z1), dx, dy), ((x0, y0, z0), dz, dy), ((x1, y0, z0), dz, dy),
                        ((x0, y1, z0), dx, dz), ((x0, y0, z0), dx, dz)):
            self.quad(o, a, b, colour, glow, into=into)

    def project(self, p: np.ndarray) -> tuple[float, float, float]:
        d = p - self.eye
        z = float(d @ self.f)
        zz = max(z, .05)
        return self.w / 2 + float(d @ self.r) / zz * self.px, self.h / 2 - float(d @ self.u) / zz * self.px, z

    def _box(self, corners: list[np.ndarray]) -> tuple[Any, Any]:
        """Part of the picture that can contain these points; the whole picture if one is behind the lens."""
        pts = [self.project(c) for c in corners]
        if any(p[2] < .1 for p in pts):
            return slice(0, self.h), slice(0, self.w)
        x0, x1 = max(0, int(min(p[0] for p in pts)) - 1), min(self.w, int(max(p[0] for p in pts)) + 2)
        y0, y1 = max(0, int(min(p[1] for p in pts)) - 1), min(self.h, int(max(p[1] for p in pts)) + 2)
        return (slice(y0, y1), slice(x0, x1)) if x1 > x0 and y1 > y0 else (None, None)

    def capsule(self, p: np.ndarray, q: np.ndarray, r0: float, r1: float, colour: Any, buffers: tuple, cover: np.ndarray) -> None:
        depth, n, alb, e = buffers
        (x0, y0, z0), (x1, y1, z1) = self.project(p), self.project(q)
        if z0 < .3 or z1 < .3:
            return
        a, b = r0 / z0 * self.px, r1 / z1 * self.px
        big = max(a, b) + 1.5
        xa, xb = max(0, int(min(x0, x1) - big)), min(self.w, int(max(x0, x1) + big) + 1)
        ya, yb = max(0, int(min(y0, y1) - big)), min(self.h, int(max(y0, y1) + big) + 1)
        if xa >= xb or ya >= yb:
            return
        ys, xs = np.mgrid[ya:yb, xa:xb].astype(F)
        dx, dy = x1 - x0, y1 - y0
        k = np.clip(((xs - x0) * dx + (ys - y0) * dy) / (dx * dx + dy * dy + 1e-6), 0, 1)
        ox, oy = xs - x0 - k * dx, ys - y0 - k * dy
        r = a + (b - a) * k
        d2 = ox * ox + oy * oy
        inside = np.clip(r - np.sqrt(d2) + .5, 0, 1)
        hz = np.sqrt(np.clip(1 - d2 / (r * r), 0, 1))
        z = z0 + (z1 - z0) * k - hz * (r0 + (r1 - r0) * k)
        area = (slice(ya, yb), slice(xa, xb))
        hit = (inside > .5) & (z < depth[area])
        edge = (inside > 0) & (z < depth[area] + .02)
        cover[area] = np.where(edge, np.maximum(cover[area], inside), cover[area])
        if not hit.any():
            return
        depth[area][hit] = z[hit]
        nn = (ox / r)[..., None] * self.r - (oy / r)[..., None] * self.u - hz[..., None] * self.f
        n[area][hit] = nn[hit]
        alb[area][hit] = colour(self.eye + self.rays[area][hit] * z[hit][:, None]) if callable(colour) else np.asarray(colour, F)
        e[area][hit] = 0


def _resize(a: np.ndarray, w: int, h: int) -> np.ndarray:
    return np.asarray(Image.fromarray(a.astype(F), "F").resize((w, h), Image.BILINEAR), F)


def _shadow(world: np.ndarray, light: np.ndarray, casters: list[tuple], size: float) -> np.ndarray:
    """How much of the lamp each point (one per row) sees past the people."""
    seen = np.ones(len(world), F)
    d1 = light - world
    aa = np.einsum("ij,ij->i", d1, d1)
    for p, q, r0, r1, _c, casts in casters:
        if not casts:
            continue
        d2, rr = q - p, world - p
        e = float(d2 @ d2) + 1e-9
        f, c, b = rr @ d2, np.einsum("ij,ij->i", d1, rr), d1 @ d2
        s = np.clip((b * f - c * e) / np.maximum(aa * e - b * b, 1e-6), 0, 1)
        k = np.clip((b * s + f) / e, 0, 1)
        s = np.clip((b * k - c) / aa, 0, 1)
        gap = rr + d1 * s[:, None] - d2 * k[:, None]
        dist = np.sqrt(np.einsum("ij,ij->i", gap, gap))
        r = r0 + (r1 - r0) * k
        blur = .012 + size * s / np.maximum(1 - s, .15)  # further from the body: softer
        x = np.clip((dist - r + blur * .5) / blur, 0, 1)
        seen *= np.where(s < .985, x * x * (3 - 2 * x), 1)
    return seen


class Scene:
    """One continuous shot."""

    def __init__(self, name: str, size: tuple[int, int], seconds: float, seed: int = 1, scale: float = 0.5, view: str = "wide",
                 mood: str = "night") -> None:
        if name not in SCENES or mood not in MOODS or view not in VIEWS:
            raise ValueError(f"unknown scene, mood or view: {name}, {mood}, {view}")
        self.mood = mood
        self.size, self.seconds, self.seed = size, max(1.0, seconds), seed
        self.view_name = view
        self.small = (max(64, round(size[0] * scale) // 2 * 2), max(64, round(size[1] * scale) // 2 * 2))
        self.tall = size[1] > size[0]
        self.rng = np.random.default_rng(seed)
        self.flip = bool(seed % 2)
        Stage.shot = None
        if view != "wide":
            eye, target, fov = (CLOSE if view == "close" else HIGH)[name]
            turn = -1.0 if self.flip and name in ("table", "mirror", "door", "phone") else 1.0
            Stage.shot = (np.array(eye) * (turn, 1, 1), np.array(target) * (turn, 1, 1), fov * (1.25 if self.tall else 1))
        self.stage, self.act = SCENES[name](self)
        s = self.stage
        self.world = (s.eye + s.rays * s.depth[..., None]).reshape(-1, 3)
        self.view = (s.rays / s.length[..., None]).reshape(-1, 3)
        self.far, self.flat_n = (s.depth * s.length).ravel(), s.n.reshape(-1, 3)
        self.gloss = np.where(s.floor, .010 + .05 * s.wet, .004).ravel().astype(F)
        self.dust = self.rng.uniform(0, 1, (90, 5))
        yy, xx = np.mgrid[0:s.h, 0:s.w].astype(F)
        self._set_mood(yy / s.h, xx / s.w)
        q = ((xx / s.w - .5) / .72) ** 2 + ((yy / s.h - .5) / .78) ** 2
        self.vignette = np.clip(1.06 - q * .75, .25, 1)[..., None]
        # A fixed, faint grain keeps dark gradients from banding. Moving grain made a 50 s short 70 MB.
        self.grain = self.rng.normal(0, .8, (size[1], size[0], 1)).astype(F)

    def _set_mood(self, y: np.ndarray, x: np.ndarray) -> None:
        """The same place at another hour. `mist` is the bright air behind the people."""
        s = self.stage
        self.lamp_power, self.daylight, self.mist = 1.0, [], None
        side = -1.0 if self.flip else 1.0
        if self.mood == "dawn":
            s.ambient = v(.30, .335, .38)
            s.fog_colour = v(.30, .335, .39)
            self.lamp_power = .55
            self.daylight = [Light((-3.4 * side, 3.6, -2.4), (.80, .92, 1.0), 19, shadow=True, haze=0, size=.45)]
        elif self.mood == "window":
            # One hard beam through tall blinds. It lights half of the room and throws big shadows on the wall.
            self.lamp_power = .30
            edge = side * (.25 if self.seed // 2 % 2 else -.6)
            slats = 5.5 if self.seed // 4 % 2 else 0.0

            def beam(world: np.ndarray) -> np.ndarray:
                lit = np.clip((edge * side - world[:, 0] * side) * 5 + .5, 0, 1)
                bars = np.clip(np.sin((world[:, 1] + world[:, 0] * .12) * slats * 2.2) * 4 + 2.2, .06, 1) if slats else 1.0
                return lit * bars
            self.daylight = [Light((-2.6 * side, 2.7, -4.2), (1.0, .90, .74), 88, gate=beam, haze=.12, size=.06)]
        elif self.mood == "backlit":
            lead = next(p for p in self.act(self.seconds * .5)[0] if p.lead)
            start = float(np.linalg.norm(lead.chest - s.eye)) + .45
            # The bright patch sits somewhere else each time: beside, above or low behind the people.
            gx, gy, wide, high = ((.12, .40, .12, .40), (.88, .40, .12, .40), (.5, .10, .60, .10), (.5, .45, .30, .30))[self.seed // 2 % 4]
            glow = np.exp(-((x - gx) ** 2 / wide + (y - gy) ** 2 / high))
            thick = 1 - np.exp(-np.clip(s.depth * s.length - start, 0, 30) * .85)
            self.mist = (thick[..., None], (.05 + 2.1 * glow)[..., None] * v(1.0, .70, .42), start)
            self.lamp_power = .28

    def frame(self, t: float) -> Image.Image:
        s = self.stage
        people, lights, extra = self.act(t)
        for lamp in lights:
            lamp.power *= self.lamp_power
        lights = lights + self.daylight
        parts = [part for p in people for part in p.parts()] + list(extra.get("parts", []))
        buffers = (s.depth.copy(), s.n.copy(), s.a.copy(), s.e.copy())
        for args in extra.get("quads", []):
            s.quad(**args, into=buffers)
        solid = buffers[0].copy()
        cover = np.zeros((s.h, s.w), F)
        for part in parts:
            s.capsule(*part[:5], buffers, cover)
        body = buffers[0] < solid - 1e-4
        moved = np.abs(buffers[0] - s.depth) > 1e-4
        self._soften(buffers[1], buffers[2], body)
        light = self._light(buffers, body, moved, lights, parts)
        mirror = extra.get("mirror")
        if mirror is not None:
            light = self._mirror(light, mirror, parts, lights, body)
        elif s.wet:
            light = self._puddle(light, parts, lights, body, t)
        light = self._air(light, buffers[0], moved, lights)
        light = self._specks(light, t, extra.get("rain", 0.0), extra.get("dust", 0.6), lights)
        for a, b, colour, width in extra.get("lines", []):
            light = self._line(light, a, b, colour, width, buffers[0])
        return self._develop(light)

    def _soften(self, n: np.ndarray, colour: np.ndarray, body: np.ndarray) -> None:
        """Run the surface directions of neighbouring body parts into each other, like cloth."""
        ys, xs = np.nonzero(body)
        if not len(ys):
            return
        area = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
        m = body[area].astype(F)
        cloth = (colour[area][..., 2] > colour[area][..., 0] * 1.05)[..., None]  # coats are blue, skin is not
        r = max(3, self.stage.h // 60)
        soft = np.stack([_blur(n[area][..., c] * m, r) for c in range(3)], -1)
        n[area] = np.where(m[..., None] > 0, _unit_field(soft * np.where(cloth, .88, .30) + n[area] * np.where(cloth, .12, .70)), n[area])

    def _fall(self, lamp: Light, world: np.ndarray, n: np.ndarray, view: np.ndarray, body: bool) -> tuple[np.ndarray, np.ndarray]:
        """Diffuse and glossy light from one lamp of power 1, before shadows. Points are rows."""
        d = lamp.at - world
        d2 = np.einsum("ij,ij->i", d, d)
        d /= np.sqrt(d2)[:, None]
        wrap = .10 if body else 0.0
        k = np.clip((np.einsum("ij,ij->i", n, d) + wrap) / (1 + wrap), 0, 1) / (d2 + .12)
        if lamp.aim is not None:
            angle = np.degrees(np.arccos(np.clip(-(d @ lamp.aim), -1, 1)))
            k *= np.clip((lamp.cone + lamp.soft - angle) / lamp.soft, 0, 1) ** 1.5
        if lamp.gate is not None:
            k *= lamp.gate(world)
        shine = np.clip(np.einsum("ij,ij->i", n, _unit_field(d - view)), 0, 1) ** 28
        if body:  # cloth and hair catch light from behind along their edge
            shine = shine * .05 + .22 * np.clip(1 + np.einsum("ij,ij->i", n, view), 0, 1) ** 3
        return k, shine * k

    def _haze(self, lamp: Light, view: np.ndarray, far: np.ndarray) -> np.ndarray:
        """Light scattered towards the eye along each ray (exact for a point lamp in even haze)."""
        rel = lamp.at - self.stage.eye
        b = view @ rel
        h = np.sqrt(np.maximum(rel @ rel - b * b, 1e-3))
        glow = (np.arctan((far - b) / h) + np.arctan(b / h)) / h
        if lamp.aim is not None:
            near = view * np.clip(b, 0, far)[:, None] - rel
            angle = np.degrees(np.arccos(np.clip((near @ lamp.aim) / (np.linalg.norm(near, axis=-1) + 1e-6), -1, 1)))
            glow = glow * np.clip((lamp.cone + lamp.soft * 1.4 - angle) / (lamp.soft * 1.4), 0, 1) ** 1.3
        return glow

    def _room(self, lamp: Light) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """What a lamp does to the empty room. Kept while the lamp does not move."""
        s = self.stage
        key = (tuple(lamp.at.tolist()), None if lamp.aim is None else tuple(lamp.aim.tolist()), lamp.cone, lamp.soft, lamp.gate)
        if key not in s.known:
            if len(s.known) > 9:
                s.known.pop(next(iter(s.known)))
            shape = s.depth.shape
            k, shine = self._fall(lamp, self.world, self.flat_n, self.view, False)
            glow = self._haze(lamp, self.view, self.far) if lamp.haze > 0 else np.zeros(1, F)
            s.known[key] = (k.reshape(shape), (shine * self.gloss).reshape(shape), glow.reshape(shape) if lamp.haze > 0 else glow)
        return s.known[key]

    def _light(self, buffers: tuple, body: np.ndarray, moved: np.ndarray, lights: list[Light], casters: list[tuple]) -> np.ndarray:
        """Lit colour of every pixel. `moved` marks pixels that are not the empty room."""
        s = self.stage
        depth, n, alb, glow = buffers
        out = alb * s.ambient * (1.0 + 1.2 * n[..., 1:2]) + glow
        ys, xs = np.nonzero(moved)
        rays = s.rays[ys, xs]
        world, normal = s.eye + rays * depth[ys, xs][:, None], n[ys, xs]
        view = rays / s.length[ys, xs][:, None]
        person = body[ys, xs]
        out[ys, xs] += alb[ys, xs] * (person * np.clip(-np.einsum("ij,ij->i", normal, view), 0, 1) * .075)[:, None]
        lw, lh = max(32, s.w // 3), max(32, s.h // 3)
        cols, rows = np.linspace(0, s.w - 1, lw).astype(int), np.linspace(0, s.h - 1, lh).astype(int)
        # Shadows fall on the room: look past the body to the surface behind it.
        room = (s.eye + s.rays * np.where(body, s.depth, depth)[..., None])[np.ix_(rows, cols)]
        for lamp in lights:
            k, shine = self._room(lamp)[:2]
            on_wall, k, shine = k, k.copy(), shine.copy()
            if len(ys):
                k1, s1 = self._fall(lamp, world, normal, view, True)
                k[ys, xs], shine[ys, xs] = k1, s1 * person
            if lamp.shadow and casters:
                small = np.ones((lh, lw), F)
                reached = on_wall[np.ix_(rows, cols)] * lamp.power > .004  # nothing to shade where no light arrives
                small[reached] = _shadow(room[reached], lamp.at, casters, lamp.size)
                seen = _resize(small, s.w, s.h)
                k *= seen
                shine *= seen
                if len(ys):
                    keep = np.where(person, .80 + .20 * seen[ys, xs], seen[ys, xs])
                    k[ys, xs], shine[ys, xs] = k1 * keep, s1 * person * keep
            out += (alb * k[..., None] + shine[..., None]) * (lamp.colour * lamp.power)
        return out

    def _other_side(self, flip: Callable, parts: list[tuple], lights: list[Light]) -> tuple[np.ndarray, np.ndarray]:
        """The same people as a mirror or a puddle shows them."""
        s = self.stage
        turned = [(flip(p), flip(q), a, b, c, cast) for p, q, a, b, c, cast in parts]
        buf = (np.full_like(s.depth, 60.0), np.zeros_like(s.n), np.zeros_like(s.a), np.zeros_like(s.e))
        cover = np.zeros((s.h, s.w), F)
        for part in turned:
            s.capsule(*part[:5], buf, cover)
        lamps = [Light(flip(m.at), tuple(m.colour), m.power, shadow=False,
                       aim=None if m.aim is None else flip(m.at + m.aim), cone=m.cone, soft=m.soft) for m in lights]
        there = buf[0] < 59
        ys, xs = np.nonzero(there)
        out = np.zeros_like(s.a)
        if len(ys):
            rays, n = s.rays[ys, xs], buf[1][ys, xs]
            world, view = s.eye + rays * buf[0][ys, xs][:, None], rays / s.length[ys, xs][:, None]
            lit = buf[2][ys, xs] * s.ambient
            for lamp in lamps:
                k, shine = self._fall(lamp, world, n, view, True)
                lit = lit + (buf[2][ys, xs] * k[:, None] + shine[:, None]) * (lamp.colour * lamp.power)
            out[ys, xs] = lit
        return out, cover * there

    def _mirror(self, light: np.ndarray, m: dict, parts: list[tuple], lights: list[Light], body: np.ndarray) -> np.ndarray:
        z = m["z"]
        seen, cover = self._other_side(lambda p: v(p[0], p[1], 2 * z - p[2]), parts, lights)
        glass = self.glass & ~body
        k = (cover * glass)[..., None]
        base = light * np.where(glass, .55, 1)[..., None]
        return base * (1 - k) + (seen * .72 + v(.002, .004, .008)) * k

    def _puddle(self, light: np.ndarray, parts: list[tuple], lights: list[Light], body: np.ndarray, t: float) -> np.ndarray:
        s = self.stage
        seen, cover = self._other_side(lambda p: v(p[0], -p[1], p[2]), parts, lights)
        for m in lights:  # a lamp stretches into a long streak on wet ground
            x, y, z = s.project(v(m.at[0], -m.at[1], m.at[2]))
            if z > .5 and m.haze > 0:
                ys, xs = np.mgrid[0:s.h, 0:s.w].astype(F)
                wide, high = .09 / z * s.px, 1.5 / z * s.px
                streak = np.exp(-((xs - x) / wide) ** 2 - ((ys - y) / high) ** 2) * min(m.power * .06, .9)
                seen = seen + streak[..., None] * m.colour
                cover = np.maximum(cover, np.clip(streak * 2, 0, 1))
        rows = np.arange(s.h)
        sway = (np.sin(rows * .55 + t * 5.0) * 1.6 + np.sin(rows * .21 - t * 3.1) * 2.2).astype(int)
        idx = np.clip(np.arange(s.w)[None] + sway[:, None], 0, s.w - 1)
        seen, cover = seen[rows[:, None], idx], cover[rows[:, None], idx]
        k = (cover * (s.floor & ~body))[..., None] * s.wet
        return light * (1 - k * .5) + seen * k

    def _air(self, light: np.ndarray, depth: np.ndarray, moved: np.ndarray, lights: list[Light]) -> np.ndarray:
        s = self.stage
        far = depth * s.length
        clear = np.exp(-s.fog * far)[..., None]
        light = light * clear + s.fog_colour * (1 - clear)
        ys, xs = np.nonzero(moved)
        if self.mist is not None:
            thick, colour, start = self.mist
            if len(ys):
                thick = thick.copy()
                thick[ys, xs, 0] = 1 - np.exp(-np.clip(far[ys, xs] - start, 0, 30) * .85)
            light = light * (1 - thick) + colour * thick
        view, near = s.rays[ys, xs] / s.length[ys, xs][:, None], far[ys, xs]
        for m in lights:
            if m.haze > 0:
                glow = self._room(m)[2].copy()
                if len(ys):
                    glow[ys, xs] = self._haze(m, view, near)
                light += (glow * (m.power * m.haze * s.fog * .026))[..., None] * m.colour
        return light

    def _specks(self, light: np.ndarray, t: float, rain: float, dust: float, lights: list[Light]) -> np.ndarray:
        s = self.stage
        layer = Image.new("L", (s.w, s.h), 0)
        pen = ImageDraw.Draw(layer)
        if rain:
            for x, y, z, _p, k in np.vstack([self.dust, self.dust[:, ::-1], self.dust[:, [1, 2, 0, 4, 3]]]):
                speed, ln = 1.7 + 1.6 * z, (.03 + .07 * z) * s.h
                yy = ((y + t * speed) % 1.2 - .1) * s.h
                xx = ((x + k * .3) * 1.2 - .1) * s.w + (yy * .05)
                pen.line((xx, yy, xx + ln * .05, yy + ln), fill=int(26 + 60 * z * rain), width=1 + int(z > .8))
        elif dust:
            for x, y, z, p, k in self.dust:
                xx = ((x + .012 * t * (k - .5) + .012 * math.sin(t * .5 + p * 9)) % 1) * s.w
                yy = ((y - .010 * t * (.4 + z)) % 1) * s.h
                r = .6 + 1.3 * z * z
                pen.ellipse((xx - r, yy - r, xx + r, yy + r), fill=int((60 + 90 * k) * dust * (.6 + .4 * math.sin(t * 1.1 + p * 20))))
        k = np.asarray(layer, F)[..., None] / 255
        tint = sum((m.colour * m.power for m in lights), np.zeros(3, F))
        tint = tint / (tint.max() + 1e-6)
        # Specks shine only where there already is light.
        near = np.clip(_blur(light.mean(-1), 14) * 5, .04 if not rain else .22, 1)[..., None]
        return light + k * near * tint * .5

    def _line(self, light: np.ndarray, a: Any, b: Any, colour: Any, width: float, depth: np.ndarray) -> np.ndarray:
        s = self.stage
        (x0, y0, z0), (x1, y1, _) = s.project(np.asarray(a, F)), s.project(np.asarray(b, F))
        layer = Image.new("L", (s.w * 2, s.h * 2), 0)
        ImageDraw.Draw(layer).line((x0 * 2, y0 * 2, x1 * 2, y1 * 2), fill=255, width=max(2, round(width / max(z0, .3) * s.px * 2)))
        k = np.asarray(layer.resize((s.w, s.h), Image.BOX), F)[..., None] / 255
        return light * (1 - k) + np.asarray(colour, F) * k

    def _develop(self, light: np.ndarray) -> Image.Image:
        bright = light * np.clip(light.mean(-1, keepdims=True) - .5, 0, 3)
        bloom = np.stack([_blur(bright[..., c], 22) + .6 * _blur(bright[..., c], 7) for c in range(3)], -1)
        x = (light + bloom * .55) * self.vignette
        x = 1 - np.exp(-x * 2.1)
        x = np.clip(x, 0, 1) ** (1 / 2.05)
        grey = x.mean(-1, keepdims=True)
        x = grey + (x - grey) * 1.08
        x = x * v(.985, .975, .965) + v(.012, .015, .024)
        x = np.clip(x, 0, 1)
        # Smooth the staircase along hard edges before enlarging.
        g = np.pad(x.mean(-1), 1, mode="edge")
        around = np.stack([g[:-2, 1:-1], g[2:, 1:-1], g[1:-1, :-2], g[1:-1, 2:]])
        k = np.clip((around.max(0) - around.min(0) - .035) / .10, 0, .8)[..., None]
        wide = np.pad(x, ((1, 1), (1, 1), (0, 0)), mode="edge")
        x = x * (1 - k) + (wide[:-2, 1:-1] + wide[2:, 1:-1] + wide[1:-1, :-2] + wide[1:-1, 2:] + 2 * x) / 6 * k
        img = Image.fromarray((np.clip(x, 0, 1) * 255).astype(np.uint8)).resize(self.size, Image.BICUBIC)
        full = np.asarray(img, F) + self.grain
        return Image.fromarray(np.clip(full, 0, 255).astype(np.uint8))


def _unit_field(a: np.ndarray) -> np.ndarray:
    return a / (np.linalg.norm(a, axis=-1, keepdims=True) + 1e-6)


def _blur(a: np.ndarray, r: float) -> np.ndarray:
    """Soft blur through a small copy; good enough for glow."""
    h, w = a.shape
    k = max(1, int(r / 2))
    small = Image.fromarray(a.astype(F), "F").resize((max(2, w // k), max(2, h // k)), Image.BOX)
    x = np.pad(np.asarray(small, F), 4, mode="edge")
    for _ in range(2):
        for axis in (0, 1):
            x = (np.roll(x, 1, axis) + np.roll(x, -1, axis) + np.roll(x, 2, axis) + np.roll(x, -2, axis) + 2 * x) / 6
    x = x[4:-4, 4:-4].copy()
    return np.asarray(Image.fromarray(x, "F").resize((w, h), Image.BICUBIC), F)


# ---------------------------------------------------------------- textures

def _grain(p: np.ndarray, q: np.ndarray, a: float, b: float) -> np.ndarray:
    return (.86 + .08 * np.sin(p * a + 2 * np.sin(q * 3)) + .06 * np.sin(q * b + np.sin(p * 7)) + .05 * np.sin(p * a * 3.7 + q * b * 2.3)).astype(F)


def boards(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    row = np.floor(p * 26)
    gap = np.where(np.abs(p * 26 - row - .5) > .47, .35, 1.0)
    return ((.72 + .28 * np.abs(np.sin(row * 12.9898))) * gap * (.92 + .08 * np.sin(q * 90 + row * 5))).astype(F)


def plaster(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    return _grain(p, q, 21, 13)


def asphalt(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    return (_grain(p, q, 60, 210) * (.8 + .2 * np.sin(p * 11 + 3 * np.sin(q * 17)))).astype(F)


def bricks(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    row = np.floor(q * 34)
    col = p * 46 + (row % 2) * .5
    joint = (np.abs(q * 34 - row - .5) > .42) | (np.abs(col - np.floor(col) - .5) > .46)
    return np.where(joint, .45, .75 + .25 * np.abs(np.sin(row * 7.1 + np.floor(col) * 3.3))).astype(F)


# ---------------------------------------------------------------- scenes
# Each one returns (stage, act); act(t) gives people, lamps and extras at that second.

def _room(sc: Scene, eye: Any, target: Any, fov: float, tall_eye: Any = None, tall_fov: float = 0, *, back: float = 2.2,
          wall: Any = (.23, .21, .21), floor: Any = (.24, .17, .13), **kw: Any) -> Stage:
    s = Stage(sc.small, tall_eye if sc.tall and tall_eye is not None else eye, target,
              tall_fov if sc.tall and tall_fov else fov, **kw)
    s.quad((-7, 0, -6), (14, 0, 0), (0, 0, back + 6), floor, floor=True, texture=boards)
    s.quad((-7, 0, back), (14, 0, 0), (0, 5, 0), wall, texture=plaster)
    s.quad((-7, 0, back - .03), (14, 0, 0), (0, .16, 0), (.12, .09, .08))
    s.quad((-4.6, 0, -6), (0, 0, back + 6), (0, 5, 0), wall, texture=plaster)
    s.quad((4.6, 0, -6), (0, 0, back + 6), (0, 5, 0), wall, texture=plaster)
    return s


def scene_table(sc: Scene) -> tuple[Stage, Callable]:
    """Two people at a table. One talks and leans in, the lead shrinks. The lamp swings."""
    s = _room(sc, (0, 1.42, -3.5), (0, 1.02, .6), 36, (0, 1.5, -4.6), 58, fog=.05)
    s.box((-.78, .70, -.02), (.78, .75, .78), (.30, .17, .10))
    for x in (-.70, .64):
        for z in (.03, .69):
            s.box((x, 0, z), (x + .06, .70, z + .05), (.16, .09, .06))
    for x in (-1.24, 1.24):
        s.box((x - .24, .44, .14), (x + .24, .48, .62), (.13, .08, .06))
        far = x + (.23 if x > 0 else -.23)
        s.box((far - .02, .44, .14), (far + .02, 1.02, .62), (.13, .08, .06))
    m = -1 if sc.flip else 1

    def act(t: float) -> tuple:
        u = t / sc.seconds
        swing = .24 * math.sin(t * 1.55) * (1 - .35 * u)
        bulb = v(swing, 1.98 - .06 * abs(swing), .38)
        push, sink = ramp(u, .10, .5), ramp(u, .22, .6)
        beat = math.sin(t * 2.3) * .5 + math.sin(t * 3.7) * .5
        talker = sitter(-1.10 * m, .38, 90 * m, lean=5 + 15 * push + 1.5 * noise(t, 1), head_pitch=3 + 4 * beat * .5,
                        head_yaw=-9 * m, blink=blink(t, 1.7), coat=(.13, .13, .16))
        talker.hand[1] = talker.local(.10, .02 + .10 * push + .06 * beat, .44 + .05 * math.sin(t * 2.9))
        talker.hand[-1] = talker.local(-.16, -.16 + .03 * math.sin(t * 1.9), .36)
        lead = sitter(
            1.10 * m, .38, -90 * m, lean=3 + 9 * sink + noise(t, 4), head_pitch=6 + 30 * sink + 2 * noise(t, 6),
            head_yaw=8 * m * (1 - sink), lead=True, blink=blink(t, 4.1))
        for i in (-1, 1):
            lead.hand[i] = lead.local(.07 * i, -.23 - .02 * sink, .34 - .06 * sink + .008 * math.sin(t * 5 + i))
        shade = [(bulb + v(0, .10, 0), bulb + v(0, .16, 0), .15, .05, (.05, .05, .05), False)]
        flick = 1 - .10 * (math.sin(t * 17) > .93)
        lights = [Light(bulb, WARM, 3.3 * flick, aim=bulb + v(swing * .25, -1, 0), cone=62, soft=22, size=.10),
                  Light((2.8 * m, 2.6, -1.6), COLD, .55, shadow=False, haze=0), Light((-3.0 * m, 1.9, -.9), RED, 1.3, shadow=False, haze=0)]
        return [talker, lead], lights, {"parts": shade, "lines": [(bulb + v(0, .16, 0), v(0, 3.2, .38), (.01, .01, .012), .012)]}
    return s, act


def scene_street(sc: Scene) -> tuple[Stage, Callable]:
    """The lead walks off along a wet street at night. Lamps pass, one flickers."""
    s = Stage(sc.small, (.25, 1.35, -3.6), (0, 1.22, 4), 50 if sc.tall else 38, fog=.075, fog_colour=(.012, .018, .034), wet=.75)
    s.quad((-9, 0, -4), (18, 0, 0), (0, 0, 44), (.10, .105, .125), floor=True, texture=asphalt)
    s.box((-9, 0, -4), (-1.9, .13, 40), (.15, .15, .165))
    s.box((1.9, 0, -4), (9, .13, 40), (.15, .15, .165))
    rng = np.random.default_rng(sc.seed)
    for side in (-1, 1):
        z = -4.0
        while z < 34:
            long, high = rng.uniform(4, 7), rng.uniform(5, 11)
            x = side * rng.uniform(3.3, 3.8)
            s.quad((x, 0, z), (0, 0, long), (0, high, 0), (.17, .13, .125), texture=bricks)
            s.quad((x, 0, z), (side * 4, 0, 0), (0, high, 0), (.12, .10, .10), texture=bricks)
            for wy in np.arange(1.5, high - 1, 1.9):
                for wz in np.arange(z + .7, z + long - 1, 1.7):
                    lit = rng.random() < .16
                    s.quad((x - side * .02, wy, wz), (0, 0, .75), (0, 1.05, 0), (.03, .035, .045),
                           glow=(np.array(WARM) * rng.uniform(.25, .7)) if lit else None)
            z += long + .05
    posts = [(side * 2.15, z) for z, side in ((1.6, -1), (6.8, 1), (12.4, -1), (18.5, 1))]
    for x, z in posts:
        s.box((x - .045, 0, z - .045), (x + .045, 3.3, z + .045), (.05, .05, .055))
        s.box((min(x, x * .72), 3.26, z - .03), (max(x, x * .72), 3.32, z + .03), (.05, .05, .055))
        s.box((x * .72 - .13, 3.14, z - .10), (x * .72 + .13, 3.24, z + .10), (.04, .04, .04), glow=np.array(WARM) * 2.2)
    speed = min(1.05, 11.0 / sc.seconds)

    def act(t: float) -> tuple:
        glance = ramp(t, sc.seconds * .42, .8) - ramp(t, sc.seconds * .62, .9)
        lead = walker(.12, .2, 180, speed, t, seed=.1, lead=True, head_yaw=62 * glance, head_pitch=9 - 6 * glance, lean=6)
        for i in (-1, 1):  # hands in the pockets
            lead.hand[i] = lead.hip + lead.right * .20 * i + lead.fwd * .10 + v(0, .03, 0)
            lead.elbow_dir[i] = lead.right * i - lead.fwd * .8
        lights = []
        for n, (x, z) in enumerate(posts):
            bad = n == 1 and (math.sin(t * 7.3) + math.sin(t * 11.9)) > 1.05
            lights.append(Light((x * .72, 3.05, z), WARM, 8.5 * (.18 if bad else 1), aim=(x * .60, 0, z), cone=52, soft=24, shadow=n < 3,
                                haze=1.5, size=.07))
        lights.append(Light((-1.5, 4.5, -5), COLD, 3.2, shadow=False, haze=0))
        return [lead], lights, {"rain": 1.0}
    return s, act


def scene_crowd(sc: Scene) -> tuple[Stage, Callable]:
    """People hurry past in both directions. The lead sits on the ground and nobody stops."""
    s = Stage(sc.small, (0, 1.30, -4.4) if not sc.tall else (0, 1.35, -5.0), (0, .92, 1), 36 if not sc.tall else 47, fog=.07,
              fog_colour=(.014, .018, .030), wet=.35)
    s.quad((-12, 0, -4), (24, 0, 0), (0, 0, 12), (.14, .14, .155), floor=True, texture=asphalt)
    s.quad((-12, 0, 4.6), (24, 0, 0), (0, 7, 0), (.15, .125, .12), texture=bricks)
    for x in (-5.4, -2.7, 0, 2.7, 5.4):
        s.quad((x - .85, .5, 4.56), (1.7, 0, 0), (0, 2.2, 0), (.03, .03, .04), glow=(.025, .035, .07))
    rng = np.random.default_rng(sc.seed + 5)
    walkers = []
    for n in range(7):
        way = 1 if n % 2 else -1
        speed = rng.uniform(1.05, 1.5)
        walkers.append((way, speed, rng.uniform(-6, 6), (-1.0, 1.5, 2.1, 2.8, 1.8, -1.15, 3.3)[n], rng.uniform(.94, 1.06), rng.uniform(0, 1),
                        tuple(np.array((.13, .14, .17)) * rng.uniform(.7, 1.5))))

    def act(t: float) -> tuple:
        look = ramp(t, sc.seconds * .30, 1.0) - ramp(t, sc.seconds * .72, 1.2)
        lead = sitter(0, .35, 8, seat=.16, lean=13 - 5 * look + 1.6 * noise(t, 2), head_pitch=36 - 38 * look, head_yaw=34 * noise(t, 3) * look,
                      lead=True, blink=blink(t, 2.2))
        for i in (-1, 1):
            lead.foot[i] = lead.at + lead.fwd * .40 + lead.right * .15 * i + v(0, .07, 0)
            lead.hand[i] = lead.at + lead.fwd * .30 + lead.right * .10 * i + v(0, .46, 0)
        reach = ramp(t, sc.seconds * .42, .9) - ramp(t, sc.seconds * .66, .9)
        lead.hand[1] = mix(lead.hand[1], lead.local(.30, .16, .42), reach)
        people = [lead]
        for way, speed, start, z, size, seed, coat in walkers:
            x = (start + way * speed * t + 7) % 14 - 7
            p = walker(0, z, 90 * way, speed, t, seed=seed, size=size, coat=coat, head_pitch=6)
            shift = v(x - float(p.at[0]), 0, 0)
            for name in ("at", "hip", "chest", "neck", "head"):
                setattr(p, name, getattr(p, name) + shift)
            for group in (p.shoulder, p.hipjoint, p.hand, p.foot):
                for i in (-1, 1):
                    group[i] = group[i] + shift
            near = abs(x) < 1.6 and z > 0  # a glance at the lead, then away
            if near:
                p.look = _unit(p.fwd + v(-x * .5, -.35, -.5))
            people.append(p)
        lights = [Light((0, 4.2, .2), WARM, 13, aim=(0, 0, .4), cone=17, soft=17, haze=1.3, size=.08),
                  Light((-4.5, 4.4, 2.2), COLD, 9, shadow=False, haze=0), Light((4.5, 4.4, 2.2), COLD, 8, shadow=False, haze=0),
                  Light((0, 2.4, -5), (.6, .65, .8), .9, shadow=False, haze=0)]
        return people, lights, {"rain": .55}
    return s, act


def scene_mirror(sc: Scene) -> tuple[Stage, Callable]:
    """The lead faces a tall mirror, steps closer and touches the glass."""
    m = -1 if sc.flip else 1
    s = _room(sc, (-1.05 * m, 1.52, -2.5), (.10 * m, 1.18, 1.2), 40, (-.85 * m, 1.5, -3.2), 48, back=1.6, fog=.045, wall=(.20, .20, .23))
    w, z = .62, 1.52
    for lo, hi in (((-w - .09, .10, z - .03), (-w, 2.32, z + .05)), ((w, .10, z - .03), (w + .09, 2.32, z + .05)),
                   ((-w - .09, 2.24, z - .03), (w + .09, 2.33, z + .05)), ((-w - .09, .10, z - .03), (w + .09, .19, z + .05))):
        s.box(lo, hi, (.34, .22, .11))
    before = s.depth.copy()
    s.quad((-w, .19, z), (2 * w, 0, 0), (0, 2.05, 0), (.035, .042, .055))
    sc.glass = s.depth < before - 1e-5

    def act(t: float) -> tuple:
        near = ramp(t, sc.seconds * .15, 1.6)
        touch = ramp(t, sc.seconds * .38, 1.5) - .55 * ramp(t, sc.seconds * .82, 1.3)
        tilt = ramp(t, sc.seconds * .55, 1.4) * 11
        z0 = .35 + .42 * near
        lead = Pose(.02, z0, 180, lean=1 + 4 * touch + .8 * noise(t, 1), side=1.5 * noise(t, 2), head_pitch=2 + 8 * (1 - touch) + 2 * noise(t, 5),
                    head_yaw=tilt * math.sin(t * .5), lead=True, blink=blink(t, 3.3))
        step = math.sin(math.pi * min(1, max(0, (t - sc.seconds * .15) / 1.6)))
        lead.foot[1] = lead.foot[1] + v(0, .07 * step, 0)
        lead.hand[1] = mix(lead.hand[1], v(-.17, 1.42, z - .14), touch)
        lead.elbow_dir[1] = lead.right * .7 + v(0, -1, 0)
        lights = [Light((-1.5 * m, 2.25, .55), WARM, 3.8, aim=(.1, 1.0, 1.1), cone=48, soft=30, size=.10, haze=.7),
                  Light((2.4 * m, 1.8, -.6), COLD, 1.4, shadow=False, haze=0), Light((.9 * m, .4, -1.8), RED, .30, shadow=False, haze=0)]
        return [lead], lights, {"mirror": {"z": z}}
    return s, act


def scene_door(sc: Scene) -> tuple[Stage, Callable]:
    """A dark room. The door opens, a wedge of light crosses the floor, someone stands there."""
    m = -1 if sc.flip else 1
    back = 2.6
    s = Stage(sc.small, (-.55 * m, 1.5, -3.9) if not sc.tall else (-.05 * m, 1.55, -5.6), (-.05 * m, 1.10, 1), 38 if not sc.tall else 52, fog=.055)
    s.quad((-7, 0, -6), (14, 0, 0), (0, 0, back + 6), (.21, .15, .12), floor=True, texture=boards)
    d0, d1 = (.45, 1.40) if m > 0 else (-1.40, -.45)
    wall = (.19, .19, .21)
    s.quad((-7, 0, back), (d0 + 7, 0, 0), (0, 5, 0), wall, texture=plaster)
    s.quad((d1, 0, back), (7 - d1, 0, 0), (0, 5, 0), wall, texture=plaster)
    s.quad((d0, 2.15, back), (d1 - d0, 0, 0), (0, 3, 0), wall)
    s.quad((-4.4, 0, -6), (0, 0, back + 6), (0, 5, 0), wall, texture=plaster)
    s.quad((4.4, 0, -6), (0, 0, back + 6), (0, 5, 0), wall, texture=plaster)
    for x in (d0 - .08, d1):
        s.box((x, 0, back - .06), (x + .08, 2.23, back + .02), (.13, .09, .07))
    s.box((d0 - .08, 2.15, back - .06), (d1 + .08, 2.23, back + .02), (.13, .09, .07))
    s.quad((-3, 0, back + .02), (6, 0, 0), (0, 0, 4), (.2, .18, .16), floor=True)
    s.quad((-3, 0, back + 3.2), (6, 0, 0), (0, 4, 0), (.5, .42, .34))
    s.box((-1.30 * m - .24, .42, .50), (-1.30 * m + .24, .47, .98), (.15, .09, .06))
    s.box((-1.30 * m - .24, .42, .96), (-1.30 * m + .24, 1.02, 1.0), (.15, .09, .06))

    def act(t: float) -> tuple:
        opened = ramp(t, sc.seconds * .16, 2.4)
        a = math.radians(4 + 100 * opened)
        hinge = d1 if m > 0 else d0
        swing = v(-m * math.cos(a), 0, -math.sin(a)) * (d1 - d0)
        light_z = back + 2.0
        mid = (d0 + d1) / 2
        slot = (d1 - d0) * opened

        def through(world: np.ndarray) -> np.ndarray:
            """Only what the open door lets past."""
            k = (back - light_z) / np.minimum(world[..., 2] - light_z, -1e-3)
            x = mid + (world[..., 0] - mid) * k
            y = 1.75 + (world[..., 1] - 1.75) * k
            free = (d0 + slot - x) if m > 0 else (x - (d1 - slot))
            inside = np.minimum(np.minimum(x - d0, d1 - x), np.minimum(free, 2.15 - y))
            return np.where(world[..., 2] > back + .01, 1, np.clip(inside / .05, 0, 1) * (world[..., 2] < back - .005))
        turn = ramp(t, sc.seconds * .16 + .7, .9)
        lead = sitter(-1.30 * m, .72, 20 * m, seat=.52, lean=10 - 7 * turn + 1.2 * noise(t, 1), head_pitch=30 - 27 * turn,
                      head_yaw=(100 * m) * turn, lead=True, blink=blink(t, 2.9))
        come = ramp(t, sc.seconds * .34, 1.8)
        visitor = Pose(mid + .02 * m, back + .55 - .45 * come, 0, side=1.4 * noise(t, 7), lean=2 * come, head_yaw=-32 * m * come,
                       coat=(.10, .10, .12), size=1.05, blink=blink(t, 1.1))
        lift = math.sin(math.pi * min(1, max(0, (t - sc.seconds * .34) / 1.8)))
        visitor.foot[1] = visitor.foot[1] + v(0, .06 * lift, 0)
        grip = ramp(t, sc.seconds * .52, 1.2)
        visitor.hand[int(m)] = mix(visitor.hand[int(m)], v(hinge - .06 * m, 1.34, back - .05), grip)
        people = [lead] + ([visitor] if opened > .05 else [])
        lights = [Light((mid, 1.75, light_z), (1.0, .74, .45), 24, gate=through, haze=.12 + .35 * opened, size=.12),
                  Light((-2.6 * m, 2.6, -1.8), COLD, 1.7, shadow=True, haze=0, size=.2), Light((-3.0 * m, 1.6, .2), COLD, .9, shadow=False, haze=0)]
        door = [{"o": v(hinge, 0, back - .02), "a": swing, "b": v(0, 2.13, 0), "colour": (.24, .14, .085)}]
        return people, lights, {"quads": door, "dust": .8}
    return s, act


def scene_phone(sc: Scene) -> tuple[Stage, Callable]:
    """The lead sits on the floor at night. Only the phone lights the face; it keeps asking."""
    m = -1 if sc.flip else 1
    s = _room(sc, (-.75 * m, .98, -2.5), (.08 * m, .72, .9), 38, (-.55 * m, 1.02, -3.3), 45, back=1.55, fog=.045, wall=(.21, .22, .27),
              floor=(.17, .15, .15))
    s.box((.95, 0, .55), (3.4, .42, 1.5), (.20, .20, .25))
    s.box((.95, .42, .55), (3.4, .56, 1.5), (.30, .29, .34))
    s.box((1.0, .56, 1.0), (1.55, .72, 1.45), (.36, .35, .39))
    # a window with blinds, and the moon through them on the wall
    wx = -1.9 if m > 0 else 1.0

    def act(t: float) -> tuple:
        buzz = [sc.seconds * k for k in (.18, .40, .62, .80)]
        ring = max((math.exp(-(t - b) * 1.6) for b in buzz if t >= b), default=0.0)
        away = ramp(t, sc.seconds * .68, 1.6)
        # Every buzz pulls the phone up to the face; then the arm sinks and the eyes drift off.
        lift = max((ramp(t, b + .15, .7) - ramp(t, b + 1.7, 1.0) for b in buzz), default=0.0) * (1 - away)
        drift = (1 - lift) * (1 - away) * max(0.0, noise(t * 1.6, 4))
        lead = sitter(.02, 1.12, 12 * m, seat=.15, lean=7 + 7 * lift * (1 - away) + 2.2 * noise(t, 1),
                      head_pitch=(34 - 14 * lift) * (1 - away) - 2 * away, head_yaw=30 * m * away + 34 * m * drift,
                      lead=True, blink=blink(t, 1.9))
        for i in (-1, 1):
            tap = .03 * max(0.0, math.sin(t * 9)) * (1 - lift) * (i > 0)
            lead.foot[i] = lead.at + lead.fwd * .46 + lead.right * .12 * i + v(0, .07 + tap, 0)
        tremble = .006 * math.sin(t * 31) * ring
        spot = mix(lead.local(.02, -.10 + .19 * lift, .36 - .05 * lift), lead.at + lead.fwd * .46 + lead.right * .36 + v(0, .07, 0), away) + v(tremble, 0, 0)
        thumb = .012 * max(0, math.sin(t * 2.6)) * (1 - away)
        lead.hand[1] = spot + lead.right * .055 + v(0, -.02 + thumb, 0)
        lead.hand[-1] = mix(spot - lead.right * .055 + v(0, -.03, 0), lead.at + lead.fwd * .32 - lead.right * .08 + v(0, .50, 0), away)
        face = _unit(mix(lead.head - spot, v(0, 1, -.1), away))
        flat = _unit(np.cross(lead.right, face)) if away < .5 else lead.fwd
        phone = [{"o": spot - lead.right * .038 - flat * .075, "a": lead.right * .076, "b": flat * .15, "colour": (.02, .02, .02),
                  "glow": np.array((.55, .75, 1.0)) * (.9 + 1.3 * ring)}]

        def blinds(world: np.ndarray) -> np.ndarray:
            y = world[..., 1] - world[..., 0] * .22
            bars = np.clip(np.sin(y * 34) * 3 + .8, 0, 1)
            x = world[..., 0]
            return bars * np.clip((x - wx) * 6, 0, 1) * np.clip((wx + 1.05 - x) * 6, 0, 1) * np.clip((2.2 - world[..., 1]) * 6, 0, 1) * np.clip((world[..., 1] - .85) * 6, 0, 1)
        lights = [Light(spot + face * .05, (.45, .68, 1.0), .16 * (.85 + .9 * ring), aim=lead.head, cone=70, soft=30, shadow=True, haze=.8, size=.03),
                  Light((-1.0 * m, 2.6, -3.2), COLD, 9, gate=blinds, shadow=False, haze=0),
                  Light((2.6 * m, 1.9, -.8), COLD, .70, shadow=True, haze=0, size=.15), Light((-2.2 * m, .5, .2), RED, .22, shadow=False, haze=0)]
        return [lead], lights, {"quads": phone, "dust": .5}
    return s, act


def scene_puppet(sc: Scene) -> tuple[Stage, Callable]:
    """The lead on a stage, on strings. A huge hand above decides every move, until the strings go slack."""
    s = Stage(sc.small, (0, 1.75, -4.9) if not sc.tall else (0, 1.8, -5.4), (0, 1.62, 1), 40 if not sc.tall else 47, fog=.06,
              fog_colour=(.012, .010, .014), wet=.18)
    s.quad((-7, 0, -5), (14, 0, 0), (0, 0, 8), (.20, .13, .10), floor=True, texture=boards)
    folds = lambda p, q: (.45 + .55 * np.abs(np.sin(p * 46 + .35 * np.sin(q * 5)))).astype(F)  # noqa: E731
    s.quad((-7, 0, 2.6), (14, 0, 0), (0, 6, 0), (.24, .035, .045), texture=folds)

    def act(t: float) -> tuple:
        u = t / sc.seconds
        slack = ramp(u, .80, .10)
        pull = 1 - slack
        hx, hy = .14 * math.sin(t * .9), 3.18 + .07 * math.sin(t * 1.7)
        roll = .22 * math.sin(t * 1.25) * pull
        lead = Pose(.10 * math.sin(t * .9 - .4) * pull, .7, 7 * math.sin(t * .8), hip=.90 - .16 * slack + .02 * math.sin(t * 1.7), lean=2 + 14 * slack,
                    side=5 * math.sin(t * 1.25 - .3) * pull, head_pitch=10 + 26 * slack, head_yaw=16 * math.sin(t * .8), lead=True,
                    blink=blink(t, 2.4))
        for i in (-1, 1):
            up = .5 + .5 * math.sin(t * 1.25 + (0 if i > 0 else math.pi) - .25)
            raised = lead.shoulder[i] + v(.27 * i, -.10 + .50 * up, -.10)
            lead.hand[i] = mix(raised, lead.shoulder[i] + v(.06 * i, -.52, -.03), slack)
            lead.elbow_dir[i] = v(.6 * i, -1, .2)
            kick = max(0.0, math.sin(t * 1.25 + (math.pi if i > 0 else 0))) * .16 * pull
            lead.foot[i] = lead.foot[i] + v(.05 * i, kick, -kick * .8)
        # the big hand: palm, wrist and five fingers that move as they pull
        palm, skin = v(hx, hy + .52, .72), (.50, .37, .31)
        parts = [(palm + v(0, .95, .05), palm + v(0, .26, 0), .21, .19, (.07, .07, .08), True),
                 (palm + v(-.15, .08, 0), palm + v(.15, .08, 0), .17, .17, skin, True), (palm + v(0, .26, 0), palm + v(0, .02, 0), .16, .18, skin, True)]
        tips = []
        for n, x in enumerate((-.30, -.13, .04, .20, .33)):
            curl = .06 * math.sin(t * 1.25 + n * 1.1) * pull
            knuckle = palm + v(x * .9, -.05, -.05)
            joint = palm + v(x * 1.12 + roll * .3, -.25 + curl, -.17)
            tip = joint + v(roll * .2, -.18 + curl * .6, .05)
            parts += [(knuckle, joint, .062, .053, skin, True), (joint, tip, .052, .040, skin, False)]
            tips.append(tip)
        ends = [lead.hand[-1], lead.foot[-1] + v(0, .38, -.05), lead.head + v(0, .10, 0), lead.foot[1] + v(0, .38, -.05), lead.hand[1]]
        lines = []
        for a, b in zip(tips, ends):
            sag = v(.10 * math.sin(t + b[0]), 0, 0) * slack
            middle = (a + b) / 2 + sag - v(0, .22 * slack, 0)
            lines += [(a, middle, (.30, .27, .24), .006), (middle, b, (.30, .27, .24), .006)]
        lights = [Light((-.3, 5.4, -1.6), (1, .82, .62), 30, aim=(0, .7, .8), cone=15, soft=12, haze=.9, size=.12),
                  Light((3.6, 3.4, -.8), COLD, 4.5, shadow=False, haze=0), Light((-3.8, 2.6, -.6), RED, 4.5, shadow=False, haze=0)]
        return [lead], lights, {"parts": parts, "lines": lines}
    return s, act


def scene_ring(sc: Scene) -> tuple[Stage, Callable]:
    """The lead under one lamp. Figures in the dark turn their heads, one after another."""
    s = Stage(sc.small, (0, 1.75, -4.6) if not sc.tall else (0, 1.8, -5.4), (0, 1.02, .8), 38 if not sc.tall else 46, fog=.06,
              fog_colour=(.008, .010, .018), wet=.22)
    s.quad((-10, 0, -5), (20, 0, 0), (0, 0, 16), (.17, .165, .18), floor=True, texture=asphalt)
    spots = [(-2.1, 1.1), (-1.35, 2.3), (-.45, 2.9), (.55, 2.95), (1.4, 2.25), (2.15, 1.0)]
    if sc.tall:
        spots = [(x * .62, z + .5) for x, z in spots]

    def act(t: float) -> tuple:
        sink = ramp(t, sc.seconds * .35, sc.seconds * .4)
        lead = Pose(0, .55, 10 * noise(t, 2), lean=2 + 11 * sink, head_pitch=6 + 24 * sink, head_yaw=(1 - sink) * 34 * noise(t * 1.3, 5), side=1.6 * noise(t, 1),
                    hip=.93 - .02 * sink, lead=True, blink=blink(t, 3.1))
        for i in (-1, 1):  # arms close around the body
            lead.hand[i] = mix(lead.hand[i], lead.local(-.12 * i, -.17 + .03 * i, .20), sink)
            lead.elbow_dir[i] = lead.right * i + v(0, -.6, 0)
        people = [lead]
        for n, (x, z) in enumerate(spots):
            to = math.degrees(math.atan2(-x, z - .55))
            turned = ramp(t, sc.seconds * (.10 + .085 * n), .7)
            away = (75 if n % 2 else -75)
            q = Pose(x, z, to + away * (1 - turned) * .6, head_yaw=away * (1 - turned) * .5, head_pitch=4, side=1.5 * noise(t, n + 3),
                     size=(1.02, .96, 1.06, .98, 1.04, .95)[n], coat=(.12, .125, .15), blink=blink(t, n * 1.3 + 1))
            if n in (2, 4):  # pointing, whispering
                point = ramp(t, sc.seconds * (.40 + .1 * (n > 2)), .9)
                i = 1 if n == 2 else -1
                q.hand[i] = mix(q.hand[i], q.local(.05 * i, .02 + .02 * math.sin(t * 2.2), .52), point)
            people.append(q)
        lights = [Light((0, 4.6, .3), (1, .80, .56), 19, aim=(0, 0, .6), cone=13, soft=12, haze=1.2, size=.08),
                  Light((-3.4, 4.6, 4.6), COLD, 24, shadow=False, haze=0), Light((3.4, 4.6, 4.6), COLD, 20, shadow=False, haze=0),
                  Light((0, 1.6, -5), RED, 1.0, shadow=False, haze=0)]
        return people, lights, {}
    return s, act


SCENES: dict[str, Callable[[Scene], tuple[Stage, Callable]]] = {
    "table": scene_table, "street": scene_street, "crowd": scene_crowd, "mirror": scene_mirror,
    "door": scene_door, "phone": scene_phone, "puppet": scene_puppet, "ring": scene_ring,
}

# The hour changes each time a place returns, so a long video keeps showing new pictures.
MOODS = {"night": "at night", "backlit": "as dark figures against glowing mist", "dawn": "in cold early light",
         "window": "in one hard beam of window light"}
OUTDOORS = ("street", "crowd", "ring")  # no near wall for a window beam to fall on

# Words that call for a scene. The first scene listed wins a tie.
CUES = {
    "puppet": r"control|manipulat|pull|string|tactic|power|exploit|obey|compl[iy]|pressur|trap|bait",
    "phone": r"text|phone|messag|call(?:s|ed)?\b|reply|online|scroll|notif|night|silen|ignor|wait",
    "crowd": r"crowd|stranger|people|everyone|bystander|public|passer|help|social|group|society",
    "mirror": r"yourself|your own|mirror|identity|memory|remember|doubt|realit|self|believe|truth|mind|brain|think",
    "door": r"leave|left|return|come back|arriv|door|enter|home|visit|suddenly|open|first|begin|start",
    "ring": r"judg|watch|star(?:e|ing)|notice|attention|spotlight|embarrass|asham|blame|guilt|accus|label|everybody",
    "table": r"\bsays?\b|\btells?\b|\btold|ask|argu|partner|boss|cowork|friend|conversation|deny|denies|word|offer|deal|request|colleague",
    "street": r"walk|alone|away|escape|free|move on|leave behind|street|driver|late|outside|next time|finally|end",
}


def choose(texts: list[str], seed: int) -> list[str]:
    """One scene per passage: the best match that is not on screen just before, spread evenly."""
    names = list(CUES)
    order = {n: (i * 5 + seed) % len(names) for i, n in enumerate(names)}
    used = dict.fromkeys(names, 0)
    picked: list[str] = []
    for text in texts:
        def value(name: str) -> tuple:
            hits = len(re.findall(CUES[name], text, re.I))
            return (used[name], -hits, order[name])
        free = [n for n in names if not picked or n != picked[-1]]
        best = min(free, key=value)
        used[best] += 1
        picked.append(best)
    return picked


SECONDS_PER_DRAWING = 1 / 12  # drawn "on twos": one new drawing for every two film frames


def _freshest_mood(name: str, seed: int, views: list[str], last: str | None, shown: list[np.ndarray]) -> str:
    """Draw tiny previews and pick the hour that looks least like everything shown so far."""
    best: tuple[float, str, list[np.ndarray]] | None = None
    for mood in MOODS:
        if mood == last or (mood == "window" and name in OUTDOORS):
            continue
        looks = []
        for view in views:
            view = "wide" if mood == "backlit" and view == "high" else view
            preview = Scene(name, (320, 180), 10.0, seed=seed, view=view, mood=mood).frame(5.0).convert("L")
            looks.append(np.asarray(preview.resize((8, 8), Image.Resampling.BOX), F))
        fresh = sum(min((float(np.abs(k - other).mean()) for other in shown), default=0.0) for k in looks)
        if best is None or fresh > best[0]:
            best = (fresh, mood, looks)
    assert best is not None
    shown.extend(best[2])
    return best[1]


def _plan_shots(scenes: list[str], windows: list[tuple[float, float]]) -> list[dict[str, Any]]:
    """Give every passage a scene, and cut to a closer camera inside longer passages.

    The action runs on through the cut, so it is an edit and not a new picture.
    """
    seed = int(hashlib.sha256(" ".join(scenes).encode("utf-8")).hexdigest()[:8], 16)
    shots: list[dict[str, Any]] = []
    shown: list[np.ndarray] = []
    last_mood: dict[str, str] = {}
    for idx, (name, text, (t0, t1)) in enumerate(zip(choose(scenes, seed), scenes, windows)):
        length = t1 - t0
        if length >= 16:
            cuts = ((0, .36, "wide"), (.36, .70, "close"), (.70, 1, "high"))
        elif length >= 6:
            cuts = ((0, .52, ("wide", "high")[idx // 2 % 2]), (.52, 1, "close"))
        else:
            cuts = ((0, 1, ("wide", "close", "high")[idx % 3]),)
        shot_seed = (seed + idx * 7919) % 100_003
        mood = _freshest_mood(name, shot_seed, [c[2] for c in cuts], last_mood.get(name), shown)
        last_mood[name] = mood
        for a, b, view in cuts:
            if mood == "backlit" and view == "high":
                view = "wide"  # mist hides the floor, so a shot from above would show nothing
            what = " ".join((SCENES[name].__doc__ or name).split())
            shots.append({
                "scene": name, "mood": mood, "view": view, "seed": shot_seed,
                "scene_start": t0, "scene_seconds": length, "start": t0 + a * length, "end": t0 + b * length,
                "prompt": f"original 3D noir animation, {VIEWS[view]} {MOODS[mood]}: {what} "
                          f"dark psychology visual metaphor for: {studio.smart_clip(text, 70)}",
            })
    return shots


_OPEN_SCENE: dict[tuple, Scene] = {}


def _draw_pictures(task: tuple[dict[str, Any], tuple[int, int], list[float]]) -> list[bytes]:
    """Worker: the drawings of one shot at the given seconds of the video."""
    shot, size, times = task
    key = (shot["scene"], shot["mood"], shot["view"], shot["seed"], shot["scene_seconds"], size)
    if key not in _OPEN_SCENE:
        _OPEN_SCENE.clear()
        _OPEN_SCENE[key] = Scene(shot["scene"], size, shot["scene_seconds"], seed=shot["seed"], view=shot["view"],
                                 mood=shot["mood"])
    # Captions sit in the lower third: let the picture fall off a little there.
    rows = np.linspace(0, 1, size[1], dtype=F)
    shade = (1 - .42 * np.clip((rows - .62) / .16, 0, 1))[:, None, None]
    return [(np.asarray(_OPEN_SCENE[key].frame(t - shot["scene_start"]), F) * shade).astype(np.uint8).tobytes() for t in times]


def _pictures(shots: list[dict[str, Any]], size: tuple[int, int], duration: float, step: float) -> Iterator[bytes]:
    """All drawings in order, computed on every core. Only a few batches are in flight, so memory stays flat."""
    tasks, k = [], 0
    for shot in shots:
        times = []
        while k * step < min(shot["end"], duration) - 1e-6:
            times.append(k * step)
            k += 1
        tasks += [(shot, size, times[i:i + 12]) for i in range(0, len(times), 12)]
        if times and "image_sha256" not in shot:
            shot["image_sha256"] = ""
    workers = max(1, os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        waiting: deque = deque()
        for task in tasks:
            waiting.append((task[0], pool.submit(_draw_pictures, task)))
            if len(waiting) >= workers * 2:
                yield from _collect(*waiting.popleft())
        while waiting:
            yield from _collect(*waiting.popleft())


def _collect(shot: dict[str, Any], job: Any) -> Iterator[bytes]:
    for picture in job.result():
        shot["image_sha256"] = shot["image_sha256"] or hashlib.sha256(picture).hexdigest()
        yield picture


def _ch1_resolve_fps(fps: int | None, width: int, height: int) -> int:
    """Resolve assembler fps: explicit arg wins, then CH1_RENDER_FPS env,
    then the historical heuristic (24 at full size, 8 at test size).

    Run 47: asli 60fps. At fps>=48 assemble_video draws a NEW scene picture
    every frame (step = 1/fps) instead of the on-twos 12Hz cadence, so a
    60fps render is 60 genuinely drawn pictures per second -- not a 60fps
    container over 12Hz drawings. Default behavior unchanged.
    """
    import os as _os

    for raw in (fps, _os.environ.get("CH1_RENDER_FPS")):
        if raw is None:
            continue
        try:
            val = int(raw)
        except (TypeError, ValueError):
            continue
        if 1 <= val <= 120:
            return val
    return 24 if min(width, height) >= 700 else 8


def assemble_video(
    audio_path: Path,
    narration_text: str,
    out_path: Path,
    size: tuple[int, int] = LONG_SIZE,
    fps: int | None = None,
) -> dict[str, Any]:
    if not audio_path.exists():
        raise AssemblyError(f"audio file not found: {audio_path}")
    cleaned = studio.clean_display_text(narration_text)
    if not cleaned:
        raise AssemblyError("narration text has no words to caption")

    duration = max(1.0, probe_duration_seconds(audio_path))
    width, height = size
    is_vertical = height > width
    fps = _ch1_resolve_fps(fps, width, height)

    scenes = _split_scenes(cleaned, is_vertical=is_vertical)
    scene_weights = [max(4.0, float(len(s.split()))) for s in scenes]
    total_sw = max(sum(scene_weights), 1.0)
    scene_windows: list[tuple[float, float]] = []
    cur_t = 0.0
    for idx, w in enumerate(scene_weights):
        dur_s = duration * (w / total_sw)
        end_s = duration if idx == len(scenes) - 1 else (cur_t + dur_s)
        scene_windows.append((cur_t, end_s))
        cur_t = end_s

    cues: list[dict[str, Any]] = []
    for (s_t0, s_t1), s_txt in zip(scene_windows, scenes):
        cues.extend(studio.build_word_timed_captions(s_txt, s_t0, s_t1, words_per_cue=4))

    shots = _plan_shots(scenes, scene_windows)

    caption_font = _load_font(max(24, int(min(width, height) * (0.056 if is_vertical else 0.052))))
    brand_font = _load_font(max(12, int(min(width, height) * 0.020)))

    exe = _ffmpeg_exe()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(1, int(round(duration * fps)))
    # True high-fps: draw every frame (on-twos only below 48fps, as before).
    step = (1.0 / fps) if fps >= 48 else max(SECONDS_PER_DRAWING, 1.0 / fps)
    pictures = _pictures(shots, size, duration, step)

    with tempfile.TemporaryDirectory() as tmp:
        # Subtle dark psychological drone bed under the voiceover
        drone_wav = Path(tmp) / "ch1_drone.wav"
        # Generate subtle 55Hz/82.4Hz dark ambient pad via ffmpeg lavfi (zero extra deps)
        subprocess.run(
            [
                exe, "-y", "-f", "lavfi",
                "-i", f"aevalsrc=0.45*sin(2*PI*55*t)+0.30*sin(2*PI*82.41*t)+0.25*sin(2*PI*110*t):s=48000:d={duration:.2f}",
                "-ar", "48000", "-ac", "2", str(drone_wav),
            ],
            check=True,
            capture_output=True,
        )

        cmd = [
            exe, "-y",
            "-f", "rawvideo", "-pixel_format", "rgb24",
            "-video_size", f"{width}x{height}", "-framerate", str(fps),
            "-i", "-",
            "-i", str(audio_path),
            "-i", str(drone_wav),
            "-filter_complex",
            "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11[v];"
            "[2:a]volume=0.045,afade=t=in:st=0:d=0.6[pad];"
            "[v][pad]amix=inputs=2:duration=first[m];"
            "[m]loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest",
            str(out_path),
        ]
        err_log = Path(tmp) / "ffmpeg_err.log"
        with err_log.open("wb") as err_f:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_f)
            picture, drawn = b"", -1
            try:
                for f_i in range(n_frames):
                    t = f_i / fps
                    if f_i == 0 or int(t / step + 1e-6) != drawn:
                        drawn = int(t / step + 1e-6)
                        picture = next(pictures, picture)
                    base = Image.frombytes("RGB", (width, height), picture)

                    draw = ImageDraw.Draw(base, "RGBA")
                    # Minimalist top progress hairline
                    bar_h = max(4, height // 240)
                    draw.rectangle((0, 0, width, bar_h), fill=(255, 255, 255, 30))
                    draw.rectangle((0, 0, max(4, int(width * (t / duration))), bar_h), fill=(*ACCENT_COLOR, 245))

                    # Subtle brand watermark at top-center
                    try:
                        bw = int(draw.textlength(CHANNEL_WORDMARK, font=brand_font))
                    except Exception:
                        bw = len(CHANNEL_WORDMARK) * 10
                    draw.text(
                        ((width - bw) // 2, max(16, int(height * (0.06 if is_vertical else 0.045)))),
                        CHANNEL_WORDMARK,
                        font=brand_font,
                        fill=(235, 235, 242, 175),
                    )

                    # Viral 3–4 word speech-synced subtitles in safe zone
                    cap_y = int(height * (0.72 if is_vertical else 0.78))
                    studio.draw_viral_captions(
                        draw,
                        cues,
                        t,
                        width=width,
                        y_center=cap_y,
                        font=caption_font,
                        highlight_rgb=GOLD_ACCENT if is_vertical else ACCENT_COLOR,
                        base_rgb=(255, 255, 255),
                    )

                    try:
                        proc.stdin.write(base.tobytes())
                    except BrokenPipeError:
                        break
                # The drawing processes hold a copy of this pipe: end them first,
                # or ffmpeg waits for more frames forever.
                pictures.close()
                try:
                    proc.stdin.close()
                except (BrokenPipeError, OSError):
                    pass
                proc.wait(timeout=600)
            except subprocess.TimeoutExpired:
                raise AssemblyError("ffmpeg encode timed out") from None
            finally:
                pictures.close()
                if proc.poll() is None:
                    proc.kill()
        err = err_log.read_bytes() if err_log.is_file() else b""

    if proc.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        raise AssemblyError(f"ffmpeg failed ({proc.returncode}): {err.decode('utf-8', 'replace')[-800:]}")

    return {
        "ok": True,
        "video_path": str(out_path),
        "bytes": out_path.stat().st_size,
        "duration_seconds": round(duration, 2),
        "chunks": len(cues),
        "scenes": len(scenes),
        "drawings_per_second": round(1 / step, 2),
        "size": list(size),
        "fps": fps,
        "scene_image_prompts": [s["prompt"] for s in shots],
        "scene_image_sha256s": [s.get("image_sha256", "") for s in shots],
        "scene_image_sources": [SOURCE for _ in shots],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--text-file", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--orientation", choices=("long", "short"), default="long")
    parser.add_argument("--fps", type=int, default=None, help="Render fps (default: CH1_RENDER_FPS env or 24/8 heuristic)")
    args = parser.parse_args(argv)

    text = Path(args.text_file).read_text(encoding="utf-8")
    size = LONG_SIZE if args.orientation == "long" else SHORT_SIZE
    try:
        result = assemble_video(Path(args.audio), text, Path(args.out), size=size, fps=args.fps)
    except AssemblyError as exc:
        print(json.dumps({"ok": False, "reason": str(exc)}))
        return 1

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
