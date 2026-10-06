# Controlled Market Discovery Manager v1 — revision 2

This is an offline planning and evidence registry above the existing selector.
It neither captures data nor invokes R1/R2, places orders, chooses the best R2
cell, schedules work, ranks P&L, or promotes a market to live trading. Its highest
status is `CONFIRMED_CANDIDATE`, which still requires human research review and
does not establish edge, profitability or approval for capital.

## Workflow and explicit inputs

1. Create a named campaign before collecting its evidence.
2. Explicitly import a saved structural universe, and history proof if required.
3. Plan a DISCOVERY batch from a saved full selector prescreen artifact.
4. Manually run the profile; register it. If it does not proceed to a capture,
   explicitly register its drop and reason. Status lists unresolved profiles.
5. Manually collect a validated capture and run the frozen R2 analyzer.
6. Register the R2 report and matching summary. The manager hashes the artifacts
   and streams the raw capture to verify its existing SHA-256 and session boundary
   identity; it does not reconstruct R2 fills/economics.
7. A passing discovery creates a hypothesis: `DISCOVERY_CANDIDATE`. Explicitly
   select it in CONFIRMATION and repeat the manual evidence workflow.

The existing `pair_selection.json` already exports **all** ordered prescreen
rows, including rows outside `prescreen_count` and `live_candidate_count`; no
selector export change is needed. Required input contract:

```json
{
  "metadata": {
    "format": "pair_selector_live_runner_v1",
    "utc_start": "2026-10-06T12:00:00Z",
    "entrypoint": "python -B -m research.run_pair_selection",
    "git_head": "optional source commit"
  },
  "pipeline_counts": {"eligible_markets": 1500, "prescreen_candidate_count": 2},
  "prescreen_candidates": [
    {"symbol": "AAA/USDT", "prescreen_rank": 1, "spread_bps": 12, "quote_volume": 500000},
    {"symbol": "BBB/USDT", "prescreen_rank": 2, "spread_bps": 10, "quote_volume": 700000}
  ]
}
```

The declared full prescreen count must equal exported rows. Duplicate symbols,
missing/nonfinite metrics and absent provenance fail closed. Older selector
timestamps with an explicit local offset are normalized to UTC. No saved file
is auto-imported. The plan stores its artifact path, exact byte SHA-256,
generation time, source identifier, rank, metrics, prior status and skip reasons.
Dynamic prescreen metrics are consumed from this explicit artifact on each plan;
they are never cached as structural facts. Supply a newly saved current prescreen
when examining a new regime; the manager does not refresh exchange data itself.

Ordering is the existing prescreen rank, then stable symbol order for tied ranks.
No randomness or new score exists. Recently observed DOT/ZRO/INJ get no exemption.
The inherited prescreen sorts spread DESC, volume DESC, symbol ASC and may favor
wide-spread markets with adverse selection. A capturable-spread prescreen is a
separate future task.

## Append-only registry and derived state

`research/state/exploration_registry.jsonl` is canonical, schema version 1.
Every event contains its unique ID, injected UTC registration time, campaign,
mode, symbol, window/session identity, capture interval, artifact paths/hashes,
git/model version where available, result, reason codes, exact gate inputs,
previous/new status and event-specific details. IDs derive deterministically
from the event and registry position unless explicitly supplied.

Event types: `CAMPAIGN_CREATED`, `BATCH_PLANNED`, `SYMBOL_PROFILED`,
`SYMBOL_DROPPED_AFTER_PROFILE`, `CAPTURE_REGISTERED`, `R2_RESULT_REGISTERED`,
`GATE_EVALUATED`, `STATUS_TRANSITION`, `PRE_CAMPAIGN_CALIBRATION`,
`REGISTRATION_REJECTED`, `STRUCTURAL_ELIGIBILITY_REFRESHED`.

