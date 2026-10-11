# STARK — D1.4B-3 / Causal Integration & Performance Optimization

**Decisione: Gate A PASS, Gate B PASS, Gate C `UNQUALIFIED`. Massimo autorizzabile: 0 cicli live Paper.** L'adapter causale converte le evidenze pubbliche MEXC originali in `TimedMarketEvent` ammissibili dal percorso timed nativo senza alterare il PaperExchange. Le ottimizzazioni eliminano la rivalidazione ripetuta della storia: a 100 checkpoint riconciliazione, START, D→route e D→completion costano da 2,0× a 3,8× meno (p50), con risultati logici identici byte per byte. Entro l'orizzonte candidato di 10 cicli D→route resta sotto 20 ms in 231/231 cicli misurati. I gate operativi Clock, P e deadline Risk restano però non dimostrati, e non esiste ancora un runner live Paper. D1.4B non è stata avviata.

Baseline verificata `8c653be2e8502414fed381e7d5ede3f2ae6b613d` (HEAD = master = origin/master = GitHub). Prove locali del 2026-10-11. Nessuna rete, credenziale, ordine o deploy. Le modifiche locali dell'utente (`market_universe_updated.py`, `run_tests.py`, `Claude outputs/`) sono preservate ed escluse dal commit.

## 0. Preflight e architettura

Componenti autorevoli invariati nel ruolo: `MexcCausalDriver` è l'unico riduttore del book e l'unica dedup dei trade; `CycleClock` è l'unica autorità di ammissione (ADMIT/DEFER/LATE); `_FreshPaperSession`/`RecoveryCoordinator` restano l'unico owner; journal, OMS, Risk, PaperExchange e Accounting sono quelli nativi. Non sono stati introdotti orchestratori, owner, code o state machine parallele. L'architettura A (consumer sincrono sul loop del feed, nessuno yield) resta il riferimento.

Baseline congelata: il codice `8c653be` è stato estratto con `git archive` in un albero separato ed eseguito con **lo stesso file di benchmark** (stesso SHA-256) usato poi sul codice ottimizzato, stessi parametri, stessa macchina, in sequenza e senza carichi concorrenti.

## A — Causal Integration

### Architettura dell'adapter

`integration/integration_files/market_event_adapter.py`, sul thread del feed:

`driver._output` → `drain_frames` (esistente: persiste la riga originale, poi trasferisce la proprietà) → `MarketEventAdapter.admit_frames` → `offer()` → `RecoveryCoordinator.run_timed_cycle(market_events=…)` → `settle(result)` oppure `abandon(error)`.

| Evento Paper | Sorgente pubblica | Regola |
| --- | --- | --- |
| `AggressiveTradeEvent` | `publicAggreDeals` | Solo gli indici `accepted_trade_indices` del driver (nessuna seconda dedup). `trade_id` originale, lato taker da `tradeType`, timestamp = `time` del trade (`TRADE_TIME`). |
| `BookLevelUpdate` | `publicAggreDepths` | Solo frame `APPLIED` in stato `ACTIVE`. Quantità assoluta del livello (0 = rimozione), timestamp = `sendTime` della pubblicazione (`DEPTH_PUBLICATION_TIME`), unico tempo exchange della pubblicazione aggregata. |
| `TopOfBookUpdate` | book autorevole del driver | Nuovo campo opzionale `CausalFrame.top`, valorizzato con il top che il driver già calcolava, copiato **prima** del campionamento di `available_at` e solo quando il book è esattamente al nonce del frame. |

Ogni evento conserva in `MarketEventProvenance` (nuovo campo opzionale di `TimedMarketEvent`): source, generation, sequenza di ricezione, `raw_sha256`, `prefix_sha256`, posizione nel frame, semantica del tempo e testo decimale originale. `received` e `available` sono gli oggetti `ReceiveClock` originali del frame, mai ricampionati. I numeri passano per `exact_float` e, prima di Paper, per la stessa regola di griglia di `PaperExchange._check_on_grid` (step, 15 cifre) più il tick di prezzo.

Non convertiti, sempre contati e mai inventati: delta di bootstrap o superati dallo snapshot (nessuno stato temporizzato del book), il REST seed senza timestamp, il canale `bookTicker` (secondo top non coerente con il book).

### Proprietà causali

- **Nessun timestamp di ricezione come event time.** Nessuna retrodatazione e nessun dato futuro: l'ammissione resta interamente a `CycleClock` (availability ≤ D, `F_prev < t ≤ F_target`, DEFER oltre il target, LATE terminale).
- **Contiguità**: sequenza di ricezione contigua, sorgente e generation costanti, availability coerente con la ricezione; altrimenti errore terminale.
- **Frontiera iniziale**: un evento con `t ≤` frontier iniziale è storia pre-sessione solo se era disponibile prima dell'osservazione di avvio; in ogni altro caso sarebbe stato omesso dal prefix della sessione, quindi è terminale.
- **Bounded admission**: `max_pending_events`, con capacità verificata **prima** di qualunque append. Overflow, numeri incompatibili, fault del feed o dello storage chiudono l'adapter in modo terminale (latched). I frame già trasferiti restano nelle evidenze persistite da `drain_frames`: nessuna perdita silenziosa.
- **Deferred**: ripresi per identità e nell'ordine originale, in testa alla coda. Gli eventi offerti a un ciclo fallito non vengono mai riofferti (nessun replay); `close()` conta gli eventi non ammessi, che non passano a un'altra sessione.

### Test (`recovery/recovery_tests/test_market_event_adapter.py`, driver pinned reale con wire sintetico, sessione timed nativa, SQLite reale)

| # | Caso | Esito verificato |
| --- | --- | --- |
| 1 | Validi, ordinati, disponibili | 2 livelli + top + trade ammessi; metadata FEEDBACK nel journal; fill parziale 0,3 e Accounting coerente; valori decimali uguali al wire. |
| 2 | Duplicati | La ridistribuzione esatta è scartata dalla dedup del driver (1 evento); un ID uguale con contenuto diverso diventa fault del feed → adapter chiuso. |
| 3 | Ricevuti dopo D | Dentro il frontier: diniego e quarantena, journal invariato. Oltre il frontier: DEFER, stessi oggetti, ammessi al ciclo successivo. |
| 4 | Event time prima del frontier | LATE → quarantena; storia pre-sessione contata, omissione post-avvio terminale. |
| 5 | Pubblicazione fuori ordine | Offerti in ordine di ricezione, processati da Paper in ordine di event time. |
| 6 | Numeri o quantità incompatibili | Rifiuto prima di Paper; coda e frontiera Paper invariate. |
| 7 | Disponibilità futura o incoerente | Availability precedente alla ricezione rifiutata; availability dopo D gestita da `CycleClock`. |
| 8 | Overflow | Errore terminale senza ammissione parziale. |
| 9 | Fault del feed | Rifiuto prima di qualunque trasferimento; output del driver ed evidenze intatte. |
| 10 | Arresto e recovery | Deferred non trasferiti; halt nativo HALT_NOT_CLEAN; dominio quarantinato rifiuta il successore. |

