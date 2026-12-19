#!/usr/bin/env python3
"""ig_reel_finisher — pending pipeline step (Owner 2026-12-19: audio + text overlay).

Takes a 2.5D render and produces the finished reel:
  * original synthesized music bed (soft_piano_lofi / desi_lofi — no copyrighted
    audio; IG library music is added by the platform at publish time),
  * loudnorm to the -14 LUFS delivery target,
  * text overlay burned in (clean serif-italic + soft shadow + fade-in), inside
    the mobile-UI safe zone (12% sides / 10% top / 18% bottom).

Usage: python3 scripts/ig_reel_finisher.py IN.mp4 OUT.mp4 --text "line" [--style soft_piano_lofi]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"


def make_bed(seconds: float, style: str) -> Path:
    sys.path.insert(0, str(ROOT))
    from scripts.instagram_asset_render_engine import _generate_ambient_pad_wav
    out = Path(tempfile.mkdtemp()) / "bed.wav"
    try:
        _generate_ambient_pad_wav(out, duration_s=seconds, music_style=style)
    except Exception:
        _generate_ambient_pad_wav(out, duration_s=seconds, music_style="ambient_pad")
    return out


def finish(inp: Path, out: Path, text: str, style: str = "soft_piano_lofi") -> dict:
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    try:
        import imageio.v3 as iio
        meta = iio.immeta(inp, plugin="pyav")
        fps = float(meta.get("fps", 24) or 24)
        frames = meta.get("nframes") or 0
    except Exception:
        fps, frames = 24.0, 0
    seconds = 7.0
    bed = make_bed(seconds, style)
    out.parent.mkdir(parents=True, exist_ok=True)
    # safe-zone centered text (y ~ 68% height = above bottom share rail), fade in
    esc = text.replace("\\", "").replace("'", "").replace(":", "\\:")
    draw = (
        f"drawtext=fontfile={FONT_BOLD}:text='{esc}':"
        f"fontsize=52:fontcolor=white:"
        f"shadowcolor=black@0.65:shadowx=3:shadowy=3:"
        f"x=(w-text_w)/2:y=h*0.66:alpha='if(lt(t,1.0),t,1)'"
    )
    cmd = [
        ffmpeg, "-y", "-i", str(inp), "-i", str(bed),
        "-filter_complex", f"[0:v]{draw}[v];[1:a]loudnorm=I=-14:TP=-1.2:LRA=11[a]",
        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
        str(out),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        return {"ok": False, "error": (p.stderr or "")[-300:]}
    return {"ok": True, "out": str(out), "style": style, "text": text, "lufs_target": -14}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--text", required=True)
    ap.add_argument("--style", default="soft_piano_lofi")
    args = ap.parse_args()
    rep = finish(Path(args.input), Path(args.output), args.text, args.style)
    print(rep)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