V1 is **single-writer**, with no file locking. Each append writes one complete
JSON line plus newline, flushes and fsyncs. A malformed line anywhere, duplicate
event ID or truncated final line fails closed with its line number; there is
no repair/truncation. Earlier events are never rewritten. Multi-stage registration
is visible as separate events, not a database transaction. Gate events contain
the authoritative outcome/status as well as the explicit transition, so replay
does not lose a decision if the final transition append is interrupted.

Current state is replayed from events, configuration and the injected clock.
Campaign statuses are separate; global observation/calibration memory avoids
repeating recently examined markets across campaigns. Outcomes include never/
recently observed, discovery failure/not-evaluable/candidate, confirmation
failure/not-evaluable/confirmed, and structural ineligibility. Calibration
events retain their explicit `PRE_CAMPAIGN_CALIBRATION` classification.

Profile drops are dynamic unless the reason explicitly names `NOT_SPOT`,
`NOT_USDT`, `INACTIVE_OR_DELISTED`, `API_TRADING_UNAVAILABLE` or
`LIMIT_MAKER_UNSUPPORTED`. Unknown/OTHER/manual reasons cannot permanently
blacklist a symbol. An explicit universe refresh with newer eligible capability
evidence can clear an obsolete structural finding, with an audited event; it
does not create a candidate. Ineligible cache evidence remains excluded until
the capabilities are explicitly refreshed/rechecked.

## TTL priors and cache

All defaults below are conservative **unvalidated priors**, persisted with the
campaign. Every command accepts `--now` as ISO-8601 UTC; tests inject it. Default
is the UTC wall clock. No sleeps, daemon, watcher or automatic retry exists.

| Campaign option | Default |
|---|---:|
| `--recent-observation-ttl-hours` | 72 |
| `--dynamic-failure-ttl-hours` | 72 |
| `--warmup-failure-ttl-hours` | 6 |
| `--universe-cache-ttl-hours` | 24 |
| `--history-cache-ttl-days` | 7 |
| `--confirmation-min-gap-hours` | 6 |
| `--min-observation-minutes` | 25 |

TTL intervals are active until, but excluding, their exact expiry. Captures use
their actual end; manual profile/drop actions use their injected observation
registration time. A failed warm-up is not a successful recent observation and
uses its own 6-hour TTL. Dynamic failures expire. Discovery candidates await
explicit confirmation, and confirmed candidates are excluded from discovery.
Each (batch, symbol) has at most one accepted gate evaluation. A discovery
failure may be revisited only through a new eligible batch after TTL expiry;
an old profile/batch cannot be reused to test until a pass appears.
Confirmation failure or insufficient confirmation is never reselected in that
same campaign; a further retest requires an explicit new campaign/research decision.

`market_universe_cache.json`, schema 1, has `universe` and `history` sections.
Universe evidence stores market ID, base/quote, spot/active status, API and
LIMIT_MAKER capability, structural reason, evidence time, source/version and
artifact hash. No spread, volume, depth, volatility or execution outcomes are
stored in this cache. Missing/expired structural evidence requires explicit
refresh; `plan` never calls the exchange.

`refresh-universe` imports a saved object with `generated_at_utc`, `source_id`,
optional `source_version`, CCXT-shaped `markets` (including id/base/quote/spot/
active/info.orderTypes) and `api_symbols`. It reuses the existing `filter_gate0`.
Obtain this snapshot separately with `research.export_discovery_inputs universe`;
the manager still imports it offline and creates no exchange client.

`refresh-history` imports `generated_at_utc`, `source_id`, optional
`source_version`, and `records`: each has `symbol`, `market_id`,
`requested_history_days`, and canonical six-column `candles`. It reuses
`evaluate_market_history`. Only PASS lower-bound evidence is cached, together
with proof candle, requested days, evidence time, source/version and hash.
It is not a listing-date estimate. A 30-day cached PASS cannot satisfy 90 days;
expiry, identity changes or explicit refresh invalidate reuse. Optional campaign
`--min-market-history-days` enables this requirement; no new history threshold
is silently imposed. `--refresh-universe` and `--refresh-history` on their
respective refresh commands bypass hits. Hit/miss counts are reported.

