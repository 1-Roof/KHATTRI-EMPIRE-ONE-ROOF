#!/usr/bin/env python3
"""Fail-closed CH3 banned-agency CONTENT gate (Owner 2026-12-23).

"NASA wala hissa hatao, ban hai. Publish band rakho, saboot do."

Checks only viewer-facing / content-bearing fields of current CH3 production
drafts and the NASA-free candidate's shot list. Audit metadata, file paths and
historic pre-ban evidence are deliberately not rewritten. This gate does not
mutate files, does not authorize publishing, and never claims rights or facts.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRAFTS = [
    "ch3/production/daily/CH3-DAILY-LATEST.json",
    "ch3/production/drafts/CH3-DRAFT-001.json",
    "runtime/ch3-av-fix/nasa-free-draft.json",
]
CONTENT_KEYS = {
    "title", "source_headline", "source_domain", "hook", "logline", "caption",
    "cta", "on_screen", "narration", "image_prompt", "editorial_query",
    "seo_title", "primary_keyword", "search_terms", "hashtags", "page_post_text",
}
IGNORE_KEYS = {"schema", "owner_order", "truth", "nasa_mentions", "nasa_urls"}
PATTERN = re.compile(r"(?i)nasa|science\.nasa\.gov|assets\.science\.nasa\.gov")


def scan(obj, key: str | None = None) -> int:
    if isinstance(obj, dict):
        return sum(scan(v, k) for k, v in obj.items()
                   if k not in IGNORE_KEYS and (k in CONTENT_KEYS or isinstance(v, (dict, list))))
    if isinstance(obj, list):
        return sum(scan(v, key) for v in obj)
    if isinstance(obj, str) and (key is None or key in CONTENT_KEYS):
        return len(PATTERN.findall(obj))
    return 0


def main() -> int:
    rows = []
    for rel in DRAFTS:
        p = ROOT / rel
        if not p.is_file():
            # runtime/ is git-ignored, so a clean checkout has no candidate. A
            # missing committed draft is a fault.
            rows.append({"path": rel, "present": False, "content_hits": 0,
                         "ok": rel.startswith("runtime/")})
            continue
        hits = scan(json.loads(p.read_text(encoding="utf-8")))
        rows.append({"path": rel, "present": True, "content_hits": hits, "ok": hits == 0})
    ok = all(r["ok"] for r in rows)
    report = {
        "schema": "CH3_BANNED_AGENCY_CONTENT_GATE_V1",
        "owner_order": "NASA wala hissa hatao, ban hai.",
        "ok": ok,
        "rows": rows,
        "publish_authorized": False,
        "truth": "Viewer-facing content-field scan of current CH3 drafts and NASA-free candidate shot list. Audit metadata and historic pre-ban evidence are preserved untouched. Passing this scan does not grant rights, factual accuracy, human A/V or publish authority.",
    }
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
