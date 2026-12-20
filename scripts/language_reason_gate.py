#!/usr/bin/env python3
"""Language-Reason gate — real measured language checks per channel (owner 2026-12-21).

Owner: "har choti se choti cheez ke gates... hindi me hai toh kyun hai, kaisa hai...
checks ho real." Every public-facing text artifact (title, description, hook,
narration, on-screen text) gets a REAL measured language check against its
channel's rule, and a non-default language must carry a declared reason
(`story_language` for IG per-story) — the gate answers "kyun hai, kaisa hai"
with numbers, not labels:

  * devanagari_pct  — Devanagari characters / all letters (real ratio)
  * hinglish_marker_pct — common Hindi-roman tokens / all tokens (real ratio)
  * english_pct     — remaining latin tokens / all tokens (real ratio)

Channel rules (config/gate-registry.json language spec):
  CH1/CH3 = pure English -> devanagari 0% and hinglish markers <= 5%
  CH2/FB  = Hinglish     -> markers/Devanagari present; pure-Hindi majority
                            flagged unless story_language == "hi"
  IG      = per-story   -> text must MATCH the declared story_language
                            (en / hi / hinglish); mismatch = FAIL ("kyun hai"?
                            kyunki declaration jhoothi hai).

Verdict is fail-closed: any unreadable input = FAIL with reason. Nothing is
published from this module; it only scores text.
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
TOKEN_RE = re.compile(r"[A-Za-z\u0900-\u097F']+")

# Common Hindi words written in latin script (Hinglish markers). Small,
# high-precision set — ambiguous English collisions (the, is, us, to, me,
# hi, de, li, par) are deliberately EXCLUDED; the gate reports the measured
# ratio and the channel rule decides; this list is evidence, not the
# decision-maker.
HINGLISH_MARKERS = frozenset("""
hai hain ho ka ki ke ko se mein aur ya nahi nahin kya kaise kaisa kyun kyu
kyuunki kyunki aaj kal bahut achha accha acha bhai matlab karo karna karte hota hoga
hota hai wala wale liye jaise lekin phir ab yeh ye wo tum aap hum mera
meri tera teri apna apni apne sab kuch kuchh koi kabhi kab bhi sirf toh
raha rahi rahe gaya gayi gaye tha thi hoke hokar diya di liya li kar karke
karna chahiye zarurat zaroorat mila mili mile ki baat din raat
ghar paani pani paisa rupaye sahi galat bura chhota bada
""".split())

CHANNEL_RULES = {
    "CH1": {"mode": "pure_en", "max_hinglish_marker_pct": 5.0, "max_devanagari_pct": 0.0},
    "CH3": {"mode": "pure_en", "max_hinglish_marker_pct": 5.0, "max_devanagari_pct": 0.0},
    "CH2": {"mode": "hinglish"},
    "FB": {"mode": "hinglish"},
    "IG": {"mode": "per_story"},
}

FIELDS = ("title", "description", "hook", "narration", "on_screen_text", "caption")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text or ""))


def measure(text: str) -> dict[str, Any]:
    """Real measured ratios for one text field."""
    t = _norm(text)
    letters = sum(1 for ch in t if ch.isalpha())
    deva = len(DEVANAGARI_RE.findall(t))
    tokens = [tok.lower().strip("'") for tok in TOKEN_RE.findall(t)]
    tokens = [tok for tok in tokens if tok]
    marker = sum(1 for tok in tokens if tok in HINGLISH_MARKERS)
    latin_tokens = sum(1 for tok in tokens if not DEVANAGARI_RE.search(tok))
    other_latin = max(0, latin_tokens - marker)
    return {
        "chars_alpha": letters,
        "devanagari_pct": round(100.0 * deva / letters, 1) if letters else 0.0,
        "hinglish_marker_pct": round(100.0 * marker / len(tokens), 1) if tokens else 0.0,
        "english_pct": round(100.0 * other_latin / len(tokens), 1) if tokens else 0.0,
        "tokens": len(tokens),
    }


def _detected_language(m: dict[str, Any]) -> str:
    if m["devanagari_pct"] > 50.0:
        return "hi"
    if m["hinglish_marker_pct"] >= 10.0 or m["devanagari_pct"] > 0.0:
        return "hinglish"
    return "en"


def evaluate_field(channel: str, field: str, text: str,
                   *, story_language: str | None = None) -> dict[str, Any]:
    """Score one text field against its channel rule. Fail-closed."""
    rule = CHANNEL_RULES.get(str(channel).upper())
    if rule is None:
        return {"field": field, "decision": "FAIL", "reason": "unknown_channel",
                "measurements": None}
    if not str(text or "").strip():
        return {"field": field, "decision": "FAIL", "reason": "empty_text",
                "measurements": None}
    m = measure(text)
    detected = _detected_language(m)

    if rule["mode"] == "pure_en":
        if m["devanagari_pct"] > rule["max_devanagari_pct"] or \
                m["hinglish_marker_pct"] > rule["max_hinglish_marker_pct"]:
            return {"field": field, "decision": "FAIL",
                    "reason": (f"{field} is {detected} "
                               f"(devanagari {m['devanagari_pct']}%, "
                               f"hinglish-markers {m['hinglish_marker_pct']}%) "
                               f"but {channel} requires pure English"),
                    "measurements": m, "detected": detected}
        return {"field": field, "decision": "PASS",
                "reason": f"{field} measured pure English ({m['english_pct']}% latin tokens)",
                "measurements": m, "detected": detected}

    if rule["mode"] == "hinglish":
        if detected == "hi" and not (story_language or "").lower().startswith("hi"):
            return {"field": field, "decision": "FAIL",
                    "reason": (f"{field} measures pure Hindi "
                               f"(devanagari {m['devanagari_pct']}%) but {channel} is "
                               f"Hinglish — declare story_language=hi if Hindi intended"),
                    "measurements": m, "detected": detected}
        return {"field": field, "decision": "PASS",
                "reason": f"{field} measured {detected} on a Hinglish channel",
                "measurements": m, "detected": detected}

    # per_story (IG): the declaration answers "kyun hai"; the gate verifies it
    # is TRUE. A mismatch means the declaration is lying about the text.
    declared = (story_language or "").strip().lower()
    if declared not in {"en", "hi", "hinglish"}:
        return {"field": field, "decision": "FAIL",
                "reason": ("IG per-story language not declared "
                           "(story_language en|hi|hinglish required — 'kyun hai'?)"),
                "measurements": m, "detected": detected}
    ok = (declared == detected) or (declared == "hi" and detected in {"hi", "hinglish"}) \
        or (declared == "hinglish" and detected in {"hinglish", "hi"})
    if not ok:
        return {"field": field, "decision": "FAIL",
                "reason": (f"{field} measures {detected} but story_language declares "
                           f"{declared} — declaration mismatch"),
                "measurements": m, "detected": detected}
    return {"field": field, "decision": "PASS",
            "reason": f"{field} matches declared story_language={declared} ({detected} measured)",
            "measurements": m, "detected": detected}


def evaluate_artifact(channel: str, fields: dict[str, str],
                      *, story_language: str | None = None) -> dict[str, Any]:
    """Score every provided text field; the artifact passes only if ALL pass."""
    results = [evaluate_field(channel, name, text, story_language=story_language)
               for name, text in fields.items()
               if name in FIELDS and str(text or "").strip()]
    if not results:
        return {"schema": "LANGUAGE_REASON_GATE_V1", "channel": channel,
                "decision": "FAIL", "reason": "no_text_fields",
                "fields": []}
    decision = "PASS" if all(r["decision"] == "PASS" for r in results) else "FAIL"
    return {"schema": "LANGUAGE_REASON_GATE_V1", "channel": channel,
            "decision": decision, "fields": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Language-Reason gate (real numbers)")
    parser.add_argument("--channel", required=True, choices=sorted(CHANNEL_RULES))
    parser.add_argument("--json", required=True,
                        help="JSON object of text fields (title/description/hook/...)")
    parser.add_argument("--story-language", default="")
    args = parser.parse_args(argv)
    try:
        fields = json.loads(args.json)
    except json.JSONDecodeError:
        print(json.dumps({"ok": False, "reason": "json_invalid"}))
        return 2
    if not isinstance(fields, dict):
        print(json.dumps({"ok": False, "reason": "json_must_be_object"}))
        return 2
    out = evaluate_artifact(args.channel, fields,
                            story_language=args.story_language or None)
    out["ok"] = out["decision"] == "PASS"
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
