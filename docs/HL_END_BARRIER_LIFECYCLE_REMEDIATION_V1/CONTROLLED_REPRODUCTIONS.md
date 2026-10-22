# Comparable controlled experiments

Before runtime modification, M0 reproduced END_MISSED on the baseline with independently injected 400 ms feed shutdown and writer tail. COMPARISON.json and CONTROLLED_REPRODUCTIONS.zip contain twelve final runs using the same preregistered synthetic plan and harness against pinned baseline/current runtime sources. All journals use real local temporary SQLite. Time is simulated in these deterministic comparative runs; injected intervals are model measurements, not empirical Windows scheduler latency.

| Experiment | Baseline | Corrected | Demonstration |
|---|---|---|---|
| A: cooperative feed shutdown +400 ms | END_MISSED | COMPLETE, exact replay | End observation independent of feed completion. |
| B: writer drain +400 ms | END_MISSED | COMPLETE, exact replay | Original receipt sequence survives post-end drain. |
| C: timekeeper +251 ms | END_MISSED | END_MISSED | Original 250 ms bound remains strict. |
| D: event-loop work crossing end by 400 ms | END_MISSED | END_MISSED | Asyncio timekeeper has no CPU-blocking immunity. |
| E: feed +400 ms, writer +400 ms, 100 ms modeled CPU, near-end BBO | END_MISSED | COMPLETE, exact replay | No frame loss, future leakage or rewritten source time. |
| F: +1000 ms wall-clock jump | Clock failure | Clock failure | No reanchor/recovery into qualification. |

Corrected A/B observe the end with 0 ms modeled lateness. A separately measures 400 ms feed shutdown; B persists the tail 400 ms after deadline. Combined-load accounting retains the independent intervals, which may overlap and must not be blindly summed as OS attribution. Full machine-readable lifecycle samples are in COMPARISON.json and each case's result.json.

Additional regressions use the actual SerialWorker and SQLite, a real 400 ms owner-thread append delay, a near-deadline frame, and asynchronous feed teardown on real local clocks. The end sample remains within the original limit and exact replay succeeds. A real CPU loop spanning the deadline by more than 250 ms is refused. Mock WebSocket tests exercise the actual public adapter's completion and cleanup without a public socket. Clock adversaries cover rollback, forward jump, small permitted NTP-like slew, suspend/resume, monotonic reversal and excessive gaps.

These are software qualification tests on Windows, not a new empirical public-feed acquisition. Run harness/reproduce_end.py with --sources, --plan, --output and --phase to reproduce one case. The portable verifier reruns A/B/E against archived baseline and current sources.
