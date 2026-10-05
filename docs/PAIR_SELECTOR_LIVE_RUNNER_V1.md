# Pair Selector live runner v1

PAIR SELECTOR LIVE RUNNER v1: EXISTING FLOW ADAPTED TO VALIDATED MEXC —
USER-RUN MARKET SELECTION PENDING

Research orchestration adapted from `market_data/market_tests/test_live_multi_profile.py`.
Starting HEAD: `058c9ec2024165173482d05eb03a390a643622e8`; offline baseline
1345/1345. No canonical real-use SelectorConfig was found: the only existing
instances were exploratory/test definitions in that live script and
`pair_selection/selector_tests/test_profiles.py`.

## Data flow and ownership

`research.run_pair_selection` owns one public, spot-only, source-pinned
`ValidatedMexc`. Stock `ccxt.pro.mexc`, credentials and non-FAIL_STOP policies
are rejected before REST/observation. The adapter verifies the installed CCXT
4.5.78 source hashes at construction. Both book and shared transport policies
remain FAIL_STOP, with no opt-in recovery or injected faults in this runner.

It reuses `load_markets`, `fetch_mexc_api_symbols`, `fetch_tickers`, `filter_gate0`,
`filter_budget_compatible`, `prescreen_market_making_candidates`,
`observe_pair_profiles`, and `select_pairs`. The primitives are the same ones
used inside `build_candidate_shortlist`; this exposes the full candidate list
before the existing shortlist cutoff. The observer owns/stops its stream tasks;
the runner closes the adapter. It does not start a second `MexcStreamSupervisor`
alongside observer-owned streams.

Prescreen order is unchanged: spread descending, quote volume descending,
symbol ascending. `prescreen_count` limits the pool considered for live
observation; `live_candidate_count` takes its first candidates. The complete
prescreen list remains in JSON, including candidates outside both cutoffs.
Requesting live count greater than prescreen count is an argument error.
If fewer candidates actually pass the existing filters, the actual count and
shortage are explicitly reported. No arbitrary subscription limit is invented.

No selector formulas, gates, ranking categories/directions/weights, spread,
depth, replenishment, volatility, markout or post-fill-move formulas were
changed. No freshness thresholds, Quote Engine, OMS, paper/execution code,
SelectorConfig indentation or recovery policies were changed. No orders,
private endpoints, credentials, AI scoring or manual push are used.

## Explicit selector configuration

`--selector-config` is mandatory, including when using the example. The JSON is
an object containing exactly these eight existing SelectorConfig fields:

```text
min_window_duration
min_coverage_ratio
min_spread_mean_bps
min_spread_persistence_ratio
min_two_sided_depth_persistence
max_volatility_to_spread_ratio
markout_horizon_seconds
min_markout_samples_per_side
```

Values must be finite JSON numbers; sample count must be an integer. Duplicate,
missing and extra keys are rejected. Existing SelectorConfig validates its own
threshold ranges. The config's resolved path, exact contents and SHA-256 of
the file bytes are saved. No file is loaded implicitly.

`research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json` is **EXPLORATORY /
UNVALIDATED**. Its values reproduce the original exploratory live script for
explicit opt-in only. They are not validated economic thresholds, a production
config or a canonical strategy. Review/edit a copy before your experiment.
Existing observation horizons remain 1 and 5 seconds; choosing a different
selector horizon yields unavailable observations through the existing gates,
rather than silently adding a horizon or changing metric construction.

## Sampling and diagnostics

`derived_sample_attempts = ceil(duration_seconds / sample_interval_seconds)`.
There is no new deadline loop. The requested duration covers nominal observation
sleeps; warm-up, REST, computation, scheduling and cleanup add wall time.
Stream failure can end sampling early. The JSON records requested duration,
interval, attempts, actual UTC start/end and monotonic elapsed wall time.

