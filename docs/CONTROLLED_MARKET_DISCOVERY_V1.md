# Controlled Market Discovery Manager v1 — revision 2

This is an offline planning and evidence registry above the existing selector.
It neither captures data nor invokes R1/R2, places orders, chooses the best R2
cell, schedules work, ranks P&L, or promotes a market to live trading. Its highest
status is `CONFIRMED_CANDIDATE`, which still requires human research review and
does not establish edge, profitability or approval for capital.

## Workflow and explicit inputs

1. Create a named campaign before collecting its evidence; reuse existing campaigns.
2. Export/import a fresh public structural universe.
3. Run `research.run_pair_selection --prescreen-only` with the campaign's frozen
   economic parameters. Export/import history for the **full** prescreen cohort.
4. Save the registry-aware deterministic DISCOVERY plan.
5. Read exactly `plan.selected_symbols`; collect the existing validated public
   capture for those symbols, then run the frozen R2 analyzer offline.
6. Register each planned symbol's R2 report and matching summary. The manager hashes the artifacts
   and streams the raw capture to verify its existing SHA-256 and session boundary
   identity; it does not reconstruct R2 fills/economics.
7. A passing discovery creates a hypothesis: `DISCOVERY_CANDIDATE`. Explicitly
   select it in CONFIRMATION and repeat the direct capture evidence workflow.

Protocol revision: the accidental ordering was
`prescreen -> raw-top-N live profile -> manager plan`. The controlled ordering is
`public universe -> prescreen-only -> history/cache -> registry-aware plan ->
validated capture -> R2 -> DISCOVERY_GATE_V1`. Live profiling was removed because
it adds a redundant decision layer, would need another frozen promotion rule,
and adds selection/leakage risk. R2 and the gate already evaluate the expensive
evidence. There is no profile-to-capture gate, live ranking threshold or planned
profile runner. Batch size remains an explicit CLI argument. The next clean run
uses three symbols because validated capture has been exercised on three.

`--prescreen-only` uses only the validated public adapter, markets/API IDs,
tickers, Gate 0, budget compatibility and the existing economic prescreen, then
closes the exchange. It never warms streams, observes profiles, calculates
markouts, calls `select_pairs` or selects raw top-N live membership. The format
remains `pair_selector_live_runner_v1`, with `execution_mode=PRESCREEN_ONLY` and
successful `status=PRESCREEN_COMPLETE`, including an empty cohort. Full candidate
count reconciles with all ordered rows. Live symbols/profiles/results are empty;
live/profile/selector counts and sampling attempts are zero. Legacy duration,
sample interval, selector config and live-count options remain accepted; duration
and live cutoffs do not govern this mode. Optional selector history acquisition
is not applicable; use the full-cohort exporter instead. Existing CLI defaults
and invocations without the flag retain their behavior. Operational parameters
remain budget=10, volume>=500000, spread 8..25 bps and depth participation
0.06666666666666667 (required depth=150), explicitly supplied below.

The saved plan is immutable. Low/no activity or acquisition failure never
substitutes an unplanned symbol; insufficient evidence can be NOT_EVALUABLE.
Capture scheduling remains explicit: use the manual component flow or the
one-batch runner below. Neither path schedules another batch.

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
`REGISTRATION_REJECTED`, `STRUCTURAL_ELIGIBILITY_REFRESHED`, `RUN_VOIDED`,
`ACQUISITION_FAILED`.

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

Run the explicit PowerShell workflow below: fresh universe export/import,
prescreen-only, full-cohort history export/import, then the saved plan. Keep the
selector configuration and research settings chosen for the campaign; the
exporter does not choose thresholds.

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

## Plan-first guard and voided-run audit

