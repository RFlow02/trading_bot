# ER05-E3B — Revisione indipendente dell'architettura di replay

**Decisione in breve.**

- **Il dato E2A non è il problema principale.** I frame nativi E2A contengono quasi tutto ciò che E3A considera
  mancante: identità autorevole dei trade, catena L2 completa e contigua, tempi exchange e di ricezione per ogni
  messaggio, e una relazione fra clock locale ed exchange misurabile.
- **Il blocco è un'architettura sbagliata per lo scopo.** Il replay offline riusa il contratto temporale del Paper
  *live* (CycleClock, frontiera con ritardo di pubblicazione P = 1000 ms, ClockQualification da REST). Quel contratto
  è corretto dal vivo, dove gli eventi futuri non sono ancora arrivati. Offline è superfluo e distorce l'economia:
  ritarda di circa 2 s la visione dei propri fill e lascia indefinita la latenza effettiva degli ordini.
- **Raccomandazione: un solo driver di replay offline "a tempo di venue con agente causale".** Riusa invariati Quote
  Engine, OMS, Risk, Accounting, PaperExchange maker-only e la guardia d'inventario. Il PaperExchange (la venue) riceve
  tutti gli eventi in ordine di tempo exchange. La strategia (l'agente) vede solo ciò che era disponibile localmente.
  I due assi sono legati da un modello di clock con garanzia di non-lookahead dimostrabile dai dati e da latenze
  dichiarate come scenari.
- **Prima tappa.** Il replay diagnostico su E2A (4 mercati) diventa possibile **senza nuova acquisizione**, dopo
  due fasi di infrastruttura validate.
- **Evidenza qualificata.** Un replay qualificato richiede invece una nuova acquisizione con controlli di completezza
  dei trade e campioni di clock, più sessioni indipendenti. Nessuna evidenza pubblica può qualificare FIFO, fill
  reali o redditività.

Indagine solo in lettura. Nessun codice produttivo o frozen modificato, nessun dataset riscritto, nessuna rete,
nessun ordine. Misure riproducibili con [probe.py](probe.py) →
[results/EVIDENCE.json](results/EVIDENCE.json), byte-identico fra processi con PYTHONHASHSEED 0 e 12345. Base:
`263d491`.

Categorie usate per ogni constatazione (dal mandato): **C1** informazione fondamentalmente non disponibile;
**C2** esiste ma non è esposta da un'interfaccia; **C3** manca una qualificazione tecnica; **C4** incompatibilità di
formati o moduli; **C5** requisito sperimentale troppo restrittivo; **C6** difetto di implementazione; **C7**
complessità architetturale non necessaria.

---

## A. Architettura attuale

### Moduli e proprietà

| Livello | Owner (codice) | Responsabilità |
|---|---|---|
| Trasporto e decodifica | `market_data/market_files/mexc_client.py`, `mexc_frame_tap.py`; CCXT 4.5.78 `decode_proto_msg`; `mexc_d1_decoder.py:MexcD1Decoder` (pinned, solo ETHUSDT) | WebSocket MEXC protobuf; il tap salva i byte nativi prima della decodifica con `ReceiveClock` (wall + monotonic) |
| Book L2 | `validated_mexc.py:146 handle_delta`, `book_integrity.py:BookSupervisor`, `common/mexc_book_protocol.py` | Seed REST, catena di versioni (gap/overlap/backwards), ACTIVE dopo due push |
| Registrazione | `replay/replay_files/validated_market_recorder.py` (schema 2) | Copie CCXT normalizzate, banda di 100 bps per lato (`validated_market_models.py:12`) |
| Driver causale live | `mexc_causal_driver.py`; cattura D1 (`decoded_at`/`applied_at`/`available_at`, prefix digest, `accepted_trade_indices`) | Disponibilità degli eventi per il Paper live |
| Tempo | `integration/integration_files/causal_clock.py`: `ClockQualification` (riga 34), `CycleClock` (riga 105) | Mappa locale → exchange da un `ClockSample` REST; frontiera ≤ lower(D) − P (riga 134); compensazione di latenza (riga 148) |
| Lettore di replay | `recovery/recovery_files/execution_evidence.py:103 captured_events` | Formato D1, ETH, ≤ 256 MiB e ≤ 200 000 frame letti interamente in memoria (righe 105 e 109) |
| Decisione e ordini | Quote Engine; OMS; Risk (`risk_gate.py`, config B3); `paper_decision_cycle.py`, `paper_closed_loop.py` (guardia sempre attiva) | Quotazione, diff, lifecycle, veto, budget |
| Esecuzione simulata | `paper_exchange.py` (`MAKER_ONLY_REJECT_CROSSED`, coda LEVEL/EMPTY/UNKNOWN, trade-through) | Matching, latenze, fill |
| Contabilità | Accounting (fill maker, fee, P&L) | Saldi, riserve, P&L |
| Harness | `ER05_C.../replay.py` (frontiera alla riga 402, `market_state_at` alla riga 224); `qualify` D2/D3 | Orchestrazione per cicli di 1 s |

### Flusso dei dati

1. **Dal vivo.** Byte protobuf → tap (`ReceiveClock`) → decodifica → reducer L2 → recorder normalizzato. E2A
   conserva sia i byte nativi (`frames.ndjson`) sia le copie normalizzate (`market.raw.jsonl`).
2. **Replay ER05-C/D3.**
   - **Ingresso.** `captured_events` rilegge una cattura D1 ETH.
   - **Ammissione al Paper.** Per ogni ciclo la `CycleClock` ammette solo eventi già disponibili alla decisione e con
     tempo exchange ≤ frontiera = lower(D) − 1000 ms.
   - **Instradamento degli ordini.** Il Paper resta alla frontiera precedente; gli ordini partono con latenza
     "compensata" (base + circa 2,45 s) così arrivano all'istante exchange stimato della decisione.
   - **Feedback.** Il Paper avanza solo fino alla nuova frontiera, poi OMS e Accounting ricevono i fill.

### Proprietà già dimostrate

- **Integrità.** Manifest E2A, versioni delle librerie, prefisso di ricezione contiguo, nessun duplicato esatto
  (E3A).
- **Catena L2.** Contigua per tutti e 4 i simboli tramite il reducer owned riapplicato offline (E3A `OwnedBooks`,
  `analyze.py:148`). La sonda lo conferma direttamente sui byte: **0 gap fra `fromVersion` e il `toVersion`
  precedente, 0 regressioni di `sendTime`** su 533 055 frame.
- **Owner di esecuzione.** Lifecycle OMS, maker-only all'arrivo, guardia proiettata, riserve, Accounting = oracle,
  determinismo cross-process (ER05-C…D3, 3467 test, 8 negativi storici invariati).
- **Non dimostrato da nessun test o evidenza.**
  - Correttezza economica del modello di fill: trade-through e at-price con coda nota restano convenzioni.
  - Latenza reale e completezza dei trade.
  - Il fatto che una suite verde implichi correttezza economica.

---

## B. Analisi delle cause

Ogni blocker di E3A, più quelli emersi da questa revisione.

| # | Blocker | Fonte | Requisito | Categoria | Cosa lo risolve | Serve |
|---|---|---|---|---|---|---|
| 1 | Mancano `decoded_at`/`applied_at`/`available_at`, prefix digest, `accepted_trade_indices` | `execution_evidence.py:116-117`; il tap E2A registra solo la ricezione | Sapere quando un evento è disponibile alla decisione | **C4/C3**, non fondamentale | Disponibilità = ricezione + bound di elaborazione dichiarato. In D1.4B-6, stesso codice e stessa macchina, ricezione → disponibile in ACTIVE ha p99 4,1 ms e massimo 61,3 ms (`EVIDENCE.json: d1_4b6_receive_to_available_ms`). Digest e ammissione si ricalcolano dai byte | Codice di ricerca; nessun dato nuovo |
| 2 | Proiezione del clock NOT_QUALIFIED, zero `CLOCK_SAMPLE` | `causal_clock.py:34` richiede un `ClockSample` REST; E2A non campiona `/api/v3/time` | Collocare la decisione e l'arrivo degli ordini sull'asse exchange senza lookahead | Offset assoluto e latenza a senso unico: **C1**. Proiezione con bound bilaterali: **C3/C5** (serve dal vivo, non offline) | (a) Bound di non-lookahead dal feed stesso, vedi D.2. (b) Latenza come scenario ancorato all'RTT misurato. Per il livello qualificato, campioni `/api/v3/time` periodici nella prossima acquisizione | Codice di ricerca; dati nuovi solo per il livello 2 |
| 3 | I timestamp REST di E2A non sono campioni di clock | `public_rest.ndjson` | — | Fatto empirico | `serverTime` di exchangeInfo e `timestamp` di defaultSymbols sono **precedenti** all'invio della richiesta (2,6 s e 322 s: risposte in cache). I `timestamp` delle 4 risposte depth danno intervalli di offset **disgiunti** (`depth_offset_intervals_intersect: false`), incompatibili con il vincolo WS (offset ≥ ~597 ms). Non vanno usati | — |
| 4 | Identità dei trade assente | Schema 2 normalizzato da CCXT, senza ID pubblico | Deduplicazione e tracciabilità dei fill | **C2**: esiste nei byte | **23 511 `tradeId` nativi, tutti unici, 0 conflitti, 0 trade dopo la loro pubblicazione** (sonda). Uguale al conteggio normalizzato | Decodifica dei frame nativi |
| 5 | Completezza dei trade | Il canale deals non ha numero di sequenza; `tradeId` composto (`<ordine taker>X…_<ordine maker>X…`, snowflake, non sequenziale) | Nessun trade mancante | **C1** per E2A | Confronto per ID con `GET /api/v3/trades` periodico durante l'acquisizione. Offline solo un controllo parziale (consumo della profondità al touch rispetto al volume dei trade) | Dati nuovi (livello 2) |
| 6 | Reader incompatibile: ETH-only, cap 256 MiB / 200k frame, lettura intera in memoria | `mexc_d1_decoder.py:25-27` (canali ETH scritti a mano), `:237` (controllo del simbolo); `execution_evidence.py:105,109` | Leggere E2A (circa 384 MiB, 533 055 frame, 4 simboli) | **C4 + C7** | Decoder con allowlist di simboli esplicita (default ETHUSDT invariato); sorgente in streaming | Modifica produttiva minima **da autorizzare** |
| 7 | Copertura dei 3 livelli dentro la banda di 100 bps (APR 23,9 s; finestra simultanea 1,7 s) | Banda di registrazione del recorder (`validated_market_models.py:12`); gate E3A | — | **C5 + C2** | La banda è una politica di archiviazione delle copie normalizzate, non una proprietà del mercato. Seed REST da 2000 livelli più delta contigui danno il book completo dentro il range del seed. Un livello ignoto produce coda UNKNOWN nel Paper, cioè un esito conservativo, non un errore | Eliminare il gate; misurare la censura |
| 8 | Completezza del feed L2 | — | Nessun aggiornamento perso | **Già qualificata** per la depth: versioni contigue. NOT_EVALUABLE solo per i trade (#5) | — | — |
| 9 | FIFO / posizione in coda | L2 aggregato a 100 ms | Fill realistici | **C1** | Solo esecuzioni private reali (livello 3) | Ordini reali, fuori perimetro |
| 10 | **Ritardo artificiale del feedback** (non rilevato da E3A) | `ER05_C.../replay.py:402` (target = lower − P) e `causal_clock.py:134,148` | La strategia vede i propri fill quando la venue li comunica (~RTT/2) | **C7/C5** | Nella traccia D3 ogni fill entra nello stato della strategia **1,36–1,96 s** dopo il suo tempo exchange (mediana 1,95 s) e lo vede la decisione successiva. Compensazione mediana 2,48 s. Effetto: inventario e ordini visti con ~2–3 s di ritardo. Plausibilmente contribuisce alla sovraesposizione di ER05-D1; verificabile con il driver nuovo sulla stessa cattura | Driver offline nuovo |
| 11 | **Latenza degli ordini non ancorata** (non rilevato da E3A) | Protocollo 10/20/30/60 ms | Arrivi incrociati, selezione avversa e cancel race dipendono dalla latenza | **C3/C6** | RTT REST verso MEXC da questa macchina su 567 campioni: minimo 266 ms, mediana 298 ms. In ER05-C l'arrivo è `upper(D) + 10 ms`, con incertezza del clock larga 412 ms: la latenza effettiva rispetto al vero istante di decisione è fra ~10 e ~420 ms e non è identificata | Scenari di latenza espliciti |
| 12 | **Freschezza della depth nei book sottili** (non rilevato da E3A) | `risk_rules.py:125` stale_depth; il canale depth MEXC pubblica solo variazioni (APR silenzioso fino a 10,1 s, SMART 5,5 s, con versioni contigue) | Veto solo su un book davvero non valido | **C5/C2** | Il bookTicker arriva circa ogni 100 ms anche se invariato (APR: 23 102 ripetizioni identiche) e la sua `version` coincide con l'ultima versione depth nell'89–99,96% dei casi, mai indietro. Un bookTicker con `version` uguale al nonce del book ne conferma l'attualità | Decisione esplicita sul significato dell'input Risk (vedi D.3) |
| 13 | Il Paper tratta un livello mai aggiornato come UNKNOWN anche se il book completo lo dà vuoto | `paper_exchange.py:406-420`, `PaperBookState` per singolo livello | Coda nota quando lo è davvero | **C2**: meno fill del dovuto, errore conservativo | Fuori perimetro: richiede una qualificazione separata del matching | Nessuna ora |
| 14 | Ordine fra trade e depth dentro la finestra di 100 ms | `sendTime` della depth rispetto a `time` del trade; i deal sono pubblicati 2–118 ms dopo l'esecuzione (p50 28–96 ms) | Sequenza esatta | **C1** | Sensibilità: con latenze ≥ 100 ms l'effetto è secondario | — |

**Clock misurato (sonda).**
- Il clock wall locale è circa 0,6 s indietro rispetto all'exchange: (ricezione wall − `sendTime`) minimo fra −598
  e −587 ms, mediana fra −541 e −488 ms.
- L'inviluppo inferiore di (ricezione monotonic − `sendTime`) cresce in modo lineare e **uguale sui 4 simboli** di
  111–115 ms in 2 ore: deriva relativa di circa 15–16 ppm, quindi identificabile.
- La dispersione sopra l'inviluppo (p99 circa 260–320 ms sopra il minimo) è latenza di downlink e pubblicazione, non
  errore del clock.

---

## C. Valutazione delle soluzioni

| Approccio | Correttezza | Forza dell'evidenza economica | Complessità e regressione | Dati | Scala multi-mercato | Esito |
|---|---|---|---|---|---|---|
| **A. Proseguire E3B come proposto da E3A**: adapter E2A → formato causale D1 ETH-only, poi nuova acquisizione con driver causale | Corretto per il Paper live | Debole: eredita il ritardo artificiale di ~2 s e la latenza ambigua | Alta (formato causale, clock REST, adapter) | Richiede nuova acquisizione anche per il diagnostico | No (decoder e reader ETH-only) | **Respinto**: ripara la forma, non il problema; costruisce sopra una distorsione nota |
| **B. Usare i record normalizzati CCXT** | Debole: snapshot coalescenti dentro la banda, niente ID, niente delta | Bassa | Delta sintetizzati da differenze di snapshot (E3A li ha esclusi correttamente) | Nessun dato nuovo | Sì | **Respinto**: informazione inferiore a quella già disponibile |
| **C. Motore di backtest nuovo (vettoriale)** | Riscrive matching, OMS, Risk, Accounting | Non confrontabile con gli owner qualificati | Molto alta; macchine a stati duplicate | — | Sì | **Respinto**: viola l'architettura e butta via la qualificazione esistente |
| **D. Paper trading forward in tempo reale** (percorso timed esistente) | Corretto | Medio-basso: stesso modello di fill e stesso ritardo P; lento (1 sessione = tempo reale) | Bassa | Feed live | Sì | Complementare: utile per l'operatività, non sostituisce un replay offline ripetibile |
| **E. Driver offline a tempo di venue con agente causale** su frame nativi | Corretto per l'offline: venue onnisciente sul passato, agente causale | Medio: censura esplicita, latenza a scenario, fill conservativi | Media-bassa: tre moduli di ricerca e una piccola generalizzazione del decoder; owner invariati | **E2A basta per il diagnostico** | Sì: 1 mercato per run, 4 subito | **Raccomandato** |
| **F. Micro-esecuzioni reali LIMIT_MAKER** | Unica via per FIFO, fill e latenza reali | Alta (livello 3) | Autorizzazione, conto, rischio | Esecuzioni private | — | Necessario per decisioni economiche, non ora |

Nessun punteggio numerico: le stime di effort non sono supportate da evidenza sufficiente. La scelta segue dalle
proprietà della tabella.

---

## D. Architettura raccomandata

### D.1 Principio

Nel replay offline la **venue** e l'**agente** vivono su due assi e hanno diritti informativi diversi.

- **Venue: PaperExchange invariato.** Elabora ogni evento di mercato nell'ordine del suo tempo exchange, anche se dal
  vivo sarebbe arrivato in locale più tardi. Una venue reale conosce tutto ciò che è accaduto prima dell'arrivo di un
  ordine; questo non è lookahead.
- **Agente: Quote Engine, Risk e OMS invariati.** Decide all'istante locale L e vede solo eventi con
  `ricezione + α ≤ L`, dove α è il bound di elaborazione dichiarato.
- **Ponte fra i due assi.** Un modello di clock dimostrabilmente non anticipatore e latenze esplicite.

La frontiera con ritardo di pubblicazione P, la `ClockQualification` REST e la compensazione restano l'architettura
corretta **dal vivo** e non vengono toccate. Il driver offline le sostituisce solo per la valutazione storica.

### D.2 Componenti e contratti

1. **Sorgente nativa in streaming** (ricerca), sostituisce `captured_events` per i dati E2A.
   - **Ingresso.** Verifica del manifest; poi i frame letti riga per riga, con memoria limitata.
   - **Decodifica.** Descrittore pinned tramite `MexcD1Decoder` con allowlist di simboli esplicita. È l'unica
     modifica produttiva: parametro keyword con default `"ETHUSDT"` e comportamento frozen invariato. Va autorizzata.
   - **Uscita.** Per ogni frame: simbolo, canale, `sendTime`, `ReceiveClock`, sequenza, SHA, contenuto. Gli invarianti
     vengono controllati e mai riparati: `tradeId` unico, versioni contigue, `sendTime` monotono, trade ≤ `sendTime`.
2. **Ricostruzione del book con il reducer owned**, rifattorizzando senza cambiamenti `OwnedBooks` di E3A in un modulo
   di ricerca condiviso.
   - Usa seed REST, `get_cache_index`, `handle_delta`, `BookSupervisor`. Nessun secondo reducer.
   - Per ogni delta applicato in ACTIVE emette `BookLevelUpdate` (i livelli del delta) e `TopOfBookUpdate` (top
     ridotto) a `sendTime`. I trade diventano `AggressiveTradeEvent` con `tradeId` al loro tempo di esecuzione.
   - Le finestre valide finiscono a qualsiasi rifiuto dell'owner; nessuna riparazione.
3. **Modello di clock offline** (ricerca, poche decine di righe).
   - **Definizione.** m(L) = min{ricezione_monotonic − sendTime} sui frame ricevuti in [L − W, L], con W dichiarato;
     P(L) = L − m(L), reso non decrescente.
   - **Garanzia, dalla sola fisica.** Un messaggio non si riceve prima di essere inviato: ricezione = invio + offset
     + ritardo, con ritardo ≥ 0. Quindi P(L) ≥ tempo exchange di ogni evento visibile all'agente (nessun lookahead) e
     P(L) ≤ istante exchange vero di L (non oltre). La differenza è il ritardo minimo di downlink, che non è
     identificabile (C1) e viene assorbito nella latenza di scenario.
   - **Deriva.** Su W = 60 s la deriva misurata (~16 ppm) vale circa 1 ms.
4. **Latenze come scenari dichiarati, mai stimati come fatti.**
   - Arrivo/ACK/cancel all'istante exchange P(L) + λ. Il report di un evento della venue con tempo t diventa visibile
     alla prima decisione L′ con P(L′) ≥ t + ρ.
   - La griglia è fissata nel protocollo prima degli esiti e ancorata all'evidenza (RTT REST minimo 266 ms, mediana
     298 ms), per esempio λ, ρ ∈ {50, 150, 300} ms, più il valore storico 10 ms come controllo. I valori finali li
     sceglie il protocollo, non questo report.
5. **Driver = API pubblica esistente, nessun motore parallelo.**
   - **Orchestrazione per ciclo k.**
     1. Si schedulano nel Paper tutti gli eventi venue fino al target.
     2. Si chiama `run_paper_closed_loop_step` (percorso non temporizzato, guardia sempre attiva, Risk B3), con:
        - `latency_config` = (P(L_k) + λ) − tempo corrente del Paper;
        - `target_exchange_ms` = P(L_{k+1}) − ρ.
   - **Tempo locale.** OMS e LocalTimeGuard usano i tempi locali derivati dai monotonic di ricezione.
   - **MarketState.** Si costruisce dagli eventi disponibili a L_k. Profondità, volumi e volatilità restano `None`,
     come in ER05-C.
   - Paper `MAKER_ONLY_REJECT_CROSSED`; capitale e strategia per mercato come da protocollo storico.
6. **Uscite.** Formato traccia ER05-C (riuso di `summarize`, `render` e oracle) più:
   - censura (opportunità UNKNOWN, arrivi UNVERIFIABLE, cicli in veto per staleness);
   - fill per causa;
   - markout dei fill a +1/+5/+30 s dal mid della venue (spread catturato rispetto a selezione avversa);
   - P&L per scenario.

### D.3 Invarianti e decisioni esplicite

- **Invarianti.**
  - Nessuna informazione dell'agente con ricezione + α > L.
  - Ogni timestamp della traccia deriva da un campo raw o da un parametro dichiarato.
  - Ogni fill rimanda a un `tradeId` con tempo ≥ arrivo dell'ordine e ≤ cancel effettivo.
  - Ordini rifiutati senza fill.
  - Saldi mai negativi.
  - Accounting uguale all'oracle.
  - Riproducibilità byte per byte cross-process.
  - Tracce ER05-C/D1/D2/D3 invariate.
- **Da decidere e autorizzare** (cambia il significato di un input Risk, non una regola): per `depth_received_ms` si
  propone l'ultimo frame che conferma la versione corrente del book (delta oppure bookTicker con `version` = nonce e
  top coincidente). In alternativa si mantiene la semantica attuale e si riporta la censura per veto di staleness. Il
  diagnostico eseguirà entrambe le convenzioni, separate.

