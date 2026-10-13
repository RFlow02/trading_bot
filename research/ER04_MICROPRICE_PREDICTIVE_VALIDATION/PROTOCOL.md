# ER04 — Microprice Predictive Validation: Preregistered Protocol

**Version `ER04-1.0`. Frozen before any forecast error was computed.** The freeze manifest
`manifests/PROTOCOL_FREEZE.json` holds the SHA256 of this document, the specification, the frozen
configuration, every script and test, and the input captures. The confirmatory rules below must not
change after results are observed. Any later analysis is labelled exploratory.

Date: 13 October 2026. Repository `RFlow02/trading_bot`, HEAD `7154be5f04cbbb28e0ee28f80e809b8607ac7086`.
This is offline predictive research only. It involves no orders, no new capture, no live exchange
requests, no parameter optimisation, no quote policy, no production changes, and no commit or push.

## 1. Question and scope

Does the simple top-of-book microprice predict the future observed mid-price more accurately than the
current mid-price? In other words, does the visible best-level imbalance carry incremental information
about short-horizon mid movements?

A positive answer is **not** an economic trading edge. At most it qualifies the microprice for a
separately preregistered quote-policy comparison. A negative answer must not trigger parameter
fitting on these same sessions.

Out of scope:

- execution fidelity or FIFO (already established as NOT_IDENTIFIABLE by ER03-INJ);
- the historical execution-price markout benchmark (unchanged, not re-based to microprice);
- calibrated (Stoikov-type) microprice models, fitted coefficients, and Flow/OBI signals.

## 2. Prior exposure (disclosed)

- **Sessions.** Both sessions were already analysed by ER02E/F/G, Audits 03/04, ER03 and ER03-INJ for
  fills, queues and markouts. They are temporally separate replications, **not** untouched holdouts.
  As far as I could find in those packages, no prior work computed microprice or imbalance forecast
  errors on them. ER03 explicitly excluded the microprice.
- **Analyst knowledge.** The analyst knows that ER03 found negative at-touch markouts on ENA/BNB, which
  is consistent with informed order flow. The analyst also knows of an earlier live OBI/flow
  observation (`research/outputs/flow_obi_validation_2026-09-26.txt`). That observation used other data
  and another method, and showed near-50% hit rates.
- **Pre-freeze observations.** Two kinds of output were seen before the freeze, both outcome-blind:
  - Phase 0 feed statistics (`outputs/PHASE0_DATA_QUALIFICATION.json`): integrity, inter-arrival times,
    top-change counts, and the exact identity check.
  - The dry run (`outputs/DRY_RUN_AVAILABILITY.json`): feature/target availability counts and causality
    audits.

  **Neither computed a forecast error, an error difference, or any statistic that relates imbalance to
  future prices.**

## 3. Eligible data (fixed; no selection on outcomes)

| Session | session_id | Raw SHA256 | Exchange window (UTC) |
|---|---|---|---|
| ER02E | `0d8d9047968b43e4801d47be42712741` | `3904b10d…0107` | 2026-10-12 18:10–18:41 |
| ER03 | `e0692d72adc943b98bd72d297fc2c2fe` | `3dc35b1c…fcbc7` | 2026-10-13 07:20–07:50 |

- **Symbols.** ENA/USDT, BNB/USDT and INJ/USDT, with no substitution. Each session and each symbol is
  evaluated independently. There is no pooled confirmatory estimate.
- **Excluded source.** The `adoption_v1` ZRO/DOT/INJ capture of 6 October is excluded. It lacks an
  original manifest in its subtree and it was not in the ER-series qualified set. This exclusion was
  decided before any outcome.
- **Source rule.** Predictors and targets both come **only** from `MARKET_BOOK` records. These are
  validated L2 states (`BAND_LIMITED_VALIDATED_MEXC_STATE`, `VALIDATED_CONTIGUOUS_LINEAGE`) from the
  same feed. Ticker and trade records are not used. This avoids mixing two timelines with different
  update processes.

## 4. Timing and causality (frozen)

- **Clock.** `local_received_monotonic_ns`, stamped by `mexc_client.depth_loop` immediately after
  `watch_order_book` returns. It is the time the consumer observed that book state. The decision grid,
  features, targets and bootstrap blocks all use this clock.
  - Exchange timestamps are carried for diagnostics only. They never decide availability, so an
    exchange timestamp before D does not make a record available at D.
  - Q0 exchange-to-local mapping is not needed and is not used.
- **Ordering.** Observations are sorted by (receive ns, raw line). Sub-millisecond exchange ordering
  is never invented. Phase 0 found zero receive-ns ties for book records.
- **Validity intervals.** A `STREAM_EVENT` `DATA_VALID`/`ACTIVE` opens an interval. Any later event
  other than a pre-activation `STREAM_START`/`BOOK_STATE` closes it. The interval at D is determined
  only from events observed at or before D.
