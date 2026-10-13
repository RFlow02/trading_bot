# ER05-E2A — Preparazione acquisizione temporale MEXC Spot

**COLLECTOR_READY_FOR_MANUAL_RUN. Nessuna raccolta live eseguita.** Preparato da HEAD
`3c11ce0bff1afd3152338832d81cbee5afcdd6a0`. Esperimento iniziale: APR/USDT,
PAID/USDT, SMART/USDT, ETH/USDT; benchmark ETH/USDT; finestra richiesta 7200 secondi.
La disponibilità attuale delle coppie sarà verificata soltanto all'avvio manuale.
Una coppia non disponibile ferma la run: non viene sostituita.

## Percorso minimo e riuso

Tutti i file nuovi sono in questo package di ricerca. Nessun file preesistente è
modificato: Market Data, Quote Engine, Pair Selector, OMS, Risk, Accounting,
Recovery, PaperExchange, recorder, contratti e test esistenti rimangono invariati.

| Interfaccia esistente | Riuso effettivo |
|---|---|
| `research.run_mexc_validated_capture.capture_validated_market` | Possiede durata, startup ACTIVE su tutte le coppie, supervisor, recorder e cleanup; viene chiamato tramite il suo `exchange_factory` pubblico |
| `MexcStreamSupervisor` / `ValidatedMexc` | Un Exchange e un Client Spot condivisi; seed REST 2000; validazione delle versioni e dei livelli; due push per ACTIVE; FAIL_STOP |
| `start_market_streams` / `stop_market_streams` | Ingestion e chiusura dei task esistenti; nessun nuovo watcher |
| `ValidatedMarketRecorder` / `RawMarketRecorder` | Schema 2, copie immutabili, coda 10000, scrittura fuori event loop, rigetto esplicito del cap, invalidazioni e footer |
| `FrameTapMexc` / `MexcFrameBuffer` | Stessi payload Protobuf sullo stesso Client prima del decoder; clock wall/monotonic brackettato; buffer 512 frame / 8 MiB / 1 MiB per frame |
| `fetch_mexc_api_symbols` e parser Spot CCXT | Metadati e indicazione di disponibilità API; nessuna selezione economica |
| `iter_raw_market_records` | Verifica nei test che il file normalizzato sia leggibile senza cambiare lo schema |

`PublicTemporalMexc` aggiunge esclusivamente il vincolo di rete pubblica e le
evidenze REST/metadati. Eredita il tap e delega invariati i byte al decoder e al
solo reducer già qualificato. Il wrapper salva sidecar e manifest; non acquisisce
un secondo feed e non costruisce un secondo book. Il fetch generico CCXT
caricherebbe anche i futures: il subclass richiama invece il parser Spot esistente.

Prima dell'implementazione sono stati esaminati collector raw, validated,
recovery/supervised shadow; client, supervisor, adapter, tap, decoder, recorder e
test relativi; AGENTS.md e i contratti indicati in SOURCE_REFERENCES.md. Sono stati
letti tutti i documenti di primo livello del dossier ER05-C. I runner Shadow
sono limitati a ETH e inizializzano anche owner di esecuzione: non vengono usati
per estendere una raccolta di sole osservazioni a quattro coppie.

## Contratto dell'esperimento

`acquisition_config.json` contiene tutti gli input; `CONFIG_FREEZE.json` lega
coppie, benchmark, durata e hash prima di qualsiasi raccolta. Parametri tecnici
ereditati o dichiarati, senza ricerca di valori economicamente ottimali.
Cambiare coppie o durata nel JSON crea un altro esperimento identificato da un
nuovo hash; non modifica il codice. Massimo 10 coppie / 30 sottoscrizioni. La
durata massima accettata è 23 ore, sotto il limite di connessione di 24 ore.

La finestra di 2 ore parte dal gate ACTIVE iniziale di **tutte** le coppie.
Il tap conserva anche i frame di bootstrap precedenti a quel gate. Startup e
cleanup aggiungono tempo; non si promette un hard deadline di processo. La
summary nativa registra `requested_duration_seconds`, `receive_window_seconds`
ed elapsed. Gli intervalli effettivamente osservati per simbolo/famiglia vengono
misurati separatamente. File di una run preesistente sono rifiutati; dati fuori
dal repository e senza riavvio automatico.

L'API defaultSymbols è registrata per provenienza. L'appartenenza alla lista di
coppie negoziabili via API **non è condizione necessaria per una raccolta pubblica**.
Si richiedono invece metadati di mercato Spot attivo, quote USDT e identità nativa
uguale a quella richiesta. Metadati mancanti/non attivi o falliti non diventano
eligibilità positiva. Commissioni/precisioni/limiti e `orderTypes` sono conservati
come metadati della venue; non vengono utilizzati per ordini o calcoli economici.

## Raccolta e qualità delle osservazioni

Il top-of-book comprende BID/ASK e quantità. I trade normalizzati conservano lato,
prezzo, quantità, ID e timestamp quando forniti. Il book normalizzato conserva
livelli, nonce, lineage, validità e contratto di banda. Tutte le osservazioni hanno
il clock locale di ricezione; i payload originali conservano anche i campi exchange
e le stringhe numeriche prima della normalizzazione float. Nessun timestamp exchange
mancante viene sostituito con il clock locale. REST depth non fornisce un timestamp
exchange: sono conservati versione e bracket locale della richiesta/risposta.

