# Test eseguiti e riproducibilità

## Baseline e FULL finale

| Run | Commit sorgenti | Test | PASS / SKIP | Moduli | Secondi runner / harness |
|---|---|---:|---:|---:|---:|
| Baseline |62947389807bdb46c33b56a16f176a427ffd67ea|4547|4544 /3|276|327.44 /327.88|
| Finale congelata |a4c69a619b5d420d2eff069ce88f0b959de2c90c|4571|4568 /3|280|314.06 /320.23|

Entrambe exit0, failing=[], fixture_errors=[], identity_problems=[],
source_changed=[]. Ambiente effettivo Python3.14.7, SQLite3.54.0, CCXT4.5.78.
I tempi sono singole osservazioni, non un confronto prestazionale controllato.

Il confronto ufficiale legge report **e tutti i worker NDJSON**:4547identità
preservate con stesso stato,24aggiunte,0rimosse,0cambi di stato. Il campo
identical=false è atteso perché ci sono nuovi test. La baseline è confrontata
anche con il precedente run4547archiviato: identical=true.

I tre skip sono preesistenti e identici:

- test_g2_bounded_checkpoint.V3IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay
- test_long_run_bounded_v4.V4IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay
- test_long_run_bounded_v4.V4TrialDiagnosticsTests.test_v3_rows_equal_v2_rows_except_the_declared_state_commitment

Gli ID completi e i motivi originali sono nei report/worker. Nessun test precedente
è modificato, indebolito o saltato. Eseguite le FULL su checkout immutabili;
receipt/documentazione aggiunte soltanto dopo il freeze verificato.

## Prove mirate e RED/GREEN

| Prova | RED originale | GREEN | Limite della conclusione |
|---|---|---|---|
|Q04 import puro|ImportError UNNECESSARY_VENUE_IMPORT su629|Import bloccati + funzioni pure funzionanti|Research/CLI, non tutta la catena Paper senza CCXT|
|Q04 equivalenza|12funzioni nei moduli originali|Stessi AST/signature/default, stesse riesportazioni|Sede `__module__` e source pin cambiano deliberatamente|
|Q06 confine|118ms→target1118ms→futuro1368ms rifiutato|250ms accettati,+1ns rifiutato; ±1ns e uptime diversi|Bug confermato, non causa dimostrata dei missing storici|
|Q06 tracce|Capacità diagnostica assente|11test, cause, causalità, dedup/conflitti, censura e cap|RED di assenza modulo != bug del matcher su dati reali|
|Q05 lower bound|Capacità diagnostica assente|7test,200oracle completi, scale/confini/UNKNOWN/provenance|Non prova la geometria dei bucket Hyperliquid|
|Q07 quarantena|Capacità distinta assente; parser nativo rifiuta spread|4test, schema preciso e malformati/versioni|Parser nativo continua correttamente a rifiutare il profilo diverso|

La batteria finale mirata comprende59test ed è passata prima del nuovo feed in
36.007s:24nuovi e35precedenti V2 HL. Include il positivo end-to-end sintetico
su due coppie, accounting riconciliato e replay, con V1 non invocabile.
I nuovi24ID sono elencati in REGRESSION_IDENTITIES.json.

Non vengono inventati run RED per limiti strutturali. Q05/Q07 hanno riproduzione
dei raw e RED di capacità assente; il rifiuto dello schema aggregato non è una
corruzione del contratto nativo. Log di calibrazione iniziale dei test non sono
presentati come difetti produttivi.

## Dati conservati, differenziali e risorse

- 74hash consegna precedente e66hash review verificati con commit corretti; CRC
  degli archivi usati verificati. INPUT_INTEGRITY.json distingue le versioni.
- Tre capture nativi ricostruiti due volte con i loro sorgenti originali,
  ottenendo esattamente tutti i digest attesi. NATIVE_REPLAY_*.json documenta
  input/source/readout e shortlist vuota.
- 434outcome dei tre studi storici spiegati individualmente. Integer/native
  differential:0disaccordi; corrected_core_changes=[] e summary identici.
- 240snapshot full precision con lower bound esatto separato;24risposte aggregate
  storiche in quarantena, HTTP200e rifiuti originali conservati.