**Equivalenza con le evidenze originali del driver** (1.818 `CausalFrame` D1.4A, copia read-only): 1.818/1.818 frame ridecodificate identiche dal decoder pinned; 361/361 trade accettati convertiti con prezzo, quantità, lato, tempo, `received`/`available` identici; ID unici; 20.285/20.285 livelli dei frame APPLIED/ACTIVE; ordine di ricezione preservato. Con la griglia venue candidata (tick 0,01, step 0,00001) il PaperExchange congelato elabora **20.646/20.646** eventi senza errori. Con la griglia della fixture (step 0,1) l'adapter rifiuta fail-closed. I top non sono presenti nelle evidenze D1.4A (il campo è nuovo).

### Limiti espliciti

- Il depth MEXC è aggregato a 100 ms: Paper vede lo stato finale dei livelli nella finestra, non ogni cambiamento, e non c'è L3 né posizione reale in coda. Il `sendTime` è il tempo della pubblicazione (documentato come event time), non del singolo cambiamento.
- I livelli del REST seed non hanno timestamp: Paper impara il book solo dai diff successivi. Con `max_book_age_ms` = 1.000 un livello invariato diventa "non noto" (queue UNKNOWN), per semantica Paper congelata.
- **Lo stream dei trade aggregati non ha sequenza**: l'ID esiste ma un messaggio perso non è rilevabile dal protocollo. Il depth ha versioni contigue (buco rilevato, fail-stop). La completezza del prefix dei trade non è quindi dimostrabile (vedi C).
- L'adapter non è un runner live: collega driver e sessione, ma nessun comando live Paper è stato creato.

## B — Performance Engineering

### B2 — Profiling della baseline

cProfile su 11 cicli `timed_churn` a ~90–100 checkpoint: 12,5 s profilati, di cui il 52% in `durable_journal._canonical_payload` → `_validate_json`, ossia 5,66 milioni di chiamate ricorsive. Causa: ogni ciclo rilegge e rivalida l'intero journal 4 volte (riconciliazione ×2, START, CHECKPOINT); ogni scansione ricostruisce le `RiskDecision` (1,6 s) e i digest dei checkpoint (2,4 s) di tutta la storia; il replay completo dell'audit avviene 2 volte per ciclo (2,3 s); a ogni riconciliazione lo snapshot del candidato veniva canonicalizzato tre volte. SQLite `execute` vale 0,22 s, quindi la durabilità non è il collo di bottiglia. Prima di D pesa la riconciliazione; dopo D pesano START e decisione (D→route), poi CHECKPOINT e completion (D→completion).

### B3 — Modifiche

| Modifica | File | Garanzia preservata |
| --- | --- | --- |
| `VerifiedMemo`: memo FIFO limitato in byte di **risultati di verifica puri**, chiave = contenuto esatto con tipi (`exact_key`: 1, 1.0 e True distinti). Le eccezioni non vengono mai memorizzate. | `durable_journal.py` | Lo storage è riletto integralmente a ogni accesso (stessa query, `PRAGMA integrity_check`, schema, ordine delle sequenze). Un byte o un tipo diverso produce una chiave diversa e quindi la rivalidazione completa. |
| Verdetto per riga del journal memoizzato; al primo incontro `_is_canonical_text`, verdetto identico a `_canonical_payload(json.loads(t)) == t` in C. | `durable_journal.py` | Equivalenza verificata su casi limite (NaN, Infinity, surrogati solitari e appaiati, chiavi, spazi, interi grandi) e via mutation. |
| `_validate_json`: stesse regole, scalari controllati inline. | `durable_journal.py` | Verdetti identici all'originale su 3.000 payload casuali, inclusi tipi non validi. |
| Bytes canonici della riga per il digest di prefisso, `RiskDecision` decodificata, digest di stato del checkpoint: memo per record esatto. | `state_bridge.py` | Il prefisso è sempre ri-hashato byte per byte; un record modificato produce un miss. |
| Decodifica delle evidenze PREPARED/FEEDBACK per testo canonico esatto. | `history_inspection.py` | I DTO restituiti sono frozen. |
| Snapshot del candidato: una sola canonicalizzazione, digest = sha256 dello stesso testo. | `history_inspection.py` | Uguaglianza per definizione di `codec.digest`; il costruttore `HistoricalCandidate` verifica ancora canonicità e digest. |

Nessun cambiamento a fsync, `synchronous=EXTRA`, journal DELETE, ordine dei COMMIT, schema, record, timestamp, Risk, OMS, Paper, fill model o strategia.

**Valutato e non introdotto**: riuso o replay incrementale dell'audit (`_restore_state`), oggi il termine lineare principale (~40% del residuo). Una chiave esatta sui suoi input costa quasi quanto il replay; una basata sull'uguaglianza Python confonderebbe `1` e `True`. Un replay incrementale riprendibile da un prefisso verificato richiede clonare owner mutabili e rivedere un contratto frozen: va proposto come task separato con prova di equivalenza dedicata.

### B5 — Benchmark prima/dopo

Stesso harness (SHA-256 identico), 7 ripetizioni × 3 profili × 101 cicli, livelli 0/10/25/50/100 checkpoint prima del ciclo. n=7 per cella (riconciliazione n=49): con n=7 p95=p99=max per nearest rank, quindi non sono stime robuste delle code. Clock e feed sono sintetici: le misure sono di CPU, non garanzie di deadline. Durata della campagna 385,1 s → 194,1 s.

Sintesi a 100 checkpoint (p50, baseline → ottimizzato): `timed_churn` riconciliazione 208,64 → 102,71 ms (2,03×), START 71,66 → 20,95 ms (3,42×), D→route 76,02 → 25,49 ms (2,98×), D→completion 196,99 → 84,91 ms (2,32×), blocco loop 407,94 → 222,07 ms (1,84×); `timed_flat` riconciliazione 54,96 → 14,33 ms (3,83×). A 0 checkpoint il costo è invariato (~1,0×): il guadagno elimina la crescita dovuta alla rivalidazione ripetuta della storia, non il costo fisso del ciclo (COMMIT SQLite inclusi).

#### Orizzonte candidato (cicli 0–10, ogni ciclo misurato; n=77 per profilo)