Observation settings are the original exploratory flow: max warm-up attempts
60, ticker/depth/flow maximum age 2000 ms, volatility horizon 1 s/window 5,
return lag 0.25 s, spread threshold 1 bps, depth participation 0.01, volatility
thresholds [0.5, 1, 2] bps, gap 1 s, markout horizons [1, 5] s/lag 0.25 s.
CLI budget is used for both the existing budget filter and observed research
notional, as the original 10 USDT flow did. It never creates an order.
CLI prescreen defaults are the original exploratory 10 USDT budget, minimum
quote volume 20000, spread range 3–100 bps, pool 10/live 5; these are research
inputs, with no claim of economic calibration.

The only observer extension is `diagnostics=None`. None preserves the previous
return/raise behavior, timing, sampling, callbacks and stream cleanup. A supplied
dict records, for every requested symbol:

- `sample_attempts`, `recorded_samples`, `skipped_not_ready`, `skipped_not_fresh`,
  `skipped_record_rejected`;
- `warmup_attempts`, `warmup_status`, last readiness/freshness checks, warm-up
  failure reason and runtime stream failure reason;
- `profile_construction_status`, failure reason and `coverage_ratio` when a
  profile exists; the runner adds `profile_returned` and final lifecycle status.

Sample counters exclude warm-up. An attempt that discovers a stream failure is
still counted. Readiness/freshness skip counts can overlap because both checks
are already performed by the observer. Record rejection includes invalid quote
or backwards sample time without inventing the cause. Coverage is null if no
profile supplies it, rather than estimated with a different formula.

Lifecycle statuses distinguish warm-up/stream failures, no usable samples,
missing returns/volatility, profile-build failures, rejected/unrankable profiles
and ranked profiles. `PRESCREENED_NOT_OBSERVED` appears on cutoff candidates.
Setup/observation/selector/cleanup exceptions are recorded separately with their
stage and reason. No SelectionResult is fabricated for a missing profile.

The observer's existing exceptional behavior is retained: a profile-construction
exception can abort its call, even after earlier profiles were constructed. Such
diagnostics retain measured construction/coverage, but `profile_returned=false`
and the runner records OBSERVATION_FAILED; unreturned partial profiles are not
ranked. `profiles_produced` counts profiles actually returned/exported. Failures
do not pretend to produce partial selector results. Pipeline counts not reached
are null, while zero actually returned profiles/results are zero.

## Output contract

One UTF-8 strict JSON artifact is written to `--output` (default
`research/outputs/pair_selection_v1/session.json`). Use a unique directory for
each actual session. The terminal includes all prescreen candidates, live and
profiled symbols, results, absolute features, gate/missing-feature reasons and
sampling/failure counters.

Top-level JSON sections:

| Section | Contents |
| --- | --- |
| `metadata` | format `pair_selector_live_runner_v1`, HEAD (null if unavailable), UTC start/end, wall seconds, exact parsed CLI argument tokens, entrypoint, installed/required CCXT versions, repository source pins and verification status, public scope, FAIL_STOP policies, run status/errors, score meaning, unavailable export paths, scaling limitation |
| `configuration` | selector config path/contents/file SHA-256, duration policy and attempts, prescreen/observation/freshness settings, requested versus available live count |
| `pipeline_counts` | total/spot USDT/active/API-enabled/LIMIT_MAKER/eligible/budget-compatible/prescreen/live/profile/selector eligible/selector rankable counts |
| `prescreen_candidates` | full ordered list: symbol, spread_bps, quote_volume, prescreen_rank, selected_for_live_observation, pool membership, status and cutoff reason |
| `live_observation_symbols` | ordered actual live selection |
| `observation_diagnostics` | per-symbol lifecycle, sampling, warm-up, runtime and profile evidence |
| `profiles` | complete actual PairProfile fields and absolute observed metrics, including original markout/post-fill-move statistics |
| `selector_results` | complete existing SelectionResult: symbol, window, eligible, rankable, rank, score, category_scores, missing_ranking_features, gate_results, ranking_features |

