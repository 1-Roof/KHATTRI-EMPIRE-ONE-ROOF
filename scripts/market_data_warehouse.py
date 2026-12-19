"""Market data warehouse (2026-12-19) - durable candle accumulation.

Master pending item: "Trading Bot: 1000 OOS + 50 forward closes verification."
That verification needs real accumulated market history. The paper session
already fetches real 15m candles from the public Delta feed for weapon
signals and then discards them. This warehouse keeps every fetched candle
exactly once (dedup on symbol + resolution + date) so closes accumulate over
days and the OOS verification becomes measurable instead of aspirational.

Pure file I/O - no network, no orders. Rows are append-only jsonl.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE_PATH = ROOT / "state" / "market-warehouse.jsonl"


class WarehouseError(RuntimeError):
    pass


def _row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("symbol") or ""), str(row.get("resolution") or ""),
            str(row.get("date") or ""))


def load_candles(path: Path = WAREHOUSE_PATH,
                 symbol: str | None = None) -> list[dict[str, Any]]:
    """Deduped, date-sorted candles. Missing file = empty (nothing accumulated)."""
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise WarehouseError(f"warehouse unreadable: {type(exc).__name__}") from None
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise WarehouseError("warehouse line is not JSON") from None
        if not isinstance(row, dict):
            raise WarehouseError("warehouse line is not an object")
        if symbol is not None and row.get("symbol") != symbol:
            continue
        rows[_row_key(row)] = row
    return [rows[k] for k in sorted(rows, key=lambda k: k[2])]


def append_candles(rows: list[dict[str, Any]],
                   path: Path = WAREHOUSE_PATH) -> dict[str, int]:
    """Append only rows not already stored. Returns added and total counts."""
    if not isinstance(rows, list):
        raise WarehouseError("rows must be a list")
    existing = {_row_key(r) for r in load_candles(path)}
    added = 0
    new_lines = []
    for row in rows:
        if not isinstance(row, dict):
            raise WarehouseError("every candle must be an object")
        if not row.get("date") or not isinstance(row.get("close"), (int, float)):
            raise WarehouseError("candle needs date and numeric close")
        key = _row_key(row)
        if key in existing:
            continue
        existing.add(key)
        new_lines.append(json.dumps(row, sort_keys=True))
        added += 1
    if new_lines:
        with path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(new_lines) + "\n")
    return {"added": added, "total": len(existing)}


def bars_for_engine(rows: list[dict[str, Any]], symbol: str) -> list[dict[str, Any]]:
    """Engine-ready bars: strictly increasing ISO dates, positive closes."""
    picked = sorted((r for r in rows if r.get("symbol") == symbol),
                    key=lambda r: str(r.get("date")))
    bars: list[dict[str, Any]] = []
    for r in picked:
        close = float(r["close"])
        if close <= 0:
            raise WarehouseError("close must be positive")
        bars.append({"date": str(r["date"]), "close": close})
    return bars


def warehouse_stats(path: Path = WAREHOUSE_PATH) -> dict[str, Any]:
    rows = load_candles(path)
    symbols: dict[str, int] = {}
    for r in rows:
        s = str(r.get("symbol") or "")
        symbols[s] = symbols.get(s, 0) + 1
    dates = sorted(str(r.get("date")) for r in rows)
    return {
        "schema": "MARKET_WAREHOUSE_STATS_V1",
        "candles": len(rows),
        "symbols": symbols,
        "first_date": dates[0] if dates else None,
        "last_date": dates[-1] if dates else None,
    }
