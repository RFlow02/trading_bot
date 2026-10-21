# Memory/time root cause and bounded-memory correction

The increasing memory was caused by batch ownership, not evidence of an unbounded leak: complete identity dictionaries, quote/time indexes, frozen references, output dictionaries and all policy histories lived until completion. Final whole-report JSON serialization allocated full-size transient text/byte representations as well.

At20,000 adaptive input events, the allocation probe measured **78.24MB before final serialization**, **184.21MB peak**, and **67.01MB retained after returning the report**. Largest retained objects are quote provenance/result dictionaries and copied policy history, with exact file/line allocations in `EVIDENCE/BATCH_MEMORY_CAUSE.json`. The full serialized report alone was about53MB.

The added streaming path keeps bounded per-stream cadence/control state, incremental hashing and a fixed query batch in RAM. Exact historical identities, entry joins, outstanding references and policy IDs are indexed in a fresh temporary SQLite database with2MiB page cache, mmap disabled, disk-backed temp storage and batched transactions. This is an expendable analysis index, never the operational journal or recovery store. Results/policies are written incrementally as JSONL. The index is removed after completion/error; output evidence and original inputs remain. No ID TTL eviction or invented data is used to make memory look flat.

Default standalone CLI now streams. `--batch` explicitly requests the full in-memory compatibility report. Research native HL/V2 legacy builders still return their bounded complete window reports; this correction does not claim flat memory for callers that retain whole report collections or all source events. Use the streaming API/CLI for increasing datasets; downstream consumers must also iterate rather than collect results.

## Fresh-process measurements

One stream, two horizons, same deterministic prices/IDs/cadence; each size in a fresh interpreter. Tracemalloc overhead is included. WS is total instantaneous process working set after processing; Python heap is separately tracked and excludes SQLite's C cache. Checkpoints every1,000 inputs are retained in the JSON. Timing stops before verification of the completed file.

| Mode | Input events | Process WS MiB | Peak Python heap MiB | CPU ms/event | Elapsed s |
|---|---:|---:|---:|---:|---:|
| FIXED_HORIZON | 5000 | 29.21 | 0.702 | 0.803 | 4.30 |
| FIXED_HORIZON | 20000 | 29.29 | 0.702 | 0.758 | 15.91 |
| FIXED_HORIZON | 80000 | 29.52 | 0.768 | 0.755 | 63.07 |
| ADAPTIVE_TOLERANCE | 5000 | 29.00 | 0.702 | 1.178 | 6.26 |
| ADAPTIVE_TOLERANCE | 20000 | 29.61 | 0.702 | 1.120 | 23.53 |
| ADAPTIVE_TOLERANCE | 80000 | 30.10 | 0.748 | 1.120 | 94.18 |

Measured RAM plateaus around29–31MiB instead of retaining a growing full report. CPU per event is approximately stable over the measured16x input range. This is empirical evidence for these fixtures/configuration, not an all-input latency or memory guarantee. Memory depends on configured stream count, cadence window, query batch/cache and bounded row size, not full history length. Delayed-processing backlogs and arbitrarily late missing outcomes remain on disk.

Total elapsed time and output/index disk size necessarily grow with the amount of evidence. Exact disk indexes have logarithmic lookup cost; bursts/EOF may resolve many pending samples at once, so average cost is not a constant worst-case event bound. The streaming path trades more I/O/CPU per event than the in-memory batch for bounded RAM. No claim that it is universally faster. The batch benchmark remains attached for comparison.

The cadence query explicitly uses a `(stream,epoch,id)` index and stops at the first unavailable quote; pending joins use indexed stream/epoch/target with bounded batches. It does not rescan all earlier quotes for each event. Result construction is shared with the batch oracle. Saved captures compare every result field and policy table; observed differences:0 across5085 results. Six semantic mutants remain killed.

Completed streams carry versioned header/config/resources/source manifest, incremental prefix hash/counts and a versioned completion footer. Partial/changed/unknown-schema files are refused. The final audit found and corrected an initially unchecked completion schema; RED/GREEN evidence is attached. Tests also cover overwrite protection, cleanup on resource failure, source clocks, processing availability, gaps, reconnect, no quotes and irregular multiple horizons.
