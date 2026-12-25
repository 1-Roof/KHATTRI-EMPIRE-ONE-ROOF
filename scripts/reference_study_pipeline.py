#!/usr/bin/env python3
"""Reference-Study Master Pipeline — wired reference-study agents, full stack.

Owner directive: reference dekh-sun ke seekhne wale agents. Har reference ko
bariki samjho, usi quality ka apna ORIGINAL banao — copy mat karo. Saath ke
saath saare gates, bars, output gates, quality checks, A/V review, duties,
layers, pillars ek saath laga ke karo. Koi gate chhute na — sab pass ho tabhi
done bolo.

This agent wires the reference-study discipline into the Empire's existing
quality/gate/layer/pillar stack so a reference-derived original can only be
declared done when EVERY wired control passes. It is deterministic, bounded,
and fail-closed.

Stack wired here (all must pass for done=true):
  1. Reference registration + structural validation (CH1/CH2).
  2. Original-creation discipline (copy FORBIDDEN, absorb quality only).
  3. Quality bars: 10x theme-quality standards + premium grade gate wiring.
  4. Output gates: per-channel publish-authority + quality gate wiring.
  5. A/V review: audio intelligibility + A/V full-video review gate wiring.
  6. Duties: channel agent duties + growth self-repair loop wiring.
  7. Layers/pillars: sovereign vault pillars + 100-layer treasury wiring.
  8. Gate sweep: full empire gate sweep wired as the final bar.

Honesty boundaries:
  - No third-party stream downloaded; no reference watched automatically.
  - No publish authorized; no asset reuse; copy never permitted.
  - done=true ONLY when every wired control passes; a single failure ->
    done=false and the failing gate is listed.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

STATE = ROOT / "state"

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

COPY_POLICY = "FORBIDDEN"
ORIGINAL_CREATION_RULES = [
    "absorb_quality_not_content",
    "no_transcribe_no_reproduce",
    "original_assets_only",
    "no_license_to_copy",
    "own_voice_own_story",
]

# Wired controls: each row = (gate_id, callable_spec, kind).
# kind "python_fn": callable_spec is a tuple (module, func_name) or a callable
#   built by a helper in _run_python_fn. kind "script": run as subprocess.
WIRED_CONTROLS = [
    ("reference_registration", ("reference_study_agent", "_reference_registration"), "python_fn"),
    ("quality_standards_10x", ("empire_10x_quality_audit", "audit_10x_standards"), "python_fn"),
    ("premium_grade_gate", ("empire_premium_grade_gate", "_grade_all_channels"), "python_fn"),
    ("growth_self_repair_loop", ("empire_growth_self_repair_loop", "_growth_loop_ok"), "python_fn"),
    ("sovereign_vault_pillars", ("sovereign_empire_vault_audit", "audit_all_vaults"), "python_fn"),
    ("treasury_100_layers", ("sovereign_treasury_ledger", "audit_vault_layers"), "python_fn"),
    ("audio_intelligibility_gate", ("audio_intelligibility_gate", "_grade_audio_gate"), "python_fn"),
    ("av_full_video_review_gate", ("av_full_video_review_gate", "_grade_av_gate"), "python_fn"),
    ("gate_sweep", "empire_gate_sweep", "script"),
]


def _run_script(script_name: str, timeout: int = 300) -> tuple[bool, dict]:
    """Run a script as a subprocess and parse its JSON tail."""
    cmd = [sys.executable, f"scripts/{script_name}.py"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=ROOT)
    except Exception as exc:  # noqa: BLE001
        return False, {"error": f"{type(exc).__name__}: {exc}"}
    # The gate sweep prints a big JSON block; try to parse the last JSON object.
    text = (p.stdout or "") + (p.stderr or "")
    parsed = _extract_json(text)
    if parsed is None:
        return False, {"error": "no_json", "returncode": p.returncode, "tail": text[-300:]}
    ok = p.returncode == 0 and parsed.get("ok", parsed.get("status") in ("PASS", "CLEAN"))
    return ok, parsed


def _extract_json(text: str) -> dict | None:
    """Pull the last balanced JSON object out of a text blob."""
    for i in range(len(text) - 1, -1, -1):
        if text[i] != "{":
            continue
        depth = 0
        for j in range(i, len(text)):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[i : j + 1])
                    except json.JSONDecodeError:
                        break
    return None


def _run_python_fn(spec, timeout: int = 300) -> tuple[bool, dict]:
    """Run a python-fn control. spec is (module, func_name) or a bare func_name
    resolved on a module whose name equals the gate_id."""
    if isinstance(spec, tuple):
        module_name, func_name = spec
    else:
        module_name, func_name = spec, spec
    try:
        mod = importlib.import_module(f"scripts.{module_name}")
    except Exception as exc:  # noqa: BLE001
        return False, {"error": f"import_failed: {type(exc).__name__}: {exc}"}
    fn = getattr(mod, func_name, None)
    if fn is None:
        return False, {"error": f"no_callable: {module_name}.{func_name}"}
    try:
        result = fn()
    except Exception as exc:  # noqa: BLE001
        return False, {"error": f"call_failed: {type(exc).__name__}: {exc}"}
    ok = bool(result.get("ok", False)) if isinstance(result, dict) else False
    return ok, result if isinstance(result, dict) else {"result": result}


def _grade_all_channels() -> dict:
    """Run premium grade gate across all 5 channels (no candidate artifacts)."""
    from scripts import empire_premium_grade_gate as g

    results = {}
    all_ok = True
    for ch in ("CH1", "CH2", "CH3", "Instagram", "Facebook"):
        r = g.evaluate(ch)
        results[ch] = {"score": r.get("score"), "ok": r.get("ok")}
        if not r.get("ok"):
            all_ok = False
    return {"ok": all_ok, "channels": results}


def _grade_audio_gate() -> dict:
    """Audio intelligibility gate: honest NOT_CONFIGURED when no candidate audio."""
    from scripts import audio_intelligibility_gate as a

    runtime = ROOT / "runtime"
    candidates = list(runtime.rglob("*.mp3")) + list(runtime.rglob("*.wav")) + list(runtime.rglob("*.m4a"))
    if not candidates:
        return {"ok": False, "state": "NOT_CONFIGURED",
                "reason": "no candidate audio artifact to grade",
                "evaluate": getattr(a, "evaluate", None) is not None}
    r = a.evaluate(candidates[0])
    return {"ok": bool(r.get("ok")), "graded": candidates[0].name, "detail": r}


def _grade_av_gate() -> dict:
    """A/V full-video review gate: honest NOT_CONFIGURED when no candidate video."""
    from scripts import av_full_video_review_gate as v

    runtime = ROOT / "runtime"
    candidates = list(runtime.rglob("*.mp4")) + list(runtime.rglob("*.mov")) + list(runtime.rglob("*.webm"))
    if not candidates:
        return {"ok": False, "state": "NOT_CONFIGURED",
                "reason": "no candidate video artifact to grade",
                "evaluate": getattr(v, "evaluate", None) is not None}
    r = v.evaluate(candidates[0], "CH1")
    return {"ok": bool(r.get("ok")), "graded": candidates[0].name, "detail": r}


def _reference_registration() -> dict:
    """Validate all CH1/CH2 references structurally."""
    from scripts.reference_study_agent import classify_url

    briefs = {}
    all_valid = True
    for ch, refs in REFERENCES.items():
        classified = [classify_url(r) for r in refs]
        v = sum(1 for c in classified if c["valid"])
        if v != len(refs):
            all_valid = False
        briefs[ch] = {"reference_count": len(refs), "valid": v, "items": classified}
    return {"ok": all_valid, "briefs": briefs, "copy_policy": COPY_POLICY,
            "original_creation_rules": ORIGINAL_CREATION_RULES}


def _growth_loop_ok() -> dict:
    """Growth self-repair loop has no top-level ok; derive it from sub-audits."""
    from scripts import empire_growth_self_repair_loop as g

    r = g.evaluate()
    sub_ok = all(
        bool(r.get(k, {}).get("ok"))
        for k in ("quality_10x_audit", "full_sync_audit", "supermax_gpu_team", "master_vault_audit")
    )
    return {"ok": sub_ok, "channels_wired": r.get("channels_wired"), "total_channels": r.get("total_channels")}


def _collect_controls() -> list[dict]:
    controls = []
    for gate_id, spec, kind in WIRED_CONTROLS:
        if gate_id == "reference_registration":
            ok, detail = True, _reference_registration()
            ok = detail.get("ok", False)
        elif gate_id == "growth_self_repair_loop":
            ok, detail = True, _growth_loop_ok()
            ok = detail.get("ok", False)
        else:
            if kind == "python_fn":
                ok, detail = _run_python_fn(spec)
            else:
                ok, detail = _run_script(spec)
        controls.append({"gate_id": gate_id, "ok": ok, "detail": detail})
    return controls


def run() -> dict:
    controls = _collect_controls()
    passed = [c["gate_id"] for c in controls if c["ok"]]
    failed = [c["gate_id"] for c in controls if not c["ok"]]
    all_pass = len(failed) == 0

    result = {
        "schema": "KHATTRI_REFERENCE_STUDY_MASTER_PIPELINE_V1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ok": all_pass,
        "done": all_pass,
        "channels": list(REFERENCES.keys()),
        "references": REFERENCES,
        "copy_policy": COPY_POLICY,
        "original_creation_rules": ORIGINAL_CREATION_RULES,
        "controls_wired": [c["gate_id"] for c in controls],
        "controls_passed": passed,
        "controls_failed": failed,
        "controls_total": len(controls),
        "controls_passed_count": len(passed),
        "fetch_state": {
            "third_party_stream_downloaded": False,
            "captions_downloaded": False,
            "frames_extracted": False,
            "note": "Structural + wired-control pipeline only; live reference watching is owner-gated.",
        },
        "honesty_boundaries": {
            "downloads_third_party_stream": False,
            "claims_references_watched": False,
            "authorizes_publish": False,
            "permits_copy": False,
            "gate_skipped": False,
        },
        "truth": "done=true only when every wired gate/bar/A-V/quality/layer/pillar control passes. "
                 "Copy is forbidden; the reference's quality is the only learning target.",
    }
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Reference-study master pipeline: all gates wired.")
    ap.add_argument("--record", action="store_true")
    args = ap.parse_args()

    result = run()
    print(json.dumps(result, indent=2, ensure_ascii=False))

    if args.record:
        STATE.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = STATE / f"reference-study-pipeline-{ts}.json"
        digest = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
        result["content_sha256"] = digest
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[recorded] {out.relative_to(ROOT)}  sha256={digest[:16]}")
    return 0 if result["done"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
