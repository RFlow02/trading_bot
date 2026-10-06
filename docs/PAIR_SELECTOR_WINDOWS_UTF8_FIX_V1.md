# Pair Selector Windows UTF-8 output fix v1

PAIR SELECTOR WINDOWS UTF-8 FIX v1: IMPLEMENTED — USER CAN RERUN FROZEN RUN 1

Starting HEAD: `1c437315e45875db7ffe2a5aafe59ccf13f34c1b`.
Baseline offline suite: 1377/1377. No live smoke or campaign was executed.

## Failure and console audit

Both user-run folders `research/outputs/pair_selection_v1/20261006_000707` and
`20261006_001138` recorded OBSERVATION_FAILED with a cp1252/charmap
UnicodeEncodeError. The second terminal log shows the failure while printing
a Unicode skipped symbol after warm-up. Printing the final prescreen summary
also failed. The config/criteria bytes and prescreen parameters are identical
across both attempts; no economic inference or threshold adjustment is made.

All console paths in this workflow were audited:

- Runner: argparse help/errors, full prescreen, observed/profiled symbols,
  selector results, gate/missing-feature text, per-symbol lifecycle/reasons,
  counts, run errors and final artifact path.
- Observer: warm-up active/skipped symbols, runtime and final runtime failures,
  directional validation and skipped profile symbol/reason output.
- `format_directional_validation` returns text containing symbols/signal names;
  the observer prints it to the current stdout.
- Universe/selector/metrics, MEXC client/validated adapter/book integrity and
  book-protocol helpers have no direct console prints in this path. The Git
  provenance subprocess captures stdout and discards stderr.

## Narrow fix

`main()` now configures stdout and stderr before argument parsing or workflow
execution with `reconfigure(encoding="utf-8", errors="replace")` when supported.
All observer/helper prints consequently use the configured process streams.
`print_summary()` also performs this setup for direct callers.

If a stream cannot be reconfigured (including mocks/capture streams), a small
display-only proxy catches UnicodeEncodeError on writes and uses backslash
escapes for characters its fixed encoding cannot represent. Stream attributes
and flushing are delegated, setup is idempotent and absent streams are tolerated.
Other write/I/O failures remain visible. No environment variable or manual
PowerShell console encoding setup is required.

Unicode symbols/reasons in the data model are never replaced, truncated or
filtered by this fix. JSON writing remains the existing strict UTF-8 path with
unchanged schema/content semantics. Escaping affects fallback terminal rendering
only. A terminal font or downstream consumer can still affect visual rendering;
it does not change the JSON data.

No selector formulas, SelectorConfig semantics, hard gates, ranking, prescreen
order/parameters, freshness/research thresholds, ValidatedMexc behavior, Quote
Engine, OMS or execution logic were changed. There were no orders, credentials,
private endpoints, live runs or manual push. Original Run 1 artifacts and
unrelated local changes were preserved and excluded from the commit.

## Frozen Run 1

Use the later original folder `20261006_001138` as the byte-identical source:

| File | SHA-256 |
| --- | --- |
| `selector_config.json` | `33404eecbb6a734f4c4f74865f5e2fccab8aa89af25781be899dfb97f14f6305` |
| `selection_criteria.txt` | `1fac69b57cba59ca65b57b2868449566cfdee2ec5d63202f26e0005bd0fa7772` |

SelectorConfig stays at window 600 s, coverage 0.6, mean spread 5 bps, spread
persistence 0.8, two-sided depth persistence 0.8, volatility/spread maximum
1000000, horizon 1 s and minimum samples per side 5. Finalist assessment remains
the separate frozen `selection_criteria.txt`: spread p25 >=5 bps, both 1 s and
5 s post-fill move criteria, and at least 10 valid samples per side at each
required horizon. Insufficient evidence is NOT EVALUABLE. The runner does not
implement a new finalist gate or substitute relative rank for those criteria.
The priors remain EXPLORATORY / UNVALIDATED; no fee assumptions are validated.

Prescreen/observation remain 900 seconds, interval 0.5, pool 10, live count 5,
budget 10, minimum quote volume 500000, minimum spread 5 bps, maximum spread
50 bps. This intentionally differs from the generic exploratory example.

## Exact user rerun command

This is a future manual run. It checks the frozen file hashes, copies both files
without editing them, and writes results to a new folder without overwriting
either failed attempt. It does not execute the criteria as new selector logic.

```powershell
Set-Location 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$frozenDir = '.\research\outputs\pair_selection_v1\20261006_001138'
if ((Get-FileHash "$frozenDir\selector_config.json" -Algorithm SHA256).Hash -ne '33404eecbb6a734f4c4f74865f5e2fccab8aa89af25781be899dfb97f14f6305') { throw 'Frozen selector config changed' }
if ((Get-FileHash "$frozenDir\selection_criteria.txt" -Algorithm SHA256).Hash -ne '1fac69b57cba59ca65b57b2868449566cfdee2ec5d63202f26e0005bd0fa7772') { throw 'Frozen selection criteria changed' }
$rerunDir = '.\research\outputs\pair_selection_v1\run1_utf8_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
New-Item -ItemType Directory -Path $rerunDir -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath "$frozenDir\selector_config.json" -Destination "$rerunDir\selector_config.json"
Copy-Item -LiteralPath "$frozenDir\selection_criteria.txt" -Destination "$rerunDir\selection_criteria.txt"
python -B -m research.run_pair_selection `
  --duration-seconds 900 --sample-interval-seconds 0.5 `
  --prescreen-count 10 --live-candidate-count 5 --budget 10 `
  --min-quote-volume 500000 --min-spread-bps 5 --max-spread-bps 50 `
  --selector-config "$rerunDir\selector_config.json" `
  --output "$rerunDir\pair_selection.json" 2>&1 |
  Tee-Object -FilePath "$rerunDir\terminal.log"
$runExitCode = $LASTEXITCODE
Set-Content -LiteralPath "$rerunDir\exit_code.txt" -Value $runExitCode
Write-Host "Exit code: $runExitCode; artifacts: $rerunDir"
```

Return `pair_selection.json`, `terminal.log`, `selector_config.json`,
`selection_criteria.txt` and `exit_code.txt` from that same new folder.

Targeted test command:
`python -B -m unittest research.research_tests.test_pair_selection_console research.research_tests.test_pair_selection_runner -v`.
Full offline test command: `python -B run_tests.py`.
The new tests use native cp1252 byte streams, fixed capture sinks and mocked
streams; actual observer warm-up/runtime/final-runtime/profile-skip printing and
the real directional formatter are covered without exchange/network activity.

Final validation: 14 new console tests plus 32 existing runner tests, **46/46
passed**. Full offline suite: **1391/1391 passed** in 24.585 s. Zero live execution.
