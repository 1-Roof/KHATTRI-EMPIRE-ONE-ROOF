"""Learning feedback (2026-12-19) - close the loop from performance to content.

The analytics sync grades every measured video (video_performance_self_improver)
and the unlist quorum writes runtime/self-improve/learnings.json. Nothing fed
those lessons back into content generation - the brief's "performance aur
feedback se seekho aur next work improve karo" loop was open at the last
link. This module aggregates the recurring lessons into short content
guidance strings that the pipelines attach to each draft brief.

Fail-soft everywhere: no learnings yet, unreadable file, empty data -> an
empty guidance list and production continues untouched. Guidance is advisory
input carried in the draft; no gate depends on it.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEARNINGS_PATH = ROOT / "runtime" / "self-improve" / "learnings.json"
SELF_IMPROVE_PATH = ROOT / "runtime" / "self-improve" / "self-improve-report.json"


def _read_lessons(path: Path) -> list[str]:
    if not path.is_file():
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    lessons: list[str] = []
    stack = [doc]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for key, val in node.items():
                if key in ("lessons", "learnings") and isinstance(val, list):
                    lessons.extend(str(x) for x in val if x)
                else:
                    stack.append(val)
        elif isinstance(node, list):
            stack.extend(node)
    return lessons


def content_guidance(*, max_items: int = 4,
                     learnings_path: Path | None = None) -> dict:
    """Most recurring lessons across both learning artifacts -> guidance."""
    paths = [learnings_path or LEARNINGS_PATH, SELF_IMPROVE_PATH]
    counter: Counter[str] = Counter()
    for p in paths:
        counter.update(_read_lessons(p))
    top = [lesson for lesson, _count in counter.most_common(max_items)]
    return {
        "schema": "LEARNING_FEEDBACK_GUIDANCE_V1",
        "guidance": top,
        "sources_read": [str(p) for p in paths if p.is_file()],
        "total_lessons_seen": sum(counter.values()),
    }


def attach_to_draft(draft: dict, *, max_items: int = 4) -> dict:
    """Return the draft with advisory learnings_guidance attached (fail-soft)."""
    try:
        guidance = content_guidance(max_items=max_items)
        draft = dict(draft)
        draft["learnings_guidance"] = guidance["guidance"]
    except Exception:
        pass
    return draft