## Public acquisition -> offline discovery workflow

`research.export_discovery_inputs` is a public, read-only evidence producer.
It uses repository-owned `ValidatedMexc`, with its installed CCXT version and
source pins verified by the constructor, `defaultType=spot`,
`enableRateLimit=True`, and no automatic transport retries. The existing runner's
ValidatedMexc/credential/spot/FAIL_STOP checks are reused, with an additional
rate-limit check. No credentials or client configuration are accepted by the CLI;
apiKey, secret, password and uid on an injected client are rejected. The exchange
is closed in `finally`, including acquisition, validation and output failures.

The two commands export evidence only. They do not initialize campaigns, import
cache entries, append registry events, plan batches, rerun the selector, start
captures, invoke R1/R2, place orders or promote candidates. The Discovery Manager
remains offline and owns all TTL/cache decisions. Acquisition is an explicit step
when evidence is missing/expired; no continuous scan or scheduler is added.

`universe` calls `load_markets()` and the existing `fetch_mexc_api_symbols`.
The installed adapter's metadata acquisition is unchanged; any nonspot metadata
remains subject to frozen Gate 0. There are no ticker requests. The artifact has:

```text
artifact_schema_version = 1
generated_at_utc, source_id = validated_mexc_public_universe_v1
source_version = {exporter_version: DISCOVERY_INPUT_EXPORTER_V1, git_head: ...}
git_head, ccxt_version, validated_mexc_adapter, source_pins
markets = {original_symbol: {symbol, id, base, quote, spot, active,
                             info: {orderTypes: [...]}}}
api_symbols = sorted public API-enabled market IDs
```

Symbols and market IDs are never rewritten or inferred from symbol spelling.
Missing spot/active capability stays null; missing/null orderTypes becomes an
empty list, preserving Gate 0 rejection and the current manager input contract.
Arbitrary raw `info`, ticker values, spread, volume and depth are not exported.
API IDs are serialized as a sorted list from the existing acquisition helper's
set; this changes no membership or identity. Missing/malformed identity fails
closed. The terminal summary includes market/API counts, available structural
field counts, output path, SHA-256, generation time and source revision.

`history` requires a saved universe and a positive integer
`--min-market-history-days`; 30 is a campaign choice, never a software default.
Use exactly one of `--prescreen` or `--symbols`. Prescreen mode validates and
uses **every** `prescreen_candidates` row, ordered by rank/symbol, irrespective
of top-N/live-observation cutoffs. Explicit mode preserves the supplied order.
Duplicate symbols, missing universe identities, nonspot history symbols and
malformed artifacts fail closed before requests. The snapshot seeds CCXT's normal
market indexes via `set_markets`, so history requires no new universe acquisition.

One UTC boundary is frozen for the whole history snapshot, to millisecond
precision. Every request uses `market_history_configuration` from that boundary:
1d timeframe, its exact since/endTime/limit=2, exclusive-end handling and
`paginate=False`. Requests are sequential, one per symbol, with no pagination,
retry-until-success, secondary provider or listing-date inference. The existing
selector history helper is unchanged; the exporter's raw primitive mirrors the
same call and returns canonical candles without evaluating a history PASS/FAIL.

The history artifact includes schema/version/source/pin metadata as above,
`reference_time_ms`, the full `request_configuration`, universe path/hash and
prescreen provenance (path/hash, source/format, git head, start/end timestamps),
or explicit symbol provenance. Its `records` contain:

```text
symbol, market_id, requested_history_days
acquisition_status = SUCCESS | UNAVAILABLE
failure_reason = null | diagnostic
candles = [[timestamp_ms, open, high, low, close, volume], ...]
```

Canonical candle order, values and timestamp units are preserved. Transport/rate
limit errors, empty responses or malformed/nonfinite candle rows remain visible
as UNAVAILABLE records with diagnostics and `candles=[]`; no symbol disappears.
Programming errors abort the export. SUCCESS means acquisition succeeded, not
that the history lower bound passed. The current offline `refresh-history`
accepts these additive fields unchanged: it reevaluates candles and never caches
an unavailable row as PASS. The summary reports requested symbols, successes,
unavailable rows, public OHLCV requests, days, path/hash and reference time.

