#!/usr/bin/env python3
"""Machine-checkable originality + publish-lock evidence for 2026-12-23 per-channel study.

Compares ONLY the original creative section (Section 3) of
docs/PER-CHANNEL-ORIGINAL-CRAFT-2026-12-23.md against the exact reference
transcripts read on 2026-12-23 (git-ignored scratch with recorded SHA-256).
Study/metadata quotes in Sections 1-2 are deliberately outside the original-work scope.
Fail-closed: missing scratch or publish-lock drift => non-zero exit.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/PER-CHANNEL-ORIGINAL-CRAFT-2026-12-23.md"
SCRATCH = ROOT / "runtime/reference-study/20261223"
OUT = ROOT / "state/per-channel-reference-learning-20261223.json"

REFS = {
    "ch1-memoria-0ue0fLWOUj8.txt": "547eef7c3546965f41e8605ed52766428cdbc3550c87a589d7c64beda875e223",
    "ch2-hardtoonz-5mmWjrhfQ14.txt": "9cb72bb6a13d43625d21d0490f382e89910777fab06ec567fce88c22f58e3943",
    "ch2-hardtoonz-vVgtZC5vHa8.txt": "345f1fdbd9feb3f71f37e54f02dd0f4fe1a44163a23714154aad19a794a5eb53",
    "ch3-space-between-stars-hMrtfAykFDs.txt": "9da1da04e4d8b7cd93e717781229eccd1683f41ac2cf7eaec8142de984feead6",
}
N = 6
CHANNELS = ["CH1", "CH2", "CH3", "IG", "FACEBOOK"]
FORBIDDEN_LITERALS = ["Vincent", "Rocky", "Benjamin", "Chameli", "Huddi", "Rajesh", "Bhushan", "Space Between Stars", "Guru Studio", "Doraemon", "B-Rabbit", "TEEN SECOND"]
KNOWN_REFERENCE_MEDIA_HASHES = {
    "3606606ea4011857b0596816a8d70816ace581c0af6b3bf32afa9243fd198a9f",
    "5be40c4f5d2fe627271e46541c3f6a8647fd8590843d6e870d50e20bf42ff2bb",
    "358906b3f35a481396d44463a94fdeb7bb0dc0fe6b7cc85197a3facdb6e9f147",
}
MEDIA_SUFFIXES = {".mp4", ".mp3", ".wav", ".png", ".jpg", ".jpeg", ".webp", ".mov", ".srt", ".vtt"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def ngrams(text: str, n: int = N) -> set[tuple[str, ...]]:
    w = words(text)
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def section3(text: str) -> str:
    m = re.search(r"^## 3\..*?(?=^## 4\.)", text, re.M | re.S)
    if not m:
        return ""
    body = m.group(0)
    return re.sub(r"^#+ .*$", "", body, flags=re.M)  # headings are labels, not creative text


def main() -> int:
    failures: list[str] = []
    generated_at = datetime.now(timezone.utc).isoformat()

    if not DOC.is_file():
        print("originality doc missing", file=sys.stdin)
        return 2
    doc = DOC.read_text(encoding="utf-8")
    original = section3(doc)
    if len(original) < 1500:
        failures.append("original Section 3 text missing or too short")

    ref_report = {}
    for name, expected in REFS.items():
        p = SCRATCH / name
        if not p.is_file():
            failures.append(f"reference transcript scratch missing: {name}")
            continue
        actual = sha256(p)
        if actual != expected:
            failures.append(f"reference transcript hash mismatch: {name}")
            continue
        shared = ngrams(original) & ngrams(p.read_text(encoding="utf-8"))
        ref_report[name] = {
            "sha256": actual,
            "word_6grams_shared_with_original_section": len(shared),
            "examples": [" ".join(g) for g in sorted(shared)[:5]],
        }
        if shared:
            failures.append(f"shared {len(shared)} word 6-grams with {name}")

    # Channel coverage + forbidden literal names in the original creative prose
    # (exclude "Verified distinctness" anti-copy declarations, which name banned items on purpose)
    creative_only = re.sub(r"^- \*\*Verified distinctness\*\*.*$", "", original, flags=re.M)
    channel_hits = {c: bool(re.search(r"^### " + re.escape(c) + r"\b", doc, re.M | re.I)) for c in CHANNELS}
    for c, ok in channel_hits.items():
        if not ok:
            failures.append(f"missing original concept for {c}")
    leaked = [s for s in FORBIDDEN_LITERALS if s.casefold() in creative_only.casefold()]
    if leaked:
        failures.append("reference-owned proper names in original prose: " + ", ".join(leaked))

    # No reference media copied into committed evidence dirs (hash match on known stills,
    # plus zero new untracked media files; pre-existing own-frame evidence is preserved untouched)
    media = []
    for base in ("docs", "state", "scripts"):
        for p in (ROOT / base).rglob("*"):
            if p.is_file() and p.suffix.lower() in MEDIA_SUFFIXES:
                try:
                    if sha256(p) in KNOWN_REFERENCE_MEDIA_HASHES:
                        media.append(str(p.relative_to(ROOT)))
                except OSError:
                    pass
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "docs", "state", "scripts"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    ).stdout.splitlines()
    new_media = [p for p in untracked if Path(p).suffix.lower() in MEDIA_SUFFIXES]
    if media or new_media:
        failures.append("reference media copied into evidence dirs: " + ", ".join((media + new_media)[:10]))

    # Publish locks
    live = json.loads((ROOT / "state/one-roof-live.json").read_text(encoding="utf-8"))
    ch2 = json.loads((ROOT / "config/toonbaazi-channel-lock.json").read_text(encoding="utf-8"))
    publish_flags = {
        "state/one-roof-live.json:publish_authorized": live.get("publish_authorized"),
        "config/toonbaazi-channel-lock.json:external_publish_authorized": ch2.get("external_publish_authorized"),
    }
    if any(v is not False for v in publish_flags.values()):
        failures.append("publish lock drift detected")

    report = {
        "schema": "ONE_ROOF_PER_CHANNEL_ORIGINALITY_V1",
        "generated_at_utc": generated_at,
        "owner_order": "Reference dekh-sun kar seekho, har channel apne hisaab se. Khud ka banao, copy mat karo, saboot do. Publish band rakho.",
        "deliverable": "docs/PER-CHANNEL-ORIGINAL-CRAFT-2026-12-23.md",
        "original_section_word_count": len(words(original)),
        "channels_with_distinct_original_concepts": channel_hits,
        "reference_transcripts": ref_report,
        "forbidden_reference_proper_names_in_original": leaked,
        "committed_reference_or_media_files_in_evidence_dirs": media,
        "publish_flags": publish_flags,
        "access_honesty": {
            "transcripts_read": list(REFS),
            "still_images_actually_viewed": [
                "Space Between Stars press still 3606606ea4011857b0596816a8d70816ace581c0af6b3bf32afa9243fd198a9f",
                "Space Between Stars production still 5be40c4f5d2fe627271e46541c3f6a8647fd8590843d6e870d50e20bf42ff2bb",
                "tracked CH2 reference image-search/hardtoonz-animation-character-design-sty-1.jpg",
                "tracked CH2 reference image-search/not-your-type-animation-youtube-channel--1.jpg",
            ],
            "misidentified_search_hit_excluded": "358906b3f35a481396d44463a94fdeb7bb0dc0fe6b7cc85197a3facdb6e9f147 (Mighty Antlers, not MEMORIA)",
            "full_video_playback_or_audio_listening": False,
            "human_review_status": "PENDING",
        },
        "gate_status": {
            "rendered": False,
            "full_av_review": False,
            "five_independent_review_rounds": False,
            "rights_receipts": False,
            "owner_release_approval": False,
            "publish_authorized": False,
        },
        "ok": not failures,
        "failures": failures,
        "truth": "Proves only zero literal 6-gram overlap between the original Section 3 concepts and the exact fetched reference texts, channel coverage, absence of committed reference media, and unchanged publish locks. It does NOT prove full AV study, quality, rights, originality against unseen works, or release readiness.",
    }
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "original_words": report["original_section_word_count"], "shared_ngrams": {k: v["word_6grams_shared_with_original_section"] for k, v in ref_report.items()}, "failures": failures, "out": str(OUT.relative_to(ROOT))}, indent=2, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
