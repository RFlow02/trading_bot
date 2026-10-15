# G3 test results

Baseline `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`; machine results and hashes: `results/SUMMARY.json`, `results/SOURCES.json`, `results/G3_CHECKS.json`. Raw logs: `results/RAW_EVIDENCE.json`.

Baseline suite: **3652 tests**, 2 failures / 6 errors. Candidate: **3661 tests**, 2 failures / 6 errors. Problem identities match: **True**. One existing skip is retained. The Windows 26200/26300 pin and its tests are unchanged.

Twenty targeted tests pass, including the nine new G3 methods. The first harness attempts are retained: source faults were initially injected before the fixture acquired its market snapshot, and the existing-HARD_STOP assertion initially expected a RiskDecision even though require_operational rejects earlier. Only test injection/assertions were corrected; no production boundary was changed to obtain the result. The final targeted log and the full candidate suite use the corrected assertions.

| requirement | proof |
|---|---|
| Non-pending causes | Eight non-OK/unknown/near-match Health cases under old HARD_STOP and new VETO: both quarantine before START/route/advance. Four native BAD causes retain HARD_STOP. The exact pending cause is the only accepted UNAVAILABLE cause. |
| Feed/clock | UNAVAILABLE remains HARD_STOP; BAD vetoes still quarantine while cancels are pending. |
| Cancel deadline | Expired, disabled and unavailable age all quarantine; no Paper advance or confirmation is invented. |
| Latch/control | Existing HARD_STOP is rejected by require_operational; manual kill produces native HARD_STOP. |
| Source | Failure, intentional close and missing source deny continuity even with a forged OK feed-Health result. |
| Positive control | Actual scheduled cancels remain UNRESOLVED/UNAVAILABLE, native VETO/NORMAL admits CANCEL-only continuity and real confirmations arrive once. |
| Validator | Five real B3 differences; stale reconciliation HARD_STOP/RECORD_ONLY plans and unauthorized leaves are refused. |

| fixture | opening | completed cycles | cancel confirmations | restricted cycles / PLACE | drain | halt | finish ms |
|---|---:|---:|---:|---|---|---|---:|
| churn | 20 / 20 | 23 | 7 | 6 / 0 | DRAINED | CLEAN | 42.97 |
| fills | 20 / 20 | 23 | 12 | 6 / 0 | DRAINED | HALT_NOT_CLEAN: FreshSessionError: active exposure cannot be silently abandoned | 23.43 |
| flat | 1800 / 1800 | 1804 | 3 | 3 / 0 | DRAINED | CLEAN | 2046.47 |

Churn/fills use declared 20-opening plans through their complete drain, at unchanged 1000 ms cadence; these are not 1800-cycle fill-heavy qualifications. Flat alone proves the declared 1800-opening clock horizon. HALT_NOT_CLEAN due to remaining inventory is reported as such and never counted as clean. All runs are accelerated synthetic offline fixtures, not elapsed 30-minute real-time sessions.

Short fixtures have qualified L1 and exact L2 at every completed checkpoint. Flat has independent final full replay with explicitly compared current owners; the post-COMMIT completion-fault case correctly retains INCOMPLETE_CYCLE_EVIDENCE. L3/L4 and actual public closure remain unqualified. The 300-second historical ETH replay has identical SUMMARY.json, ORDERS.json and TRACE.jsonl.gz; it is a finite economic regression test.

The 28 differential trajectories for each candidate mode, 42 legacy scenarios and eight FULL-WAL crash cuts retain their existing invariant/restore checks. Intentional old/new reconciliation Health decisions are compared by admission and terminal behavior, not falsely called byte-identical Risk latches.

The complete 1800/2700/9000 resource campaign is retained. These are the unchanged computational B3 owner workloads with constructed events; the timed FWD profile is exercised separately in the native fixtures. Untimed loop comparisons are not route/feedback qualification. Flagged overlapping physical measurements remain preliminary; their controlled serial repeats are separately named and preserved. Full replay/halt peak RSS includes retained diagnostic replay objects, not just active-loop memory. Per-cycle violations, all windows, RSS, CPU, GC and terminal costs remain available in the raw package.

| resource run | loop p99 / max ms | end / process peak MiB | replay / halt ms |
|---|---|---|---|
| verified_diagnostics_1800 | 47.69 / 92.19 | 187.5 / 575.9 | 3343.0 / 546.7 |
| verified_diagnostics_2700_controlled | 92.54 / 373.74 | 202.3 / 767.9 | 5230.1 / 1051.8 |
| verified_diagnostics_9000 | 347.49 / 453.52 | 343.7 / 1836.8 | 23419.9 / 5678.3 |

Native/frozen source byte comparisons and every qualification check are in G3_CHECKS.json. No v4/delta-evidence/retired-history optimization from the separate long-run branch is included.