Outputs require an explicit new `.json` path. There is deliberately no `--force`:
existing artifacts, inputs, reports, captures and registry/cache files cannot be
overwritten. Outputs inside the repository's `research/state/` are refused.
JSON uses the existing deterministic UTF-8 strict serializer (no NaN/Infinity).
Publication writes a same-directory temporary file, flushes/fsyncs, then creates
an exclusive atomic hard link to the finished file and removes the temporary
name. This also refuses a file created by another writer after preflight. A
filesystem without hard-link support fails closed; no unsafe overwrite fallback
is used. Write/publish failures clean up the temporary file without publishing a
partial snapshot. Artifacts are evidence, distinct from the manager's cache.

Run these stages explicitly, from the repository root. The following PowerShell
example assumes an already initialized campaign with 30-day history enabled.
Keep the selector configuration and research settings chosen for that campaign;
the exporter does not choose thresholds.

```powershell
# A. Run the normal selector separately and save its complete prescreen.
python -B -m research.run_pair_selection `
  --selector-config research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json `
  --output research/outputs/pair_selection_v1/discovery_source_20261006.json

# B. Export broad structural evidence once when an explicit refresh is needed.
python -B -m research.export_discovery_inputs universe `
  --output research/outputs/discovery_inputs/universe_20261006.json

# C. Import evidence; TTL decisions belong to the manager.
python -B -m research.discovery_manager refresh-universe `
  --campaign-id mexc_spot_discovery_2026_10_v1 `
  --input research/outputs/discovery_inputs/universe_20261006.json

# D. Query daily history only for the full cheap-prescreen cohort.
python -B -m research.export_discovery_inputs history `
  --prescreen research/outputs/pair_selection_v1/discovery_source_20261006.json `
  --universe-snapshot research/outputs/discovery_inputs/universe_20261006.json `
  --min-market-history-days 30 `
  --output research/outputs/discovery_inputs/history_20261006.json

# E. Reevaluate the saved candle evidence offline.
python -B -m research.discovery_manager refresh-history `
  --campaign-id mexc_spot_discovery_2026_10_v1 `
  --input research/outputs/discovery_inputs/history_20261006.json

# F. Plan the next unseen batch offline; no capture is launched.
python -B -m research.discovery_manager plan `
  --campaign-id mexc_spot_discovery_2026_10_v1 `
  --prescreen research/outputs/pair_selection_v1/discovery_source_20261006.json `
  --batch-size 5 --output research/outputs/discovery_inputs/batch_20261006.json
```

Exporter commands optionally accept `--now ISO_8601_UTC` for a reproducible
reference boundary. A small explicit history acquisition can instead use
`--symbols DOT/USDT NMR/USDT` together with the same universe, days and output
arguments. Never combine that option with `--prescreen`. No cache/reuse logic
is duplicated in the exporter; choose new output filenames for new evidence.

## Frozen DISCOVERY_GATE_V1

The campaign's first event persists the full gate, formulas, field paths, reference
cell, externally supplied capital, TTLs, intended duration and minimum duration.
An incompatible code/configuration version fails explicitly; historical rules
are never inferred from changed current code. Thresholds cannot be tuned within
the campaign. A revision requires a new gate version and campaign.

Reference cell: CONTINUOUS, distance 3 bps, rearm 500 ms, `requote_latency_ms=250`
(DECISION_HOLDOFF). No alternative cell can rescue it. Capital must match the
campaign, equally in discovery and confirmation; mismatch is a rejected
registration, excluded from completed-window counts.

Required criteria:

- A: COMPLETE validated schema-2 FAIL_STOP capture, no fatal integrity/loss
  failure, successful R2 report and matching provenance/capital.
- B: at least 10 valid post-fill samples on **each** BID/ASK at **both** 1s/5s;
  `inventory.observation_monotonic_ms >= min_observation_minutes * 60000`.
