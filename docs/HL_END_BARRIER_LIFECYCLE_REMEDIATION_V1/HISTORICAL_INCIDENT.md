# Historical incident reconstruction

Original directory: `C:\Users\flavi\stark_experiments\hl_temporal_6h_20261022_143503180`. Original source manifest: `f4b1c7aeabd0421edea58db97600156f6e513430a1962acae20672cbed4f5657`. Plan file SHA256: `ca62b03c350633116ce6b359a0755fb113be850849837484f9abf5ccf125093c`. Header SHA256: `4d8fd9ee6a67db40fcd4282d4d9ddf2d17d9f1b357f40be86a14a867c35c1f31`. SQLite SHA256: `438f449349ea58f537a8d8695bc8e0ef94cae4b817235279c210688b6768eeda`. Every original file is covered by evidence/ORIGINAL_FILES.json, copied into HISTORICAL_INCIDENT.zip and rehashed after implementation.

| Window | Frozen start UTC | Frozen end UTC |
|---|---|---|
| window_01 | 2026-10-22T13:00:00+00:00 | 2026-10-22T13:10:00+00:00 |
| window_02 | 2026-10-22T14:10:00+00:00 | 2026-10-22T14:20:00+00:00 |
| window_03 | 2026-10-22T15:20:00+00:00 | 2026-10-22T15:30:00+00:00 |
| window_04 | 2026-10-22T16:30:00+00:00 | 2026-10-22T16:40:00+00:00 |
| window_05 | 2026-10-22T17:40:00+00:00 | 2026-10-22T17:50:00+00:00 |
| window_06 | 2026-10-22T18:50:00+00:00 | 2026-10-22T19:00:00+00:00 |

Window_01 contains exactly 7,889 checked journal records: 6,710 frames and 1,179 checkpoints, no COMPLETE seal. First checkpoint delay: 18 ms. The final recorded clock observation is `{"monotonic_after_ns": 5484093301700, "monotonic_before_ns": 5484093300600, "wall_ns": 1792674600278166700}`. Its coarse monotonic point is 272 ms after the frozen monotonic deadline `5483821000000`; UTC lateness is 278 ms. These are the original contract's millisecond-point measurements; the unrounded original sampling bracket is retained, without rounding or backdating the evidence itself.

| Last persisted kind | Receipt bracket start monotonic ns | Actual receipt wall ns | Coarse monotonic distance before end |
|---|---|---|---|
| checkpoint | 5483533323700 | 1792674599718186100 | 288 ms |
| frame | 5483567553600 | 1792674599752415500 | 254 ms |

evidence/HISTORICAL.json retains full receipt and processing brackets for both final record kinds, source transport timestamps, original manifest/diagnostics and all six acquisition outcomes. All persisted samples/checkpoint cadence pass the original WindowClock accept guard. The final original finish still raises HL_FIXED_WINDOW_END_MISSED. Windows 02–06 remain terminally refused, with no recording directories. The empty checkpoint-specific failure list does not imply successful window closure.

Measured facts: stored records, frozen windows, original brackets, 272/278 ms lateness, original error and terminal results. Deterministic inference: the baseline control flow necessarily waited for source shutdown and durable drain before this sample. Unknown: separate historical shutdown/polling/scheduling/backlog/commit contributions. The similar 250 ms polling interval is a hypothesis, not measured attribution. No assertion about gaming, CPU contention or a particular Windows component is made.

The original remains UNAVAILABLE under header V2/seal V1. It is inspected using preserved source identity and read-only SQLite, never re-sealed or submitted as qualified input. Prior successful acquisition counts mentioned in the task are contextual operator observations; this release makes no new public-feed empirical claim from them.
