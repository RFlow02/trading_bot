# POST-PATCH MEXC BOOK COVERAGE A/B VALIDATION v1 — results

**POST-PATCH BOOK COVERAGE A/B v1: INITIAL COVERAGE HYPOTHESIS SUPPORTED**

Research only: MEXC spot BTC/USDT, CCXT 4.5.78, Python 3.14.7, Windows-11-10.0.26200-SP0.
Campaign UTC: 2026-10-05T11:38:56.043117+00:00 → 2026-10-05T11:41:27.849270+00:00.
No mitigation or production behavior change is made by this experiment.

## 1–4. Verified bootstrap design facts

Stage 0 public probe: default REST **100 bids / 100 asks**, explicit limit 2000
**2000 bids / 2000 asks**. Installed `watch_order_book(symbol, limit=N)` does
**not** forward/retain spot bootstrap depth in this CCXT version. Normal
bootstrap therefore uses the REST default. The instance-only research override
calls inherited `load_order_book(client, messageHash, symbol, 2000, params)`;
both local arms then receive the validated toVersion application helper.
Every trial takes one common full REST seed; SHALLOW is its exact top 100,
DEEP is its complete returned ladder. This is one market instant per trial,
not a comparison between sequential market windows. Initial seed matches are
construction checks, excluded from external fidelity evidence.

Observed campaign seed counts, median [minimum, maximum]: bids
2000.0000 [2000.0000, 2000.0000]; asks
2000.0000 [2000.0000, 2000.0000].
Absolute INNER/OUTER boundaries are saved per trial, frozen at initial M0 ±0.5%.
External comparisons are restricted to the frozen band and each returned REST
frontier; the full 10 bps near-touch region must be comparable for interpretation.

## 5–8. Smoke, attempts, stopping and continuity

Excluded smoke: **2/2** fresh instances, 8 s, same instrumentation.
Selected main concurrency **4**, fixed throughout; start stagger
0.25 s, cooldown 2 s between cohorts. References are per trial.
Smoke health: 0 failed,
0 429/throttler,
0 WS failures,
0 native anomalies,
0 local input drops, no input/writer queue.
Heartbeat p95/max 13.5054/69.9278 ms;
callback p95/max 4.4182/5.3583 ms;
CPU 6.6780% of one core.

Evidence attempted / successful / failed: **10 / 10 / 0**.
Clean contiguous input: 10; clean interpretable:
10. Failed attempts are retained; none replaced.
Round 2 required: **False**. Stop decision:
`{"action": "STOP_AT_10", "checks": {"all_round_one_attempts_complete": true, "consistent_quantity_closure": true, "enough_clean_interpretable": true, "enough_outer_opportunities": true, "high_deep_fidelity": true, "no_deep_cross_or_structure": true, "no_gaps_in_clean_subset": true, "zero_inner_divergence": true}, "clean_interpretable_trials": 10, "closure_passing_trials": 10, "outer_opportunity_trials": 10, "stop_after_round_one": true}`.
Native decoded push counts: `{"CONTIGUOUS": 4304, "FIRST_OBSERVATION": 10}`.
Classification uses raw previous toVersion, independent of local book state.
GAP / OVERLAP / BACKWARDS / UNKNOWN: **0 / 0 / 0 / 0**.
Campaign status: COMPLETE. Cohorts: `{"ROUND_1_COHORT_1": 4, "ROUND_1_COHORT_2": 4, "ROUND_1_COHORT_3": 2}`.
Observed core duration median [min,max]: 35.0081 [35.0007, 35.0143] s.

## 9–13. Same-input INNER and OUTER recovery

INNER divergences on clean input: **0**.
Across 3558 continuous scalar observations (seed/post-splice/every applied
live push/checkpoint/end), bid/ask level-set and quantity differences, notional
ratios, BBO and structural state are retained. Actual CCXT maintained DEEP is
checked against paired DEEP at publication/checkpoints/end.
Both bid and ask INNER notional ratios stayed exactly **1.0**; level-set and
quantity differences stayed **0**. All **50/50** actual maintained-DEEP checks matched.

Initial OUTER missing DEEP levels, clean-trial median [min,max]:
bids 162.0000 [132.0000, 167.0000];
asks 154.5000 [152.0000, 194.0000].
Material initial deficit in 10/10 clean trials;
positive-touch recovery in 10/10.
Zero-quantity deletions are tracked separately and never counted as revealed liquidity.

![Continuous paired OUTER coverage](../research/outputs/mexc_book_coverage_v1_curves.png)