| Profilo / cicli 0–10 | Metrica | n | Baseline p50/p95/p99/max | Ottimizzato p50/p95/p99/max | Speedup p50 | Superamenti base → ott. |
| --- | --- | ---: | --- | --- | ---: | --- |
| timed_flat / all | D→route | 77 | 15,45 / 18,65 / 25,36 / 25,36 | 8,04 / 8,54 / 8,80 / 8,80 | 1,92× | 2 → 0 |
| timed_flat / all | D→completion | 77 | 31,15 / 36,70 / 44,60 / 44,60 | 16,07 / 17,21 / 18,07 / 18,07 | 1,94× | 0 → 0 |
| timed_flat / all | End-to-end | 77 | 35,86 / 43,16 / 52,19 / 52,19 | 18,07 / 19,44 / 20,57 / 20,57 | 1,98× |  |
| timed_flat / all | Blocco loop | 77 | 35,87 / 43,18 / 52,22 / 52,22 | 18,08 / 19,45 / 20,58 / 20,58 | 1,98× | 0 → 0 |
| timed_flat / all | START | 77 | 8,55 / 10,69 / 14,04 / 14,04 | 4,12 / 4,55 / 4,83 / 4,83 | 2,07× |  |
| timed_flat / all | CHECKPOINT | 77 | 9,29 / 11,43 / 12,48 / 12,48 | 4,69 / 5,15 / 5,42 / 5,42 | 1,98× |  |
| timed_fills / all | D→route | 77 | 16,75 / 20,21 / 21,90 / 21,90 | 8,47 / 9,76 / 11,39 / 11,39 | 1,98× | 5 → 0 |
| timed_fills / all | D→completion | 77 | 35,78 / 44,61 / 125,78 / 125,78 | 19,07 / 22,61 / 80,94 / 80,94 | 1,88× | 1 → 0 |
| timed_fills / all | End-to-end | 77 | 47,22 / 62,81 / 126,24 / 126,24 | 25,33 / 34,51 / 87,37 / 87,37 | 1,86× |  |
| timed_fills / all | Blocco loop | 77 | 47,24 / 62,84 / 126,30 / 126,30 | 25,35 / 34,53 / 87,38 / 87,38 | 1,86× | 1 → 0 |
| timed_fills / all | START | 77 | 9,70 / 12,73 / 13,88 / 13,88 | 4,41 / 5,29 / 5,64 / 5,64 | 2,20× |  |
| timed_fills / all | CHECKPOINT | 77 | 12,35 / 17,56 / 18,89 / 18,89 | 6,85 / 8,91 / 49,72 / 49,72 | 1,80× |  |
| timed_churn / all | D→route | 77 | 17,24 / 20,83 / 44,97 / 44,97 | 8,61 / 9,78 / 10,10 / 10,10 | 2,00× | 13 → 0 |
| timed_churn / all | D→completion | 77 | 37,41 / 46,25 / 67,90 / 67,90 | 19,83 / 23,52 / 46,96 / 46,96 | 1,89× | 0 → 0 |
| timed_churn / all | End-to-end | 77 | 49,12 / 71,09 / 86,15 / 86,15 | 25,84 / 34,19 / 56,48 / 56,48 | 1,90× |  |
| timed_churn / all | Blocco loop | 77 | 49,14 / 71,11 / 86,16 / 86,16 | 25,85 / 34,21 / 56,50 / 56,50 | 1,90× | 0 → 0 |
| timed_churn / all | START | 77 | 10,14 / 13,91 / 37,58 / 37,58 | 4,45 / 5,41 / 5,77 / 5,77 | 2,28× |  |
| timed_churn / all | CHECKPOINT | 77 | 13,42 / 18,53 / 21,66 / 21,66 | 7,50 / 10,05 / 33,85 / 33,85 | 1,79× |  |
| timed_churn / normal | D→route | 63 | 17,24 / 20,83 / 44,97 / 44,97 | 8,57 / 9,71 / 10,10 / 10,10 | 2,01× | 13 → 0 |
| timed_churn / normal | D→completion | 63 | 37,41 / 46,25 / 67,90 / 67,90 | 19,83 / 23,52 / 46,96 / 46,96 | 1,89× | 0 → 0 |
| timed_churn / normal | End-to-end | 63 | 49,12 / 71,09 / 86,15 / 86,15 | 25,84 / 34,19 / 56,48 / 56,48 | 1,90× |  |
| timed_churn / normal | Blocco loop | 63 | 49,14 / 71,11 / 86,16 / 86,16 | 25,85 / 34,21 / 56,50 / 56,50 | 1,90× | 0 → 0 |
| timed_churn / normal | START | 63 | 10,07 / 13,91 / 37,58 / 37,58 | 4,44 / 5,41 / 5,77 / 5,77 | 2,27× |  |
| timed_churn / normal | CHECKPOINT | 63 | 13,42 / 18,53 / 21,66 / 21,66 | 7,50 / 10,05 / 33,85 / 33,85 | 1,79× |  |
| timed_churn / restricted | D→route | 14 | 17,80 / 19,69 / 19,69 / 19,69 | 8,77 / 9,82 / 9,82 / 9,82 | 2,03× | 0 → 0 |
| timed_churn / restricted | D→completion | 14 | 36,45 / 42,34 / 42,34 / 42,34 | 19,33 / 21,95 / 21,95 / 21,95 | 1,89× | 0 → 0 |
| timed_churn / restricted | End-to-end | 14 | 47,77 / 60,62 / 60,62 / 60,62 | 23,79 / 31,19 / 31,19 / 31,19 | 2,01× |  |
| timed_churn / restricted | Blocco loop | 14 | 47,79 / 60,64 / 60,64 / 60,64 | 23,81 / 31,21 / 31,21 / 31,21 | 2,01× | 0 → 0 |
| timed_churn / restricted | START | 14 | 10,16 / 12,39 / 12,39 / 12,39 | 4,47 / 5,14 / 5,14 / 5,14 | 2,27× |  |
| timed_churn / restricted | CHECKPOINT | 14 | 12,52 / 16,36 / 16,36 / 16,36 | 6,62 / 8,90 / 8,90 / 8,90 | 1,89× |  |

D→route oltre 20 ms: 2 → 0 (`timed_flat`), 5 → 0 (`timed_fills`), 13 → 0 (`timed_churn`) su 77; massimo misurato ottimizzato 8,80 / 11,39 / 10,10 ms. Blocco loop oltre 100 ms: 1 → 0 (`timed_fills`). I cicli ristretti di continuità CANCEL (n=14) hanno D→route p50 8,77 ms e massimo 9,82 ms.

#### Progressione completa

