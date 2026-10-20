# Evidenze di verifica

Per ricontrollare ogni identità, estrarre `evidence/review_final_frozen/ALL_SUITE_WORKER_STREAMS.zip`
in una cartella esterna: contiene report e tutti gli stream NDJSON originali dei
quattro run, nelle directory baseline/feature/review_first/final. Dal checkout:
`python -B -s -m tools.compare_runs DIR/baseline DIR/final --output DIFF.json`.
Il codice di uscita segnala anche le24identità aggiunte; il criterio di regressione
qui è zero only_in_reference e zero status_changed, non totali uguali.

Per il replay pubblico, estrarre `PUBLIC_RAW_CAPTURE.zip`, calcolare il SHA256
dei byte di `design/plan.json` e usare `research.run_hyperliquid_v2 evaluate`
con quel piano/hash e la directory `research` estratta. Usare gli stessi sorgenti
produttivi del branch; versioni precedenti hanno manifest differenti e vengono
rifiutate. Le due sonde `reproduce_*probe*.py` possono scrivere risultati in un
nuovo percorso esterno specificato come unico argomento; nessuna apre feed.

## Esito definitivo review

| Run congelato | Test | ok / skip | Tempo | Regressioni rispetto alle4512baseline |
|---|---:|---:|---:|---|
| baseline b5f2047 |4512|4509 /3|356.369s|riferimento|
| feature_frozen |4527|4524 /3|354.978s|0rimosse,0cambi di stato|
| review_frozen, prima del bind profilo V2 |4534|4531 /3|377.534s|0rimosse,0cambi di stato|
| review_final_frozen |4536|4533 /3|371.198s|0rimosse,0cambi di stato|

Ultima FULL:275moduli,24identità aggiunte (15feature +9review), zero failing,
zero identity problems. Tutti i run:exit0 e source_changed vuoto. Nessun test
legacy modificato. Confronto feature→review:15feature mantenute,9nuove,stessi
esiti delle precedenti. Le sonde esterne red/green e il loro codice portabile
sono in `evidence/review_final_frozen/`. R01/R02/R03 e R07 hanno riproduzioni red
antecedenti ai rispettivi fix; per gli altri casi non si inventa un run red.

L'ultimo test positivo dimostra anche PLACE/ACK/fill sintetici su due coppie,
contabilità RECONCILED, capitale totale<=2000 e replay esatto di selezione e
esecuzione. `HyperliquidObserver.evaluate` è reso non chiamabile durante questa
prova. Non è un backtest con rendimenti utilizzabili o una stima di fill probability.

## Prove pubbliche della revisione

- Prima review:3finestre15s COMPLETE,173frame,172eventi normalizzati. Replay
  ricostruito due volte identico. Studio precedente al bind finale del profilo,
  conservato in `evidence/review_frozen/PUBLIC_RAW_CAPTURE.zip`.
- Codice definitivo, in parallelo alla FULL:198frame,199eventi. I capture sono
  completi ma una finestra ha mancato il contratto delle deadline checkpoint;
  il builder restituisce DATA_INVALID. Nessuna promozione. Studio rifiutato
  conservato in `PUBLIC_UNDER_FULL_LOAD_REJECTED.zip`, non sostituito nella sua
  campagna né aggregato ai dati successivi.
- Codice definitivo dopo la FULL, piano separato:3finestre15s COMPLETE,
  **155frame e155eventi normalizzati**, nessun errore del builder. Raw wire,
  checkpoint e seal verificati; due ricostruzioni esattamente identiche al
  readout della raccolta. Piano byte SHA
  `3dd91330f73b831bdea8e8eb3323dd066ebb3163b06b7506d9a6c34707df3b67`;
  digest canonico readout
  `a6c60d2030a5be6910d1efb4fa5c75666aedc21d54cd1d5829c781b1f39fcc9f`.

Lo strumento osservato è `@142`, UBTC/USDC, con identità tokenID del piano.
30trade storici pre-window per finestra rimangono raw e non diventano proxy;
i proxy in-window sono1,3,4. La depth20livelli non copre la banda10bps, quindi
coverage full-band=0 in tutte le finestre: nessun padding o riduzione a posteriori.
Uno stesso regime UTC e dati troppo brevi, ipotesi UNKNOWN e natura non classificata
impediscono la qualifica. Stato V2 CAMPAIGN_INVALID, shortlist vuota,0sessioni
Paper pubbliche e0ordini venue. I test positivi Paper restano dichiaratamente sintetici.

V1 e V2 sono confrontati sui medesimi raw: nessun candidato V1 ammesso in queste
finestre, nessun V2 qualificato. Nessuna superiorità economica misurata, nessun
follow-up per falsi candidati e nessun Paper P&L pubblico qualificato.

La receipt finale in config viene generata **dopo** la FULL esclusivamente per
il codice/profilo offline nominato. Prima di generarla vengono ricontrollati tutti
i byte produttivi contro il manifest congelato; nessun sorgente è cambiato dopo
la FULL. Source manifest normalizzato:
`402a5c79d94cafe74b4ef1e9678b0cb0af5fe8318698cf3eeb0110dd850e5e2d`;
profilo V2:`231103d5285d180e7435a0ce4e52e594aa17eff91103e567c596ca254d9ff3ef`.
La promozione richiede ancora evidenze reali V2 autentiche e tutti i gate nativi;
questa metadata di release non certifica indipendenza, missingness o edge.

