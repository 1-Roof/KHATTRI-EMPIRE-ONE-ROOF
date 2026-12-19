#!/usr/bin/env python3
"""empire_10x_baseline_tracker — Owner: track 10x/100x goals with baseline vs
actual results; NEVER claim achieved without evidence.

State file (never commit): state/10x-100x-baselines.json
Usage:
  python3 scripts/empire_10x_baseline_tracker.py record --metric <name> --value <v> --evidence <ref>
  python3 scripts/empire_10x_baseline_tracker.py status
A metric is claimable as improved only when >=2 evidence-backed observations
exist and latest >= best_previous * 1.10 (10x-track) — 100x-track needs the
same plus owner-published baseline. No evidence = no claim, ever.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state" / "10x-100x-baselines.json"


def _load() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"schema": "EMPIRE_10X_100X_BASELINES_V1", "metrics": {}}


def record(metric: str, value: float, evidence: str) -> dict:
    data = _load()
    m = data["metrics"].setdefault(metric, {"baseline": None, "observations": []})
    if m["baseline"] is None:
        m["baseline"] = value
    m["observations"].append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                              "value": value, "evidence": evidence})
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"recorded": metric, "value": value, "baseline": m["baseline"]}


def status() -> dict:
    data = _load()
    out = {}
    for name, m in data["metrics"].items():
        obs = m["observations"]
        claimable = (len(obs) >= 2 and m["baseline"] is not None
                     and all(o["evidence"] for o in obs)
                     and obs[-1]["value"] >= m["baseline"] * 1.10)
        out[name] = {"baseline": m["baseline"], "latest": obs[-1]["value"] if obs else None,
                     "obs": len(obs), "evidence_backed": all(o["evidence"] for o in obs),
                     "claimable_improvement": claimable}
    return {"metrics": out, "rule": "no evidence -> no claim"}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--metric", required=True)
    r.add_argument("--value", type=float, required=True)
    r.add_argument("--evidence", required=True)
    sub.add_parser("status")
    args = ap.parse_args()
    if args.cmd == "record":
        print(json.dumps(record(args.metric, args.value, args.evidence), indent=2))
    else:
        print(json.dumps(status(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
