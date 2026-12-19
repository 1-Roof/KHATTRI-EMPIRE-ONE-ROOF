#!/usr/bin/env python3
"""Fetch the ACTUAL published video file for a library row.

Owner §12 (2026-12-19): "Title, description, views ya retention ko actual
video/audio review ka substitute mat banao." The auto-unlist lane therefore
may only classify content after `scripts/published_content_review.py`
review_media() has looked at the real video/audio — which needs the real
file. This module supplies it.

Free toolchain only (yt-dlp — public-domain software, no paid API, no
charges; downloads ONLY the empire's own already-published videos whose ids
come from the analytics rows). Nothing else is ever fetched.

Fail-safe contract (all enforced here):
  * An invalid/missing video id returns None — never guessed, never built
    into a URL blindly.
  * Any tool/network/size failure returns None. A row without a source file
    stays UNVERIFIED and is never touched by the unlist lane.
  * Downloads are capped (format <= 480p, max file size) so free CI runners
    are never flooded; runtimes live under runtime/library-media/ (gitignored
    scratch, never committed, never uploaded).
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEST = ROOT / "runtime" / "library-media"
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{6,20}\Z")
MAX_FILE_BYTES = 300 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 180
# <=480p review copy is plenty for the static/slideshow + audio gate.
FORMAT_SELECTOR = "b[height<=480]/bv*[height<=480]+ba/b"


def fetch_source(video_id: str, dest_dir: Path = DEFAULT_DEST) -> str | None:
    """Return a local path to the real video, or None when unavailable."""
    vid = str(video_id or "").strip()
    if not VIDEO_ID_RE.fullmatch(vid):
        return None
    binary = shutil.which("yt-dlp")
    if not binary:
        return None  # degraded: caller treats row as UNVERIFIED
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    out_tmpl = str(dest_dir / f"{vid}.%(ext)s")
    cmd = [
        binary,
        "--no-playlist",
        "--no-progress",
        "--quiet",
        "--no-warnings",
        "--max-filesize", str(MAX_FILE_BYTES),
        "--socket-timeout", "20",
        "-f", FORMAT_SELECTOR,
        "-o", out_tmpl,
        f"https://www.youtube.com/watch?v={vid}",
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=FETCH_TIMEOUT_SECONDS)
    except (subprocess.SubprocessError, OSError):
        return None
    # Exact expected name first (mp4/mkv/webm), else newest match for the id.
    for ext in ("mp4", "mkv", "webm", "m4v"):
        candidate = dest_dir / f"{vid}.{ext}"
        if candidate.is_file() and candidate.stat().st_size > 0:
            return str(candidate)
    matches = sorted(dest_dir.glob(f"{vid}.*"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    for candidate in matches:
        if candidate.is_file() and candidate.stat().st_size > 0:
            return str(candidate)
    return None
