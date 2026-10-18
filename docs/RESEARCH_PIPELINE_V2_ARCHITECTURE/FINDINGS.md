# Findings — ordinati per impatto sulla capacità di ricerca

**Legenda:**
- **VERIFIED DEFECT:** errore dimostrato.
- **DESIGN LIMITATION:** limite verificabile dal codice o dai dati.
- **HYPOTHESIS:** da confermare.
- **ACCEPTABLE DESIGN:** corretto così.

L'evidenza quantitativa viene da `evidence/warmup_freshness_attribution.json`: rianalisi offline della telemetria già
registrata e verificata con digest (Market Data Calibration V1, 12 finestre, ZK/USDT, 5.040 tentativi di
osservazione). Non ho fatto nessuna chiamata di rete.

**Esito complessivo:** nessun difetto di correttezza dimostrato nel percorso di acquisizione. I problemi sono di
**derivazione dell'evidenza e di accoppiamento**. È una scoperta coerente con un sistema conservativo:
- scarta dati validi;
- non accetta dati sbagliati.

## F1 — DESIGN LIMITATION (alta): l'evidenza nasce da una griglia di snapshot, non dagli eventi

- **Dove nasce:** coverage, mid per i markout e intervalli fra record derivano dai soli campioni presi a tempi
  programmati (500 o 200 ms) e accettati. Gli eventi del ticker (10/s) e dei trade, che contengono la stessa
  informazione a risoluzione più alta, vengono usati solo per aggiornare `raw_state` e poi scartati.
- **Conseguenza verificata:** la disponibilità dei markout dipende dal passo di campionamento.
  - Con la stessa tolleranza di 250 ms, i proxy di fill convertiti in post-fill validi a 1 s sono 11 su 30 a
    500 ms e 22 su 29 a 200 ms.
  - La coverage è funzione del passo: con `max_gap` = 1 s, due rifiuti consecutivi escludono 1,5 s a 500 ms, mentre a
    200 ms ne servono cinque.
- **Impatto:** il confronto A/C misura soprattutto un artefatto della derivazione. Il limite di informazione non è
  nel feed.

## F2 — DESIGN LIMITATION (alta): la freshness della depth confonde "vivo" con "cambiato"

- **Meccanismo:** `depth_received_ms` avanza solo quando `watch_order_book` restituisce un book, cioè quando arriva un
  delta che lo modifica.
- **Dati:** su 1.205 rifiuti `DEPTH_STALE` (il 23,9% dei tentativi, l'unica causa di rifiuto in tutte le 12
  finestre):
  - il book era ACTIVE nel 100% dei casi;
  - il ticker era fresco nel 100%;
  - la depth vecchia era l'unica causa nel 100%;
  - in 1.204 casi non era arrivato nessun nuovo ritorno della depth.

  Un book valido e fermo viene quindi scartato come se fosse inaffidabile.
- **Opportunità:** con FAIL_STOP, un delta non contiguo avrebbe interrotto lo stream, e questo non è mai successo.
  Quando il delta successivo arriva contiguo per nonce, il book dell'intervallo silenzioso è certificabile **a
  posteriori** come invariato e valido. È utilizzabile come evidenza di ricerca etichettata, **mai** per decisioni
  live, perché sarebbe look-ahead.

## F3 — DESIGN LIMITATION (alta): campioni tutto-o-niente e gate correlati

- **Meccanismo:** un rifiuto per depth vecchia elimina anche il mid, che viene dal ticker fresco e serve ai markout.
  Sono 1.205 mid persi: 27,9% dei tentativi per A, 22,3% per C.
- **Gate correlati:** la stessa proprietà del mercato, cioè la rarità dei cambi del book e dei trade, colpisce in
  serie cinque punti:
  1. bootstrap, che richiede 25 delta prima dello snapshot e 2 dopo (F4);
  2. readiness, che richiede un trade (F5);
  3. freshness della depth;
  4. coverage (via F1);
  5. campioni post-fill.

  Più il gate di attività dell'orchestratore. Sono tutte esclusioni ripetute senza informazione indipendente.

