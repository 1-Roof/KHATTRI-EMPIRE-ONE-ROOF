#!/usr/bin/env python3
"""mobile_ui_safe_zone_gate — tier bar: mobile UI safe zones (Owner 2026-12-19 audit).

Checks that deliverable frames keep important text/graphics inside platform
mobile-UI safe zones (status/nav overlays, IG profile circle, share rails):
  * 9:16 video/still: text within 12% side margins, 10% top, 18% bottom.
  * Square DP (1080x1080): identity content within the centre-safe circle
    (radius 40% of the side — what the platform crops to).
Usage: python3 scripts/mobile_ui_safe_zone_gate.py <manifest.json>
Manifest: {"asset_paths": [...], "text_boxes": [{"frame": 0, "x":..,"y":..,"w":..,"h":..}]}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Safe-zone margins as fractions of frame size (mobile UI overlays).
M = {"left": 0.12, "right": 0.12, "top": 0.10, "bottom": 0.18}
DP_CIRCLE_RADIUS = 0.40  # fraction of square side


def check_box(w: int, h: int, box: dict, square: bool) -> list[str]:
    failures: list[str] = []
    x, y, bw, bh = (float(box.get(k, 0)) for k in ("x", "y", "w", "h"))
    if square:
        # DP: every text box centre must sit inside the centre-safe circle.
        cx, cy = (x + bw / 2) / w - 0.5, (y + bh / 2) / h - 0.5
        if (cx * cx + cy * cy) ** 0.5 > DP_CIRCLE_RADIUS:
            failures.append(f"dp_circle_unsafe:{box}")
    else:
        if x < M["left"] * w or x + bw > (1 - M["right"]) * w:
            failures.append(f"side_margin_violation:{box}")
        if y < M["top"] * h or y + bh > (1 - M["bottom"]) * h:
            failures.append(f"vertical_margin_violation:{box}")
    return failures


def _probe_size(path: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image
        if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            with Image.open(path) as im:
                return im.size
    except Exception:  # noqa: BLE001
        return None
    return None


def evaluate(manifest: dict) -> dict:
    failures: list[str] = []
    sizes: dict[str, tuple[int, int]] = {}
    for rel in manifest.get("asset_paths", []) or []:
        p = Path(rel)
        if not p.exists():
            failures.append(f"missing_asset:{rel}")
            continue
        size = _probe_size(p)
        if size:
            sizes[str(p)] = size
    for box in manifest.get("text_boxes", []) or []:
        frame = box.get("frame", 0)
        rel = manifest.get("asset_paths", [""])[frame] if manifest.get("asset_paths") else ""
        size = sizes.get(str(Path(rel)))
        if not size:
            failures.append(f"unprobeable_frame:{frame}")
            continue
        w, h = size
        failures.extend(check_box(w, h, box, square=(abs(w - h) <= 4)))
    return {"ok": not failures, "failures": failures, "frames_probed": len(sizes)}


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "failures": ["usage: mobile_ui_safe_zone_gate.py <manifest.json>"]}))
        return 2
    try:
        manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "failures": [f"unreadable manifest: {type(exc).__name__}"]}))
        return 2
    report = evaluate(manifest)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
