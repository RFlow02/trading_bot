# Test status

Verified: 2026-10-01 · code HEAD `5ef7712`. Actual complete run: `python -B run_tests.py` → **732 passed**, 0 failures/errors; offline status **GREEN**.

## Runner inventory

| Subsystem | Directory | Tests |
| --- | --- | ---: |
| Market data | `market_data/market_tests/` | 120 |
| Pair selection | `pair_selection/selector_tests/` | 87 |
| Quote Engine | `quote_engine/quote_tests/` | 133 |
| Research | `research/research_tests/` | 16 |
| Quote replay | `replay/replay_tests/` | 32 |
| OMS | `oms/oms_tests/` | 166 |
| Paper Execution | `paper_execution/paper_tests/` | 178 |
| **Complete deterministic suite** | `run_tests.py` | **732** |

Counts derive from the loaded runner, not source-function counting: some modules use unittest wrappers. Live scripts are excluded; test_live_entry_mid_alignment.py has guarded main/no collected tests. Fake-stream supervision/import tests do not certify current live transport. No exchange streams were opened.

## Protected invariants / regressions

- Market data: independent flow/event buffers, pre-trade entry-mid, receive-time freshness, invalid/incomplete book recovery, volatility warmup/rollback, task lifecycle and failed-pair isolation.
- Metrics/selector: completed cycles/probe freezing, population sigma, duration weighting, tolerant horizon lookup, separate maker-side markouts, entry-edge removal, gate availability and deterministic cohort ranking.
- Quote Engine: valid ladders/ticks/merging/minimum notionals, no-quote/gate precedence, inventory capacity/ratio/skew separation; volatility → inventory → depth adaptation.
- OMS: normalization, deterministic diff/partial-fill coverage, duplicate-command suppression, cancel-first replacement/latest desired target, 5000ms rejection cooldown, transitions, early/duplicate/late fills, cancel races, store/clock/ID guards, fill-price propagation and audit chronology.
- Paper: exchange-time ordering/direct causality; conserved trade/book volume; crossing and partial fills; TOP/LEVEL recency and both-side insertion invariance; UNKNOWN diagnostics; required grids; exact completion/tiny lots/explicit float-boundary failure; all public mutators block invalid runs.
- Replay: config/frame/session round trips, immutable registries, dataset validation and quote capture; deterministic OMS event scenarios exist separately in oms/oms_tests/test_oms_replay.py.

## Integration evidence / gaps

Existing tests connect raw volatility → MarketState → quotes, combined adaptations, quotes → normalization, OMS prepare/report/store/audit, snapshot → replay capture, and **manually routed Paper responses → OMS quantities/status**. Fixed bugs include contaminated quote/depth samples, fill-before-ACK, duplicate identity misuse, volume reuse, late direct trades, false completion and insertion-dependent queues.

Freeze regression module: 15 green; isolated e808617 yielded 11 failures/4 passes. One failure is absent new arithmetic helpers; end-to-end cases independently expose defects. Do not label all 11 economic assertion failures.

Missing before next milestone: complete adapter loop; distinct local/exchange report time; constraint/retry/session consistency; remaining-quantity precision; unique-fill accounting/reservations/fees/P&L and invalid-run handling. No calibrated fill/P&L, live-order, recovery or risk campaign is tested.

## Commands from repository root

```console
python -B run_tests.py
python -B -m pytest -p no:cacheprovider oms/oms_tests -q
python -B -m pytest -p no:cacheprovider paper_execution/paper_tests -q
python -B -m pytest -p no:cacheprovider paper_execution/paper_tests/test_paper_freeze_regressions.py -q
python -B -m pytest -p no:cacheprovider paper_execution/paper_tests/test_paper_freeze_regressions.py paper_execution/paper_tests/test_paper_exchange_fixes.py -q -k "paper_and_oms or completion_after or on_grid_partials or supported_sequences or unrepresentable_cumulative or unrepresentable_remainder"
```

Last targeted quantity selection: 6 passed, included in totals. Subsystem/targeted counts are subsets. Live demos remain opt-in and were not run. Update this file and CURRENT_STATE together.