## F4 — DESIGN LIMITATION (alta, meccanismo verificato): il bootstrap aspetta 25 delta prima dello snapshot

- **Meccanismo:** nel CCXT 4.5.78 pinnato, `mexc.handle_order_book` mette in cache i delta finché il book non ha un
  nonce, e lancia `load_order_book` (snapshot REST a 2.000 livelli) **solo quando la cache raggiunge `snapshotDelay` =
  25 delta**. È il default di CCXT: `ValidatedMexc` imposta solo `frequency` e `maxRetries`. Il passaggio
  BOOTSTRAPPING → VALIDATING richiede quindi circa 25 cambi del book; quello VALIDATING → ACTIVE altri 2 delta, spesso
  già presenti in cache.
- **Dati:** il tempo fino a VALIDATING (8,4–36,4 s) ha la stessa scala di 25 diviso la frequenza dei delta misurata in
  osservazione (rapporto mediano osservato/previsto 0,98). La correlazione per finestra è debole (r = 0,29) perché la
  frequenza dei delta di riferimento è misurata dopo il warm-up. Va confermata con i tempi dei delta prima del seed
  (F9).
- **Impatto:** un book con meno di circa 0,8 cambi al secondo non completa lo snapshot nemmeno entro 30 s. È la
  spiegazione più semplice dello stallo "130 tentativi in BOOTSTRAPPING" e dei 5 warm-up falliti su 9 della campagna
  Balanced (book mai consumabili).
- **Natura del problema:** è un parametro di latenza dell'adattatore, non di correttezza. Abbassarlo rischia
  `SNAPSHOT_BEHIND_CACHE`, che è fail-closed. Ogni modifica va qualificata, sullo stesso stream registrato e poi live,
  come cambio dell'adattatore.

## F5 — DESIGN LIMITATION (media-alta): la readiness richiede il primo trade

- **Meccanismo:** `REQUIRED_READY_FIELDS` include `trade_timestamp_ms` e `trade_received_ms`.
- **Dati:** nelle 12 finestre la condizione che si sblocca per ultima prima di READY è **l'arrivo del primo trade in 7
  casi** e il book ACTIVE in 5. Il book diventa ACTIVE in 8,6–42,1 s, il primo trade arriva in 4,1–40,2 s.
- **Impatto:** una parte del "problema di bootstrap" non dipende dal book. Un mercato con book perfetto e nessun trade
  nel budget di warm-up non è osservabile nemmeno per spread e depth.

## F6 — DESIGN LIMITATION (media): ciclo di vita del feed legato alla finestra e alla chiamata

- **Dal codice:**
  - gli stream nascono e muoiono in ogni `observe_pair_profiles`;
  - l'adattatore nasce e muore in ogni `run_selection`;
  - ogni iterazione dell'orchestratore e ogni finestra di campagna rifà snapshot REST e bootstrap;
  - `raw_state` è nuovo per ogni chiamata, quindi readiness e freshness ripartono da zero anche quando il book CCXT
    è ancora vivo.
- **Verificato leggendo il client CCXT pinnato (non eseguito):** nelle chiamate multiple della stessa `run_selection`
  (Balanced, sonde Probed) l'iscrizione resta attiva e il book resta vivo, senza nuovo snapshot. Cancellare il task in
  attesa annulla solo il future: nessun `unwatch`, e `handle_order_book` continua ad applicare i delta al book
  memorizzato sotto il controllo di contiguità di `BookSupervisor`.
- **Costo ripetuto:** non il seed, ma i nuovi `raw_state`. Readiness e freshness ripartono da zero e aspettano un
  nuovo delta e un nuovo trade.
- **Rischio:** un GAP mentre nessuno osserva porta il book in FAIL_STOP, e la finestra successiva fallisce in modo
  fail-closed. Va confermato con un test deterministico prima di basarci un riuso.

## F7 — DESIGN LIMITATION (media): reporting del Selector

