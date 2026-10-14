# STARK — ER05-E3B: qualificazione delle fasi 1–2

> Questo report fotografa la fase originale, commit 353abcc. La limitazione del
> codice alle quattro coppie è stata rimossa: vedere [GENERALIZATION.md](GENERALIZATION.md).
> Il cohort e l'evidenza E2A originali restano integralmente riproducibili.

Base: `51b7a5fb4d8919aee48c8a4c3ba48a3e55d79c91`, branch master.
Mandato: implementare sorgente nativa e modello temporale, fermandosi prima del
driver economico. Commit e push autorizzati dall'utente nel messaggio di consegna.

**E3B-1 PASS sul dataset E2A. E3B-2 PASS come contratto software condizionale,
NOT_EVALUABLE per lo scheduling fisico identificato dai soli dati E2A.**
Il modello P della revisione è falsificato: non viene usato operativamente.
L'integrazione economica con PaperExchange non è ancora qualificata.

## Perimetro e owner

Tutte le aggiunte sono in questo package research. Nessun file preesistente di
strategia, test frozen, dataset, manifest o owner è modificato. Le due modifiche
utente già presenti a `run_tests.py` e al market universe, e le directory utente
non tracciate, sono conservate ed escluse dal commit.

| Componente esistente | Riuso effettivo | Estensione research |
|---|---|---|
| E2A `capture.verify_bundle`, `SOURCE_FILES` | Verifica streaming di hash/file set e pin della cattura | Controlli di universo, metadata cap e pin installati |
| `MexcD1Decoder`, descriptor pinned | Costruttore/pool isolato, limiti, numeri, livelli, campi opaque e DTO | Override di decode con unico cambiamento semantico allo scope esplicito dei quattro simboli |
| `ValidatedMexc` | `parse_order_book`, `get_cache_index`, `handle_delta`, book CCXT | Orchestrazione offline del bootstrap; nessuna rete |
| `BookSupervisor` | FIRST_OBSERVATION/CONTIGUOUS, validazione struttura, ACTIVE, INVALID/FAIL_STOP | Timestamp di barriera storica tenuti separati dal profiling host |
| `common.mexc_book_protocol` | Reducer tail e selezione cache già usati dall'owner | Nessun reducer alternativo |
| E3A `OwnedBooks` | Sequenza di bootstrap adottata dopo lettura del codice | Non importato/refattorizzato: evita dipendenza dal suo harness economico e conserva il dossier storico |
| `ReceiveClock`, `MexcFrameReceipt` | Evidenza originale di ricezione e binding | NativeReader streaming e digest di prefisso |
| CycleClock/ClockQualification | Contratti letti e preservati | Un contratto offline separato, senza sampler o percentili |
| Quote/OMS/Risk/Accounting/Paper/Recovery/Pair Selector/guardia | Nessun cambiamento o routing nuovo | Nessun driver economico in questa fase |

La piccola ripetizione del corpo di decode è deliberata: lo scope ETH è hardcoded
nel decoder frozen e non esiste un hook pubblico per estenderlo. Gli helper e i
DTO restano riusati; i test differenziali confrontano gli envelope ETH esattamente.
Non si riscrivono frame in ETH per validarli e non si monkeypatcha il decoder.
I pin e la preservazione permettono di rilevare drift dei componenti riusati.

AuditIndex è un indice diagnostico SQLite a memoria limitata per ID e top storici,
non un nuovo owner di book, matching, capitale o inventario. Il book rimane di
ValidatedMexc; il controllo di validità rimane di BookSupervisor.

## Evidenza originale e ricostruzione L2

Input: `stark_evidence/er05_e2a/run_20261014_102759`.
Manifest SHA256: `f8f7b16a8a0c16132c483b9b9d7dc1e806d1a0334b74c809f73793653c5ce327`.
Frame SHA256: `ef10a391b25fb800fc375661c1f4f5c5ed7846562a94133d956694ea77b51c6b`.
Descriptor SHA256: `dd6ccca25be0f5eaa9f7ac2347a6c9f0756bce0ff70a4e3041decc158ef31a0c`.
CCXT 4.5.78 e fonti installate corrispondono ai pin della cattura; nessun upgrade.

| Simbolo | Frame raw | Depth native | Delta applicati | Superseduti dal seed | Trade/ID unici | Fingerprint numerici |
|---|---:|---:|---:|---:|---:|---:|
| APR/USDT | 121.516 | 48.961 | 48.930 | 31 | 854 | 850 |
| PAID/USDT | 141.363 | 68.907 | 68.879 | 28 | 718 | 680 |
| SMART/USDT | 120.859 | 47.152 | 47.126 | 26 | 3.625 | 3.580 |
| ETH/USDT | 149.317 | 71.295 | 71.250 | 45 | 18.314 | 18.298 |
| Totale | 533.055 | 236.315 | 236.185 | 130 | 23.511 | 23.408 |