Both DISCOVERY and CONFIRMATION require the unique matching BATCH_PLANNED event.
The symbol/mode must belong to its saved selection. Ambiguous batch events fail
closed. The raw SHA-verified SESSION_START wall clock must satisfy
`capture_start >= BATCH_PLANNED.recorded_at_utc`; equality is allowed, one
millisecond earlier is rejected as OBSERVED_BEFORE_PLAN. The rejection appends
only REGISTRATION_REJECTED, preserves status and test/capture/candidate counts,
and exits 2. No filename, mtime or report-generation time authorizes capture.
Confirmation still requires a candidate, independent session, no overlap and the
unchanged minimum gap. A prior SYMBOL_PROFILED event is no longer required for
R2 registration in either mode; legacy explicit dropped profiles remain blocked
within their named batch. No replacement profile performance threshold exists.

`register-void --artifact ... --reason OBSERVED_BEFORE_PLAN` records one
RUN_VOIDED event for a known Pair Selector artifact. It derives exact byte
SHA-256 (`details.void_run_id`), resolved source path, source format/git revision,
aware `metadata.utc_start/utc_end` and **only** `live_observation_symbols`.
Missing/unknown format, interval or authoritative symbols fail closed. There is
no invented validated-capture session/window ID and no fabricated gate outcome
or candidate/failure status. The common capture_start/capture_end fields store
the source run's observation interval, explicitly documented in event details;
the event is not a CAPTURE_REGISTERED. Result is EXCLUDED_FROM_CAMPAIGN_TESTS.

Replay expands the one event's exposed-symbol list lazily and applies the normal
global recent-observation TTL from **observation end**, never registration time.
Non-exposed prescreen rows are unaffected. Newer observations cannot be replaced
by an older void registered later. After the TTL expires, normal deterministic
eligibility/order resumes; the audit does not create a permanent blacklist.
`voided_runs_registered` counts each artifact once; `distinct_voided_symbols`
counts its distinct exposed symbols, separately for campaign/global scopes.
Existing discovery/confirmation completed/evaluable/candidate, validated-capture,
profile and calibration counters are unaffected. Duplicate artifact hashes
(including renamed copies or another campaign in the same registry) fail before
append. Registry validation also detects duplicated/malformed void state.
Existing registries without these additive events remain readable unchanged.

The diagnostic `selector_batch1/pair_selection.json` remains valid measurement
and audit evidence but cannot count as a clean campaign test. It is RUN_VOIDED,
not PRE_CAMPAIGN_CALIBRATION. The campaign creation, nine calibration records
and previously accepted batch remain intact. An optional VOID_NOTICE.txt may
explain the timestamp/reason/hash/exposed symbols beside the artifact, but the
append-only registry is authoritative; correctness does not depend on a sidecar.

## Pre-window acquisition failure accounting

`register-acquisition-failure` records one ACQUISITION_FAILED audit event for a
planned validated-capture attempt that never obtained an evaluable receive
window. V1 supports only zero `receive_window_seconds`, a non-COMPLETE summary,
CAPTURE_ERROR with the authoritative seed/two-push integrity timeout, FAIL_STOP
policies, and at least one non-ACTIVE final state. A positive receive window,
another error or all-ACTIVE/unattributable final states returns an explicit
`unsupported acquisition failure shape` rejection. It never retries, increases
startup timeouts, changes capture/recorder/supervisor semantics, substitutes a
planned symbol, runs R2 or applies a gate to the failed raw.

Both `--summary` and `--raw-capture` are required. The named campaign and unique
BATCH_PLANNED must exist; the complete canonical summary symbol set must equal
that batch's selected set, including exact non-ASCII strings. Attribution remains
bound to that supplied batch ID even after another plan. The command verifies
MEXC_VALIDATED_CAPTURE_V1/schema 2, summary output paths against supplied files,
pinned CCXT/adapter provenance and the five unchanged capture producer source
hashes. Relative summary paths resolve from the repository working directory.
It hashes the exact summary and streams raw bytes, parsing only SESSION_START
and SESSION_END, to verify session, schema, raw symbol/adapter/policy provenance
and authoritative wall-clock boundaries. No middle receive record is analyzed.
The raw start must be at/after that batch's recorded time; equality is accepted.
Future ends and ambiguous/mismatched identities fail closed.

