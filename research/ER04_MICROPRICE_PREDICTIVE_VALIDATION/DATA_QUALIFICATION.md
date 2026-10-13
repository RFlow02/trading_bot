# ER04 — Phase 0: Data Availability and Integrity

**GATE 0: PASS for both eligible sessions and all three symbols.** Every raw record carries what is
needed to reconstruct the best bid, best ask, bid quantity and ask quantity at the observation time,
on the receive-monotonic clock. No source is missing, no invalid book record was found, and no
quantity is imputed.

- Machine-readable evidence: `outputs/PHASE0_DATA_QUALIFICATION.json` (script
  `scripts/phase0_data_qualification.py`) and the outcome-blind `outputs/DRY_RUN_AVAILABILITY.json`.
- **No forecast error was computed in this phase.**

## 1. Sources and hashes (verified today against the original capture manifests)

Paths are the actual local paths found today. Historical paths were not assumed.

| Session | Raw path | Raw SHA256 |
|---|---|---|
| ER02E | `stark_evidence/econ_research_02e/capture/capture.raw.jsonl` | `3904b10d3b2cd6692d33f45569b94e34f96d1f21f5670bcdf5ec3ca5bab30107` |
| ER03 | `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/economic_research_03_run_20261013_072000Z/capture/capture.raw.jsonl` | `3dc35b1c5519e7bebfd97647b9381832ce4f03bd8c358e7a94c874b742bfcbc7` |

| Session | Raw bytes | Raw = original manifest | Summary = manifest | Counts (book/ticker/trade) | Capture checks |
|---|---:|---|---|---|---|
| ER02E | 114,642,075 | True | True | 24854/54362/5279 | 17/17 PASS |
| ER03 | 149,797,880 | True | True | 34149/54221/11026 | 17/17 PASS |

The 17 capture checks are:

- `MEXC_VALIDATED_CAPTURE_V1` schema 2, matching session_id, a single session_id in the raw;
- `RAW_MARKET_RECORDER_V2` with public data only;
- COMPLETE / DURATION_REACHED and a receive window ≥ 1800 s;
- a healthy recorder with zero drop, reject, writer failure or blocked invalid records;
- an untruncated 100 bps band, FAIL_STOP policies, final ACTIVE, zero recovery;
- raw counts equal to the summary counts, valid JSON on every line, and a complete SESSION_END.

The prior gates recorded for these captures are ER02E Gate 2/Q0 VALID and ER03 GATE 1 PASS
(`research/er03/run_20261013_072000Z/ER03_DATA_QUALIFICATION.md`). Those ER-series gates are the
reason these two sessions, and only these, are eligible. The `adoption_v1` ZRO/DOT/INJ capture of
6 October has no original manifest in its subtree and was excluded from the qualified set by ER03.
It stays excluded, a decision made before any outcome.

## 2. Field semantics (read from source, not guessed)

- **What a `MARKET_BOOK` record is.** It is written by `ValidatedMarketRecorder.record_book`
  (`replay/replay_files/validated_market_recorder.py`, SHA256 `ed6cd31f…ccfa`, equal to the capture's
  provenance pin). Each record is a **full-state copy** of the validated book
  (`bounded_book_copy`):
  - every level from the touch out to 100 bps from it, on each side;
  - fail-stop if more than 5000 levels;
  - recorded only while the supervisor state is `ACTIVE` and the record nonce equals the supervisor
    nonce.

  It is not a delta, so the state at D is the latest record itself, with no replay of differences.
- **Best levels.** `bids[0]` and `asks[0]` are the touch. The recorder also stores `recorded_bid_touch`
  and `recorded_ask_touch` from the full book, and their equality with the first level is checked on
  every record. The quantities are the aggregated displayed quantities at the touch. They are not
  queue positions, and simulated queue-ahead values are never used.
- **Timing.**
  - `local_received_monotonic_ns` is `time.monotonic_ns()`, taken in `mexc_client.depth_loop`
    immediately after `watch_order_book` returns: when the consumer observed the state.
  - `exchange_timestamp_ms` is the ccxt book timestamp: exchange time of the last applied update.
  - `local_received_wall_clock_ms` is wall time.

  The two time domains are kept separate. All causal logic uses the receive-monotonic clock.
  Stream events (`observed_monotonic_ns`) share the same process monotonic clock.
- **Feed cadence.** The feed is `ccxt_mexc_toversion_deep_v1`, the aggregated depth stream at
  `frequency='100ms'` with a 2000-level subscription. A record arrives when any subscribed level
  changes. In fact, 56–73% of consecutive valid pairs change only deeper levels, not the touch.
  Silence means no observed update. Silence is **not** treated as proof that the book is unchanged.
- **Continuity.** Each symbol has exactly one validity interval: `DATA_VALID`/`ACTIVE` until
  `STREAM_STOP`. There is no `DATA_INVALID_GAP`, recovery, lineage change or fault event in either
  session.

## 3. Per-symbol integrity and feed timing