### D.4 Cosa resta intatto

Quote Engine, OMS, Risk e la sua configurazione, Accounting, PaperExchange e matching, guardia d'inventario,
CycleClock e percorso live/timed, Recovery, Pair Selector, recorder, dataset E2A, tracce e test storici.

### D.5 Limiti inevitabili

- FIFO e posizione in coda reali.
- Completezza dei trade su E2A.
- Offset assoluto e latenza a senso unico.
- Ordine dentro la finestra di aggregazione di 100 ms.
- Impatto dei nostri ordini sugli altri partecipanti.
- Liquidità nascosta.
- Fee effettive del conto: i metadati E2A indicano maker 0 per i 4 mercati, ma come dato pubblico della venue.
- Una sola sessione di 2 ore per mercato: nessuna inferenza statistica.

### D.6 Perché è il disegno adeguato più semplice

- **Componenti.** Una sorgente, un riuso del reducer e un modello di clock da poche righe, più l'API pubblica già
  qualificata. Nessun nuovo owner di stato, matching o contabilità.
- **Requisiti rimossi.** Elimina tre requisiti che non servono offline (P, ClockSample REST, formato causale D1) e
  un gate improprio (banda dei 3 livelli).
- **Scala e ancoraggio.** Funziona per N mercati con un solo codice ed è ancorato ai byte originali, la fonte più
  forte disponibile.