The event stores summary/raw paths and SHA-256, actual session/window identity,
capture start/end, batch ID and planning time, STARTUP_INTEGRITY_TIMEOUT,
final_states, bootstrap_requests, elapsed/requested/receive duration, original
producer provenance and the mechanically derived failing/healthy symbol lists.
Only state != ACTIVE is failing; ACTIVE co-batch symbols receive no failure
status, observation timestamp or TTL from this event. `recorded_levels` is kept
as a count: zero means no book recorded, not an empty/zero-depth book.
`depth_evidence=null` and empty metrics preserve unavailable depth semantics.

Replay creates a dedicated `acquisition_failure` timestamp only for failing
symbols. Its TTL reads the existing `warmup_failure_ttl_hours` (default 6h), from
raw capture end, rather than registration time. This is the same short category
of "did not reach an evaluable state": activity depends on the time of day and
does not prove the pair is bad. Neither `dynamic_failure` (normally 72h),
`warmup_failure`, nor the profile warmup exception is reused. While active, a
DISCOVERY plan skips that symbol with ACQUISITION_FAILURE_TTL_ACTIVE. After
expiry, ordinary deterministic eligibility resumes. Healthy symbols remain
eligible for the next explicit plan, subject to their pre-existing state.
Acquisition memory is shared across campaigns, like existing observation memory;
campaign-specific candidate statuses remain unchanged. Legacy registries with no
acquisition events retain their exact replay shape and state semantics.

Separate campaign/global counters are `acquisition_attempts_failed` (one per
accepted event) and `distinct_acquisition_failed_symbols` (only distinct failing
symbols). Discovery/confirmation completed/evaluable counts, validated capture
windows, candidates and all other existing counters remain unchanged. There is
no GATE_EVALUATED or candidate promotion, including no confirmed candidate.
Duplicate summary SHA-256 is rejected globally within the registry, including an
identical copied summary; append/load validation also protects duplicate audit
history. For **this command**, verification failures return REJECTED with
REGISTRATION_REJECTED and an explicit message, exit 2, and append **nothing**.
This differs deliberately from register-r2's existing rejection audit behavior.
`register-r2` additionally rejects a summary whose status is not COMPLETE or
whose receive window is explicitly zero, before any capture/gate registration.
Older COMPLETE summaries without that additive receive-duration field remain
compatible; existing other reason strings and economics are unchanged.

### Register the real failed startup attempt explicitly

The existing failed attempt had 龙虾/USDT and CASHCAT/USDT ACTIVE and ZANO/USDT
BOOTSTRAPPING with lineage 0. The summary's receive window is zero, elapsed time
about 93.5 seconds and requested duration 1800 seconds. Only ZANO receives the
short acquisition TTL. The failure is bound to batch
96a9de56f8145c8df27cb8930a436119d81a72de1ca011d43436f117e6035562.
Installation does not execute this operation or change actual state/artifacts.
Run from the repository root and do not use `--now` for real registrations:

```powershell
Set-Location -LiteralPath 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
python -B -m research.discovery_manager register-acquisition-failure `
    --state-dir research/outputs/mexc_spot_discovery_20261006_v1/state `
    --campaign-id mexc_spot_discovery_20261006_v1 `
    --batch-id 96a9de56f8145c8df27cb8930a436119d81a72de1ca011d43436f117e6035562 `
    --summary research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.summary.json `
    --raw-capture research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.raw.jsonl
if ($LASTEXITCODE -ne 0) { throw 'Acquisition-failure registration rejected; read its explicit message' }
python -B -m research.discovery_manager status `
    --state-dir research/outputs/mexc_spot_discovery_20261006_v1/state `
    --campaign-id mexc_spot_discovery_20261006_v1