Gli ID sono conservati per simbolo con molteplicità; zero duplicati ID e zero
conflitti in E2A. La deduplicazione per fingerprint perderebbe 103 osservazioni
legittime con ID distinti. Gli originali non vengono deduplicati dal reader.
I valori decimal sono confrontati esattamente, anche con formattazioni equivalenti;
nessuna tolleranza viene usata per ottenere uguaglianza.

Zero gap raw fra head e tail precedenti e zero rifiuti dell'owner. Ogni simbolo
ha un FIRST_OBSERVATION valido dopo seed e poi solo CONTIGUOUS. I 130 delta
precedenti sono superseduti tramite la selezione cache dell'owner, non cancellati
dall'archivio o ricostruiti da snapshot. Il nonce finale è:

| Simbolo | Nonce finale | Max livelli bid/ask | Max bootstrap buffer | Stato finale |
|---|---:|---:|---:|---|
| APR/USDT | 2.111.141.906 | 72 / 233 | 32 | ACTIVE |
| PAID/USDT | 334.349.249 | 121 / 176 | 30 | ACTIVE |
| SMART/USDT | 1.018.990.374 | 116 / 367 | 31 | ACTIVE |
| ETH/USDT | 63.640.413.814 | 2.047 / 2.373 | 49 | ACTIVE |

Sono conservate le transizioni BOOTSTRAPPING → VALIDATING → ACTIVE e il loro
binding al receipt sequence. Un book non è conoscibile prima di seed ricevuto
e ACTIVE; il flush della cache non retrodata la disponibilità dei delta.
I test sintetici dimostrano che gap, overlap/backwards e trasporto interrotto
portano a INVALID/FAIL_STOP e impediscono il riuso. E2A non ha un'interruzione
reale, quindi il recupero di un reale reconnect in questa cattura non è valutabile.
Un nuovo source/transport richiede nuovi reader/owner; non si uniscono lineage.

### Top ricostruito contro bookTicker

288.243 ticker raw: 276.394 sono confrontabili subito, 11.677 dopo la ricezione
della depth corrispondente. Totale **288.071 confronti esatti** di prezzo e
quantità bid/ask a identico nonce, **zero mismatch**. I confronti successivi sono
prove diagnostiche della venue, non anticipazioni messe a disposizione dell'agente.

Restano 172 ticker prima o al seed: APR 42, PAID 28, SMART 57, ETH 45. Per quelle
versioni non è stato ricostruito uno stato storico esatto. Sono NOT_EVALUABLE,
non errori corretti retroattivamente e non conferme di un book completo.

Il seed ha range finito: gli estremi e le finestre ACTIVE sono nell'evidenza JSON.
Fuori dal range iniziale, prezzi mai aggiornati restano sconosciuti. Un delta
stabilisce il suo prezzo, non l'assenza di ogni altra liquidità. Anche dentro il
range, la prova è la catena aggregata osservata, non una ricostruzione L3 o
intramessaggio. La fine della cattura censura il futuro: EOF non è watermark di
completezza dei trade. Nessuna regola Risk di freshness è modificata; un ticker
coincidente non aggiorna automaticamente `depth_received_ms` in questa fase.

### Risorse e determinismo

Il reader tiene una sola riga/frame, 1.024 hash recenti e un lookahead. Metadata
limitati a 8 MiB, frame a 1 MiB, REST/NDJSON generale a 16 MiB. Bootstrap 256
frame/simbolo; book 10.000 livelli/lato; esempi 20 e transizioni research 64.
Gli owner hanno le proprie deque già limitate. Il cap L2 è controllato dopo un
singolo batch limitato dal decoder; il transitorio può includere quel batch,
mai crescita illimitata. ID e top/versioni storiche sono su SQLite, cache 2 MiB
e temp storage su disco. Gli indici non vengono committati.

Due processi completi, con PYTHONHASHSEED 0 e 12345, producono evidenza canonica
byte-identica. Le durate host e il layout fisico SQLite non sono la traccia
canonica. Una misura intermedia di working set nei due processi precedenti ha
picchi osservati circa 165 MiB: descrizione di quella run, non hard cap globale.
La proprietà di memoria limitata deriva dai cap e dall'indice su disco, non dal
solo working set o dalla dimensione empirica di questa cattura.

## Qualificazione temporale e correzioni alla revisione

Il contratto completo e le prove sono in `TEMPORAL_CONTRACT.md`.

L'inviluppo P proposto nella revisione fallisce come scheduler: sotto offset
costante è un limite inferiore, e P+lambda può precedere la decisione. Con deriva
ignota può essere anche maggiore di venue-now. Una finestra mobile può perdere
un evento già conosciuto. I tre controesempi sono test deterministici a verità
indipendente; il PASS del test certifica la falsificazione della proposta.

