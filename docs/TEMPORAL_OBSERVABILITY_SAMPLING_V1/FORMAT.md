# Formato e semantica delle evidenze temporali V1

La telemetria è opt-in e attualmente limitata al runner pubblico `TARGETED_RESEARCH`, con al massimo 16 strumenti strumentati. Non aggiunge chiamate al venue. Legacy e Balanced Discovery continuano a usare il percorso predefinito senza telemetria; il flag in quelle modalità viene rifiutato prima dell'acquisizione.

Accanto a `session.json`, il runner crea una directory nuova `session.json.attempts/` con:

- `attempts.ndjson`: un oggetto JSON compatto per ogni giro e strumento, anche per i rifiuti e il warm-up.
- `manifest.json`: schema `STARK_ATTEMPT_TELEMETRY_V1`, dizionari degli indici/bit, conteggi, limiti, misure di costo, hash dell'NDJSON e stato finale.

L'acquisizione JSON include `attempt_telemetry`, copia del riepilogo finale, percorso sidecar e SHA-256 del manifest. Il comando PowerShell conserva separatamente il digest del JSON. La catena è quindi digest atteso dell'acquisizione → manifest → byte NDJSON. Hash e schema non sostituiscono la verifica semantica: il lettore confronta anche contatori, profili, Selector, timestamp accettati e indici dei buffer.

## Identità e clock

Ogni riga contiene `sid`, `symbol`, `phase`, `attempt`, `cycle`. `attempt` parte da 1 in ciascuna fase ed è l'indice del giro condiviso; `cycle` cresce attraverso entrambe le fasi. Dopo che una coppia è pronta, il warm-up nativo non la ricontrolla: le righe successive hanno outcome `ALREADY_WARM_NOT_REEVALUATED`, ready/fresh nulli e nessuna causa di veto attribuita. Queste righe non vengono contate come nuove valutazioni native.

`policy_now_ms` è esattamente il valore passato a `is_state_fresh` e successivamente al MarketState. `capture_wall_ms` è una lettura diagnostica successiva, mai usata per correggere la decisione nativa. La fotografia di clock/contatori avviene senza await dopo ready/fresh. Lo `now_ms` nativo resta letto prima del controllo asincrono dei task: un canale ricevuto nel frattempo può quindi risultare futuro rispetto a quel riferimento. La telemetria permette di osservarlo, senza cambiare la policy.

`clocks` conserva, nell'ordine dichiarato nel manifest:

1. `ticker_received_ms`.
2. `depth_received_ms`.
3. `flow_updated_ms`.
4. `trade_received_ms`.
5. `ticker_timestamp_ms` del venue.
6. `depth_timestamp_ms` del venue.
7. `trade_timestamp_ms` del venue.

`ages` contiene le quattro differenze fra policy_now e clock locali, senza arrotondamento. Nulli restano nulli. Un clock originale negativo non viene automaticamente rifiutato dalla diagnostica: la semantica nativa verifica l'età. I limiti inclusivi restano [0,2.000] ms sui primi tre canali. Il trade è separato dal flow: il suo timestamp è richiesto da ready, ma la sua età non è un gate freshness. Un clock non finito non viene trasformato in zero o in una misura valida; rende la diagnostica non qualificabile.

## Scheduling

`timing` è un array di interi nanosecondi monotonic, con indici dichiarati da `timing_fields`:

| Campo | Significato |
|---|---|
| sleep_before / sleep_after | Bracket diagnostico della sleep relativa esistente |
| requested_sleep | Durata richiesta, non il periodo realmente trascorso |
| ideal_deadline | Origine della fase + indice × intervallo; solo riferimento di misura |
| stream_checks | Somma dei tempi wall monotonic dei controlli stream del giro, compresi eventuali await/cleanup |
| loop_before_dispatch | Fine del corpo osservato prima di accodare le righe |
| evaluation_start / end | Tratto per simbolo, incluso consumo trade e costruzione/record quando applicabili |
| record_start / end | Bracket della chiamata nativa record, nullo se non raggiunta |
| callback_start / end | Bracket del callback, anche se questo è assente e ritorna immediatamente |

Il report distingue `after-before-requested` (oversleep osservato), `after-ideal_deadline` (ritardo cumulativo), corpo del loop, controlli stream, callback e record. L'oversleep include OS, contesa dell'event loop e il piccolo bracket di strumentazione; non attribuisce tutto al solo scheduler OS. I tempi wall degli await non sono tempo CPU esclusivo. Il costo di accodamento è misurato separatamente in `producer_dispatch_ns`; non va sommato due volte ai costi di processo o alle fasi.

Non si sostituiscono gli sleep con deadline assolute. La deadline ideale non governa alcuna azione. Gli intervalli fra record sono riportati separatamente usando sia i timestamp wall del buffer sia i bracket monotonic delle chiamate record. Wall e monotonic non vengono interpolati o sostituiti l'uno all'altro.