```

## Exact PowerShell operations for the existing campaign

These are explicit operations to run after installing the change. Installation
does not execute them, alter campaign state or launch network acquisition.
Run A/B once to audit the diagnostic, then C–H for the first **clean** batch.
The already accepted discovery_batch_001.json is preserved; use a fresh
discovery_batch_002 filename for the clean plan. No campaign reinitialization.
The helper stops on every failed command, so a failed stage cannot launch capture.

```powershell
Set-Location -LiteralPath 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$campaign = 'mexc_spot_discovery_20261006_v1'
$state = 'research/outputs/mexc_spot_discovery_20261006_v1/state'
$diagnostic = 'research/outputs/mexc_spot_discovery_20261006_v1/selector_batch1/pair_selection.json'
function Invoke-Research {
    & python -B @args
    if ($LASTEXITCODE -ne 0) { throw "Research command failed with exit code $LASTEXITCODE" }
}

# A. Append the audit once; derives all five live-exposed symbols from the file.
Invoke-Research -m research.discovery_manager register-void `
    --state-dir $state --campaign-id $campaign `
    --artifact $diagnostic --reason OBSERVED_BEFORE_PLAN

# B. Review separate void counts and existing campaign/calibration history.
Invoke-Research -m research.discovery_manager status `
    --state-dir $state --campaign-id $campaign

# New evidence paths; preserve the diagnostic and the previously accepted batch.
$runTag = [DateTime]::UtcNow.ToString('yyyyMMdd_HHmmss_fff') + '_' + [Guid]::NewGuid().ToString('N').Substring(0,8)
$cleanDir = "research/outputs/mexc_spot_discovery_20261006_v1/clean_$runTag"
$universe = "$cleanDir/universe.json"
$prescreen = "$cleanDir/prescreen_only.json"
$history = "$cleanDir/history.json"
$batchPath = "$cleanDir/discovery_batch_002.json"
$raw = "$cleanDir/capture.raw.jsonl"
$captureSummary = "$cleanDir/capture.summary.json"
$r2 = "$cleanDir/r2.json"
$selectorConfig = 'research/outputs/pair_selection_v1/20261006_001138/selector_config.json'
if ((Get-FileHash -LiteralPath $selectorConfig -Algorithm SHA256).Hash -ne `
    '33404EECBB6A734F4C4F74865F5E2FCCAB8AA89AF25781BE899DFB97F14F6305') {
    throw 'The selected diagnostic configuration has changed; review before acquisition'
}
if (Test-Path -LiteralPath $cleanDir) { throw 'Choose a new clean evidence directory' }

# C. Fresh public structural universe, then explicit offline cache import.
Invoke-Research -m research.export_discovery_inputs universe --output $universe
Invoke-Research -m research.discovery_manager refresh-universe `
    --state-dir $state --campaign-id $campaign --input $universe --refresh-universe

# D. Full cheap economic prescreen; the legacy live-count options do not truncate it.
Invoke-Research -m research.run_pair_selection --prescreen-only `
    --selector-config $selectorConfig --budget 10 `
    --min-quote-volume 500000 --min-spread-bps 8 --max-spread-bps 25 `
    --max-depth-participation-ratio 0.06666666666666667 `
    --prescreen-count 20 --live-candidate-count 5 --output $prescreen

# E. History for every prescreen row, then offline proof/cache import.
Invoke-Research -m research.export_discovery_inputs history `
    --universe-snapshot $universe --prescreen $prescreen `
    --min-market-history-days 30 --output $history
Invoke-Research -m research.discovery_manager refresh-history `
    --state-dir $state --campaign-id $campaign --input $history --refresh-history

# F. Explicit immutable plan; three is an operational choice, not a software constant.
Invoke-Research -m research.discovery_manager plan `
    --state-dir $state --campaign-id $campaign --prescreen $prescreen `
    --batch-size 3 --output $batchPath --output-md "$cleanDir/discovery_batch_002.md"