| Profilo @ checkpoint | Metrica | Baseline p50/p95/p99/max | Ottimizzato p50/p95/p99/max | Speedup p50 | Riduzione p50 | Superamenti base → ott. |
| --- | --- | --- | --- | ---: | ---: | --- |
| timed_flat@0 | Riconciliazione | 0,35 / 0,47 / 0,48 / 0,48 | 0,23 / 0,32 / 0,33 / 0,33 | 1,53× | 34,54 % |  |
| timed_flat@0 | START | 3,92 / 4,20 / 4,20 / 4,20 | 3,94 / 4,82 / 4,82 / 4,82 | 0,99× | -0,63 % |  |
| timed_flat@0 | CHECKPOINT | 4,43 / 5,67 / 5,67 / 5,67 | 4,26 / 4,50 / 4,50 / 4,50 | 1,04× | 3,77 % |  |
| timed_flat@0 | D→route | 7,80 / 7,96 / 7,96 / 7,96 | 7,82 / 8,77 / 8,77 / 8,77 | 1,00× | -0,24 % | 0 → 0 / 7 |
| timed_flat@0 | D→completion | 15,51 / 16,88 / 16,88 / 16,88 | 15,39 / 16,33 / 16,33 / 16,33 | 1,01× | 0,77 % | 0 → 0 / 7 |
| timed_flat@0 | End-to-end | 15,95 / 17,32 / 17,32 / 17,32 | 15,72 / 16,64 / 16,64 / 16,64 | 1,01× | 1,41 % |  |
| timed_flat@0 | Blocco loop | 15,98 / 17,36 / 17,36 / 17,36 | 15,77 / 16,67 / 16,67 / 16,67 | 1,01× | 1,33 % | 0 → 0 / 7 |
| timed_flat@10 | Riconciliazione | 7,27 / 8,74 / 9,11 / 9,11 | 2,55 / 3,21 / 3,96 / 3,96 | 2,85× | 64,87 % |  |
| timed_flat@10 | START | 7,27 / 8,08 / 8,08 / 8,08 | 4,59 / 4,79 / 4,79 / 4,79 | 1,58× | 36,84 % |  |
| timed_flat@10 | CHECKPOINT | 8,09 / 9,63 / 9,63 / 9,63 | 5,09 / 5,39 / 5,39 / 5,39 | 1,59× | 37,06 % |  |
| timed_flat@10 | D→route | 11,39 / 13,11 / 13,11 / 13,11 | 8,45 / 8,66 / 8,66 / 8,66 | 1,35× | 25,78 % | 0 → 0 / 7 |
| timed_flat@10 | D→completion | 22,76 / 26,14 / 26,14 / 26,14 | 16,92 / 17,65 / 17,65 / 17,65 | 1,34× | 25,63 % | 0 → 0 / 7 |
| timed_flat@10 | End-to-end | 29,70 / 33,56 / 33,56 / 33,56 | 19,63 / 20,28 / 20,28 / 20,28 | 1,51× | 33,89 % |  |
| timed_flat@10 | Blocco loop | 29,71 / 33,58 / 33,58 / 33,58 | 19,65 / 20,30 / 20,30 / 20,30 | 1,51× | 33,87 % | 0 → 0 / 7 |
| timed_flat@25 | Riconciliazione | 15,30 / 15,96 / 16,24 / 16,24 | 4,57 / 5,80 / 33,53 / 33,53 | 3,35× | 70,12 % |  |
| timed_flat@25 | START | 11,80 / 13,09 / 13,09 / 13,09 | 5,86 / 6,20 / 6,20 / 6,20 | 2,01× | 50,33 % |  |
| timed_flat@25 | CHECKPOINT | 12,91 / 13,28 / 13,28 / 13,28 | 6,55 / 6,64 / 6,64 / 6,64 | 1,97× | 49,26 % |  |
| timed_flat@25 | D→route | 15,91 / 17,18 / 17,18 / 17,18 | 9,82 / 10,97 / 10,97 / 10,97 | 1,62× | 38,30 % | 0 → 0 / 7 |
| timed_flat@25 | D→completion | 32,36 / 33,86 / 33,86 / 33,86 | 19,74 / 20,60 / 20,60 / 20,60 | 1,64× | 39,01 % | 0 → 0 / 7 |
| timed_flat@25 | End-to-end | 47,78 / 54,69 / 54,69 / 54,69 | 24,30 / 25,27 / 25,27 / 25,27 | 1,97× | 49,14 % |  |
| timed_flat@25 | Blocco loop | 47,80 / 54,71 / 54,71 / 54,71 | 24,32 / 25,28 / 25,28 / 25,28 | 1,97× | 49,12 % | 0 → 0 / 7 |
| timed_flat@50 | Riconciliazione | 28,50 / 29,94 / 30,58 / 30,58 | 7,85 / 8,54 / 9,24 / 9,24 | 3,63× | 72,45 % |  |
| timed_flat@50 | START | 20,47 / 20,92 / 20,92 / 20,92 | 7,81 / 8,08 / 8,08 / 8,08 | 2,62× | 61,87 % |  |
| timed_flat@50 | CHECKPOINT | 21,70 / 24,10 / 24,10 / 24,10 | 8,84 / 8,98 / 8,98 / 8,98 | 2,45× | 59,24 % |  |
| timed_flat@50 | D→route | 24,49 / 26,01 / 26,01 / 26,01 | 11,64 / 12,25 / 12,25 / 12,25 | 2,10× | 52,48 % | 7 → 0 / 7 |
| timed_flat@50 | D→completion | 49,33 / 52,29 / 52,29 / 52,29 | 23,87 / 24,63 / 24,63 / 24,63 | 2,07× | 51,63 % | 0 → 0 / 7 |
| timed_flat@50 | End-to-end | 78,26 / 83,25 / 83,25 / 83,25 | 31,89 / 32,53 / 32,53 / 32,53 | 2,45× | 59,26 % |  |
| timed_flat@50 | Blocco loop | 78,28 / 83,27 / 83,27 / 83,27 | 31,90 / 32,55 / 32,55 / 32,55 | 2,45× | 59,25 % | 0 → 0 / 7 |
| timed_flat@100 | Riconciliazione | 54,96 / 60,27 / 60,91 / 60,91 | 14,33 / 15,76 / 38,74 / 38,74 | 3,83× | 73,92 % |  |
| timed_flat@100 | START | 35,36 / 36,66 / 36,66 / 36,66 | 11,71 / 12,05 / 12,05 / 12,05 | 3,02× | 66,88 % |  |
| timed_flat@100 | CHECKPOINT | 38,49 / 63,83 / 63,83 / 63,83 | 12,99 / 13,18 / 13,18 / 13,18 | 2,96× | 66,26 % |  |
| timed_flat@100 | D→route | 39,35 / 40,74 / 40,74 / 40,74 | 15,82 / 16,56 / 16,56 / 16,56 | 2,49× | 59,79 % | 7 → 0 / 7 |
| timed_flat@100 | D→completion | 81,32 / 107,04 / 107,04 / 107,04 | 32,21 / 32,73 / 32,73 / 32,73 | 2,52× | 60,39 % | 1 → 0 / 7 |
| timed_flat@100 | End-to-end | 136,22 / 163,74 / 163,74 / 163,74 | 46,44 / 47,52 / 47,52 / 47,52 | 2,93× | 65,90 % |  |
| timed_flat@100 | Blocco loop | 136,24 / 163,76 / 163,76 / 163,76 | 46,46 / 47,53 / 47,53 / 47,53 | 2,93× | 65,90 % | 7 → 0 / 7 |
| timed_fills@0 | Riconciliazione | 0,35 / 0,47 / 0,56 / 0,56 | 0,24 / 0,34 / 0,37 / 0,37 | 1,47× | 31,92 % |  |
| timed_fills@0 | START | 4,09 / 4,33 / 4,33 / 4,33 | 3,79 / 4,09 / 4,09 / 4,09 | 1,08× | 7,25 % |  |
| timed_fills@0 | CHECKPOINT | 5,15 / 6,12 / 6,12 / 6,12 | 4,97 / 5,20 / 5,20 / 5,20 | 1,04× | 3,51 % |  |
| timed_fills@0 | D→route | 8,14 / 8,87 / 8,87 / 8,87 | 7,89 / 8,56 / 8,56 / 8,56 | 1,03× | 3,12 % | 0 → 0 / 7 |
| timed_fills@0 | D→completion | 16,76 / 18,41 / 18,41 / 18,41 | 16,35 / 17,08 / 17,08 / 17,08 | 1,03× | 2,45 % | 0 → 0 / 7 |
| timed_fills@0 | End-to-end | 17,19 / 18,84 / 18,84 / 18,84 | 16,64 / 17,37 / 17,37 / 17,37 | 1,03× | 3,17 % |  |
| timed_fills@0 | Blocco loop | 17,22 / 18,88 / 18,88 / 18,88 | 16,67 / 17,40 / 17,40 / 17,40 | 1,03× | 3,14 % | 0 → 0 / 7 |
| timed_fills@10 | Riconciliazione | 19,24 / 30,14 / 44,29 / 44,29 | 9,64 / 10,66 / 35,02 / 35,02 | 2,00× | 49,91 % |  |
| timed_fills@10 | START | 9,77 / 11,13 / 11,13 / 11,13 | 5,13 / 6,09 / 6,09 / 6,09 | 1,91× | 47,53 % |  |
| timed_fills@10 | CHECKPOINT | 13,63 / 14,76 / 14,76 / 14,76 | 8,89 / 9,09 / 9,09 / 9,09 | 1,53× | 34,78 % |  |
| timed_fills@10 | D→route | 14,15 / 15,75 / 15,75 / 15,75 | 9,32 / 10,06 / 10,06 / 10,06 | 1,52× | 34,15 % | 0 → 0 / 7 |
| timed_fills@10 | D→completion | 32,00 / 33,05 / 33,05 / 33,05 | 21,68 / 22,28 / 22,28 / 22,28 | 1,48× | 32,27 % | 0 → 0 / 7 |
| timed_fills@10 | End-to-end | 51,61 / 55,51 / 55,51 / 55,51 | 31,37 / 32,24 / 32,24 / 32,24 | 1,65× | 39,21 % |  |
| timed_fills@10 | Blocco loop | 51,62 / 55,54 / 55,54 / 55,54 | 31,38 / 32,26 / 32,26 / 32,26 | 1,64× | 39,20 % | 0 → 0 / 7 |
| timed_fills@25 | Riconciliazione | 44,59 / 49,67 / 67,87 / 67,87 | 22,03 / 25,59 / 33,01 / 33,01 | 2,02× | 50,58 % |  |
| timed_fills@25 | START | 18,88 / 23,66 / 23,66 / 23,66 | 7,06 / 8,66 / 8,66 / 8,66 | 2,67× | 62,61 % |  |
| timed_fills@25 | CHECKPOINT | 26,84 / 27,96 / 27,96 / 27,96 | 14,81 / 15,36 / 15,36 / 15,36 | 1,81× | 44,81 % |  |
| timed_fills@25 | D→route | 23,16 / 27,91 / 27,91 / 27,91 | 11,17 / 12,88 / 12,88 / 12,88 | 2,07× | 51,78 % | 7 → 0 / 7 |
| timed_fills@25 | D→completion | 53,88 / 58,95 / 58,95 / 58,95 | 29,70 / 31,66 / 31,66 / 31,66 | 1,81× | 44,88 % | 0 → 0 / 7 |
| timed_fills@25 | End-to-end | 98,14 / 103,09 / 103,09 / 103,09 | 51,92 / 87,56 / 87,56 / 87,56 | 1,89× | 47,09 % |  |
| timed_fills@25 | Blocco loop | 98,16 / 103,11 / 103,11 / 103,11 | 51,94 / 87,59 / 87,59 / 87,59 | 1,89× | 47,09 % | 2 → 0 / 7 |
| timed_fills@50 | Riconciliazione | 86,82 / 113,16 / 117,59 / 117,59 | 43,14 / 78,17 / 87,84 / 87,84 | 2,01× | 50,31 % |  |
| timed_fills@50 | START | 32,05 / 33,75 / 33,75 / 33,75 | 11,03 / 11,42 / 11,42 / 11,42 | 2,91× | 65,59 % |  |
| timed_fills@50 | CHECKPOINT | 49,30 / 74,22 / 74,22 / 74,22 | 25,17 / 48,56 / 48,56 / 48,56 | 1,96× | 48,94 % |  |
| timed_fills@50 | D→route | 36,31 / 41,01 / 41,01 / 41,01 | 15,39 / 15,92 / 15,92 / 15,92 | 2,36× | 57,60 % | 7 → 0 / 7 |
| timed_fills@50 | D→completion | 88,49 / 112,30 / 112,30 / 112,30 | 44,21 / 68,10 / 68,10 / 68,10 | 2,00× | 50,04 % | 1 → 0 / 7 |
| timed_fills@50 | End-to-end | 183,39 / 214,44 / 214,44 / 214,44 | 87,27 / 110,45 / 110,45 / 110,45 | 2,10× | 52,41 % |  |
| timed_fills@50 | Blocco loop | 183,41 / 214,47 / 214,47 / 214,47 | 87,29 / 110,47 / 110,47 / 110,47 | 2,10× | 52,41 % | 7 → 1 / 7 |
| timed_fills@100 | Riconciliazione | 172,26 / 199,25 / 199,74 / 199,74 | 85,63 / 125,22 / 133,27 / 133,27 | 2,01× | 50,29 % |  |
| timed_fills@100 | START | 58,67 / 62,10 / 62,10 / 62,10 | 16,91 / 18,28 / 18,28 / 18,28 | 3,47× | 71,18 % |  |
| timed_fills@100 | CHECKPOINT | 92,64 / 120,74 / 120,74 / 120,74 | 45,81 / 80,16 / 80,16 / 80,16 | 2,02× | 50,55 % |  |
| timed_fills@100 | D→route | 63,27 / 66,31 / 66,31 / 66,31 | 21,12 / 23,09 / 23,09 / 23,09 | 3,00× | 66,62 % | 7 → 6 / 7 |
| timed_fills@100 | D→completion | 163,66 / 187,47 / 187,47 / 187,47 | 70,35 / 105,02 / 105,02 / 105,02 | 2,33× | 57,02 % | 7 → 1 / 7 |
| timed_fills@100 | End-to-end | 336,62 / 357,88 / 357,88 / 357,88 | 155,85 / 191,09 / 191,09 / 191,09 | 2,16× | 53,70 % |  |
| timed_fills@100 | Blocco loop | 336,64 / 357,90 / 357,90 / 357,90 | 155,87 / 191,11 / 191,11 / 191,11 | 2,16× | 53,70 % | 7 → 7 / 7 |
| timed_churn@0 | Riconciliazione | 0,34 / 0,51 / 0,58 / 0,58 | 0,24 / 0,33 / 0,34 / 0,34 | 1,45× | 30,91 % |  |
| timed_churn@0 | START | 4,03 / 6,57 / 6,57 / 6,57 | 3,68 / 3,95 / 3,95 / 3,95 | 1,10× | 8,75 % |  |
| timed_churn@0 | CHECKPOINT | 5,09 / 7,92 / 7,92 / 7,92 | 4,89 / 5,07 / 5,07 / 5,07 | 1,04× | 4,01 % |  |
| timed_churn@0 | D→route | 8,05 / 13,43 / 13,43 / 13,43 | 7,62 / 8,02 / 8,02 / 8,02 | 1,06× | 5,37 % | 0 → 0 / 7 |
| timed_churn@0 | D→completion | 16,53 / 27,30 / 27,30 / 27,30 | 15,86 / 16,59 / 16,59 / 16,59 | 1,04× | 4,05 % | 0 → 0 / 7 |
| timed_churn@0 | End-to-end | 16,98 / 27,71 / 27,71 / 27,71 | 16,16 / 16,95 / 16,95 / 16,95 | 1,05× | 4,86 % |  |
| timed_churn@0 | Blocco loop | 17,01 / 27,75 / 27,75 / 27,75 | 16,19 / 16,99 / 16,99 / 16,99 | 1,05× | 4,83 % | 0 → 0 / 7 |
| timed_churn@10 | Riconciliazione | 21,86 / 26,49 / 28,79 / 28,79 | 10,65 / 12,03 / 51,92 / 51,92 | 2,05× | 51,28 % |  |
| timed_churn@10 | START | 10,60 / 15,78 / 15,78 / 15,78 | 5,21 / 5,57 / 5,57 / 5,57 | 2,04× | 50,88 % |  |
| timed_churn@10 | CHECKPOINT | 15,44 / 18,37 / 18,37 / 18,37 | 9,89 / 10,13 / 10,13 / 10,13 | 1,56× | 35,93 % |  |
| timed_churn@10 | D→route | 14,82 / 19,92 / 19,92 / 19,92 | 9,26 / 9,83 / 9,83 / 9,83 | 1,60× | 37,51 % | 0 → 0 / 7 |
| timed_churn@10 | D→completion | 34,08 / 44,49 / 44,49 / 44,49 | 22,79 / 23,23 / 23,23 / 23,23 | 1,50× | 33,14 % | 0 → 0 / 7 |
| timed_churn@10 | End-to-end | 59,71 / 67,29 / 67,29 / 67,29 | 33,55 / 33,84 / 33,84 / 33,84 | 1,78× | 43,81 % |  |
| timed_churn@10 | Blocco loop | 59,73 / 67,31 / 67,31 / 67,31 | 33,56 / 33,86 / 33,86 / 33,86 | 1,78× | 43,81 % | 0 → 0 / 7 |
| timed_churn@25 | Riconciliazione | 51,35 / 58,25 / 77,66 / 77,66 | 24,31 / 25,93 / 55,37 / 55,37 | 2,11× | 52,67 % |  |
| timed_churn@25 | START | 21,52 / 23,74 / 23,74 / 23,74 | 7,54 / 8,68 / 8,68 / 8,68 | 2,85× | 64,95 % |  |
| timed_churn@25 | CHECKPOINT | 30,78 / 34,74 / 34,74 / 34,74 | 16,50 / 17,07 / 17,07 / 17,07 | 1,87× | 46,40 % |  |
| timed_churn@25 | D→route | 25,97 / 30,67 / 30,67 / 30,67 | 11,79 / 12,98 / 12,98 / 12,98 | 2,20× | 54,60 % | 7 → 0 / 7 |
| timed_churn@25 | D→completion | 60,83 / 71,78 / 71,78 / 71,78 | 32,20 / 33,65 / 33,65 / 33,65 | 1,89× | 47,06 % | 0 → 0 / 7 |
| timed_churn@25 | End-to-end | 111,37 / 126,26 / 126,26 / 126,26 | 56,56 / 57,66 / 57,66 / 57,66 | 1,97× | 49,21 % |  |
| timed_churn@25 | Blocco loop | 111,40 / 126,28 / 126,28 / 126,28 | 56,58 / 57,68 / 57,68 / 57,68 | 1,97× | 49,21 % | 7 → 0 / 7 |
| timed_churn@50 | Riconciliazione | 99,14 / 127,43 / 133,40 / 133,40 | 48,58 / 82,01 / 101,40 / 101,40 | 2,04× | 51,00 % |  |
| timed_churn@50 | START | 36,48 / 61,29 / 61,29 / 61,29 | 12,05 / 12,36 / 12,36 / 12,36 | 3,03× | 66,98 % |  |
| timed_churn@50 | CHECKPOINT | 57,23 / 64,66 / 64,66 / 64,66 | 29,05 / 58,01 / 58,01 / 58,01 | 1,97× | 49,23 % |  |
| timed_churn@50 | D→route | 40,87 / 65,63 / 65,63 / 65,63 | 16,39 / 16,77 / 16,77 / 16,77 | 2,49× | 59,89 % | 7 → 0 / 7 |
| timed_churn@50 | D→completion | 102,74 / 124,92 / 124,92 / 124,92 | 49,00 / 78,22 / 78,22 / 78,22 | 2,10× | 52,31 % | 5 → 0 / 7 |
| timed_churn@50 | End-to-end | 213,88 / 222,54 / 222,54 / 222,54 | 98,16 / 125,57 / 125,57 / 125,57 | 2,18× | 54,10 % |  |
| timed_churn@50 | Blocco loop | 213,91 / 222,57 / 222,57 / 222,57 | 98,19 / 125,59 / 125,59 / 125,59 | 2,18× | 54,10 % | 7 → 2 / 7 |
| timed_churn@100 | Riconciliazione | 208,64 / 237,72 / 251,62 / 251,62 | 102,71 / 142,39 / 157,54 / 157,54 | 2,03× | 50,77 % |  |
| timed_churn@100 | START | 71,66 / 76,44 / 76,44 / 76,44 | 20,95 / 64,33 / 64,33 / 64,33 | 3,42× | 70,76 % |  |
| timed_churn@100 | CHECKPOINT | 117,17 / 141,13 / 141,13 / 141,13 | 56,23 / 56,85 / 56,85 / 56,85 | 2,08× | 52,01 % |  |
| timed_churn@100 | D→route | 76,02 / 84,25 / 84,25 / 84,25 | 25,49 / 68,91 / 68,91 / 68,91 | 2,98× | 66,47 % | 7 → 7 / 7 |
| timed_churn@100 | D→completion | 196,99 / 223,50 / 223,50 / 223,50 | 84,91 / 128,61 / 128,61 / 128,61 | 2,32× | 56,90 % | 7 → 3 / 7 |
| timed_churn@100 | End-to-end | 407,91 / 431,80 / 431,80 / 431,80 | 222,05 / 231,59 / 231,59 / 231,59 | 1,84× | 45,57 % |  |
| timed_churn@100 | Blocco loop | 407,94 / 431,82 / 431,82 / 431,82 | 222,07 / 231,62 / 231,62 / 231,62 | 1,84× | 45,56 % | 7 → 7 / 7 |

