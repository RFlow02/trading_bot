# ER04 — Causality Tests

**PASS. No lookahead was found by deterministic tests, by full-population mechanical audits, by 540
real-data future-mutation falsifications, or by an independent raw-level reconstruction.**

Predictors at D use only book observations received at or before D. Labels use the as-of
observation at or before D+h, and future values never enter a predictor.

## 1. Conventions (frozen in `PROTOCOL.md` §4)

| Item | Rule |
|---|---|
| Availability clock | `local_received_monotonic_ns`, taken right after `watch_order_book` returns |
| Exchange timestamps | carried for diagnostics only; never used to decide what was observable at D |
| Feature state | latest observation with receive ≤ D, valid, in the open validity interval, age ≤ 1000 ms (inclusive) |
| Validity interval at D | determined only by stream events observed ≤ D |
| Volatility feature | as-of state at D−5 s, then every observation received in (D−5 s, D]; any invalid observation → feature unavailable |
| Ordering | (receive ns, raw line); zero receive-ns ties in the data; no sub-millisecond exchange order invented |
| Latency | a record is usable at its receive instant (zero post-receive processing) — optimistic, see `LIMITATIONS.md` |
| Target | latest observation with receive ≤ D+h, age ≤ 1000 ms, same validity interval, no invalid observation in (feature, D+h] |
| Unavailable target | excluded from both predictors; never imputed as unchanged |

## 2. Deterministic tests (`scripts/test_er04.py`, 18/18 PASS; log `stark_evidence/econ_research_04/logs/tests_final.log`)

| # | Requirement | Test | Result |
|---|---|---|---|
| 1 | Balanced book: microprice = mid | `test_01` | PASS |
| 2 | Bid-heavy → toward ask | `test_02` | PASS |
| 3 | Ask-heavy → toward bid | `test_03` | PASS |
| 4 | Microprice within [bid, ask]; exact identity | `test_04` (2000 random books + an extreme case) | PASS |
| 5 | Zero/invalid depth, crossed, unsorted, touch mismatch, sequence faults rejected | `test_05`, `test_05b` | PASS |
| 6 | Stale/invalid/outside-interval states rejected; 1000 ms boundary inclusive | `test_06` | PASS |
| 7 | Future mutation (perturb, delete, insert crossed record, add closing event after D) leaves predictors at D identical | `test_07` (60 random D) | PASS |
| 8 | Feature timestamps ≤ D; full audit and falsification on a synthetic session | `test_08` | PASS |
| 9 | Target is exactly the latest observation ≤ D+h with age ≤ the frozen limit; stale case explicit | `test_09` | PASS |
| 10 | Missing labels are not imputed (stale, continuity break, invalid in horizon); CSV leaves blanks, not zeros | `test_10`, `test_10b` | PASS |
| 11 | Both predictors use exactly the same rows | `test_11` | PASS |
| 12 | Bootstrap pairs the same decisions; matches the historical convention | `test_12`, `test_12b` | PASS |
| 13 | Reproducible outputs | `test_13` (synthetic), plus a double full run (§5) | PASS |
| 14 | Production files unchanged | `test_14` (preservation snapshot), plus the regression suite (§6) | PASS |
| — | Preregistered classification rules | `test_rules` | PASS |

## 3. Full-population audit on the real data (`causality_audit`, every row of every cell)

| Session | Symbol | Feature rows | Target checks | Feature after D | Feature age violations | Target after D+h | Target age violations | Target not latest as-of | Identity ≠ 0 | Micro outside [b,a] | Falsifications (mismatches) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ER02E | ENA/USDT | 7500 | 27862 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 90 (0) |
| ER02E | BNB/USDT | 8950 | 35729 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 90 (0) |
| ER02E | INJ/USDT | 8379 | 32479 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 90 (0) |
| ER03 | ENA/USDT | 8588 | 33657 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 90 (0) |
| ER03 | BNB/USDT | 8946 | 35772 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 90 (0) |
| ER03 | INJ/USDT | 8806 | 34907 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 90 (0) |

The target checks cover the 100 ms, 1 s and 5 s horizons and the 2 s-age sensitivity: 200,406 in
total. Each **real-data falsification** takes one decision in every 100 and rebuilds the timeline as
follows:

- every observation received after D is either deleted or perturbed (bid +1%, ask −1%, quantities
  rescaled);
- a crossed invalid record is inserted 1 ns after D;
- a closing stream event is added 1 ns after D.

All predictors, including the past-volatility feature and the record index, must stay bit-identical.
This held in 540/540 cases.

## 4. Independent reconstruction (`scripts/posthoc_verification.py`)

This script does not import the core library. It parses the raw JSONL again, sorts each symbol's book
records by receive time, and finds the as-of records by bisection. Across 246 sampled rows (41 per
cell), it reproduces:

- the feature line and receive time (≤ D);
- the best bid, best ask and their quantities;
- the 1 s target line, its age (≤ 1000 ms) and the target mid;
- the mid error.

There were **0 mismatches**. The MAE recomputed from the stored prices equals the confirmatory values
to < 1e−12.

## 5. Reproducibility

The full run was executed twice on the frozen runtime into separate directories (`run_a`, `run_b`).
`PREDICTIVE_RESULTS.json` and all six row files are byte-identical; the hashes are in
`stark_evidence/econ_research_04/logs/run_a.sha256` and `run_b.sha256`.

## 6. Separation from execution-model assumptions

- **Not inherited from the execution model:**
  - the Q0 exchange→local mapping;
  - the trade/book same-millisecond priorities;
  - FIFO and queue-ahead estimates;
  - route/place/cancel latencies;
  - the ticker-based markout benchmark.
- **Exchange timestamps.** No record is treated as available at D because its exchange timestamp
  precedes D. Availability is the receive instant only.
- **Simulated quantities.** Trade-through classes and other simulated-execution quantities are not
  used anywhere.

## 7. Residual causal caveats

These are documented, not tested away:

- Receive-time availability assumes zero processing latency after receipt. A production consumer
  would see each state slightly later. Because the microprice is worse even with this optimistic
  convention, the caveat cannot rescue a positive result.
- The book feed itself is the venue's 100 ms aggregation. What the venue knew between pushes is not
  observable.
- The decision grid's end point depends on the session's last record, which is a design constant.
  It is not a predictor.
