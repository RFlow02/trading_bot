# ER05-D3 — Riproduzione offline

Dalla root di `trading_bot`, con il runtime pinned Python 3.14.7/SQLite 3.54.0 e la cattura locale
`stark_evidence/d1_4b6/` (verificata dal replay ER05-C). Nessuna rete, credenziale o ordine reale. Ogni output deve
andare in una directory nuova.

```powershell
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$py = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$env:PYTHONUTF8 = '1'; $env:PYTHONDONTWRITEBYTECODE = '1'; $env:PYTHONHASHSEED = '0'
$out = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05d3/repro'

# Test mirati (ripetere con PYTHONHASHSEED=12345 in un processo nuovo)
& $py -B -s -m pytest -p no:cacheprovider -q research/ER05_D3_MAKER_ARRIVAL_QUALIFICATION research/ER05_D2_PROJECTED_INVENTORY_GUARD research/ER05_D1_ZERO_FEE_PROJECTED_RISK/test_projected_risk.py research/ER05_C_ETH_STATEFUL_REPLAY/test_replay.py

# Fase A: programmi protetti ER05-D2 e baseline storiche C/D1 (devono restare byte-identici)
& $py -B -s -m research.ER05_D2_PROJECTED_INVENTORY_GUARD.qualify --maker-fee 0.001 --output "$out/d2_fee0_001"
& $py -B -s -m research.ER05_D2_PROJECTED_INVENTORY_GUARD.qualify --maker-fee 0 --output "$out/d2_fee0"

# Fase B: replay maker-only con guardia (riproduce prima D2 byte per byte, poi esegue il programma maker-only)
& $py -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.qualify_maker --maker-fee 0 --output "$out/maker_fee0"
& $py -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.qualify_maker --maker-fee 0.001 --output "$out/maker_fee0_001"
& $py -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.render_arrivals "$out/maker_fee0"
& $py -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.render_arrivals "$out/maker_fee0_001"

# Suite completa e confronto nominativo dei negativi con la baseline
& $py -X utf8 -B -s run_tests.py *> "$out/full.log"
& $py -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.suite_compare research/ER05_B3_STATEFUL_CAUSAL_REPLAY/results/full_seed0_local.log "$out/full.log"
```

SHA attesi (contenuto con terminazioni LF) in `results/DETERMINISM.json`. La suite completa termina non verde con
gli 8 negativi storici (`environment differs from frozen pin` e i due test di pin), confrontati in
`results/SUITE_COMPARISON.json`.

**Modalità usata e perché.** `qualify_maker` passa esplicitamente
`place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED` e `projected_inventory_guard=True`; l'header della
traccia registra `place_arrival_policy` e `projected_inventory_guard`. Senza questi argomenti `replay.run()` produce
la traccia storica ER05-C/D1 byte per byte. Per riprodurla la guardia passa dall'entry point research-only
`run_historical_unguarded_paper_closed_loop_step`; l'arrivo usa il default `HISTORICAL_REST`.
