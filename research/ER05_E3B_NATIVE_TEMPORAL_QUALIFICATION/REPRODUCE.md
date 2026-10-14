# Riproduzione offline e interfaccia successiva

Le API della sorgente sono ora market-agnostic. Per constructor, limiti e
compatibilità vedere [GENERALIZATION.md](GENERALIZATION.md); i comandi E2A
seguenti restano validi e producono la stessa evidenza canonica.

Dalla root di `trading_bot`, con il runtime già pinned. Ogni output di acquisizione
qualificata richiede una directory nuova e separata dall'input.

```powershell
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONHASHSEED = '0'
$taskPython = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$taskInput = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e2a/run_20261014_102759'
$taskOutput = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence/er05_e3b_phase12/manual_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
& $taskPython -X utf8 -B -s -m research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.qualify --input $taskInput --output $taskOutput
```

La CLI blocca connessioni socket/DNS, verifica tutti gli hash, legge tutti i frame
incrementalmente, e salva `QUALIFICATION.json` e `audit.sqlite` soltanto nel nuovo
output. Nessuna operazione Paper. Codice uscita 0 per E3B-1 PASS, 1 per un gate
tecnico non soddisfatto; un archivio/pin non valido viene rifiutato prima del replay
L2. Ctrl+C interrompe: l'output parziale non è una qualificazione completa e non
va riutilizzato. Per ripartire scegliere un altro nome, senza modificare l'input.

Test nuovi e regressioni selezionate:

```powershell
& $taskPython -X utf8 -B -s -m pytest -p no:cacheprovider -q research/ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION
& $taskPython -X utf8 -B -s -m pytest -p no:cacheprovider -q market_data/market_tests/test_mexc_d1_decoder.py market_data/market_tests/test_book_adoption.py integration/integration_tests/test_causal_clock.py integration/integration_tests/test_clock_discipline.py research/ER05_E2A_TEMPORAL_ACQUISITION/test_capture.py research/ER05_E3A_MICROSTRUCTURE_QUALIFICATION/test_qualification.py
& $taskPython -X utf8 -B -s run_tests.py
```

Ripetere test nuovi, regressioni e CLI in un secondo processo con
`$env:PYTHONHASHSEED = '12345'`, e nuovo `$taskOutput`. Confrontare gli SHA256 dei
due `QUALIFICATION.json` con `Get-FileHash -Algorithm SHA256`. Non confrontare
durate host o file SQLite come se fossero parte della traccia causale canonica.
La suite generale conserva gli otto negativi storici: vedere TEST_RESULTS e
`results/SUITE_COMPARISON.json`, senza aspettarsi una suite verde.

## API minima per la futura fase 3 (non implementata qui)

1. `NativeSource(input)` verifica l'archivio; il suo iterator è NativeReader.
2. `AvailablePrefix(iter(source), processing_ns=..., processing_ref=...)` espone
   solo `.advance(decision_local_ns)`. I parametri devono essere dichiarati prima
   della run; i dati E2A non identificano il processing originale.
3. Il chiamante passa **tutti e soltanto quei frame** a `OwnedL2.push_frame(...)`,
   con `load_seeds(input, exchange, source.universe)` e
   `AuditIndex(nuovo_path, source.universe)` separato su disco. `view(symbol)` dà validità, nonce, lineage
   e barriera di ricezione del book. Il book rimane nell'owner esistente
   `exchange.orderbooks[symbol]`. ACTIVE e seed ricevuto sono necessari; i tempi
   di disponibilità vanno costruiti dallo scenario, mai dal profiling host.
4. `visibility(observation(...), D, clock=...)` controlla disponibilità, censura
   e compatibilità con il clock dichiarato. PASS condizionale, FAIL e
   NOT_EVALUABLE hanno semantiche distinte; nessun fallback implicito.
5. `order_window(D, clock=..., latency=...)` restituisce intervallo e arrivo
   conservativo oppure NOT_EVALUABLE con None. L'adattatore non può usare il
   limite inferiore come arrivo indipendente da un clock scelto.
6. `require_execution(t)` e `feedback_window(...)` sono verifiche di causalità,
   non generazione o contabilizzazione di fill. Il futuro driver dovrà chiamare
   le API economiche existing e qualificare binding, ACK/cancel/feedback,
   ordinamento degli eventi simultanei e censura in un test d'integrazione.

Il percorso agente resta in receive order. Un eventuale ordinamento venue per
tempo exchange deve usare storage/indice separato ed esplicitare l'ambiguità
intra-batch; non può essere riutilizzato per dare informazioni future all'agente.
Nessun campo di Risk o convenzione di freshness cambia in questa fase.

La fase 3 richiede revisione del protocollo di clock e latenza e test del suo
adattatore, prima di qualunque run economica. E2A da solo non qualifica la
collocazione fisica degli ordini, la completezza dei trade o FIFO.
