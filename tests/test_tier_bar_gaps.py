"""Tier-bar gap fills (Owner 2026-12-19): mobile UI safe zones + audio intelligibility."""
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_safe_zone_pass_and_fail(tmp_path):
    import numpy as np
    from PIL import Image
    p = tmp_path / "dp.png"
    Image.fromarray(np.zeros((1080, 1080, 3), dtype=np.uint8)).save(p)
    good = {"asset_paths": [str(p)], "text_boxes": [{"frame": 0, "x": 480, "y": 480, "w": 120, "h": 60}]}
    bad = {"asset_paths": [str(p)], "text_boxes": [{"frame": 0, "x": 0, "y": 0, "w": 200, "h": 60}]}
    sys.path.insert(0, str(ROOT / "scripts"))
    import mobile_ui_safe_zone_gate as g
    assert g.evaluate(good)["ok"] is True
    assert g.evaluate(bad)["ok"] is False  # outside DP circle


def test_safe_zone_vertical_margins(tmp_path):
    import numpy as np
    from PIL import Image
    p = tmp_path / "reel.png"
    Image.fromarray(np.zeros((1920, 1080, 3), dtype=np.uint8)).save(p)
    sys.path.insert(0, str(ROOT / "scripts"))
    import mobile_ui_safe_zone_gate as g
    ok = {"asset_paths": [str(p)], "text_boxes": [{"frame": 0, "x": 150, "y": 300, "w": 600, "h": 120}]}
    bad = {"asset_paths": [str(p)], "text_boxes": [{"frame": 0, "x": 10, "y": 1800, "w": 600, "h": 120}]}
    assert g.evaluate(ok)["ok"] is True
    assert g.evaluate(bad)["ok"] is False  # bottom margin (share rail) violation


def test_audio_intelligibility(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import audio_intelligibility_gate as a

    def write_tone(path, freq, amp=0.2, secs=2, sr=16000):
        import numpy as np
        t = np.arange(int(sr * secs)) / sr
        sig = (amp * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes(sig.tobytes())

    speechish = tmp_path / "speech.wav"   # 1kHz tone = speech band
    write_tone(speechish, 1000)
    r = a.evaluate(speechish)
    assert r["ok"] is True, r

    bassy = tmp_path / "bass.wav"         # 80Hz only = no intelligible speech
    write_tone(bassy, 80)
    r2 = a.evaluate(bassy)
    assert r2["ok"] is False and any("speech_band_weak" in f for f in r2["failures"]), r2