| Session | Symbol | Valid / records | Invalid | Rate /s | Gap p50 / p95 / p99 / max ms | Gaps >1 s (share) | Gaps >2 s | Best-price changes | Top-qty only | Deeper only | Mid changes /min |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| ER02E | BNB/USDT | 9910/9910 | 0 | 5.49 | 101.6 / 502.2 / 999.6 / 1117.2 | 91 (0.92%) | 0.00% | 2439 | 218 | 7252 | 80.0 |
| ER02E | ENA/USDT | 6549/6549 | 0 | 3.64 | 101.5 / 998.2 / 2499.7 / 6401.8 | 305 (4.66%) | 1.62% | 1958 | 229 | 4361 | 64.4 |
| ER02E | INJ/USDT | 8395/8395 | 0 | 4.66 | 101.6 / 700.3 / 1404.2 / 5402.1 | 198 (2.36%) | 0.41% | 2111 | 1600 | 4683 | 68.3 |
| ER03 | BNB/USDT | 13599/13599 | 0 | 7.56 | 100.5 / 301.1 / 600.1 / 1107.3 | 13 (0.10%) | 0.00% | 5089 | 259 | 8250 | 162.9 |
| ER03 | ENA/USDT | 10367/10367 | 0 | 5.76 | 100.7 / 501.0 / 1103.4 / 4699.1 | 141 (1.36%) | 0.17% | 4300 | 206 | 5860 | 140.8 |
| ER03 | INJ/USDT | 10183/10183 | 0 | 5.66 | 101.5 / 502.1 / 904.3 / 2802.5 | 89 (0.87%) | 0.02% | 3205 | 718 | 6259 | 104.3 |

| Session | Symbol | Receive-ns ties | Exchange-ts regressions (receive order) | Wall receive − exchange ms p50/p99 | DATA_VALID→first book ms | Last book→STREAM_STOP ms | Identity ≠ 0 | Micro outside [b,a] | Off-grid spread |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|
| ER02E | BNB/USDT | 0 | 0 | 278 / 307 | 0.11 | 52.4 | 0 | 0 | 0 |
| ER02E | ENA/USDT | 0 | 0 | 279 / 314 | 0.89 | 104.7 | 0 | 0 | 0 |
| ER02E | INJ/USDT | 0 | 0 | 279 / 308 | 0.06 | 239.1 | 0 | 0 | 0 |
| ER03 | BNB/USDT | 0 | 0 | 221 / 266 | 0.13 | 34.8 | 0 | 0 | 0 |
| ER03 | ENA/USDT | 0 | 0 | 221 / 292 | 0.90 | 77.7 | 0 | 0 | 0 |
| ER03 | INJ/USDT | 0 | 0 | 221 / 267 | 0.16 | 13.1 | 0 | 0 | 0 |

- **Validity.** There are no crossed or locked books, nonpositive depths, unsorted sides, touch
  mismatches, nonce regressions, lineage changes or receive regressions.
- **Wall receive − exchange difference.** This comes from two unaligned clocks. It is descriptive only
  and is **not** a latency measurement. Q0 widths were 377–744 ms.

## 4. Effective temporal resolution (verified before any prediction error)

- **Cadence.** The median inter-arrival is about 100 ms, matching the 100 ms aggregation, so no
  horizon can resolve information finer than about 100 ms. The touch changes on only 25–41% of
  updates (best-price changes / pairs), and the mid changes 64–163 times per minute. ER02E is
  markedly quieter than ER03 on every symbol.
- **1 s.** A fresh target almost always exists, because a record arrives within 1 s in 95–100% of
  gaps. The 1 s horizon is therefore informative.
- **5 s.** Resolved; the labels overlap heavily across the 200 ms grid.
- **100 ms.** The target is weakly informative. In the dry run, 25–58% of the 100 ms targets are the
  **same record** as the feature (`NO_NEW_UPDATE`), and only 12–29% show a changed touch. A
  `NO_NEW_UPDATE` row has a mid error of exactly 0 by construction, while the microprice error equals
  its half-spread × imbalance offset. The 100 ms horizon is therefore exploratory only, and its
  `NEW_OBSERVATION` subset is reported beside it.

Dry-run availability (counts only, frozen rules; no errors computed):

| Session | Symbol | Decisions | Feature OK | STALE_FEATURE | 1 s valid targets (coverage) | 1 s TARGET_STALE | 100 ms NO_NEW_UPDATE | 100 ms NEW_UNCHANGED_BEST | 100 ms NEW_BEST_CHANGED | 5 s valid |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ER02E | BNB/USDT | 8974 | 8950 | 24 | 8926 (99.7%) | 24 | 4173 | 3541 | 1213 | 8926 |
| ER02E | ENA/USDT | 8950 | 7500 | 1450 | 6627 (88.4%) | 873 | 4284 | 2151 | 936 | 6364 |
| ER02E | INJ/USDT | 8962 | 8379 | 583 | 7952 (94.9%) | 427 | 4351 | 2935 | 1008 | 7854 |
| ER03 | BNB/USDT | 8950 | 8946 | 4 | 8942 (100.0%) | 4 | 2212 | 4145 | 2585 | 8942 |
| ER03 | ENA/USDT | 8952 | 8588 | 364 | 8294 (96.6%) | 294 | 3681 | 2779 | 2059 | 8256 |
| ER03 | INJ/USDT | 8951 | 8806 | 145 | 8666 (98.4%) | 140 | 3786 | 3429 | 1559 | 8661 |

**Observation.** Excluding stale features and stale targets conditions the evaluation on book
activity. ER02E ENA loses 16% of decisions to `STALE_FEATURE`. The exclusion is the same for both
predictors, so the comparison stays paired. It is a selection on feed activity, not on forecast
performance, and the preregistered 2 s target-age sensitivity measures its effect at 1 s.
