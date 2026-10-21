# Configuration Architecture V1

Baseline `7f1be38c08433b6c34244f051de10ab81be0edec`; codice finale della milestone `0320541`. Il nuovo contratto Ã¨ `STARK_TEMPORAL_CONFIGURATION_V1`, implementato da dataclass `frozen, slots` in `common/temporal_config.py`. Nessun framework o dipendenza esterna aggiunta.

## Ownership e dependency map

```text
Raw public recording + source manifest + fixed plan
  -> venue parser / validated normalized records
  -> explicit observation adapter (preserves actual origin)
  -> TemporalObservationEngine(immutable Research config)
       -> causal cadence / frozen policy at reference receipt
       -> integer receive-time matching per stream and continuity epoch
       -> structured observations / lag / missing / censor / provenance
  -> temporal_adapter.evaluate_temporal_campaign
       -> reused V2 median interval + adjacent block falsification
       -> separate temporal_shadow, side x configured horizon
  -> V2 Selection: new profile requires separate qualification (veto)

Legacy plans -> original replay/statistical/selection contracts
Qualified legacy selection -> Registry -> Portfolio -> U1 -> Risk
  -> OMS -> local Paper -> Accounting -> Journal (unchanged sources)
```

Research parameters describe what can be measured. Strategy chooses quotes, inventory and sizing. Risk owns vetoes and order protection. Execution owns latency/fill assumptions. Research cannot override these domains: unknown JSON keys, including `risk`, are rejected.

`ConfigurationBinding` binds Research payload/hash, venue, exact instrument identities, source-manifest SHA and domain-labelled hashes of the existing Strategy/Risk/Execution inputs. Risk and Execution hashes refer to the existing Campaign configuration plus a domain label; they are not new independent rule DTOs. Derived rules are identified by that input and the complete source manifest. The existing typed `RiskConfig` remains authoritative. This avoids duplicating operational defaults in Research.

## Effective configuration

`payload()` returns a copy; tuples, nested dataclasses and scalar fields cannot be mutated. `from_payload` rejects unknown fields and invalid units, booleans used as integer durations, duplicate/unsorted horizons, unknown schemas and out-of-bounds budgets. Omitted fields resolve to explicit V1 defaults; the full resolved payload is written to results/plans and hashed. `strict_json` rejects duplicate keys and nonfinite JSON values. CLI reads are bounded before parsing.

Overrides are explicit arguments to `from_payload(..., overrides=...)`, included as canonical declarations in the effective payload. They change the SHA. They do not authorize modification of schema, Risk or execution. A changed estimand, horizon, budget or statistic setting has a distinct configuration identity. Profile names alone grant no authority.

HL `prepare --temporal-config FILE` validates this payload before metadata access, then freezes it into the preregistered plan; raw headers retain the plan hash and source manifest. Native rebuild refuses changed plans or sources. Without that option, native output shapes, numerical formulas, reason strings and profile identities remain unchanged. Existing source-bound receipts retain their original bytes and historical source pins; they are not silently refreshed.

## Temporal fields and clocks

All matching durations are exact nonnegative integer nanoseconds; horizons are positive, unique and ordered (1..64, each within `max_horizon_ns`). Defaults: 1/5 s; source-based entry age 250 ms; future receive lag 250 ms; first-observed budget 30 s; source freshness 8 s; future-source tolerance 0. Limits are declared maxima, not claims of sufficient observations.

Each immutable event has venue, instrument, logical channel, identity, kind, receive-domain ID, receive timestamp, source timestamp/clock, optional receive-wall and actual processing time, origin and prices. Writer dequeue is not processing availability. Source epoch is used for source age and strict entry precedence; receive monotonic time is used for horizon/lag matching. They are never directly subtracted from each other. Source age can only be checked when receive-wall time is supplied; unknown wall time remains unknown.

Entry must already be in the causal prefix and have processing availability <= reference receipt. With source mode, the last eligible source-before quote must be within entry age. Receive-age mode and non-strict source ordering require explicit config changes. Per-stream source quote rollback is counted and excluded; receive/application clock rollback or domain mixture is rejected. The input must be serially normalized; the engine does not sort away invalid ordering.

## Estimands and formulas

For reference price p, quote mid m = bid + (ask-bid)/2, sign s = +1 for BID, -1 for ASK:

`gross_bps = s * (future_mid - p) * (10000/p)`

`entry_edge_bps = s * (entry_mid - p) * (10000/p)`

`post_fill_bps = gross_bps - entry_edge_bps`.