---

## E. Piano di esecuzione

| Fase | Risultato verificabile | Accettazione | Fallimento |
|---|---|---|---|
| **E3B-1 Sorgente nativa e book** | Allowlist di simboli nel decoder (autorizzata, test frozen invariati); sorgente in streaming; book ridotto per i 4 simboli | 23 511 trade con ID unici; 0 gap di versione; 0 rifiuti owned; top ridotto **uguale** al bookTicker a ogni versione coincidente (qualunque discrepanza blocca e si indaga); output deterministico; memoria limitata | Discrepanza top/ticker, rifiuto owner, ID duplicato, non determinismo |
| **E3B-2 Modello di clock** | m(L) e P(L) con test sintetici a verità nota (offset, deriva, ritardi generati) e test su E2A | P(L) ≥ ogni tempo exchange visibile in tutti i cicli; P(L) ≤ verità nei sintetici; P monotono; deriva coerente fra i 4 simboli | Qualunque evento visibile con tempo > P(L) |
| **E3B-3 Driver e controllo** | Driver sull'API pubblica; fixture ER05-B (riciclo, cancel race) e cattura D1.4B-6 ETH come controllo | Fixture identiche nella semantica; su D1.4B-6, con λ e ρ che riproducono la vecchia compensazione, stessi fill per ID rispetto a D3 o differenze tutte spiegate dal ritardo di feedback; suite e tracce storiche invariate | Fill diversi non spiegati; violazione degli invarianti D.3 |
| **E3B-4 Diagnostico E2A** | 4 mercati × griglia di latenza × fee {0 dai metadati, 0,001 stress} × 2 convenzioni di freschezza; protocollo congelato prima | Tutti gli invarianti; censura, cause e markout riportati; P&L solo descrittivo | Invarianti violati; segno della sensibilità alla latenza invertito senza spiegazione (vedi F) |
| **E3B-5 Acquisizione per il livello 2** (solo se E3B-4 la giustifica) | Raw + seed + `/api/v3/time` periodico + `/api/v3/trades` periodico per completezza; più sessioni in giorni diversi; copie normalizzate opzionali | Completezza dei trade per ID dimostrata; bound di clock bilaterali; protocollo preregistrato | Trade mancanti non spiegati |

