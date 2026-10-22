# Official FULL qualification

Frozen source commit: `c31d1fa767bbcdc6abeb6552bc828e463eb360da`. Runtime manifest: `f4b1c7aeabd0421edea58db97600156f6e513430a1962acae20672cbed4f5657`. Qualified runtime: Python 3.14.7 / SQLite 3.54.0.

Command: `python -B -s -m tools.run_suite FULL --jobs 8 --output <new-directory>`. The wrapper snapshots source/test bytes before execution and verifies zero changes afterward. No tree edits occurred during the suite. An allowlisted environment excludes trading credentials and opt-in live flags; the audit guard rejects external sockets. Windows asyncio's internal loopback requires execution outside the filesystem/network sandbox, without changing the external-network prohibition.

Result: **4,815 tests, 4,812 PASS, 3 unchanged SKIP**, across 294 modules. No fixture errors or identity problems. Baseline qualified release: 4,787 identities. Comparison: zero missing prior identities, zero changed outcomes, 28 additions in the new startup test module. Existing tests and assertions are unchanged.

The official qualification ZIP retains the complete suite report, worker streams, runtime source manifest, tested-source hashes, freeze evidence and regression identity comparison. `evidence/REGRESSION_IDENTITIES.json` and `BASELINE_SUITE_REPORT.json` provide direct comparison evidence. Only the three generated receipt files replace previously snapshotted files after FULL; newly added documents/evidence do not change tested runtime or tests.
