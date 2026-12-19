"""Published content review (2026-12-19) - content-bar judgment on the library.

Owner rule: "Purani ghatiya videos ko age ya views se nahi, actual content aur
quality se judge karo" and the unlist decision needs review-confirmed ghatiya.
The unlist quorum judges measured performance; this module is the CONTENT side
of that confirmation: every published video's metadata is reviewed against the
existing content bars (title policy, curiosity hook, no fear-bait, disclosure,
description quality) and gets a content verdict.

Pure text analysis on the analytics rows - zero network. A quorum may combine
this verdict with its performance checks; a video must fail BOTH to be
confirmed ghatiya. Unverified rows (no metadata) are NEVER flagged.
"""
from __future__ import annotations

import re
from typing import Any

# Content bars kept as transparent lists here (same vocabulary the content
# safety checks use for production gates).
FEAR_BAIT = ("you will never", "stop watching", "terrifying", "scary truth",
             "shocking secret", "before you die", "dangerous")
HOOK_WORDS = ("why", "how", "secret", "truth", "never", "nobody", "hidden",
              "trap", "lie", "brain", "mind", "memory", "silent", "unseen")
MIN_DESCRIPTION_CHARS = 40


def review_media(path: str) -> dict[str, Any]:
    """ACTUAL media review (Owner §12 2026-12-19: title/views are NOT a
    substitute for video/audio review). Zero network, free tools only.

    * slideshow/static detection: consecutive sampled frames must differ
      (mean abs diff > 1.2) — a still-with-effects clip is banned content;
    * audio: runs the audio-intelligibility gate (speech band, level range,
      ducking) on the real audio stream when present.
    Missing/unreadable media -> UNVERIFIED (never flagged).
    """
    import os
    import subprocess
    import tempfile

    if not path or not os.path.exists(path):
        return {"media": "UNVERIFIED", "reason": "no_source_file", "flags": []}
    flags: list[str] = []
    try:
        import imageio_ffmpeg
        import numpy as np
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        tmp = tempfile.mkdtemp()
        subprocess.run([ffmpeg, "-y", "-i", path, "-vf", "fps=1,scale=160:284",
                        f"{tmp}/f_%02d.png"], capture_output=True, timeout=120)
        frames = sorted(os.listdir(tmp))
        diffs = []
        prev = None
        for fn in frames[:6]:
            from PIL import Image
            arr = np.asarray(Image.open(os.path.join(tmp, fn)).convert("L")).astype(np.float32)
            if prev is not None:
                diffs.append(float(np.abs(arr - prev).mean()))
            prev = arr
        if len(diffs) >= 2 and max(diffs) < 1.2:
            flags.append("static_slideshow_banned")
        # audio review via the tier-bar gate
        try:
            sys_path_scripts = os.path.join(os.path.dirname(__file__))
            import sys
            if sys_path_scripts not in sys.path:
                sys.path.insert(0, sys_path_scripts)
            import audio_intelligibility_gate as aig
            wav = os.path.join(tmp, "a.wav")
            r = subprocess.run([ffmpeg, "-y", "-i", path, "-vn", "-ac", "1",
                                "-ar", "16000", wav], capture_output=True, timeout=120)
            if r.returncode == 0 and os.path.exists(wav):
                rep = aig.evaluate(__import__("pathlib").Path(wav),
                               music_only=str(path).find("series") >= 0)
                if not rep.get("ok"):
                    flags.extend(f"audio:{f}" for f in rep.get("failures", [])[:2])
        except Exception:  # noqa: BLE001 — audio review failure must not flag content
            flags.append("audio_review_unavailable")
    except Exception:  # noqa: BLE001
        return {"media": "UNVERIFIED", "reason": "media_probe_failed", "flags": []}
    verdict = "GHATIYA_MEDIA" if any(f.startswith("static_slideshow") or f.startswith("audio:speech") for f in flags) else ("WEAK_MEDIA" if flags else "STRONG_MEDIA")
    return {"media": verdict, "flags": flags}


def review_title(title: str) -> dict[str, Any]:
    t = str(title or "").strip()
    if not t:
        return {"ok": False, "verdict": "UNVERIFIED", "reason": "no_title"}
    lowered = t.lower()
    flags = []
    if any(p in lowered for p in FEAR_BAIT):
        flags.append("fear_bait")
    words = [w for w in re.findall(r"[a-z0-9']+", lowered) if len(w) > 2]
    hook = any(w in HOOK_WORDS for w in words)
    if not hook:
        flags.append("no_curiosity_hook")
    if len(t) > 70:
        flags.append("title_too_long")
    if flags:
        verdict = "GHATIYA_CONTENT" if ("fear_bait" in flags or len(flags) >= 2) else "WEAK"
    else:
        verdict = "STRONG"
    return {"ok": True, "verdict": verdict, "flags": flags, "hook_word": hook}


def review_video(video: dict[str, Any]) -> dict[str, Any]:
    """Content review of one library row. No metadata -> UNVERIFIED (never flag)."""
    title = str(video.get("title") or "")
    desc = str(video.get("description") or "")
    if not title:
        return {"video_id": str(video.get("video_id") or ""),
                "verdict": "UNVERIFIED", "reason": "no_metadata",
                "touch": False}
    t = review_title(title)
    flags = list(t.get("flags") or [])
    if desc and len(desc) < MIN_DESCRIPTION_CHARS:
        flags.append("thin_description")
    # ACTUAL media review when the source file is available (Owner §12:
    # metadata is never a substitute for video/audio review).
    media = review_media(str(video.get("source_path") or ""))
    if media.get("flags"):
        flags.extend(media["flags"])
    if media.get("media") == "GHATIYA_MEDIA":
        verdict = "GHATIYA_CONTENT"
        return {"video_id": str(video.get("video_id") or ""), "title": title[:80],
                "verdict": verdict, "flags": flags, "media": media.get("media"),
                "touch": True}
    if t["verdict"] == "GHATIYA_CONTENT" or ("thin_description" in flags and t["verdict"] == "WEAK"):
        verdict = "GHATIYA_CONTENT"
    elif flags:
        verdict = "WEAK"
    else:
        verdict = "STRONG"
    return {
        "video_id": str(video.get("video_id") or ""),
        "title": title[:80],
        "verdict": verdict,
        "flags": flags,
        # The touch rule the owner set: only review-confirmed ghatiya may be
        # acted on; good and unverified stay untouched.
        "touch": verdict == "GHATIYA_CONTENT",
    }


def review_library(rows: list[dict[str, Any]]) -> dict[str, Any]:
    reviews = [review_video(r) for r in rows if isinstance(r, dict)]
    counts: dict[str, int] = {}
    for r in reviews:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    return {
        "schema": "PUBLISHED_CONTENT_REVIEW_V1",
        "reviewed": len(reviews),
        "counts": counts,
        "confirmed_ghatiya": [r["video_id"] for r in reviews if r["touch"]],
        "never_touch_unverified": True,
        "reviews": reviews,
    }
