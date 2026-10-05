# MEXC long-horizon deep book integrity + forced reconnect v1 — results

**MEXC LONG-HORIZON DEEP BOOK INTEGRITY + FORCED RECONNECT v1: RECONNECT LIFECYCLE DEFECT SUPPORTED**

EXPLICIT INVALIDATION / DEEP RESEED MITIGATION SUPPORTED IN RESEARCH

Research only. No installed library, production market-data/reconnect/recorder/replay/Quote Engine/OMS/accounting behavior was changed.

NATURAL UTC: 2026-10-05T16:13:31.498345+00:00 → 2026-10-05T16:28:47.457995+00:00.

MITIGATION UTC: 2026-10-05T16:40:47.182952+00:00 → 2026-10-05T16:56:00.082770+00:00.

![Lifecycle checkpoints](../research/outputs/mexc_reconnect_v1_timeline.png)

## Required answers

1. **Current repository baseline:** `073a6e488ed58d6f243e3444266ed1fe71354398`; baseline suite 1226/1226. Two modified files and three untracked timing reports were preserved.

2. **Source reconnect behavior:** Client removal does not remove symbol book; non-null nonce skips snapshotDelay/load_order_book. ACK aggregated-topic index 2 can initialize 100ms instead of symbol. Live toVersion helper does not enforce adjacency or repair gaps.

3. **Runtime confirms source expectation:** 6/6 outages returned without reseed. Exact client/book/nonce/key evidence is retained.

4. **WebSocket Client lifecycle:** Transport generations per NATURAL trial: [3, 3, 3]. Actual new Client identities follow genuine transport aborts.

5. **Maintained-book lifecycle:** Book lineages per NATURAL trial: [1, 1, 1]; surviving-book identity is checked independently of transport generation.

6. **Raw ACK/key findings:** Runtime decoded payload example: `{"id": 0, "code": 0, "msg": "spot@public.aggre.depth.v3.api.pb@100ms@BTCUSDT"}`. Original msg text, chosen key, before/after object/nonce maps are saved.

7. **Unexpected orderbook keys:** ['100ms']. The auxiliary ACK entry must not be confused with a new BTC/USDT book lineage.

8. **Live continuity behavior:** Version jumps are applied to the surviving book by the unchanged research toVersion helper. There is no strict adjacency gate. The diagnostic records GAP without repair or generation relabeling.

9. **Fault mechanism:** aiohttp ClientWebSocketResponse._writer.transport.abort(); no Client.close() for fault injection

10. **Actual watcher exceptions:** {'NetworkError': 6}

11. **NATURAL trial count:** 3 attempted, 3 successful, 0 failed; 3 interpretable. None replaced.

12. **Actual core duration:** 900.0026 [900.0026, 900.0037] s (median [min,max])

13. **Outage count:** 6; planned 300/600 s, consumer holds 2/15 s, actual timestamps retained.

14. **Reconnect successes:** 6

15. **Observed REST reseeds:** 0 after outages; initial seeds are counted separately.

16. **NO_RESEED_OBSERVED:** 6

17. **Book-lineage changes:** [0, 0, 0] per trial after initial creation.

18. **Transport-generation changes:** [2, 2, 2] per trial after initial connection.

19. **Within-lineage native gaps:** 6

20. **Maximum missing version gap:** 20167

21. **Overlap/backwards/unknown:** {'OVERLAP': 0, 'BACKWARDS': 0, 'UNKNOWN': 0}

22. **Structural/crossed states:** [{'trial': 1, 'invalid': 5712, 'crossed': 5712, 'rollback': 0, 'duplicate': 0}, {'trial': 2, 'invalid': 5710, 'crossed': 5710, 'rollback': 0, 'duplicate': 0}, {'trial': 3, 'invalid': 5732, 'crossed': 5732, 'rollback': 0, 'duplicate': 0}]. Exact crossed intervals retain lineage/transport/outage relation.

23. **PRE first-outage fidelity:** [True, True, True]. PRE_OUTAGE_2 may already contain outage-1 contamination and is not a clean causal baseline.

24. **POST short-outage fidelity:** {'WS_ONLY': 271, 'REST_ONLY': 47, 'QUANTITY_MISMATCH': 6, 'MATERIAL_QUANTITY_MISMATCH': 6}

25. **POST long-outage fidelity:** {'WS_ONLY': 537, 'REST_ONLY': 147, 'QUANTITY_MISMATCH': 5, 'MATERIAL_QUANTITY_MISMATCH': 2}

26. **Unexplained WS_ONLY:** 1602 checkpoint-level observations, not unique prices or independent trials.

27. **Unexplained REST_ONLY:** 217 checkpoint-level observations.

28. **Unexplained material quantity mismatches:** 8; any-magnitude quantity differences: 15. >5% relative quantity is material; exact 5% agrees.

29. **Unexplained near-touch errors:** {'WS_ONLY': 1155, 'REST_ONLY': 173, 'QUANTITY_MISMATCH': 8, 'MATERIAL_QUANTITY_MISMATCH': 8}

