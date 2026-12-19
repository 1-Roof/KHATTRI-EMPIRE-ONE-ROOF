"""Music vault (2026-12-19) - procedural, zero-copyright music cues.

Owner weapons list #15. A vault of short deterministic music cues for the
channels' storytelling (tense, hopeful, sad, wonder moods). Everything is
SYNTHESIZED from math (sine partials over chord progressions) at generation
time - there is no external audio, no stock library and therefore no
copyright surface at all. Each cue is a pure function of (channel, mood,
seed): regenerating the same key always yields byte-equivalent WAVs.

The vault ships a manifest; render engines may layer cues under narration
at low weight. Paper-safe: generation only, no network.
"""
from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VAULT_DIR = ROOT / "runtime" / "music-vault"

# Chord progressions as semitone stacks over a root; moods pick a progression
# and a tempo - transparent composition constants, not a copy of anything.
MOODS = {
    "tense": {"root": 220.0, "chords": [[0, 3, 7], [1, 4, 8], [0, 3, 7], [-2, 1, 5]], "bpm": 92},
    "hopeful": {"root": 261.63, "chords": [[0, 4, 7], [5, 9, 12], [7, 11, 14], [0, 4, 7]], "bpm": 84},
    "sad": {"root": 196.0, "chords": [[0, 3, 7], [-4, 0, 3], [-2, 1, 5], [0, 3, 7]], "bpm": 68},
    "wonder": {"root": 293.66, "chords": [[0, 7, 12], [2, 9, 14], [4, 11, 16], [0, 7, 12]], "bpm": 76},
}

SAMPLE_RATE = 22050


def _tone(freq: float, dur: float, *, vol: float = 0.18) -> list[float]:
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        # soft attack/release so cues never click
        env = min(1.0, t / 0.04) * min(1.0, (dur - t) / 0.08)
        s = (math.sin(2 * math.pi * freq * t)
             + 0.5 * math.sin(2 * math.pi * freq * 2 * t)
             + 0.25 * math.sin(2 * math.pi * freq * 3 * t))
        out.append(vol * env * s / 1.75)
    return out


def render_cue(mood: str, *, beats: int = 8, seed: int = 0) -> bytes:
    """Deterministic WAV bytes for one mood cue."""
    spec = MOODS.get(mood)
    if spec is None:
        raise ValueError("mood must be one of %s" % sorted(MOODS))
    beat = 60.0 / spec["bpm"]
    samples: list[float] = []
    for b in range(beats):
        chord = spec["chords"][(b + seed) % len(spec["chords"])]
        # chord = simultaneous partials; sum the voices
        layer = [0.0] * int(SAMPLE_RATE * beat)
        for semi in chord:
            voice = _tone(spec["root"] * (2 ** (semi / 12.0)), beat, vol=0.16)
            for i, v in enumerate(voice):
                if i < len(layer):
                    layer[i] += v
        samples.extend(layer)
    pcm = b"".join(
        struct.pack("<h", max(-32767, min(32767, int(s * 32767))))
        for s in samples)
    import io
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def build_vault(out_dir: Path | None = None) -> dict:
    """Generate the full cue set + manifest (byte-deterministic)."""
    out = out_dir or VAULT_DIR
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for mood in sorted(MOODS):
        for seed in (0, 1):
            name = f"{mood}-seed{seed}.wav"
            data = render_cue(mood, seed=seed)
            (out / name).write_bytes(data)
            entries.append({"mood": mood, "seed": seed, "file": name,
                            "bytes": len(data), "license": "procedural-zero-copyright"})
    manifest = {
        "schema": "MUSIC_VAULT_V1",
        "cues": entries,
        "total_cues": len(entries),
        "generation": "math-synthesized sine partials; no external audio",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
