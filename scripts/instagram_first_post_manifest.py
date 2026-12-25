#!/usr/bin/env python3
"""Bind Instagram's first-post manifest to the render it describes.

`instagram/production/first-post-manifest.json` is the record a reviewer reads
before anything ships. It carried a duration and a caption but no hash, no frame
rate, no size -- so it could describe any cut of the reel and still look true.
On 2026-12-25 the tracked render changed (30 fps -> native 60 fps engine) while
the manifest kept saying `duration_seconds: 19.5` with nothing to check it
against.

This script measures the real file and writes those measurements into the
manifest, and `--check` fails when the manifest and the artifact disagree. It
never renders, publishes, uploads, or calls a network service.

  python3 scripts/instagram_first_post_manifest.py --write   # measure + rewrite
  python3 scripts/instagram_first_post_manifest.py --check   # fail if unbound
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "instagram" / "production" / "first-post-manifest.json"
DRAFT = ROOT / "instagram" / "production" / "drafts" / "IG-DAILY-LATEST.json"
SCHEMA = "INSTAGRAM_FIRST_POST_MANIFEST_V1"
GENERATOR = "instagram_first_post_manifest_v1"
DURATION_TOLERANCE = 0.15


def _ffmpeg() -> str | None:
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def measure(video: Path, ffmpeg: str | None = None) -> dict[str, Any]:
    """Real numbers for one file: hash, bytes, frame rate, duration, streams."""
    video = Path(video)
    if not video.is_file() or video.stat().st_size == 0:
        raise ValueError(f"artifact missing: {video}")
    ffmpeg = ffmpeg or _ffmpeg()
    if not ffmpeg:
        raise ValueError("ffmpeg unavailable")
    text = subprocess.run([ffmpeg, "-i", str(video)], capture_output=True, text=True).stderr
    fps_match = re.search(r"(\d+(?:\.\d+)?) fps", text)
    clock = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", text)
    size = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", text)
    if not fps_match or not clock:
        raise ValueError("artifact not decodable")
    seconds = int(clock.group(1)) * 3600 + int(clock.group(2)) * 60 + float(clock.group(3))
    fps = float(fps_match.group(1))
    stats = video.stat()
    return {
        "video_path": str(video.relative_to(ROOT) if video.is_relative_to(ROOT) else video),
        "video_sha256": sha256_file(video),
        "video_bytes": stats.st_size,
        "duration_seconds": round(seconds, 2),
        "fps": fps,
        "width": int(size.group(1)) if size else None,
        "height": int(size.group(2)) if size else None,
        "has_audio": "Audio:" in text,
        "frame_count_derived": round(seconds * fps),
        "measured_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def draft_fields(draft_path: Path = DRAFT) -> dict[str, Any]:
    try:
        draft = json.loads(Path(draft_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        "post_id": draft.get("slot_id"),
        "produced_by": draft.get("generated_by"),
        "caption": draft.get("caption"),
        "disclosed_as_ai": draft.get("disclosed_as_ai"),
        "identity_bound": draft.get("identity_bound"),
        "brand": draft.get("studio_brand"),
        "title": draft.get("title"),
        "source_draft": str(Path(draft_path).relative_to(ROOT)
                            if Path(draft_path).is_relative_to(ROOT) else draft_path),
    }


def build(video: Path, draft_path: Path = DRAFT, previous: dict | None = None) -> dict:
    measured = measure(video)
    fields = draft_fields(draft_path)
    manifest = {
        "schema": SCHEMA,
        "generator": GENERATOR,
        **(previous or {}),
        **fields,
        **measured,
        "qc_state": (previous or {}).get("qc_state", "unchecked"),
        "qc_failures": (previous or {}).get("qc_failures", []),
        "authorizes_publish": False,
    }
    # post_id/duration etc. must come from the artifact and draft, never the old file
    if not manifest.get("post_id"):
        manifest["post_id"] = "IG-DAILY-LATEST"
    return manifest


def check(manifest_path: Path = MANIFEST, video: Path | None = None) -> dict:
    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "failures": [f"manifest unreadable: {type(exc).__name__}"],
                "authorizes_publish": False}
    failures: list[str] = []
    if manifest.get("schema") != SCHEMA:
        failures.append(f"unexpected schema: {manifest.get('schema')}")
    target = Path(video) if video else ROOT / str(manifest.get("video_path") or "")
    try:
        measured = measure(target)
    except (ValueError, OSError) as exc:
        return {"ok": False, "failures": [f"artifact unmeasurable: {exc}"],
                "manifest": str(manifest_path), "authorizes_publish": False}

    if manifest.get("video_sha256") != measured["video_sha256"]:
        failures.append("video_sha256 does not match the artifact "
                        f"({str(manifest.get('video_sha256'))[:12]} vs {measured['video_sha256'][:12]})")
    if manifest.get("video_bytes") is not None and manifest["video_bytes"] != measured["video_bytes"]:
        failures.append(f"video_bytes: {manifest['video_bytes']} vs {measured['video_bytes']}")
    duration = manifest.get("duration_seconds")
    if not isinstance(duration, (int, float)):
        failures.append("duration_seconds missing")
    elif abs(float(duration) - measured["duration_seconds"]) > DURATION_TOLERANCE:
        failures.append(f"duration_seconds: {duration} vs {measured['duration_seconds']}")
    fps = manifest.get("fps")
    if not isinstance(fps, (int, float)):
        failures.append("fps missing")
    elif abs(float(fps) - measured["fps"]) > 0.05:
        failures.append(f"fps: {fps} vs {measured['fps']}")
    if manifest.get("disclosed_as_ai") is not True:
        failures.append("disclosed_as_ai must be true")
    if not str(manifest.get("caption") or "").strip():
        failures.append("caption missing")
    return {
        "ok": not failures,
        "failures": failures,
        "manifest": str(Path(manifest_path).relative_to(ROOT)
                        if Path(manifest_path).is_relative_to(ROOT) else manifest_path),
        "artifact": measured,
        "bound": manifest.get("video_sha256") == measured["video_sha256"],
        "authorizes_publish": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", type=Path, default=MANIFEST)
    ap.add_argument("--video", type=Path, default=None)
    ap.add_argument("--draft", type=Path, default=DRAFT)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="measure and rewrite the manifest")
    mode.add_argument("--check", action="store_true", help="fail when the manifest is unbound")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args(argv)

    if args.write:
        try:
            previous = json.loads(args.manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
        target = args.video or ROOT / str(previous.get("video_path") or "instagram/production/rendered/IG-DAILY-LATEST.mp4")
        try:
            manifest = build(target, args.draft, previous)
        except (ValueError, OSError) as exc:
            print(json.dumps({"ok": False, "reason": str(exc)}))
            return 2
        args.manifest.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n",
                                 encoding="utf-8")
        report = {"ok": True, "written": str(args.manifest), "artifact": {
            key: manifest[key] for key in ("video_sha256", "video_bytes", "duration_seconds", "fps")
        }, "authorizes_publish": False}
    else:
        report = check(args.manifest, args.video)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
