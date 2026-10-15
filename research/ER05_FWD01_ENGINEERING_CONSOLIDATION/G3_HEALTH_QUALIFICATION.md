# G3 — FWD_L_SAFETY_V1

Baseline `3a3d37a6ea2c8443958ecf95d0a693506918d7c2`. Parent E3B-4 protocol SHA256: `f84c827d79bb8ab133cede5a47fb52e20cb754eb319a9bdcb31fbd8d860c625a`.

`safety.py:profile_config` constructs a separate opt-in configuration from the native B3 factory. The only changed Risk leaves are the unavailable policy of stream_failure, reconciliation_mismatch and exchange_clock_anomaly (all HARD_STOP), plus the two forecast-derived pending limits. All fail_action values, disabled rules, thresholds, reject window, drawdown/loss bounds and latch policy remain unchanged. The frozen protocol is not edited.

`canonical_diff` emits sorted, type-sensitive leaf differences, including missing-versus-null distinctions. `validate_profile` rejects unauthorized Risk leaves and changes to quote, inventory, capital, fees, maker arrival, Paper latency, checkpoint selection and the fixed timing budgets. The runner recognizes the profile only when explicitly named in owner_inputs; legacy plans keep their historical validation/defaults. Omitting the declaration never constitutes FWD-L qualification.

The plan embeds the separate FWD_L_TIMING_V1 declaration as owner configuration metadata, including one cadence of finite arming reserve. Validation recomputes the whole-horizon derivation, binds its assumptions to the acquisition clock declaration and requires exact trial/declaration equality. Increasing both Risk and trial timeout together therefore cannot manufacture an authorized deviation. This is plan metadata, not a new execution-evidence schema; native preflight still checks the actual Q0/frontier independently.

`research/research_tests/test_fwd_consolidation.py` checks every unauthorized rule field, hidden/null/missing fields, profile identity, bool/string/unknown checkpoint versions, missing incremental mode, frozen economics and malformed Health. The native Risk Engine is used directly:

| Health input | stream | reconciliation | exchange clock |
|---|---|---|---|
| OK | ALLOW on otherwise clean inputs | ALLOW | ALLOW |
| BAD | original VETO_NEW_ORDERS | original HARD_STOP | original VETO_NEW_ORDERS |
| UNAVAILABLE | HARD_STOP | HARD_STOP | HARD_STOP |

Malformed signals are refused by the existing structural boundary before decision construction. No Risk Engine or Health adapter implementation is changed.

Safety behavior is qualified; continuity of the requested trial is blocked. The real runner/owner fixture (`timed_fixture.py`, archived Q0 shape, 1000 ms cadence, actual archived instrument metadata) reaches a verified pending CANCEL and then native RECONCILIATION_UNAVAILABLE/HARD_STOP. `fresh_session._can_observe_pending_cancels` requires a NORMAL latch and VETO_NEW_ORDERS, so it correctly refuses continuation. L1/L2 verification of the completed prefix does not qualify the uncompleted horizon. Exact counts, fault witnesses, native Risk reasons and hashes are in `results/SUMMARY.json` and its raw evidence reference.

Reclassifying the pending observation as OK, allowing a latched HARD_STOP to advance, or changing its unavailable policy would alter contracts beyond this mandate. None is implemented. See `REMAINING_BLOCKERS.md` for the decision needed.