- **Book observation validity.** An observation is **invalid** if any of the following holds:
  - receive time missing;
  - state not `ACTIVE`, or the continuity status or contract differs;
  - truncated;
  - empty side, a non-finite or non-positive price or quantity, or an unsorted side;
  - crossed or locked best prices;
  - recorded touch not equal to the first level;
  - lineage, transport or stream generation differs from the first valid record;
  - nonce not strictly increasing;
  - receive-time regression in writer order.

  Invalid observations stay on the timeline and invalidate the as-of state. There is no fallback to an
  older state and no interpolation.
- **Feature state at D.** The latest observation received ≤ D, inside the current validity interval
  and valid, with age `D − recv ≤ 1000 ms` (inclusive). If any condition fails, the feature is
  unavailable for that D (`STALE_FEATURE`, `INVALID_BOOK:*`, `NO_BOOK_IN_INTERVAL` or
  `OUTSIDE_ACTIVE`). Book state is not supervised for freshness inside the Quote Engine: this is a
  research-side rule.
- **Latency convention.** A record is usable at its receive instant: zero processing delay after
  receipt. This is optimistic for production and is listed as a limitation.
- **Target at D+h.** The latest observation received ≤ D+h, under all of these conditions:
  - it is in the same validity interval as D;
  - no invalid observation was received in (feature record, D+h];
  - its age `D+h − recv ≤ 1000 ms`.

  If any condition fails, the target is unavailable: `TARGET_STALE`, `TARGET_INVALID_IN_HORIZON` or
  `TARGET_CONTINUITY_BREAK`. **An unavailable target is never converted to an unchanged price.**
- **Target classes.** Available targets are classified as:
  - `NO_NEW_UPDATE`: same record as the feature;
  - `NEW_UNCHANGED_BEST`: a new record with identical best bid and ask;
  - `NEW_BEST_CHANGED`.
- **Future values.** They are labels only and are never inputs.

## 5. Decisions, horizons and predictors

- **Grid.** D0 is the first valid observation plus 5000 ms. Decisions follow every 200 ms on the
  receive clock while `D + 5000 ms ≤` the last observation. The same decision set is used for every
  horizon.
- **Horizons.**
  - **Primary: 1 s.**
  - Secondary: 5 s.
  - Exploratory: 100 ms.

  At 100 ms the dry run showed 25–58% `NO_NEW_UPDATE` rows and only 12–29% with a changed touch. That
  target is therefore expected to be weakly informative and will be reported as such, not used for
  conclusions.
- **Predictors.** There are no fitted coefficients and no other inputs:
  - `mid = (bid + ask) / 2`
  - `microprice = (ask·bid_qty + bid·ask_qty) / (bid_qty + ask_qty)`
- **Errors.** Both use the common denominator mid_D:
  - `e_mid = 1e4·(mid_D − target)/mid_D`
  - `e_micro = 1e4·(micro_D − target)/mid_D`

## 6. Metrics

**Primary.** For each session × symbol at 1 s, over all rows with an available target (`ALL_VALID`):

- MAE of the mid and MAE of the microprice;
- `ΔMAE = MAE_micro − MAE_mid`, where a negative value means the microprice is better;
- `rel ΔMAE = ΔMAE / MAE_mid`.

**Secondary.** These are nominal 95% intervals, not confirmatory:

- **Errors:** RMSE for both predictors, ΔMSE, ΔRMSE, and the bias (mean error) of each.
- **Direction:** among rows where the target mid ≠ mid_D and the imbalance ≠ 0, the hit rate of
  sign(imbalance) against sign(target − mid). The mid has no directional forecast. Unchanged-mid rows
  are reported separately.
- **Other horizons:** the same metrics at 5 s and 100 ms.
- **Subsets:** each horizon also on `NEW_OBSERVATION` rows (excluding `NO_NEW_UPDATE`).
- **Coverage:** the feature and target status counts, and the number of 60 s blocks.
- **Feature distributions:** spread in ticks and bps, imbalance, |micro − mid| in bps, top-of-book
  depth notional, past 5 s volatility, and feature age.
- **Conditional bins** at 1 s, all defined before results:
  - spread: 1, 2 or ≥3 ticks;
  - |imbalance|: [0,⅓), [⅓,⅔) or [⅔,1];
  - signed imbalance, with cut points ±0.2 and ±0.6;
  - top-depth notional tercile;
  - past-5 s mid-volatility tercile, plus UNAVAILABLE.

  Tercile edges come from the **feature** distribution of all feature-valid decisions of that
  session × symbol, never from outcomes.
- **Between-session contrast** of rel ΔMAE and ΔMAE: the sessions are resampled independently with
  seeds 9 and 10, and the statistic is the ER03 value minus the ER02E value in each draw pair.

