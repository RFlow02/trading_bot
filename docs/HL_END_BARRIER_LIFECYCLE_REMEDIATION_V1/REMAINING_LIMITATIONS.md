# Remaining limitations

1. The original incident has no component-level tail instrumentation. The avoidable software dependency is demonstrated, but the precise historical feed/writer/scheduler split and dominant physical cause remain unknown.
2. The timekeeper runs on the event loop. CPU work, a blocking synchronous adapter, OS suspension or host scheduling beyond 250 ms still invalidates the window. A separate timing thread would not alone repair lost checkpoint/transport availability and is not claimed necessary by these experiments.
3. Slow writers can overflow bounded queues, exhaust storage, violate processing continuity or fail an append/close; those captures remain invalid. Independent end timing does not grant permission for arbitrary drain latency or unbounded backlog.
4. Transport events received in-window but delivered to the causal bus after its deadline are refused, not backfilled. Millisecond field comparisons and original nanosecond sampling brackets retain the prior contract; no sub-millisecond tolerance is invented.
5. The current adapter observes connection continuity and raw full-snapshot payloads, not an exchange-proven global wire sequence. Existing gap/disconnect/overflow failure rules remain in force.
6. COMPLETE evidence validates scientific receipts and finalization, not post-finalization OS availability. Seal creation and recording-close diagnostics are operational measurements distinct from the immutable end sample. Failure to persist diagnostics cannot create a valid complete container.
7. New header/seal versions require current replay code. Historical recordings keep their original version, source identity and validity; no migration or repair is performed.
8. Synthetic timing experiments and real local Windows storage/thread/CPU tests do not establish public-feed performance under the operator's empirical workload. A newly authorized empirical capture remains necessary.
