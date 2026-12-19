#!/usr/bin/env python3
"""Instagram automated quality gate — rejects low-quality or non-compliant
drafts before any human or notification ever sees them.

This is Instagram's own gate, shaped around Instagram's own decided strategy:
a *disclosed* standalone AI visual storydesk (see
config/instagram-persona-strategy.json) — the undisclosed human-passing
avatar option was already rejected for policy/takedown risk, so this gate
actively enforces the disclosure instead of trusting it stays true forever.
Reuses the channel-neutral fearbait-term check in
`scripts/content_safety_checks.py`.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MAX_CAPTION_CHARS = 2200  # Instagram's own caption length ceiling
AI_DISCLOSURE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:A\.?\s*I\.?|ANIMATED|C\.?G\.?I\.?|GENERATED)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
# Canonical banned-AI-text pattern for rendered/visible text, shared with
# every platform gate (scripts/visible_text_ai_ban.py).
from scripts.visible_text_ai_ban import VISUAL_AI_TEXT_RE  # noqa: E402
DEFAULT_VISUAL_POLICY = {
    "allowed_disclosure_surfaces": ["caption", "description", "metadata"],
    "forbid_ai_disclosure_in_rendered_text": True,
    "watermark_policy": "CHANNEL_BRANDING_ONLY",
    "channel_brand": "VELOCE DESK",
    "raster_ocr_claimed": False,
}


def _active_brand() -> str:
    """The owner-approved active Instagram identity name.

    Single source of truth is ACTIVE_IDENTITY below (a registered script
    constant -- the config file it used to live in is outside the scoped
    registry). The NAME is the owner's own pick: he directed that name and
    content choices must be asked first (2026-12-18) and options are with
    him. Until he confirms (owner_approved=True + brand_name), every
    identity-bound step raises and nothing promotes, renders or publishes.
    The cancelled Veloce Desk identity can never be re-approved by accident.
    """
    brand = ACTIVE_IDENTITY.get("brand_name")
    if (
        ACTIVE_IDENTITY.get("owner_approved") is not True
        or not isinstance(brand, str)
        or not brand.strip()
    ):
        raise ValueError("active Instagram identity is not owner-approved yet")
    return brand.strip()


# Owner-approved active Instagram identity (single source of truth, kept in
# this registered script because config files are outside the scoped
# registry). The previous Veloce Desk identity is cancelled (owner direction
# 2026-12-13) and must never render or publish again. The NAME was the
# owner's own pick from the options offered 2026-12-18 -- he confirmed it
# explicitly on 2026-12-19 ("1 done" = Memory Flix), via this reviewed PR.
ACTIVE_IDENTITY: dict[str, Any] = {
    "owner_approved": True,
    "brand_name": "Memory Flix",
    "note": "owner picked Memory Flix 2026-12-19 (options offered 2026-12-18); "
            "cancelled identity: Veloce Desk (owner direction 2026-12-13)",
    # Content direction locked by owner 2026-12-18 (40M-view reference set):
    # a mixed pattern -- kabhi dark emotional, kab mix -- never one note.
    "niche": "nostalgia cinematic AI POV (childhood cartoons grown up, "
             "old neighbourhoods, memories) + dark emotional duality + hybrid",
    "pattern_rotation": ["nostalgia", "nostalgia", "dark_emotional",
                         "nostalgia", "hybrid"],
    "language_policy": "English-first for the global audience; country-wise "
                       "automatic language adaptation; delivery and voice must "
                       "be smooth and natural (owner: 'ekdum smooth robotic "
                       "nahi') -- never robotic text-to-speech",
    "music_policy": "IG-native music per owner 2026-12-19 ('songs instagram pe "
                    "koi strike nahi aati bro, wahan ka alag hai'): trending "
                    "IG-style sounds curated by the Sound Crew + original "
                    "procedural piano beds (unique, zero third-party claims); "
                    "popular songs only via Instagram's own in-app music "
                    "library at publish time. DESI-LOFI tier (owner "
                    "2026-12-19: 'Bollywood lofi, Pakistani lofi, famous "
                    "Punjabi lofi -- ekdum maza'): the engine's desi_lofi "
                    "style = original synthesized tabla-tap + Bhairavi-arpeggio "
                    "beds in that viral vibe (never copies of any song).",
    "content_mood_policy": "Owner 2026-12-19: 'hybrid ho, ekdum boring bhi na "
                           "ho ki alag bhi na lage -- matching ho saara "
                           "content ekdum': audio + visuals + captions must "
                           "match one mood per reel (desi-lofi beds pair with "
                           "desi-nostalgia scenes; soft piano pairs with quiet "
                           "memory scenes); hybrid mix keeps variety, never "
                           "one boring note.",
    "brand_assets_stage": "the final name is locked (owner pick 2026-12-19, "
                          "Memory Flix); DP + highlight covers remain the LAST stage "
                          "(owner instruction 2026-12-18) -- the owner provides "
                          "the photo at the end, and no brand artwork blocks "
                          "content work",
    "creative_reference": "IG nostalgia-cinematic-POV set 2026-12-18 "
                          "(nostalgic_worlds_ai, dreamora_worlds_ai, "
                          "3absy_ai_studio, dreams_makers1, tuboltsev.ai, "
                          "s1408tudio, soft_respawn) -- matched on the FREE "
                          "stack, reference assets never copied",
}


# Owner red lines (2026-12-18, all five channels): photos, real-person
# footage and random clips may never substitute animation; slideshow and
# zoom-pan are banned even as fallbacks. The gate refuses any draft that
# declares such a source or technique, so a banned fallback cannot reach a
# render even if an engine regresses.
BANNED_VISUAL_FALLBACK_KEYS = (
    "photo", "photo_path", "photograph", "real_photo", "real_footage",
    "footage", "footage_path", "stock", "stock_image", "stock_clip",
    "random_clip", "clip_path", "wikimedia", "slideshow", "zoom_pan",
    "zoompan", "ken_burns", "image_slideshow",
)

# Owner direction 2026-12-13: the Veloce Desk identity is cancelled. Any
# draft still carrying it must fail closed -- the identity-migration step
# rebrands to the owner-approved active identity (ACTIVE_IDENTITY) first.
CANCELLED_IDENTITY_TOKENS = ("veloce",)


def _cancelled_identity_hits(asset: dict[str, Any]) -> list[str]:
    hits: list[str] = []
    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else str(key))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")
        elif isinstance(node, str):
            if path == "caption_seo.profile_id":
                # machine provenance stamp (which SEO package built this
                # copy) -- never rendered/published as identity; kept
                # verbatim by the identity migration on purpose.
                return
            lowered = node.casefold()
            for token in CANCELLED_IDENTITY_TOKENS:
                if token in lowered:
                    hits.append(f"{path or 'asset'}:{token}")
    walk(asset, "")
    return hits


def _banned_fallback_keys(asset: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(asset, dict):
        for key, value in asset.items():
            key_folded = str(key).casefold()
            here = f"{path}.{key}" if path else str(key)
            if key_folded in BANNED_VISUAL_FALLBACK_KEYS:
                hits.append(here)
            hits.extend(_banned_fallback_keys(value, here))
    elif isinstance(asset, list):
        for index, value in enumerate(asset):
            hits.extend(_banned_fallback_keys(value, f"{path}[{index}]"))
    return hits


def _visual_policy() -> dict[str, Any]:
    path = ROOT / "config" / "ig-reel-playbook.json"
    try:
        playbook = json.loads(path.read_text(encoding="utf-8"))
        policy = playbook.get("visual_disclosure_policy") if isinstance(playbook, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        policy = None
    if not isinstance(policy, dict):
        return dict(DEFAULT_VISUAL_POLICY)
    merged = {**DEFAULT_VISUAL_POLICY, **policy}
    if (
        not isinstance(merged.get("allowed_disclosure_surfaces"), list)
        or not all(isinstance(item, str) for item in merged["allowed_disclosure_surfaces"])
        or not isinstance(merged.get("channel_brand"), str)
        or not merged["channel_brand"].strip()
    ):
        return dict(DEFAULT_VISUAL_POLICY)
    return merged


def _visual_policy_for(asset: dict[str, Any]) -> dict[str, Any]:
    """Identity-aware policy: only identity-bound drafts must carry the
    owner-approved ACTIVE brand. Unbound drafts are the frozen generator's
    raw self-QC output (it stamps its legacy brand by frozen contract), so
    the legacy policy applies to them; the production boundary is the
    identity-migration step, which binds the draft (identity_bound=true)
    and scrubs every cancelled-identity token."""
    policy = _visual_policy()
    if isinstance(asset, dict) and asset.get("identity_bound") is True:
        policy = {**policy, "channel_brand": _active_brand()}
    return policy


def evaluate_visible_text(asset: dict[str, Any]) -> dict[str, Any]:
    """Gate renderer-owned text layers; this is not OCR or raster-image review."""
    if not isinstance(asset, dict):
        return {"ok": False, "failures": ["visual_text_asset_invalid"], "scanned_fields": 0}
    policy = _visual_policy_for(asset)
    failures: list[str] = []
    scanned: list[tuple[str, str]] = []
    shots = asset.get("shots")
    if not isinstance(shots, list) or not shots:
        failures.append("visual_text_gate_requires_renderable_shots")
        shots = []

    title_card_only = asset.get("title_card_only") is True
    show_captions = asset.get("show_captions") is not False
    if title_card_only:
        title_card = asset.get("title_card") or asset.get("title")
        if isinstance(title_card, str) and title_card.strip():
            scanned.append(("title_card", title_card))
    for index, shot in enumerate(shots):
        if not isinstance(shot, dict):
            failures.append(f"visual_text_shot_{index}_invalid")
            continue
        if not title_card_only:
            for field in ("on_screen", "text_overlay", "overlay_text", "subtitle"):
                value = shot.get(field)
                if isinstance(value, str) and value.strip():
                    scanned.append((f"shots[{index}].{field}", value))
        if show_captions:
            # Both are included because the renderer uses narration-first
            # word captions when available and caption text in its fallback.
            for field in ("narration", "caption"):
                value = shot.get(field)
                if isinstance(value, str) and value.strip():
                    scanned.append((f"shots[{index}].{field}", value))
        for field in ("watermark", "watermark_text", "logo_text"):
            value = shot.get(field)
            if isinstance(value, str) and value.strip():
                if value.strip().casefold() != str(policy["channel_brand"]).strip().casefold():
                    failures.append(f"unapproved_visual_branding:shots[{index}].{field}")
                scanned.append((f"shots[{index}].{field}", value))

    for field in ("watermark", "watermark_text", "logo_text"):
        value = asset.get(field)
        if isinstance(value, str) and value.strip():
            if value.strip().casefold() != str(policy["channel_brand"]).strip().casefold():
                failures.append(f"unapproved_visual_branding:{field}")
            scanned.append((field, value))
    studio_brand = asset.get("studio_brand")
    if studio_brand is not None and (
        not isinstance(studio_brand, str)
        or studio_brand.strip().casefold() != str(policy["channel_brand"]).strip().casefold()
    ):
        failures.append("unapproved_visual_branding:studio_brand")

    if policy.get("forbid_ai_disclosure_in_rendered_text") is True:
        for field, value in scanned:
            if VISUAL_AI_TEXT_RE.search(value):
                failures.append(f"on_screen_ai_text:{field}")

    return {
        "ok": not failures,
        "failures": failures,
        "scanned_fields": len(scanned),
        "disclosure_surfaces": policy["allowed_disclosure_surfaces"],
        "raster_ocr_claimed": policy.get("raster_ocr_claimed") is True,
        "scope": "renderer-owned text layers only; generated raster images are not OCR-verified",
        "authorizes_publish": False,
    }

if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
try:
    from scripts.content_safety_checks import fearbait_terms
    from scripts.viral_caption_seo_framework import validate_caption_seo_package
except ModuleNotFoundError:
    from content_safety_checks import fearbait_terms
    from viral_caption_seo_framework import validate_caption_seo_package


def evaluate_asset(asset: dict[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    if not isinstance(asset, dict):
        return {"ok": False, "failures": ["asset is not an object"]}
    visual_gate = evaluate_visible_text(asset)
    failures.extend(visual_gate.get("failures", []))
    # Owner red lines (2026-12-18): banned visual fallbacks (photos/footage/
    # clips substituting animation, slideshow, zoom-pan, Wikimedia) are
    # refused in every path. Cancelled-identity tokens are refused at the
    # production boundary (identity-bound drafts only): the frozen generator
    # stamps its legacy brand in raw self-QC output by contract, and the
    # identity-migration step must scrub every token before binding.
    if asset.get("identity_bound") is True:
        for hit in _cancelled_identity_hits(asset):
            failures.append(f"cancelled_identity_token:{hit}")
    for key_path in _banned_fallback_keys(asset):
        failures.append(f"banned_visual_fallback_key:{key_path}")
    if asset.get("draft_placeholder") is not False:
        failures.append("draft_placeholder must be explicitly false for production-ready Instagram content")

    caption = asset.get("caption")
    if not isinstance(caption, str) or not caption.strip():
        failures.append("missing caption")
    else:
        if len(caption) > MAX_CAPTION_CHARS:
            failures.append(f"caption exceeds {MAX_CAPTION_CHARS} characters")
        if fearbait_terms(caption):
            failures.append("caption contains a banned fear/diagnosis-bait term")

    # Disclosure is mandatory in the post caption/description metadata only.
    # evaluate_visible_text independently rejects that disclosure in renderer-owned
    # text layers; a metadata flag cannot excuse an on-screen disclosure.
    disclosed = bool(asset.get("disclosed_as_ai") is True)
    disclosure_texts: list[str] = []
    allowed_surfaces = set(_visual_policy().get("allowed_disclosure_surfaces", [])) & {"caption", "description", "metadata"}
    for surface in allowed_surfaces:
        value = asset.get(surface)
        if isinstance(value, str):
            disclosure_texts.append(value)
        elif isinstance(value, dict):
            disclosure_texts.extend(str(v) for v in value.values() if isinstance(v, str))
    marker_present = any(AI_DISCLOSURE_RE.search(text) for text in disclosure_texts)
    if not disclosed or not marker_present:
        failures.append("missing explicit AI/animated disclosure in caption, description or metadata")

    if asset.get("source_channel") is not None:
        failures.append("Instagram source policy allows original Instagram assets only; cross-channel reuse is blocked")

    if "caption_seo" in asset:
        seo_report = validate_caption_seo_package(
            asset.get("caption_seo"),
            expected_channel="Instagram",
            expected_caption=caption if isinstance(caption, str) else None,
        )
        failures.extend(f"caption_seo: {failure}" for failure in seo_report["failures"])

    return {"ok": not failures, "failures": failures, "visual_text_gate": visual_gate}


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "failures": ["usage: instagram_quality_gate.py <draft-manifest.json>"]}))
        return 2
    path = Path(sys.argv[1])
    try:
        asset = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "failures": [f"unreadable manifest: {type(exc).__name__}"]}))
        return 2
    report = evaluate_asset(asset)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
