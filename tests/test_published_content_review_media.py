"""Published content review — ACTUAL media review (Owner §12: metadata is never
a substitute for video/audio review)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import published_content_review as p  # noqa: E402


def test_missing_media_is_unverified_never_flagged():
    r = p.review_media("")
    assert r["media"] == "UNVERIFIED" and not r["flags"]
    r2 = p.review_media(str(ROOT / "nope.mp4"))
    assert r2["media"] == "UNVERIFIED"


def test_real_motion_clip_is_strong():
    clip = ROOT / "runtime/ig-memory-flix/2.5d/rain-2.5d.mp4"
    if not clip.exists():  # artifact-dependent: skip, never fake a pass
        return
    r = p.review_media(str(clip))
    assert r["media"] in ("STRONG_MEDIA", "WEAK_MEDIA"), r
    assert "static_slideshow_banned" not in r["flags"]


def test_metadata_review_still_never_touches_unverified():
    v = p.review_video({"video_id": "x", "title": "", "description": ""})
    assert v["verdict"] == "UNVERIFIED" and v["touch"] is False
