# G8 requalification

Baseline `3a3d37a6ea2c8443958ecf95d0a693506918d7c2`. Raw commands/logs and hashes are externally retained; compact results: `results/SUMMARY.json`.

Baseline suite: 3641 tests, 2 failures, 6 errors. Candidate: 3652 tests, 2 failures, 6 errors. The driver compares failure/error identities against the measured baseline and refuses an unexplained regression. The known Windows pin mismatch (26200/26300) is reported separately, not bypassed. The existing v2-specific inherited-test skip is preserved. Risk, OMS, Paper, Accounting, integration, Recovery and new FWD tests all run through the full loader.

Eleven new tests cover strict FWD profile differences, available/unavailable/malformed Health, forecast horizons and infeasible geometry, typed checkpoint selection, exact v2 default GENESIS, explicit v3 writer/reader binding and native route/feedback/pending-cancel stops with L1/L2 evidence. Test subcases enumerate unauthorized Risk leaves rather than changing economic policy.

The runner now explicitly forwards incremental_recovery and checkpoint_version. FWD declares True/3; omission preserves False/2. Noninteger/unknown versions and v3 without incremental mode are refused. Only new opt-in v3 GENESIS configurations add checkpoint_version=3, protected by their configuration fingerprint; writer and reader reject a different checkpoint version. No checkpoint-v3 algorithm is rewritten. Existing V1 evidence/V2 execution diagnostics bind the actual v3 checkpoint payload hashes; the offline report dispatches through the existing version helper. Actual GENESIS and checkpoint versions are recorded for every new fixture.

The campaign runs 28 differential trajectories, 42 legacy scenarios, eight WAL crash cuts, the old timed_fills observer regression and 8 new supervised scenarios, including a completion fault after checkpoint COMMIT. Reports preserve native safety stops as valid safety results, not successful horizon completion. Flat clock-horizon and churn/fill behavior have separate witnesses; native guards and opening cutoffs remain in force.

L1/L2 v3 support is demonstrated by short original-wire fixtures and exact reconstruction of their complete checkpoint prefixes. The long fixture performs independent full final replay and reports any uncommitted terminal Health-latch difference explicitly. L3/L4 remain NOT_EXECUTED: no fresh capture, independently verified E2A conversion/replay or X0 bracket was manufactured. Closure is explicitly OFFLINE_NOT_REAL_CLOSURE; valid_for_economics remains false. Missing evidence is never filled with invented timestamps or a manually supplied empty mismatch list.

G8 is PARTIALLY_QUALIFIED as a component campaign. Overall FWD01_OFFLINE_QUALIFIED is withheld because the requested safety profile terminates native pending-cancel continuity and the full trial/resource/evidence requirements are not met.