30. **Straddle-explained differences:** {'WS_ONLY': 178, 'REST_ONLY': 196, 'QUANTITY_MISMATCH': 13, 'MATERIAL_QUANTITY_MISMATCH': 9}; material is a subset of quantity differences, never double-count it.

31. **Unaligned checkpoints:** 2; these never count against external fidelity.

32. **Stale pre-disconnect survival:** 451 bounded provenanced candidate examples. Presence before, unchanged quantity and post-reconnect touches are explicit; no exact unseen cancellation time is claimed.

33. **Blackout appearance candidates:** 10 bounded REST_ONLY examples absent before outage and not introduced by observed post-reconnect pushes. Exact creation time is unobserved.

34. **Reseed toVersion semantics:** [True, True, True]. Initial successful seeds retain selected cached range/tail and resulting nonce; NATURAL does not invent post-reseed checkpoints.

35. **NATURAL policy passed:** False; 3/3 trials show post-outage external error. Primary verdict: **RECONNECT LIFECYCLE DEFECT SUPPORTED**.

36. **Conditional Arm B executed:** True; predeclared trigger is True. It starts only after the completed NATURAL campaign; no NATURAL repair.

37. **Arm B result:** EXPLICIT INVALIDATION / DEEP RESEED MITIGATION SUPPORTED IN RESEARCH. 2/2 completed/interpretable 900-second trials; 4 genuine failures recovered, 4 authoritative post-fault reseeds, 0 gaps. Zero crossed/invalid states and zero unexplained presence, material quantity or near-touch errors. 25/26 REST checkpoints aligned; one early POST_RESEED reference was older than the actual anchor and was excluded. All reseeds use correct toVersion semantics.. Fresh Exchange invalidation is a RESEARCH MITIGATION CANDIDATE, not production behavior.

38. **Full-suite result:** Baseline 1226/1226; Stage 1 1263/1263 with 37 dedicated tests; Stage 3 diagnostic revision 1266/1266 with 40 focused tests. Final full suite after both completed campaigns: 1266/1266 in 18.985 s. No existing test was weakened or skipped.

39. **Commits:** Stage 0 `9c1c328`; Stage 1 `47c165c`; Stage 2 `4d8ee71`; Stage 3 `796f5ca`. Conditional Stage 4 is the focused mitigation result commit containing the completed report; final response records its hash. No manual push.

40. **Limitations:** Pinned CCXT/aiohttp/Python/OS, one symbol, three 15-minute NATURAL trials; concurrent regimes correlated, no hour/day universal correctness or statistical significance. REST limited by returned frontier and frozen M0 ±0.5% band; near-touch must be fully comparable. Full ladders are not recorded continuously. Native decoded payloads are hashed; rolling anchors/journal are transient, so every intermediate quantity state cannot be replayed from the compact artifact. Stale provenance examples are bounded and are not total unique stale-price counts; fidelity counts are uncapped. Consumer hold is a deliberate reconnect delay after actual TCP/TLS abort, not a system-wide WAN outage.

41. **Exact recommended NEXT task:** RECONNECT INVALIDATION / RESEED POLICY v1, with explicit stale-book invalidation, fresh patched deep bootstrap, lineage reset and integrity gate before downstream consumers resume.

## Phase-separated diagnostics

Counts are descriptive correlated checkpoint-level observations; the independent bootstrap trial is the unit of analysis. LONG_RUN_NORMAL includes intervals after faults; only pre-first-fault observations diagnose long-run failure before reconnect. Straddle-touched prices are removed from denominators; UNALIGNED differences do not count as errors. A locally aligned actual-state anchor after a gap does not clear that lineage gap.

| Arm / phase | Aligned / total | WS_ONLY | REST_ONLY | Material quantity | UNALIGNED |
|---|---:|---:|---:|---:|---:|
| NATURAL / PRE_OUTAGE_1 | 3 / 3 | 0 | 0 | 0 | 0 |
| NATURAL / POST_OUTAGE_1 | 5 / 6 | 271 | 47 | 6 | 1 |
| NATURAL / PRE_OUTAGE_2 | 3 / 3 | 124 | 0 | 0 | 0 |
| NATURAL / POST_OUTAGE_2 | 5 / 6 | 537 | 147 | 2 | 1 |
| NATURAL / LONG_RUN_NORMAL | 21 / 21 | 670 | 23 | 0 | 0 |
| MITIGATION / PRE_OUTAGE_1 | 2 / 2 | 0 | 0 | 0 | 0 |
| MITIGATION / POST_OUTAGE_1 | 3 / 4 | 0 | 0 | 0 | 1 |
| MITIGATION / PRE_OUTAGE_2 | 2 / 2 | 0 | 0 | 0 | 0 |
| MITIGATION / POST_OUTAGE_2 | 4 / 4 | 0 | 0 | 0 | 0 |
| MITIGATION / LONG_RUN_NORMAL | 14 / 14 | 0 | 0 | 0 | 0 |

## Trial lifecycle summary

