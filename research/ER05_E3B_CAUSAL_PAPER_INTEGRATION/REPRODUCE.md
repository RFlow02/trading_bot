# Riproduzione ER05-E3B-3

Runtime pinned Python 3.14.7 / SQLite 3.54.0, CCXT 4.5.78. Nessun aggiornamento
dei package, credenziale o endpoint. La CLI blocca socket e DNS e rifiuta output
esistenti o sovrapposti al dataset. Il gate A è obbligatorio prima del catalogo.

```powershell
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONHASHSEED = '0'
$taskPython = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$taskInput = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e2a/run_20261014_102759'
$taskOutput = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e3b3/manual_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
& $taskPython -X utf8 -B -s -m pytest -p no:cacheprovider -q research/ER05_E3B_CAUSAL_PAPER_INTEGRATION
& $taskPython -X utf8 -B -s -m research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.cli --input $taskInput --protocol research/ER05_E3B_CAUSAL_PAPER_INTEGRATION/PROTOCOL.json --output $taskOutput
```

Il default usa i simboli presenti nel namespace sigillato. `--symbols` ammette
un sottoinsieme esplicito, mai uno sconosciuto. Per altre acquisizioni predisporre
un protocollo esplicito con manifest hash, ancore, horizon, finestre, cap, fee e
capitale della relativa valuta; non cambiare retroattivamente il protocollo della
run corrente. Il JSON completo viene congelato nell'output prima dei risultati.
L'ancora E2A fornita è una finzione di scenario dichiarata, non un clock misurato.

Le due finestre sono 15 s e 300 s dall'ancora locale, warmup iniziale 5 s,
decisioni ogni 1 s, richiesta kill finale e drain 2 s. Questi parametri sono
un controllo tecnico, non una ricerca di parametri ottimali. Tutti i mercati
completano il gate breve prima di iniziare il gruppo esteso. Non si avvia E3B-4.

Ctrl+C interrompe e conserva FAILURE/PARTIAL_FAILURE: output incompleto e runtime
invalidi. Ripartire in una nuova directory. Il processo verifica l'intero archivio
e gli ID prima delle run; non legge soltanto il frammento normalizzato o la banda
del recorder. Gli indici SQLite sono diagnostici su disco e non vanno committati.

Ogni mercato/finestra salva `SUMMARY.json` e `TRACE.json.gz`. La gzip ha mtime=0;
`trace_sha256` riguarda il JSON decompresso canonico, senza profiling host.
Ripetere con hash seed 12345 e un nuovo output; confrontare hash e byte delle
tracce e di VALIDATION. Durate host e STAGE_A.log non sono contenuto canonico.

Regressioni pertinenti e suite generale:

```powershell
& $taskPython -X utf8 -B -s -m pytest -p no:cacheprovider -q integration/integration_tests/test_paper_closed_loop.py integration/integration_tests/test_paper_decision_cycle.py integration/integration_tests/test_paper_feedback_cycle.py integration/integration_tests/test_risk_paper_closed_loop.py integration/integration_tests/test_er05d3_frozen_contracts.py paper_execution/paper_tests research/ER05_B_MULTIBAND_QUALIFICATION research/ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION
& $taskPython -X utf8 -B -s run_tests.py
```

La suite generale viene confrontata con i 2 FAIL e 6 ERROR storici nominativi;
non si dichiarano verdi quei negativi e non si modifica il discovery utente.
I test research sono eseguiti separatamente. Il confronto completo e le invocazioni
effettive sono nei risultati allegati al report.
