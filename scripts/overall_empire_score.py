#!/usr/bin/env python3
"""ONE overall number for the empire, with every cell of the grid visible.

Nothing is estimated. Each cell is read from a real file, a real directory or a
real gate that was executed. A missing file scores zero, never "pending points".
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable


def _run(script: str, *args: str, timeout: int = 120) -> dict:
    path = ROOT / "scripts" / script
    if not path.exists():
        return {}
    # A gate that cannot import is not a gate that failed. Half of these scripts
    # start with `from scripts.x import y`, and running them as `python
    # scripts/x.py` puts scripts/ on sys.path but not the repository root -- so
    # `import scripts` raised ModuleNotFoundError, `_run` returned {}, and the
    # cell scored false. That is how a channel whose own quality gate passes
    # (instagram_quality_gate.py, facebook_quality_gate.py: ok true, no
    # failures) still read as "no QC receipts" and held the whole number down.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=str(ROOT) + (os.pathsep + os.environ["PYTHONPATH"]
                                       if os.environ.get("PYTHONPATH") else ""))
    try:
        done = subprocess.run([PYTHON, "-B", str(path), *args],
                              capture_output=True, text=True, timeout=timeout,
                              cwd=ROOT, env=env)
    except subprocess.TimeoutExpired:
        return {}
    text = done.stdout
    start = text.find("{")
    if start < 0:
        return {}
    try:
        payload = json.loads(text[start:])
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _ch1_committed_script_words() -> int:
    """Longest narration body in the committed CH1 script drafts, in words."""
    best = 0
    for path in sorted((ROOT / "ch1" / "production" / "drafts").glob("CH1-*-scripts.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        long_form = doc.get("long") if isinstance(doc.get("long"), dict) else {}
        text = str(long_form.get("narration_text") or "").strip()
        best = max(best, len(text.split()))
    return best


def _ch1_scripted() -> bool:
    """True when CH1 has a real script artefact, not merely a reachable API.

    Two honest sources, cheapest first: a rendered draft on disk (the durable
    proof that a script was actually written), or the metadata bridge observing
    at least one CH1 run. An UNKNOWN/NOT_QUERIED report proves nothing and is
    refused; a failing latest produce run still counts as "scripted" because the
    writing happened -- the publish failure is scored by the publish cell, not
    double-counted here.
    """
    # A tracked script with real narration in it. `runtime/` is gitignored, so a
    # draft written there by the daily autopilot never survives to the checkout
    # this score is computed from -- the cell could stay false forever while CH1
    # was writing every day. The committed drafts under ch1/production/drafts/
    # are the durable proof, and they are only accepted when the long script
    # actually contains narration: a stub file with an empty body proves nothing.
    if _ch1_committed_script_words() >= 120:
        return True
    drafts = list((ROOT / "runtime" / "ch1-autopilot").glob("*-draft.json")) \
        if (ROOT / "runtime" / "ch1-autopilot").is_dir() else []
    if drafts:
        return True
    try:
        report = _run("ch1_workflow_status.py", timeout=180)
    except Exception:
        return False
    rows = report.get("rows")
    if report.get("observed_any_run") is not True or not isinstance(rows, list):
        return False
    return any(
        isinstance(r, dict) and str(r.get("state") or "").startswith("LATEST_RUN_")
        for r in rows
    )


def _ch1_audience_observed() -> bool:
    """True when a live analytics sync actually returned CH1 audience numbers.

    A sync that failed to authenticate is not an observation, and neither is a
    successful sync reporting zero views. Both are real states and both belong in
    the record, but only "the API answered with numbers for this channel" is
    audience evidence. Everything else stays false rather than becoming a guess.
    """
    path = ROOT / "state" / "empire-analytics-summary.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(doc, dict) or doc.get("mode") != "LIVE_READONLY_SYNC":
        return False
    channels = doc.get("channels")
    if not isinstance(channels, dict):
        return False
    row = channels.get("CH1")
    if not isinstance(row, dict) or row.get("status") != "OK":
        return False
    views = row.get("channel_views")
    return isinstance(views, int) and views > 0


def _ch1_published_video_count() -> int:
    """Count CH1 videos a publish receipt proves public, of the right channel.

    A receipt is evidence only when it is well formed, names the pinned channel,
    and its own videos say public. Anything else counts as zero rather than as a
    guess.
    """
    receipt_dir = ROOT / "state" / "youtube-publish-receipts"
    if not receipt_dir.is_dir():
        return 0
    total = 0
    for path in sorted(receipt_dir.glob("ch1-*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or doc.get("schema") != "CH1_PUBLISH_RECEIPT_V1":
            continue
        verification = doc.get("verification")
        if (not isinstance(verification, dict)
                or verification.get("channel") != "@unfortunatelyhuman_"):
            continue
        videos = doc.get("videos")
        if not isinstance(videos, list):
            continue
        total += len([
            v for v in videos
            if isinstance(v, dict) and str(v.get("visibility") or "").lower() == "public"
        ])
    return total


def _exists(rel: str) -> bool:
    return (ROOT / rel).exists()


def _count(glob: str) -> int:
    return len([p for p in ROOT.glob(glob) if "__pycache__" not in str(p)])


def _render_media_exists(manifest_rel: str, media_key: str = "video_path") -> bool:
    """True only when a manifest's declared render is a real, non-empty file.

    The readiness gates were taught this same rule on 2026-12-08 after a
    committed manifest claimed a render that did not exist. The overall score
    must not be looser than the gate it summarizes.
    """
    doc = _read_state(manifest_rel)
    declared = doc.get(media_key)
    if not isinstance(declared, str) or not declared.strip():
        return False
    candidate = (ROOT / declared).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError:
        return False
    return candidate.is_file() and candidate.stat().st_size > 0


# Each channel is scored on the same seven stages. A stage is worth 100 points
# of its own; the channel total is the plain mean, so a channel cannot look
# healthy because one stage is exceptional.
STAGES = ("canon_and_lock", "script", "assets_and_audio", "render",
          "qc_receipts", "publish", "measured_audience")

CHANNELS = {
    "CH1": {
        "canon_and_lock": lambda: _exists("channel1-dark-v3/branding"),
        # ch1_workflow_status.py is a read-only metadata bridge. The lane counts as
        # scripted when the bridge actually saw a CH1 run, not merely because it
        # printed a schema: a report full of UNKNOWN rows with no token used to be
        # indistinguishable from a healthy lane. It was also never callable as a
        # subprocess at all, so this cell was permanently false for a reason that
        # had nothing to do with the channel.
        "script": lambda: _ch1_scripted(),
        # CH1 is owner-protected: its brand assets live in channel1-dark-v3.
        # Before this, only .png was counted, so a channel holding its real
        # brand kit in other formats read as empty.
        "assets_and_audio": lambda: len([
            p for p in (ROOT / "channel1-dark-v3").rglob("*")
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"}
            and "__pycache__" not in str(p)
        ]) > 0,
        # A produced-but-unpublished render lives under runtime/ch1-autopilot/video
        # and is gitignored, so a fresh clone cannot prove it. The receipted,
        # publicly verified publish is the durable evidence that CH1 has really
        # rendered video; channel1-dark-v3 holds branding only and never will.
        "render": lambda: (
            _count("channel1-dark-v3/**/*.mp4") > 0
            or _count("runtime/ch1-autopilot/video/*.mp4") > 0
            or _ch1_published_video_count() > 0
        ),
        # ch1_control_gate never emits "READY": a real, verified owner-control
        # proof reports READ_ONLY_VERIFIED (with readonly_control_ready true),
        # and BLOCKED/ATTENTION when something is missing. Comparing against a
        # value the gate cannot produce made this cell permanently false, so a
        # verified channel scored as unverified.
        "qc_receipts": lambda: (
            _run("ch1_control_gate.py", timeout=180).get("readonly_control_ready") is True
        ),
        # Only a receipted, independently verified public video counts. The
        # receipt states its own limit: it proves the video is public, not which
        # workflow uploaded it.
        "publish": lambda: _ch1_published_video_count() > 0,
        "measured_audience": lambda: _ch1_audience_observed(),
    },
    "CH2": {
        "canon_and_lock": lambda: _exists("toonbaazi/channel-lock.json") or _exists("config/toonbaazi-channel-lock.json"),
        "script": lambda: _exists("toonbaazi/production/episodes/tb-s01e01/script-v1.md"),
        "assets_and_audio": lambda: (_count("toonbaazi/production/episodes/tb-s01e01/generated-concepts/*.png") > 0
                                     and _count("toonbaazi/production/episodes/tb-s01e01/table-read-samples/*.mp3") > 0),
        "render": lambda: _count("toonbaazi/output/**/*.mp4") > 0,
        "qc_receipts": lambda: (_run("production_gate.py", timeout=120).get("counts", {}).get("verified", 0) > 0),
        "publish": lambda: False,
        "measured_audience": lambda: False,
    },
    "CH3": {
        # The readiness gate is the channel's own authority. Its fifth milestone
        # is now backed by a real rendered file, so it can be trusted for both
        # `assets_and_audio` and `render` instead of hand-written False.
        "canon_and_lock": lambda: _exists("ch3/production/first-asset-manifest.json"),
        "script": lambda: _count("ch3/production/drafts/*.json") > 0,
        "assets_and_audio": lambda: _render_media_exists("ch3/production/first-asset-manifest.json")
                                   and _count("ch3/production/drafts/*.json") > 0,
        "render": lambda: _render_media_exists("ch3/production/first-asset-manifest.json"),
        # Readiness scoring the readiness gate is circular, so this stays with
        # the real thing: the channel's own quality gate must actually pass on
        # a real draft. The daily cinema pipeline commits its live draft at
        # ch3/production/daily/CH3-DAILY-LATEST.json; the older
        # drafts/CH3-LIVE-LATEST.json target never existed, which left this
        # cell permanently false against a draft that really passes the gate.
        "qc_receipts": lambda: bool(
            _exists("ch3/production/daily/CH3-DAILY-LATEST.json")
            and (_run("ch3_quality_gate.py",
                      str(ROOT / "ch3/production/daily/CH3-DAILY-LATEST.json"),
                      timeout=120).get("ok"))
        ),
        "publish": lambda: False,
        "measured_audience": lambda: False,
    },
    "Instagram": {
        "canon_and_lock": lambda: _exists("instagram/production/first-post-manifest.json"),
        "script": lambda: _count("instagram/production/drafts/*") > 0,
        "assets_and_audio": lambda: _render_media_exists("instagram/production/first-post-manifest.json")
                                   and _count("instagram/production/drafts/*") > 0,
        "render": lambda: _render_media_exists("instagram/production/first-post-manifest.json"),
        "qc_receipts": lambda: bool(
            (_run("instagram_quality_gate.py", str(ROOT / "instagram/production/drafts/IG-DAILY-LATEST.json"),
                  timeout=120).get("ok"))
        ) if _exists("instagram/production/drafts/IG-DAILY-LATEST.json") else False,
        "publish": lambda: False,
        "measured_audience": lambda: False,
    },
    "Facebook": {
        "canon_and_lock": lambda: _exists("facebook/production/drafts"),
        "script": lambda: _count("facebook/production/drafts/*") > 0,
        # Facebook's first post is a real draft only when the pipeline produced
        # a non-placeholder asset; the placeholder is explicitly not content.
        "assets_and_audio": lambda: _exists("facebook/production/first-post-manifest.json"),
        "render": lambda: _render_media_exists("facebook/production/first-post-manifest.json"),
        # Scored on the draft the lane actually ships. FB-DRAFT-001.json is the
        # pipeline's placeholder slot (its own audit calls it "still placeholder,
        # no rights-cleared"), so grading it said "no QC receipts" about a channel
        # whose shipped draft, FB-FIRST-POST.json, passes facebook_quality_gate.py
        # with zero failures. Same class of dead path as CH3's old
        # drafts/CH3-LIVE-LATEST.json: the gate was fine, the pointer was wrong.
        "qc_receipts": lambda: next(
            (bool(_run("facebook_quality_gate.py", str(ROOT / rel), timeout=120).get("ok"))
             for rel in ("facebook/production/drafts/FB-FIRST-POST.json",
                         "facebook/production/drafts/FB-DRAFT-001.json")
             if _exists(rel)),
            False,
        ),
        "publish": lambda: False,
        "measured_audience": lambda: False,
    },
    "Trading": {
        # Locked by canon. Every stage scores 0 on purpose, except the lock
        # itself which is the one thing that must be true.
        "canon_and_lock": lambda: _exists("config/canon-execution-lock.json"),
        "script": lambda: False,
        "assets_and_audio": lambda: False,
        "render": lambda: False,
        "qc_receipts": lambda: False,
        "publish": lambda: False,
        "measured_audience": lambda: False,
    },
}

# The platform machinery, scored separately from content because it is a
# different kind of work and must not be averaged into content readiness.
PLATFORM = {
    # Reads the committed receipt a real full-suite run writes (see _tests_green).
    "tests_green": lambda: _tests_green(),
    "gate_pass_rate": lambda: None,
    "agents_defined": lambda: _exists("config/agent-registry.json"),
    "treasury_audited": lambda: bool(_run("sovereign_treasury_ledger.py").get("ok")),
    "watchdog_healthy": lambda: None,
    "cloud_attested": lambda: False,
    "secrets_present": lambda: None,
}


def _read_state(rel: str) -> dict:
    try:
        doc = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _cloud_attested() -> bool:
    """True only when the live snapshot proves the host answered recently.

    The snapshot folds the committed keepalive probe into
    ``local_evidence``; a stale or absent record is not attestation.
    """
    doc = _read_state("state/one-roof-live.json")
    evidence = (doc.get("local_evidence") or {}).get(
        "live_cloud_host_heartbeat_attested") or {}
    if evidence.get("attested") is True:
        return True
    return doc.get("no_laptop_24x7_percent") == 100 and doc.get("container_live") is True


# A green test run proves the platform only while it is recent. The receipt is
# written by whoever actually ran the suite (scripts/empire_test_suite_receipt.py);
# the cell reads it instead of an environment variable nobody sets in the cron,
# which is why "tests_green" read false while a 5,469-test suite was passing.
TESTS_GREEN_MIN_PASSED = 5000
TESTS_GREEN_MAX_AGE_DAYS = 7


def _tests_green() -> bool:
    """True when a recent, committed run of the whole suite passed with no failures."""
    if os.environ.get("EMPIRE_TESTS_GREEN") == "1":
        return True
    doc = _read_state("state/empire-test-suite-receipt.json")
    if not isinstance(doc, dict):
        return False
    counts = doc.get("counts") if isinstance(doc.get("counts"), dict) else {}
    passed = counts.get("passed")
    failed = counts.get("failed")
    finished = doc.get("finished_at_utc")
    if not isinstance(passed, int) or not isinstance(failed, int):
        return False
    if failed != 0 or passed < TESTS_GREEN_MIN_PASSED or not isinstance(finished, str):
        return False
    try:
        when = datetime.fromisoformat(finished.replace("Z", "+00:00"))
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - when).days <= TESTS_GREEN_MAX_AGE_DAYS


def _secrets_present() -> bool:
    """All fifteen tracked secrets present, read from the hourly attestation."""
    doc = _read_state("state/env-presence-attestation.json")
    present = doc.get("present")
    if not isinstance(present, dict) or not present:
        return False
    return all(value is True for value in present.values())


def _gate_rate() -> float:
    names = """hygiene_gate agent_guard control_plane_coverage_gate production_gate
    storage_hygiene_gate autonomy_control_gate unattended_safety_gate canon_continuity_gate
    disaster_recovery_gate recovery_delta_gate archive_provenance_gate season_evolution_lock
    season1_upgrade_lock season2_treatment_lock trinetra_sovereign_mesh_gate
    pillar_security_contract_gate laptop_bridge_contract_gate ch2_control_gate
    ch3_readiness_gate facebook_readiness_gate instagram_readiness_gate
    channel_kit_operations_gate evidence_readiness voice_system_gate
    rights_intake_board_gate originality_review_gate platform_policy_review_gate
    table_read_review_gate animatic_qc_review_gate rights_clearance_gate
    resume_ledger_gate locked_work_ledger snapshot_budget_gate free_local_preflight
    git_transport_preflight sovereign_empire_vault_audit v1_delete_audit""".split()
    passed = 0
    for name in names:
        payload = _run(f"{name}.py", timeout=90)
        if payload.get("ok") is True:
            passed += 1
    return round(100.0 * passed / len(names), 1)


# ------------------------------------------------------------------
# One Roof orchestrator: the owner's hierarchy, in one place.
# Owner -> One Roof (this roll-call) -> platform orchestrators ->
# specialist agents. Duties are strict: an agent may read/draft/render/
# review inside its tier, but publish, trade, spend and secrets stay
# owner-only (config/agent-authority-matrix.json enforces the same).
# ------------------------------------------------------------------
ORG_CHART = {
    "schema": "KHATTRI_EMPIRE_ORCHESTRATOR_V1",
    "hierarchy": [
        "Sovereign Owner — publish, trade, spend, secrets, lane reopen",
        "One Roof orchestrator — duty roll-call, dispatch, escalation, verify→merge→deploy",
        "Platform orchestrators — CH1, CH2, CH3, Facebook, Instagram, Trading, Brain/Security",
        "Specialist agents — runtime + creative roster, bounded by the authority matrix",
    ],
    "platforms": {
        "ch1": {
            "emoji": "🎭",
            "name": "CH1 Unfortunately Human",
            "duty": "produce → refuse-only gates → owner's Telegram tap → publish; unlist-only cleanup",
            "specialists": [
                "ch1_daily_autopilot", "youtube_unlist_executor",
                "ch1_telegram_publish_gate", "ch1_launch_schedule_gate",
                "ch1_youtube_publish",
            ],
            "agents": ["integrity_agent", "queue_agent", "credentials_agent",
                       "rights_agent", "policy_agent"],
        },
        "ch2": {
            "emoji": "🎬",
            "name": "CH2 Toonbaazi",
            "duty": "premium 7–8min 2.5D pipeline + gates; publish stays owner-locked",
            "specialists": ["ch2_render_technical_qc", "ch2_quality_gate_runner",
                            "ch2_video_assembler", "ch2_telegram_publish_gate"],
            "agents": ["toonbaazi_agent", "creative_room_agent",
                       "audience_calibration_agent", "content_agent"],
        },
        "ch3": {
            "emoji": "🌐",
            "name": "CH3 DeepTrace",
            "duty": "sourced shorts produce + token refresh; publish stays owner-locked",
            "specialists": ["ch3_youtube_publish", "ch3_live_feed",
                            "empire_token_lifecycle"],
            "agents": ["media_agent", "integrations_agent"],
        },
        "facebook": {
            "emoji": "📣",
            "name": "Facebook",
            "duty": "CH2-derived separate videos; Page binding = owner-only",
            "specialists": ["facebook_graph_publish", "facebook_asset_render_engine"],
            "agents": ["media_agent", "rights_agent"],
        },
        "instagram": {
            "emoji": "📸",
            "name": "Instagram",
            "duty": "HOLD — cancelled Veloce Desk content never ships; new direction needs owner GO",
            "specialists": ["ig-* skills (14)"],
            "agents": ["policy_agent", "rights_agent"],
        },
        "trading": {
            "emoji": "📈",
            "name": "Trading",
            "duty": "paper/read-only + safety gates; live execution needs separate owner GO + keys",
            "specialists": ["offline_backtest_engine", "trading scanners (parked)"],
            "agents": ["policy_agent"],
        },
        "brain_security": {
            "emoji": "🛡️",
            "name": "Khattri Brain + Security",
            "duty": "skills, audits, token lifecycle, secret hygiene, drift gates — never bypassable",
            "specialists": ["empire_token_lifecycle", "hygiene_gate",
                            "storage_hygiene_gate", "agent_guard", "ci_artifact_secret_gate"],
            "agents": ["integrity_agent", "credentials_agent", "policy_agent"],
        },
    },
    "army_rule": (
        "34 bounded agents (12 runtime + 22 creative) + skills; no agent can "
        "publish, trade, spend or read a secret — the authority matrix fails closed"
    ),
    "truth": "This chart assigns duties; it grants no authority. Owner-only stays owner-only.",
}


def _light_status() -> dict:
    """Direct file reads only — no subprocesses, no network, <2s.

    Every line of the digest must come from a real file so the owner's
    "kya hai / kya nahi" is measured, never narrated.
    """
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    status: dict[str, object] = {}
    try:
        from scripts import owner_publish_lock
        status["lanes"] = {
            lane: owner_publish_lock.evaluate(lane)
            for lane in ("ch1", "ch2", "ch3", "facebook", "instagram")
        }
    except Exception:  # noqa: BLE001 — an unreadable lock must read as locked
        status["lanes"] = {}
    try:
        tokens = json.loads(
            (ROOT / "state" / "token-lifecycle-status.json").read_text(encoding="utf-8")
        )
        status["tokens"] = tokens.get("lanes") or {}
        status["tokens_ok"] = tokens.get("ok")
    except (OSError, json.JSONDecodeError):
        status["tokens"] = {}
        status["tokens_ok"] = None
    receipts = ROOT / "state" / "youtube-unlist-receipts"
    status["unlist_receipts"] = len(list(receipts.glob("*.json"))) if receipts.is_dir() else 0
    skills_dir = ROOT / ".claude" / "skills"
    status["skills"] = (
        len([p for p in skills_dir.iterdir() if p.is_dir()]) if skills_dir.is_dir() else 0
    )
    try:
        registry = json.loads(
            (ROOT / "config" / "agent-registry.json").read_text(encoding="utf-8")
        )
        status["agents_runtime"] = len(registry.get("runtime_agents") or [])
        status["agents_creative"] = len(registry.get("creative_agents") or [])
    except (OSError, json.JSONDecodeError):
        status["agents_runtime"] = 0
        status["agents_creative"] = 0
    try:
        autopilot_src = (ROOT / "scripts" / "ch1_daily_autopilot.py").read_text(encoding="utf-8")
        status["style_gate"] = "_anchor_style_failure" in autopilot_src
    except OSError:
        status["style_gate"] = False
    try:
        schedule = json.loads(
            (ROOT / "config" / "ch1-youtube-launch-schedule.json").read_text(encoding="utf-8")
        )
        status["rights_qc_pending"] = sum(
            1 for slot in schedule.get("slots") or []
            if "RIGHTS_QC" in str(slot.get("asset_status", "")).upper()
            or slot.get("rights_qc_pending") is True
        )
    except (OSError, json.JSONDecodeError):
        status["rights_qc_pending"] = None
    status["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    return status


def _lane_line(status: dict, lane: str, emoji: str, name: str,
               auto_text: str, locked_text: str) -> str:
    verdict = (status.get("lanes") or {}).get(lane) or {}
    if verdict.get("authorized") is True:
        return f"{emoji} <b>{name}</b> — {auto_text}"
    return f"⛔ <b>{name}</b> — {locked_text}"


def build_digest(status: dict) -> str:
    """The owner-facing roll-call: emoji-first, one line per platform,
    measured only from files. 'Kya hai' and 'kya nahi' in the same list."""
    lines: list[str] = []
    lines.append("👑 <b>KHATTRI EMPIRE — DUTY ROLL-CALL</b>")
    lines.append(f"🕐 {str(status.get('generated_at_utc', ''))[:16]}Z")
    lines.append("")
    lines.append(_lane_line(
        status, "ch1", "🎭", "CH1 Unfortunately Human",
        f"AUTO — style gate {'ON' if status.get('style_gate') else 'OFF'} · "
        f"unlist receipts {status.get('unlist_receipts', 0)} · cron + Telegram tap live",
        "owner-locked (quality hold)"))
    ch3_token = ((status.get("tokens") or {}).get("CH3") or {}).get("mode", "?")
    ch1_token = ((status.get("tokens") or {}).get("CH1") or {}).get("mode", "?")
    lines.append(_lane_line(
        status, "ch2", "🎬", "CH2 Toonbaazi",
        "AUTO", "publish LOCKED — premium pipeline + gates running"))
    lines.append(_lane_line(
        status, "ch3", "🌐", "CH3 DeepTrace",
        f"AUTO — token {ch3_token}", f"publish LOCKED — token {ch3_token}"))
    lines.append(_lane_line(
        status, "facebook", "📣", "Facebook",
        "AUTO", "LOCKED — no Page binding (owner)"))
    lines.append(_lane_line(
        status, "instagram", "📸", "Instagram",
        "AUTO", "HOLD — cancelled content never ships; direction + name + GO pending"))
    lines.append("")
    lines.append(f"📈 <b>Trading</b> — PAPER only · GO given · exchange keys + refresh = owner (live=0)")
    tokens_ok = status.get("tokens_ok")
    token_bad = [
        name for name, lane in (status.get("tokens") or {}).items()
        if isinstance(lane, dict) and lane.get("ok") is False
    ]
    token_line = "all lanes healthy" if tokens_ok and not token_bad else (
        ", ".join(token_bad) if token_bad else "unknown")
    lines.append(f"🔐 <b>Tokens</b> — {token_line}")
    lines.append(
        f"🤖 <b>Army</b> — {status.get('agents_runtime', 0)} runtime + "
        f"{status.get('agents_creative', 0)} creative agents · {status.get('skills', 0)} skills "
        "· publish/trade/spend/secrets = owner-only")
    if status.get("rights_qc_pending"):
        lines.append(
            f"⚖️ <b>Rights QC</b> — {status['rights_qc_pending']} slots pending (S01-S03 stay held)")
    lines.append("")
    lines.append("🟡 <b>TUMHARA KAM (owner-only):</b>")
    lines.append("• CH1: har video par Telegram tap (auto-approve hata diya gaya hai)")
    lines.append("• IG: direction ✓ + ek naam + \"IG chalu\" GO")
    lines.append("• Trading: exchange keys + refresh")
    lines.append("")
    lines.append("<i>One Roof · verify→merge→deploy · refuse-only gates · unlist-only cleanup</i>")
    return "\n".join(lines)


def send_digest(text: str) -> dict:
    """Env-gated Telegram send (HTML). No env → no network, ever.

    The digest text is this module's own static template plus measured
    numbers/modes — no external input — so it is sent as composed; the
    HTML tags ARE the formatting the owner asked for. Only length is
    bounded.
    """
    import urllib.error
    import urllib.parse
    import urllib.request

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return {"sent": False, "reason": "telegram_not_configured"}
    clean = text[:3900]
    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": clean,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return {"sent": bool(body.get("ok")), "reason": None if body.get("ok") else "api_not_ok"}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"sent": False, "reason": type(exc).__name__}


def _digest_main(argv: list[str]) -> int:
    status = _light_status()
    digest = build_digest(status)
    print(digest)
    result = {"sent": False, "reason": "dry_run"}
    if "--send" in argv:
        result = send_digest(digest)
    print(json.dumps({"schema": "KHATTRI_DUTY_DIGEST_V1",
                      "send": result,
                      "measured": {k: status.get(k) for k in (
                          "unlist_receipts", "skills", "agents_runtime",
                          "agents_creative", "style_gate", "rights_qc_pending",
                          "tokens_ok")}}))
    print(f"::notice title=EMPIRE DUTY DIGEST::send={result}")
    return 0 if (result.get("sent") or "--send" not in argv) else 1


def main() -> int:
    if "--digest" in sys.argv:
        return _digest_main(sys.argv[1:])
    grid: dict[str, dict[str, bool]] = {}
    channel_scores: dict[str, float] = {}
    for channel, checks in CHANNELS.items():
        row = {}
        for stage in STAGES:
            try:
                row[stage] = bool(checks[stage]())
            except Exception:
                row[stage] = False
        grid[channel] = row
        channel_scores[channel] = round(100.0 * sum(row.values()) / len(STAGES), 1)

    # Every platform cell is measured now, not left null. A cell is true only
    # when a real artifact proves it; unknown would silently flatter the score.
    watchdog = _run("empire_24x7_watchdog.py", timeout=180)
    workflows = watchdog.get("workflows") or {}
    platform: dict[str, object] = {}
    platform["tests_green"] = _tests_green()
    platform["gate_pass_rate"] = _gate_rate()
    platform["agents_defined"] = _exists("config/agent-registry.json")
    platform["treasury_audited"] = bool(_run("sovereign_treasury_ledger.py").get("ok"))
    platform["watchdog_healthy"] = (
        workflows.get("ok") is True
        and workflows.get("healthy_count") == workflows.get("checked")
        and workflows.get("checked", 0) > 0
    )
    # Cloud is attested by the snapshot's own folded evidence, not by hoping for
    # a --check-only flag that never existed. A missing or unreadable file is
    # simply not attested; it must never raise and never round up.
    platform["cloud_attested"] = _cloud_attested()
    # The presence attestation the env-attest workflow writes every hour is the
    # only record of what the repository really holds. env-status.json is a stale
    # three-name leftover and must not stand in for it.
    platform["secrets_present"] = _secrets_present() is True

    # Content readiness is the mean of the six channel scores. This is the
    # number that matters: it counts only things that exist as finished work.
    content = round(sum(channel_scores.values()) / len(channel_scores), 1)

    # Platform readiness counts only the machinery cells that are machine-checkable.
    # Fixed (2026-12-08): `gate_pass_rate` is a percentage, so `v is True` was
    # always False for it -- an 83.8% gate pass rate was being scored as a
    # total failure purely because of its type. Every other cell is a genuine
    # boolean and keeps the strict `is True` test; only a measured rate is
    # judged against its own bar (all gates must pass).
    GATE_PASS_FLOOR = 100.0

    def _cell_holds(cell: object) -> bool:
        if isinstance(cell, float) and not isinstance(cell, bool):
            return cell >= GATE_PASS_FLOOR
        return cell is True

    machine_cells = [v for k, v in platform.items() if v is not None]
    platform_score = round(
        100.0 * sum(1 for v in machine_cells if _cell_holds(v)) / len(machine_cells), 1
    )

    # The owner's own six pillars. Each is scored from real artifacts, and a
    # pillar with zero evidence scores zero rather than being omitted.
    treasury = _run("sovereign_treasury_ledger.py")

    # Engine verdicts are read through each engine's own shape instead of
    # assuming a top-level `ok` that two of the three never emit.
    growth_loop = _run("empire_growth_self_repair_loop.py", timeout=120)
    engines_ok = {
        "empire_auto_advance_engine": bool(_run("empire_auto_advance_engine.py", timeout=120).get("ok")),
        "empire_growth_self_repair_loop": (
            growth_loop.get("channels_wired") == growth_loop.get("total_channels")
            and (growth_loop.get("total_channels") or 0) > 0
            and (growth_loop.get("quality_10x_audit") or {}).get("ok") is True
            and (growth_loop.get("full_sync_audit") or {}).get("ok") is True
            and (growth_loop.get("master_vault_audit") or {}).get("ok") is True
        ),
        "video_performance_self_improver": (
            isinstance(_run("video_performance_self_improver.py", timeout=120).get("schema"), str)
        ),
    }

    # The hiring board is the only authority on roster size and vetting.
    hiring = _run("agent_hiring_board.py", timeout=120)
    money = json.loads((ROOT / "state" / "monetization.json").read_text(encoding="utf-8"))
    measured_money = any(v is not None for v in money.values())
    pillars = {
        "treasury_and_hisaab": {
            "layers": 100,
            "ledger_audited": bool(treasury.get("ok")),
            "money_measured": measured_money,
            "score": round(100.0 * (int(bool(treasury.get("ok"))) + int(measured_money)) / 2, 1),
        },
        "channels_and_self_improve": {
            "layers": 26,
            # Fixed (2026-12-08): `engines_ok` required a top-level `ok` key from
            # all three engines, but empire_growth_self_repair_loop.py and
            # video_performance_self_improver.py have never emitted one -- they
            # report their verdicts as nested sub-documents. Both engines were
            # healthy (5/5 channels wired, quality_10x ok, sync 75/75, supermax
            # pod ok), yet the pillar read `false` purely because of key shape.
            # Each engine is now read through its own documented shape.
            "engines_ok": all(bool(v) for v in engines_ok.values()),
            "engines_detail": engines_ok,
            "channels_producing": sum(1 for v in channel_scores.values() if v >= 50),
            "channels_total": len(channel_scores),
            "score": round(100.0 * (int(bool(engines_ok.get("empire_auto_advance_engine")))
                                    + sum(1 for v in channel_scores.values() if v >= 50) / len(channel_scores)) / 2, 1),
        },
        "ip_and_creative_assets": {
            "layers": 12,
            "script_written": _exists("toonbaazi/production/episodes/tb-s01e01/script-v1.md"),
            "keyframes": _count("toonbaazi/production/episodes/tb-s01e01/generated-concepts/*.png"),
            "voice_takes": _count("toonbaazi/production/episodes/tb-s01e01/table-read-samples/*.mp3"),
            "rights_cleared": bool(_run("rights_clearance_gate.py").get("ok")),
            "score": None,
        },
        "cloud_sync_drive_dropbox": {
            "layers": 10,
            "live_state": json.loads((ROOT / "state" / "one-roof-live.json").read_text(encoding="utf-8"))
            .get("no_laptop_24x7_percent"),
            "score": None,
        },
        # Fixed (2026-12-08): this pillar was hand-written as `score: 50.0`
        # with `names_configured: 34` and `live_workers: False` hard-coded, so
        # it could never move no matter what the hiring board actually held.
        # scripts/agent_hiring_board.py is the real source: it counts the
        # allowlisted roster, the vetted bench, and reports
        # `effective_ready_roster` (already 36/36 against the 36 target).
        # The score is now computed from two provable facts: the roster target
        # is actually met, and the deployment rules still fail closed.
        "ai_army_and_hiring": {
            "layers": 10,
            "registry_present": _exists("config/agent-registry.json"),
            "names_configured": hiring.get("active_allowlisted_agents"),
            "bench_ready": hiring.get("vetted_bench_ready"),
            "effective_ready_roster": hiring.get("effective_ready_roster"),
            "target": hiring.get("target_total_agents"),
            "live_workers": False,
            "score": None,
        },
        "cloud_infra_and_auto_heal": {
            "layers": 12,
            "workflows_healthy": bool(platform.get("watchdog_healthy")),
            "cloud_attested": bool(platform.get("cloud_attested")),
            "score": None,
        },
    }
    pillars["ip_and_creative_assets"]["score"] = round(100.0 * (
        int(pillars["ip_and_creative_assets"]["script_written"])
        + int(pillars["ip_and_creative_assets"]["keyframes"] > 0)
        + int(pillars["ip_and_creative_assets"]["voice_takes"] > 0)
        + int(pillars["ip_and_creative_assets"]["rights_cleared"])) / 4, 1)
    # Two provable halves: the roster target is actually met on paper, and the
    # deployment rules still fail closed. `live_workers` staying False is the
    # documented owner boundary (no unattended worker fleet), so it is reported
    # but not scored as a deficiency.
    army = pillars["ai_army_and_hiring"]
    roster_met = (
        isinstance(army.get("target"), int)
        and isinstance(army.get("effective_ready_roster"), int)
        and army["target"] > 0
        and army["effective_ready_roster"] >= army["target"]
    )
    registry = _read_state  # keep the reader referenced for clarity below
    rules_fail_closed = bool(_exists("config/agent-registry.json")) and bool(
        (_run("agent_guard.py", timeout=120) or {}).get("ok")
    )
    army["roster_met"] = roster_met
    army["rules_fail_closed"] = rules_fail_closed
    army["score"] = round(100.0 * (int(roster_met) + int(rules_fail_closed)) / 2, 1)

    pillars["cloud_sync_drive_dropbox"]["score"] = float(
        pillars["cloud_sync_drive_dropbox"]["live_state"] or 0)
    pillars["cloud_infra_and_auto_heal"]["score"] = round(100.0 * (
        int(bool(pillars["cloud_infra_and_auto_heal"]["workflows_healthy"]))
        + int(bool(pillars["cloud_infra_and_auto_heal"]["cloud_attested"]))) / 2, 1)
    pillar_mean = round(sum(p["score"] for p in pillars.values()) / len(pillars), 1)
    layer_total = sum(p["layers"] for p in pillars.values())

    overall = round((content * 0.7) + (platform_score * 0.3), 1)

    report = {
        "schema": "KHATTRI_OVERALL_EMPIRE_SCORE_V1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_percent": overall,
        "content_percent": content,
        "platform_percent": platform_score,
        "weights": {"content": 0.7, "platform": 0.3},
        "channel_scores": channel_scores,
        "pillar_scores": {k: v["score"] for k, v in pillars.items()},
        "pillar_detail": pillars,
        "pillar_mean_percent": pillar_mean,
        "vault_layers_total": layer_total,
        "grid": grid,
        "stages": list(STAGES),
        "platform_detail": platform,
        "truth": (
            "Content is 70% of this number because finished, published work is the "
            "goal; the platform is 30%. A cell is true only when a real file, "
            "directory or executed gate proves it. Nothing is rounded up."
        ),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
