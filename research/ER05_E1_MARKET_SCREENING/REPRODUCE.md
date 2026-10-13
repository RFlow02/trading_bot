# Esecuzione manuale e verifica offline

Runtime pinned disponibile: Python 3.14.7 in stark_runtime. Avviare dal root trading_bot. Il modo operativo seguente è **pronto per l'utente ma non eseguito dall'assistente**:

```powershell
$taskPython = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$taskOutput = Join-Path $env:USERPROFILE ('Documents/STARK_ER05_E1_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
& $taskPython -B -s -m research.ER05_E1_MARKET_SCREENING.run_screen --public-once --config research/ER05_E1_MARKET_SCREENING/screening_config.json --output $taskOutput
```

Una sola esecuzione, al più quattro GET pubblici, client chiuso; nessuna credenziale, ordine, WebSocket, raccolta periodica o replay economico. Se il percorso output esiste, il programma termina **prima** di aprire un client. Lo schema/config è verificato prima della rete. L'output è al più 20 coppie tecnicamente compatibili o PARTIAL dichiarate; può legittimamente essere più corto o vuoto.

File prodotti:

- `snapshot.json`: input pubblico normalizzato e provenienza/errori; può essere riletto offline.
- `screening.json`: configurazione/hash, gate/counts per tutti i mercati, geometria completa, baseline e shortlist tecnica.
- `shortlist.csv`: tabella di prima consultazione, compresa la qualifica geometrica e il numero dei termini BID/ASK.
- `screening.txt`: lista leggibile e conteggi.

Exit 0 indica elaborazione completa, **non fill/P&L o funding garantito**; exit 2 indica config/input non valido o acquisizione INCOMPLETE/UNAVAILABLE. Si conserva un output strutturato per i fallimenti di acquisizione gestiti. Errori di config/file restano messaggi UNAVAILABLE senza richieste. Book e statistica 24h non sono atomici; controllare gli status/timestamp prima di interpretarli.

Per analizzare uno snapshot già salvato, cambiare solo modo e percorso output:

```powershell
& $taskPython -B -s -m research.ER05_E1_MARKET_SCREENING.run_screen --fixture "$taskOutput/snapshot.json" --config research/ER05_E1_MARKET_SCREENING/screening_config.json --output "$taskOutput-offline"
```

`processing_mode` distingue offline_saved_snapshot da manual_public_once; la provenienza dell'acquisizione originaria rimane intatta. Non si aggiorna il book né la sua data e non si crea il client. Input e configurazione restano necessari: non si tratta di una nuova lettura live.

Esempio totalmente offline con mercati inventati:

```powershell
& $taskPython -B -s -m research.ER05_E1_MARKET_SCREENING.run_screen --fixture research/ER05_E1_MARKET_SCREENING/fixtures/synthetic_snapshot.json --config research/ER05_E1_MARKET_SCREENING/screening_config.json --output "$env:TEMP/er05e1-synthetic-new"
```

Usare ogni volta una directory nuova; nessun output è sovrascritto. L'esempio atteso e pubblicato è in results/demo/, marcato SYNTHETIC_FIXTURE. Tutti i simboli sono fittizi, senza selezione di mercati reali.

Test eseguiti offline:

```powershell
$env:PYTHONHASHSEED = '0'
& $taskPython -B -s -m pytest -p no:cacheprovider -q research/ER05_E1_MARKET_SCREENING/test_screen.py
& $taskPython -B -s -m pytest -p no:cacheprovider -q pair_selection/selector_tests quote_engine/quote_tests research/ER05_E1_MARKET_SCREENING/test_screen.py --ignore=pair_selection/selector_tests/test_live_market_universe.py
& $taskPython -B -s run_tests.py
```

Il file ignorato nel comando pertinente è il test live esplicitamente opt-in, non un test frozen saltato per ottenere verde. Il runner completo mantiene i suoi opt-in originali. Ripetere test e fixture in processi distinti con PYTHONHASHSEED=12345 e confrontare **tutti** i file output: a input/config fissi sono byte-identici. Nessun benchmark economico o dato MEXC live è richiesto per questi comandi.

I metadata/griglia e le API possono cambiare: senza i campi necessari il programma registra UNAVAILABLE e non ricostruisce valori. Il modo pubblico è stato verificato con il parser/client CCXT pinned e HTTP finto; la risposta futura della venue rimane da osservare manualmente. Non cambiare source pin, test o policy esecutive per forzare una shortlist o una suite verde.
