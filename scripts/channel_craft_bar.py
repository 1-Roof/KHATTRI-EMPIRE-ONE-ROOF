#!/usr/bin/env python3
"""Does every channel actually reach its own craft bar?

The owner's line is blunt: the reference's quality level on every channel, each
channel in its own style, built original, nothing copied. A level that lives only
in a document can never be met or missed, and on 2026-12-25 the audit table still
said "asli 60 fps Missing" and "aaj ki poori A/V review" for every channel.

So this gate measures the file each channel ships and compares it with that
channel's own numbers in `config/channel-craft-bars.json`:

  frame rate, dense interframe motion and frozen windows (is it alive?),
  integrated loudness and an audio track at all (does it sound?),
  length, and cut density from the channel's own draft (does it move?).

It is a *craft* bar: rate, motion, sound, length, cut density. Nothing about a
character, plot, line, joke, voice or composition -- those stay forbidden to
copy.

  python3 scripts/channel_craft_bar.py            # report every channel
  python3 scripts/channel_craft_bar.py --gate     # exit 1 if any channel misses
  python3 scripts/channel_craft_bar.py --json state/channel-craft-bar.json
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "channel-craft-bars.json"
SCHEMA = "CHANNEL_CRAFT_BAR_REPORT_V1"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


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


def probe(video: Path, ffmpeg: str) -> dict[str, Any]:
    text = subprocess.run([ffmpeg, "-i", str(video)], capture_output=True, text=True).stderr
    fps_m = re.search(r"(\d+(?:\.\d+)?) fps", text)
    clock = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", text)
    size = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", text)
    if not fps_m or not clock:
        raise ValueError("not decodable")
    seconds = int(clock.group(1)) * 3600 + int(clock.group(2)) * 60 + float(clock.group(3))
    return {
        "fps": float(fps_m.group(1)),
        "duration_seconds": round(seconds, 2),
        "has_audio": "Audio:" in text,
        "width": int(size.group(1)) if size else None,
        "height": int(size.group(2)) if size else None,
    }


def loudness(video: Path, ffmpeg: str) -> dict[str, Any]:
    """EBU R128 integrated loudness of the real audio track, never guessed."""
    done = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(video), "-map", "0:a:0?",
         "-af", "loudnorm=print_format=json", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", done.stderr, re.S)
    if not match:
        return {"integrated_lufs": None, "measured": False}
    try:
        payload = json.loads(match.group(0))
        value = float(payload.get("input_i"))
    except (ValueError, TypeError):
        return {"integrated_lufs": None, "measured": False}
    return {"integrated_lufs": round(value, 1), "measured": True}


def cut_density(draft_path: Path | None, seconds: float) -> dict[str, Any]:
    """Cuts per minute from the channel's own draft (shots / minutes)."""
    if draft_path is None or not Path(draft_path).is_file() or seconds <= 0:
        return {"cuts_per_minute": None, "shots": None}
    try:
        draft = json.loads(Path(draft_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cuts_per_minute": None, "shots": None}
    shots = None
    for key in ("shots", "scenes", "beats", "source_cues"):
        value = draft.get(key)
        if isinstance(value, list) and value:
            shots = value
            break
    if not shots:
        return {"cuts_per_minute": None, "shots": None}
    return {"cuts_per_minute": round(len(shots) / (seconds / 60.0), 2), "shots": len(shots)}


def measure_channel(lane: str, bar: dict[str, Any], root: Path = ROOT,
                    ffmpeg: str | None = None) -> dict[str, Any]:
    from scripts import instagram_slideshow_gate as motion_gate

    row: dict[str, Any] = {"lane": lane, "style": bar.get("style"),
                           "artifact": bar.get("artifact"), "verdict": "UNKNOWN",
                           "criteria": {}, "failures": []}
    rel = bar.get("artifact")
    if not rel:
        row["verdict"] = "NO_ARTIFACT"
        row["failures"].append("no tracked artifact for this channel yet")
        return row
    artifact = root / rel
    if not artifact.is_file() or artifact.stat().st_size == 0:
        row["verdict"] = "MISSING"
        row["failures"].append("tracked artifact not in the repository")
        return row
    ffmpeg = ffmpeg or _ffmpeg()
    if not ffmpeg:
        row["verdict"] = "UNMEASURABLE"
        row["failures"].append("ffmpeg unavailable")
        return row

    facts = probe(artifact, ffmpeg)
    motion = motion_gate.measure(artifact, ffmpeg=ffmpeg)
    sound = loudness(artifact, ffmpeg) if facts["has_audio"] else {"integrated_lufs": None,
                                                                  "measured": False}
    draft = bar.get("draft")
    density = cut_density(root / draft if draft else None, facts["duration_seconds"])
    row.update({"facts": {**facts, **sound, **density,
                          "median_motion": motion.get("median_motion"),
                          "p10_motion": motion.get("p10_motion"),
                          "frozen_window_ratio": motion.get("frozen_window_ratio"),
                          "depth_contrast_std": motion.get("depth_contrast_std")}})

    crit = row["criteria"]

    def judge(name: str, ok: bool | None, detail: str, hard: bool = True) -> None:
        crit[name] = {"ok": ok, "detail": detail}
        if ok is False and hard:
            row["failures"].append(f"{name}: {detail}")

    fps_min = bar.get("fps_min")
    if fps_min:
        judge("fps", facts["fps"] >= fps_min, f"{facts['fps']} < {fps_min}")
    med_min = bar.get("median_motion_min")
    if med_min:
        measured = motion.get("median_motion")
        judge("median_motion", measured is not None and measured >= med_min,
              f"{measured} < {med_min}")
    frozen_max = bar.get("frozen_ratio_max")
    if frozen_max is not None:
        measured = motion.get("frozen_window_ratio")
        judge("frozen_windows", measured is not None and measured <= frozen_max,
              f"{measured} > {frozen_max}")
    if bar.get("audio_required") is True:
        judge("audio_track", bool(facts["has_audio"]), "no audio stream")
        target = bar.get("integrated_lufs_target")
        if target:
            low, high = target
            value = sound.get("integrated_lufs")
            judge("loudness", value is not None and low <= value <= high,
                  f"{value} LUFS outside {low}..{high}")
    span = bar.get("duration_seconds")
    if span:
        low, high = span
        judge("duration", low <= facts["duration_seconds"] <= high,
              f"{facts['duration_seconds']}s outside {low}..{high}s")
    cuts_min = bar.get("cuts_per_minute_min")
    if cuts_min:
        value = density.get("cuts_per_minute")
        judge("cut_density", value is not None and value >= cuts_min,
              f"{value} cuts/min < {cuts_min}")

    row["verdict"] = "PASS" if not row["failures"] else "BELOW_BAR"
    row["criteria_passed"] = sum(1 for c in crit.values() if c["ok"] is True)
    row["criteria_total"] = len(crit)
    return row


def evaluate(config_path: Path = CONFIG, root: Path = ROOT,
             lanes: list[str] | None = None) -> dict[str, Any]:
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    bars = config["bars"]
    chosen = lanes or list(bars)
    rows = [measure_channel(lane, bars[lane], root) for lane in chosen if lane in bars]
    return {
        "schema": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config": str(config_path),
        "channels": rows,
        "at_bar": sorted(r["lane"] for r in rows if r["verdict"] == "PASS"),
        "below_bar": sorted(r["lane"] for r in rows if r["verdict"] == "BELOW_BAR"),
        "unmeasurable": sorted(r["lane"] for r in rows
                               if r["verdict"] in ("MISSING", "NO_ARTIFACT", "UNMEASURABLE")),
        "ok": all(r["verdict"] == "PASS" for r in rows),
        "do_not_copy": config.get("do_not_copy"),
        "authorizes_publish": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--gate", action="store_true", help="exit 1 when any channel is below its bar")
    ap.add_argument("--lane", action="append", default=None, help="only these lanes")
    args = ap.parse_args(argv)

    report = evaluate(args.config, lanes=args.lane)
    for row in report["channels"]:
        facts = row.get("facts") or {}
        print(f"{row['lane']:10} {row['verdict']:12} "
              f"fps={facts.get('fps', '-')} motion={facts.get('median_motion', '-')} "
              f"lufs={facts.get('integrated_lufs', '-')} "
              f"cuts/min={facts.get('cuts_per_minute', '-')} "
              f"({row.get('criteria_passed', 0)}/{row.get('criteria_total', 0)})")
        for failure in row["failures"]:
            print(f"    - {failure}")
    print(json.dumps({"ok": report["ok"], "at_bar": report["at_bar"],
                      "below_bar": report["below_bar"],
                      "unmeasurable": report["unmeasurable"]}))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    if args.gate and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
