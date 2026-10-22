# Hyperliquid End-Barrier Lifecycle Remediation V1

Implemented from qualified master `2423358c9f0e6bba8300b7771f3bf1c457e3a179` on `fix/hl-end-barrier-remediation-v1`. Frozen implementation commit: `287fd1f422c4e79f82bfbc2a5e68e9ce73c40921`. Runtime source manifest: `2a6643fa2aeefd7ca4b1b492ee4020dadd1fd0793285a84229007628859a5fad`.

The baseline sampled the end barrier after feed shutdown, producer TaskGroup completion and the serial durable drain. Controlled runs on the same frozen synthetic plan show that 400 ms of feed shutdown or writer tail independently cause `HL_FIXED_WINDOW_END_MISSED`. The correction samples the actual dual-clock end in a separate asyncio timekeeper, before waiting for those operations. Both injected tails now complete with exact replay. No tolerance, event timestamp, window, strategy, economic threshold or operational authority was relaxed.

The original Windows incident is preserved byte-for-byte and remains UNAVAILABLE: 7,889 records (6,710 frames and 1,179 checkpoints), first checkpoint delay 18 ms, actual end lateness 272 ms monotonic and 278 ms wall time. All persisted record clock guards validate under the original contract; the original end guard still refuses the capture. Original component-level shutdown, queue-drain and persistence timings were not recorded, so the historical 272 ms cannot be apportioned or attributed to the 250 ms polling loop, CPU load, gaming or Windows scheduling.

The new header V3 and clock seal V2 explicitly version independent end evidence. Original header V2/seal V1 captures keep their strict original processing-before-end rule. New replay verifies the actual end, post-drain finalization sample, clock sequence, cadence, published/persisted counts and lifecycle timing/resource order. A late-delivered in-window transport event still fails; no data is backfilled.

Official FULL: **4,858 identities, 4,855 PASS, 3 unchanged SKIP**. All 4,815 previous identities/outcomes are preserved; 43 new regressions. Three receipts were issued by the official producer after source freeze; three old receipts and all 45 individual operational-configuration mutations are refused. Historical data was neither repaired nor promoted. No new public acquisition, Paper session, wallet connection or order was run. The user authorized branch publication, not merge.

The timekeeper shares the event loop. Actual CPU blocking across the deadline correctly produces a failed, unqualified capture; this implementation claims no immunity to event-loop or operating-system starvation. The next separately authorized empirical acquisition is specified in NEXT_EMPIRICAL_VALIDATION.md.

## Required conclusions

| Question | Answer |
|---|---|
| 1. Cause of avoidable lateness | End sampling waited for producer shutdown and the complete durable drain. Independent task scheduling removes that dependency. |
| 2. Feed, writer and scheduling latency | Historical component split is unknown. Controlled A/B inject and measure 400 ms in each tail independently; their corrected end observation is 0 ms late. Delaying the timekeeper by 251 ms or blocking the loop across end by 400 ms still fails. |
| 3. Demonstrated versus inferred | Original journal counts/brackets and original guard refusal are measured. Baseline code ordering and controlled causal dependency are demonstrated. Attribution to a specific physical Windows component is unverified. |
| 4. Isolation | The asyncio timekeeper has its own clock/deadline wait and never awaits feed teardown or a writer future before sampling end. It still shares the event loop. |
| 5. Can a slow writer invalidate capture? | Yes: queue/storage exhaustion, append failure, discontinuity or existing processing-gap limits remain terminal. |
| 6. Preservation of pre-deadline events | Every causally published event stays in the bounded FIFO and counted persisted prefix; transport queues drain. If an in-window event arrives too late or a gap/overflow occurs, the entire capture is invalid rather than claimed loss-free. |
| 7. Can late frames be admitted? | No exception was added: original availability/window checks remain active, and new end validation must follow the entire receipt prefix. |
| 8. Replay equivalence | Live and replay use the same WindowClock end/finalization/lifecycle guards and reconstruct identical checkpoints/counts; rehashed inconsistent evidence is refused. |
| 9. Actual OS deadline miss | Actual samples are retained, the original 250 ms bound refuses the capture, no qualified seal is produced, and subsequent campaign windows remain terminal. |
| 10. Next empirical Windows test | A separately authorized preregistered 600-second public Research window, then representative multi-window validation, preserving the new lifecycle metrics and requiring exact replay. |