Coverage at primary points below is the median [minimum, maximum] across clean
independent trials. Ratios use current DEEP levels/notional in frozen OUTER,
so they can change through new levels and deletions as well as touched prices.
Geometrically empty OUTER / zero denominator returns NA, never fabricated 0/1.

| Seconds | Bid level coverage | Ask level coverage | Bid notional ratio | Ask notional ratio |
|---:|---:|---:|---:|---:|
| 0 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| 5 | 1.19% [0.00%, 2.44%] | 0.58% [0.00%, 1.92%] | 0.49% [0.00%, 98.87%] | 0.29% [0.00%, 99.49%] |
| 15 | 0.75% [0.00%, 4.24%] | 1.25% [0.00%, 1.92%] | 0.43% [0.00%, 98.78%] | 0.44% [0.00%, 99.49%] |
| 30 | 2.25% [0.60%, 6.67%] | 2.58% [0.65%, 3.21%] | 9.04% [0.64%, 98.83%] | 50.04% [0.54%, 99.49%] |

Level recovery remains small in this short window. Quantity-weighted notional
ratios fluctuate much more: a large touched level can dominate notional without
restoring most missing prices. A near-100% notional ratio does not mean complete
level coverage. The figure zooms to 0–10% for legibility; DEEP is the 100% reference.
Full push-level notional curves remain in the compact scalar observations.

| Threshold | Bid reached / applicable | Bid time, median [min,max] | Ask reached / applicable | Ask time, median [min,max] |
|---:|---:|---:|---:|---:|
| 50% | 0/10 | >35 s; right-censored | 0/10 | >35 s; right-censored |
| 90% | 0/10 | >35 s; right-censored | 0/10 | >35 s; right-censored |
| 95% | 0/10 | >35 s; right-censored | 0/10 | >35 s; right-censored |
| 99% | 0/10 | >35 s; right-censored | 0/10 | >35 s; right-censored |

Every applicable unreached threshold is right-censored at the observed 35 s core
end. No long-horizon recovery is inferred from these observations.

## 14–21. OUTER closure and external DEEP fidelity

Counts below describe clean independent trials' secondary 5/15/30 s snapshots.
They are correlated within a trial and are never treated as independent trials.
Every exact price touched by a straddling NEXT push is excluded from fidelity
denominators. Exact-boundary NEXT touches do not excuse PRE differences.
Quantity materiality is >5% relative to positive REST quantity; exact 5% agrees.
Presence denominator: comparable price union minus all straddle-touched prices.
Quantity denominator: common positive-REST-quantity prices, same exclusion.

| Metric | Bids | Asks |
|---|---:|---:|
| SHALLOW REST_ONLY UNEXPLAINED, full comparable band | 4637 | 4846 |
| SHALLOW REST_ONLY UNEXPLAINED, OUTER closure denominator | 4637 | 4846 |
| OUTER correctly present in DEEP | 4637 | 4846 |
| OUTER correctly present + quantity within 5% | 4637 | 4846 |
| DEEP WS_ONLY UNEXPLAINED | 0 | 0 |
| DEEP REST_ONLY UNEXPLAINED | 0 | 0 |
| DEEP quantity mismatches UNEXPLAINED, any magnitude | 0 | 0 |
| DEEP material quantity mismatches UNEXPLAINED | 0 | 0 |
| DEEP presence denominator observations | 7718 | 7716 |
| DEEP positive common quantity denominator observations | 7718 | 7716 |
| DEEP near-touch WS_ONLY UNEXPLAINED | 0 | 0 |
| DEEP near-touch REST_ONLY UNEXPLAINED | 0 | 0 |
| DEEP near-touch material quantity UNEXPLAINED | 0 | 0 |
| DEEP near-touch failure checkpoints | 0 | 0 |

Trial-level rates below: median [minimum, maximum]; each side independently passes.

| Metric | Bids | Asks |
|---|---:|---:|
| OUTER presence closure | 100.00% [100.00%, 100.00%] | 100.00% [100.00%, 100.00%] |
| OUTER quantity-aware closure | 100.00% [100.00%, 100.00%] | 100.00% [100.00%, 100.00%] |
| DEEP presence error rate | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| DEEP material quantity error rate | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |

Straddle-explained counts, separated by arm/side (material quantities are a subset of quantity mismatches):

| Arm / side | WS_ONLY | REST_ONLY | Quantity | Material quantity |
|---|---:|---:|---:|---:|
| shallow / bids | 28 | 27 | 0 | 0 |
| shallow / asks | 36 | 40 | 4 | 4 |
| deep / bids | 28 | 27 | 0 | 0 |
| deep / asks | 36 | 40 | 4 | 4 |

