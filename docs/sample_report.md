# Sample report (redacted)

This is the layout of a real scan report from 2026-10-16. The pipeline counts and coverage
statuses are that run's real figures. Spend is rounded to its order of magnitude. Market
names, probabilities, prices, edges, reasoning and sources are redacted (`█`). Long tables are
cut to a few rows, some headings are shortened, and private sections are left out. The full report ran to about 7,500 lines.

---

# Kalshi Edge Scan — 2026-10-16

## Dashboard

**Market universe:** 144,603 open single (non-combo) markets on Kalshi, 66,027 within this
scan's close-date window
**Pipeline:** 66,027 fetched → 3,906 shortlisted → 3,906 sent to research → 157 findings
**Runtime:** 2 h 15 m
**Cost:** single-digit dollars of model API spend

**Errors since last run:** 65 ([details](#errors))

---

## Findings

Sorted by edge, largest first. Bold marks a large edge, and a bold close date means the market
closes within 7 days.

| Est. | Price | Edge | ROI | Prev | Δ | Side | Close | Ticker | Flags |
|---|---|---|---|---|---|---|---|---|---|
| █.█% | █.█% | **+██.█pp** | +███% | — | — | NO | 2026-11-03 | KX████████-A██ | |
| █.█% | ██.█% | **+██.█pp** | +███% | +█.█pp | +██.█pp | NO | 2026-11-03 | KX████████-A██ | |
| ██.█% | ██.█% | **+██.█pp** | +███% | — | — | YES | 2026-11-16 | KX████████ | |
| ██.█% | ██.█% | **+██.█pp** | +███% | — | — | NO | 2026-11-03 | KX████████-T██ | stale evidence |
| … | | | | | | | | | |

## Actionable takeaways

### Re-evaluate (16)

- **KX████████** — ████████████████████: ██.█x average daily volume (24h $█,███ vs avg $███).
  News likely broke; re-check whether the edge is still live.
- …

### Persistent edges still open (51)

- **KX████████** → YES [█ scans]: first flagged at +██.█pp, now +█.█pp. Narrowing, so the
  market is moving toward the estimate.
- **KX████████** → NO [█ scans]: first flagged at +██.█pp, now +██.█pp. Widening.
- …

## Source verification

A second pass looks up the official source each market settles on.

**Contradicted by source:**
- **KX████████**: source ██████████████████

## Detailed findings

### KX████████-A██

██████████████████████████████████████████████████████████████████████████████████████████
██████████████████████████████████████████

- **Est.**: █.█% (range █.█%–█%)
- **Price**: █.█%
- **Edge**: **+██.█pp**
- **Side**: BUY NO at █.█%
- **Depth**: ~█,███ contracts available before the price moves against the order
- **Risks**: ████████████████████████████████████████████████████████████
- **Sources**: [████████](#), [████████](#), [████████](#), [████████](#)

---

## Research coverage

**3,906 assigned.** 158 findings, 455 researched with no edge, 523 with insufficient evidence,
1 finding discarded as unsupported, 1,698 skipped by policy, 0 not reached, 1,071 unaccounted.
Every assigned market must end with one terminal status. "Unaccounted" means the run could not
show whether that market was researched, and it is reported as an error.

| Ticker | Status | Reason |
|---|---|---|
| KX█████-26OCT30-T█.██ | skipped_policy | █████████████████ |
| KX█████-26OCT30-T█.██ | no_edge | █████████████████████████████████ |
| KX█████-26OCT30-T█.██ | unaccounted | no coverage row |
| … | … | … |

## Errors

- Batch 143/203 failed: research API returned 429 (prepaid credit exhausted)
- Batch 144/203 failed: research API returned 429 (prepaid credit exhausted)
- …