Il normale recorder conserva la banda qualificata di 100 bps per lato dal touch,
con cap 5000 livelli per lato che **rifiuta il record intero**, senza troncare il
book mantenuto. Questa non è una dichiarazione di book completo. Il sidecar native
salva invece tutti i byte dei delta ricevuti, senza filtro di prezzo; il journal
REST conserva l'intero seed effettivamente ricevuto, fino ai 2000 livelli richiesti.
Queste fonti permettono future verifiche delle osservazioni L2 oltre la banda,
senza eseguire qui una nuova ricostruzione. Non si modifica il seed congelato a
5000 perché la documentazione corrente lo suggerisce come esempio.

| Evento | Comportamento |
|---|---|
| Gap, overlap, regressione o book non valido | Owner nativo invalida; schema 2 conserva i confini; FAIL_STOP della run |
| Disconnessione/errori di trasporto | Invalidazione condivisa; nessun tentativo di riuso di un vecchio book o reconnect trasparente |
| HTTP fallito, 429, 418 | Errore e osservazioni di header conservati; zero retry, zero fallback; la run si ferma |
| Buffer/clock del tap fallito | Errore sticky; invalidazione e arresto; prefisso valido conservato |
| Disk full/cap/loss del recorder | Esito FAILED; contatori ricevuto/drained/persistito e hash del prefisso effettivo |
| Silenzio o dato stale | Campione di età ogni secondo; STALE dopo 5000 ms, UNOBSERVED se assente, CLOCK_REGRESSION se età negativa; nessun nuovo livello, trade o gap inventato |
| Payload binario identico | Conservato ogni volta, con flag per uguaglianza SHA256 nelle ultime 1024 osservazioni; nessuna eliminazione |
| Ctrl+C | Cleanup nativo, prefisso incompleto, SUMMARY e manifest; exit 130 |
| Terminazione forzata/secondo Ctrl+C/disk non scrivibile | Manifest può mancare; trattare i file come UNSEALED, non come run conclusa |

La cache native CCXT con `newUpdates=True` resta invariata. Il flag di duplicato è
soltanto un controllo bounded di payload identici, non dedup globale dei trade o
prova che un ID sia unico. La futura analisi deve leggere gli ID e tutti i frame
grezzi; non sommare ciecamente il sidecar ai trade normalizzati. Due osservazioni
con lo stesso timestamp non sono automaticamente duplicati. Non si effettua un
backfill per ricostruire trade persi durante un outage.

## Endpoint e limiti

Una sola connessione `wss://wbs-api.mexc.com/ws`, tre canali pubblici aggregati a
100 ms per simbolo: bookTicker, depth e deals. Heartbeat gestito dal Client pinned.
Nessuna credenziale viene caricata; il costruttore qualificato rifiuta credenziali.
La barriera REST accetta esclusivamente GET a `api.mexc.com`: exchangeInfo una
volta, defaultSymbols una volta, depth una volta per ciascuna coppia con limit=2000.
Parametri e ripetizioni ulteriori sono rifiutati prima della rete. Nessun endpoint
privato, futures, ordine, user stream, acquisizione periodica REST o riconnessione.

Rate limiter CCXT attivo e tentativi REST distanziati di almeno 1 secondo. La run
iniziale ha al massimo 6 richieste REST, peso documentato totale 38: 25 + 1 + 4×3.
È sotto il limite corrente condiviso per IP di 300 weight / 10 s. Le 12
sottoscrizioni sono sotto 30; startup invia una sola richiesta per canale. I
budget sono un limite del processo, non una riserva rispetto ad altri programmi
sullo stesso IP. Dopo 429/418 il processo si ferma; prima di ripetere manualmente
rispettare Retry-After. Fonti ufficiali verificate il 2026-10-13, link e limiti in
SOURCE_REFERENCES.md; niente richieste a endpoint di mercato durante lo sviluppo.

## Limiti e prossimo uso

- Aggregazione 100 ms e L2 non espongono ogni stato intermedio, ordini individuali,
  FIFO della venue, cancellazioni davanti, hidden liquidity o posizione in coda.
- Continuità delle versioni all'interno di una lineage non prova completezza dei
  trade pubblici. Nessun confronto indipendente WS/REST dei trade è eseguito.
- Seed limitato e livelli mai aggiornati fuori dal seed restano non noti. Non si
  presume che il numero di livelli ricevuti sia il numero totale della venue.
- Receipt è un callback applicativo, non kernel/TCP. Publication, trade time e
  receive clock sono domini distinti. Non si qualificano Clock/P/B e non si
  interpreta `receive − exchange` come latenza di ordini o fill.
- `COMPLETED_RECEIVE_WINDOW` significa finestra di ricezione conclusa senza le
  perdite locali rilevate, **non feed completo**. HASHES_VERIFIED prova integrità
  del bundle, non verità/completamento del feed o autenticità esterna.
- Il descriptor ufficiale già presente viene copiato come riferimento; il decoder
  D1 e il reader ER05-C restano qualificati per ETH nel loro formato. Il sidecar
  E2A non viene dichiarato compatibile con `captured_events()` o pronto per
  Paper: mancano la qualification causale e la qualificazione multisymbol di quel
  percorso. Lo schema 2 è già leggibile dai reader esistenti.
- Due ore simultanee su quattro coppie, prestazioni e disponibilità live sono
  NOT_TESTED: l'accettazione precedente copriva due coppie e finestre più brevi.

La fase produce solo dati ed evidenza operativa. Nessun ordine, fill simulato,
ranking, P&L, Pair Selector o tuning della ladder viene eseguito. Dopo la run,
verificare gli hash e la qualità/coverage prima di qualsiasi nuova analisi.

Avvio e stop esatti: [REPRODUCE.md](REPRODUCE.md). Risultati dei test:
[TEST_RESULTS.md](TEST_RESULTS.md). Formati: [DATA_CONTRACT.md](DATA_CONTRACT.md).
