#!/usr/bin/env python3
"""Real A/V review agent: full decode + dense visual sheets + full audio spectrogram.

Built for the owner's 'A/V agent asal mein banao, dekh-sun check ke liye' order.
Uses a real ffmpeg decoder (system ffmpeg or imageio-ffmpeg from PyPI) and reuses
scripts/av_full_video_review_gate.py's machine checks and five-view contract.

What it genuinely does:
  * decodes the ENTIRE video+audio stream once, not a head-only sample;
  * extracts >=324px evenly spaced frames across FULL duration into viewable sheets;
  * decodes the ENTIRE audio track to PCM, measures silence/peaks/energy spans,
    and renders a viewable waveform + spectrogram image;
  * writes a SHA-256-bound evidence bundle and a five-view review template.

HARD FAIL-CLOSED LIMIT: machine decode, contact sheets and spectrograms are
evidence for a reviewer, NEVER a substitute for watching the full continuous
video and listening to the full audio. The agent never emits a review PASS.

Usage:
  python3 scripts/av_review_agent.py VIDEO --lane ch3 --out runtime/av-review/NAME
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import av_full_video_review_gate as gate  # noqa: E402

try:
    from PIL import Image, ImageDraw
    import numpy as np
except ImportError as exc:  # pragma: no cover - dependency guard
    print(json.dumps({"ok": False, "error": "missing deps: " + str(exc),
                      "install": "python3 -m pip install --target /tmp/av_agent_deps imageio-ffmpeg Pillow numpy"}))
    raise SystemExit(2)


def ffmpeg_exe() -> str:
    try:
        return gate._ffmpeg()
    except Exception as exc:
        raise RuntimeError("no real ffmpeg decoder available (install imageio-ffmpeg)") from exc


def _display_path(path: Path) -> str:
    """Repo-relative display path when possible; absolute otherwise.

    --out may legally point outside the repo (CI temp dirs); recording the
    evidence must never crash because of where the caller put the sheets.
    """
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run(cmd: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)


def dense_sheets(ff: str, video: Path, out: Path, seconds: float, frames: int, cell: int) -> tuple[list[dict], list[dict]]:
    """Single full-decode pass -> evenly spaced viewable frames -> 4-column sheets."""
    tmp = Path(tempfile.mkdtemp(prefix="av-agent-frames-"))
    rate = max(frames / max(seconds, 0.1), 0.1)
    r = run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
             "-map", "0:v:0", "-vf", f"fps={rate:.6f},scale={cell}:-2",
             "-fps_mode", "passthrough", str(tmp / "f%04d.png")])
    if r.returncode != 0:
        raise RuntimeError("full video frame decode failed: " + r.stderr.strip()[-400:])
    files = sorted(tmp.glob("f*.png"))
    if not files:
        raise RuntimeError("zero frames decoded")
    step = seconds / max(len(files), 1)
    cols, per_sheet = 4, 16
    sheets: list[dict] = []
    prev_rgb: np.ndarray | None = None
    changes: list[dict] = []
    for s in range(math.ceil(len(files) / per_sheet)):
        chunk = files[s * per_sheet:(s + 1) * per_sheet]
        im0 = Image.open(chunk[0]).convert("RGB")
        w, h = im0.size
        sheet = Image.new("RGB", (cols * w, 4 * (h + 20)), (14, 14, 18))
        draw = ImageDraw.Draw(sheet)
        for j, p in enumerate(chunk):
            idx = s * per_sheet + j
            ts = idx * step
            im = Image.open(p).convert("RGB")
            arr = np.asarray(im, dtype=np.float32)
            if prev_rgb is not None:
                diff = float(np.mean(np.abs(arr - prev_rgb)))
                if diff > 12.0:
                    changes.append({"t_seconds": round(ts, 2), "mean_abs_rgb_delta": round(diff, 2)})
            prev_rgb = arr
            x, y = (j % cols) * w, (j // cols) * (h + 20)
            sheet.paste(im, (x, y + 20))
            draw.text((x + 4, y + 3), f"t={ts:.2f}s  frame#{idx}", fill=(240, 240, 240))
        sheet_path = out / f"visual-sheet-{s + 1}.jpg"
        sheet.save(sheet_path, quality=88)
        sheets.append({"path": _display_path(sheet_path), "sha256": sha256(sheet_path),
                       "frames": len(chunk), "cell_px": [w, h]})
    shutil.rmtree(tmp, ignore_errors=True)
    return sheets, changes


def audio_evidence(ff: str, video: Path, out: Path, has_audio: bool) -> dict | None:
    """Full-length audio decode -> PCM envelope + viewable waveform/spectrogram PNG."""
    if not has_audio:
        return None
    r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", str(video),
                        "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                       capture_output=True, timeout=900)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("full audio decode failed: " + r.stderr.decode(errors="replace")[-400:])
    pcm = np.frombuffer(r.stdout, dtype="<f4")
    sr = 8000
    dur = len(pcm) / sr
    win = 800  # 0.1s
    n = len(pcm) // win
    if n < 1:
        raise RuntimeError("audio too short to analyse")
    blocks = pcm[: n * win].reshape(n, win)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-12)
    peak_db = 20 * math.log10(float(np.max(np.abs(pcm))) + 1e-12)
    active = db > -45.0
    spans: list[list[float]] = []
    start: int | None = None
    for i, flag in enumerate(active):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            spans.append([round(start * 0.1, 2), round(i * 0.1, 2)])
            start = None
    if start is not None:
        spans.append([round(start * 0.1, 2), round(dur, 2)])

    # Waveform + narrow-band spectrogram (256-point FFT per 0.1s block)
    spec = np.abs(np.fft.rfft(blocks * np.hanning(win), axis=1))
    spec_db = 20 * np.log10(spec + 1e-8)
    spec_img = np.clip((spec_db + 80.0) / 70.0, 0, 1)
    W, H = 900, 320
    chart = Image.new("RGB", (W, H), (12, 14, 22))
    dr = ImageDraw.Draw(chart)
    wave_top = 20
    for x in range(W):
        i = min(n - 1, int(x * n / W))
        amp = min(1.0, float(np.max(np.abs(blocks[i]))))
        y = wave_top + 65 - amp * 60
        dr.line([(x, wave_top), (x, wave_top + 130)], fill=(30, 36, 48))
        dr.line([(x, y), (x, wave_top + 130 - (y - wave_top))], fill=(120, 225, 255))
    # spectrogram below, low->high frequency top->bottom
    small = Image.fromarray((spec_img[:, ::2].T * 255).astype(np.uint8)).resize((W, 130))
    small = small.convert("RGB")
    chart.paste(small, (0, 165))
    dr.text((6, 3), f"FULL AUDIO {dur:.2f}s | peak {peak_db:.1f} dBFS | 8kHz mono decode", fill=(245, 245, 245))
    dr.text((6, 150), "spectrogram (0-4kHz; time left->right = full duration)", fill=(210, 210, 210))
    dr.line([(0, wave_top + 130), (W, wave_top + 130)], fill=(90, 90, 90))
    img_path = out / "audio-full-evidence.png"
    chart.save(img_path)
    return {"path": _display_path(img_path), "sha256": sha256(img_path),
            "decoded_seconds": round(dur, 2), "peak_dbfs": round(peak_db, 2),
            "active_audio_spans": spans,
            "human_listening_status": "REQUIRED_UNVERIFIED"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video", help="video file to decode and inspect")
    ap.add_argument("--lane", choices=list(gate.LANES), required=True)
    ap.add_argument("--out", required=True, help="output dir for viewable sheets and evidence")
    ap.add_argument("--frames", type=int, default=56, help="target sampled frames (start-to-end)")
    ap.add_argument("--cell", type=int, default=324, help="cell width px (mandate >=324)")
    a = ap.parse_args()
    video, out = Path(a.video).resolve(), Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if a.cell < 324 or a.frames < 28:
        print(json.dumps({"ok": False, "error": "sheet below mandate (324px / 28 frames)"}))
        return 2
    if not video.is_file():
        print(json.dumps({"ok": False, "error": "video missing: " + str(video)}))
        return 2
    ff = ffmpeg_exe()
    try:
        m = gate.measure(video)
        mfail = gate.machine_failures(m, a.lane)
        sheets, changes = dense_sheets(ff, video, out, m["seconds"], a.frames, a.cell)
        audio = audio_evidence(ff, video, out, m["has_audio"])
    except (RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 2

    vsha = gate.sha256_file(video)
    evidence = {
        "schema": "ONE_ROOF_REAL_AV_AGENT_EVIDENCE_V1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "video": _display_path(video),
        "video_sha256": vsha,
        "lane": a.lane,
        "ffmpeg": ff,
        "full_decode_measure": m,
        "machine_gate_failures": mfail,
        "visual_sheets": sheets,
        "visual_change_events": changes,
        "audio_full_evidence": audio,
        "five_view_review_template": {
            "video_sha256": vsha,
            "views": {v: {"status": "PENDING", "finding": "", "evidence_reference": ""} for v in gate.VIEWS},
        },
        "status": "DECODED_AND_EVIDENCE_READY_REVIEW_PENDING",
        "publish_authorized": False,
        "truth": "Proves full stream decode, viewable start-to-end sheets and full audio spectrogram exist for this exact SHA-256. Machine evidence is NOT full continuous watching/listening; the five-view review and human full-A/V check remain PENDING and gate.machine_failures must be empty for a lane pass.",
    }
    ev_path = out / "evidence.json"
    ev_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"ok": not mfail, "video_sha256": vsha, "seconds": m["seconds"],
                      "machine_failures": mfail, "sheets": [s["path"] for s in sheets],
                      "audio": audio["path"] if audio else None, "evidence": _display_path(ev_path)}, indent=2))
    return 1 if mfail else 0


if __name__ == "__main__":
    sys.exit(main())
