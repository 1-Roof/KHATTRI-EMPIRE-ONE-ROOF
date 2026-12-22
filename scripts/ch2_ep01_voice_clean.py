#!/usr/bin/env python3
"""Clean the 47 EP01 voice takes: cut junk after the last spoken word, even the level.

The raw takes live in the owner's Drive folder `voice-cues`
(id 1VNMMTk3W-FLkAR09_cDChZAeYh1WAUXI). Many end in noise or made-up extra
words. END_AT holds the measured end of real speech (seconds); a take that is
not listed is kept whole. This makes no voice-rights claim and publishes nothing.

Usage: ch2_ep01_voice_clean.py RAW_DIR OUT_DIR
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

END_AT = {
    "S01-001": 5.95, "S01-002": 3.85, "S01-003": 2.00, "S02-001": 2.75, "S02-002": 2.60,
    "S02-003": 0.85, "S02-004": 0.98, "S03-001": 0.95, "S03-002": 0.70, "S03-004": 1.95,
    "S03-005": 2.95, "S04-002": 4.45, "S05-001": 1.35, "S05-002": 4.10, "S06-001": 3.10,
    "S06-003": 4.80, "S06-004": 2.90, "S07-001": 1.42, "S07-002": 3.20, "S07-003": 4.00,
    "S08-001": 4.20, "S08-002": 1.95, "S08-003": 3.55, "S09-002": 3.80, "S09-003": 1.95,
    "S09-004": 3.75, "S10-001": 3.75, "S10-002": 4.80, "S11-001": 7.80, "S11-004": 3.80,
    "S11-005": 4.80, "S11-006": 1.45, "S11-007": 2.35, "S11-008": 3.70, "S13-001": 0.60,
    "S13-002": 1.10, "S14-001": 0.75, "S14-002": 0.78, "S14-003": 1.25,
}
RATE = 48000


def clean(src: Path, dst: Path) -> None:
    import wave

    import numpy as np

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    raw = subprocess.run(
        [ff, "-loglevel", "error", "-i", str(src), "-af", "highpass=f=75", "-ac", "1",
         "-ar", str(RATE), "-f", "f32le", "-"],
        capture_output=True, check=True,
    ).stdout
    x = np.frombuffer(raw, np.float32).copy()
    x = x[: int(END_AT.get(src.stem, len(x) / RATE) * RATE)]
    fade = int(0.045 * RATE)
    x[-fade:] *= np.linspace(1, 0, fade)
    block = RATE // 50
    rms = np.sqrt((x[: len(x) // block * block].reshape(-1, block) ** 2).mean(1))
    spoken = rms[rms > rms.max() * 0.12]
    x *= 10 ** (-19 / 20) / np.sqrt((spoken ** 2).mean())
    x = np.where(np.abs(x) > 0.6, np.sign(x) * (0.6 + 0.3 * np.tanh((np.abs(x) - 0.6) / 0.3)), x)
    with wave.open(str(dst), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes((x * 32767).astype("<i2").tobytes())


def main() -> int:
    raw_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    takes = sorted(raw_dir.glob("S??-???.wav"))
    for take in takes:
        clean(take, out_dir / take.name)
    print(f"cleaned={len(takes)} trimmed={sum(t.stem in END_AT for t in takes)}")
    return 0 if len(takes) == 47 else 1


if __name__ == "__main__":
    raise SystemExit(main())
