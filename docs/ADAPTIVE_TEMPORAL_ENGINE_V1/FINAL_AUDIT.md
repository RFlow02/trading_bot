# Final bug and edge-case audit

Scope: new temporal core/config, normalized-record adapter, V2 opt-in boundary, resource I/O, causal joins and frozen legacy regressions. No production readiness or economic edge claim. Reference release for the audit: M3 `a61bd02`; fixes: `0320541`. Source locations below refer to named functions; the attached line map pins final one-based line locations.

| ID | Severity | Status | Evidence / impact / correction |
|---|---|---|---|
| T01 | MEDIUM | FIXED | `CadenceEstimator.observe` accepted decreasing known-at while receipts increased. Reusable direct estimator calls could lose availability causality; engine-level ordering already rejected it. `test_cadence_availability_rollback_rejected` fails RED then passes GREEN. Added explicit availability monotonicity and typed estimator input checks. |
| T02 | LOW | FIXED | `CadenceEstimator.observe` reset intervals after long silence but retained older latency telemetry. Reported history could mix obsolete delay samples with the new regime. `test_silence_resets_latency_history_as_well_as_intervals` RED/GREEN. Silence/regime resets now bound/reset corresponding delay histories. The old formula did not consume those delays; no economic outcome correction claimed. |
| T03 | LOW | FIXED | `ObservationEvent.__post_init__`: huge positive Python integers raised OverflowError in `isfinite`, escaping the typed malformed-input rejection. `test_huge_integer_price_is_typed_rejection` RED/GREEN. Explicit ValueError for nonrepresentable prices; subnormal-result test also prevents NaN/Inf statistics. |
| T04 | MEDIUM | FIXED | `evaluate_temporal_campaign` initially lacked complete checks for duplicated samples, mixed clock/stream/config, missing horizon population and nonfinite VALID outcomes. Added fail-closed scientific boundary checks. `test_campaign_rejects_duplicate_samples_clock_mix_config_spoof_and_missing_horizon` exercises five corruptions. Results cannot inflate sample count by duplicating a row. |
| T05 | MEDIUM | FIXED | A genuinely empty instrument/window has no observed clock domain. Strict campaign clock checking initially treated that as a mixed clock and aborted a saved-capture comparison. Reproduced in `EMPIRICAL_CONTRACT_RED.log`; empty windows now retain an insufficiency reason and cannot qualify. `test_empty_instrument_window_is_insufficient_evidence_not_clock_mismatch` GREEN; final complete saved comparison succeeds. |
| T06 | LOW | FIXED | CLI originally checked JSONL line/config byte counts after an unbounded read. A malformed huge line/file could allocate before rejection. Bounded `read`/`readline` now precede parsing; dedicated oversized config/line tests. Invalid temporal config is also rejected before any public metadata call. |
| T07 | MEDIUM | PREVENTED / TESTED | Quote received before reference but processed afterwards must not enter entry/cadence. Availability index and pending observation queue use reference receipt cutoff; older available entry can still be selected. Deterministic tests plus two killed causal mutants. |
| T08 | HIGH | PREVENTED / TESTED | Reusing old qualification for a changed temporal estimand could admit an unqualified metric. Explicit separate profile/hash/shadow plus selector veto prevents promotion, even where the same synthetic native market qualifies under legacy. New config cannot alter Risk/U1/OMS or inherit receipt authority. |

`FINAL_AUDIT_RED.log` includes one additional failed exploratory test whose fixture placed a source timestamp in the future without declaring clock tolerance. That rejection was correct; the fixture was corrected to coherent receive-wall time. This is not counted as a production bug. No existing test was changed or weakened.

## Independent probes

The linear oracle generates 250 irregular streams with three arbitrary horizons and compares indexed lookup against independent forward-prefix entry selection and linear future lookup. It covers exact censoring, lag and entry limits. Forty random future suffixes leave the adaptive policy ID/limit unchanged. Additional tests cover processing beyond window end, duplicate references, source rollback/divergence, source vs receive-age contracts, health epochs, reconnect, silence, burst/warm-up/regime changes, stale quotes, numeric extremes and all structural budgets.

Six semantic mutations run only in memory against unchanged tests: lag boundary `>` to `>=`, horizon sign, disabled gap epoch increment, entry availability cutoff widened to processing time, cadence history cutoff widened to processing time, reversed markout sign. All six are killed. This is a targeted mutation battery, not an exhaustive mutation score for the repository.

Full-suite results, identity comparison, exact saved-capture differential, source hash and benchmark are reported in the companion evidence files. Remaining statistical/operational limitations are explicit in `REMAINING_LIMITATIONS.md`; they are not silently converted into PASS.


## Additional resource/format findings from M5

T09 — HIGH for large research acquisitions, FIXED in the preferred streaming path: batch identity/quote/reference/result/policy retention plus final full JSON copies caused O(N) RAM. Allocation trace reproduces184MB peak at20k adaptive inputs. Correction is incremental JSONL plus bounded-state processing/disk index, not ID eviction or loss of outcomes. New fresh-process measurements show approximately30–32MB process RAM and stable average CPU/event through80k inputs. Batch compatibility remains explicitly O(N), and full native V2 collection is not claimed flat. See `MEMORY_ROOT_CAUSE_AND_FIX.md`, batch/stream benchmark JSON and all-field saved-capture differential.

T10 — LOW, FIXED: initial `verify_stream` accepted an unknown footer schema if counts/digest matched. Dedicated RED/GREEN test, then explicit completion-schema validation, strict resource/implementation manifest checks and optional current-source requirement. An incomplete or foreign-schema file cannot masquerade as a completed V1 result. No operational admission used these files.

| Finding | Final one-based file/line | Consumer |
|---|---|---|
| T01 | `common/temporal_cadence.py:27` | `observe` |
| T02 | `common/temporal_cadence.py:27` | `observe` |
| T03 | `common/temporal_engine.py:31` | `__post_init__` |
| T04 | `research/research_files/temporal_adapter.py:67` | `evaluate_temporal_campaign` |
| T05 | `research/research_files/temporal_adapter.py:67` | `evaluate_temporal_campaign` |
| T06 | `research/run_temporal.py:9` | `read_config` |
| T07 | `common/temporal_engine.py:113` | `run` |
| T08 | `pair_selection/selector_files/hyperliquid_v2_selection.py:66` | `select_verified` |
| T09 | `common/temporal_engine.py:113` | `run` |
| T10 | `research/research_files/temporal_stream_io.py:63` | `verify_stream` |

No CRITICAL finding was confirmed in this scope. This is an evidence-limited audit, not a proof that all bugs or adverse economic behaviours are absent. Old production tests were preserved; newly discovered defects have targeted reproductions and final FULL coverage.
