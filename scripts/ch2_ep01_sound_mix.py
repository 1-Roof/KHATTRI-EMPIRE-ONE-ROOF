#!/usr/bin/env python3
"""Build the EP01 sound track: clean voices + synthesised rain, cafe, music, foley.

Every non-voice sound is generated here from maths (seeded), so there is no
third-party music or sample to clear. Publishes nothing.

Usage: ch2_ep01_sound_mix.py TIMELINE.json VOICE_DIR OUT.wav
TIMELINE is a list of cuts: {cue, scene, shot, role, start, dur} in seconds.
"""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, oaconvolve, sosfilt

SR = 48000
rng = np.random.default_rng(101)


def band(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo, hi], "band", fs=SR, output="sos"), x)


def smooth(x, sec):
    n = max(1, int(sec * SR))
    c = np.cumsum(np.concatenate([np.full(n, x[0]), x, np.full(n, x[-1])]), dtype=np.float64)
    return ((c[n:] - c[:-n]) / n)[n // 2 : n // 2 + len(x)].astype(np.float32)


def tile(x, n, cross=1.5):
    """Loop x to n samples with an equal-power crossfade, so memory stays small."""
    k = int(cross * SR)
    fade = np.sqrt(np.linspace(0, 1, k))
    body = x[: len(x) - k].copy()
    body[:k] = body[:k] * fade + x[len(x) - k :] * fade[::-1]
    return np.resize(body, n).astype(np.float32)


def db(v):
    return 10 ** (v / 20)


def unit(x):
    return x / (np.sqrt((x ** 2).mean()) + 1e-9)


def pluck(freq, dur, bright=0.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = sum(np.sin(2 * np.pi * freq * k * t + k) * bright ** (k - 1) * np.exp(-t * (2.2 + 1.3 * k))
              for k in range(1, 7))
    out[:200] *= np.linspace(0, 1, 200)
    return out * np.minimum(1, (n - np.arange(n)) / 2000)


def pad(freqs, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f in freqs:
        for det in (-0.4, 0.4):
            out += np.sin(2 * np.pi * (f + det) * t) + 0.25 * np.sin(4 * np.pi * (f + det) * t)
    return out * np.minimum(1, np.arange(n) / (0.9 * SR)) * np.minimum(1, (n - np.arange(n)) / (0.9 * SR))


# Original four-chord loops, one per mood: (bpm, chords as Hz, melody pattern).
A = 220.0
def st(n):
    return A * 2 ** (n / 12)

MOODS = {
    "playful": (96, [[0, 4, 7], [-3, 0, 4], [5, 9, 12], [7, 11, 14]], [0, 2, 1, 2, 0, 1, 2, 1], 0.55),
    "tense": (76, [[-3, 0, 4], [-5, -1, 2], [-7, -3, 0], [-5, -1, 2]], [0, None, None, 1, None, 0, None, None], 0.3),
    "sad": (66, [[-3, 0, 4], [-7, -3, 0], [0, 4, 7], [-5, -1, 2]], [0, None, 1, None, 2, None, 1, None], 0.4),
    "warm": (88, [[0, 4, 7], [5, 9, 12], [-3, 0, 4], [7, 11, 14]], [0, 1, 2, None, 1, 2, 1, None], 0.5),
}
SCENE_MOOD = {
    "INTRO": "playful", "S01": "tense", "S02": "playful", "S03": "playful", "S04": "playful",
    "S05": "tense", "S06": "tense", "S07": "sad", "S08": "tense", "S09": "sad",
    "S10": "warm", "S11": "sad", "S12": "tense", "S13": "warm", "S14": "warm",
}
RAIN_DB = {"INTRO": -37, "S01": -30, "S02": -44, "S03": -44, "S04": -42, "S05": -30, "S06": -33, "S07": -33,
           "S08": -33, "S09": -32, "S10": -34, "S11": -35, "S12": -33, "S13": -42, "S14": -40}
CAFE_DB = {"INTRO": -40, "S02": -34, "S03": -35, "S04": -33, "S05": -36, "S06": -36, "S07": -40, "S08": -36,
           "S09": -46, "S10": -42, "S11": -46, "S12": -37, "S13": -33, "S14": -38}


def music(mood, dur):
    bpm, chords, pattern, bright = MOODS[mood]
    beat = 60 / bpm
    bar = beat * 4
    out = np.zeros(int((dur + 6) * SR), np.float32)

    def put(sig, at, gain):
        i = int(at * SR)
        if i < len(out):
            m = min(len(sig), len(out) - i)
            out[i : i + m] += sig[:m] * gain

    k = 0
    while k * bar < dur:
        ch = [st(c) for c in chords[k % 4]]
        put(pad([f / 2 for f in ch], bar + 0.9), k * bar, 0.10)
        put(pluck(ch[0] / 4, 2.4, 0.35), k * bar, 0.55)
        for i, p in enumerate(pattern):
            if p is not None:
                shift = 2 if (k % 8 >= 4 and i % 3 == 0) else 1
                put(pluck(ch[p] * shift, 1.6, bright), k * bar + i * beat / 2, 0.30 + 0.06 * rng.random())
        k += 1
    return out[: int(dur * SR)]


def foley():
    """Return {name: mono array}. Peak about 1."""
    def norm(x):
        return x / np.abs(x).max()

    t = lambda d: np.arange(int(d * SR)) / SR
    a = t(5.0)
    thunder = band(rng.standard_normal(len(a)), 28, 170) * np.exp(-a * 0.95) * np.minimum(1, a / 0.05)
    thunder += 0.25 * band(rng.standard_normal(len(a)), 200, 1500) * np.exp(-a * 7)
    b = t(1.2)
    buzz = np.sign(np.sin(2 * np.pi * 155 * b)) * ((b % 0.6) < 0.38)
    buzz = band(buzz, 120, 1800)
    c = t(0.7)
    ping = (np.sin(2 * np.pi * 1318 * c) + 0.6 * np.sin(2 * np.pi * 1976 * np.maximum(0, c - 0.09)) * (c > 0.09)) * np.exp(-c * 9)
    d = t(2.2)
    shutter = band(rng.standard_normal(len(d)), 500, 4500) * (0.25 + 0.75 * (np.sin(2 * np.pi * 15 * d) > 0.2)) * np.minimum(1, d / 0.2) * (d < 1.8)
    i = int(1.8 * SR)
    shutter[i:] += (6 * band(rng.standard_normal(len(d)), 60, 900) * np.exp(-d * 14))[: len(d) - i]
    e = t(1.8)
    down = np.sin(2 * np.pi * np.cumsum(420 * np.exp(-e * 2.1)) / SR) * np.exp(-e * 1.3)
    up = np.sin(2 * np.pi * np.cumsum(110 + 330 * np.minimum(1, e / 1.2)) / SR) * np.minimum(1, e / 0.3) * np.exp(-np.maximum(0, e - 1.1) * 7)
    f = t(0.8)
    clink = sum(np.sin(2 * np.pi * h * f) * np.exp(-f * r) for h, r in ((2350, 11), (3710, 15), (5230, 21)))
    g = t(0.35)
    thud = np.sin(2 * np.pi * 95 * g * np.exp(-g * 2)) * np.exp(-g * 16) + 0.3 * band(rng.standard_normal(len(g)), 300, 2500) * np.exp(-g * 45)
    return {k: norm(v) for k, v in dict(thunder=thunder, buzz=buzz, ping=ping, shutter=shutter, down=down,
                                        up=up, clink=clink, thud=thud).items()}


# First cut of a shot -> [(offset s, sound, dB)]. Follows the shot intents in active-animatic-plan.json.
SHOT_FX = {
    "TITLE-CARD": [(0.4, "ping", -20)],
    "S01-A": [(0.1, "thunder", -13), (1.1, "buzz", -26)], "S01-B": [(0.0, "thunder", -11)],
    "S02-A": [(0.3, "clink", -26)], "S02-B": [(0.3, "ping", -22)], "S02-C": [(0.3, "ping", -24)],
    "S03-A": [(0.3, "buzz", -27)], "S03-C": [(0.4, "thud", -19)],
    "S04-A": [(0.2, "ping", -22), (0.9, "ping", -23), (1.6, "ping", -24)], "S04-C": [(0.4, "clink", -21), (1.5, "clink", -23)],
    "S05-A": [(0.0, "shutter", -17)], "S05-B": [(0.3, "ping", -23)], "S05-C": [(0.5, "thunder", -16)],
    "S06-A": [(0.2, "buzz", -25)], "S06-C": [(0.2, "ping", -22)],
    "S07-A": [(0.1, "buzz", -25), (1.4, "ping", -25)], "S07-C": [(0.2, "down", -21)],
    "S08-A": [(0.2, "ping", -22)], "S08-C": [(0.5, "thud", -18)],
    "S09-A": [(0.2, "thunder", -19)], "S10-C": [(0.4, "thud", -17), (1.3, "thud", -18), (1.9, "thud", -19)],
    "S11-C": [(0.2, "thunder", -20)],
    "S12-A": [(0.1, "buzz", -23), (1.2, "ping", -22)], "S12-B": [(0.2, "thud", -18), (0.8, "thud", -18), (1.5, "thud", -17)],
    "S12-C": [(0.2, "down", -17)], "S13-A": [(0.0, "up", -20)], "S13-C": [(0.4, "clink", -23)],
    "S14-A": [(0.2, "clink", -26)], "S14-B": [(0.3, "buzz", -26)], "S14-C": [(0.2, "ping", -23)],
}


def main() -> int:
    cuts = json.loads(Path(sys.argv[1]).read_text())
    voice_dir = Path(sys.argv[2])
    total = cuts[-1]["start"] + cuts[-1]["dur"]
    n = int(total * SR)

    vox = np.zeros(n, np.float32)
    voiced = 0
    for c in cuts:
        p = voice_dir / f"{c['cue']}.wav"
        if c["role"] != "speaker_lipsync":
            continue
        with wave.open(str(p)) as w:
            assert w.getframerate() == SR and w.getnchannels() == 1
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
        i = int(c["start"] * SR)
        m = min(len(x), n - i)
        vox[i : i + m] += x[:m]
        voiced += 1

    rain_env, cafe_env = np.zeros(n, np.float32), np.zeros(n, np.float32)
    scenes = []
    for c in cuts:
        i, j = int(c["start"] * SR), min(n, int((c["start"] + c["dur"]) * SR) + 1)
        rain_env[i:j] = db(RAIN_DB[c["scene"]])
        cafe_env[i:j] = db(CAFE_DB.get(c["scene"], -60))
        if c["shot"] == "S12-C":
            cafe_env[i:j] = db(-60)
        if scenes and scenes[-1][0] == c["scene"]:
            scenes[-1][2] = c["start"] + c["dur"]
        else:
            scenes.append([c["scene"], c["start"], c["start"] + c["dur"]])

    # Rain: hiss plus drops, different on each side.
    beds = []
    ln = 47 * SR
    for _ in range(2):
        hiss = unit(band(rng.standard_normal(ln), 350, 6500)) * (1 + 0.18 * smooth(rng.standard_normal(ln), 0.8) * 200)
        drops = np.zeros(ln)
        at = rng.integers(0, ln - 600, 47 * 45)
        drops[at] = rng.exponential(1.0, len(at))
        k = np.arange(500) / SR
        drops = oaconvolve(drops, np.sin(2 * np.pi * 1500 * k) * np.exp(-k * 420))[:ln]
        beds.append(tile(0.8 * unit(hiss) + 0.6 * unit(drops), n))
    # Cafe: many overlapping syllable-shaped noise voices, no real words.
    cafe = np.zeros(ln)
    for lo, hi in ((180, 420), (250, 700), (400, 1100), (600, 1700)):
        for _ in range(3):
            gate = np.maximum(0, unit(smooth(rng.standard_normal(ln), 0.16)) - 0.1)
            cafe += unit(band(rng.standard_normal(ln), lo, hi)) * smooth(gate, 0.03)
    cafe = tile(unit(cafe), n)

    mus = np.zeros(n + SR * 3, np.float32)
    blocks = []
    for name, s, e in scenes:
        mood = SCENE_MOOD[name]
        if blocks and blocks[-1][0] == mood:
            blocks[-1][2] = e
        else:
            blocks.append([mood, s, e])
    for mood, s, e in blocks:
        x = unit(music(mood, e - s + 1.2))
        f = int(1.2 * SR)
        x[:f] *= np.linspace(0, 1, f)
        x[-f:] *= np.linspace(1, 0, f)
        i = int(s * SR)
        mus[i : i + len(x)] += x[: len(mus) - i]
    mus = mus[:n] * db(-27)
    for c in cuts:  # board death: the plan asks for rain only
        if c["shot"] == "S12-C":
            mus[int(c["start"] * SR) : int((c["start"] + c["dur"]) * SR)] *= 0.05

    # Duck beds under speech.
    talk = smooth((np.abs(vox) > 0.02).astype(np.float32), 0.25)
    talk = np.clip(smooth(np.clip(talk * 3, 0, 1), 0.3), 0, 1)
    duck_music, duck_bed = db(-9 * talk), db(-5 * talk)

    fx = np.zeros(n, np.float32)
    sounds = foley()
    seen = set()
    for c in cuts:
        if c["shot"] in seen:
            continue
        seen.add(c["shot"])
        for off, name, level in SHOT_FX.get(c["shot"], []):
            i = int((c["start"] + off) * SR)
            x = sounds[name] * db(level + 6)
            m = min(len(x), n - i)
            fx[i : i + m] += x[:m]
    fx *= db(-6 * talk)

    rain_env, cafe_env = smooth(rain_env, 1.0), smooth(cafe_env, 1.0)
    room = oaconvolve(vox, (rng.standard_normal(int(0.22 * SR)) * np.exp(-np.arange(int(0.22 * SR)) / (0.05 * SR))).astype(np.float32))[:n]
    room = room / (np.sqrt((room ** 2).mean()) + 1e-9) * np.sqrt((vox ** 2).mean()) * db(-24)
    side = np.roll(mus, int(0.011 * SR))
    left = vox * db(3) + room + mus * duck_music + (beds[0] * rain_env + cafe * cafe_env) * duck_bed + fx
    right = vox * db(3) + room + side * duck_music + (beds[1] * rain_env + np.roll(cafe, 700) * cafe_env) * duck_bed + fx
    out = np.stack([left, right], 1)
    edge = int(0.5 * SR)
    out[:edge] *= np.linspace(0, 1, edge)[:, None]
    out[-edge:] *= np.linspace(1, 0, edge)[:, None]
    out = np.where(np.abs(out) > 0.8, np.sign(out) * (0.8 + 0.18 * np.tanh((np.abs(out) - 0.8) / 0.18)), out)
    with wave.open(sys.argv[3], "wb") as w:
        w.setparams((2, 2, SR, 0, "NONE", ""))
        w.writeframes((out * 32767).astype("<i2").tobytes())
    print(f"voiced={voiced} seconds={total:.2f}")
    return 0 if voiced == 47 else 1


if __name__ == "__main__":
    raise SystemExit(main())