## Cause, accettazione e aggiornamenti

`reasons` è una bitmask multicausa: TICKER_STALE, DEPTH_STALE, FLOW_STALE, CLOCK_MISSING, CLOCK_FUTURE, BOOK_NONCONSUMABLE, NOT_READY, RECORD_REJECTED; CLOCK_INVALID segnala dati diagnostici non numerici/finiti. Le maschere missing/future identificano i primi tre canali; `missing_ready_mask` identifica i campi ready mancanti. Non si sommano i conteggi come se fossero partizioni disgiunte.

Sono cause applicabili alla fotografia: se il book non è consumabile, la funzione nativa può fermarsi prima di confrontare le età, ma un clock stale nella stessa fotografia viene comunque conservato. Non sono una prova di causalità esclusiva. I campioni accepted sono riconciliati con l'aumento del buffer e con i suoi timestamp; `before_count` e `after_count` permettono di rilevare salti o riordinamenti.

`identical` confronta i quattro valori di ricerca spread/bid-depth/ask-depth/mid con l'ultimo record accettato della coppia. Il primo confronto è nullo. Non confronta l'intero MarketState e non misura indipendenza statistica.

`updates` contiene contatori attivati dopo lo start degli stream: ticker watch returns, depth watch returns, trade watch returns, trade events elaborati, flow recomputes. Non contano frame di rete: un ritorno dell'adapter può aggregare eventi. Depth conta anche ritorni non consumabili; trade_returns comprende ritorni vuoti, trade_events conta gli append elaborati, flow_recomputes è un heartbeat locale. La telemetria non raccoglie altri book/trade o nuove subscription. A flag OFF la chiave dei contatori non viene creata e il hook non legge clock.

Il report conserva primo/ultimo contatore e differenza fra le due fotografie della fase: non inventa gli aggiornamenti prima della prima fotografia o dopo l'ultima. Un incremento del contatore con valori uguali dimostra un nuovo ritorno osservato dall'API, senza dimostrare nuova informazione economica. `book_nonce` e `book_state`, quando disponibili, sono dati già presenti nel supervisore.

## Budget, writer e fallimenti

Il budget predefinito **16 MiB comprende NDJSON e manifest della telemetria**; il JSON Research preesistente e i successivi readout offline sono misurati separatamente. Non si tronca l'evidenza nativa per rispettare un budget della diagnostica. La dimensione totale della sessione viene resa visibile nel benchmark.

- Coda thread-safe: massimo 128 righe, enqueue non bloccante.
- Un solo worker: JSON e I/O fuori dal loop di campionamento.
- Buffer file 64 KiB; massimo 2.048 byte per riga; riserva manifest 16 KiB.
- Fotografie in corso: massimo 16 righe per giro, nessuna storia illimitata nella diagnostica. Restano distinti i buffer nativi già esistenti.
- Directory nuova obbligatoria; nessun riuso/overwrite. Solo il proprio marker OPEN viene finalizzato nel manifest.

Overflow, riga troppo grande, write parziale, errore o crash del worker, timeout di chiusura, contatore non valido, tentativo non finito o file non coerente rendono il riepilogo `UNAVAILABLE`. Non si applica backpressure al campionamento per ottenere una falsa prova completa. `lost_rows`, `queue_dropped`, `queue_peak` ed errors sono visibili. Un crash dell'intero processo lascia OPEN, che il lettore rifiuta.

La chiusura avviene dopo il campionamento, in un thread chiamato dal runner, con join limitata a 3 s. Il worker verifica scritture complete; alla fine si controllano dimensione e digest reale del file. In caso di worker ancora attivo il digest finale è nullo e lo stato non qualificabile. Un errore diagnostico non altera gli esiti operativi; il runner conserva questi esiti e segnala exit code 2 per l'esperimento non qualificabile.

La validità viene ricontrollata dopo cleanup e finalizzazione dell'ammissione Targeted. Un manifest completo per i soli strumenti ammessi non qualifica una sessione nativa PARTIAL/CLEANUP_FAILED: il riepilogo dell'acquisizione diventa UNAVAILABLE e il readout la rifiuta. Il manifest del writer resta la fotografia integra del proprio scope, senza riscrivere retroattivamente l'evidenza.

CPU è misurata sul processo e sul thread writer, serializzazione e dispatch separatamente. RSS corrente/picco è disponibile su Windows tramite API di processo, altrimenti nullo. Il picco è dell'intero processo, non della sola coda. Le misure hanno un overhead: il benchmark confronta processi isolati e include un controllo SOURCE_OFF. Clock o risorse simulati nelle fixture sono etichettati esplicitamente; non sono misure di mercato.
