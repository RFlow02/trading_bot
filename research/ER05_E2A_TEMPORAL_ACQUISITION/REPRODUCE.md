# ER05-E2A — Comandi manuali

Questi comandi di acquisizione **non sono stati eseguiti da Codex**. Avviare da
PowerShell; lasciare la finestra aperta. Il JSON iniziale congela APR/USDT,
PAID/USDT, SMART/USDT e ETH/USDT per 7200 secondi dopo ACTIVE su tutte le coppie.
L'output va nel repository locale di evidenza, in una directory sempre nuova.

```powershell
Set-Location -LiteralPath 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$e2aPy = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$e2aConfig = 'C:/Users/flavi/Documents/Python/Progetti/trading_bot/research/ER05_E2A_TEMPORAL_ACQUISITION/acquisition_config.json'
$e2aTag = Get-Date -Format 'yyyyMMdd_HHmmss'
$e2aOutput = "C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e2a/run_$e2aTag"
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $e2aPy -B -s -m research.ER05_E2A_TEMPORAL_ACQUISITION.capture --check --config "$e2aConfig"
if ($LASTEXITCODE -ne 0) { throw 'Configurazione ER05-E2A non valida' }
& $e2aPy -B -s -m research.ER05_E2A_TEMPORAL_ACQUISITION.capture --live --config "$e2aConfig" --output "$e2aOutput"
$e2aExit = $LASTEXITCODE
Write-Output "ER05-E2A exit=$e2aExit output=$e2aOutput"
& $e2aPy -B -s -m research.ER05_E2A_TEMPORAL_ACQUISITION.capture --verify --output "$e2aOutput"
Get-Content -LiteralPath "$e2aOutput/SUMMARY.json" -Raw
```

Il primo comando è solo controllo offline: non crea Exchange o directory di run.
Solo `--live` avvia connessioni. Exit 0 significa finestra conclusa; 130 significa
interruzione; 2 indica errore o input non valido. Controllare SUMMARY e summary
nativa, anche se la verifica degli hash passa. Feed e trade restano NOT_QUALIFIED;
FIFO resta NOT_VALIDATED.

Per interrompere premere **Ctrl+C una sola volta** nella stessa finestra e
attendere il ritorno del prompt. Il collector ferma i task, chiude il collegamento,
draina recorder e tap, salva il prefisso incompleto e calcola gli hash. Un secondo
Ctrl+C o la chiusura forzata della finestra possono impedire il manifest: conservare
i file come UNSEALED e non interpretarli come finestra conclusa. Non riprendere
scrivendo nella stessa directory.

Nessun riavvio automatico. Dopo outage/errore usare, solo manualmente, un nuovo tag;
è una sessione distinta e i due intervalli non vanno collegati come book continuo.
Con errore 429/418 attendere almeno Retry-After e fermare altre richieste sullo
stesso IP prima di riprovare. Non usare credenziali o variabili di account.

Per un altro esperimento copiare il JSON fuori dal dossier, cambiare `symbols`,
`benchmark` e/o `duration_seconds`, quindi passare il nuovo file a `--config`.
Il collector archivia la configurazione effettiva prima di connettersi. Massimo
10 coppie USDT, ciascuna valida Spot; `benchmark` deve essere una coppia selezionata
o null. Non sostituire in corsa le coppie congelate dell'esperimento iniziale.

Test offline riproducibili, dalla medesima root:

```powershell
$env:PYTHONHASHSEED = '0'
& $e2aPy -B -s -m pytest -p no:cacheprovider -q research/ER05_E2A_TEMPORAL_ACQUISITION/test_capture.py
$env:PYTHONHASHSEED = '12345'
& $e2aPy -B -s -m pytest -p no:cacheprovider -q research/ER05_E2A_TEMPORAL_ACQUISITION/test_capture.py
$env:PYTHONHASHSEED = '0'
& $e2aPy -B -s -m pytest -p no:cacheprovider -q market_data/market_tests replay/replay_tests research/research_tests/test_mexc_market_capture.py research/research_tests/test_mexc_validated_capture.py research/research_tests/test_mexc_feed_evidence_analysis.py --ignore=market_data/market_tests/test_live_observer.py --ignore=market_data/market_tests/test_live_multi_profile.py --ignore=market_data/market_tests/test_live_entry_mid_alignment.py --ignore=market_data/market_tests/test_ccxt_stream.py --ignore=market_data/market_tests/test_multi_stream.py
& $e2aPy -B -s run_tests.py
```

Gli ignore riguardano esclusivamente script live opt-in, nessun test deterministico
è escluso per ottenere risultati verdi. Il runner generale rimane invariato e non
scopre questo package sperimentale: i test nuovi sono eseguiti separatamente.
L'ultima suite generale ha gli otto negativi storici, non è verde; confronto nei risultati.
