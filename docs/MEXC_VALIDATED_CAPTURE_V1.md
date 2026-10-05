# Clean validated MEXC capture v1

BOOK DATA ADOPTION v1:
ACCEPTANCE FROZEN — CLEAN CAPTURE PATH READY

LIVE ACCEPTED FOR RESEARCH / REPLAY.
PRODUCTION DEFAULT REMAINS FAIL_STOP.

Use `research.run_mexc_validated_capture` for normal public data collection.
It directly reuses ValidatedMexc, MexcStreamSupervisor and ValidatedMarketRecorder;
the adoption soak runner remains a separate acceptance harness. There are no
fault injections, artificial recovery holds, periodic fidelity REST checks,
credentials or orders. Necessary public market loading and authoritative REST
bootstrap/reseed remain part of the validated path.

The maintained book requests depth 2000 and enforces the reviewed tail/continuity
integrity gate. Schema 2 records the source/version/patch/lineage and actual
recording contract. Default 100 bps from each side's touch gives 50 bps above the
current proven consumer minimum. The 5000-level cap rejects the whole record;
it never silently truncates or limits the maintained ladder.

Both recovery defaults are FAIL_STOP. `--recovery-policy SYMBOL_INVALIDATE_RESEED`
opts into only local book recovery; `--transport-recovery-policy SHARED_EXCHANGE_RESEED`
also selects shared recovery explicitly. `--recovery-policy SHARED_EXCHANGE_RESEED`
by itself selects only shared transport recovery. Existing bounded attempt/window/
backoff/escalation defaults are reused, with no tuning changes.

A terminal FAIL_STOP or recorder loss ends the capture early with an explicit
failed summary and nonzero exit. Successfully recovered real invalidations remain
DATA_INVALID_GAP/DATA_VALID intervals; a completed window with gaps is labeled
COMPLETED_WITH_DATA_GAPS and the raw footer stays complete=false. This does not
claim continuity or exact recovery of outage trades; replay must skip those gaps.
Ctrl+C drains the recorded prefix, marks it incomplete and returns exit 130.
Existing raw/summary paths are refused before creating an Exchange.

Duration starts after the initial all-symbol ACTIVE gate; startup and cleanup add
time. Outputs are the requested raw JSONL plus the adjacent compact `.summary.json`.
The summary includes health/counts, final lineages, policies, recovery attempts/
breaker trips and source fingerprints. It is a capture summary, not a soak report;
do not pass it to the adoption-soak analyzer.

## Future manual 60-minute capture — default FAIL_STOP

Choose SECOND_SYMBOL later from the pair selector; it must be an available MEXC
spot symbol. These commands were parsed/checked offline, not executed live.

```powershell
Set-Location -LiteralPath 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$secondSymbol = 'SECOND_SYMBOL' # Replace with the pair-selector choice before running.
$validatedCaptureTag = Get-Date -Format 'yyyyMMdd_HHmmss'
$validatedCaptureOutput = "research/outputs/adoption_v1/captures/validated_$validatedCaptureTag.raw.jsonl"
python -B -m research.run_mexc_validated_capture --symbols BTC/USDT "$secondSymbol" --duration-seconds 3600 --recovery-policy FAIL_STOP --record-band-bps 100 --record-max-levels-per-side 5000 --output "$validatedCaptureOutput"
Get-Content -LiteralPath "research/outputs/adoption_v1/captures/validated_$validatedCaptureTag.summary.json" -Raw
```

## Equivalent explicit opt-in recovery capture

```powershell
$validatedRecoveryOutput = "research/outputs/adoption_v1/captures/validated_recovery_$validatedCaptureTag.raw.jsonl"
python -B -m research.run_mexc_validated_capture --symbols BTC/USDT "$secondSymbol" --duration-seconds 3600 --recovery-policy SYMBOL_INVALIDATE_RESEED --transport-recovery-policy SHARED_EXCHANGE_RESEED --record-band-bps 100 --record-max-levels-per-side 5000 --output "$validatedRecoveryOutput"
```

Neither automatic recovery policy is enabled by default. Raw adoption/capture
JSONL under adoption_v1 is ignored narrowly; summaries and original A/B/C compact
evidence remain trackable. Acceptance scope/limits and exact evidence references
are frozen in MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md. Historical documents that
say live acceptance was pending describe the earlier implementation milestone.

## Offline verification

Before changes: cc3f9cf7d8ebd49a492e53ea22535ff3ecf87823; baseline 1333/1333.
Final targeted tests: 36/36 (3.75 s), including 12 new tests for the clean capture,
recovery failure, exhausted breaker, mocked server close and local isolation.
Final full suite: 1345/1345 (21.271 s), zero failures. Changed Python files compiled;
CLI --help, both manual command configurations and PowerShell syntax checked
offline. No live smoke or long capture was executed. Quote Engine and calculation/
ranking formulas are unchanged; production defaults remain FAIL_STOP.
