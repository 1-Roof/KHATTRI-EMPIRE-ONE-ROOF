#!/usr/bin/env python3
"""Generate ONE owner-facing production scoreboard.

Reads only committed state and the already-existing verifiers:

* ``scripts/ultimate_status.py`` -> system integrity + mission completion
* ``state/one-roof-live.json``   -> live cloud 24/7 readiness and lane states
* per-lane autopilot state files -> why a lane has produced nothing

It never invents a percentage. Every number in the output is copied from a
verifier or from a state file, and every blocked lane carries the exact reason
string that blocked it. Missing input is reported as ``UNKNOWN``, never green.

Outputs (both committed by the scheduled workflow):

* ``state/production-readiness.json`` — machine truth
* ``docs/SCOREBOARD.md``             — one page, plain language
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "PRODUCTION_SCOREBOARD_V1"

LANES: tuple[tuple[str, str, str], ...] = (
    ("CH1", "YouTube — unfortunately human", "state/ch1-publish-approvals.json"),
    ("CH2", "YouTube — Toonbaazi", "state/ch2-autopilot-state.json"),
    ("CH3", "YouTube — CH3 shorts", "state/ch3-topic-rotation.json"),
    ("FACEBOOK", "Facebook", "state/facebook-autopilot-state.json"),
    ("INSTAGRAM", "Instagram", "state/instagram-topic-rotation.json"),
    ("TELEGRAM", "Telegram approval gate", "state/token-lifecycle-status.json"),
)


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _run_ultimate(root: Path, timeout: int = 300) -> dict[str, Any]:
    """Run the existing verifier and return its report, or {} if it failed."""
    try:
        completed = subprocess.run(
            [sys.executable, str(root / "scripts" / "ultimate_status.py")],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if completed.returncode != 0:
        return {}
    try:
        report = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {}
    return report if isinstance(report, dict) else {}


def _approval_counts(path: Path) -> dict[str, int]:
    doc = _load(path)
    requests = doc.get("requests")
    counts = {"approved": 0, "pending": 0, "rejected": 0}
    if not isinstance(requests, dict):
        return counts
    for record in requests.values():
        if not isinstance(record, dict):
            continue
        status = record.get("status")
        if status in counts:
            counts[status] += 1
    return counts


def lane_rows(root: Path, live: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per lane: real state, plus the exact reason it is blocked."""
    live_lanes = live.get("lane_states") if isinstance(live.get("lane_states"), dict) else {}
    rows: list[dict[str, Any]] = []
    for key, label, state_path in LANES:
        if key == "TELEGRAM":
            # Telegram has no publishing lane in the container probe; it is a gate.
            live_state = "GATE_TOKEN_ALIVE" if live_lanes.get("CH1") else "UNKNOWN"
        else:
            candidate = live_lanes.get(key)
            live_state = candidate if isinstance(candidate, str) else "UNKNOWN"
        raw = _load(root / state_path)
        reason = ""
        evidence = ""
        if key == "CH2":
            if raw.get("blocked_before_render") is True:
                reason = str(raw.get("reason") or "blocked_before_render")
                evidence = f"stage={raw.get('stage')} at {raw.get('checked_at_utc')}"
            else:
                evidence = f"last checked {raw.get('checked_at_utc', 'unknown')}"
        elif key == "CH1":
            counts = _approval_counts(root / state_path)
            evidence = f"approved={counts['approved']} pending={counts['pending']} rejected={counts['rejected']}"
            reason = "" if counts["approved"] else "no_approved_request_yet"
        elif key == "TELEGRAM":
            lane = ((raw.get("lanes") or {}).get("Telegram") or {})
            evidence = f"token={lane.get('mode', 'unknown')} at {raw.get('checked_at_utc', 'unknown')}"
            reason = "" if lane.get("ok") is True else "telegram_runtime_env_missing_in_cloud"
        else:
            evidence = f"status={raw.get('status') or raw.get('schema') or 'no state file'}"
            if not raw:
                reason = "state_file_missing"
        rows.append({
            "lane": key,
            "label": label,
            "state_file": state_path,
            "live_state": live_state,
            "publish_authorized": False,
            "reason": reason,
            "evidence": evidence,
        })
    return rows


