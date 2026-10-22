# Remaining limitations

The exact rejected first-checkpoint timestamp and component-level Windows timings were not preserved. The failed branch is established by the verified empty durable prefix and pinned serial control flow; the exact elapsed time is unknown. Any claim that SQLite, a specific thread scheduler, antivirus or cold imports physically dominated would exceed the evidence.

The new architecture moves known expensive resource preparation ahead of the start and separates header persistence from timer production. It cannot guarantee deadlines on an arbitrarily stalled host, unsupported blocking adapter, exhausted queue, failing disk, wide clock sample or suspended process. Genuine violations continue to refuse. Raw receipt timestamps are not adjusted to hide delays; there are no catch-up checkpoints.

Adaptability is supported by transport-local preparation hooks and cadence/resource inputs from the frozen plan. New WebSocket or API formats still need explicit semantic adapters: timestamps, token identity, sequence/gap semantics, snapshot geometry and causal availability cannot be inferred safely from arbitrary JSON. Changes to qualified evidence semantics still require preregistration and qualification. Existing safety limits are not automatically widened after observing a slow stream.

The standard PREPARING manifest is deliberately unreadable as qualified evidence until its one final header is activated. Failure before activation may leave an UNAVAILABLE journal without a header; inspect the bounded manifest/result diagnostics, never fabricate a header to replay it. If storage itself cannot persist diagnostics, the original exception retains its structured context and cleanup error where available; no COMPLETE promotion follows.

The V2 clock discipline's existing limits remain: bounded observations cannot detect clock effects that occur and cancel entirely between samples, nor provide hardware timestamping/boot attestation. Public wire sequence completeness and kernel receive time remain unavailable. Offline tests with injected delays and real temporary journals do not substitute for empirical Windows public-feed validation.
