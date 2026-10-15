# Measured performance

Baseline `3a3d37a6ea2c8443958ecf95d0a693506918d7c2`. Raw sources and parameters: `results/SUMMARY.json`; source hashes: `results/SOURCES.json`.

Performance status: **MIXED_PRELIMINARY_AND_OPERATOR_CONFIRMED**. Operator closed Discord using Task Manager and reports only YouTube Music in Zen browser. Earlier measurements remain preliminary; subsequent serial measurements retain this declared audio/browser background load and host checks.

Corrected workloads observe native reconciliation every cycle; original runs without retirement are negative controls. Every workload runs in a fresh process, serially, on the dedicated runtime. Host CPU samples and the operator confirmation time are retained. Runs before confirmation remain preliminary; the controlled 1800-cycle repeat and later native fixtures retain the declared music/browser load. Timings are finite empirical observations, not guarantees or a real-time session.

| workload | completed | loop p50/p95/p99/max ms | end RSS / process peak MiB | CPU s | replay ms | halt ms |
|---|---:|---|---|---:|---:|---:|
| verified_cancel_replace | 200 | 10.01/11.57/14.27/14.86 | 154.9 / 195.9 | 1.95 | 339.9 | 82.5 |
| verified_combined | 200 | 14.89/19.57/22.37/49.73 | 161.1 / 236.9 | 3.22 | 651.0 | 169.8 |
| verified_diagnostics_1800 | 1800 | 18.87/26.95/44.20/112.23 | 184.9 / 576.1 | 33.11 | 3318.2 | 551.5 |
| verified_diagnostics_1800_controlled | 1800 | 22.38/34.33/51.48/96.98 | 184.9 / 576.5 | 32.39 | 3361.5 | 665.3 |
| verified_diagnostics_2700 | 2700 | 23.05/36.26/82.96/116.07 | 204.3 / 767.7 | 62.84 | 5549.1 | 793.7 |
| verified_diagnostics_9000 | 9000 | 62.69/209.49/354.89/429.05 | 344.0 / 1837.4 | 634.88 | 22757.5 | 5617.0 |
| verified_fill_cancel_race | 200 | 16.54/20.66/23.82/53.89 | 160.6 / 263.3 | 3.62 | 858.7 | 157.2 |
| verified_full_fills | 200 | 20.99/27.66/51.16/58.46 | 169.6 / 277.0 | 5.03 | 1065.1 | 231.7 |
| verified_maker_reject | 200 | 8.06/9.38/11.18/11.36 | 152.7 / 172.2 | 1.39 | 164.0 | 28.3 |
| verified_partial_fills | 200 | 14.83/18.03/21.09/48.38 | 159.9 / 240.4 | 3.20 | 704.7 | 125.0 |
| verified_pending_orders | 200 | 7.92/9.17/12.50/35.32 | 151.4 / 170.3 | 1.03 | 140.4 | 22.5 |
| verified_risk_rejection | 11 | 9.39/16.06/16.06/16.06 | 148.0 / 148.8 | 0.09 | 18.9 | 0.0 |

All 100-cycle windows, first/last deciles, diagnostic costs, GC loop/terminal pauses and every budget-comparison count are in SUMMARY; every violating cycle index is retained in raw RESULT files. Untimed loop comparisons at 65/120 ms are not route/feedback violations. Full replay and halt costs are outside ordinary loop percentiles. Process peak includes independent full-replay objects retained by this diagnostic harness during halt/quarantine; it is a conservative combined process peak, not ordinary live RSS. Native HARD_STOP within a cycle remains included. Native halt correctly refuses active exposure in the audit workloads.

Timed supervised cases independently retain physical D→route, D→feedback and D→completion, injected native deadline violations, lateness, skipped slots, ACK/cancel ages, opening count and terminal state. Loop time includes this fixture's wire decode/admission, scheduling, constructed market snapshot and supervised call; the supervised call and first preflight also have separate timings. Live feature construction is not reproduced by the constructed MarketState and is not qualified. Only reached clock endpoints are measured. The flat horizon is a fixture-capacity test; a safety stop prevents full FWD qualification.

No garbage-collector mitigation, history archival, dedup watermark or evidence-schema change is introduced. Resource planning uses a proposed 2 GiB reservation (512 MiB active + 1536 MiB transient/replay), not an enforced bound. Missing long fill/reject volume coverage and competing-load uncertainty cannot be converted into a pass.

| supervised fixture | completed / opening | loop p99 / max ms | physical route / feedback max ms | skipped slots | native stop |
|---|---:|---|---|---:|---|
| churn | 6 / 6 | 46.34 / 46.34 | 7.33 / 7.46 | 0 | CYCLE_FAILED |
| completion_fault | 4 / 4 | 43.66 / 43.66 | 6.89 / 7.00 | 0 | CYCLE_FAILED |
| expiry | 4 / 4 | 42.26 / 42.26 | 6.76 / 6.88 | 1865 | QUALIFICATION_EXPIRING |
| feedback_fault | 4 / 4 | 40.15 / 40.15 | 6.87 / 6.98 | 0 | CYCLE_FAILED |
| fills | 9 / 9 | 45.12 / 45.12 | 7.27 / 7.41 | 0 | CYCLE_FAILED |
| flat | 1801 / 1800 | 24.45 / 131.12 | 11.05 / 11.15 | 0 | CYCLE_FAILED |
| late | 20 / 20 | 37.19 / 37.19 | 5.92 / 6.06 | 1 | FIXTURE_LIMIT |
| route_fault | 4 / 4 | 44.24 / 44.24 | 6.95 / 7.06 | 0 | CYCLE_FAILED |

These physical endpoints and the outer loop are measured separately from injected native-clock violations. Exact injected/physical exceedance counts, opening/drain state, ACK/cancel ages and evidence classification are in SUMMARY. The late fixture intentionally injects lateness and records skipped slots. The flat fixture reaches 1800 nominal openings, then stops during drain; it has no successful cancel confirmation or clean closure.