| Arm / trial | Core s | Transports | Lineages | Gaps | Max gap | Reseeds | No reseed | Interpretable |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| NATURAL / 1 | 900.0026 | 3 | 1 | 2 | 19838 | 0 | 2 | True |
| NATURAL / 2 | 900.0026 | 3 | 1 | 2 | 20167 | 0 | 2 | True |
| NATURAL / 3 | 900.0037 | 3 | 1 | 2 | 20005 | 0 | 2 | True |
| MITIGATION / 1 | 900.0086 | 3 | 3 | 0 | 0 | 2 | 0 | True |
| MITIGATION / 2 | 900.0060 | 3 | 3 | 0 | 0 | 2 | 0 | True |

## Bounded stale-state evidence

Example tuple: arm/trial/checkpoint, side/price, kind, pre quantity, model quantity, REST quantity, pre-present/same-quantity/post-touched. Each remains a candidate with its exact provenance, not an assumed unseen event time.

| Trial / checkpoint | Side / price | Kind | Pre / model / REST quantity | Pre-present / same / touched |
|---|---|---|---|---|
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85186.95 | QUANTITY_MISMATCH | 2.707952 / 2.707952 / 0.00126115 | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85186.61 | WS_ONLY | 0.0052 / 0.0052 / None | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85186.57 | WS_ONLY | 0.01716 / 0.01716 / None | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85186.44 | REST_ONLY | None / None / 0.00125503 | False / False / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85186.05 | QUANTITY_MISMATCH | 0.00106167 / 0.00106167 / 0.00114968 | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85185.94 | WS_ONLY | 0.04789506 / 0.04789506 / None | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85185.92 | REST_ONLY | None / None / 0.00106278 | False / False / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85185.21 | WS_ONLY | 0.04789506 / 0.04789506 / None | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85184.96 | WS_ONLY | 9.6e-05 / 9.6e-05 / None | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85184.95 | WS_ONLY | 9.6e-05 / 9.6e-05 / None | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85184.83 | WS_ONLY | 0.11973763 / 0.11973763 / None | True / True / False |
| 1 / FIRST_POST_RECONNECT_PUSH_1 | bids / 85184.62 | WS_ONLY | 0.013992 / 0.013992 / None | True / True / False |

## Observed recovery latency

Fault-to-first-post-state includes the deliberate 2/15-second consumer hold. A returned NATURAL state can still be stale; a returned Arm B state follows its recorded authoritative seed. These times do not measure a production recovery service-level objective.

| Arm / trial / outage | Actual hold s | Fault → first post-state s |
|---|---:|---:|
| NATURAL / 1 / 1 | 2.006 | 3.464 |
| NATURAL / 1 / 2 | 15.010 | 16.032 |
| NATURAL / 2 / 1 | 2.014 | 3.231 |
| NATURAL / 2 / 2 | 15.002 | 16.236 |
| NATURAL / 3 / 1 | 2.004 | 2.974 |
| NATURAL / 3 / 2 | 15.011 | 15.989 |
| MITIGATION / 1 / 1 | 2.003 | 13.197 |
| MITIGATION / 1 / 2 | 15.010 | 27.706 |
| MITIGATION / 2 / 1 | 2.014 | 12.997 |
| MITIGATION / 2 / 2 | 15.014 | 27.118 |

## Measurement revision after NATURAL completion

The original NATURAL configuration and evidence remain immutable. Before conditional Arm B, a separately pinned diagnostic revision handles the valid exhausted-cache index without IndexError, counts provenance for all unexplained differences while persisting bounded examples, records bracket anchor/next-push evidence, and persists touch-ledger totals instead of the full in-memory ledger. The book helper, fault mechanism, trial duration, schedules, comparison thresholds and verdict logic did not change. Three deterministic regression tests cover the revised audit paths. NATURAL stale-pattern totals remain bounded-example counts; Arm B adds uncapped classified-pattern counts. Neither count is a total of unique stale prices.

## Provenance and checks

Offline audit independently reclassified native ranges within each actual book lineage; checked fresh runtime identities, unchanged natural book across transport generations, holds, seed hashes and toVersion nonce, PRE/UNALIGNED hash labeling, actual ACK text/key association, and report summary/config hashes. Uncapped per-side counts and explicit denominators remain in each REST checkpoint. No claim is made from bounded examples about the total number of unique stale prices.

NATURAL config SHA-256 `290ebef1b7ba5537f80c53a8ff3c6b0c8eeabb5e8ee510e287787094a0399df2`; implementation commit `47c165c2a229876d2d46566bd633c779c0cf1f2f`. Relevant source hashes and original environment pins are in the frozen config and derived summary.

NATURAL canonical JSON SHA-256 `6c8f1eb9483f251bddbc9cf05d6d30e096632bd5d90205619e439d47eacf8d87`.

MITIGATION config SHA-256 `2d85685a8d4ac92af6cbaca5ce5830ae51b940586a0f7b10f7ed29b6a99a7792`; implementation commit `796f5ca41e170210d4bb50c16008ee120cdbd3c4`. Relevant source hashes and original environment pins are in the frozen config and derived summary.

MITIGATION canonical JSON SHA-256 `466b48066c833a123508ef757f89216379d1339a52ca0d3e8fa0f3e54d04e153`.