- **Insufficienza presentata come violazione:** `coverage_ratio` e `post_fill_move_sample_count` danno FAIL quando un
  conteggio dovuto a scarsità di dati è sotto soglia, per esempio 1 campione contro 3. La "violazione osservata"
  diventa indistinguibile dall'"evidenza insufficiente", e l'orchestratore la traduce in `SELECTOR_HARD_GATE`.
- **Gate inerti:** nella configurazione esplorativa 4 dei 7 gate sono inerti (soglie 0 e 1e6). Il Selector oggi
  filtra quasi solo la *sufficienza dei dati*.
- **Nota:** il codice è coerente con il proprio contratto; il limite è semantico e di reporting.

## F8 — DESIGN LIMITATION (media): il runner di ricerca non registra eventi

- **Stato attuale:** `run_pair_selection` non passa mai `recorder` all'observer, eppure il recorder schema 2 esiste ed
  è usato da `run_mexc_market_capture` e dal soak di adozione.
- **Conseguenze:**
  - nessun replay sullo stesso stream;
  - nessuna rianalisi con regole diverse;
  - ogni domanda nuova richiede una nuova acquisizione live.

## F9 — DESIGN LIMITATION (media): l'evidenza di bootstrap non arriva nei report

- **Cosa manca:** `bootstrap_evidence`, `snapshot_errors`, `snapshot_request_count`, `native_counts` e gli eventi del
  supervisore esistono in `ValidatedMexc`, ma nessun report di ricerca li esporta.
- **Conseguenza:** lo stallo osservato in un pilot (130 tentativi in BOOTSTRAPPING, 20 in VALIDATING) non è
  attribuibile fra:
  - primo delta mancante;
  - latenza dello snapshot;
  - `SNAPSHOT_BEHIND_CACHE`;
  - errori REST.

  È un costo diagnostico, non di correttezza.

## F10 — DESIGN LIMITATION (bassa): scheduler e clock

- **Deriva:** lo sleep relativo accumula deriva, +1,9% del passo per A e +2,5% per C, cioè 122–123 s effettivi
  contro 120 nominali.
- **Oversleep:** p95 di circa 14–15 ms, compatibile con la granularità del timer di Windows; è un'inferenza.
- **Clock:** la policy usa il wall clock (`time.time()`). La telemetria conta i rollback ma il codice non li previene;
  `record_market_state` scarta i campioni non monotoni.

## F11 — HYPOTHESIS: snapshot misto ticker/book

- **Meccanismo:** `MarketState` combina bid/ask/mid del ticker con la depth del book, che hanno istanti di
  aggiornamento diversi, e nessun controllo verifica la coerenza fra top del ticker e top del book.
- **Verifica possibile:** confrontare i due top nei record schema 2, che li contengono entrambi.

## F12 — DESIGN LIMITATION (bassa): testabilità e responsabilità dell'observer

- **Struttura:** una funzione di circa 700 righe con I/O, scheduling, policy, profili, markout e stampa su stdout. I
  test devono patchare `asyncio.sleep`, `time.time` e gli stream (vedi `temporal_observability_fixture`).
- **Accoppiamento:** la validazione direzionale (solo ricerca) vive dentro l'observer di produzione.

## ACCEPTABLE DESIGN (da preservare)

- **Book:** adattatore pinnato solo pubblico; FAIL_STOP predefinito; contiguità dei nonce. La regola dei 2 delta
  dopo il seed prova la continuità prima di dichiarare ACTIVE: il suo costo di tempo è microstruttura, non un bug.
- **Freshness:** limiti di 2 s su ticker e flow; nessuna interpolazione; markout senza mid precedenti al target.
- **Evidenze:** digest e manifest; telemetria opt-in che non tocca le decisioni; recorder con perdita esplicita.
- **Orchestratore:** registro deny-by-default; separazione fra ranking, attività, economia e autorizzazione.

## Errori di processo osservati in questo lavoro (non difetti del sistema)

- Il criterio 2 del protocollo di calibrazione (record con nuovo watch return) era saturo per costruzione: il
  ticker restituisce sempre.
- `PROBED_DISCOVERY_V1` chiama l'observer per sonda e poi per la finestra finale: eredita il costo di F6.
