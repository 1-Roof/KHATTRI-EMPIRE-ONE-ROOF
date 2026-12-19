"""Market warehouse sync (2026-12-19) - fetch real candles into the warehouse.

The trading session fetches candles only once a day and until 2026-12-19 it
discarded them. This sync bootstraps and tops up the warehouse from the same
public Delta history endpoint, paginating backwards from now, so the
1000-OOS / 50-forward verification target accumulates real data on day one
instead of trickling in at one session per day.

Network use is confined to fetch_page(); everything downstream is the pure,
tested warehouse. Fail-soft by design: a fetch problem returns an error note,
never a crash, never fake candles.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.market_data_warehouse import append_candles, warehouse_stats  # noqa: E402
from scripts.oos_verifier import oos_progress  # noqa: E402

DELTA_CANDLES_URL = ("https://api.delta.exchange/v2/history/candles"
                     "?symbol={symbol}&resolution={resolution}&start={start}&end={end}")
PAGE_SECONDS = 900 * 1000  # 1000 x 15m candles per page (900s each)
USER_AGENT = "khattri-empire"


def _normalize_ts(raw_ts: Any) -> int:
    """Accept seconds or milliseconds; return seconds."""
    ts = int(raw_ts)
    return ts // 1000 if ts > 10 ** 11 else ts


def fetch_page(symbol: str, resolution: str, start_ts: int, end_ts: int,
               timeout: int = 25) -> tuple[list[dict[str, Any]], str | None]:
    """One page of Delta candles -> (normalized rows, timestamp_format_used).

    Delta's history endpoint accepts unix timestamps whose unit is not
    guaranteed across versions, and rows may be arrays or objects. Both
    shapes and both units are tried; the format that returns data is
    reported so the record says what actually worked - never a guess.
    """
    last_error: Exception | None = None
    tried: list[str] = []
    # Probing learned (2026-12-19 live diagnosis): the endpoint accepts ONLY
    # resolution=15m with unix SECONDS (other resolutions and ms windows give
    # HTTP 400), and windows requesting more rows than its per-request cap
    # come back empty. So the window shrinks until rows appear.
    for window_rows in (300, 100, 20):
        end_probe = end_ts
        start_probe = end_ts - window_rows * 900
        url = DELTA_CANDLES_URL.format(symbol=symbol, resolution="15m",
                                       start=start_probe, end=end_probe)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            raw = json.loads(urllib.request.urlopen(req, timeout=timeout).read()).get("result") or []
        except Exception as exc:
            code = getattr(exc, "code", None)
            tried.append(f"rows{window_rows}/HTTP{code or type(exc).__name__}")
            last_error = exc
            continue
        rows: list[dict[str, Any]] = []
        for c in raw:
            try:
                if isinstance(c, dict):
                    # Live probe (2026-12-19): Delta returns dict rows with
                    # full-word keys (open/high/low/close/time/volume).
                    ts = c.get("time", c.get("t"))
                    o = c.get("open", c.get("o"))
                    h = c.get("high", c.get("h"))
                    l = c.get("low", c.get("l"))
                    cl = c.get("close", c.get("c"))
                    if None in (ts, o, h, l, cl):
                        continue
                elif isinstance(c, (list, tuple)) and len(c) >= 5 and c[0]:
                    ts, o, h, l, cl = c[0], c[1], c[2], c[3], c[4]
                else:
                    continue
                rows.append({
                    "symbol": symbol,
                    "resolution": resolution,
                    "date": datetime.fromtimestamp(_normalize_ts(ts), timezone.utc)
                            .strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "open": float(o), "high": float(h),
                    "low": float(l), "close": float(cl),
                })
            except (TypeError, ValueError, KeyError):
                continue
        if rows:
            return rows, f"15m/seconds/rows{window_rows}"
        tried.append(f"rows{window_rows}/empty")
    if last_error is not None:
        raise RuntimeError(";".join(tried)) from last_error
    return [], None


def probe_api(symbol: str = "BTCUSDT", timeout: int = 25) -> dict[str, Any]:
    """Record exactly what the candles endpoint returns - shape, keys, sample.

    Live diagnosis channel: the report lands in the repo even when the CI
    logs are unreachable, so an empty-or-odd response is visible immediately.
    """
    end_ts = int(time.time())
    out: dict[str, Any] = {"probed_symbol": symbol}
    for cand_symbol in (symbol, "BTCUSD"):
        url = DELTA_CANDLES_URL.format(symbol=cand_symbol, resolution="15m",
                                       start=end_ts - 20 * 900, end=end_ts)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            body = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
            result = body.get("result")
            out[cand_symbol] = {
                "http": 200,
                "body_keys": sorted(body.keys()),
                "result_type": type(result).__name__,
                "result_len": len(result) if hasattr(result, "__len__") else None,
                "sample": str(result)[:300],
            }
        except Exception as exc:
            out[cand_symbol] = {"http": getattr(exc, "code", None),
                                "error": type(exc).__name__}
    return out


def bootstrap(symbol: str = "BTCUSDT", resolution: str = "15m",
              pages: int = 4, warehouse_path: Path | None = None,
              pause_seconds: float = 1.0) -> dict[str, Any]:
    """Fetch `pages` historical pages backwards from now into the warehouse."""
    wh_path = warehouse_path
    added_total = 0
    fetched_pages = 0
    errors: list[str] = []
    timestamp_format: str | None = None
    end_ts = int(time.time())
    for _ in range(pages):
        start_ts = end_ts - PAGE_SECONDS
        try:
            rows, fmt = fetch_page(symbol, resolution, start_ts, end_ts)
        except Exception as exc:  # network honesty: record, continue
            errors.append(f"{type(exc).__name__}: {exc}")
            break
        if not rows:
            break
        timestamp_format = timestamp_format or fmt
        result = (append_candles(rows, wh_path) if wh_path
                  else append_candles(rows))
        added_total += result["added"]
        fetched_pages += 1
        end_ts = start_ts
        time.sleep(pause_seconds)
    stats = warehouse_stats(wh_path) if wh_path else warehouse_stats()
    progress = oos_progress(wh_path) if wh_path else oos_progress()
    return {
        "schema": "MARKET_WAREHOUSE_SYNC_V1",
        "symbol": symbol,
        "resolution": resolution,
        "timestamp_format": timestamp_format,
        "probe": probe_api(symbol),
        "pages_fetched": fetched_pages,
        "candles_added": added_total,
        "warehouse": stats,
        "oos": {"state": progress["state"],
                "oos_closes_evaluated": progress["oos_closes_evaluated"],
                "forward_closes": progress["forward_closes"],
                "progress": progress["progress"]},
        "errors": errors,
    }


def main() -> int:
    report = bootstrap()
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
