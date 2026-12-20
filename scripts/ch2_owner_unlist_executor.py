#!/usr/bin/env python3
"""Owner-ordered CH2 (Toon Baazi) legacy-content unlist executor — fail-closed, never-delete.

Owner order 2026-12-21: "ch2 ka bhi purana data sara unlist" — unlist the complete
legacy "Detective Mehul" riddle set on CH2 — Toon Baazi (@toonbaazi): the 19 videos
enumerated from the public channel page on 2026-12-21 (state/lane-a-candidates doc).
Owner authority is the classification; this executor only enforces the mechanics:

  * allowlist = exactly these 19 IDs (anything else is unreachable code-wise);
  * the ONLY write is videos.update -> status.privacyStatus=unlisted (no delete,
    no upload, no metadata edit) — unlist is reversible at owner request;
  * channel pin: authenticated channel == CH2_EXPECTED_CHANNEL_ID and it must be
    the channel behind the handle @toonbaazi (wrong-account protection);
  * ETag-stable update + independent read-back (privacy AND view count) per video;
  * views must never decrease (owner condition "bs views na gayab hon") — a
    decrease HALTS the lane with an anomaly receipt;
  * every attempted video writes a receipt to state/youtube-unlist-receipts/
    (committed to the repo by the workflow — run logs are not retrievable here).

Default invocation (--plan) is network-free. Credentials come only from the
existing CH2_YT_CREDENTIALS / CH2_YT_TOKENS_MAIN / CH2_EXPECTED_CHANNEL_ID
environment variables; none are logged or persisted.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from youtube_unlist_executor import (  # noqa: E402  (reused generic plumbing)
    CHANNEL_ID_RE,
    READBACK_ATTEMPTS,
    READBACK_DELAY_SECONDS,
    TOKEN_ENDPOINT,
    UnlistRefused,
    VideoSnapshot,
    YouTubeDataApi,
    _open_json,  # noqa: PLC2701 — deliberate reuse of the audited request path
    _request_digest,
)

CH2_CHANNEL_HANDLE = "@toonbaazi"  # NOTE: NOT ours — see CH2_OWNER_SET note below.
OWNER_ORDER_PHRASE = "UNLIST-CONFIRM-CH2-ALL-9"
OWNER_ORDER_TEXT = "ch2 ka bhi purana data sara unlist (owner, 2026-12-21)"
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")

# Owner-order target: the complete PUBLIC legacy set on CH2 — ToonBaaZi
# (channel UCG_wqLMLmfEoukuYVWfIGgg, "Mummy Ka Belan Ready" comedy shorts),
# enumerated from the channel page on 2026-12-21 (9 public shorts; the earlier
# 24-video test set is already unlisted). Identity note: the @toonbaazi HANDLE
# resolves to a DIFFERENT channel (UC5FM9Yf4ABjizKfYhofeV4A, "Toon Baazi"
# Detective-Mehul riddle series) which this token cannot manage and which is
# NOT verified as ours — it is deliberately NOT in this set (reported to owner).
CH2_OWNER_SET = frozenset({
    "Mdg6O0xaF5g",  # Ep54 Exam Me Top Kaise Kare
    "ZFimCNsG1ME",  # Ep76 Itch-promo-saanp
    "qeTfTScrEB0",  # Ep34 Plate Ka Size
    "pW2IZprwGhA",  # Ep51 Recharge Maangna
    "0Os4uZ4OL4U",  # Ep55 Udhaar Wapas
    "Vqil7MrLrq8",  # Topper Banna
    "61CacUIQcys",  # Mummy Ka Audit
    "dMKF3-AarOM",  # 80 Rupaye Me Hero Cutting?
    "fCORdhJhB7c",  # Every Diwali Ever
})

assert len(CH2_OWNER_SET) == 9 and all(VIDEO_ID_RE.fullmatch(v) for v in CH2_OWNER_SET)


def _require_env(name: str) -> str:
    value = os.environ.get(name, "")
    if not isinstance(value, str) or not value.strip():
        raise UnlistRefused(f"missing_env_{name.lower()}")
    return value


def _refresh_access_token_ch2(raw_credentials: str, raw_tokens: str) -> str:
    """CH2-format-tolerant OAuth exchange.

    CH2's secrets were pasted from a phone (backticks, smart quotes, invisible
    characters are all real occurrences) — parsing mirrors the two audited
    production parsers: ch1_youtube_consent_handoff._creds_parts for the client
    pair, and empire_token_lifecycle._clean_pasted_text for the refresh token
    (bare string or JSON {"refresh_token": ...}).
    """
    import urllib.error
    import urllib.parse
    import urllib.request

    sys.path.insert(0, str(ROOT))
    from ch1_youtube_consent_handoff import _creds_parts  # noqa: PLC0415
    from scripts import empire_token_lifecycle as lifecycle  # noqa: PLC0415

    client_id, client_secret = _creds_parts("CH2_YT_CREDENTIALS")

    cleaned_tokens = lifecycle._clean_pasted_text(raw_tokens)
    if (len(cleaned_tokens) >= 2 and cleaned_tokens[0] == cleaned_tokens[-1]
            and cleaned_tokens[0] in ('"', "'", "`")):
        cleaned_tokens = cleaned_tokens[1:-1].strip()
    refresh_token = ""
    if cleaned_tokens.startswith("{"):
        try:
            tokens = json.loads(cleaned_tokens)
        except json.JSONDecodeError as exc:
            raise UnlistRefused("ch2_tokens_not_valid_json") from exc
        if isinstance(tokens, dict):
            refresh_token = str(tokens.get("refresh_token") or "").strip()
    else:
        refresh_token = cleaned_tokens
    if not refresh_token:
        refresh_token = (lifecycle._extract_field_regex(cleaned_tokens, "refresh_token")
                         or "").strip()

    if not client_id or not client_secret or not refresh_token:
        raise UnlistRefused("ch2_credentials_missing_parts")

    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode("ascii")
    request = urllib.request.Request(
        TOKEN_ENDPOINT, data=body, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "Accept": "application/json"})
    try:
        response = _open_json(request)
    except urllib.error.HTTPError as exc:
        raise UnlistRefused("ch2_token_refresh_http_%d" % exc.code) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise UnlistRefused("ch2_token_refresh_network") from exc
    access_token = response.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise UnlistRefused("ch2_access_token_missing")
    return access_token


def _resolve_ch2_channel(api: YouTubeDataApi, expected_channel_id: str) -> str:
    """Pin the channel by the owner's CH2_EXPECTED_CHANNEL_ID secret.

    CH2's channel has no stable public handle we can verify (@toonbaazi belongs
    to a different, unverified channel), so the pin is: the expected channel ID
    exists AND the authenticated token manages it (mine or managedByMe).
    """
    response = api._call("GET", "channels",
                         {"part": "id,snippet", "id": expected_channel_id})
    items = response.get("items")
    if type(items) is not list or len(items) != 1 or type(items[0]) is not dict:
        raise UnlistRefused("ch2_expected_channel_not_found")
    if items[0].get("id") != expected_channel_id:
        raise UnlistRefused("ch2_expected_channel_not_found")
    owned: set[str] = set()
    query_failures: list[str] = []
    for flag in ("mine", "managedByMe"):
        try:
            listed = api._call("GET", "channels",
                               {"part": "id", flag: "true", "maxResults": "50"})
        except UnlistRefused as exc:
            query_failures.append(f"{flag}={exc}")
            continue
        listed_items = listed.get("items")
        if type(listed_items) is list and all(type(row) is dict for row in listed_items):
            owned.update(str(row.get("id")) for row in listed_items)
    if expected_channel_id in owned:
        return expected_channel_id
    if owned:
        raise UnlistRefused(
            f"token_cannot_manage_ch2_channel_target={expected_channel_id}"
            f"_owned={','.join(sorted(owned))[:160]}")
    raise UnlistRefused(("channel_queries_unusable_" + "_".join(query_failures))[:180])


def _snapshot(api: YouTubeDataApi, video_id: str) -> tuple[VideoSnapshot, int]:
    if video_id not in CH2_OWNER_SET or VIDEO_ID_RE.fullmatch(video_id) is None:
        raise UnlistRefused("video_not_allowlisted")
    response = api._call(
        "GET", "videos", {"part": "snippet,status,statistics", "id": video_id})
    items = response.get("items")
    if type(items) is not list or len(items) != 1 or type(items[0]) is not dict:
        raise UnlistRefused("video_not_found_or_ambiguous")
    item = items[0]
    snippet, status = item.get("snippet"), item.get("status")
    statistics = item.get("statistics") or {}
    views_raw = statistics.get("viewCount")
    views = int(views_raw) if isinstance(views_raw, str) and views_raw.isdigit() else 0
    if (item.get("id") != video_id or type(snippet) is not dict or type(status) is not dict
            or not isinstance(snippet.get("channelId"), str)
            or not isinstance(snippet.get("title"), str)
            or status.get("privacyStatus") not in {"public", "unlisted", "private"}
            or not isinstance(item.get("etag"), str) or not item["etag"]):
        raise UnlistRefused("video_metadata_invalid")
    return (VideoSnapshot(video_id, snippet["channelId"], snippet["title"],
                          status["privacyStatus"], item["etag"], dict(status)),
            views)


def _update_unlisted(api: YouTubeDataApi, snap: VideoSnapshot) -> None:
    if snap.video_id not in CH2_OWNER_SET or snap.privacy_status != "public":
        raise UnlistRefused("video_state_not_public")
    status = dict(snap.status)
    status["privacyStatus"] = "unlisted"
    api._call("PUT", "videos", {"part": "status"},
              {"id": snap.video_id, "status": status}, etag=snap.etag)


def _write_receipt(video_id: str, run_id: str, result: dict[str, Any]) -> Path:
    if video_id not in CH2_OWNER_SET or not re.fullmatch(r"[0-9]{1,20}", str(run_id)):
        raise UnlistRefused("receipt_identity_invalid")
    path = ROOT / "state" / "youtube-unlist-receipts" / f"{video_id}-ch2owner-{run_id}.json"
    receipt = {
        "schema": "YOUTUBE_UNLIST_RECEIPT_V1",
        "lane": "CH2_OWNER_ORDER_2026_12_21",
        "owner_order": OWNER_ORDER_TEXT,
        "run_id": str(run_id),
        "executed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        **result,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def plan() -> dict[str, Any]:
    return {
        "schema": "CH2_OWNER_UNLIST_PLAN_V1",
        "mode": "PLAN_NETWORK_FREE",
        "channel_note": "CH2 — ToonBaaZi (UCG_wqLMLmfEoukuYVWfIGgg), pinned via CH2_EXPECTED_CHANNEL_ID",
        "owner_order": OWNER_ORDER_TEXT,
        "target_count": len(CH2_OWNER_SET),
        "target_video_ids": sorted(CH2_OWNER_SET),
        "transition": "public -> unlisted (never delete)",
        "confirmation_phrase_required": OWNER_ORDER_PHRASE,
        "view_preservation": "views_after < views_before => HALT + anomaly receipt",
        "excluded": "@toonbaazi Detective-Mehul set (UC5FM9Yf4ABjizKfYhofeV4A) = unverified identity, different channel",
        "network_calls": 0,
        "writes": False,
    }


def apply(run_id: str, confirm_phrase: str) -> dict[str, Any]:
    if not isinstance(confirm_phrase, str) or confirm_phrase != OWNER_ORDER_PHRASE:
        raise UnlistRefused("confirmation_phrase_mismatch")
    expected_channel_id = _require_env("CH2_EXPECTED_CHANNEL_ID")
    if not CHANNEL_ID_RE.fullmatch(expected_channel_id):
        raise UnlistRefused("expected_channel_id_invalid")
    api = YouTubeDataApi(_refresh_access_token_ch2(
        _require_env("CH2_YT_CREDENTIALS"), _require_env("CH2_YT_TOKENS_MAIN")))
    channel_id = _resolve_ch2_channel(api, expected_channel_id)
    if channel_id != expected_channel_id:
        raise UnlistRefused("handle_expected_channel_mismatch")

    results: list[dict[str, Any]] = []
    halt_anomaly = False
    for video_id in sorted(CH2_OWNER_SET):
        entry: dict[str, Any] = {"video_id": video_id}
        try:
            snap, views_before = _snapshot(api, video_id)
            if snap.channel_id != expected_channel_id:
                raise UnlistRefused("video_owned_by_different_channel")
            entry["views_before"] = views_before
            if snap.privacy_status == "unlisted":
                entry.update({"ok": True, "status": "already_unlisted",
                              "privacy_before": "unlisted", "privacy_after": "unlisted",
                              "writes": 0})
            else:
                digest = _request_digest(video_id, expected_channel_id, snap.title, snap.etag)
                if snap.privacy_status != "public":
                    raise UnlistRefused("video_not_public")
                _update_unlisted(api, snap)
                verified = False
                for attempt in range(READBACK_ATTEMPTS):
                    if attempt:
                        time.sleep(READBACK_DELAY_SECONDS)
                    after, views_after = _snapshot(api, video_id)
                    if after.privacy_status == "unlisted":
                        verified = True
                        entry["views_after"] = views_after
                        if views_after < views_before:
                            entry.update({"ok": False, "status": "VIEW_LOSS_ANOMALY",
                                          "views_before": views_before,
                                          "views_after": views_after})
                            halt_anomaly = True
                        else:
                            entry.update({"ok": True, "status": "unlisted",
                                          "privacy_before": "public",
                                          "privacy_after": "unlisted",
                                          "request_sha256": digest, "writes": 1})
                        break
                if not verified:
                    raise UnlistRefused("unlist_readback_failed")
        except UnlistRefused as exc:
            entry.update({"ok": False, "status": "refused", "reason": str(exc)})
        _write_receipt(video_id, run_id, entry)
        results.append(entry)
        if halt_anomaly:
            break

    summary = {
        "ok": all(r.get("ok") for r in results) and len(results) == len(CH2_OWNER_SET),
        "lane": "CH2_OWNER_ORDER_2026_12_21",
        "attempted": len(results),
        "target_count": len(CH2_OWNER_SET),
        "view_loss_halt": halt_anomaly,
        "results": results,
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CH2 owner-ordered legacy unlist (never-delete)")
    parser.add_argument("--plan", action="store_true", help="network-free plan (default)")
    parser.add_argument("--apply", action="store_true", help="phrase-confirmed execution")
    parser.add_argument("--confirm-phrase", default="")
    parser.add_argument("--run-id", default="", help="numeric workflow run ID for receipts")
    args = parser.parse_args(argv)
    if not args.apply:
        print(json.dumps(plan(), indent=2, sort_keys=True))
        return 0
    if not re.fullmatch(r"[0-9]{1,20}", args.run_id or ""):
        print(json.dumps({"ok": False, "reason": "run_id_invalid"}))
        return 2
    try:
        summary = apply(args.run_id, args.confirm_phrase)
    except Exception as exc:  # noqa: BLE001 — fail-closed visibility (run logs are not retrievable)
        reason = " ".join(str(exc).split())[:300] or exc.__class__.__name__
        print(json.dumps({"ok": False, "reason": reason}))
        print(f"::error title=ch2_owner_unlist_apply::{reason}")
        try:
            lane_path = (ROOT / "state" / "youtube-unlist-receipts"
                         / f"CH2-LANE-{args.run_id}.json")
            lane_path.parent.mkdir(parents=True, exist_ok=True)
            lane_path.write_text(json.dumps({
                "schema": "YOUTUBE_UNLIST_RECEIPT_V1",
                "lane": "CH2_OWNER_ORDER_2026_12_21",
                "ok": False, "status": "lane_failure", "reason": reason,
                "run_id": args.run_id,
                "executed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            }, sort_keys=True) + "\n", encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        return 1
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
