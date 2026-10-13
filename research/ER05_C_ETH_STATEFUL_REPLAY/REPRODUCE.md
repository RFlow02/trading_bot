# ER05-C — Riproduzione offline

Nessuna rete, credenziale, acquisizione o ordine reale. Richiede la cattura originale in
`C:/Users/flavi/Documents/Python/Progetti/stark_evidence/d1_4b6/` (manifest verificato dall'harness) e il runtime
pinned. Eseguire dalla root di `trading_bot`, usando **nuove** directory di output.

```powershell
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$py = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$env:PYTHONUTF8 = '1'

$env:PYTHONHASHSEED = '0'
& $py -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.replay --output 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05c/repro_seed0'
$env:PYTHONHASHSEED = '12345'
& $py -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.replay --output 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05c/repro_seed12345'
& $py -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.summarize 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05c/repro_seed0/TRACE.json' 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05c/repro_seed0/SUMMARY.json'

& $py -B -s -m pytest -p no:cacheprovider research/ER05_C_ETH_STATEFUL_REPLAY/test_replay.py -vv -rA
& $py -B -s -m pytest -p no:cacheprovider quote_engine/quote_tests oms/oms_tests paper_execution/paper_tests accounting/accounting_tests integration/integration_tests risk/risk_tests recovery/recovery_tests/test_market_event_adapter.py recovery/recovery_tests/test_execution_observability.py research/ER05_B_MULTIBAND_QUALIFICATION/test_multiband_closed_loop.py -q -ra
& $py -X utf8 -B -s run_tests.py
```

Atteso:

- `TRACE.json` e `TRACE.md` byte-identici fra i due processi e con `results/`;
- SHA nel file `results/DETERMINISM.json`;
- suite completa non verde, con gli 8 negativi storici (vedi `results/SUITE_COMPARISON.json`).

Sensibilità post-hoc di latenza:

```powershell
& $py -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.replay --output '<nuova dir>' --latency '{"place_arrival_ms":40,"place_ack_ms":70,"cancel_arrival_ms":30,"cancel_effective_ms":60}'
```
