# Focused regression evidence

28 added tests cover slow SQLite initialization, slow worker construction/startup, combined initialization costs, optional/no preparation hooks, explicit asynchronous preparation, Future-based readiness and clock continuity during preparation. Tests exercise actual runner code with injected clock delays rather than increasing real deadlines.

The first checkpoint at 999 ms and exactly 1,000 ms completes and replays; at 1,001 ms it fails with zero committed records, FIRST_CHECKPOINT diagnosis and a measured +1 ms deviation. Later gaps are separately diagnosed, including periods of 200, 500 and 1,000 ms whose permitted gaps derive from the frozen period. Blocking source work is detected as scheduling interference. Clock/order regressions remain terminal.

Actual temporary SQLite journals prove prepare-without-header cannot append, cannot complete and cannot be promoted by the reader. Final headers are written once, copied from input values, and reject collisions/replacement. Failures opening SQLite, preparing transport or finalizing headers preserve UNAVAILABLE state and structured context. A failed close does not hide the original checkpoint error. Actual acquisition-loop tests verify subsequent windows produce terminal refusals and no new recordings.

A real SerialWorker owns the real temporary journal. A controlled delayed-header test keeps producers running while that owner waits; receipt times remain real observations, processing/persistence times are later, and complete capture replays exactly. A frame-carrying test proves the first checkpoint invents no future ticker capability and retains original transport/exchange values.

`CONTROLLED_REPRODUCTIONS.zip` preserves baseline and corrected captures. For the same frozen synthetic plan, 1.5-second SQLite and worker delays change from FAILED/zero records to COMPLETE/exact replay. Separate late-first and subsequent-gap captures remain FAILED and inadmissible. `AFTER.json` records every case and checkpoint digest. `harness/verify_artifacts.py` independently replays these cases and reruns the same startup injections against archived baseline sources and current sources.

These are offline software regressions on Windows with simulated timing and real local storage/thread objects. They do not establish empirical public-feed performance or identify the dominant physical component of the historical incident.
