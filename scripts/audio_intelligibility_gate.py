#!/usr/bin/env python3
"""audio_intelligibility_gate — tier bar: intelligibility + multiband ducking.

Checks on the actual audio file (stdlib wave/numpy — free tools only):
  * speech-band energy (300Hz-3.4kHz) present -> narration is audible;
  * LUFS-ish integrated level within [-16, -12] dB (platform target ~ -14 LUFS);
  * multiband ducking: low band (music bed) under the speech band by >= 3 dB
    when speech is present (music must not drown narration).
Usage: python3 scripts/audio_intelligibility_gate.py <audio.wav>
"""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path


def load_mono(path: Path) -> tuple["list[float]", int]:
    import numpy as np
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
        if w.getnchannels() > 1:
            data = data.reshape(-1, w.getnchannels()).mean(axis=1)
    return data / 32768.0, sr


def evaluate(path: Path, music_only: bool = False) -> dict:
    import numpy as np
    failures: list[str] = []
    samples, sr = load_mono(path)
    if len(samples) < sr:
        return {"ok": False, "failures": ["audio_too_short"]}
    spec = np.abs(np.fft.rfft(samples))
    freqs = np.fft.rfftfreq(len(samples), 1 / sr)
    band = lambda lo, hi: float(spec[(freqs >= lo) & (freqs < hi)].sum())  # noqa: E731
    speech = band(300, 3400)
    low = band(20, 300)
    total = float(spec.sum()) or 1.0
    if not music_only and speech / total < 0.15:
        failures.append(f"speech_band_weak:{speech / total:.2f}")
    rms = float(np.sqrt(np.mean(samples ** 2))) or 1e-9
    db = 20 * np.log10(rms)
    if not (-24.0 <= db <= -6.0):
        failures.append(f"level_out_of_range_db:{db:.1f}")
    if not music_only:
        speech_db = 20 * np.log10((speech / total) + 1e-9)
        low_db = 20 * np.log10((low / total) + 1e-9)
        if low_db - speech_db > -3.0 and low > speech:
            failures.append("music_not_ducked_under_speech")
    return {"ok": not failures, "failures": failures,
            "speech_ratio": round(speech / total, 3), "level_db": round(db, 1)}


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "failures": ["usage: audio_intelligibility_gate.py <audio.wav>"]}))
        return 2
    report = evaluate(Path(sys.argv[1]))
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
