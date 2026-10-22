# Preserved incident

Original directory: `C:/Users/flavi/stark_experiments/hl_clock_v2_20261022_091204`. Plan SHA256: `a468ae056fca75ca372b879c8a06f34e770f0e63d2c8c3b7cb45680114d8c9b4`. Original source manifest: `7eff359e8ab479b51bef644fbe3cbe2f30041ee734ef114299b871d205398555`. Preregistration, design plan and capture plan agree; header source identity matches the pinned baseline. The 422 preflight probes and start descriptor validate under the original V2 clock contract.

| Window | Frozen start (UTC) | Frozen end (UTC) |
|---|---|---|
| window_01 | 2026-10-22T08:15:00+00:00 | 2026-10-22T08:25:00+00:00 |
| window_02 | 2026-10-22T08:40:00+00:00 | 2026-10-22T08:50:00+00:00 |
| window_03 | 2026-10-22T16:15:00+00:00 | 2026-10-22T16:25:00+00:00 |

Window_01: FAILED, `ValueError:HL_CHECKPOINT_ORDER_OR_SCHEDULE`; recording UNAVAILABLE; database and manifest both contain zero records. Windows 02/03: FAILED, `ValueError:HL_CLOCK_DISCIPLINE_TERMINAL`, with no recording directories. The latter behavior correctly prevents a campaign from recovering by resetting its clock state after a failed window.

Header SHA256: `7583a2b2da3dddb04ccc4a1b8cba4ccf2a128a349151d6ca018c26d36d9628f8`. Database SHA256: `febc52993534f8519b485a375718a5b02fb844b2fbd2a1411702a739c706f430`. `evidence/ORIGINAL_FILES.json` covers every preserved file, including acquisition output and preregistration. `HISTORICAL_INCIDENT.zip` contains byte-identical copies; originals were rehashed after implementation and remain unchanged.

The first checkpoint's exact timestamp remains unavailable. `INCIDENT_FINDINGS.json` separates measured barrier values, logically inferred bounds and unknown component durations. The empty historical capture remains invalid and is not reanchored, re-sealed, extended or promoted into qualification. The corrected software requires a new, separately authorized empirical acquisition.