- **Primo replay diagnostico economicamente informativo:** dopo E3B-3, su E2A, senza dati nuovi.
- **Replay qualificato difendibile:** dopo E3B-5, su più sessioni con completezza dei trade dimostrata e protocollo
  preregistrato. Anche allora l'evidenza resta condizionata al modello di fill. Le decisioni economiche richiedono il
  livello 3 (esecuzioni reali).

---

## F. Falsificazione e regressione

| Rischio | Test che lo smentirebbe |
|---|---|
| Lookahead | **Metamorfico**: alterare o cancellare ogni evento ricevuto dopo L non deve cambiare nessuna decisione ≤ L. Più P(L) ≥ ogni tempo visibile a ogni ciclo |
| Tempi inventati | Ogni timestamp ha provenienza (campo raw o parametro); shift costante di tutti i tempi exchange → stessi risultati traslati; shift dei soli tempi locali → stesse decisioni |
| Trade duplicati o identità | ID unici; iniettare un frame duplicato → rifiuto (`duplicate trade_id` nel Paper); conteggio per simbolo uguale al normalizzato |
| Ricostruzione del book | Top ridotto = bookTicker a versione uguale; riapplicazione deterministica; seed coerente con il primo delta selezionato |
| Coda ignota | Con coda UNKNOWN un trade al prezzo non produce mai un fill (test esistente); opportunità riportate come censura |
| Fill fantasma | Ogni fill: `tradeId` esistente, lato opposto, prezzo del trade ≤ BID (≥ ASK), tempo fra arrivo e cancel effettivo, quantità ≤ volume del trade |
| Classificazione maker | Ogni ordine riempito aveva esito PASSIVE all'arrivo; nessun fill su REJECTED (ER05-D3) |
| Spesa eccessiva o inventario duplicato | Controllo capitale a ogni ciclo; guardia proiettata; nessuna ASK scoperta |
| Doppia contabilizzazione | Accounting = oracle Fraction; fill unici |
| Gap silenziosi | Qualunque gap di versione o book INVALID chiude la finestra; i cicli dentro un gap non decidono; conteggio esplicito |
| Comportamento frozen | Suite completa con confronto nominativo dei traceback; tracce C/D1/D2/D3 byte-identiche; test del decoder ETH invariati |
| P&L irrealisticamente positivo | Il P&L per fill non può superare lo spread catturato; il markout dei fill THROUGH deve risultare negativo in media. La sensibilità alla latenza deve avere segno plausibile (meno latenza ≥ più latenza): l'inverso è un allarme. Placebo: spostare il flusso dei trade di +X s rispetto al book deve degradare i risultati |
| Ritardo di feedback | Su D1.4B-6 il nuovo driver con ρ piccolo vede i fill prima di D3; reintroducendo ρ ≈ 2 s si riavvicina alla traccia D3 |