JSON uses `allow_nan=False`; nonfinite observations are exported as null with
their field paths explicitly listed, **after** the unchanged selector evaluates
them. Null, UNAVAILABLE gates and missing-feature lists mean unavailable, never
zero. Horizon dictionary keys are strings in JSON, as standard JSON requires.
Exit code 0 means COMPLETE or PARTIAL with actual results; 1 means no candidates
or a stage failure. Rejected/unrankable results are valid research output, not
an orchestration failure. Argument/config errors exit 2 before adapter creation.

**PAIR SELECTOR SCORES ARE RELATIVE RANK SCORES WITHIN THE OBSERVED ELIGIBLE /
RANKABLE COHORT.** They are not expected P&L, expected edge, probability of
profitability or an absolute quality score. Compare absolute profile/features
next to scores; ranks from different cohorts are not directly interchangeable.

## User-run PowerShell session

No live smoke or campaign was executed while implementing this task. The command
below is a future user-run 900-second nominal observation with two candidates.
It explicitly opts into the **EXPLORATORY / UNVALIDATED** example. Substitute
your reviewed config for `$configSource` if appropriate. It saves the config
bytes used, JSON, terminal output and exit code in one unique folder.

```powershell
Set-Location 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$sessionDir = '.\research\outputs\pair_selection_v1\' + (Get-Date -Format 'yyyyMMdd_HHmmss')
New-Item -ItemType Directory -Path $sessionDir -ErrorAction Stop | Out-Null
$configSource = '.\research\pair_selector_EXPLORATORY_UNVALIDATED_v1.json'
Copy-Item -LiteralPath $configSource -Destination "$sessionDir\selector_config.json"
python -B -m research.run_pair_selection `
  --duration-seconds 900 --sample-interval-seconds 0.5 `
  --prescreen-count 10 --live-candidate-count 2 --budget 10 `
  --min-quote-volume 20000 --min-spread-bps 3 --max-spread-bps 100 `
  --selector-config "$sessionDir\selector_config.json" `
  --output "$sessionDir\pair_selection.json" 2>&1 |
  Tee-Object -FilePath "$sessionDir\terminal.log"
$runExitCode = $LASTEXITCODE
Set-Content -LiteralPath "$sessionDir\exit_code.txt" -Value $runExitCode
Write-Host "Exit code: $runExitCode; artifacts: $sessionDir"
```

Return `pair_selection.json`, `terminal.log`, `selector_config.json` and
`exit_code.txt` from that same session folder for review. There is no raw capture
or acceptance report in this runner; those are separate existing workflows.

## Open empirical questions and validation limits

- Does widest-spread-first prescreen systematically pick economically poor or
  inactive markets?
- Do current freshness thresholds penalize legitimate quiet markets?
- What is the verified MEXC per-connection subscription limit?
- How stable are rankings across observation windows/cohorts?

These remain open, with no formula or threshold changes made in response.
Existing adoption evidence covers two symbols (BTC/USDT and PYTH/USDT) in the
documented campaign; it does not validate arbitrary symbols/counts or selector
economics. Scaling beyond the tested symbol count remains unvalidated. Default
live count 5 follows the original exploratory script, not a verified connection
limit; the example command uses 2. The runner itself is verified offline only.
Stopping the process forcibly can prevent artifact writing; an orderly completed
or failed observer call produces the report. No resume/stream recovery or
cross-window ranking-stability analysis is implemented.

Focused tests: `python -B -m unittest research.research_tests.test_pair_selection_runner -v`.
Full offline suite: `python -B run_tests.py`. Tests use repository source-pinned
mocked public adapters, deterministic samples, real observer/profile metrics and
existing selector logic; no orders, credentials or market campaign.

Implementation validation: focused 32/32 passed; complete offline suite
1377/1377 passed in 22.940 s (baseline 1345/1345). CLI help was checked offline.
AST/source comparison confirmed that only `observe_pair_profiles` changed in
the existing observer module, with the original positional parameters preserved
and `diagnostics=None` appended; selector, metrics, MEXC ingestion, adapter and
stream supervisor sources remained unchanged. Preexisting local edits to
`market_universe_updated.py` and `run_tests.py`, and unrelated untracked research
outputs, were preserved and excluded from this task's commit.