Magnitudes are reported in bps. A tiny statistically detectable change may be economically
irrelevant.

## 7. Statistical procedure

- **Bootstrap.** Paired block bootstrap following the historical convention:
  - block key `D_ms // 60000`;
  - keys sorted, `random.Random(9)`, and `rng.choices(keys, k=B)` per draw;
  - 2000 draws;
  - every statistic of a draw is computed from the same drawn rows, so the mid and microprice errors
    stay paired.
- **Percentile indices.** `[int(q_lo·n), min(n−1, int(q_hi·n)−1)]`.
- **Multiplicity.** The primary family is the three symbol-level comparisons. Each session uses a
  Bonferroni interval at 1 − 0.05/3 (98.33%; q_lo = 0.05/6). A per-symbol claim needs **both**
  sessions (intersection–union), so no further correction is applied. The nominal 95% intervals are
  also reported.
- **Overlapping labels.** With a 200 ms grid, 1 s labels overlap, and so do 5 s labels.
  Blocks of 60 s (≫ 5 s) carry this dependence. Rows are never treated as independent.
- **Block-length sensitivity.** 120 s blocks (about 15 blocks) and 300 s blocks (about 6 blocks, below
  the 10-block gate, so descriptive only).
- **Target-age sensitivity.** A 2000 ms maximum target age at 1 s. This adds back rows with no update in
  the horizon, as `NO_NEW_UPDATE`.

## 8. Decision rules (per symbol, primary 1 s, ALL_VALID, Bonferroni intervals)

**Session gates.** A session fails if any of the following holds:

- n < 300 rows;
- fewer than 10 blocks;
- fewer than 95% valid draws for ΔMAE;
- coverage (valid-target rows / feature-valid decisions) < 0.5.

**Per-session flags:**

- *better*: the ΔMAE upper bound is < 0;
- *worse*: the ΔMAE lower bound is > 0;
- *excludes material gain*: the rel ΔMAE lower bound is > −0.05.

**Materiality.** A relative MAE reduction of at least 5% (rel ΔMAE ≤ −0.05) is the preregistered
threshold for "large enough to justify another experiment".

- **Why relative.** The microprice adjustment is bounded by the half-spread. For BNB that is about
  0.07 bps at one tick, so any absolute bps threshold would be unattainable by construction.
- **Why 5%.** Quotes move in whole ticks and the execution model is non-identifiable, so a smaller
  reduction is judged unlikely to survive translation into a quote policy.
- **Status.** This is a preregistered heuristic, not a derived break-even.

**Per-symbol label:**

| Condition | Label |
|---|---|
| Any session gate fails | `INSUFFICIENT_EVIDENCE` |
| Both sessions *better* | `PREDICTIVE_ADVANTAGE_SUPPORTED`, flagged `MATERIAL` if both point rel ΔMAE ≤ −0.05, else `DETECTABLE_NOT_MATERIAL` |
| One *better*, the other *worse* | `MIXED_OR_REGIME_DEPENDENT` |
| One *better*, the other *worse* or *excludes material gain* | `NO_DEMONSTRATED_ADVANTAGE` (`NOT_REPLICATED`) |
| One *better*, the other imprecise | `INSUFFICIENT_EVIDENCE` |
| Neither *better*, all *worse* or *excludes material gain* | `NO_DEMONSTRATED_ADVANTAGE` (`SYSTEMATIC_DEGRADATION` if both *worse*) |
| Otherwise | `INSUFFICIENT_EVIDENCE` |

**Overall label:**

- `METHODOLOGICAL_BLOCKER` if any blocker occurs. Blockers are an input hash mismatch, a failed
  causality audit (feature after D, target outside the as-of rule, an exact-identity residual ≠ 0,
  microprice outside [bid, ask], or a future-mutation mismatch), or non-reproducible outputs.
- Otherwise, the common symbol label if all three symbols agree.
- Otherwise, `MIXED_OR_REGIME_DEPENDENT`.

The secondary horizons, subsets, bins and sensitivities never change these labels. They inform the
answers to the final questions only as explicitly secondary or exploratory evidence. An interval
containing zero is never read as equivalence.

## 9. Reproducibility and separation

- **Runtime.** `stark_runtime/py3.14.7-sqlite3.54.0/python.exe -X utf8 -B -s`, standard library only.
  The full run is executed twice, and the results JSON and every row file must be byte-identical.
- **Artefact locations.** The row-level outputs are written outside the repository
  (`stark_evidence/econ_research_04/`), with their hashes in the output manifest. The scripts, tests
  and compact results stay in this package. `run_tests.py` does not discover this package.
- **Regression suite.** The existing suite is rerun after the work. The historical state is 3437 tests,
  2 FAIL and 6 ERROR. Failures are compared by name, and the suite is not declared green unless it is.
  A preservation snapshot hashes every tracked file and every pre-existing untracked file before and
  after the work.