**Scenari che smentirebbero le ipotesi di questo report.**
- Una discrepanza ricorrente fra top ridotto e bookTicker a versione uguale: il book o la sorgente sono sbagliati.
- Eventi visibili con tempo exchange > P(L): il modello di clock è sbagliato.
- Deriva diversa fra simboli: non c'è un unico clock exchange.
- `tradeId` duplicati in una nuova cattura: l'identità non è garantita.
- Trade mancanti per ID nel confronto REST: il feed perde trade, e il replay va limitato o censurato.

---

## G. Decisione ingegneristica

1. **Problema fondamentale.**
   - Il replay storico usa il contratto temporale del Paper live: frontiera ritardata, clock da REST, formato causale
     del driver.
   - Su E2A questo diventa un falso blocco: i dati necessari ci sono, ma in una forma che quel contratto non accetta.
   - Su ER05-C/D3 diventa una distorsione economica: feedback ritardato di circa 2 s e latenza non identificata.
   - I veri limiti fondamentali sono altri: FIFO, completezza dei trade, latenza a senso unico.
2. **Soluzione.** Driver di replay offline a tempo di venue con agente causale.
   - Frame nativi decodificati con il descrittore pinned e ridotti con il reducer owned.
   - Modello di clock con garanzia di non-lookahead dai dati.
   - Latenze a scenario ancorate all'RTT.
   - Owner esistenti invariati tramite l'API pubblica guardata.
