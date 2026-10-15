# FWD-01 engineering consolidation

Follow-up: `../ER05_FWD01_G3_RECONCILIATION_VETO/` verifies the native pending-cancel exception and changes the current FWD profile's reconciliation UNAVAILABLE policy to VETO. Historical results below retain their original HARD_STOP profile and verdict. The canonical E3B-4 diff remains five real leaves; the separate campaign records new plan/source hashes and outcomes.

For that follow-up, rerun `requalify.py` against the clean 595f120 baseline, then invoke `summarize.py --baseline-ref 595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9 --results-only --report-directory research/ER05_FWD01_G3_RECONCILIATION_VETO` with the new raw artifacts/baseline paths. The summarizer refuses to overwrite these historical reports with a G3 VETO run or to apply the old HARD_STOP document prose to it. Commands below reproduce the historical campaign from its historical checkout.

Mandatory baseline: `3a3d37a6ea2c8443958ecf95d0a693506918d7c2`. This campaign is entirely offline. It grants no live consent or clock authority. The final decision is in `FINAL_READINESS.md`; machine-readable results and source hashes are in `results/`.

Read the nine deliverables: `INTEGRATED_AUDIT.md`, `G3_HEALTH_QUALIFICATION.md`, `G4_TIMING_QUALIFICATION.md`, `G2_RESIDUALS_DISPOSITION.md`, `G8_REQUALIFICATION_REPORT.md`, `PERFORMANCE_RESULTS.md`, `EQUIVALENCE_RESULTS.md`, `REMAINING_BLOCKERS.md`, `FINAL_READINESS.md`.

Use the existing dedicated Python 3.14.7 / SQLite 3.54.0 runtime. No dependencies are installed. From an isolated candidate checkout:

```text
python -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/suite_runner.py --repository BASELINE_CHECKOUT --output RAW/baseline_suite.json
python -B -s -m research.ER05_FWD01_ENGINEERING_CONSOLIDATION.requalify --baseline BASELINE_CHECKOUT --baseline-suite RAW/baseline_suite.json --evidence STARK_EVIDENCE --output RAW/campaign
python -B -s -m research.ER05_FWD01_ENGINEERING_CONSOLIDATION.summarize --artifacts RAW --baseline BASELINE_CHECKOUT
```

BASELINE_CHECKOUT must be a clean worktree at the exact baseline, and RAW must be new and outside either checkout. Preserve the baseline suite log and the original source inventory from the raw evidence package. The summarizer expects that inventory and the retained Phase-A negative controls; it refuses to publish an unfinished campaign. TEMP/TMP should refer to a writable external temporary directory. On Windows the asyncio loopback socket pair needs normal process permissions; external networking is blocked by the guard. Do not bypass the OS/source pins to hide the eight known host mismatches.

`requalify.py` serializes workloads, samples host CPU, compares full-suite failure/error identities with the measured baseline, executes both source trees in fresh processes with isolated imports and blocks all external socket connections. A nonzero result or missing COMPLETE.json is unfinished qualification; inspect RUNS.json and the named raw log before resuming. Histories, original CausalFrames, journal anchors, derived crash copies and failed safety attempts remain external.

`audit_bench.py` preserves frozen E3B-4 economic settings and uses constructed events at an explicitly synthetic 100-price market / coarse test instrument. Separate transition stresses include cancel/replace, post-only reject, partial/full fill, fill/cancel race, pending orders, Risk stop and combined events. Corrected runs observe native reconciliation every cycle and record the bounded working set. These are computational/transition tests, not statistical market realism or economic validation. The original no-retirement harness and its results are retained as negative controls, not silently substituted for the corrected campaign.

`timed_fixture.py` uses the actual supervised initialization and native timed owners with archived Q0 shape, finite unchanged validity rules, original-wire fixtures, native adapter and V2 diagnostics. It separately records synthetic deadline tests and physical CPU/storage endpoints. The long fixture does not sleep for 30 minutes and must never be labelled a real-time trial. The strict cutoff, Health HARD_STOP, native drain and quarantine remain authoritative.

An additional `--scenario completion_fault --limit 20` fixture exercises completion failure after a durable checkpoint COMMIT. The journal can replay while the completed-cycle diagnostic row is absent; the offline report must classify that as incomplete coverage, with economic validity false. This case also runs as a subcase of the new native regression test.

`plan.py` constructs a separate FWD_L_SAFETY_V1 declaration from the hashed E3B-4 protocol and the existing full-horizon timing derivation. The draft is not authorization. The validator re-derives its timing; operator approval and a fresh actual Q0/preflight remain separate future gates.

`results/RAW_EVIDENCE.json` points to the retained external package and the existing STARK_FWD_MANIFEST_V1 manifest. Verify it using the existing `research.ER05_FWD01_LIVE_PAPER_VALIDATION.evidence.verify_manifest`. No new execution-evidence schema is introduced. Frozen historical reports/protocols are not overwritten, and the original checkout's unrelated changes are excluded from the final commit.
