# ER05-D1 — Riproduzione offline

Richiede la cattura originale `stark_evidence/d1_4b6/` e il runtime pinned. Eseguire dalla root di `trading_bot`,
usando nuove directory di output. Nessuna rete, credenziale o ordine reale.

```powershell
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$py = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$env:PYTHONUTF8 = '1'; $env:PYTHONHASHSEED = '0'
$out = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05d1/repro'

# ER05-C default (deve riprodurre results di ER05-C byte per byte)
& $py -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.replay --output "$out/fee_0_001"
# Parte A: maker fee zero (ripetere con PYTHONHASHSEED=12345 in un'altra directory per il determinismo)
& $py -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.replay --output "$out/fee_0" --fees '{\"maker_rate\":\"0\",\"taker_rate\":\"0.002\"}'
& $py -B -s -m research.ER05_D1_ZERO_FEE_PROJECTED_RISK.compare_fees "$out/fee_0_001/TRACE.json" "$out/fee_0/TRACE.json" "$out/FEE_COMPARISON.json" "$out/FEE_COMPARISON_TABLE.md"
# Parte B
& $py -B -s -m research.ER05_D1_ZERO_FEE_PROJECTED_RISK.projected_risk "$out/fee_0_001/TRACE.json" "$out/PE_0_001.json" "$out/PE_0_001.md"
& $py -B -s -m research.ER05_D1_ZERO_FEE_PROJECTED_RISK.projected_risk "$out/fee_0/TRACE.json" "$out/PE_0.json" "$out/PE_0.md"

& $py -B -s -m pytest -p no:cacheprovider research/ER05_D1_ZERO_FEE_PROJECTED_RISK/test_projected_risk.py research/ER05_C_ETH_STATEFUL_REPLAY/test_replay.py -vv -rA
& $py -X utf8 -B -s run_tests.py
```

SHA attesi in `results/DETERMINISM.json`. La suite completa termina non verde con gli 8 negativi storici
(`results/SUITE_COMPARISON.json`).
