# ER05-B — Comandi riproducibili

Eseguire dalla root di trading_bot con Python 3.14.7 pinned. PowerShell, nessuna credenziale o flag live:

```powershell
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$taskPython = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$env:PYTHONHASHSEED = '0'
$env:PYTHONUTF8 = '1'

& $taskPython -B -s -m pytest -p no:cacheprovider research/ER05_B_MULTIBAND_QUALIFICATION/test_multiband_closed_loop.py -vv -rA
& $taskPython -B -s -m pytest -p no:cacheprovider quote_engine/quote_tests oms/oms_tests paper_execution/paper_tests accounting/accounting_tests integration/integration_tests risk/risk_tests -q -ra
& $taskPython -B -s run_tests.py
```

La suite completa esistente ha i problemi storici documentati e termina con exit code 1. I test nuovi sono nel package isolato, non raccolti dal loader storico. Nessun file esistente deve essere modificato per riprodurre.

Per un secondo processo/seed:

```powershell
$env:PYTHONHASHSEED = '12345'
& $taskPython -B -s -m pytest -p no:cacheprovider research/ER05_B_MULTIBAND_QUALIFICATION/test_multiband_closed_loop.py -vv -rA
```

Per le tracce usare nuove directory di output, preservando quelle pubblicate:

```powershell
$env:PYTHONHASHSEED = '0'
& $taskPython -B -s -m research.ER05_B_MULTIBAND_QUALIFICATION.export_trace --output-dir 'C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/ER05_B_reproduce_seed0'
$env:PYTHONHASHSEED = '12345'
& $taskPython -B -s -m research.ER05_B_MULTIBAND_QUALIFICATION.export_trace --output-dir 'C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/ER05_B_reproduce_seed12345'
```

Confrontare byte/hash di NATIVE_TRACES.json e ECONOMIC_TRACE.md dei due output. Non confrontare i tempi di esecuzione dei log come parte della semantica. Gli ID sono nativi e univoci **all'interno di ciascun runtime**; gli scenari esportati sono runtime indipendenti, distinti dalla chiave esterna del JSON. Non fondere i loro fill o capitale come se appartenessero a un unico portafoglio.