- C: each side's median at each horizon >= `-min(spread_p50_bps / 4, 3)`.
  Capping by distance retains spread/4 for spreads <=12 bps and prevents wider
  spreads from granting more adverse-selection tolerance than the reference
  entry distance. Thus spread20/median-4 fails; spread10/-2.4 passes and -2.6 fails.
- D: each negative post-fill ratio at each horizon <=0.50.
- E: both existing `touch_supported_fill_ratio` values >=0.25; inside-spread
  fills are never reclassified as displayed-touch evidence.
- F: `inventory.ask_released_base / inventory.bid_acquired_base >=0.25`;
  zero denominator is NOT_EVALUABLE. This uses all actual releases, not only
  completed-ASK release metrics, and is not P&L or matched cycles.
- G: `inventory.bid_blocked_observation_fraction <=0.75`.

Sample/median/negative-ratio fields come from `sides[side].ALL`; medians use
`post_fill_move_{1,5}s_bps.p50`. Any absent/None/invalid required value means
NOT_EVALUABLE, even if another available criterion fails; insufficient evidence
never becomes PASS or FAIL. Exact values and reason codes are retained.

The capture summary has no suitable spread statistic. Existing R2
`trade_location_distribution[symbol].time_weighted_quoted_spread_bps.p50`
uses unlimited holding gaps, unlike the current selector's 1-second gap filter.
The single additive R2 field `window_spread_p50_bps` therefore stores its
`definition` and per-symbol `values`. It reuses the selector's `spread_bps` and
`time_weighted_percentile(samples, 0.5, 1.0)`: receive-wall-clock seconds,
hold each valid book to the next book/validity event, omit invalid/missing values,
nonpositive intervals, gaps >1s, and the terminal sample without duration.
It uses only that validated capture, never prescreen spread. Older fields,
fills, journal rows and reason strings are unchanged. Missing/mismatched spread
definition makes C NOT_EVALUABLE. Wall/monotonic clocks are not converted.

All gate thresholds are exploratory/unvalidated. Ten samples is a very low
floor, with no significance claim or automatic p-value correction. Slow pairs
often cannot meet it in 30 minutes; this design favors high-print-rate markets.
Independent confirmation supplies the next evidence check, not statistical
proof of edge.

## Confirmation and calibration

Only an explicit discovered candidate can be planned in CONFIRMATION. Use the
saved discovery prescreen artifact if a newer dynamic prescreen omits that
candidate; current prescreen spread must not be used to tune the confirmation gate.
Supply the explicit candidate symbol and the same gate and capital, with
a different session/capture, non-overlapping intervals,
and start >= discovery end + configured gap (default 6h). The manager obtains
intervals from SHA-verified raw SESSION_START/SESSION_END wall clocks. The gap
is a prior intended to reduce dependence between adjacent market regimes, not
a proof of statistical independence. Rejections (`SAME_CAPTURE`,
`OVERLAPPING_WINDOW`, `CONFIRMATION_GAP_TOO_SHORT`) are recorded without counting
a completed confirmation. An independent pass confirms; an evaluable failure
or insufficient evidence is recorded, with no retry until success.

The CT/CRV/ZRO/DOT/INJ/NMR/ASTER windows already seen on 2026-10-06 informed
the gate and are not out-of-sample validation. `register-calibration` explicitly
records historical session/interval/source evidence; no automatic import or
candidate promotion occurs. Calibration has its own count and recent TTL;
attempting to reuse its session for promotion is rejected.

## Multiple-testing and funnel counters

Both campaign-local and global counts are reported. Definitions:

- considered: distinct symbols in complete prescreen artifacts used by plans;
  each plan additionally records structural-universe and prescreen-eligible sizes.
- planned/profiled/observed: distinct symbols selected, explicitly profile-
  attempted, or having a validated capture registered, respectively.
- `symbols_dropped_after_profile`: drop-event count; additionally report distinct
  dropped symbols and total profile attempts, so repeated attempts stay visible.
