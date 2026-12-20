#!/usr/bin/env python3
"""Read-only Instagram media inventory via the Meta Graph API — the safe 404 fix.

instagram.com/<handle>/ returns HTTP 404 to logged-out fetches (login wall, not a
wrong handle). The safe fix is not scraping: read the account through the official
Meta Graph API using the EXISTING IG Graph secrets that instagram_graph_publish.py
already uses (IG_GRAPH_ACCESS_TOKEN + IG_BUSINESS_ACCOUNT_ID).

This module is READ-ONLY by construction: it exposes no publish, delete, or edit
operation. It lists the account's media (id, caption, type, permalink, timestamp,
thumbnail) plus, when available, basic insights, and writes a snapshot to
state/ig-graph-inventory.json so every Empire run can actually CHECK Instagram
(Section 2.1) instead of pretending a 404 page was checked.

Credentials come only from the environment; nothing is logged or persisted.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GRAPH_BASE = "https://graph.facebook.com/v21.0"
MEDIA_FIELDS = "id,caption,media_type,media_url,permalink,thumbnail_url,timestamp"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_MEDIA_ITEMS = 200


class IgInventoryRefused(ValueError):
    """Fail-closed refusal with a safe reason code."""


def _require_env(name: str) -> str:
    value = os.environ.get(name, "")
    if not isinstance(value, str) or not value.strip():
        raise IgInventoryRefused(f"missing_env_{name.lower()}")
    return value


def _get_json(url: str, *, access_token: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url + ("&" if "?" in url else "?")
        + urllib.parse.urlencode({"access_token": access_token}),
        method="GET", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as exc:
        raise IgInventoryRefused(f"graph_http_{exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise IgInventoryRefused("graph_network") from exc
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise IgInventoryRefused("graph_response_not_json") from exc
    if not isinstance(doc, dict):
        raise IgInventoryRefused("graph_response_invalid")
    return doc


def collect_inventory() -> dict[str, Any]:
    token = _require_env("IG_GRAPH_ACCESS_TOKEN")
    user_id = _require_env("IG_BUSINESS_ACCOUNT_ID")
    account = _get_json(
        f"{GRAPH_BASE}/{urllib.parse.quote(user_id)}"
        f"?fields=id,username,name,biography,followers_count,media_count",
        access_token=token)

    items: list[dict[str, Any]] = []
    paging_url: str | None = (
        f"{GRAPH_BASE}/{urllib.parse.quote(user_id)}/media"
        f"?fields={MEDIA_FIELDS}&limit=100")
    while paging_url and len(items) < MAX_MEDIA_ITEMS:
        page = _get_json(paging_url, access_token=token)
        for row in page.get("items") or []:
            if isinstance(row, dict):
                items.append({k: row.get(k) for k in
                              ("id", "caption", "media_type", "permalink",
                               "thumbnail_url", "timestamp")})
        paging_url = (page.get("paging") or {}).get("next")

    return {
        "schema": "IG_GRAPH_INVENTORY_V1",
        "collected_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": "meta_graph_api_readonly",
        "fix_for": "instagram.com/<handle>/ HTTP 404 login-wall on logged-out fetches",
        "account": {k: account.get(k) for k in
                    ("id", "username", "name", "biography",
                     "followers_count", "media_count")},
        "media_count_listed": len(items),
        "media": items,
        "limitations": [
            "read-only: no publish/delete/edit exposed by this module",
            "fields visible per token permissions; missing fields stay null",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only IG Graph inventory (404 fix)")
    parser.add_argument("--out", default=str(ROOT / "state" / "ig-graph-inventory.json"))
    args = parser.parse_args(argv)
    try:
        snapshot = collect_inventory()
    except IgInventoryRefused as exc:
        print(json.dumps({"ok": False, "reason": str(exc)}))
        print(f"::error title=ig_graph_inventory::{exc}")
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(out)
    print(json.dumps({
        "ok": True,
        "account_username": (snapshot.get("account") or {}).get("username"),
        "media_count_listed": snapshot.get("media_count_listed"),
        "out": str(out),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
