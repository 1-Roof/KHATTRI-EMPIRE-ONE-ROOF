#!/usr/bin/env python3
"""Ghatiya auto-unlist agent — quorum-gated, view-preserving, never-delete.

Owner directive 2026-12-18: "ghtiya videos sabhi channels ki auto unlist k liye
agent and bs views na gayab hon baaki ghatiya videos" -- auto-unlist bad
(ghatiya) videos across channels, with exactly one hard condition: views must
never vanish.

Safety contract (all enforced here, none advisory):
  * Classification is the existing strict quorum
    (scripts/autonomous_unlist_quorum.py): mature sample (1000+ views, 72h+),
    measured CTR < 2.5%, measured retention < 22%, no campaign/sponsor lock.
  * This module exposes NO delete and NO upload operation. The only write is
    videos.update -> status.privacyStatus=unlisted, ETag-stable.
  * View preservation is measured, not assumed: views_before is read before the
    update and re-read after; views_after < views_before halts the whole lane
    with an anomaly receipt (loss = the exact failure the owner forbade).
  * Every executed transition writes a receipt to state/youtube-unlist-receipts/
    with before/after privacy and views. Reversal is a re-list at owner request.
  * Facebook/Instagram candidates are REPORT_ONLY: the free toolchain has no
    safe reversible unlist equivalent there.

Credentials come only from the per-channel environment variables named in
config/ghatiya-auto-unlist-policy.json; a channel without credentials is
skipped and reported, never guessed.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import autonomous_unlist_quorum  # noqa: E402
from scripts import youtube_unlist_executor as unlist_exec  # noqa: E402

POLICY_PATH = ROOT / "config" / "ghatiya-auto-unlist-policy.json"
METRICS_PATH = ROOT / "runtime" / "analytics" / "video-metrics.json"
REPORT_PATH = ROOT / "state" / "ghatiya-auto-unlist-report.json"
RECEIPT_DIR = ROOT / "state" / "youtube-unlist-receipts"
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{6,20}\Z")
CHANNEL_ID_RE = re.compile(r"UC[A-Za-z0-9_-]{20,24}\Z")
RUN_ID_RE = re.compile(r"[0-9]{8}-[0-9]{6}-[A-Za-z0-9_-]{1,32}\Z")
MAX_RECEIPT_BYTES = 32_768
READBACK_ATTEMPTS = 4
READBACK_DELAY_SECONDS = 2.0


class UnlistRefused(Exception):
    """Fail-closed refusal; the video stays public."""


class ViewPreservationAnomaly(Exception):
    """views_after < views_before: the lane halts immediately."""


# ---------------------------------------------------------------- policy ----

def load_policy(path: Path = POLICY_PATH) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        if len(raw) > MAX_RECEIPT_BYTES:
            raise ValueError
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, UnicodeError):
        raise UnlistRefused("policy_unavailable") from None
    if (type(doc) is not dict or doc.get("schema") != "GHATIYA_AUTO_UNLIST_POLICY_V1"
            or type(doc.get("auto_unlist_enabled")) is not bool
            or doc.get("never_delete") is not True
            or doc.get("view_preservation_required") is not True
            or type(doc.get("platforms")) is not dict
            or doc["platforms"].get("youtube") != "APPLY"
            or doc["platforms"].get("facebook") != "REPORT_ONLY"
            or doc["platforms"].get("instagram") != "REPORT_ONLY"
            or type(doc.get("channel_env")) is not dict or not doc["channel_env"]):
        raise UnlistRefused("policy_invalid")
    for spec in doc["channel_env"].values():
        if (type(spec) is not dict
                or set(spec) != {"credentials_env", "tokens_env"}
                or any(not isinstance(v, str) or not v.isupper() for v in spec.values())):
            raise UnlistRefused("policy_invalid")
    return doc


def require_apply_authorization(policy: dict[str, Any]) -> None:
    if policy.get("auto_unlist_enabled") is not True:
        raise UnlistRefused("auto_unlist_disabled")


# ---------------------------------------------------------------- metrics ----

def load_metrics(path: Path = METRICS_PATH) -> list[dict[str, Any]]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return []
    return [row for row in doc if isinstance(row, dict)] if isinstance(doc, list) else []


# ------------------------------------------------------------------ plan ----

def build_plan(metrics: list[dict[str, Any]], policy: dict[str, Any]) -> dict[str, Any]:
    """Quorum-evaluate every row; stage YouTube candidates, report the rest.

    2026-12-19 owner instruction: only review-confirmed ghatiya may be
    auto-unlisted - good or unverified videos must never be touched. So a
    staged candidate now needs BOTH confirmations: the measured-performance
    quorum AND the content-bar review (scripts/published_content_review.py).
    A row whose content side is STRONG/WEAK/UNVERIFIED drops to report_only.
    """
    batch = autonomous_unlist_quorum.run_quorum_batch(metrics)
    # Owner §12 2026-12-19: metadata is NEVER a substitute for real video/
    # audio review. For every quorum candidate, fetch the actual published
    # file (free yt-dlp, own content only) so review_media() runs on real
    # media. A failed fetch leaves the row UNVERIFIED -> never touched.
    media_fetched = 0
    try:
        from scripts import library_media_fetch  # noqa: WPS433 (runtime import)

        row_by_id = {str(r.get("video_id") or ""): r for r in metrics}
        for decision in batch.get("dry_run_candidates", []):
            vid = str(decision.get("video_id") or "")
            row = row_by_id.get(vid)
            if row is None or row.get("source_path"):
                continue
            fetched = library_media_fetch.fetch_source(vid)
            if fetched:
                row["source_path"] = fetched
                media_fetched += 1
    except Exception:  # fetch side is evidence, never a crash source
        pass
    content_by_id = {}
    try:
        from scripts import published_content_review  # noqa: WPS433 (runtime import)

        content_by_id = {
            r["video_id"]: r for r in published_content_review.review_library(metrics)["reviews"]
        }
    except Exception:  # content side is evidence, never a crash source
        content_by_id = {}
    require_content = policy.get("content_confirmation") != "quorum_only"
    staged: list[dict[str, Any]] = []
    report_only: list[dict[str, Any]] = []
    for decision in batch.get("dry_run_candidates", []):
        platform = str(decision.get("channel") or "").upper()
        content = content_by_id.get(str(decision.get("video_id") or ""), {})
        row = {
            "video_id": decision.get("video_id"),
            "title": decision.get("title"),
            "channel": decision.get("channel"),
            "decision": decision.get("decision"),
            "checks": decision.get("checks"),
            "content_verdict": content.get("verdict", "UNVERIFIED"),
            "content_flags": content.get("flags", []),
        }
        content_confirmed = bool(content.get("touch"))
        if any(platform.startswith(prefix) for prefix in ("CH1", "CH2", "CH3", "YOUTUBE")) and (content_confirmed or not require_content):
            row["platform"] = "youtube"
            staged.append(row)
        else:
            row["platform"] = "REPORT_ONLY"
            row["skip_reason"] = "content_not_confirmed" if require_content and not content_confirmed else "non_youtube"
            report_only.append(row)
    return {
        "schema": "GHATIYA_AUTO_UNLIST_PLAN_V1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "quorum": "autonomous_unlist_quorum (all checks mandatory)",
        "content_confirmation": "required (published_content_review)" if require_content else "quorum_only",
        # Visibility (owner: green status is never proof): an empty run must
        # be visibly empty, not silently "successful".
        "metrics_rows": len(metrics),
        "media_fetched": media_fetched,
        "staged_youtube": staged,
        "report_only": report_only,
        "dry_run": True,
        "external_unlist_performed": False,
    }


# ------------------------------------------------------------- API layer ----

class _AgentApi:
    """Minimal read + unlist-only YouTube Data API client.

    This class intentionally has no delete and no insert method.
    """

    def __init__(self, access_token: str):
        self._access_token = access_token

    def _call(self, method: str, resource: str, params: dict[str, str],
              body: dict[str, Any] | None = None, *, etag: str | None = None) -> dict[str, Any]:
        query = urllib.parse.urlencode({"part": params.pop("part"), **params})
        url = f"https://www.googleapis.com/youtube/v3/{resource}?{query}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Authorization": f"Bearer {self._access_token}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if etag:
            headers["If-Match"] = etag
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read(unlist_exec.MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise UnlistRefused(f"api_http_{exc.code}") from None
        if len(raw) > unlist_exec.MAX_RESPONSE_BYTES:
            raise UnlistRefused("api_response_too_large")
        return json.loads(raw.decode("utf-8"))

    def my_channel_id(self) -> str:
        doc = self._call("GET", "channels", {"part": "id", "mine": "true"})
        items = doc.get("items") or []
        if not items:
            raise UnlistRefused("authenticated_channel_missing")
        channel_id = items[0].get("id")
        if not isinstance(channel_id, str) or not CHANNEL_ID_RE.fullmatch(channel_id):
            raise UnlistRefused("authenticated_channel_invalid")
        return channel_id

    def get_video_state(self, video_id: str) -> dict[str, Any]:
        doc = self._call("GET", "videos", {"part": "snippet,status,statistics", "id": video_id})
        items = doc.get("items") or []
        if not items:
            raise UnlistRefused("video_not_found")
        item = items[0]
        snippet = item.get("snippet") or {}
        status = item.get("status") or {}
        stats = item.get("statistics") or {}
        try:
            views = int(stats.get("viewCount"))
        except (TypeError, ValueError):
            views = -1
        return {
            "video_id": video_id,
            "channel_id": snippet.get("channelId"),
            "title": snippet.get("title"),
            "privacy_status": status.get("privacyStatus"),
            "etag": item.get("etag"),
            "view_count": views,
            "self_declared_made_for_kids": status.get("selfDeclaredMadeForKids"),
        }

    def update_unlisted(self, video_id: str, etag: str) -> None:
        self._call(
            "PATCH", "videos",
            {"part": "status", "id": video_id},
            {"status": {"privacyStatus": "unlisted"}},
            etag=etag,
        )


# --------------------------------------------------------------- apply -----

def _write_receipt(video_id: str, run_id: str, result: dict[str, Any], *, root: Path = ROOT) -> Path:
    if not isinstance(video_id, str) or not VIDEO_ID_RE.fullmatch(video_id):
        raise UnlistRefused("receipt_identity_invalid")
    if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
        raise UnlistRefused("receipt_identity_invalid")
    path = Path(root) / "state" / "youtube-unlist-receipts" / f"{video_id}-{run_id}.json"
    root_path = Path(root).resolve()
    cursor = root_path
    for part in path.relative_to(root_path).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise UnlistRefused("receipt_path_unsafe")
    resolved = path.resolve()
    try:
        resolved.relative_to(root_path)
    except ValueError:
        raise UnlistRefused("receipt_path_unsafe") from None
    receipt = {
        "schema": "GHATIYA_AUTO_UNLIST_RECEIPT_V1",
        "run_id": run_id,
        "executed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "authorization": "owner directive 2026-12-18 (ghatiya auto-unlist; views must never vanish)",
        **result,
    }
    raw = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(raw) > MAX_RECEIPT_BYTES:
        raise UnlistRefused("receipt_too_large")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(raw)
    try:
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    tmp.replace(path)
    return path


def apply_one(video_id: str, api: _AgentApi, *, expected_channel_id: str,
              run_id: str, root: Path = ROOT) -> dict[str, Any]:
    """Unlist one quorum-qualified public video; views must not decrease."""
    if not isinstance(video_id, str) or not VIDEO_ID_RE.fullmatch(video_id):
        raise UnlistRefused("video_id_invalid")
    if not isinstance(expected_channel_id, str) or not CHANNEL_ID_RE.fullmatch(expected_channel_id):
        raise UnlistRefused("expected_channel_id_invalid")
    snapshot = api.get_video_state(video_id)
    if snapshot["channel_id"] != expected_channel_id:
        raise UnlistRefused("video_owned_by_different_channel")
    if snapshot["privacy_status"] == "unlisted":
        return {"ok": True, "status": "already_unlisted", "video_id": video_id,
                "channel_id": expected_channel_id, "privacy_before": "unlisted",
                "privacy_after": "unlisted", "writes": 0,
                "views_before": snapshot["view_count"], "views_after": snapshot["view_count"],
                "views_preserved": True}
    if snapshot["privacy_status"] != "public":
        raise UnlistRefused("video_not_public")
    if snapshot["view_count"] < 0:
        raise UnlistRefused("view_count_unreadable")
    etag = snapshot["etag"]
    current = api.get_video_state(video_id)
    if (current["etag"] != etag or current["privacy_status"] != "public"
            or current["channel_id"] != expected_channel_id):
        raise UnlistRefused("video_changed_before_update")
    api.update_unlisted(video_id, etag)
    result: dict[str, Any] = {}
    for attempt in range(READBACK_ATTEMPTS):
        if attempt:
            time.sleep(READBACK_DELAY_SECONDS)
        result = api.get_video_state(video_id)
        if result["channel_id"] == expected_channel_id and result["privacy_status"] == "unlisted":
            break
    else:
        raise UnlistRefused("unlist_readback_failed")
    views_before, views_after = snapshot["view_count"], result["view_count"]
    if views_after < 0:
        raise UnlistRefused("view_count_unreadable")
    if views_after < views_before:
        # The owner's single hard condition. Unlisting must never lose views;
        # a decrease is a lane-halting anomaly, recorded, never silenced.
        _write_receipt(video_id, run_id, {
            "ok": False, "status": "ANOMALY_VIEW_LOSS", "video_id": video_id,
            "channel_id": expected_channel_id, "privacy_before": "public",
            "privacy_after": result["privacy_status"], "writes": 1,
            "views_before": views_before, "views_after": views_after,
            "views_preserved": False,
        }, root=root)
        raise ViewPreservationAnomaly(f"{video_id}: {views_before} -> {views_after}")
    outcome = {"ok": True, "status": "unlisted", "video_id": video_id,
               "channel_id": expected_channel_id, "privacy_before": "public",
               "privacy_after": "unlisted", "writes": 1,
               "views_before": views_before, "views_after": views_after,
               "views_preserved": True}
    _write_receipt(video_id, run_id, outcome, root=root)
    return outcome


def run_apply(plan: dict[str, Any], policy: dict[str, Any], *, run_id: str,
              env: dict[str, str] | None = None, root: Path = ROOT) -> dict[str, Any]:
    require_apply_authorization(policy)
    env = os.environ if env is None else env
    results: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    seen_channels: dict[str, str] = {}
    for row in plan["staged_youtube"]:
        channel = str(row.get("channel") or "")
        key = channel.split("_")[0].upper() if channel else ""
        spec = policy["channel_env"].get(key)
        if spec is None:
            skipped.append({**row, "reason": "channel_not_in_policy"})
            continue
        raw_creds = env.get(spec["credentials_env"], "")
        raw_tokens = env.get(spec["tokens_env"], "")
        if not raw_creds or not raw_tokens:
            skipped.append({**row, "reason": "channel_credentials_absent"})
            continue
        if key not in seen_channels:
            token = unlist_exec._refresh_access_token(raw_creds, raw_tokens)
            api = _AgentApi(token)
            seen_channels[key] = api.my_channel_id()
        api = _AgentApi(unlist_exec._refresh_access_token(raw_creds, raw_tokens))
        try:
            results.append(apply_one(row["video_id"], api,
                                     expected_channel_id=seen_channels[key],
                                     run_id=run_id, root=root))
        except ViewPreservationAnomaly:
            raise
        except UnlistRefused as exc:
            skipped.append({**row, "reason": str(exc)})
    report = {
        "schema": "GHATIYA_AUTO_UNLIST_REPORT_V1",
        "run_id": run_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "executed": results,
        "skipped": skipped,
        "report_only": plan.get("report_only", []),
        "deletes_performed": False,
        "uploads_performed": False,
    }
    report_path = root / "state" / "ghatiya-auto-unlist-report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    return report


# ----------------------------------------------------------------- CLI -----

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="execute unlists for quorum-qualified YouTube rows")
    ap.add_argument("--run-id", default="")
    args = ap.parse_args(argv)
    policy = load_policy()
    metrics = load_metrics()
    plan = build_plan(metrics, policy)
    if not args.apply:
        plan["external_unlist_performed"] = False
        print(json.dumps(plan, indent=2, ensure_ascii=False))
        return 0
    run_id = args.run_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-agent")
    report = run_apply(plan, policy, run_id=run_id)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