- discovery/confirmation windows completed: one gate evaluation per
  (symbol, session). Failed and NOT_EVALUABLE windows remain in history/counts.
  A multi-symbol capture counts one window per symbol; session IDs allow capture
  counts to be derived. Evaluable includes PASS/FAIL, excludes NOT_EVALUABLE.
- candidates found: unique candidate symbols per campaign (global sums distinct
  campaign/symbol findings); compare against the corresponding campaign's tested
  denominator. These are historical findings, while current statuses show later
  confirmation failures. Observed durations are retained for each evaluation.
- calibration windows: separate, excluded from campaign tested/candidate counters.

Unresolved profiles explicitly expose the profile-to-capture/drop selection
filter. Keep the entire funnel when describing "one candidate among N tested";
never report only the successful market. No p-value correction is claimed.

## CLI examples

Run from the repository root. Every example can add `--state-dir TEMP_OR_LOCAL`
and `--now 2026-10-06T12:00:00Z`; production state stays local and ignored.

```text
python -B -m research.discovery_manager init-campaign --campaign-id mexc_spot_discovery_2026_10_v1 --capital-budget-usdt 30
python -B -m research.discovery_manager refresh-universe --campaign-id mexc_spot_discovery_2026_10_v1 --input saved_universe.json --refresh-universe
python -B -m research.discovery_manager refresh-history --campaign-id mexc_spot_discovery_2026_10_v1 --input saved_history.json --refresh-history
python -B -m research.discovery_manager plan --campaign-id mexc_spot_discovery_2026_10_v1 --prescreen pair_selection.json --batch-size 5 --output discovery_batch.json --output-md discovery_batch.md
python -B -m research.discovery_manager register-profile --campaign-id mexc_spot_discovery_2026_10_v1 --batch-id BATCH_ID --symbol AAA/USDT --profile-artifact profile.json
python -B -m research.discovery_manager register-profile --campaign-id mexc_spot_discovery_2026_10_v1 --batch-id BATCH_ID --symbol AAA/USDT --drop-reason PROFILE_FLOW_TOO_LOW --note "manual drop after profile"
python -B -m research.discovery_manager register-r2 --campaign-id mexc_spot_discovery_2026_10_v1 --batch-id BATCH_ID --symbol AAA/USDT --report r2.json --summary capture.summary.json
python -B -m research.discovery_manager plan --campaign-id mexc_spot_discovery_2026_10_v1 --mode CONFIRMATION --symbols AAA/USDT --prescreen current_pair_selection.json --batch-size 1 --output confirmation_batch.json
python -B -m research.discovery_manager register-calibration --campaign-id mexc_spot_discovery_2026_10_v1 --symbol DOT/USDT --session-id HISTORICAL_SESSION --capture-start 2026-10-06T08:00:00Z --capture-end 2026-10-06T08:30:00Z --artifact historical_summary.json
python -B -m research.discovery_manager status --campaign-id mexc_spot_discovery_2026_10_v1 --output discovery_status.json --output-md discovery_status.md
python -B -m research.benchmark_discovery_manager
```

For confirmation profile/result registrations also supply `--mode CONFIRMATION`.
`--raw-capture` can relocate the original raw artifact while retaining its hash;
otherwise use the existing R2 metadata input path. Registration errors fail
closed; rejected windows exit 2 while preserving their rejection event.
State/cache files are local data, never committed. Tests use temporary directories
and fixed clocks and never read/write real `research/state/` or use the network.

Synthetic benchmark uses 1500 eligible markets and 501 events, measures registry
load/replay, batch planning and allocation peak, and selects the next five after
500 recent observations. Fixture/cache construction is outside the measured
memory region. It measures no exchange latency; results depend on the host.

One Windows/Python 3.14.7 measurement: registry load 21.1 ms, replay 10.9 ms,
batch plan 41.2 ms, peak measured allocations 3.36 MiB. All 500 recently profiled
markets were skipped, with S0500–S0504 selected and 995 batch-limit skips.
