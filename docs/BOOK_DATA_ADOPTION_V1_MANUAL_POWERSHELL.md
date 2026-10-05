# MANUAL POWERSHELL COMMANDS

Run these commands yourself from PowerShell. Codex has not executed a live campaign.
Production/default policies remain FAIL_STOP. The following recovery selections are
explicit acceptance candidates. Run A, inspect its analyzer, then B; proceed to C
after both configured scopes meet the recorded criteria. No credentials or orders.

BTC/USDT and PYTH/USDT are architecture/activity probes. The runner validates both
against loaded public spot markets before starting its receive window; missing
symbols stop the run. PYTH is not an economic pair-selection recommendation.

## 1. Repository and offline suite

```powershell
Set-Location -LiteralPath 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
python -B run_tests.py
if ($LASTEXITCODE -ne 0) { throw 'Suite offline non verde: fermarsi qui.' }
$adoptionTag = Get-Date -Format 'yyyyMMdd_HHmmss'
```

Each prefix must be new; existing outputs are refused before connecting. The
`.running` marker means an interrupted/failed output may be incomplete. Do not
delete or overwrite previous results merely to reuse a prefix.

## 2–3. Phase A: 15 minutes, local book recovery and analyzer

```powershell
$adoptionPhaseA = "research/outputs/adoption_phase_a_$adoptionTag"
python -B -m research.run_mexc_book_adoption_soak --symbols BTC/USDT PYTH/USDT --duration-seconds 900 --recovery-policy SYMBOL_INVALIDATE_RESEED --fault-kind explicit_invalidation --fault-times-seconds 300 600 --fault-durations-seconds 2 15 --fault-symbol BTC/USDT --rest-cadence-seconds 120 --recorder --record-band-bps 100 --record-max-levels-per-side 5000 --output-prefix "$adoptionPhaseA"
python -B -m research.analyze_mexc_book_adoption_soak "$adoptionPhaseA.summary.json"
Get-Content -LiteralPath "$adoptionPhaseA.report.md"
```

Faults are labeled supervisor injections; they do not fabricate a native MEXC
range or mutate external truth. BTC depth must invalidate/reseed; PYTH must remain
ACTIVE with the same book lineage and transport. Imposed durations are minimum
recovery holds, not fixed integrity delays: ACTIVE still requires the real gate.

## 4–5. Phase B: 15 minutes, genuine shared transport faults and analyzer

```powershell
$adoptionPhaseB = "research/outputs/adoption_phase_b_$adoptionTag"
python -B -m research.run_mexc_book_adoption_soak --symbols BTC/USDT PYTH/USDT --duration-seconds 900 --recovery-policy SHARED_EXCHANGE_RESEED --fault-kind transport --fault-times-seconds 300 600 --fault-durations-seconds 2 15 --fault-symbol BTC/USDT --rest-cadence-seconds 120 --recorder --record-band-bps 100 --record-max-levels-per-side 5000 --output-prefix "$adoptionPhaseB"
python -B -m research.analyze_mexc_book_adoption_soak "$adoptionPhaseB.summary.json"
Get-Content -LiteralPath "$adoptionPhaseB.report.md"
```

The actual pinned aiohttp writer transport is aborted. Both symbols' ticker,
trades and depth become invalid. Both require fresh deep seeds/new lineages on a
fresh shared Exchange. `--fault-symbol` does not narrow a shared transport abort.

## 6. Phase C: 30-minute mixed-scope recorder soak

```powershell
$adoptionSoak30 = "research/outputs/adoption_soak_30m_$adoptionTag"
python -B -m research.run_mexc_book_adoption_soak --symbols BTC/USDT PYTH/USDT --duration-seconds 1800 --recovery-policy SYMBOL_INVALIDATE_RESEED --transport-recovery-policy SHARED_EXCHANGE_RESEED --fault-kind book_gap transport book_crossed transport explicit_invalidation --fault-times-seconds 300 600 900 1200 1500 --fault-durations-seconds 2 2 15 15 2 --fault-symbol BTC/USDT --rest-cadence-seconds 120 --recorder --record-band-bps 100 --record-max-levels-per-side 5000 --output-prefix "$adoptionSoak30"
python -B -m research.analyze_mexc_book_adoption_soak "$adoptionSoak30.summary.json"
Get-Content -LiteralPath "$adoptionSoak30.report.md"
```

## 7. Optional 60-minute mixed-scope soak

```powershell
$adoptionSoak60 = "research/outputs/adoption_soak_60m_$adoptionTag"
python -B -m research.run_mexc_book_adoption_soak --symbols BTC/USDT PYTH/USDT --duration-seconds 3600 --recovery-policy SYMBOL_INVALIDATE_RESEED --transport-recovery-policy SHARED_EXCHANGE_RESEED --fault-kind book_gap transport book_crossed transport explicit_invalidation transport book_gap transport book_crossed transport explicit_invalidation --fault-times-seconds 300 600 900 1200 1500 1800 2100 2400 2700 3000 3300 --fault-durations-seconds 2 2 15 15 2 2 15 15 2 2 15 --fault-symbol BTC/USDT --rest-cadence-seconds 120 --recorder --record-band-bps 100 --record-max-levels-per-side 5000 --output-prefix "$adoptionSoak60"
python -B -m research.analyze_mexc_book_adoption_soak "$adoptionSoak60.summary.json"
Get-Content -LiteralPath "$adoptionSoak60.report.md"
```

## 8. Inspect compact results and return them for review

```powershell
Get-Content -LiteralPath "$adoptionSoak30.summary.json" -Raw
Get-Content -LiteralPath "$adoptionSoak30.analysis.json" -Raw
Get-Content -LiteralPath "$adoptionSoak30.report.md"
Get-Item -LiteralPath "$adoptionSoak30.summary.json", "$adoptionSoak30.analysis.json", "$adoptionSoak30.report.md" | Select-Object Name,Length
```

Return the `.summary.json`, `.analysis.json` and `.report.md` from A, B and C.
Keep `.raw.jsonl` locally; routine review does not need the full raw capture.
The summary reports raw bytes/second and queue/backlog. Summary target is below
1 MB; detailed references are bounded while aggregate counters cover every check.

Analyzer exit 0 means PASS_RECORDED_CRITERIA_REVIEW_REQUIRED for the configured
scopes; exit 1 means FAIL or INSUFFICIENT_EVIDENCE. A local-only run does not prove
transport recovery. Unaligned/quiet REST checks never count as clean evidence.
After faults, `complete=false` in the raw footer is expected because missed data
cannot be reconstructed. Recorder drops/rejections/writer failures still must be
zero, and future replay must skip explicit invalid intervals.

Use `--help` on both modules for the actual CLI. Operational defaults, configurable
without strategy changes: 2 attempts per 600 seconds per recovery scope, backoff
1 second then 2, validation timeout 90 seconds, rate-limited public REST. These are
not empirically optimal values or hard recovery-latency targets.

The historical schema-1 capture factory and old live scripts remain historical
interfaces. Stock MEXC callers passed to start_market_stream(s) now fail closed;
new live ingestion must use ValidatedMexc, and validated captures must use the
schema-2 ValidatedMarketRecorder. This harness is the ready-to-run adopted path.