# G. Read exactly the saved symbols; never retype or substitute names.
$cleanPlan = Get-Content -LiteralPath $batchPath -Raw | ConvertFrom-Json
$symbols = @($cleanPlan.selected_symbols)
if ($cleanPlan.campaign_id -ne $campaign -or $cleanPlan.mode -ne 'DISCOVERY' -or `
    $symbols.Count -ne 3 -or @($symbols | Select-Object -Unique).Count -ne 3 -or `
    @($symbols | Where-Object { $_ -isnot [string] -or [string]::IsNullOrWhiteSpace($_) }).Count -ne 0) {
    throw 'Review the saved plan: this operational run requires exactly three planned symbols'
}
$symbols

# H. Existing validated public capture, started after the plan, for exactly those symbols.
$captureArgs = @('-m', 'research.run_mexc_validated_capture', '--symbols') + $symbols + @(
    '--duration-seconds', '1800', '--recovery-policy', 'FAIL_STOP',
    '--transport-recovery-policy', 'FAIL_STOP', '--output', $raw)
Invoke-Research @captureArgs

# I. Frozen offline R2 full grid, same campaign capital; the gate reads its reference cell.
$r2Args = @('-m', 'research.analyze_quote_distance_fill_proxy_v2_r2',
    '--input', $raw, '--summary', $captureSummary, '--symbols') + $symbols + @(
    '--capital-budget-usdt', '30', '--journal-mode', 'fills',
    '--output-json', $r2, '--output-md', "$cleanDir/r2.md",
    '--output-ledger-jsonl', "$cleanDir/r2.ledger.jsonl")
Invoke-Research @r2Args

# J. Explicitly register each planned symbol; the unchanged gate evaluates each.
foreach ($symbol in $symbols) {
    Invoke-Research -m research.discovery_manager register-r2 `
        --state-dir $state --campaign-id $campaign --batch-id $cleanPlan.batch_id `
        --symbol $symbol --report $r2 --summary $captureSummary --raw-capture $raw
}
Invoke-Research -m research.discovery_manager status `
    --state-dir $state --campaign-id $campaign
```

A duplicate void audit intentionally exits with a clear error and appends
nothing. If A was already completed, resume at B rather than repeating A.
If fewer than three eligible symbols are planned, inspect the saved skips; the
operational count check stops before capture and never fills gaps by hand.
Do not use `--now` in real acquisition/registration; it is for fixed-clock tests.

## Resumable one-batch orchestration

`python -B -m research.run_discovery_batch` orchestrates exactly one DISCOVERY
batch. It calls the existing CLIs using argv lists and no shell. The manager
remains offline; the runner adds no filter, live profile, scoring, substitution,
scheduler, daemon, next batch, confirmation, overlap or capacity test. Tests
inject the executor and clock; its CLI has no `--now` option.

The campaign must already exist uniquely and pass the current persisted
gate/config verification. History days and intended capture duration must match
that campaign. Defaults mirror the established operational settings (batch 3,
prescreen budget 10, quote volume 500000, spread 8..25 bps, depth participation
0.06666666666666667, history 30 days, capture 1800 seconds). Every supplied value
and accepted nonbinding prescreen default is saved; batch size is operational
and configurable. Sizes above the only exercised capture size (3) issue a
nonblocking warning, without a capacity claim.

The stages are public universe export, offline universe import, PRESCREEN_ONLY,
full-cohort history export including unavailable rows, offline history import,
one immutable DISCOVERY plan, exact planned-symbol FAIL_STOP validated capture
(100 bps, 5000 levels/side, unchanged startup timeout), capture classification,
full frozen-grid R2 with campaign capital and fills journal, per-symbol R2
registration, final status, and `batch_run_summary.json`. The runner does not
pass narrowed axes or tick sizes. The manual component flow remains available.
The PC must stay awake during capture; this is an explicit foreground operation.

### Manifest and resume contract

