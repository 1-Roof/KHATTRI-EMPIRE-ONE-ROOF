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


def fetch_page(symbol: str, resolution: str, start_ts: int, end_ts: int,
               timeout: int = 25) -> list[dict[str, Any]]:
    """One page of raw Delta candle rows -> normalized warehouse rows."""
    url = DELTA_CANDLES_URL.format(symbol=symbol, resolution=resolution,
                                   start=start_ts, end=end_ts)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    raw = json.loads(urllib.request.urlopen(req, timeout=timeout).read()).get("result") or []
    rows: list[dict[str, Any]] = []
    for c in raw:
        if not isinstance(c, list) or len(c) < 5 or not c[0]:
            continue
        try:
            rows.append({
                "symbol": symbol,
                "resolution": resolution,
                "date": datetime.fromtimestamp(int(c[0]), timezone.utc)
                        .strftime("%Y-%m-%dT%H:%M:%SZ"),
                "open": float(c[1]), "high": float(c[2]),
                "low": float(c[3]), "close": float(c[4]),
            })
        except (TypeError, ValueError):
            continue
    return rows


def bootstrap(symbol: str = "BTCUSDT", resolution: str = "15m",
              pages: int = 4, warehouse_path: Path | None = None,
              pause_seconds: float = 1.0) -> dict[str, Any]:
    """Fetch `pages` historical pages backwards from now into the warehouse."""
    wh_path = warehouse_path
    added_total = 0
    fetched_pages = 0
    errors: list[str] = []
    end_ts = int(time.time())
    for _ in range(pages):
        start_ts = end_ts - PAGE_SECONDS
        try:
            rows = fetch_page(symbol, resolution, start_ts, end_ts)
        except Exception as exc:  # network honesty: record, continue
            errors.append(type(exc).__name__)
            break
        if not rows:
            break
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
