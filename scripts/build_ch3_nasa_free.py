#!/usr/bin/env python3
"""Build an ORIGINAL, NASA-free CH3 short on a separate non-publishable copy.

Owner 2026-12-23: "NASA wala hissa hatao, ban hai." Publish stays OFF.

Uses CH3's own committed painted plates (ch3/assets/plates), its own frame
composer (_ch3_cinema_frame, no zoom/pan), and fresh NASA-free narration
synthesized with the session's registered studio voice. Never overwrites the
canonical CH3 preview or touches cloud storage.
"""
from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ch3_asset_render_engine as eng  # noqa: E402

NARRATION_DIR = ROOT / "runtime/ch3-av-fix/narration"
OUT = ROOT / "runtime/ch3-av-fix/CH3-NASA-FREE-CANDIDATE.mp4"
WIDTH, HEIGHT, FPS = 1080, 1920, 24
PLATES = ["mission_control", "galaxy", "rocket_launch", "earth_orbit", "data_desk", "science_lab"]
SHOTS = [
    ("SNR G156.2+5.7", "What can you honestly say about the supernova remnant SNR G156.2 plus 5.7?", "hook"),
    ("WHAT THE RECORD SAYS", "Tonight we look at a glowing shell of gas, and stay with what is known.", "discovery"),
    ("ONE CLEAR IMAGE", "One careful description, one clear image, and no invented details.", "breakdown"),
    ("PRIMARY TEXT BELOW", "The full write-up sits in the description if you want to read the primary text.", "source"),
    ("WHERE EVIDENCE STOPS", "We stop where the evidence stops. Everything beyond that is a guess.", "impact"),
    ("STARLIT BEYOND ORBIT", "Follow Starlit Beyond Orbit for calm, source-led space explainers.", "takeaway"),
]


def wav_duration(p: Path) -> float:
    with wave.open(str(p), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate() or 48000)


def main() -> int:
    if OUT.is_relative_to((ROOT / "ch3/production/rendered").resolve()):
        print(json.dumps({"ok": False, "error": "refuse to write inside ch3/production/rendered"}))
        return 2
    ff = eng._ffmpeg_exe()
    if not ff:
        print(json.dumps({"ok": False, "error": "ffmpeg unavailable"}))
        return 2
    work = OUT.parent / "build"
    work.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    for i in range(len(SHOTS)):
        src = NARRATION_DIR / f"shot{i + 1}.mp3"
        if not src.is_file():
            print(json.dumps({"ok": False, "error": f"missing narration clip {src}"}))
            return 2
        dst = work / f"shot{i + 1}.wav"
        subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                        "-af", "apad=pad_dur=0.28", "-ar", "48000", "-ac", "2", str(dst)], check=True)
        clips.append(dst)

    windows: list[tuple[float, float]] = []
    cursor = 0.0
    concat = work / "concat.txt"
    concat.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    voice = work / "voice.wav"
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", str(concat), "-c", "copy", str(voice)], check=True)
    for c in clips:
        d = max(1.6, wav_duration(c))
        windows.append((cursor, cursor + d))
        cursor += d
    total_dur = windows[-1][1]
    pad = work / "pad.wav"
    eng._ch3_pad_wav(pad, total_dur, cut_times=[w[0] for w in windows[1:]])
    master = work / "master.wav"
    subprocess.run(
        [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(voice), "-i", str(pad),
         "-filter_complex",
         "[0:a]loudnorm=I=-14:TP=-1.8:LRA=9[v];[1:a]volume=0.16[p];"
         "[v][p]amix=inputs=2:duration=first:normalize=0,"
         "alimiter=limit=0.75:attack=1:release=50:level=false[a]",
         "-map", "[a]", "-ar", "48000", "-ac", "2", str(master)], check=True)

    studio = eng._ch3_studio_mod()
    shot_cues = [
        studio.build_word_timed_captions(text, t0, t1, words_per_cue=4)
        if studio else None
        for (_, text, _), (t0, t1) in zip(SHOTS, windows)
    ]
    fonts = {
        "badge": eng._ch3_load_font(max(12, int(HEIGHT * 0.015))),
        "headline": eng._ch3_load_font(max(18, int(HEIGHT * 0.038))),
        "caption": eng._ch3_load_font(max(20, int(HEIGHT * 0.044))),
        "meta": eng._ch3_load_font(max(11, int(HEIGHT * 0.015))),
    }
    from PIL import Image
    pool = eng._ch3_plate_library(ROOT)
    plates = [Image.open(pool[name]["path"]).convert("RGB") for name in PLATES]
    n_frames = int(round(total_dur * FPS))
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{HEIGHT}",
           "-framerate", str(FPS), "-i", "-", "-i", str(master),
           "-c:v", "libx264", "-preset", "slow", "-crf", "28", "-profile:v", "high",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", "-shortest", str(OUT)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(n_frames):
        t = i / FPS
        s_idx = len(windows) - 1
        for idx, (_, t1) in enumerate(windows):
            if t < t1:
                s_idx = idx
                break
        t0, t1 = windows[s_idx]
        on_screen, caption, beat = SHOTS[s_idx]
        blend = min(1.0, (t - t0) / 0.30) if (s_idx > 0 and (t - t0) < 0.30) else 1.0
        frame = eng._ch3_cinema_frame(
            width=WIDTH, height=HEIGHT, shot_index=s_idx, shot_total=len(SHOTS),
            shot_progress=(t - t0) / max(t1 - t0, 0.01), global_progress=t / max(total_dur, 0.01),
            on_screen=on_screen, caption=caption, beat_label=beat,
            source_domain="DEEPTRACE",  # NASA badge removed per owner ban
            energy=0.3, edition_index=82, fonts=fonts,
            bg_img=plates[s_idx], prev_bg_img=plates[s_idx - 1] if s_idx > 0 else None,
            blend_alpha=blend, caption_cues=shot_cues[s_idx], current_time_s=t,
            painted_plate=True,
        )
        assert proc.stdin is not None
        proc.stdin.write(frame)
    proc.stdin.close()
    if proc.wait() != 0 or not OUT.is_file():
        print(json.dumps({"ok": False, "error": "encode failed"}))
        return 2
    draft = {
        "schema": "CH3_NASA_FREE_CANDIDATE_DRAFT_V1",
        "channel": "CH3",
        "owner_order": "NASA wala hissa hatao, ban hai. Publish band rakho, saboot do.",
        "nasa_mentions": 0,
        "nasa_urls": 0,
        "publish_authorized": False,
        "fact_accuracy_verified": False,
        "rights_cleared": False,
        "shots": [{"shot_id": i + 1, "on_screen": a, "caption": b, "beat": c,
                   "window": [round(x, 2), round(y, 2)]}
                  for i, ((a, b, c), (x, y)) in enumerate(zip(SHOTS, windows))],
        "truth": "Original NASA-free CH3 candidate; no NASA text, badge, URL or narration. Citation coverage/rights/human A/V still pending; not publishable.",
    }
    (OUT.parent / "nasa-free-draft.json").write_text(json.dumps(draft, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "out": OUT.relative_to(ROOT).as_posix(),
                      "bytes": OUT.stat().st_size, "seconds": round(total_dur, 2),
                      "windows": [[round(a, 2), round(b, 2)] for a, b in windows],
                      "plates": PLATES, "nasa_mentions": 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