`batch_run_manifest.json` is operational state, schema 1 / format
ONE_BATCH_DISCOVERY_RUN_V1. It contains a run ID, campaign/state/output identity,
runner Git HEAD, selector config path/hash, complete parameters/configuration,
capture settings and producer hashes, warnings, the twelve stage states with
UTC start/completion times, argv and diagnostics, artifact paths/SHA-256,
immutable batch ID/selected symbols, capture session/outcome, acquisition audit,
per-symbol NONE/COMPLETE registration states and authoritative gate results,
final statuses, research outcome, failure diagnostics, registry prefix/cache
checkpoints and a manifest checksum. Stage states are PENDING, STARTED, COMPLETE,
SKIPPED or FAILED; these are operational checkpoints, not research statuses.

Invoke the same command with the **same output directory and parameters** to
resume. A new run needs a new/unused directory; a used directory without a valid
matching manifest is refused. The runner verifies manifest checksum, every saved
artifact's bytes, campaign/config, registry prefix/cache and the five current
capture producer hashes before reuse. It never overwrites evidence or repairs
disagreements. Valid completed producer output can be reconciled after an
interruption before its checkpoint, including the saved plan, COMPLETE capture,
atomically published R2 and a fully appended registration. No second plan or
second COMPLETE capture is created. An interrupted plan append without its
saved artifact, interrupted cache import with an unmatched checkpoint, malformed
state or manual changes fail closed for operator review. These uncertain
mutation boundaries are deliberately not replayed blindly.

Before **any** subsequent registry mutation, all selected symbols are reconciled
against their exact campaign/batch: NONE means no events, COMPLETE requires
exactly CAPTURE_REGISTERED, R2_RESULT_REGISTERED, GATE_EVALUATED,
STATUS_TRANSITION in order with matching sources/session/outcome; anything
partial or inconsistent stops the whole run before another append. COMPLETE
symbols are skipped, including a four-event append that finished before its
manifest checkpoint. Any REJECTED registration stops with a nonzero exit.
Candidates are reported as awaiting_confirmation; no confirmation is planned.

An O_EXCL `.discovery_batch.lock` in the state directory is held throughout the
run and released by its owner on normal exit/exception. Another runner fails
immediately. A killed owner leaves a stale lock; it is never auto-removed.
The operator must verify that its process has stopped before manually removing
only that lock. Existing direct manager commands do not honor the runner lock:
do not run them concurrently against this state. Their manual mutations are
detected by checkpoints and require review. Do not edit the five capture source
files during a run; register failures before touching them. The guard covers
validated_mexc.py, book_integrity.py, mexc_stream_supervisor.py,
validated_market_recorder.py and run_mexc_validated_capture.py.

### R2 publication and capture outcomes

R2 writes only into the fixed runner-owned `r2.partial/` child of the output
directory. After success the runner verifies the full grid, metadata/capital,
capture identities, fills ledger/count/hash, UTF-8 Markdown and profile identity
and sizes, then atomically renames the **whole directory** to `r2/`. Thus all
four final files become visible together. Published files are never overwritten.
An owned leftover `r2.partial/` on explicit resume is scratch, discarded and
recomputed; symlinks or paths resolving outside that child are refused. No
capture/prescreen/history/registry evidence is deleted. A completed atomic rename
before its checkpoint is verified and reused.

R2 embeds its absolute producer ledger path. To keep its output bytes intact,
that historical `r2.partial/...` string is retained and recorded as
`r2_producer_ledger_path`; the manifest's `artifacts.r2_ledger` is the authoritative
published path/hash in `r2/`. No report or economic field is rewritten to relocate
it. Profiling remains aggregate, low overhead and without tracemalloc.

Normal exit 0 outcomes are BATCH_REGISTERED, ACQUISITION_FAILURE_REGISTERED,
NO_ELIGIBLE_SYMBOLS. A pre-window authoritative seed/two-push startup timeout is
submitted to the existing `register-acquisition-failure` with the exact batch,
summary and raw. Only the manager determines failing symbols and their TTL;
the runner then stops normally, with no R2, rerun, replacement or second plan.
Other non-COMPLETE failures, an unattributable/rejected startup failure, missing
summary or a killed/interrupted capture record CAPTURE_FAILED_UNSUPPORTED or
CAPTURE_INTERRUPTED and exit nonzero. Resuming that directory cannot restart
capture. Review the preserved evidence, then manually start a fresh directory
and new plan; never overwrite the failed run. Other contract, provenance, lock,
registry, publication or unexpected failures also exit nonzero.

