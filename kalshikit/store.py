"""
SQLite run log: one row per pipeline run plus a price snapshot of every market it looked at.

Single file, append-only, safe to read while a run is writing (WAL). Schema changes are
additive: new columns are added on open, so an old database keeps working after an upgrade.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL DEFAULT 'running',  -- running | ok | failed
    error         TEXT
);
CREATE TABLE IF NOT EXISTS market_snapshots (
    run_id        INTEGER NOT NULL REFERENCES runs(id),
    ticker        TEXT NOT NULL,
    captured_at   TEXT NOT NULL,
    yes_bid       REAL,
    yes_ask       REAL,
    last_price    REAL,
    volume        REAL,
    open_interest REAL,
    close_time    TEXT,
    PRIMARY KEY (run_id, ticker)
);
CREATE INDEX IF NOT EXISTS idx_snapshots_ticker ON market_snapshots(ticker, captured_at);
"""

# Columns added after the first release. Listed here so existing databases pick them up.
RUN_COLUMNS = {
    "n_fetched": "INTEGER",
    "n_shortlisted": "INTEGER",
    "n_researched": "INTEGER",
    "n_flagged": "INTEGER",
    "cost_usd": "REAL",
    "duration_seconds": "REAL",
    "fetch_truncated": "INTEGER",
    "meta_json": "TEXT",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _num(market: dict, *keys: str) -> float | None:
    """First present numeric field, accepting both cents ints and '0.4200' dollar strings."""
    for k in keys:
        v = market.get(k)
        if v in (None, ""):
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return None


class RunLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        have = {r["name"] for r in self.conn.execute("PRAGMA table_info(runs)")}
        for name, sql_type in RUN_COLUMNS.items():
            if name not in have:
                self.conn.execute(f"ALTER TABLE runs ADD COLUMN {name} {sql_type}")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ── writes ──────────────────────────────────────────────────────────────

    def start_run(self) -> int:
        cur = self.conn.execute("INSERT INTO runs (started_at) VALUES (?)", (_now(),))
        self.conn.commit()
        return cur.lastrowid

    def finish_run(self, run_id: int, *, status: str = "ok", error: str | None = None,
                   meta: dict | None = None, **counts) -> None:
        unknown = set(counts) - set(RUN_COLUMNS)
        if unknown:
            raise ValueError(f"unknown run fields: {sorted(unknown)}")
        fields = {"finished_at": _now(), "status": status, "error": error, **counts}
        if meta is not None:
            fields["meta_json"] = json.dumps(meta, sort_keys=True)
        assignments = ", ".join(f"{k} = ?" for k in fields)
        self.conn.execute(f"UPDATE runs SET {assignments} WHERE id = ?", (*fields.values(), run_id))
        self.conn.commit()

    @contextmanager
    def run(self) -> Iterator[dict]:
        """Context manager: yields a dict to fill with counts; marks the run failed on error."""
        run_id = self.start_run()
        counts: dict = {"run_id": run_id}
        try:
            yield counts
        except BaseException as e:
            self.finish_run(run_id, status="failed", error=f"{type(e).__name__}: {e}"[:500])
            raise
        else:
            counts.pop("run_id")
            meta = counts.pop("meta", None)
            self.finish_run(run_id, meta=meta, **counts)

    def snapshot_markets(self, run_id: int, markets: Iterable[dict]) -> int:
        ts = _now()
        rows = [
            (run_id, m["ticker"], ts,
             _num(m, "yes_bid_dollars", "yes_bid"), _num(m, "yes_ask_dollars", "yes_ask"),
             _num(m, "last_price_dollars", "last_price"), _num(m, "volume_fp", "volume"),
             _num(m, "open_interest_fp", "open_interest"), m.get("close_time"))
            for m in markets if m.get("ticker")
        ]
        self.conn.executemany(
            "INSERT OR REPLACE INTO market_snapshots VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        self.conn.commit()
        return len(rows)

    # ── reads ───────────────────────────────────────────────────────────────

    def last_successful_run(self) -> datetime | None:
        row = self.conn.execute(
            "SELECT MAX(started_at) FROM runs WHERE status = 'ok'").fetchone()
        return datetime.fromisoformat(row[0]) if row and row[0] else None

    def recent_runs(self, limit: int = 10) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]

    def price_history(self, ticker: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT captured_at, yes_bid, yes_ask, last_price, volume FROM market_snapshots "
            "WHERE ticker = ? ORDER BY captured_at", (ticker,))]
