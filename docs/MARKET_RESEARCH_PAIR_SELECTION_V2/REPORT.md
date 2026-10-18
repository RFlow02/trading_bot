# Market Research & Pair Selection V2 — rapporto di qualificazione offline

Base verificata: master `d76e24e`; audit `1069dd2`. Branch dedicato,
nessun merge e nessuna modifica al checkout master. Protocollo `ee7bbb6` congelato
prima delle modifiche operative. Nessun feed MEXC, ordine, credenziale o Paper.

## Prove e confronti

| Fase | Test FULL | OK | Skip | Secondi |
|---|---:|---:|---:|---:|
| M0 baseline | 4304 | 4301 | 3 | 210.13 |
| M1 bootstrap/readiness | 4318 | 4315 | 3 | 193.80 |
| M2 recorder/replay | 4335 | 4332 | 3 | 194.83 |
| M3 shadow statistico | 4351 | 4348 | 3 | 205.02 |
| M4 finale | 4361 | 4358 | 3 | 207.63 |

Ogni confronto conserva identità ed esito dei 4304 test precedenti, gli stessi
tre skip, nessun errore fixture o identità. Nuovi test finali: 57.
Mirati finali: 141. Legacy, Balanced, Targeted e observer/buffer/profili/Selector
OFF hanno output canonici byte-identici alla baseline (SHA-256
`d89ec541219f04dc2e8cca113ad332796ffddb1c5326322cae4f295afa9b7ff8`).
I clock e i percorsi del harness sono fissati/dichiarati, non nascosti nei confronti.

Audit ricalcolato sui file originali digest-verificati: 5040 tentativi, 1205
DEPTH_STALE con ACTIVE e ticker fresco, 1204 senza nuovo depth return; primo trade
ultimo requisito in 7 finestre, ACTIVE in 5. Questo attribuisce le esclusioni;
**non** prova che il book silenzioso fosse invariato o economicamente eseguibile.

Correzione dell'inferenza bootstrap: cacheLength viene controllata prima dell'append;
lo snapshot nativo parte al callback depth 26, non esattamente al 25. FIRST_DELTA
anticipa il load senza modificare snapshotDelay e senza allentare alcun controllo.
Con snapshot compatibile arriva alla validazione prima nei casi deterministici;
con replica inizialmente arretrata può essere peggiore della baseline. Il test
`test_early_snapshot_can_be_worse_when_rest_replica_is_initially_behind` conserva
questo controesempio. Non è dimostrato un miglioramento live generale.

La matrice preregistrata è **18/18** sul contratto software. Ogni riga registra
proprietà nota, componente, atteso/osservato, limite non identificabile ed errore.
Non è una confusion matrix validata su mercati reali o un test di alpha.
Le prove includono anti-look-ahead, replay ripetuto byte-identico, proxy/entry-mid
riconciliati con gli eventi, profili/Selector nativi esatti quando ricostruibili,
duplicati, clock, lineage, recording loss e guasti di finalizzazione/lifecycle.

## Risorse e confronto V1/V2

Nove processi freschi, tre ripetizioni NATIVE/CAPABILITIES/RECORD sullo stesso
workload sintetico; stesso digest dei buffer/markout nativi in tutti i processi.
Il benchmark disattiva solo l'ulteriore replay di verifica del harness in ogni modalità,
per confrontare lo stesso lavoro. Non disattiva controlli operativi in produzione.
48 passi a 250 ms virtuali, writer con pacing reale 1 ms: non è una misura live.

- Disco recorder: **116339 byte** per ripetizione; nove risultati e breakdown nei JSON.
- Mediane CPU della fixture breve: NATIVE 0.03125 s, CAPABILITIES 0.015625 s,
  RECORD 0.03125 s. Il processo RECORD ha osservato anche 0.125 s in una ripetizione.
  La risoluzione di circa 15.6 ms e la variabilità rendono il delta **non conclusivo**;
  non si sostiene che la strumentazione costi zero o migliori la CPU.
- Peak RSS dei processi circa 141–143 MB, inclusi runtime/import CCXT; non è RAM
  attribuibile al recorder né un limite massimo live. Tutti i valori sono conservati.
- Queue, file, copie in banda e checkpoint hanno cap espliciti; perdita e overrun
  non possono diventare COMPLETE. Il carico live e i limiti di throughput restano da misurare.

Sul medesimo stream registrato il builder confronta schedule osservato, 500 e 200 ms.
I markout event-based usano gli stessi ticker e non dipendono dalla griglia; cambiano
i campioni di canale e la loro copertura conservativa. Il percorso V1 e le sue metriche
storiche non sono ridefiniti. Non viene attribuito causalmente a 200 ms il risultato
22/29 contro 11/30 ottenuto in periodi diversi della vecchia calibrazione.