An empty saved selection stops before capture/R2/registration, with no further
registry mutation. The final summary records prescreen/history cohort counts,
capture elapsed/receive window and recorder loss/backlog/bootstrap fields,
R2/profile identities, per-symbol gate outcomes/statuses/reasons, campaign
counters, awaiting confirmation and research outcome. Unavailable capture fields
are null. Its interpretation remains exploratory/unvalidated: candidate != edge;
confirmed candidate != permission to trade.

### PowerShell: one new run, same-run resume and inspection

```powershell
# A. Explicitly start one batch. Run once; save this directory and argument list.
Set-Location -LiteralPath 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$campaign = 'mexc_spot_discovery_20261006_v1'
$state = "research/outputs/$campaign/state"
$selectorConfig = 'research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json'
$runDir = "research/outputs/$campaign/one_batch_$(Get-Date -Format 'yyyyMMdd_HHmmss')_$([guid]::NewGuid().ToString('N').Substring(0,8))"
$batchArgs = @('--state-dir', $state, '--campaign-id', $campaign,
    '--selector-config', $selectorConfig, '--output-dir', $runDir,
    '--batch-size', '3', '--budget', '10', '--min-quote-volume', '500000',
    '--min-spread-bps', '8', '--max-spread-bps', '25',
    '--max-depth-participation-ratio', '0.06666666666666667',
    '--min-market-history-days', '30', '--capture-duration-seconds', '1800')
$runDir
python -B -m research.run_discovery_batch @batchArgs
if ($LASTEXITCODE -ne 0) { throw "Batch stopped; review $runDir/batch_run_manifest.json" }

# B. Explicit resume: reuse the SAME saved $batchArgs/$runDir; do not rerun A's
# directory-generation line. In another console reconstruct these same arguments.
python -B -m research.run_discovery_batch @batchArgs
if ($LASTEXITCODE -ne 0) { throw "Resume stopped; review $runDir/batch_run_manifest.json" }

# C. Inspect the normal final summary and, when needed, failure diagnostics.
Get-Content -LiteralPath "$runDir/batch_run_summary.json" -Raw -Encoding UTF8 | ConvertFrom-Json
Get-Content -LiteralPath "$runDir/batch_run_manifest.json" -Raw -Encoding UTF8 | ConvertFrom-Json
```

```powershell
# D. Optional offline profile of the existing valid capture; no network capture
# and no overwrite of its registered R2 outputs. Full grid via canonical defaults.
Set-Location -LiteralPath 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$captureDir = 'research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d'
$validSummary = Get-Content -LiteralPath "$captureDir/capture.summary.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$validSymbols = @($validSummary.symbols)
$profileDir = "research/outputs/mexc_spot_discovery_20261006_v1/r2_profile_$([guid]::NewGuid().ToString('N'))"
$profileArgs = @('--input', "$captureDir/capture.raw.jsonl", '--summary', "$captureDir/capture.summary.json",
    '--symbols') + $validSymbols + @('--capital-budget-usdt', '30', '--journal-mode', 'fills',
    '--output-json', "$profileDir/r2.json", '--output-md', "$profileDir/r2.md",
    '--output-ledger-jsonl', "$profileDir/r2.ledger.jsonl", '--profile-json', "$profileDir/r2.profile.json")
python -B -m research.analyze_quote_distance_fill_proxy_v2_r2 @profileArgs
if ($LASTEXITCODE -ne 0) { throw 'Offline profile failed; preserve and inspect its scratch directory' }
Get-Content -LiteralPath "$profileDir/r2.profile.json" -Raw -Encoding UTF8 | ConvertFrom-Json
```