Il modello sostitutivo conserva UNKNOWN e richiede ipotesi bilaterali di clock,
deriva/orizzonte e latenza a senso unico, dichiarate prima della decisione. Usa
un intervallo di arrivo e fornisce come timestamp scalare solamente l'estremo
superiore conservativo. Fill e feedback sono soggetti a gate successivi. Nessun
bound è derivato dai percentili D1 o dall'RTT REST. Nessuna griglia economica di
latenze viene scelta su questa sessione.

I campi originali provano ritardi di pubblicazione dei trade di 2–118 ms nella
cattura, non bound su future pubblicazioni. Gli inviluppi receive-minus-send
sono misure di clock più ritardo, non una separazione identificata. La deriva
15–16 ppm della revisione va quindi riclassificata come interpretazione possibile.
La visibilità causale dei frame non dimostra lo scheduling causale degli ordini.

Le API ammettono offset di entrambi i segni, deriva progressiva, ritardi variabili,
ricezione fuori ordine, silenzi, uguale timestamp e pubblicazione successiva
all'esecuzione. Timestamp mancanti, censura e scenari non disponibili restituiscono
NOT_EVALUABLE; bound violati restituiscono FAIL. La proprietà di scheduling
universale vale sull'insieme **dichiarato** dei clock/latenze: non dimostra che
quell'insieme contenga la venue reale. I campi millisecondi non ricostruiscono
la subprecisione né l'ordine fisico fra eventi simultanei.

## Matrice di qualificazione

| Invariante/proprietà | Stato | Ambito/prova |
|---|---|---|
| Manifest, payload, fonte e schema pinned | PASS | Tutti i file E2A verificati; test tampering |
| 533.055 frame e 23.511 trade conservati | PASS | Lettura completa, senza dedup numerica |
| Identità e molteplicità native | PASS | 23.511 ID unici; duplicati/conflitti sintetici espliciti |
| Seed/delta, catena native e owner L2 | PASS | Quattro ACTIVE, zero gap/rifiuti |
| Top a versione comparabile | PASS | 288.071 uguali, zero mismatch |
| Top delle 172 versioni iniziali non ricostruite | NOT_EVALUABLE | Non inventato uno stato storico |
| Gap/overlap/backwards/trasporto invalido chiudono il book | PASS | Falsificazioni sintetiche attraverso BookSupervisor |
| Reconnect reale E2A | NOT_EVALUABLE | Non osservato; nessuna nuova acquisizione |
| Prefix independence, inclusi payload e seed futuri | PASS | Nessun cambiamento conoscibile prima del cutoff |
| Time translation coerente | PASS | Assi spostati separatamente e insieme |
| Ordini/fill/feedback causali sotto ipotesi dichiarate | PASS | Scenari sintetici, arrotondamenti conservativi e binding |
| Modello P originale come garanzia di scheduling | FAIL | Controesempi indipendenti documentati |
| Disponibilità originale agente in E2A | NOT_EVALUABLE | Processing solo a scenario |
| Upper bound fisico venue-now/latenza Spot da E2A | NOT_EVALUABLE | Non identificabile dall'inviluppo o da REST RTT |
| Completezza trade, FIFO, depth execution e ordine intra-batch | NOT_EVALUABLE | L2/ID pubblici non sono prova sufficiente |
| Determinismo canonical cross-process | PASS | Intero archivio e test con hash seed differenti |
| Nuove regressioni nella suite generale | PASS | Zero; otto traceback storici identici |
| Suite generale completamente verde | FAIL | Restano 2 FAIL e 6 ERROR storici |
| Matching/routing economico nuovo, P&L, redditività | NOT_EVALUABLE | Non implementati o eseguiti in questa fase |

## Decisione e prossimo intervento minimo

E3B-1 è qualificato come sorgente e ricostruzione aggregata dei dati osservati,
con censura esplicita; non qualifica tutti i trade della venue o la coda FIFO.
E3B-2 è qualificato come contratto condizionale che impedisce fallback silenziosi,
con prove e test di causalità. **La collocazione fisica degli ordini sui soli E2A
rimane NOT_EVALUABLE**: manca un limite superiore identificato del clock venue
alla decisione, e mancano latenza e processing originali.

Non è ancora tecnicamente qualificata una run economica PaperExchange. Il passo
minimo è revisionare un protocollo esplicito di scenari clock/latenza e qualificare
l'adattatore con fixture causali, legando disponibilità, tempi OMS, arrivo/ACK/cancel,
feedback e ordine degli eventi al contratto. Un eventuale diagnostico successivo
su E2A resterà condizionale e censurato. Per una garanzia fisica servono evidenze
temporali bilaterali sufficienti e completezza verificabile, non nuove stime
arbitrarie applicate alla sessione già raccolta.

Nessun driver economico viene aggiunto ora. Quote Engine, ladder, Pair Selector,
freshness Risk, capitale e matching restano invariati. I soli gap dimostrati sono
gli errori della proiezione originaria, la mancanza dei tempi/bound fisici E2A e
l'impossibilità di inferire completezza/FIFO dall'archivio disponibile.
