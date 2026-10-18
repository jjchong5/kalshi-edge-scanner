"""
Fetch every open Kalshi market closing inside a window, apply a simple liquidity filter, and
log the run plus a price snapshot of each kept market to SQLite. Public data, no API key.

    python examples/market_window.py                      # uses config.example.yaml
    python examples/market_window.py --config my.yaml --max-pages 3

This is the fetch -> filter half of the scanner with neutral settings. The research and
reporting stages are not part of this repository.
"""
from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kalshikit import KalshiClient, PageStats, RunLog  # noqa: E402


def volume(m: dict) -> float:
    for k in ("volume_fp", "volume"):
        try:
            return float(m.get(k) or 0)
        except (TypeError, ValueError):
            pass
    return 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=Path(__file__).resolve().parents[1] / "config.example.yaml")
    ap.add_argument("--max-pages", type=int, help="override fetch.max_pages")
    args = ap.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text())
    fetch, filt = cfg["fetch"], cfg["filter"]
    client = KalshiClient(min_interval=fetch.get("min_interval_seconds", 0.15))
    log = RunLog(cfg["storage"]["path"])

    started = time.monotonic()
    with log.run() as run:
        stats = PageStats()
        markets = list(client.iter_markets(close_within_days=fetch["close_within_days"],
                                           max_pages=args.max_pages or fetch["max_pages"],
                                           stats=stats))
        kept = [m for m in markets if volume(m) >= filt["min_volume"]]
        log.snapshot_markets(run["run_id"], kept)
        run.update(n_fetched=len(markets), n_shortlisted=len(kept),
                   fetch_truncated=int(stats.truncated),
                   duration_seconds=round(time.monotonic() - started, 1))

    print(f"fetched {len(markets):,} markets in {stats.pages} pages"
          f"{' (TRUNCATED at page cap)' if stats.truncated else ''}")
    print(f"kept {len(kept):,} with volume >= {filt['min_volume']}")
    by_event = Counter(m.get("event_ticker", "?").split("-")[0] for m in kept)
    for series, n in by_event.most_common(5):
        print(f"  {series:<28} {n:>5}")
    print(f"logged to {cfg['storage']['path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
