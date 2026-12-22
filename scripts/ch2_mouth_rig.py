#!/usr/bin/env python3
"""CH2 drawn-mouth rig: audio-driven lip movement on the flat EP01 keyframes.

The keyframes are single flat paintings, so a mesh warp can only nod the picture.
Here the painted mouth of the *current speaker* is filled with the surrounding
skin and a 2D cartoon mouth (ink outline, teeth, tongue) is drawn in its place.
Its opening follows the loudness of the actual voice take; its width follows the
sound's brightness. Shapes are held for two frames, like hand-drawn animation.

Positions are marked by eye per keyframe in `mouth-rig.json` (512x288 units),
together with which keyframe really shows the speaker of each cue. It never
guesses: no entry for a speaker means no mouth is drawn, and `missing_cues`
reports it so the gate can fail. This is stylised limited animation, not neural
lip-sync, and it grants no publish authority.
"""
from __future__ import annotations

import json
import math
import wave
from pathlib import Path
from typing import Any

UNIT_W, UNIT_H = 512.0, 288.0
RIG_NAME = "mouth-rig.json"


def load_rig(episode_dir: Path) -> dict[str, Any]:
    path = Path(episode_dir) / RIG_NAME
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def keyframe_key(image: str) -> str:
    """`.../EP01_S08_B_KEYFRAME.png` -> `S08_B`."""
    return Path(image).stem.replace("EP01_", "").replace("_KEYFRAME", "")


def mouth_for(rig: dict[str, Any], image: str, speaker: str) -> dict[str, Any] | None:
    return ((rig.get("mouths") or {}).get(keyframe_key(image)) or {}).get(speaker.upper())


def face_for(rig: dict[str, Any], image: str, who: str) -> list[float] | None:
    return ((rig.get("faces") or {}).get(keyframe_key(image)) or {}).get(who.upper())


def missing_cues(rig: dict[str, Any], cuts: list[dict[str, Any]]) -> list[str]:
    """Spoken cues whose on-screen picture has no marked mouth for the speaker."""
    off = set(rig.get("offscreen_cues") or {})
    return [
        str(c["cue_id"])
        for c in cuts
        if c.get("cut_role") == "speaker_lipsync"
        and str(c["cue_id"]) not in off
        and mouth_for(rig, str(c["image"]), str(c["speaker"])) is None
    ]