- Teorema condizionale su intervalli certificati:1000oracle sintetici,0sovrastime.
  Il codice esplicita quantizzatore sintetico e assunzioni mancanti per HL:
  non viene chiamato un adapter HL qualificato.
- Nuovo smoke12s:63frame/62eventi,60trade iniziali esclusi come pre-window,
 0errori builder e replay esatto. Stessi raw su baseline e candidato:
 0differenze negli outcome/core o coverage,8outcome totali,1valido,1censurato,
 6missing. Nessuna selezione o sessione Paper positiva.
- CPU.421875s,RSS massima campionata60444672byte,coda3; drift max1ms,
  trasporto→bus max1ms,bus→worker max7ms. Footprint studio completo2007821byte.
  Non sono limiti OS o SLA di rete.6REST successive tutte200,4aggregate con spread.

L'errore iniziale nello script di lancio pubblico avviene all'import, prima di
creare lo studio o aprire la rete; il log è conservato. Il piano effettivo ha
un solo tentativo, nessun capture fallito sostituito.

## Comandi di riproduzione

Usare un clone isolato, Python3.14.7 e le dipendenze già qualificate. Le
destinazioni devono essere esterne al repository e nuove. Nessun file ambiente
o credenziale è necessario.

```powershell
python -B -s -m tools.run_suite FULL --jobs 8 --output C:\stark_evidence\full_new
python -B -s -m unittest research.research_tests.test_hyperliquid_root_cause research.research_tests.test_hyperliquid_forensics market_data.market_tests.test_hyperliquid_visible_depth market_data.market_tests.test_hyperliquid_aggregate_quarantine -v
python -B -s docs/HYPERLIQUID_ROOT_CAUSE_V1/ROOT_CAUSE_EVIDENCE/reproduction/boundary_markout_probe.py C:\stark_checkouts\baseline
python -B -s docs/HYPERLIQUID_ROOT_CAUSE_V1/ROOT_CAUSE_EVIDENCE/reproduction/boundary_markout_probe.py C:\stark_checkouts\corrected
python -B -s docs/HYPERLIQUID_ROOT_CAUSE_V1/ROOT_CAUSE_EVIDENCE/reproduction/test_decoupling.py C:\stark_checkouts\corrected
```

Estrarre SUITE_WORKER_STREAMS.zip fuori dal checkout e usare
`python -B -s -m tools.compare_runs DIR/baseline DIR/final`.
Accettazione regressioni: only_in_reference=[] e status_changed=[].

Per l'analisi completa, copiare reproduction/ in una cartella di lavoro esterna;
creare lì baseline@6294738, checkout@branch corrente, capsule_991@9915031 e
capsule_4e8@4e8d838. I nomi directory sono quelli attesi dai relativi script.
Eseguire forensic_saved.py: estrae gli ZIP storici già versionati, verifica i
digest, genera tracce e confronti senza qualificare retroattivamente i capture.
Poi replay_capsule.py CHECKOUT PUBLIC_SMOKE/RELEASE_SMOKE/FINAL_GATE_PROBE sul
checkout appropriato. Questi script non aprono connessioni di mercato.

PUBLIC_CORRECTED.zip si ricostruisce nel checkout corretto con la CLI nativa
`research.run_hyperliquid_v2 evaluate`, piano design/plan.json, SHA dei suoi byte
e research/ estratti. L'hash piano è
`b69504be3f1a9631a58709391f9caac329e5155b4fcb18f353ceaba130f54812`;
readout canonico atteso
`064b405e73f18fe1dbc0335247626e99809ab55f3eb7accbab2af9d2c71fc132`.
I vecchi capture richiedono i source pin originali. Non editarli per farli passare.

Non rilanciare new_public_smoke.py come parte del replay offline: contiene un
nuovo piano futuro e chiamate pubbliche. È conservato come codice dell'esperimento
effettivamente eseguito, con timeout180s applicato dal launcher esterno.

## Non dimostrato

Nessun test di redditività, campagna statistica lunga, qualificazione di bucket
aggregati, Paper positivo su mercato reale, L4 reale, nodo installato, fault WAN
prolungato, OOM/power loss fisico o gateway decentralizzato live. Nessuna
asserzione di indipendenza o missingness non informativa da soli test software.
Nessun wallet, ordine, firma, private endpoint o trasferimento eseguito.
