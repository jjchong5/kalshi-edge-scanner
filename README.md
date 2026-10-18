# Kalshi Edge Scanner

![python](https://img.shields.io/badge/python-3.10%2B-blue)

An automated research pipeline for [Kalshi](https://kalshi.com), a US regulated
prediction-market exchange. It reads every open market and shortlists the few thousand worth a
look. The strongest candidates are researched against sourced web evidence, and the few dozen
whose price looks wrong come back as a ranked report on my phone. It has run on a schedule
since June 2026.

*All figures are a snapshot as of 2026-10-18.*

> **Methods are private.** The research method, selection rules, thresholds and trading code
> live in a private repository. I trade on the findings with real money; amounts, positions and
> specific markets stay private too. This repo shows what the system does and what it has
> produced, and publishes the general-purpose parts as a small, tested package.

## At a glance

| | |
|---|---|
| Scans run | ~70 since June 2026 (Kalshi, plus a Polymarket trial) |
| Market universe | ~145,000 open single markets (parlays excluded), ~66,000 inside the scan window |
| Findings logged | ~800, each tracked until its market settles; ~420 settled and scored by mid-October |
| Real-money trades on findings | 66 closed: 55% won, profit factor 1.6, +12% on capital deployed after fees ([details](#trading-results)) |
| Cost | single-digit dollars of model API spend per Kalshi scan |
| Schedule | four scans a week on an always-on Mac mini, with push alerts for every report and failure |
| Private codebase | 700+ automated tests |

## How it works

```mermaid
flowchart LR
    A["<b>Fetch</b><br/>every open market<br/>in the window"] --> B["<b>Filter</b><br/>liquidity and<br/>category rules"]
    B --> C["<b>Research</b><br/>sourced web evidence<br/>per market"]
    C --> D["<b>Report</b><br/>ranked findings,<br/>pushed to phone"]
    A -.-> S[("SQLite<br/>runs, prices, findings")]
    D -.-> S
    S -.-> T["<b>Tracking</b><br/>resolutions, price<br/>convergence, calibration"]
```

One full-coverage scan (2026-10-16, real counts):

| Stage | Markets |
|---|---|
| Open on the exchange (single markets, no parlays) | 144,603 |
| Closing inside the scan window | 66,027 |
| Shortlisted and assigned to research | 3,906 |
| Reached a recorded outcome | 2,835 |
| Findings in the report | 157 |

The other 1,071 assigned markets were never researched, because one model provider's prepaid
credit ran out partway through the run. The report listed them as unaccounted and raised an
error, so the gap was visible. It did not present itself as a clean run. Routine scheduled
scans research the top 150–200 of a ~2,000-market shortlist in one to one and a half hours.

The [redacted sample report](docs/sample_report.md) shows what a report looks like.

## Trading results

I trade on the findings with real money. The scanner proposes a trade; I decide whether to act
and how much. These results come from Kalshi's own fill and settlement records, net of fees. They
cover every market I had fully closed (settled or exited) from late June to early October 2026.
Open positions are excluded. Dollar amounts and specific markets stay private.

| Trades | Markets closed | Won | Profit factor | Return on capital deployed |
|---|---|---|---|---|
| On a scanner finding | 66 | 55% | 1.6 | +11.6% |
| All trades since the first scanner-assisted order (2026-06-26) | 83 | 53% | 1.5 | +9.7% |

- **Profit factor:** gross gains divided by gross losses.
- **Return on capital deployed:** net realized profit divided by the cost of every contract bought.
  Capital that is recycled across trades counts each time it is used, which makes this the
  conservative measure.
- Both rows stay profitable with the three largest winners removed.

## What the record shows: the scanner finds candidates, my decisions make the edge

Each scanner recommendation is logged with the price at which it could have been bought. That
makes it possible to compare the scanner's own record with my trades on the same markets. The
paper record buys one contract at the recommended price and holds it to settlement.

| | Markets | Won | Win rate implied by price paid | Return on capital |
|---|---|---|---|---|
| Scanner recommendations, paper | 263 | 44.5% | 44.4% | +0.2% |
| The recommendations I traded, paper | 79 | 45.6% | 49.1% | −7.1% |
| My real trades on those recommendations | 66 | 54.5% ended in profit | 48.9% | +11.6% |

On their own, the recommendations are flat: they win about as often as their prices say they
should. The edge isn't in which ones I picked either. On paper, the ones I traded did slightly
worse than the ones I passed on. My real entry prices matched the recommended prices (48.9%
against 49.1%), so the gap between the paper result and my real result comes from what happened
after the recommendation: when to enter, how much to put in, and when to exit. I haven't broken
that down further, and these are small samples (66 to 263 markets), so treat the direction as
more reliable than the exact figures.

The scanner does coverage and research: it reads more markets and sources each week than I could
by hand and narrows them to a shortlist worth a decision. In this record, the judgment that makes
the money is mine.

## Engineering problems solved

- **Complete coverage, not "the first N."** An early version stopped at a fixed page cap and
  called the first 51,000 markets "everything." The fetch now reports truncation, and a coverage
  ledger gives every assigned market exactly one end state, so a gap shows up as an error.
- **Resilient API access.** Rate limits and transient 5xx errors are retried with backoff that
  honors `Retry-After`. One rate-limited page no longer ends a multi-hour scan.
- **Schedules that survive sleep.** A laptop misses cron slots while the lid is closed. On wake,
  the scheduler compares the last successful run with the last slot due and books a catch-up.
- **Cost control.** Every model call is written to a per-call cost ledger. A monthly cap has a
  hard stop and an early-warning alert.
- **Loud failures.** Crashes, billing rejections and coverage gaps go to my phone. They used
  to show up only in a log file.
- **Honest reports.** The report flags stale evidence, findings that disagree across related
  markets, and findings an official source contradicts, for manual review.

## What's in this repo

`kalshikit/` is the general-purpose layer of the scanner, rewritten as a standalone package.
It is built on the standard library plus `cryptography`, and has no order-placement methods.

| Module | What it does |
|---|---|
| [`auth.py`](kalshikit/auth.py) | Kalshi's RSA-PSS request signing (SHA-256, MGF1, digest-length salt) |
| [`client.py`](kalshikit/client.py) | Read-only REST client: cursor pagination that reports truncation, retry/backoff on 429 and 5xx, signing for portfolio reads, injectable transport for offline tests |
| [`ratelimit.py`](kalshikit/ratelimit.py) | Thread-safe minimum-interval rate limiter |
| [`store.py`](kalshikit/store.py) | SQLite run log with price snapshots, WAL mode and additive schema migrations |
| [`schedule.py`](kalshikit/schedule.py) | Weekly schedule with DST-correct slot math and laptop catch-up, wired into APScheduler |

Each module has tests in [`tests/`](tests/).
[`examples/market_window.py`](examples/market_window.py) runs the fetch and filter stages end to
end against the live public API, with no key needed, using the neutral settings in
[`config.example.yaml`](config.example.yaml).

```bash
pip install -r requirements.txt
python -m pytest -q          # 34 passed
python examples/market_window.py --max-pages 3
```

```
fetched 3,000 markets in 3 pages (TRUNCATED at page cap)
kept 1,190 with volume >= 100
logged to data/runs.sqlite
```

Portfolio reads need a Kalshi API key in `KALSHI_API_KEY_ID` and `KALSHI_PRIVATE_KEY_PATH`.

## Stack

Python · Kalshi REST API v2 (RSA-PSS signed) · LLM research with web search · SQLite ·
APScheduler, launchd and Windows Task Scheduler · push notifications · pytest

## License

[MIT](LICENSE) for the code in this repository.

---

Built by [Jon Chong](https://github.com/jjchong5).
