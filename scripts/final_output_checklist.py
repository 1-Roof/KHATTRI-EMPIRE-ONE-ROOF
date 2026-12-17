#!/usr/bin/env python3
"""The 8-point final output checklist -- every final video, every platform.

Owner direction: "full premium bars/tiers enforced per platform with 8-point
output checklist", and the final-video rules in docs/EMPIRE-DIRECTION.md.
Each point executes against real artifacts (the actual render file, declared
renderer text, the owner publish lock) -- nothing here is a claim or a map:

  1. render_file_measurable      -- file exists, is a real render, probe works
  2. motion_floor_not_slideshow  -- interframe motion above the slideshow floor
  3. scene_diversity_floor       -- scenes actually change across the runtime
  4. picture_floor_new_pictures  -- genuinely new pictures, not one photo pushed
  5. no_ai_mention_or_watermark  -- banned AI text in visible/overlaid surfaces
  6. brand_watermark_approved    -- declared watermark is the approved wordmark
  7. owner_publish_lock_open     -- the owner's per-lane lock authorizes publishing
  8. audio_present_and_measured  -- audio stream exists and is measurable (or
                                    the ASR listen-check matches the narration)

Points 1-4 reuse the one shared media-QC engine (ch2_render_technical_qc) and
the floors CH1's upload gate already enforces; point 5 reuses the canonical
visible-text AI ban; points 7-8 reuse the owner lock and the shared speech
inspection. Fail-closed throughout: an unmeasurable render is refused, never
assumed good. This checklist authorizes nothing by itself -- the owner's
approvals and publishing holds are separate and still apply.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from scripts import owner_publish_lock
    from scripts.visible_text_ai_ban import visible_text_violations
    from scripts.ch1_youtube_publish import (
        MIN_PICTURES_PER_MINUTE_LONG,
        MIN_PICTURES_PER_MINUTE_SHORT,
        SLIDESHOW_MIN_MOTION,
        SLIDESHOW_MIN_SCENE_DIVERSITY,
    )
except ModuleNotFoundError:  # direct `python scripts/final_output_checklist.py`
    import owner_publish_lock  # type: ignore
    from visible_text_ai_ban import visible_text_violations  # type: ignore
    from ch1_youtube_publish import (  # type: ignore
        MIN_PICTURES_PER_MINUTE_LONG,
        MIN_PICTURES_PER_MINUTE_SHORT,
        SLIDESHOW_MIN_MOTION,
        SLIDESHOW_MIN_SCENE_DIVERSITY,
    )

SCHEMA = "FINAL_OUTPUT_CHECKLIST_V1"

# Approved channel wordmarks. CH1's assembler constant is the house wordmark;
# Facebook's strategy config carries the channel brand used on that lane. The
# set is read live so an owner-approved brand change flows through one edit.
APPROVED_WORDMARKS_PATHS = (
    Path(__file__).resolve().parents[1] / "config" / "facebook-content-strategy.json",
)


def _approved_wordmarks() -> set[str]:
    marks = {"UNFORTUNATELY HUMAN"}
    for path in APPROVED_WORDMARKS_PATHS:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        brand = str((doc or {}).get("channel_brand") or "").strip()
        if brand:
            marks.add(brand)
    return {m.casefold() for m in marks}


def _orientation(media_qc: Any, video_path: Path) -> str:
    try:
        probe = media_qc._run_ffprobe(video_path)
    except Exception:  # noqa: BLE001 -- probe failure keeps the strict default
        return "landscape"
    if not isinstance(probe, dict) or "ffprobe_error" in probe:
        return "landscape"
    for stream in probe.get("streams") or []:
        if not isinstance(stream, dict) or stream.get("codec_type") != "video":
            continue
        try:
            width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
        except (TypeError, ValueError):
            return "landscape"
        return "vertical" if height > width else "landscape"
    return "landscape"


def evaluate(video_path: Path | None, *, channel: str,
             declared_text: Any = None, captions_srt_text: str | None = None,
             expected_text: str | None = None) -> dict[str, Any]:
    """Run the 8 points over one render. Fail-closed on every unknown."""
    points: list[dict[str, Any]] = []

    def add(point: str, ok: bool, basis: str) -> None:
        points.append({"point": point, "ok": bool(ok), "basis": str(basis)[:400]})

    # Points 1-4 + 8 need the shared media-QC measurement (one run).
    report: dict[str, Any] | None = None
    variety: dict[str, Any] | None = None
    orientation = "landscape"
    if video_path is None or not Path(video_path).is_file():
        add("render_file_measurable", False,
            "video file is missing, so nothing can be measured")
    elif Path(video_path).stat().st_size < 1024:
        add("render_file_measurable", False,
            "video file is a placeholder (under 1 KB), not a render")
    else:
        try:
            from scripts import ch2_render_technical_qc as media_qc
        except Exception as exc:  # noqa: BLE001 -- unavailable QC is a refusal
            media_qc = None
            add("render_file_measurable", False,
                f"media QC is unavailable ({type(exc).__name__}), so quality cannot be proven")
        if media_qc is not None:
            orientation = _orientation(media_qc, Path(video_path))
            try:
                report = media_qc.evaluate_channel_media_qc(
                    Path(video_path), orientation=orientation,
                    min_duration_sec=10.0 if orientation == "vertical" else 20.0,
                    max_duration_sec=1800.0,
                )
            except Exception as exc:  # noqa: BLE001
                report = None
                add("render_file_measurable", False,
                    f"media QC could not run ({type(exc).__name__})")
            if report is not None:
                ok = bool(report.get("ok"))
                basis = ("measurable render: media QC passed"
                         if ok else
                         "media QC refused: " + "; ".join(
                             str(f) for f in (report.get("failures") or ["unspecified"]))[:300])
                add("render_file_measurable", ok, basis)

    motion = (report or {}).get("motion_and_depth") or {}
    if report is not None:
        add("motion_floor_not_slideshow",
            float(motion.get("interframe_motion_variance") or 0.0) >= SLIDESHOW_MIN_MOTION,
            f"interframe_motion_variance={motion.get('interframe_motion_variance')} "
            f"(floor {SLIDESHOW_MIN_MOTION})")
        add("scene_diversity_floor",
            float(motion.get("scene_diversity_variance") or 0.0) >= SLIDESHOW_MIN_SCENE_DIVERSITY,
            f"scene_diversity_variance={motion.get('scene_diversity_variance')} "
            f"(floor {SLIDESHOW_MIN_SCENE_DIVERSITY})")
        try:
            from scripts import ch2_render_technical_qc as media_qc
            variety = media_qc.count_distinct_pictures(Path(video_path))
        except Exception:  # noqa: BLE001
            variety = None
        minimum = (MIN_PICTURES_PER_MINUTE_SHORT if orientation == "vertical"
                   else MIN_PICTURES_PER_MINUTE_LONG)
        if not isinstance(variety, dict) or variety.get("ok") is not True:
            add("picture_floor_new_pictures", False,
                "the picture count could not be measured, so quality cannot be proven")
        else:
            pictures = int(variety.get("distinct_pictures") or 0)
            duration = float(variety.get("duration_seconds") or 0.0)
            per_minute = (pictures / (duration / 60.0)) if duration > 0 else 0.0
            add("picture_floor_new_pictures",
                duration > 0 and per_minute >= minimum,
                f"{pictures} distinct picture(s) in {duration:.0f}s = "
                f"{per_minute:.2f}/minute (floor {minimum:.1f}/minute)")
        audio = report.get("audio_stats") or {}
        if expected_text:
            try:
                from scripts import ch2_render_technical_qc as media_qc
                listen = media_qc.inspect_speech_content(Path(video_path), expected_text)
            except Exception as exc:  # noqa: BLE001
                listen = {"ok": False, "reason": f"speech_inspection_error:{type(exc).__name__}"}
            add("audio_present_and_measured", bool(listen.get("ok")),
                "ASR listen-check matched the narration" if listen.get("ok")
                else f"ASR listen-check failed: {str(listen.get('reason') or listen.get('failures') or listen)[:200]}")
        else:
            add("audio_present_and_measured", bool(audio),
                f"audio_stats measured: {sorted(audio)[:6]}" if audio
                else "no audio statistics were measured, so the audio cannot be proven")
    else:
        for name in ("motion_floor_not_slideshow", "scene_diversity_floor",
                     "picture_floor_new_pictures", "audio_present_and_measured"):
            add(name, False, "the render was not measurable, so this cannot be proven")

    # Point 5: the owner's ban on AI names/mentions/watermarks in the frame.
    violations = visible_text_violations(*(declared_text if isinstance(declared_text, list)
                                           else [declared_text]) if declared_text is not None
                                         else [], captions_srt_text=captions_srt_text)
    add("no_ai_mention_or_watermark", not violations,
        "no banned AI text in declared visible surfaces" if not violations
        else "; ".join(violations)[:300])

    # Point 6: any declared watermark/wordmark must be an approved channel mark.
    marks = _approved_wordmarks()
    bad_marks: list[str] = []
    docs = declared_text if isinstance(declared_text, list) else (
        [declared_text] if declared_text is not None else [])
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        for field in ("watermark", "watermark_text", "logo_text", "channel_wordmark"):
            value = doc.get(field)
            if isinstance(value, str) and value.strip():
                if value.strip().casefold() not in marks:
                    bad_marks.append(f"{field}={value.strip()[:60]!r}")
    add("brand_watermark_approved", not bad_marks,
        "no unapproved visual branding declared" if not bad_marks
        else "unapproved visual branding: " + "; ".join(bad_marks)[:200])

    # Point 7: the owner's per-lane lock must authorize this lane right now.
    try:
        lock = owner_publish_lock.evaluate(str(channel).lower())
        authorized = isinstance(lock, dict) and lock.get("authorized") is True
        add("owner_publish_lock_open", authorized,
            f"lock state={lock.get('state')} reason={str(lock.get('reason'))[:120]}"
            if isinstance(lock, dict) else "lock verdict unavailable")
    except Exception as exc:  # noqa: BLE001
        add("owner_publish_lock_open", False,
            f"the owner publish lock could not be consulted ({type(exc).__name__})")

    ok = len(points) == 8 and all(p["ok"] for p in points)
    return {
        "schema": SCHEMA,
        "channel": channel,
        "ok": ok,
        "points_checked": len(points),
        "points": points,
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "honesty": {
            "declared_text_scan_not_raster_ocr": True,
            "authorizes_publish": False,
            "forgoes_owner_approvals": False,
        },
    }


def refusal_reason(video_path: Path | None, *, channel: str,
                   declared_text: Any = None, captions_srt_text: str | None = None,
                   expected_text: str | None = None) -> str | None:
    """Return a human reason to refuse this render, or None when all 8 pass."""
    report = evaluate(video_path, channel=channel, declared_text=declared_text,
                      captions_srt_text=captions_srt_text, expected_text=expected_text)
    if report.get("ok"):
        return None
    for point in report.get("points") or []:
        if not point.get("ok"):
            return f"{point.get('point')}: {point.get('basis')}"
    return "the 8-point final output checklist refused this render"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video_path", nargs="?", default=None)
    parser.add_argument("--channel", default="CH1")
    parser.add_argument("--expected-text", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = evaluate(Path(args.video_path) if args.video_path else None,
                      channel=args.channel, expected_text=args.expected_text)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for point in report["points"]:
            mark = "PASS" if point["ok"] else "FAIL"
            print(f"[{mark}] {point['point']}: {point['basis']}")
        print("8-point checklist:", "PASS" if report["ok"] else "REFUSED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