Secondary bracket types across all attempts: `{"EXACT_BOUNDARY": 8, "STRADDLE": 22}`.
Independent checkpoints / aligned / UNALIGNED: **30 /
30 / 0**.
UNALIGNED difference counts remain separate in the machine-readable report;
they never count against external fidelity. Per-arm/side counts for all attempts
and clean subsets are both saved. Examples are capped at 12 per comparison;
aggregate counts are uncapped. t0 construction comparisons are excluded here.

## 22–26. Crossings, native gaps and causal interpretation

SHALLOW crossed trials: 0; DEEP crossed trials:
0. Exact observed intervals are saved per arm.
Native gap trials: 0; gaps are retained,
never repaired and excluded from CLEAN. Critical correctness trial IDs:
[]; repeated DEEP fidelity-error IDs:
[].

Coverage hypothesis frozen criteria: **True**.
The common seed and identical push input isolate initial coverage; inner equality,
OUTER deficits, DEEP closure and positive-touch recovery must jointly support it.
Persistent SHALLOW deficit at 35 s does not contradict initial coverage and does
not establish eventual full recovery. Residual correctness support is evaluated
separately from presence closure; zero/nonzero counts above and trial IDs expose
any competing evidence. Temporal hypothesis criteria:
**False**. Straddle explanations show some
temporal comparison artifacts but do not alone prove previous residuals were
primarily temporal; prior observations are not retroactively bracketed.

## 27–30. Limits, tests, commits and next task

Limits: one symbol, pinned environment/source, one short market window,
10 independent trials (concurrent market regimes are correlated),
35 s per trial, descriptive diagnostics only. REST full-band comparison is limited
by actual returned frontiers. Prices absent from both DEEP and REST are unobserved.
No production integrity claim, statistical significance, economic validation or
long-horizon conclusion. Native continuity/scalar curves and bounded snapshots/
NEXT pushes are persisted; all full decoded live payloads are hashed but not
retained, so the report cannot replay every intervening quantity update offline.
Queue backlog is structurally zero because processing is inline; clean raw
continuity plus callback/loop timings are evidence against local loss, not an
independent end-to-end transport completeness proof.

Descriptive market context: initial spread **0.00116–0.13128 bps**; observed DEEP
mid range **0.05461–2.32614 bps** across trials. Each trial saves initial spread,
net move, mid range and RMS successive mid-move proxy, plus UTC/cohort/instance.
No extra trade subscription was added; trade count/rate are explicitly null.
These are metadata, not regime-specific causal claims.

Offline baseline **1165/1165**; Stage 1 **26 focused / 1191 total**;
Stage 2 **61 focused / 1226 total**, no weakened tests. Post-data audit passed:
config/source pins; fresh IDs/cohort cap; native continuity recomputation;
snapshot hashes; PRE/NEXT observable version and deadline; t0 exclusion;
INNER scalar consistency. No production, installed CCXT, recorder or replay edit.

Commits: Stage 0 `6fb82ad`, Stage 1 `a4406a8`, Stage 2 `b36d63c`, Stage 3 `276daea`;
Stage 4 is the focused results commit containing this report and derived outputs.
No manual push; existing repository hook handles synchronization.

Recommended NEXT task: **RESEARCH-ONLY POST-PATCH COVERAGE RECOVERY HORIZON v1**.
Review a separate protocol for paired BTC/USDT longer-horizon recovery, preserving
frozen bands, touch-vs-deletion accounting and bracketed external checks. Start
only after review; do not adopt deeper production seeds, toVersion patch, resync,
truncation or sizing changes from this task. If competing correctness evidence
exists in this campaign, investigate those exact trial/price/version cases first.

Frozen config SHA-256: `61cd3e3b46302d78df084cab06edb3465018c158a1246746332c4d9ac2215942`.
Implementation commit: `b36d63ce0c238d10b98d6c25b013efd89a1e4326`; all relevant source
hashes are in the config/summary. Installed MEXC source SHA-256:
`f49a33f43b7e1eeb18f9ae21af30460aa8870cb0a9715759e6fbd1349edb27a4`.
Campaign canonical JSON SHA-256:
`6a61c0f773f4adda0788794daf4c52d190e86c18c5af3c756100590e6a867c7e`.
The derived summary records raw/canonical input hashes, byte sizes, environment,
UTC window, each trial's metadata, audit and all decision/count summaries.