V2 distingue 240 proxy dipendenti in 3 blocchi da sufficienza statistica, conserva
UNAVAILABLE e stock/metadata sconosciuti, separa violazione osservata da scarsità e
budget esaurito. Gli intervalli binomiali sono verificati anche analiticamente;
restano condizionali a indipendenza/rappresentatività e non identificano N effettivo.
La metodologia è riferita a [PNNL VSP](https://vsp.pnnl.gov/help/vsample/Design_CI_Median.htm)
e alla cautela sulla dipendenza di [NIST](https://itl.nist.gov/div898/handbook/eda/section4/eda4243.htm).

## Risposte alle 11 domande

1. **Problemi risolti:** cablaggio recorder mancante, assenza di checkpoint per la
   riconciliazione, accoppiamento Research fra primo trade e studio di quote/depth,
   reporting indistinto di invalidità/scarsità/violazione, tipologia strumento
   sconosciuta trattata implicitamente come crypto nel nuovo shadow. Default V1 preservati.
2. **Problemi residui:** vitalità wire e tutti i delta non osservati, costi/freshness
   live, schema 2 in banda, dipendenza e missingness reali, fill/fee/unwind/inventario.
   I dati esistenti non identificano queste quantità e non vengono riparati artificialmente.
3. **Bootstrap:** osservabilità migliorata e variante eseguibile corretta nei casi
   qualificati offline; nessun miglioramento live dimostrato. Il controesempio sconsiglia
   promozione automatica. Il vincolo dei due push post-seed rimane.
4. **Uso dei dati:** sì, canali separati e ticker event-based conservano informazione
   prima persa dalla griglia; non si trasformano in PASS i book stale. Gli stati distinti
   e il tempo osservato sono separati dal numero di osservazioni indipendenti.
5. **Correttezza temporale:** osservato riconciliato con primitive native e checkpoint;
   griglie alternative causali con sole ricezioni precedenti alla deadline. Nessuna
   interpolazione/retro-certificazione. Equivalenza completa V1 sulle nuove griglie
   non identificabile senza gli heartbeat: esplicitamente UNAVAILABLE.
6. **Selector dimostrato:** contratto a quattro dimensioni, tassonomia, disegno fisso,
   clustering, intervalli/sensibilità condizionali, conservazione dei sette gate,
   typing fail-closed e rilevazione delle costruzioni avversariali previste. Nessun
   nuovo score o promozione nell'orchestratore.
7. **Economia non validata:** spread catturabile, fill probability, fee applicabili,
   slippage/unwind, P&L/inventario, capacità predittiva e trasferibilità fra regimi.
   Un markout di proxy non è un'esecuzione reale.
8. **Scenari non superati:** nessun errore negli assert della matrice software.
   Non sono risolte le proprietà esplicitamente non identificabili: coda/eseguibilità,
   costo unwind, vera indipendenza/MNAR, veridicità dei metadata e profittabilità.
   La variante early seed non domina la baseline nel controesempio REST arretrato.
9. **Pronte per revisione/merge:** implementazioni offline M0–M4 e opt-in Research,
   con limiti dichiarati, dopo revisione indipendente. Il branch è consegnato;
   nessun merge autorizzato da questa qualifica.
10. **Qualifica separata:** bootstrap precoce live, throughput/RAM/freshness reali,
    modello di dipendenza su finestre reali, nuovi regimi, execution/economia e
    qualsiasi integrazione operativa. Non si presenta il programma live/economico come completo.
11. **Prossimo esperimento:** preregistrare una cattura pubblica bounded con bootstrap
    nativo OBSERVE e recorder/checkpoint su IOTX/ZK; rigiocare lo **stesso stream**
    a 500/200 ms, quantificando per lato markout recuperati, lag e canali mancanti.
    Stabilire i successivi budget da sufficienza/costo dell'informazione, mai dalla
    direzione favorevole dei markout. Le fee e il modello di esecuzione richiedono
    una successiva verifica dedicata. Nessuna nuova acquisizione è stata avviata.

## Autocorrezioni e conservazione

La prima fixture ACTIVE aveva generation trasporto zero: il recorder l'ha rifiutata;
corretta la fixture, non il gate. Il primo checkpoint ometteva flow_updated_ms:
la riconciliazione lo ha individuato ed è stato aggiunto come valore effettivo.
È stata rafforzata la verifica della causalità entry-mid contro i ticker registrati,
la ricostruzione nativa completa e il contenimento dei guasti nei listener recorder.
Il primo harness OFF bloccava il socket interno Windows: guard spostata dentro il
loop già creato. Tracce iniziali fallite, benchmark iniziale e dataset esterni sono
conservati nell'area di lavoro; i risultati finali sono distinti e manifestati.

### Controfattuale appaiato: depth non fresca, ticker disponibili

Costruzione esplicitamente sintetica: il consumer depth smette di restituire
stati dopo 16 passi; ticker/trade proseguono. Nessuna perdita del recorder
è nascosta e nessuna staticità del book viene certificata. Sullo stesso file:

| Lato/orizzonte | Post-fill V1 | Post-fill da eventi ticker |
|---|---:|---:|
| BID 1.0s | 4 | 10 |
| BID 5.0s | 0 | 6 |
| ASK 1.0s | 5 | 11 |
| ASK 5.0s | 1 | 7 |

Coverage simultanea conservativa: 47.8261%;
rimane sotto 80%. Buffer, profili e Selector V1 sono riconciliati esattamente.
Il recupero di evidenza ticker non rende il book fresco o la finestra sufficiente.
È una dimostrazione software appaiata, non un effetto misurato su MEXC.