#### Memoria di picco

Esecuzione separata con `tracemalloc`, i cui tempi non sono confrontabili; una ripetizione per profilo, 101 cicli. Picco cumulativo del processo di benchmark.

| Profilo | Baseline picco tracemalloc | Ottimizzato | Variazione |
| --- | ---: | ---: | ---: |
| timed_flat (101 cicli) | 4,43 MB | 8,09 MB | +82 % |
| timed_fills (101 cicli) | 14,50 MB | 21,82 MB | +51 % |
| timed_churn (101 cicli) | 18,27 MB | 26,65 MB | +46 % |

La memoria cresce: i memo trattengono i verdetti e le righe verificate della sessione, quindi lo spazio cresce con il journal (~+3,6–8,4 MB a 100 cicli). Sono limitati per costruzione (budget FIFO 64+64+32+32+64 MiB). I pesi stimano i byte del contenuto, non l'overhead degli oggetti Python. È un compromesso dichiarato, non una riduzione.

### B6 — Equivalenza e integrità

- **Equivalenza logica, 17 traiettorie** (4 profili × 0/10/25/100 checkpoint, più il riproduttore CANCEL di D1.4B-0), stessi input su `8c653be` e sul codice ottimizzato, con l'UUID di sessione reso deterministico allo stesso modo in entrambi gli alberi. Identici: journal SQLite **byte per byte** (decisioni Risk, comandi OMS, feedback Paper, eventi, fill, partial, checkpoint e digest), report di riconciliazione finale, stato degli owner, Accounting, conteggi, ragioni Risk, esiti halt/quarantena. Marker di quarantena identici 13/13 a meno del percorso assoluto della directory di output.
- **Integrità** (`test_verified_memo.py`, 6 test): riscrittura non canonica di una riga già validata → `JournalIntegrityError`; falsificazione internamente coerente di un checkpoint (digest ricalcolato) → rilevata dal prefisso del checkpoint successivo e quarantena; `RiskDecision` modificata in un record memoizzato → ridecodificata e rifiutata.
- **Mutation check mirati**: chiave per record grossolana (solo `record_id`) → rilevata; chiave senza tipi → rilevata; controllo dei surrogati rimosso → rilevato.
- **Fault injection START/PREPARED/FEEDBACK/CHECKPOINT**: test esistenti di persistenza, lifecycle e continuità (inclusi i 10 di D1.4B-1/2) tutti verdi sul codice ottimizzato.

