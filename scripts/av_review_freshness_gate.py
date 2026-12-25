#!/usr/bin/env python3
"""Is an A/V verdict about the video the Empire actually ships?

On 2026-12-25 `state/av-auto-review.json` recorded CH3 as "already refused" for a
file whose SHA-256 was `890f0ae9…`, while the repository's CH3 render hashes
`dad74088…`. Instagram had the same drift (`51596a89…` reviewed, `4aa2a841…`
tracked). A refusal of a video that is no longer shipped cannot be quoted as a
verdict on that channel -- and, because a refused video is deliberately given no
further Flash calls, the mistake also stops the real file from ever being
reviewed.

This gate binds every lane's receipt to the tracked artifact and says, per lane:

  CURRENT       receipt SHA == tracked artifact SHA (the verdict is about this file)
  STALE         both exist and differ (the verdict is about some other cut)
  MISSING       the lane's tracked artifact is not in the repository
  UNVERIFIABLE  the lane has no tracked artifact, so a receipt cannot be bound
  NO_RECEIPT    no A/V receipt at all for the lane

It reads and writes only JSON. It never reviews, publishes, or spends a model
call.

Usage:
    python3 scripts/av_review_freshness_gate.py [--av state/av-auto-review.json] \
        [--json state/av-review-freshness-<date>.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "av-review-lane-artifacts.json"
AV_STATE = ROOT / "state" / "av-auto-review.json"
SCHEMA = "AV_REVIEW_FRESHNESS_V1"


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def load_config(path: Path = CONFIG) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    lanes = data.get("lanes")
    if not isinstance(lanes, dict) or not lanes:
        raise ValueError("av review lane map is empty")
    return data


def classify(lane: str, receipt: dict | None, lanes: dict, root: Path = ROOT) -> dict:
    """One lane's binding between its receipt and the tracked artifact."""
    entry = lanes.get(lane) or {}
    rel = entry.get("artifact")
    row = {
        "lane": lane,
        "tracked_artifact": rel,
        "reviewed_sha256": (receipt or {}).get("video_sha256"),
        "review_state": (receipt or {}).get("review_state"),
        "receipt_ok": bool((receipt or {}).get("ok")),
        "verdict": "NO_RECEIPT" if not receipt else "UNKNOWN",
    }
    if not receipt:
        return row
    if not rel:
        row["verdict"] = "UNVERIFIABLE"
        row["why"] = "lane has no tracked artifact, so a receipt cannot be bound to a shipped file"
        return row
    artifact = root / rel
    if not artifact.is_file() or artifact.stat().st_size == 0:
        row["verdict"] = "MISSING"
        row["why"] = "tracked artifact is not in the repository"
        return row
    tracked = sha256_file(artifact)
    row["tracked_sha256"] = tracked
    row["tracked_bytes"] = artifact.stat().st_size
    if not row["reviewed_sha256"]:
        row["verdict"] = "NO_RECEIPT"
        row["why"] = "receipt carries no video hash"
    elif tracked == row["reviewed_sha256"]:
        row["verdict"] = "CURRENT"
        row["why"] = "receipt is about the tracked artifact"
    else:
        row["verdict"] = "STALE"
        row["why"] = ("receipt is about a different cut; a refusal here may not be "
                      "quoted for this channel and the tracked file still needs a review")
    return row


def evaluate(av_path: Path = AV_STATE, config_path: Path = CONFIG,
             root: Path = ROOT) -> dict:
    config = load_config(config_path)
    lanes = config["lanes"]
    state = json.loads(Path(av_path).read_text(encoding="utf-8"))
    receipts = state.get("latest") or {}
    rows = [classify(lane, receipts.get(lane), lanes, root) for lane in sorted(lanes)]
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    stale = [row["lane"] for row in rows if row["verdict"] == "STALE"]
    trustworthy = sorted(
        row["lane"] for row in rows if row["verdict"] in ("CURRENT", "UNVERIFIABLE")
    )
    return {
        "schema": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ok": not stale,
        "verdict": "STALE_RECEIPTS_PRESENT" if stale else "ALL_RECEIPTS_BOUND",
        "av_state": str(av_path),
        "av_updated_at_utc": state.get("updated_at_utc"),
        "counts": dict(sorted(counts.items())),
        "stale_lanes": stale,
        "resolvable_lanes": trustworthy,
        "rows": rows,
        "why_it_matters": (
            "A refused video is deliberately given no further Flash calls, so a "
            "receipt bound to the wrong cut does not just mislead a report -- it "
            "stops the shipped file from ever being reviewed."
        ),
        "authorizes_publish": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--av", type=Path, default=AV_STATE)
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--root", type=Path, default=ROOT,
                    help="workspace the tracked artifact paths are relative to")
    ap.add_argument("--allow-stale", action="store_true",
                    help="report only; exit 0 even when receipts are stale")
    args = ap.parse_args(argv)

    try:
        report = evaluate(args.av, args.config, args.root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        report = {"schema": SCHEMA, "ok": False, "verdict": "UNREADABLE",
                  "reason": f"{type(exc).__name__}: {exc}", "authorizes_publish": False}
        print(json.dumps(report, indent=1))
        return 2

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for row in report["rows"]:
        print(f"{row['lane']:10} {row['verdict']:12} "
              f"reviewed={(row['reviewed_sha256'] or '-')[:12]} "
              f"tracked={(row.get('tracked_sha256') or '-')[:12]}  {row.get('why', '')}")
    print(json.dumps({k: report[k] for k in ("ok", "verdict", "counts", "stale_lanes")}))
    if report["ok"] or args.allow_stale:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