Repository originale:master07b461f,1934file e stato completo delle modifiche
locali invariati rispetto al manifest precedente. Il lavoro è in un clone separato.
Nessun file sotto sources/ è stato modificato.

Runtime effettivo Python3.14.7, SQLite3.54.0, CCXT4.5.78, aiohttp3.14.3.
La baseline `b5f2047` è stata eseguita in un clone separato e immutabile:
FULL4512 test,4509ok,3skip,273moduli,356.369s, exit0, nessun file cambiato.
Gli skip sono preesistenti nelle suite recovery V3/V4, non introdotti qui.

Test mirati dopo correzioni adapter:82test,65.776s, PASS. Comprendono V2 HL,
selector/evidence/readiness V2 MEXC e CLI legacy. Evidenza esterna locale:
`hl_v2_migration_20261020/targeted_round2.log`. I successivi test di limite risorse,
ID, costi e payload sono inclusi nella FULL finale e nei suoi stream per identità.

La fixture nuova non è un mercato reale: 3 finestre90s,2regimi sintetici,
due strumenti, full snapshots/BBO/trades con clock separati, candele15m chiuse,
depth variabile per non inventare replenishment su book costante. Produce >=20
blocchi per lato/orizzonte. Cattura SQLite sigillata e builder autentico, non
JSON shadow costruito manualmente. Il replay è identico byte per byte sullo
stesso input. Il test end-to-end vieta HyperliquidObserver.evaluate e verifica
due sessioni U1, capitale complessivo<=2000 e replay selection/execution esatto.

I test negativi verificano gap, book crossed, clock futuri/regressivi, wire hash,
ID duplicati/conflittuali, no freshness da duplicati/deadline, finestre assenti,
piano alterato, sorgenti/provenance, quote token, path escape, fee sottostimate,
min-notional e costi estremi, checkpoint manipolati e classi ignote/tokenizzate.
Le batterie native preservate coprono autocorrelazione, vacuità, overlap, regimi,
censura, median CI, strict entry, known_at e causalità delle tre griglie.

## Red/green durante lo sviluppo

- Primo test offline: sandbox Windows negava le sottocartelle temporanee.
  Rieseguito con ambiente di test appropriato; non è stato aggirato un test.
- Payload checkpoint con tuple: il journal JSON nativo lo rifiutava. Correzione
  nell'adapter a copie JSON; nessuna modifica del DurableJournal.
- Fixture costante: seven gates PASS ma replenishment UNKNOWN, quindi non
  rankable/candidate. Fixture variabile per provare il percorso positivo; il
  comportamento sui dati costanti rimane il rifiuto nativo corretto.
- Receipt sintetica legata al profilo precedente: Registry rifiutava. La fixture
  ora emette una receipt del proprio profilo preciso; nessun gate indebolito.
- Prima acquisizione pubblica esplorativa:0frame,tre finestre UNAVAILABLE, causa
  `ctypes.ArgumentError` nell'handle RSS64bit Windows. Corretto argtypes WinAPI,
  test sul processo reale e diagnostica delle eccezioni TaskGroup. Dati falliti
  conservati come studio distinto, mai aggregati per ottenere una qualifica.

## FULL e dati pubblici

FULL feature:4527test,4524ok,3skip,274moduli,354.978s, exit0. Sorgenti invariati
durante il run. Confronto per identità:4512legacy mantenute con lo stesso stato,
15nuove,0rimosse,0cambi di esito. Report e manifest in `evidence/feature_frozen/`.

La seconda prova pubblica ha registrato il prefix raw, ma tutte e tre le finestre
sono UNAVAILABLE per `HL_RESEARCH_SOURCE_CLOCK_INVALID`: il primo pacchetto trades
contiene storia di circa100s precedente alla finestra. Non è una qualifica live.
Output DATA_INVALID, shortlist vuota,0sessioni Paper/ordini venue. Piano byte SHA
`7369a384fa8ca2897c1f4d5b11de4d1722b61570de8e9a8ac0e1b7648757ab51`.
Il dataset fallito e il primo tentativo RSS sono conservati negli ZIP di evidenza.

Le sonde strutturali esterne hanno inoltre riprodotto: coverage8/90 invece di3/90
quando il dato arriva già vecchio5s con freshness8s; e idoneità economica nominale
senza ricontrollo sul budget effettivamente assegnato. Questi difetti restano
esplicitamente aperti su questa feature e vengono corretti nel branch di review,
con red/green separato. FULL verde da sola non li identifica.

I report finali, l'identità di ogni test e il confronto baseline/candidato sono
conservati in `evidence/`. Nessun test legacy viene modificato o rimosso.
La FULL viene eseguita dopo staging, su tutto il checkout congelato; manifest
prima/dopo confrontati. Solo dopo il termine vengono aggiunte le evidenze docs.

Le raccolte pubbliche sono esplicitamente EXPLORATORY, piano/hash prima dei feed,
non qualifiche statistiche né prove economiche. Tre finestre15s nello stesso
regime non soddisfano il protocollo V2. Nessuna coppia deve essere promossa.
I risultati e i digest effettivi vengono pubblicati separatamente; le finestre
fallite rimangono tali. Non si dichiara eseguita una campagna di ore/giorni.

Le suite offline sono avviate con ambiente allowlist senza credenziali e audit
hook che blocca socket esterni; subprocess `-E` ignora PYTHONPATH e non eredita
l'hook. Questi percorsi sono già test offline, ma l'hook non è un firewall OS.
I soli feed di rete intenzionali sono le prove pubbliche dichiarate, separate.
