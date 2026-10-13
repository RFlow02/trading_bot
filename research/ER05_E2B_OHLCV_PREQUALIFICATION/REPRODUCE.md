# ER05-E2B — Esecuzione manuale

Questi comandi di download non sono stati eseguiti da Codex. La prima modalità
legge il file reale completo ER05-E1 e lo snapshot di metadati già salvato.
Non aggiorna la shortlist, non acquisisce nuove quotazioni e non avvia ER05-E2A.

```powershell
Set-Location -LiteralPath 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$e2bPy = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$e2bConfig = 'C:/Users/flavi/Documents/Python/Progetti/trading_bot/research/ER05_E2B_OHLCV_PREQUALIFICATION/ohlcv_config.json'
$e2bScreening = 'C:/Users/flavi/Documents/Python/Progetti/trading_bot/ER05_E1_live_01/screening.json'
$e2bMetadata = 'C:/Users/flavi/Documents/Python/Progetti/trading_bot/ER05_E1_live_01/snapshot.json'
$e2bTag = Get-Date -Format 'yyyyMMdd_HHmmss'
$e2bSource = "C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e2b/run_$e2bTag"
$e2bAnalysis = "$e2bSource-analysis"
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --check --config "$e2bConfig" --screening "$e2bScreening" --metadata "$e2bMetadata"
if ($LASTEXITCODE -ne 0) { throw 'Check ER05-E2B fallito; nessun download avviato' }
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --live --config "$e2bConfig" --screening "$e2bScreening" --metadata "$e2bMetadata" --output "$e2bSource"
$e2bExit = $LASTEXITCODE
Write-Output "Download ER05-E2B exit=$e2bExit output=$e2bSource"
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --verify --input "$e2bSource"
if ($LASTEXITCODE -ne 0) { throw 'Bundle non verificato: non analizzare' }
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --analyze --input "$e2bSource" --output "$e2bAnalysis"
Get-Content -LiteralPath "$e2bAnalysis/REPORT.md"
```

`--check` è totalmente offline; prevede 21 simboli, 84 richieste, 1439 barre 1m e
287 barre 5m per coppia. Solo `--live` apre il client. Nessuna chiave o credenziale
necessaria. Directory input/output nuove e separate: non viene sovrascritto
alcun file. Il cutoff resta quello del 13 ottobre anche se si esegue più tardi.

Se manca il file completo dello screening, usare l'estratto esplicito con
provenienza, verificato sullo stesso cohort congelato:

```powershell
$e2bUniverse = 'C:/Users/flavi/Documents/Python/Progetti/trading_bot/research/ER05_E2B_OHLCV_PREQUALIFICATION/frozen_universe.json'
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --check --config "$e2bConfig" --universe "$e2bUniverse"
if ($LASTEXITCODE -ne 0) { throw 'Input esplicito non valido' }
$e2bFallbackTag = Get-Date -Format 'yyyyMMdd_HHmmss'
$e2bFallback = "C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e2b/explicit_$e2bFallbackTag"
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --live --config "$e2bConfig" --universe "$e2bUniverse" --output "$e2bFallback"
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --verify --input "$e2bFallback"
if ($LASTEXITCODE -ne 0) { throw 'Bundle esplicito non verificato' }
& $e2bPy -X utf8 -B -s -m research.ER05_E2B_OHLCV_PREQUALIFICATION.cli --analyze --input "$e2bFallback" --output "$e2bFallback-analysis"
```

Per interrompere: **Ctrl+C una sola volta**, poi attendere il prompt e la chiusura
del client. Exit 130 conserva un prefisso INTERRUPTED e il manifest se il disco è
scrivibile. Exit 2 segnala errore/INCOMPLETE, exit 0 acquisizione finita o analisi
scritta: non significa feed completo, metriche tutte disponibili o edge. È
possibile analizzare offline un prefisso verificato: il report manterrà tutte le
42 righe e i buchi, senza selezionare soltanto le coppie scaricate con successo.
Un secondo Ctrl+C o una chiusura forzata possono impedire il seal: non analizzare
un bundle senza manifest verificabile. Nessuna ripresa automatica o append al
vecchio output; dopo 429/418 rispettare Retry-After prima di un eventuale nuovo run.

Budget/richieste/timeframe/cutoff/lookback sono nel JSON. Il piano deve rientrare
in max_requests o la rete non parte. Un altro cutoff/lookback è un altro campione
esplicito; non cambiare i 20 simboli o riordinare l'universo per farlo apparire
migliore. La validazione indipendente futura va definita prima dei suoi risultati.

Test offline riproducibili dalla root, dopo avere impostato `$e2bPy`:

```powershell
$env:PYTHONHASHSEED = '0'
& $e2bPy -X utf8 -B -s -m pytest -p no:cacheprovider -q research/ER05_E2B_OHLCV_PREQUALIFICATION/test_ohlcv.py
$env:PYTHONHASHSEED = '12345'
& $e2bPy -X utf8 -B -s -m pytest -p no:cacheprovider -q research/ER05_E2B_OHLCV_PREQUALIFICATION/test_ohlcv.py
$env:PYTHONHASHSEED = '0'
& $e2bPy -X utf8 -B -s -m pytest -p no:cacheprovider -q pair_selection/selector_tests market_data/market_tests research/research_tests/test_discovery_input_export.py research/research_tests/test_pair_selection_market_history.py research/ER05_E1_MARKET_SCREENING/test_screen.py research/ER05_E2A_TEMPORAL_ACQUISITION/test_capture.py --ignore=pair_selection/selector_tests/test_live_market_universe.py --ignore=market_data/market_tests/test_live_observer.py --ignore=market_data/market_tests/test_live_multi_profile.py --ignore=market_data/market_tests/test_live_entry_mid_alignment.py --ignore=market_data/market_tests/test_ccxt_stream.py --ignore=market_data/market_tests/test_multi_stream.py
& $e2bPy -X utf8 -B -s run_tests.py
```

Gli ignore sono soltanto script live opt-in. Il runner generale non scopre il nuovo
package sperimentale: i suoi test vengono eseguiti separatamente. Nessun test
frozen è saltato/indebolito per ottenere un risultato verde. Suite generale con
gli otto negativi storici, dettagli in TEST_RESULTS.md e results/.