3. **Perché.** È l'unica opzione corretta offline che non duplica stato, scala ai 4 mercati con i dati già raccolti,
   rende esplicite latenza e censura, ed elimina la distorsione del feedback invece di ereditarla.
4. **Riusabile subito.**
   - Dataset E2A (identità, L2 contigua, tempi).
   - Descrittore pinned, reducer owned e logica di riapplicazione E3A.
   - Closed loop guardato, Paper maker-only, Risk B3, Accounting.
   - `summarize`/`render`/oracle di ER05-C; `suite_compare` D3.
5. **Da costruire o cambiare.**
   - Allowlist di simboli nel decoder: unica modifica produttiva, da autorizzare.
   - Sorgente nativa in streaming; modulo di riduzione condiviso; modello di clock offline; driver.
   - Convenzione esplicita per la freschezza della depth.
   - Per il livello 2: acquisizione con controlli di completezza e campioni di clock.
6. **Non stabilibile dall'evidenza esistente.** FIFO e fill reali, completezza dei trade E2A, offset e latenza a
   senso unico, impatto dei nostri ordini, fee del conto, redditività e qualunque inferenza statistica da una sola
   sessione.
7. **Passo successivo di massimo valore.** E3B-1 + E3B-2: sorgente nativa multi-simbolo con book owned e modello di
   clock, con i test di falsificazione del top contro il bookTicker e del non-lookahead.
   - Sblocca tutto il resto senza nuovi dati e senza toccare gli owner, salvo l'allowlist del decoder.
   - Se uno di questi test fallisce, il disegno va rivisto prima di qualsiasi replay economico.