# What blocks each lane, in plain words, and who can clear it. "agent" = the
# agent can land the evidence; "owner" = only the owner can decide; "mixed" =
# the agent prepares it and the owner says yes.
LANE_BLOCKERS: dict[str, dict[str, str]] = {
    "ch1": {"blocker": "publish receipts (owner run) not recorded", "who": "mixed"},
    "ch2": {"blocker": "7 creative/owner checks + 1 technical QC pending", "who": "mixed"},
    "ch3": {"blocker": "no live research feed wired yet", "who": "agent"},
    "facebook": {"blocker": "waits on a released CH2 master", "who": "agent"},
    "instagram": {"blocker": "independent IG content not produced yet", "who": "agent"},
    "telegram": {"blocker": "bot token alive, approval gate waiting on the owner",
                 "who": "mixed"},
    "trading": {"blocker": "locked by canon on purpose", "who": "owner"},
}
def _ch3_feed_blocker(root: Path) -> str:
    """Evidence-driven CH3 blocker, checked at build time.

    The static ``LANE_BLOCKERS`` text claims the live research feed is not
    wired yet. That was true once; today the feed code, its scheduled
    workflow and a fresh draft-bound fetch receipt exist, so repeating the
    static line makes the scoreboard lie about a finished pending item.
    Reuse the dispatch layer's own wiring check (never a second definition
    of "wired"): when code + workflow are proven present, say what actually
    remains (receipt validity, then the hash-bound agent source review,
    then human independent review + publish GO).
    Anything unprovable from this root falls back to the static text.
    """
    static = LANE_BLOCKERS["ch3"]["blocker"]
    try:
        root_text = str(ROOT)
        if root_text not in sys.path:
            sys.path.insert(0, root_text)
        from scripts import empire_agent_dispatch as dispatch

        wiring = dispatch.ch3_feed_wiring(root)
    except Exception:  # pragma: no cover - best effort, never invent wiring
        return static
    if not (wiring.get("code_present") and wiring.get("workflow_invokes_feed")):
        return static
    if wiring.get("live_fetch_verified"):
        if wiring.get("agent_source_review_recorded"):
            # An AI agent fetched the cited live source and compared the
            # exact draft against it (state/ch3-agent-source-review.json,
            # hash-bound). That is recorded agent evidence only: the CH3
            # gates still keep fact_accuracy_verified false, and the human
            # independent review + owner publish GO remain pending.
            return ("live fetch verified; agent source review recorded vs live "
                    "source, human independent review + publish GO pending")
        return ("fresh workflow fetch and citation coverage verified; independent "
                "source truth review remains unverified")
    return ("feed code + scheduled workflow are wired; fresh fetch receipt "
            "missing/invalid and independent source/fact-check remain unverified")


