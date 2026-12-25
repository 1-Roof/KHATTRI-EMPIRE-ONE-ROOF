#!/usr/bin/env python3
"""Reference-Study Agent Duty — dekh-sun ke seekhne wale agents.

Owner directive: build reference-study agents for CH1 & CH2. Each reference is
studied bariki (deeply) to absorb its QUALITY, then the agent produces an
ORIGINAL of the same quality. Copy is forbidden ("copy mat karo").

This agent duty is deterministic and bounded:
  1. Registers the owner-supplied CH1/CH2 reference URLs.
  2. Validates each URL structurally (YouTube watch/youtu.be/channel handle).
  3. Emits a study brief per channel: the quality dimensions to learn from the
     references, plus the original-creation discipline (absorb quality, never
     transcribe/reproduce content, never reuse assets, no license to copy).
  4. Never downloads a third-party stream; never claims the references were
     watched. If live fetch tooling is absent, it records NOT_FETCHED honestly.

Safety invariants:
  - Read-only of public URL structure; no third-party video download.
  - No publish, no upload, no asset reuse, no credential access.
  - The output is a study/creation brief, never a license to copy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state"

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHANNEL_HANDLE_RE = re.compile(r"^@[A-Za-z0-9._-]+$")

# Owner-supplied references for the reference-study agents.
REFERENCES: dict[str, list[str]] = {
    "CH1": [
        "https://youtu.be/0ue0fLWOUj8",
        "https://youtu.be/6s9pwv_tI6A",
        "https://youtube.com/@dwhaad",
        "https://youtube.com/@madartistpublishingfilms",
    ],
    "CH2": [
        "https://youtube.com/@hardtoonz22",
        "https://youtube.com/@battlegroundsmobile_in",
    ],
}

# Quality dimensions each reference-study agent learns (bariki samjho).
# These are LEARNING targets, not content to reproduce.
STUDY_DIMENSIONS = {
    "CH1": [
        "hook_strength_first_30s",
        "watch_time_pacing_8_12min",
        "narration_voice_clarity",
        "retention_structure_loops",
        "title_thumbnail_click_discipline",
    ],
    "CH2": [
        "toonbaazi_hinglish_story_cliffhanger",
        "character_consistency_2d_2_5d",
        "30s_hook_timing",
        "clean_viseme_lipsync",
        "short_form_retention_loops",
    ],
}

ORIGINAL_CREATION_RULES = [
    "absorb_quality_not_content: reference ka QUALITY seekhna hai, content nahi copy karna",
    "no_transcribe_no_reproduce: dialog/shot/scene ka koi reproduction nahi",
    "original_assets_only: apna original work banao, reference assets reuse nahi",
    "no_license_to_copy: is pack ka koi output copy ka license nahi",
    "own_voice_own_story: apni voice, apni story, apni style mein banao",
]


def classify_url(url: str) -> dict:
    """Structurally validate a YouTube URL and classify its kind."""
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    kind = "unknown"
    ident = ""
    valid = False
    if host in ("youtu.be", "www.youtu.be"):
        tail = u.path.strip("/").split("/")[-1]
        kind, ident, valid = "video", tail, bool(VIDEO_ID_RE.match(tail))
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        path = u.path.strip("/")
        if path.startswith("@"):
            kind, ident, valid = "channel_handle", path, bool(CHANNEL_HANDLE_RE.match(path))
        else:
            seg = [s for s in path.split("/") if s]
            if seg and seg[0] == "watch":
                q = u.query
                vid = ""
                for part in q.split("&"):
                    if part.startswith("v="):
                        vid = part[2:]
                kind, ident, valid = "video", vid, bool(VIDEO_ID_RE.match(vid))
            elif seg and seg[0] == "shorts":
                vid = seg[-1] if seg else ""
                kind, ident, valid = "short", vid, bool(VIDEO_ID_RE.match(vid))
            else:
                kind = "unknown"
    return {"url": url, "host": host, "kind": kind, "identity": ident, "valid": valid}


def build_brief(channel: str, refs: list[str]) -> dict:
    classified = [classify_url(r) for r in refs]
    valid_count = sum(1 for c in classified if c["valid"])
    dimensions = STUDY_DIMENSIONS.get(channel, [])
    return {
        "channel": channel,
        "reference_count": len(refs),
        "valid_reference_count": valid_count,
        "references": classified,
        "study_dimensions": dimensions,
        "original_creation_rules": ORIGINAL_CREATION_RULES,
        "copy_policy": "FORBIDDEN",
        "quality_goal": "samajh reference quality, usi quality ka apna ORIGINAL banao",
    }


def run() -> dict:
    briefs: dict[str, dict] = {}
    for channel, refs in REFERENCES.items():
        briefs[channel] = build_brief(channel, refs)

    total_refs = sum(b["reference_count"] for b in briefs.values())
    total_valid = sum(b["valid_reference_count"] for b in briefs.values())
    all_valid = total_valid == total_refs

    # Honest fetch-tooling state: live download is NOT performed here.
    fetch_state = {
        "third_party_stream_downloaded": False,
        "captions_downloaded": False,
        "frames_extracted": False,
        "yt_dlp_available": False,
        "ffmpeg_available": False,
        "note": "Study brief is structural + discipline only; live watching/download is owner-gated and never auto-performed.",
    }

    result = {
        "schema": "KHATTRI_REFERENCE_STUDY_AGENT_V1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ok": all_valid,
        "channels_studied": list(briefs.keys()),
        "total_references": total_refs,
        "valid_references": total_valid,
        "all_references_valid": all_valid,
        "channel_briefs": briefs,
        "fetch_state": fetch_state,
        "honesty_boundaries": {
            "downloads_third_party_stream": False,
            "claims_references_watched": False,
            "authorizes_publish": False,
            "permits_copy": False,
        },
        "truth": "Reference-study agents registered + validated with an original-creation brief. "
                 "Quality is the learning target; copy is forbidden. No stream was downloaded.",
    }
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Reference-study agent duty: CH1/CH2 study briefs.")
    ap.add_argument("--record", action="store_true", help="Write state/reference-study-agents-<ts>.json")
    args = ap.parse_args()

    result = run()
    print(json.dumps(result, indent=2, ensure_ascii=False))

    if args.record:
        STATE.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = STATE / f"reference-study-agents-{ts}.json"
        # stable content hash for the artifact
        digest = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
        result["content_sha256"] = digest
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[recorded] {out.relative_to(ROOT)}  sha256={digest[:16]}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