These are public-trade maker-side proxies, not own fills or net returns. Computation preserves the native float evaluation order for differential compatibility. Nonrepresentable numerical outcomes are UNAVAILABLE.

- FIXED_HORIZON: first actual quote received at target or after, accepted only within preregistered future lag.
- FIRST_OBSERVED_AFTER_HORIZON: same actual lookup, with its own finite max-wait; nominal and actual horizon both retained. It is not an exact-price measurement at the nominal time.
- ADAPTIVE_TOLERANCE: entry and lag limits freeze at reference receipt from previously available quote history; no future price or outcome is an estimator input.

Target after window end is CENSORED. An internal target without an eligible observation is MISSING. Invalid reference, numeric failure or insufficient cadence history is UNAVAILABLE. Statistics count UNAVAILABLE as missing within the uncensored population and retain reason breakdowns. An actual quote observed outside the lag budget remains diagnostic evidence with a recorded lag; it does not become a valid sample. Processing after fixed window end cannot supply an outcome.

An explicit gap/disconnect increments continuity epoch, clears entry and estimator, and prevents joins across that boundary. Reconnection requires fresh entry/history. Silence invalidates a cadence estimate after its configured timeout and resets warm-up when observations resume. Silence does not prove disconnection or constant prices. Duplicate identities do not refresh state; conflicting terms fail closed.

## Causal cadence model

Default bounded history 64 positive intervals, warm-up 8 plus 3 stabilization observations, nearest-rank p90, median and MAD computed with exact rationals. For each of entry and lag:

`effective = clamp(min, max, ceil(quantile * configured_factor + MAD * jitter_factor))`.

Defaults: factors 1, jitter weight 2, min 50 ms, max 2 s, silence 10 s, burst 1 ms; regime factor 3 with recent groups of 3. These are preregistered Research defaults, not fitted venue constants. Abrupt robust regime change discards old cadence intervals and restarts warm-up. Stabilization means additional required intervals, not a validated statistical stationarity test or smoothing/hysteresis guarantee. Source/processing latency samples are telemetry, not hidden terms in this formula.

Each sample records policy ID, effective limits and statistical profile SHA. The shared policy table holds exact historical intervals, estimator parameters, revision and known-at. History is frozen before future lookup and reusable only within that experiment. No economic feedback changes config.

## Research statistics and resources

Defaults: 10 s blocks, minimum 20 populated blocks, maximum 4096, uncensored missing <= 1/5, acquisition coverage >= 4/5. Native exact >=95% block-median interval is reused unchanged. Independence falsification uses the existing within-window adjacent-block centering; the Bonferroni family becomes `2 * len(horizons)` with explicit family alpha 1/20. The 95% interval remains a protocol constant; the family alpha does not change its confidence level. Independent-block and noninformative-missingness declarations remain assumptions, not proven facts.

Campaign adapter rejects mixed configurations/estimands/streams/clocks, duplicate samples/windows, missing horizon populations, overlapping windows and nonfinite or noncausal VALID samples. Missing windows cannot disappear from the design. Empty observed windows are reported as insufficient. Lag bands, regime counts and uncertainty remain separate from economic quality and U1 geometry. No new temporal profile receives an operational rank.

Hard caps: events, references, streams, references x horizons, output bytes, cadence window and statistical blocks. Batch matching builds one time index per stream/epoch and uses binary search; no per-trade full-series scan. Memory is bounded structurally, not constant in acquisition length: events, outputs, identities and policy histories remain in memory until report completion. Final serialization adds transient copies; the benchmark measures that cost. This is a research batch engine, not a low-latency streaming SLA.


## M5 — preferred incremental path

After the first benchmark/user request, `common/temporal_stream.py` adds a bounded-state processor with injected indexed history and sink. `TemporalDiskIndex` owns only a fresh expendable analysis DB, fixed cache and bounded query batches; it is separate from operational SQLite/journal/recovery. `temporal_stream_io` writes versioned JSONL/header/policy/observations/completion and verifies prefix digest, resource/source manifests and completion schema without collecting observations. The exact result builder is shared with batch.

Standalone CLI streams by default; `--batch` and `TemporalObservationEngine.run` explicitly retain a full compatibility report. The native V2 builder still returns complete bounded window evidence. Do not infer flat global memory from a consumer that collects all reports or source events. Runtime streaming resources have their own typed `STARK_TEMPORAL_STREAM_RESOURCES_V1` contract/example. Memory/time measurements and scientific tradeoffs are in `MEMORY_ROOT_CAUSE_AND_FIX.md`.
