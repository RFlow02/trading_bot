# G3 hypothesis verification

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`. The hypothesis is confirmed for the native timed execution path, subject to the exact boundaries below. Source hashes are retained in `results/SOURCES.json` and the pre-change inventory. No Recovery, Health, Risk Engine, latch or matching implementation is edited.

| Native boundary | Source and implication |
|---|---|
| Existing terminal latch | `recovery/recovery_files/fresh_session.py:381`–387: `require_operational` refuses a non-NORMAL latch even before Health evaluation. |
| Current independent comparison | `fresh_session.py:445`–450 and `:637`–704: reconciliation is recomputed before D; v3 uses bounded owner/projection comparison with the existing independent full replay at halt/restart. A pending cancel is never relabelled OK. |
| Cutoff binding | `recovery/recovery_files/health_evidence.py:84`–93: a future/incoherent reconciliation observation becomes `RECONCILIATION_NOT_AVAILABLE_AT_CUTOFF`, which cannot pass the exact pending-cause predicate. |
| Non-OK Health | `fresh_session.py:503`–526: native pure Risk must return at least VETO; execution is denied unless one of the two explicit exceptions succeeds. A denied cycle raises FreshSessionError before START, route or Paper advance. |
| Effect-free skip | `fresh_session.py:598`–617: reconciliation must already be OK, latch NORMAL before/after, no retained OMS/Paper orders/responses/fills, no pending events, zero inventory and no source fault. This cannot hide reconciliation UNAVAILABLE in an active session. |
| Restricted continuity | `fresh_session.py:619`–635: exact UNAVAILABLE / RECONCILIATION_CANCEL_PENDING; stream and clock OK; exactly native VETO_NEW_ORDERS; latch NORMAL before and after; enabled cancel deadline with a limit; no CANCEL_PENDING_TIMEOUT or CANCEL_PENDING_AGE_UNAVAILABLE; present, healthy, open source. |
| No exposure increase | `fresh_session.py:738`–744: immediately before PREPARED the real cycle requires a cycle-bound Risk veto and an entirely CANCEL batch. PLACE is structurally refused. |
| Durable terminal outcome | `recovery/recovery_files/recovery_coordinator.py:152`–180: any exception halts and writes CYCLE_FAILED quarantine. A NORMAL latch under a rejected VETO does not authorize restart: quarantine remains authoritative. |

Clock-only NO_ADVANCE / QUALIFICATION_EXPIRING returns occur before Health is composed (`fresh_session.py:464`–472). They execute no START/route/advance and do not create another exception permitting unhealthy execution. Shadow remains execution-disabled and cannot take pending continuity.

The exact pending cause is produced only from `verified_pending_cancels` or its qualified v3 projection equivalent. Current owner divergence is BAD / CURRENT_OWNERS_DIFFER; other unresolved native comparisons and cutoff unavailability are terminal. Tests enumerate all current non-OK causes, plus unknown and near-match strings. Tests that inject a Health signal isolate the predicate; separate tests use real scheduled cancels, the real wire adapter, and durable owner transitions.

The change preserves terminal admission behavior for every other reconciliation UNAVAILABLE cause; it does not claim identical Risk decisions or latch bytes for those denials. Old HARD_STOP latches, new VETO leaves NORMAL, and both quarantine before execution. BAD reconciliation retains its original HARD_STOP fail_action.

## Correction to the proposed deviation count

`research/ER05_C_ETH_STATEFUL_REPLAY/replay.py:78`–97 and the frozen E3B-4 protocol declare reconciliation unavailable_policy RECORD_ONLY, not VETO. Therefore the requested result has **five actual canonical B3 differences**: stream HARD_STOP, clock HARD_STOP, reconciliation VETO, pending-new timeout, cancel-pending timeout. There are four overrides in addition to the D1.4B-compatible reconciliation veto, but four is not the canonical B3 diff count. The operator explicitly confirmed applying VETO and reporting five real differences. No parent protocol or historical hash is changed.
