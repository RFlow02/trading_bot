# Riproduzione offline ER05-E3A

Ambiente dell'acquisizione, senza modifiche di CCXT o degli owner:

```powershell
Set-Location -LiteralPath 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$e3aPy = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$e3aInput = 'C:\Users\flavi\Documents\Python\Progetti\stark_evidence\er05_e2a\run_20261014_102759'
$e3aConfig = 'C:\Users\flavi\Documents\Python\Progetti\trading_bot\research\ER05_E3A_MICROSTRUCTURE_QUALIFICATION\audit_config.json'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONHASHSEED = '0'
& $e3aPy -B -s -m pytest -p no:cacheprovider -q research/ER05_E3A_MICROSTRUCTURE_QUALIFICATION/test_qualification.py
$e3aTag = Get-Date -Format 'yyyyMMdd_HHmmss'
$e3aOutput = "C:\Users\flavi\Documents\Python\Progetti\stark_evidence\er05_e3a\audit_$e3aTag"
& $e3aPy -B -s -m research.ER05_E3A_MICROSTRUCTURE_QUALIFICATION.analyze --input $e3aInput --output $e3aOutput --config $e3aConfig
if ($LASTEXITCODE -ne 0) { throw 'Audit non completato: nessuna qualificazione implicita' }
Get-Content -LiteralPath "$e3aOutput\AUDIT.json" -Raw | ConvertFrom-Json | Select-Object gate,session_id,qualified_stateful_replay_windows
```

Exit 0 significa audit completato. Non significa `REPLAY_READY`: leggere `gate`
e tutti i controlli nel JSON. Un errore, input diverso, sorgenti diversi o output
già esistente interrompono l'esecuzione. Non riusare una directory parziale.
Non sono disponibili flag live e la guardia rifiuta anche socket loopback.

## Determinismo

Due run finali sono state predisposte in processi indipendenti, stessa configurazione
e sorgenti, seed 0/12345, output distinti `...audit_03` e `...audit_04`.
Per una nuova verifica usare altri due nomi, poi confrontare:

```powershell
$e3aFirst = 'C:\Users\flavi\Documents\Python\Progetti\stark_evidence\er05_e3a\run_20261014_102759_audit_03'
$e3aSecond = 'C:\Users\flavi\Documents\Python\Progetti\stark_evidence\er05_e3a\run_20261014_102759_audit_04'
Get-FileHash -LiteralPath "$e3aFirst\AUDIT.json","$e3aSecond\AUDIT.json" -Algorithm SHA256
```

Il confronto considera anche ogni file di intervalli, WIRE_AUDIT e HEALTH_AUDIT.
SQLite è un indice operativo: si confronta l'evidenza JSON, non il layout fisico
dei suoi byte. Le durate dei test/processi non sono evidenza microstrutturale.

## Regressioni pertinenti

```powershell
$env:PYTHONHASHSEED = '12345'
& $e3aPy -B -s -m pytest -p no:cacheprovider -q research/ER05_E3A_MICROSTRUCTURE_QUALIFICATION/test_qualification.py research/ER05_E2A_TEMPORAL_ACQUISITION/test_capture.py market_data/market_tests/test_mexc_d1_decoder.py market_data/market_tests/test_mexc_causal_driver.py replay/replay_tests/test_raw_market_recovery.py
$env:PYTHONHASHSEED = '0'
& $e3aPy -B -s run_tests.py
```

Il runner frozen non scopre il package E3A: i test nuovi si eseguono separatamente.
Gli otto negativi storici della suite generale sono riportati in TEST_RESULTS,
senza skip o modifica di test/pin. Nessun esperimento di replay storico ER05-C/D3
è lanciato; il confronto di compatibilità resta un audit del codice e dei contratti.

## Output

| File esterno | Contenuto |
| --- | --- |
| `AUDIT.json` | Gate formali, metriche per coppia, limiti, finestre e stati originari |
| `WIRE_AUDIT.json` | Prefix receive, hash payload, seed, versioni e controlli del reducer originale |
| `HEALTH_AUDIT.json` | Campioni di recency E2A, inclusa trade silence; non completezza |
| `intervals_SYMBOL_USDT.jsonl` | Ogni intervallo locale PASS/censurato con reason e copertura reference |
| `simultaneous_local.jsonl` | Intersezione locale delle quattro coppie, streaming |
| `simultaneous_reference_band.jsonl` | Intersezione con tutte le sei distanze dentro banda |
| `binding_index.sqlite` | Indice su disco: nonce/top, trade osservati, molteplicità e duplicati esatti |
| `SOURCE_BASELINE.json` | Hash degli owner, verificati invariati a fine audit |
| `INPUT_VERIFICATION_BEFORE/AFTER.json` | Manifest originale verificato prima/dopo, senza modificarlo |
| `DETERMINISTIC_DIGEST.json` | Digest del report e preservazione input/owner |

La memoria non trattiene il dataset: una riga/record alla volta, quattro book owned,
copie correnti entro il cap di registrazione, buffer di bootstrap limitati, 1024
digest recenti, statistiche scalari/istogrammi fissi e cache SQLite da 2 MiB.
L'indice e gli intervalli crescono su disco. I cap tecnici sono in configurazione;
un cap di audit non dimostra un gap del feed.

## Semantica temporale

Gli intervalli sono `[start_ns,end_ns)` sull'asse monotonic originale. La disponibilità
adottata per i record normalizzati è `writer_dequeued_monotonic_ns`, limite superiore
conservativo del record già costruito. Ogni stato è tenuto solo fino a una nuova
osservazione, invalidazione o expiry di freschezza. Nessun riordino exchange o
interpolazione dei clock. Gli estremi receive/UTC originali restano nel report.
La cattura contiene anche startup/cleanup: le durate locali non sono forzate a 7200 s
e non ricostruiscono l'istante esatto del gate del collector, non archiviato come record.

Un fingerprint numerico uguale non viene deduplicato come trade economico. La
molteplicità è confrontata con i raw già ricevuti; la mancanza di ID normalizzati
rimane NOT_EVALUABLE. Il tempo di receive wire non viene spacciato per available_at
del driver causale. Nessun evento dopo il cutoff può soddisfare un binding precedente.
