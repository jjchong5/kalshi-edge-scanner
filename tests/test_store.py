import sqlite3

import pytest

from kalshikit import RunLog


def test_run_lifecycle_and_snapshots(tmp_path):
    log = RunLog(tmp_path / "runs.sqlite")
    with log.run() as r:
        n = log.snapshot_markets(r["run_id"], [
            {"ticker": "A", "yes_bid_dollars": "0.4100", "yes_ask_dollars": "0.4300",
             "volume_fp": "1200.00", "close_time": "2026-11-01T00:00:00Z"},
            {"ticker": "B", "yes_bid": 7, "yes_ask": 9},  # older cents-int fields
            {"title": "no ticker, skipped"},
        ])
        r.update(n_fetched=3, n_shortlisted=2, cost_usd=0.0, meta={"note": "test"})
    assert n == 2
    run = log.recent_runs(1)[0]
    assert run["status"] == "ok" and run["n_shortlisted"] == 2 and '"note"' in run["meta_json"]
    hist = log.price_history("A")
    assert hist[0]["yes_bid"] == pytest.approx(0.41) and hist[0]["volume"] == 1200
    assert log.price_history("B")[0]["yes_ask"] == 9
    assert log.last_successful_run() is not None


def test_failed_run_is_recorded_and_reraised(tmp_path):
    log = RunLog(tmp_path / "runs.sqlite")
    with pytest.raises(RuntimeError):
        with log.run():
            raise RuntimeError("upstream down")
    run = log.recent_runs(1)[0]
    assert run["status"] == "failed" and "upstream down" in run["error"]
    assert log.last_successful_run() is None


def test_unknown_fields_rejected(tmp_path):
    log = RunLog(tmp_path / "runs.sqlite")
    rid = log.start_run()
    with pytest.raises(ValueError):
        log.finish_run(rid, n_bogus=1)


def test_old_database_is_migrated_in_place(tmp_path):
    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE runs (id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, "
                 "finished_at TEXT, status TEXT NOT NULL DEFAULT 'running', error TEXT)")
    conn.execute("INSERT INTO runs (started_at, status) VALUES ('2026-06-01T00:00:00+00:00', 'ok')")
    conn.commit(); conn.close()

    log = RunLog(path)
    cols = {r["name"] for r in log.conn.execute("PRAGMA table_info(runs)")}
    assert {"n_fetched", "cost_usd", "duration_seconds"} <= cols
    assert log.last_successful_run().year == 2026  # old rows survive
