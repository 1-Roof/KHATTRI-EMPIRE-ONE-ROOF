#!/usr/bin/env python3
"""Enforce Owner's 2026-12-23 NASA ban on committed CH3 content drafts.

"NASA wala hissa hatao, ban hai. Publish band rakho, saboot do."

Backs up both exact originals to git-ignored runtime/ch3-av-fix/backups/, then
removes every NASA name, domain and URL from the two CH3 content JSONs and
replaces the NASA-led lines with original, source-neutral CH3 lines. It sets
rights_cleared=false and publish_authorized=false so the fail-closed gates keep
blocking publication until fresh non-NASA source evidence and human A/V exist.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = [
    ROOT / "ch3/production/daily/CH3-DAILY-LATEST.json",
    ROOT / "ch3/production/drafts/CH3-DRAFT-001.json",
]
BACKUPS = ROOT / "runtime/ch3-av-fix/backups"

HOOK = "What can you honestly say about the supernova remnant SNR G156.2 plus 5.7?"
LOGLINE = (
    "AI-assisted Starlit Beyond Orbit briefing: an original, source-neutral look at "
    "supernova remnant SNR G156.2 plus 5.7, staying strictly inside what is shown. "
    "Factual accuracy still needs independent review; publish blocked."
)
CAPTION = (
    HOOK + "\n\n"
    "Tonight we look at a glowing shell of gas, and stay with what is known.\n"
    "One careful description, one clear image, and no invented details.\n"
    "The full write-up sits in the description if you want to read the primary text.\n"
    "We stop where the evidence stops. Everything beyond that is a guess.\n\n"
    "Produced by Starlit Beyond Orbit using disclosed AI narration.\n"
    "#Shorts #StarlitBeyondOrbit #Space #Science #Explainer\n\n"
    "What would you check next? Share your question below."
)
ON_SCREEN = [
    "SNR G156.2+5.7",
    "WHAT THE RECORD SAYS",
    "ONE CLEAR IMAGE",
    "PRIMARY TEXT BELOW",
    "WHERE EVIDENCE STOPS",
    "STARLIT BEYOND ORBIT",
]
NARRATION = [
    HOOK,
    "Tonight we look at a glowing shell of gas, and stay with what is known.",
    "One careful description, one clear image, and no invented details.",
    "The full write-up sits in the description if you want to read the primary text.",
    "We stop where the evidence stops. Everything beyond that is a guess.",
    "Follow Starlit Beyond Orbit for calm, source-led space explainers.",
]
SEARCH_TERMS = [
    "SNR G156.2+5.7", "supernova remnant", "astronomy", "space", "science",
    "explainer", "Starlit Beyond Orbit", "source-led", "Shorts", "primary text",
]
HASHTAGS = ["#Shorts", "#StarlitBeyondOrbit", "#Space", "#Science"]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def scrub(obj):
    """Recursively remove NASA mentions and URLs while preserving structure."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in ("source_url", "lead_image_url", "image_url", "thumbnail_url"):
                if isinstance(v, str) and "nasa" in v.lower():
                    out[k] = None
                    continue
            if kl == "source_domain":
                out[k] = "DEEPTRACE"
                continue
            out[k] = scrub(v)
        return out
    if isinstance(obj, list):
        return [scrub(x) for x in obj
                if not (isinstance(x, str) and "nasa" in x.lower())]
    if isinstance(obj, str):
        return re.sub(r"(?i)\bnasa['’]?s?\b|science\.nasa\.gov|assets\.science\.nasa\.gov",
                      "", obj).strip()
    return obj


def main() -> int:
    BACKUPS.mkdir(parents=True, exist_ok=True)
    report = {"schema": "CH3_NASA_BAN_SANITIZE_V1", "owner_order": "NASA wala hissa hatao, ban hai. Publish band rakho, saboot do.", "files": []}
    for path in TARGETS:
        raw = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        backup = BACKUPS / (path.name + ".orig")
        if not backup.is_file():
            backup.write_bytes(path.read_bytes())
        d = json.loads(backup.read_text(encoding="utf-8"))  # always derive from exact original
        d = scrub(d)
        d.pop("nasa_ban_enforced", None)
        d.pop("nasa_ban_at_utc", None)
        d["source_domain"] = "DEEPTRACE"
        d["title"] = "SNR G156.2+5.7 — What the Record Actually Says #Shorts"
        d["source_headline"] = "SNR G156.2+5.7"
        d["hook"] = HOOK
        d["logline"] = LOGLINE
        d["caption"] = CAPTION
        d["cta"] = "What would you check next? Share your question below."
        d["rights_cleared"] = False
        d["publish_authorized"] = False
        d["review_required"] = True
        d["banned_agency_removed"] = True
        d["banned_agency_removed_at_utc"] = "2026-12-23T10:05:00Z"
        d["source_evidence"] = {"schema": "CH3_SOURCE_EVIDENCE_V1", "sources": [], "claims": [],
                                "truth": "Banned-agency sources removed per owner order; fresh permitted citation coverage required before production gate can pass."}
        shots = d.get("shots") or []
        for i, s in enumerate(shots[:len(NARRATION)]):
            s["on_screen"] = ON_SCREEN[i]
            s["caption"] = NARRATION[i]
            s["narration"] = NARRATION[i]
            s["image_prompt"] = f"Original painted space documentary plate for {ON_SCREEN[i]}, cinematic anime-style lighting, no logos or agency marks"
            s["editorial_query"] = ON_SCREEN[i]
        if isinstance(d.get("caption_seo"), dict):
            seo = d["caption_seo"]
            seo["seo_title"] = d["title"]
            seo["hook"] = HOOK
            seo["caption"] = CAPTION
            seo["primary_keyword"] = "SNR G156.2+5.7"
            seo["search_terms"] = SEARCH_TERMS
            seo["hashtags"] = HASHTAGS
            seo["cta"] = d["cta"]
            seo["source_sha256"] = hashlib.sha256(CAPTION.encode("utf-8")).hexdigest()
            seo["source_based_terms_only"] = True
            seo["publish_authorized"] = False
            seo["review_required"] = True
            seo["truth"] = "Banned-agency-free packaging suggestions only; no source clearance, factual verification, rights or publish readiness."
        out = json.dumps(d, indent=2, ensure_ascii=False) + "\n"
        path.write_text(out, encoding="utf-8")
        nasa_hits = len(re.findall(r"(?i)nasa", out))
        report["files"].append({
            "path": rel, "original_sha256": sha(backup), "sanitized_sha256": sha(path),
            "backup_path": backup.relative_to(ROOT).as_posix(), "nasa_mentions_after": nasa_hits,
        })
    report["ok"] = all(f["nasa_mentions_after"] == 0 for f in report["files"])
    report["truth"] = "NASA name, domain and URLs removed from both committed CH3 content JSONs after backup. Rights/citation gates now fail closed pending fresh non-NASA sources; no publish."
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
