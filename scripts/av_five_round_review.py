#!/usr/bin/env python3
"""Five consecutive real A/V agent review rounds on fixed channel candidates.

Owner 2026-12-23: "A/V review 5 baar, fail ho toh theek karke dobara check karo.
Publish band rakho, saboot do."

Each round runs scripts/av_review_agent.py (full continuous decode, 56-frame
dense sheets, full audio spectrogram, SHA-256-bound evidence) on the exact
candidate. Rounds are deterministic evidence recomputation + visual sampling;
they are NOT five independent human viewers or continuous human watch/listen.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = [
    ("CH3", "ch3", "runtime/ch3-av-fix/CH3-NASA-FREE-CANDIDATE.mp4", "runtime/ch3-av-fix/rounds"),
    ("Instagram", "instagram", "runtime/ig-av-fix/IG-DAILY-LATEST-GATE-FIXED.mp4", "runtime/ig-av-fix/rounds"),
    ("Facebook", "facebook", "runtime/fb-av-fix/FB-DAILY-LATEST-ORIGINAL.mp4", "runtime/fb-av-fix/rounds"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    report = {
        "schema": "ONE_ROOF_AV_FIVE_ROUND_REVIEW_20261223",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "owner_order": "A/V review 5 baar, fail ho toh theek karke dobara check karo. Publish band rakho, saboot do.",
        "agent": "scripts/av_review_agent.py",
        "rounds_per_candidate": 5,
        "candidates": [],
        "truth": "Five real full-decode + 56-frame dense-sheet + full-spectrogram agent rounds per candidate. Machine/dense-sampled rounds are NOT continuous human watch/listen or five independent human reviewers; five_view_status remains PENDING; publish stays OFF.",
    }
    all_ok = True
    for channel, lane, rel_video, rel_out in CANDIDATES:
        video = ROOT / rel_video
        out_base = ROOT / rel_out
        out_base.mkdir(parents=True, exist_ok=True)
        rows = []
        for rnd in range(1, 6):
            out = out_base / f"round{rnd}"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts/av_review_agent.py"),
                 str(video), "--lane", lane, "--out", str(out)],
                capture_output=True, text=True, cwd=str(ROOT),
                env={"PYTHONPATH": "/tmp/av_agent_deps", "PATH": "/usr/bin:/bin",
                     "PYTHONDONTWRITEBYTECODE": "1"},
            )
            ev_path = out / "evidence.json"
            if not ev_path.is_file():
                rows.append({"round": rnd, "ok": False, "error": proc.stderr[-300:]})
                all_ok = False
                continue
            ev = json.loads(ev_path.read_text(encoding="utf-8"))
            m = ev["full_decode_measure"]
            audio = ev.get("audio_full_evidence") or {}
            machine = ev.get("machine_failures") or []
            if proc.returncode != 0 or machine:
                all_ok = False
            rows.append({
                "round": rnd,
                "exit_code": proc.returncode,
                "ok": proc.returncode == 0 and not machine,
                "video_sha256": ev["video_sha256"],
                "evidence_json_sha256": sha(ev_path),
                "seconds": m["seconds"], "size": m["size"], "fps": m["fps"],
                "lufs": m["lufs"], "true_peak_db": m["true_peak_db"],
                "silent_spans": len(m["silent"]), "frozen_spans": len(m["frozen"]),
                "black_spans": len(m["black"]),
                "machine_failures": machine,
                "sheets": [{"path": s["path"], "sha256": s["sha256"]} for s in ev["visual_sheets"]],
                "audio_evidence_sha256": audio.get("sha256"),
            })
        report["candidates"].append({
            "channel": channel, "lane": lane, "video": rel_video,
            "video_sha256": sha(video),
            "rounds": rows,
            "all_five_machine_clean": all(not r.get("machine_failures") and r.get("ok") for r in rows),
            "stable_evidence_across_rounds": len({r.get("video_sha256") for r in rows}) == 1,
        })
    report["all_five_rounds_clean"] = all_ok
    report["publish_authorized"] = False
    out_json = ROOT / "state/av-five-round-review-20261223.json"
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "out": out_json.relative_to(ROOT).as_posix(),
        "all_five_rounds_clean": report["all_five_rounds_clean"],
        "summary": [{"channel": c["channel"], "rounds": len(c["rounds"]),
                     "clean": c["all_five_machine_clean"], "sha": c["video_sha256"][:12]}
                    for c in report["candidates"]],
        "publish_authorized": False,
    }, indent=2))
    return 0 if report["all_five_rounds_clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
