"""Empire agent dispatch = the hierarchy's execution layer (Owner: agents lagao)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dispatch_fast_all_lanes():
    p = subprocess.run([sys.executable, "scripts/empire_agent_dispatch.py", "--fast"],
                       capture_output=True, text=True, timeout=300, cwd=ROOT)
    # handoff file written + valid schema
    hands = sorted((ROOT / "state").glob("agent-dispatch-*.json"))
    assert hands, "no handoff written"
    d = json.loads(hands[-1].read_text(encoding="utf-8"))
    assert d["schema"] == "EMPIRE_AGENT_DISPATCH_V1"
    assert d["lanes_total"] == 7
    assert d["lanes_ok"] == 7, f"lane failures: {[k for k,v in d['results'].items() if not v['ok']]}"
    assert p.returncode == 0


def test_lanes_cover_hierarchy():
    sys.path.insert(0, str(ROOT / "scripts"))
    import empire_agent_dispatch as ad

    assert set(ad.LANES) == {"master_control", "content", "paper_trading",
                             "engineering_security", "council", "channel_teams",
                             "hygiene_sync"}