def to_canvas(src_size: tuple[int, int], width: int, height: int, u: float, v: float) -> tuple[float, float]:
    """Map 512x288 marking units to the cover-fitted output canvas."""
    sw, sh = src_size
    if sw / sh > width / height:
        nw, nh = int(height * sw / sh), height
    else:
        nw, nh = width, int(width / max(0.1, sw / sh))
    return u / UNIT_W * nw - max(0, (nw - width) // 2), v / UNIT_H * nh - max(0, (nh - height) // 2)


def openness_track(wav_path: Path, frames: int, fps: int) -> list[tuple[float, float]]:
    """Per-frame (open 0..1, round 0..1) measured from the voice take."""
    import numpy as np

    with wave.open(str(wav_path), "rb") as fh:
        sr, ch, sw = fh.getframerate(), fh.getnchannels(), fh.getsampwidth()
        raw = fh.readframes(fh.getnframes())
    if sw != 2:
        raise ValueError("mouth rig expects 16-bit PCM")
    x = np.frombuffer(raw, dtype="<i2").astype("float32").reshape(-1, ch).mean(1) / 32768.0
    n = max(1, int(sr / fps))
    rms = np.zeros(frames)
    bright = np.zeros(frames)
    for i in range(frames):
        a = int(i * sr / fps)
        w = x[max(0, a - n // 2) : a + n + n // 2]
        if w.size < 32:
            continue
        rms[i] = math.sqrt(float(np.mean(w * w)))
        spec = np.abs(np.fft.rfft(w * np.hanning(w.size))) ** 2
        freq = np.fft.rfftfreq(w.size, 1 / sr)
        band = (freq > 250) & (freq < 3500)
        bright[i] = float((freq[band] * spec[band]).sum() / max(1e-12, spec[band].sum()))
    loud = rms[rms > 0.006]
    if loud.size == 0:
        return [(0.0, 0.0)] * frames
    top = float(np.percentile(loud, 92))
    # A syllable is a rise against its neighbours, so remove part of the local floor.
    k = max(3, int(fps * 0.30))
    floor = np.array([rms[max(0, i - k) : i + k + 1].min() for i in range(frames)])
    lvl = np.clip((rms - 0.55 * floor) / max(1e-6, top - 0.35 * float(np.median(floor))), 0, 1)
    lvl[rms < max(0.006, top * 0.10)] = 0.0
    lvl = np.clip(lvl**0.8 * 1.1, 0, 1)
    out: list[tuple[float, float]] = []
    for i in range(frames):
        j = i - i % 2
        o = float(lvl[j : j + 2].mean())
        o = 0.0 if o < 0.08 else round(max(0.2, o) * 6) / 6
        r = round(min(1.0, max(0.0, (850 - float(bright[j])) / 500)) * 2) / 2
        out.append((o, r if o else 0.0))
    return out


class MouthPainter:
    """Fills one painted mouth with skin, then paints a drawn mouth on demand."""

    def __init__(self, canvas: Any, src_size: tuple[int, int], mark: dict[str, Any]):
        import numpy as np
        from PIL import Image, ImageFilter

        w, h = canvas.size
        lx, ly = to_canvas(src_size, w, h, *mark["left"])
        rx, ry = to_canvas(src_size, w, h, *mark["right"])
        _, top = to_canvas(src_size, w, h, 0, mark["top"])
        _, bot = to_canvas(src_size, w, h, 0, mark["bottom"])
        self.cx, self.cy = (lx + rx) / 2, (ly + ry) / 2
        self.angle = math.atan2(ry - ly, rx - lx)
        full = math.hypot(rx - lx, ry - ly)
        self.w = full * float(mark.get("scale", 1.0))
        r = int(max(full, bot - top, self.w) * 0.95) + 12
        self.x0, self.y0 = max(0, int(self.cx - r)), max(0, int(self.cy - r))
        self.box = (self.x0, self.y0, min(w, int(self.cx + r)), min(h, int(self.cy + r)))
        roi = np.asarray(canvas.convert("RGB").crop(self.box), dtype="float32")
        yy, xx = np.mgrid[0 : roi.shape[0], 0 : roi.shape[1]]
        xx, yy = xx + self.x0, yy + self.y0
        ca, sa = math.cos(self.angle), math.sin(self.angle)
        along = (xx - self.cx) * ca + (yy - self.cy) * sa
        pad = max(3.0, full * 0.05)
        ys = -(xx - self.cx) * sa + (yy - self.cy) * ca
        # Erase band in the mouth's own (rotated) frame, not a page-aligned box.
        # "steep" marks (tilted, wide-open mouths) need the full height erased.
        half_slope = 0.0 if mark.get("steep") else abs(ry - ly) / 2
        up = max(pad, self.cy - top - half_slope * 0.6) + pad
        dn = max(pad, bot - self.cy - half_slope * 0.6) + pad
        left_pad = float(mark.get("left_pad", 1.0)) * pad * 1.6
        mask = (along > -full / 2 - left_pad) & (along < full / 2 + pad * 1.6) & (ys > -up) & (ys < dn)
        fill = roi.copy()
        ring = Image.fromarray((mask * 255).astype("uint8")).filter(ImageFilter.MaxFilter(7))
        edge = (np.asarray(ring) > 0) & ~mask
        skin = np.median(roi[edge], axis=0) if edge.any() else np.array([200.0, 125, 70])
        fill[mask] = skin
        for step in (16, 8, 4, 2, 1):  # coarse-to-fine Laplace fill
            for _ in range(60):
                p = np.pad(fill, ((step, step), (step, step), (0, 0)), mode="edge")
                avg = (p[: -2 * step, step:-step] + p[2 * step :, step:-step]
                       + p[step:-step, : -2 * step] + p[step:-step, 2 * step :]) / 4
                fill[mask] = avg[mask]
        soft = np.asarray(Image.fromarray((mask * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.2)), "float32")
        a = (soft / 255)[..., None]
        self.clean = Image.fromarray(np.clip(fill * a + roi * (1 - a), 0, 255).astype("uint8"))
        light = skin / max(1.0, float(skin.max()))
        self.tint = tuple(float(0.45 + 0.55 * c) for c in light)
        self.bright = min(1.0, float(skin.max()) / 215)
        self.smile = float(mark.get("smile", 0.0))
        self._cache: dict[tuple[float, float], Any] = {}

    def _col(self, rgb: tuple[int, int, int], keep: float = 0.0) -> tuple[int, int, int, int]:
        return tuple(int(c * (keep + (1 - keep) * t * self.bright)) for c, t in zip(rgb, self.tint)) + (255,)  # type: ignore

    def _patch(self, opened: float, rnd: float) -> Any:
        from PIL import Image, ImageChops, ImageDraw

        ss = 4
        bw, bh = self.clean.size
        big = Image.new("RGBA", (bw * ss, bh * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        ca, sa = math.cos(self.angle), math.sin(self.angle)
        w = self.w * (1.0 - 0.38 * rnd * min(1.0, opened * 1.6)) * (0.92 + 0.08 * opened)
        h = self.w * (0.10 + 0.56 * opened) * (1 - 0.22 * rnd)
        ink = max(2.0, self.w * 0.05)

        def pt(u: float, v: float) -> tuple[float, float]:
            return ((self.cx + u * ca - v * sa - self.x0) * ss, (self.cy + u * sa + v * ca - self.y0) * ss)

        def dot(pts: list[tuple[float, float]], width: float) -> None:
            r = width * ss / 2
            d.line(pts, fill=self._col((26, 14, 12)), width=max(1, int(width * ss)), joint="curve")
            for x, y in (pts[0], pts[-1]):
                d.ellipse((x - r, y - r, x + r, y + r), fill=self._col((26, 14, 12)))

        steps = [i / 24 for i in range(25)]
        lift = self.smile * self.w * 0.10
        if opened <= 0:
            dot([pt((t - 0.5) * self.w, -lift * (2 * t - 1) ** 2 + 0.03 * self.w * math.sin(math.pi * t)) for t in steps], ink)
            return big.resize((bw, bh), Image.Resampling.LANCZOS)
        up = -0.26 * h
        dn = 0.74 * h
        upper = [((t - 0.5) * w, up * math.sin(math.pi * t) ** 0.7 - lift * (2 * t - 1) ** 2) for t in steps]
        lower = [((t - 0.5) * w, dn * math.sin(math.pi * t) ** 0.62 - lift * (2 * t - 1) ** 2) for t in steps]
        shape = [pt(*p) for p in upper + lower[::-1]]
        d.polygon(shape, fill=self._col((74, 24, 24)))
        inner = Image.new("L", big.size, 0)
        ImageDraw.Draw(inner).polygon(shape, fill=255)
        layer = Image.new("RGBA", big.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        if opened > 0.3:  # tongue
            ld.polygon([pt(w * 0.36 * math.cos(a), dn * 0.98 + h * 0.36 * math.sin(a)) for a in [i * math.tau / 40 for i in range(40)]],
                       fill=self._col((190, 92, 78)))
        if rnd < 0.9:  # upper teeth follow the upper lip
            thick = min(h * 0.30, self.w * 0.15)
            ld.polygon([pt(u * 0.93, v - 1) for u, v in upper] + [pt(u * 0.86, v + thick) for u, v in upper[::-1]],
                       fill=self._col((250, 246, 234), 0.15))
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), inner))
        big.alpha_composite(layer)
        d = ImageDraw.Draw(big)
        dot([pt(*p) for p in upper], ink)
        dot([pt(*p) for p in lower], ink * 0.85)
        return big.resize((bw, bh), Image.Resampling.LANCZOS)

    def paint(self, canvas: Any, opened: float, rnd: float) -> Any:
        key = (opened, rnd)
        if key not in self._cache:
            tile = self.clean.convert("RGBA")
            tile.alpha_composite(self._patch(opened, rnd))
            self._cache[key] = tile
        out = canvas.copy()
        out.paste(self._cache[key], (self.x0, self.y0))
        return out