### Problemi residui

Riconciliazione, CHECKPOINT e blocco del loop restano lineari nel numero di checkpoint (due replay completi dell'audit per ciclo). A 100 checkpoint D→route p50 è ancora 25,49 ms (`timed_churn`), sopra il budget. Il guadagno rende sostenibile in CPU l'orizzonte breve, non le sessioni lunghe.

## C — Paper Readiness

| Gate | Stato | Evidenza e prova mancante |
| --- | --- | --- |
| Continuità CANCEL | Supportata | D1.4B-1/2 invariata; cicli ristretti misurati entro budget CPU. |
| Feature / adapter | Supportato con limiti | Gate A PASS: conversione causale ed equivalenza con le evidenze originali. Restano i limiti A (depth aggregato, seed non temporizzato, nessuna L3). |
| Clock | **UNQUALIFIED** | Nessun nuovo campione: un solo RTT D1.4A (280,87 ms), scaduto. Mancano campione e anchor freschi sull'intero trial e una giustificazione di skew 50 ms, quantizzazione, drift 100 ppm e tolleranza 5 ms. Un singolo RTT non è una bound. Nessuna ClockQualification fittizia. |
| P | **UNQUALIFIED** | Bootstrap e ACTIVE restano distinti. Sulle 1.818 frame originali, wall di ricezione meno event time vale 343–393 ms (depth) e 375–473 ms (trade): mescola offset di clock e latenza, è osservativo e non una bound. Il protocollo non consente di provare la completezza del prefix dei trade (nessuna sequenza). |
| B | CPU sintetica entro budget sull'orizzonte; operativo **UNQUALIFIED** | 0/231 superamenti D→route e 0 blocchi oltre 100 ms nei cicli 0–10. Il Clock di fixture non segue il tempo reale: mancano ingestion live, backlog del feed concorrente, decoding, shutdown e una Clock qualificata per trasformare le misure in deadline. Broute e Bfeedback non sono stati modificati. |
| Health | **UNQUALIFIED per execution** | Dipende da Clock e P. |
| Deadline Risk | **Incompatibili** | Vedi C4. |
| Execution | **UNQUALIFIED** | Adapter presente; manca un runner live Paper supervisionato; filtri venue (PERCENT_PRICE_BY_SIDE, max notional) non modellati. |

### C4 — Timeout Risk

L'incompatibilità resta valida. L'aritmetica nativa dà un orizzonte di osservabilità di ACK e conferme di cancel di 1.600 ms con P=1.000, 1.000 ms con P=500, 800 ms con P=250 e **600 ms anche con P=100**. Con questo campione Clock la sola larghezza dell'intervallo (385 ms) supera i deadline candidati di 100 ms, quindi ridurre P non basta. Alternative, nessuna applicata:

1. **Deadline ≥ orizzonte + margine** (per esempio ≥ 2.000 ms con i parametri attuali). Ogni CANCEL potrebbe completarsi nel percorso ristretto (VETO nativo, senza PLACE). Costo: capitale riservato ed esposizione per ~8 cicli per ordine, finestra fill/cancel più lunga. La safety è preservata perché Risk continua a vietare nuovi ordini durante i pending.
2. **Clock più stretto** (RTT minore, skew qualificato più piccolo) e P qualificato più piccolo: riduce l'orizzonte, ma richiede le prove Clock/P mancanti.
3. **Mantenere 100 ms**: il primo CANCEL termina la sessione in quarantena (stop sicuro). Il trial osserva al più un PLACE/ACK e nessuna conferma di cancel.

La scelta riguarda capitale, esposizione e continuità: spetta all'utente.

### C5 — Orizzonte proposto del primo trial (non autorizzato)

- **Durata**: massimo 10 cicli operativi e 10 checkpoint oltre genesis; ACTIVE nominale 2 s a 200 ms, startup ≤ 15 s, warmup ≤ 90 s. Le prestazioni migliorate **non** estendono la durata.
- **Capitale Paper**: 0 ETH / 1.000 USDT; un livello, 100 notional per lato.
- **Configurazione immutabile**: RiskConfig D1.4A identica; fee pubbliche maker 0 / taker 0,0005 (scenario, non costo privato); latenze 40/70/30/60 ms; tick 0,01, step 0,00001, minimo 0,0001, min notional 1 USDT, da ricontrollare prima della run.
- **Deadline**: Broute 20 ms, Bfeedback 100 ms, max step 200 ms, expiry margin 10 ms (assunzioni non qualificate).
- **Buffer**: driver 512 frame / 8 MiB; adapter `max_pending_events` da fissare ≤ 10.000; evidence 10.000 frame / 32 MiB; trade id 10.000.
- **Stop**: ogni gate mancante prima dell'execution; Clock expiry/anomalia; diniego Health/Risk o HARD_STOP; deadline Risk nativi; adapter chiuso (overflow, grid, LATE, feed fault, storage); loop > 100 ms; limite di cicli.
- **Residui**: quarantena nativa con inventario e pending conservati, nessun flatten.

Rischi residui: un trade perso non è rilevabile; queue e liquidità nascosta non sono osservabili; l'offset del clock non è qualificato; la sessione si ferma alla prima cancellazione con i deadline attuali.

## Decisione finale

**`UNQUALIFIED`** — 0 cicli live Paper autorizzati. Evidenze mancanti:

1. ClockQualification fresca (campione e anchor originali) che copra startup→shutdown, con giustificazione di skew, quantizzazione, drift e tolleranza wall/monotonic.
2. Upper bound P e completezza del prefix necessario alla Paper; per i trade il protocollo pubblico non offre sequenze, quindi serve una fonte o un'assunzione esplicitamente accettata.
3. Decisione esplicita sui deadline `pending_new_timeout` / `cancel_pending_timeout` (100 ms contro un orizzonte ≥ 600–1.600 ms).
4. Runner live Paper supervisionato che usi driver, adapter e owner esistenti, con misure end-to-end di ingestion, backlog e shutdown sotto Clock reale.
5. Filtri venue non modellati gestiti o rifiutati.
6. Autorizzazione esplicita e separata di D1.4B.

Gate A e B sono software verificati; non rendono qualificato un limite temporale solo perché i test passano.

## Verifica e consegna

- Nuovi test dell'adapter: `test_market_event_adapter` 9/9. Equivalenza e integrità delle ottimizzazioni: `test_verified_memo` 6/6. Continuità D1.4B-1/2 e qualificazione: 16/16.
- Regressione dei moduli coinvolti (`oms`, `paper_execution`, `accounting`, `integration`, `risk`, `recovery`): 941/941 OK. Driver, decoder, feed evidence, scoped recovery, replay causale e `causal_clock`: 126/126 OK.
- Mutation check: tre mutazioni dei safeguard del memo, tutte rilevate (vedi B6).
- Benchmark comparativi: 21 + 21 traiettorie di progressione, 21 + 21 di orizzonte e 3 + 3 di memoria, baseline e ottimizzato con lo stesso harness. Equivalenza su 17 traiettorie per albero. Conversione delle 1.818 frame D1.4A.
- Suite completa `python -B run_tests.py`: 3.280 test (3.265 + 15 nuovi) in 250,7 s; 3.272 passati, 2 FAIL + 6 ERROR. Sono gli otto problemi Research storici, con identità, tipo, causa (`environment differs from frozen pin`) e traceback identici alla suite D1.4B-1/2. Il runner mantiene exit 1. Nessun test è stato disabilitato o indebolito; i source pin CCXT sono invariati.
- Diff audit: modificati `durable_journal.py`, `state_bridge.py`, `history_inspection.py` (ottimizzazioni), `mexc_causal_driver.py` (campo `top`), `causal_clock.py` (`MarketEventProvenance`, campo opzionale) e il benchmark opt-in (memoria, selezione profili, witness di equivalenza). Aggiunti adapter, due moduli di test, questo report, il benchmark JSON e il piano. Nessuna modifica a QuoteEngine, Risk, OMS, PaperExchange, Accounting, fill model, soglie, schema o durabilità del journal.
- Git: unico hook attivo `post-commit` (push verso origin), nessun bypass. Modifiche locali dell'utente preservate ed escluse. Un solo commit; SHA e verifica di HEAD/origin/GitHub nella consegna.
- Evidenze integrali fuori dalla repository in `stark_evidence/d1_4b3`: albero baseline, summary e result per traiettoria, journal, witness di equivalenza, conversione D1.4A, profili, log della suite.