## Optional aggregate R2 profiling

Add `--profile-json NEW_PATH` to the existing R2 CLI to measure its unchanged
full-grid analysis. The profile is separate; JSON, Markdown and ledger bytes
are identical with/without profiling at the same output paths. No tracing,
optimization, per-symbol runtime estimates, alternate economics or grid reduction
is performed. The corrected manual step I uses the canonical CLI axis defaults;
the earlier single-cell arguments were invalid because AnalyzerConfig requires
the full distances/rearm/decision-holdoff axes. The gate still reads only its
frozen reference cell (3 bps, 500 ms rearm, 250 ms decision holdoff).

Profile schema `R2_AGGREGATE_PROFILE_V1` measures elapsed wall and process CPU
time, capture load/validation and analysis/output wall phases, raw byte size,
all raw records and loaded analysis events, symbols, grid sizes, scenario count,
fills, persisted journal rows, output byte sizes, journal mode, Python/platform.
Scenarios = sum over symbols of (one CONTINUOUS mode plus one if a tick was
explicitly supplied) times distances times rearm delays times decision holdoffs;
the two sides share each scenario. Aggregate times include the existing R1
reference computation; they are never divided into inferred per-symbol timings.

Memory is the OS whole-process lifetime peak: Windows ctypes
GetProcessMemoryInfo/PeakWorkingSetSize (`process_peak_working_set`), or supported
Unix resource peak RSS (`process_peak_rss`). Missing measurements are null with
a reason, never zero; this is not incremental analysis memory. No tracemalloc
flag is offered. Timers, stats, one OS query and separate profile publication
have overhead; no claim of zero overhead or baseline runtime is made. Total
timing stops after the economic outputs and excludes profile publication.
The profile requires a fresh path and cannot replace input/economic evidence.

```powershell
$newScratch = "research/outputs/mexc_spot_discovery_20261006_v1/r2_profile_$([guid]::NewGuid().ToString('N'))"
python -B -m research.analyze_quote_distance_fill_proxy_v2_r2 `
    --input $raw --summary $captureSummary --symbols @symbols `
    --capital-budget-usdt 30 --journal-mode fills `
    --output-json "$newScratch/r2.json" --output-md "$newScratch/r2.md" `
    --output-ledger-jsonl "$newScratch/r2.ledger.jsonl" `
    --profile-json "$newScratch/r2.profile.json"
```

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
- acquisition attempts failed: separate pre-window audit events, with distinct
  failing symbols only; healthy co-batch symbols never enter that failure count.

Legacy unresolved profiles expose historical profile-to-capture/drop selection.
The direct workflow has zero profile attempts. Keep the entire funnel when describing "one candidate among N tested";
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
`register-profile` is retained only for legacy workflows and is not part of
controlled direct discovery. It remains compatible with artifacts lacking an
observation boundary; when `metadata.utc_start` is supplied, that explicit aware
timestamp must be at/after the unique batch event's `recorded_at_utc`. Earlier
evidence records REGISTRATION_REJECTED/OBSERVED_BEFORE_PLAN and exits 2 without
profile/drop state. Malformed supplied boundaries fail closed; no time is
invented from a filename, mtime or registration clock.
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

Direct-flow verification on the same Python version: synthetic 3000-market public
snapshot to 20 full prescreen candidates took 8.97 ms with 0.385 MiB measured peak,
zero observer/selector calls, zero sampling attempts and no profile diagnostics.
Fixture/adapter construction is excluded and public I/O is fake, so this is not
exchange latency. The manager benchmark remained bounded: 501 events/1500 markets,
load 20.49 ms, replay 10.69 ms, plan 39.47 ms, peak 3.36 MiB. Prescreen allocation
scales with the finite public snapshot and returned cohort; there is no
duration-dependent live sample buffer. Void replay yields one exposed symbol at
a time rather than materializing extra per-symbol registry history.