def _instagram_content_blocker(root: Path) -> str:
    """Evidence-driven Instagram blocker, checked at build time.

    Same disease as the old CH3 line: the static text claims independent
    IG content is "not produced yet", but the canonical IG render plus its
    bound non-placeholder draft are committed proof that production
    happened. Production is NOT clearance: the rights ledger is read
    live (inventoried-but-unverified assets and recorded-cleared assets
    are named differently; an empty/absent template stays unverified),
    and an A/V viewing verdict counts only when its
    recorded video_sha256 matches the canonical render bytes (the review
    gate binds verdicts by sha — a FAIL recorded for a superseded review
    encode does not describe today's canonical file, and then no bound
    verdict exists at all). When the produced-evidence pair exists, name
    what really remains; otherwise keep the static text. A bound FAIL
    viewing verdict always wins over a bound recorded pass — a lane
    needs a cleared pass, not an average. Only the exact canonical
    candidate names count (the CH2 master rule).
    """
    static = LANE_BLOCKERS["instagram"]["blocker"]
    media = root / "instagram" / "production" / "rendered" / "IG-DAILY-LATEST.mp4"
    draft_path = root / "instagram" / "production" / "drafts" / "IG-DAILY-LATEST.json"
    try:
        if not media.is_file() or media.stat().st_size == 0:
            return static
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return static
    if not isinstance(draft, dict) or draft.get("draft_placeholder") is not False \
            or not str(draft.get("topic_id") or ""):
        return static
    try:
        actual_sha = hashlib.sha256(media.read_bytes()).hexdigest()
    except OSError:
        return static
    verdicts: list[str] = []
    unbound_verdicts = 0
    evidence_dir = root / "instagram" / "production" / "evidence"
    gates = sorted(evidence_dir.glob("*-av-gate.json")) if evidence_dir.is_dir() else []
    for gate in gates:
        try:
            data = json.loads(gate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        verdict = str(data.get("verdict") or "")
        if not verdict:
            continue
        if str(data.get("video_sha256") or "") == actual_sha:
            verdicts.append(verdict)
        else:
            unbound_verdicts += 1
    rights_phrase = "rights unverified"
    try:
        ledger = json.loads((root / "instagram" / "production" / "rights-ledger.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ledger = {}
    ledger_assets = ledger.get("assets") if isinstance(ledger, dict) else None
    if isinstance(ledger_assets, list) and ledger_assets:
        def _row_cleared(row: object) -> bool:
            return isinstance(row, dict) and str(row.get("rights_state") or "").strip().upper() in ("VERIFIED", "CLEARED")

        if ledger.get("all_assets_cleared") is True and all(_row_cleared(r) for r in ledger_assets):
            rights_phrase = "rights recorded cleared in ledger"
        else:
            rights_phrase = "rights unverified (assets inventoried by sha, none cleared)"
    if "FAIL_VIEWING" in verdicts:
        return ("independent IG content produced; A/V viewing failed (sound unheard, "
                "reference-match needs work), " + rights_phrase + ", publish GO pending")
    if verdicts:
        return ("independent IG content produced and A/V viewing recorded; "
                + rights_phrase + ", publish GO pending")
    if unbound_verdicts:
        return ("independent IG content produced; no A/V verdict bound to the "
                "canonical render (recorded verdict covers a different encode), "
                + rights_phrase + ", publish GO pending")
    return ("independent IG content produced; cleared A/V pass not recorded, "
            + rights_phrase + ", publish GO pending")


def _facebook_blocker(root: Path) -> str:
    """Evidence-driven Facebook blocker, checked at build time.

    The static text says FB only "waits on a released CH2 master". That
    release dependency is real, but it hides finished production: the
    canonical FB first-post cut is committed with a sha-bound manifest
    (exact bytes, size and QC pass recorded today) and a bound
    non-placeholder draft whose rendered sha matches the file on disk.
    Production is NOT release clearance — the cut's source is the CH2
    EP01 preview, whose public release still needs owner approval, and
    page binding + publish GO remain. So when every bind verifies, name
    what really remains; any mismatch falls back to the static text.
    """
    static = LANE_BLOCKERS["facebook"]["blocker"]
    media = root / "facebook" / "production" / "rendered" / "FB-FIRST-POST.mp4"
    manifest_path = root / "facebook" / "production" / "first-post-manifest.json"
    draft_path = root / "facebook" / "production" / "drafts" / "FB-FIRST-POST.json"
    rel_media = "facebook/production/rendered/FB-FIRST-POST.mp4"
    try:
        raw = media.read_bytes()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return static
    if not raw or not isinstance(manifest, dict) or not isinstance(draft, dict):
        return static
    actual_sha = hashlib.sha256(raw).hexdigest()
    if not str(manifest.get("post_id") or "") \
            or manifest.get("video_path") != rel_media \
            or manifest.get("video_sha256") != actual_sha \
            or manifest.get("video_size_bytes") != len(raw) \
            or manifest.get("qc_state") != "pass":
        return static
    if draft.get("draft_placeholder") is not False \
            or draft.get("rendered_video_path") != rel_media \
            or draft.get("rendered_sha256") != actual_sha \
            or draft.get("rendered_size_bytes") != len(raw) \
            or not str(draft.get("source_asset") or ""):
        return static
    return ("FB first-post cut produced from CH2 preview segment (sha-bound QC "
            "pass recorded); released CH2 master, page binding and publish GO pending")


def _ch2_blocker(root: Path) -> str:
    """Evidence-driven CH2 blocker, counted from review-status.json live.

    The static text hardcodes "7 creative/owner checks + 1 technical QC
    pending". The review file today says otherwise: 7 checks pending
    (independent/platform/mobile reviews, waiting-evidence items and the
    owner story approval) and ``render_technical_qc`` already ``pass``
    with a measurement receipt bound. Counting live keeps the line true
    when checks clear; an unreadable review file falls back to static.
    """
    static = LANE_BLOCKERS["ch2"]["blocker"]
    counts = ch2_review_counts(root)
    if counts.get("checks_total") is None:
        return static
    pending = list(counts.get("pending") or [])
    tech_pending = "render_technical_qc" in pending
    creative_n = len(pending) - (1 if tech_pending else 0)
    try:
        review = json.loads(
            (root / "toonbaazi" / "production" / "episodes" / "tb-s01e01"
             / "review-status.json").read_text(encoding="utf-8"))
        tech_value = str((review.get("checks") or {}).get("render_technical_qc") or "")
    except (OSError, ValueError, AttributeError):
        tech_value = ""
    if tech_pending or (tech_value and tech_value != "pass"):
        if creative_n:
            return (f"{creative_n} creative/owner checks pending "
                    "+ 1 technical QC pending")
        return "1 technical QC pending"
    if tech_value == "pass":
        if creative_n:
            return f"{creative_n} creative/owner checks pending (technical QC passed)"
        return "no review checks pending (technical QC passed)"
    if creative_n:
        return f"{creative_n} creative/owner checks pending"
    return "no review checks pending"


def _ch1_blocker(root: Path) -> str:
    """Evidence-driven CH1 blocker, counted from the published-takes ledger.

    The static text says publish receipts are "not recorded" — flatly,
    forever. The ledger ``state/ch1-published-takes.json`` disagrees in
    part: owner-run takes carry real platform video ids with distinct
    publish timestamps, while a seeded backfill subset (sourced from
    approvals, one shared midnight timestamp) has empty video ids and
    is NOT receipt evidence. Count both honestly; a missing/unreadable
    ledger falls back to the static text. Publishing further still
    waits on the owner GO (band stays band).
    """
    static = LANE_BLOCKERS["ch1"]["blocker"]
    try:
        data = json.loads(
            (root / "state" / "ch1-published-takes.json").read_text(encoding="utf-8"))
        entries = data.get("entries") if isinstance(data, dict) else None
    except (OSError, ValueError):
        return static
    if not isinstance(entries, list) or not entries:
        return static
    receipts_n = sum(1 for e in entries
                     if isinstance(e, dict) and str(e.get("video_id") or "").strip())
    seeded_n = sum(1 for e in entries
                   if isinstance(e, dict) and not str(e.get("video_id") or "").strip())
    if receipts_n:
        if seeded_n:
            return (f"publish receipts recorded for {receipts_n} takes; "
                    f"{seeded_n} seeded entries lack video receipts, "
                    "owner publish GO pending")
        return (f"publish receipts recorded for {receipts_n} takes; "
                "owner publish GO pending")
    return ("no video publish receipts recorded (seeded ledger only); "
            "owner publish GO pending")


def _telegram_blocker(root: Path) -> str:
    """Evidence-driven Telegram blocker, counted from live state files.

    The static text bundles two claims: "bot token alive" (still true —
    the token attestation says ok/BOT_ALIVE today) and "approval gate
    waiting on the owner" (stale: the approval ledger counts zero
    pending requests, every record already decided). Count the queue
    live like the CH1 evidence string does; publishing still waits on
    the owner GO. Unreadable state falls back to the static text.
    """
    static = LANE_BLOCKERS["telegram"]["blocker"]
    doc = _load(root / "state" / "token-lifecycle-status.json")
    lane = (doc.get("lanes") or {}).get("Telegram") if isinstance(doc, dict) else None
    if not isinstance(lane, dict) or "ok" not in lane:
        return static
    counts = _approval_counts(root / "state" / "ch1-publish-approvals.json")
    if lane.get("ok") is True and lane.get("mode") == "BOT_ALIVE":
        if counts["pending"]:
            return (f"bot token alive; approval gate waiting on owner "
                    f"({counts['pending']} pending, {counts['approved']} approved)")
        return (f"bot token alive; approval queue empty "
                f"(approved={counts['approved']}, pending=0), publish GO pending")
    mode = str(lane.get("mode") or "unknown")
    return f"bot token not alive (mode={mode}); approval gate pending"


VIDEO_SUFFIXES = (".mp4", ".mov", ".mkv", ".webm")


def ch2_master_media(root: Path = ROOT) -> dict[str, Any]:
    """Count only exact-candidate CH2 master encodes, never arbitrary videos.

    Media from other lanes, generic artifacts, previews, drafts and files with
    an ambiguous episode/name cannot satisfy the active episode's master bar.
    This is only a media-presence signal, not a rights, QC or publishing pass.
    """
    found: list[str] = []
    target = root / "toonbaazi" / "output" / "tb-s01e01"
    if target.is_dir():
        for path in target.iterdir():
            if not path.is_file() or path.suffix.lower() not in VIDEO_SUFFIXES:
                continue
            name = path.stem.lower().replace("_", "-").replace(" ", "-")
            if ("tb-s01e01" not in name or "master" not in name
                    or any(token in name for token in ("sample", "fixture", "preview", "draft", "proxy"))):
                continue
            found.append(path.relative_to(root).as_posix())
    return {"master_files": sorted(found)[:10], "master_count": len(found),
            "release_possible": bool(found),
            "rule": "only tb-s01e01 master-named video files directly in its CH2 output directory count; media presence does not mean clearance"}


def ch2_review_counts(root: Path = ROOT) -> dict[str, Any]:
    review = root / "toonbaazi" / "production" / "episodes" / "tb-s01e01" / "review-status.json"
    try:
        data = json.loads(review.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"checks_exact_pass": None, "checks_total": None, "pending": []}
    checks = data.get("checks") if isinstance(data, dict) else None
    if not isinstance(checks, dict):
        return {"checks_exact_pass": None, "checks_total": None, "pending": []}
    passed = sorted(name for name, value in checks.items() if value == "pass")
    pending = sorted(name for name in checks if name not in passed)
    return {"checks_exact_pass": len(passed), "checks_total": len(checks),
            "pending": pending}


def honest_next_action(breakdown: dict[str, Any], media: dict[str, Any],
                       review: dict[str, Any]) -> dict[str, Any]:
    """The highest-value action that can actually be taken, in plain words."""
    gaps: list[tuple[int, str, str]] = []
    for area, milestones in (breakdown or {}).items():
        for name, row in (milestones or {}).items():
            if isinstance(row, dict) and not row.get("passed"):
                cost = (row.get("possible") or 0) - (row.get("earned") or 0)
                gaps.append((int(cost), f"{area}.{name}", str(name)))
    gaps.sort(reverse=True)
    if not media.get("release_possible"):
        points = next((c for c, _, name in gaps if name == "production_receipts"), 0)
        return {"action": "render the CH2 ep01 master (no video file exists yet)",
                "who": "agent + owner gates", "points_available": points,
                "why": "without a real master nothing can be released, so CH2, IG and FB stay blocked"}
    if review.get("pending"):
        points = next((c for c, _, name in gaps if name == "release_ready"), 0)
        return {"action": f"clear the next review check: {review['pending'][0]}",
                "who": "agent", "points_available": points,
                "why": "it is the cheapest remaining CH2 blocker"}
    if gaps:
        cost, label, _ = gaps[0]
        return {"action": f"earn {label}", "who": "agent",
                "points_available": cost, "why": "largest remaining point value"}
    return {"action": "nothing blocking", "who": "agent", "points_available": 0,
            "why": "all milestones passed"}


def blocked_lane_count() -> dict[str, Any]:
    """Count lanes whose own gate says they are NOT live.

    ``lanes_live`` in this scoreboard counts lanes that are packaged, which reads
    like "live on YouTube" and is not the same thing. This adds the honest
    counter so the owner sees both numbers side by side instead of one
    flattering one.
    """
    try:
        # When this file runs as a script, sys.path[0] is ``scripts/`` and a
        # package import fails; add the repository root so the lane gate is
        # always reachable instead of silently degrading to "no number".
        root = str(ROOT)
        if root not in sys.path:
            sys.path.insert(0, root)
        from scripts import one_roof_lane_status
        status = one_roof_lane_status.build_status()
    except Exception:  # pragma: no cover - best effort, never invent a number
        return {"blocked": None, "total": None, "states": {}}
    lanes = status.get("lanes") or []
    states = {str(row.get("lane")): str(row.get("status")) for row in lanes if isinstance(row, dict)}
    blocked = sum(1 for state in states.values()
                  if not state.startswith(("LIVE", "ACTIVE")))
    return {"blocked": blocked, "total": len(states), "states": states}


def build(root: Path = ROOT, *, generated_at: str | None = None) -> dict[str, Any]:
    live = _load(root / "state" / "one-roof-live.json")
    ultimate = _run_ultimate(root)
    no_laptop = live.get("no_laptop_24x7") if isinstance(live.get("no_laptop_24x7"), dict) else {}
    live_pct = live.get("no_laptop_24x7_percent")
    if not isinstance(live_pct, (int, float)):
        live_pct = no_laptop.get("percent") if isinstance(no_laptop.get("percent"), (int, float)) else None
    # The container probe only says the web service answers. Once the heartbeat has
    # looked at how each lane's last run ended, that share is the 24/7 number.
    beat = _load(root / "state" / "workflow-heartbeat.json")
    container_pct = live_pct
    if beat.get("run_history_checked_at_utc") and isinstance(beat.get("percent"), (int, float)):
        live_pct = beat["percent"]

    integrity = ultimate.get("system_integrity_score")
    mission = ultimate.get("mission_completion_score")
    stale: dict[str, str] = {}
    if not isinstance(integrity, int) or not isinstance(mission, int):
        # The verifier needs the full tree, which an embedded/partial checkout may
        # not have. Never invent a number: carry the last committed value forward
        # and mark it stale with the time it was measured.
        previous = _load(root / "state" / "production-readiness.json")
        prev_numbers = previous.get("numbers") if isinstance(previous.get("numbers"), dict) else {}
        prev_at = previous.get("generated_at_utc")
        if isinstance(prev_numbers.get("build_percent"), int):
            integrity = prev_numbers["build_percent"]
            stale["build_percent"] = str(prev_at or "unknown")
        if isinstance(prev_numbers.get("mission_percent"), int):
            mission = prev_numbers["mission_percent"]
            stale["mission_percent"] = str(prev_at or "unknown")

    build_checks = ultimate.get("integrity_checks") if isinstance(ultimate.get("integrity_checks"), dict) else {}
    build_failed = sorted(name for name, ok in build_checks.items() if ok is not True)

    rows = lane_rows(root, live)
    for row in rows:
        extra = LANE_BLOCKERS.get(str(row.get("lane", "")).lower(), {})
        row["blocker"] = extra.get("blocker", "unknown")
        row["only_owner_can_clear"] = extra.get("who", "agent")
        if str(row.get("lane", "")).upper() == "CH3":
            row["blocker"] = _ch3_feed_blocker(root)
        elif str(row.get("lane", "")).upper() == "INSTAGRAM":
            row["blocker"] = _instagram_content_blocker(root)
        elif str(row.get("lane", "")).upper() == "FACEBOOK":
            row["blocker"] = _facebook_blocker(root)
        elif str(row.get("lane", "")).upper() == "CH2":
            row["blocker"] = _ch2_blocker(root)
        elif str(row.get("lane", "")).upper() == "CH1":
            row["blocker"] = _ch1_blocker(root)
        elif str(row.get("lane", "")).upper() == "TELEGRAM":
            row["blocker"] = _telegram_blocker(root)
    media = ch2_master_media(root)
    review = ch2_review_counts(root)
    lanes_blocked = blocked_lane_count()
    live_channels = sum(1 for row in rows if row["live_state"] not in ("UNKNOWN", "NOT_PACKAGED", "NOT_PACKAGED_IN_CONTAINER"))

    score = {
        "schema": SCHEMA,
        "generated_at_utc": generated_at or _utc_now(),
        "title": "KHATTRI EMPIRE — production scoreboard",
        "numbers": {
            "live_24x7_percent": live_pct,
            "build_percent": integrity,
            "mission_percent": mission,
        },
        "meaning": {
            "live_24x7": "How many lanes ran without a laptop and ended in success? Free schedule, not guaranteed 24/7.",
            "build": "Is the code, gates and test suite healthy?",
            "mission": "Is the business goal actually achieved (published, released, paid)?",
        },
        "cloud": {
            "endpoint": live.get("endpoint"),
            "container_checkpoints_percent": container_pct,
            "container_live": live.get("container_live"),
            "contracts_valid": live.get("contracts_valid"),
            "state": live.get("one_roof_state"),
            "observed_at_utc": live.get("observed_at_utc"),
            "checkpoints": no_laptop.get("checkpoints") or {},
            "missing_checkpoints": live.get("missing_checkpoints") or [],
            "passed": live.get("no_laptop_24x7_passed"),
            "total": live.get("no_laptop_24x7_total"),
        },
        "numbers_stale_from": stale,
        "build_failed_checks": build_failed,
        "lanes": rows,
        "lanes_live": live_channels,
        "lanes_total": len(rows),
        "lanes_packaged_note": ("lanes_live counts packaged lanes, not YouTube-live lanes; "
                                "see lanes_blocked for lanes whose gate refuses to go live"),
        "lanes_blocked": lanes_blocked["blocked"],
        "lane_states": lanes_blocked["states"],
        "mission_breakdown": ultimate.get("mission_breakdown") or {},
        "blockers": ultimate.get("blockers") or [],
        "ch2_review": review,
        "ch2_media": media,
        "next_best_action": honest_next_action(ultimate.get("mission_milestones") or {},
                                              media, review),
        "truth": (
            "Every number is copied from a committed verifier or state file. "
            "A missing input is UNKNOWN, never green. A lane is never called live "
            "because a plan exists, and audio samples are not counted as a released "
            "master. This file never authorizes publishing and performs no uploads."
        ),
        "publish_authorized": False,
        "uploads_performed": 0,
    }
    return score


def _fmt(value: Any, suffix: str = "%") -> str:
    return f"{value}{suffix}" if isinstance(value, (int, float)) else "UNKNOWN"


def render_markdown(score: dict[str, Any]) -> str:
    numbers = score["numbers"]
    cloud = score["cloud"]
    lines = [
        "# Scoreboard — one page, no black boxes",
        "",
        f"Generated: `{score['generated_at_utc']}`",
        "",
        "## Three numbers, three different questions",
        "",
        "| Number | Value | What it answers |",
        "|---|---|---|",
        f"| 🏗️ Build health | **{_fmt(numbers['build_percent'])}** | code, gates, tests theek hain? |",
        f"| 🎯 Mission | **{_fmt(numbers['mission_percent'])}** | business goal pura hua? |",
        f"| ⚡ Lane readiness — NOT LIVE (publish OFF) | **{_fmt(numbers['live_24x7_percent'])}** | kitni lanes ke paas fresh evidence hai? **Kuch bhi live/published nahi hai — publishing OFF hai jab tak owner alag GO na de.** (free schedule, guarantee nahi) |",
        "",
        "Numbers alag hain kyunki sawaal alag hain. Koi bhi number doosre ko replace nahi karta.",
        "",
        *([f"> ⏳ Ye number purane verifier run se hain ({stamp}) — naya run is checkout me nahi chala."
           for stamp in [", ".join(sorted(set(score['numbers_stale_from'].values())))]]
          if score.get("numbers_stale_from") else []),
        "",
        "## One roof — lanes, honestly",
        "",
        f"Packaged: **{score['lanes_live']}/{score['lanes_total']}** · "
        f"blocked by their own gate: **{_fmt(score.get('lanes_blocked'), '')}**",
        "",
        "| Lane | State | Blocker | Kaun clear karega |",
        "|---|---|---|---|",
        *[f"| {row.get('lane')} | `{row.get('live_state')}` | {row.get('blocker', 'unknown')} "
          f"| {row.get('only_owner_can_clear', 'agent')} |" for row in score["lanes"]],
        "",
        f"CH2 review: **{score['ch2_review'].get('checks_exact_pass')}/"
        f"{score['ch2_review'].get('checks_total')}** checks pass · "
        f"master videos in repo: **{score['ch2_media']['master_count']}**",
        "",
        f"**NEXT:** {score['next_best_action']['action']} "
        f"(+{score['next_best_action']['points_available']} pts, {score['next_best_action']['who']})",
        "",
        "## Cloud",
        "",
        f"- endpoint: `{cloud.get('endpoint')}`",
        f"- container reachable (service check only; NOT LIVE / publish OFF): `{cloud.get('container_live')}`",
        f"- contracts valid: `{cloud.get('contracts_valid')}`",
        f"- state: `{cloud.get('state')}`",
        f"- observed: `{cloud.get('observed_at_utc')}`",
        f"- no-laptop checkpoints: `{cloud.get('passed')}/{cloud.get('total')}`",
        "",
        "## Channels",
        "",
        "| Channel | Lane state (publish OFF) | Reason if blocked | Evidence |",
        "|---|---|---|---|",
    ]
    for row in score["lanes"]:
        lines.append(
            f"| {row['label']} | `{row['live_state']}` | "
            f"{row['reason'] or '—'} | {row['evidence']} |"
        )
    lines += ["", "## Build checks that are failing", ""]
    failed = score["build_failed_checks"]
    if failed:
        lines += [f"- `{name}`" for name in failed]
    else:
        lines.append("- none")
    lines += ["", "## Mission breakdown", ""]
    breakdown = score["mission_breakdown"]
    if breakdown:
        lines += ["| Area | Earned | Possible |", "|---|---|---|"]
        for area, row in breakdown.items():
            lines.append(f"| {area} | {row.get('earned')} | {row.get('possible')} |")
    else:
        lines.append("- UNKNOWN (verifier unavailable)")
    lines += ["", "## Blockers (verbatim from the verifier)", ""]
    blockers = score.get("blockers") or []
    lines += [f"- {item}" for item in blockers] or ["- none"]
    lines += ["", "---", "", score["truth"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json-out", type=Path, default=ROOT / "state" / "production-readiness.json")
    parser.add_argument("--markdown-out", type=Path, default=ROOT / "docs" / "SCOREBOARD.md")
    parser.add_argument("--skip-verifier", action="store_true",
                        help="read the previously committed verifier output only (no subprocess)")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    score = build(root)
    if args.skip_verifier:
        score["numbers"]["build_percent"] = None
        score["numbers"]["mission_percent"] = None
        score["build_failed_checks"] = []
        score["mission_breakdown"] = {}

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(score, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.write_text(render_markdown(score), encoding="utf-8")
    print(json.dumps({"ok": True, "numbers": score["numbers"],
                      "lanes_live": score["lanes_live"], "lanes_total": score["lanes_total"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
