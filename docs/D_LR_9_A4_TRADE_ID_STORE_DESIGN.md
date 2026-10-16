# D-LR-9 / A4 — Registro dei trade ID su disco per `MexcCausalDriver`: design e piano di qualificazione

**Stato (2026-10-16):** proposta. Nessun cambiamento di comportamento in questo branch: solo
documento e benchmark di fattibilità offline.

**Decisione di partenza.** Le deviazioni D0/D1/D2 della finestra temporale
(`D_LR_9_DRIVER_TRADE_ID_BOUNDED_DEDUP_PROPOSAL.md` § 4.4) **non sono approvate**. A4, il
registro su disco, diventa la soluzione principale. La finestra resta solo come analisi
archiviata.

**Perimetro.** Toccherebbe:
- `market_data/market_files/` (un nuovo modulo e il driver);
- il cablaggio opt-in in `research/run_mexc_supervised_paper.py`.

Non tocca Paper, D-LR-6, journal, adapter, verificatore, OMS, Risk, Quote Engine, profili
congelati ed E3B-4.

---

## 1. Obiettivo e criteri di accettazione

Il registro dei trade ID resta **lo stesso oggetto logico** di oggi: una mappa
`trade_id → identità`, consultata e aggiornata negli stessi punti di `decode_proto_msg`.
Cambia solo **dove vivono le voci**: in un file SQLite privato del driver, non in un `dict`
Python. Nessuna regola temporale e nessuna eccezione nuova nella deduplicazione.

| Proprietà | Definizione verificabile |
|---|---|
| **Deduplicazione esatta** | Per ogni sequenza di frame e a parità di limiti, il driver con registro su disco produce, frame per frame, gli stessi valori del driver attuale: `accepted_trade_indices`, `metrics["duplicate_trades"]`, `metrics["trade_identity_bytes"]` e `prefix_sha256`. Produce anche lo stesso motivo di fail-stop sullo stesso frame. |
| **Memoria limitata** | La memoria del processo non dipende dal numero di ID visti. La cache di pagine SQLite è fissata da configurazione, e nessun contenitore Python del driver cresce con gli ID. |
| **Fail-closed** | Qualunque condizione in cui il registro non può garantire la risposta esatta diventa un fail-stop terminale del driver, con un motivo esplicito. Nessun frame viene pubblicato dopo il guasto, e nessun trade viene accettato su un errore. |
| **Prestazioni sostenibili** | Il costo aggiunto per frame sul feed thread resta trascurabile rispetto alla cadenza e al budget di lateness del runner temporizzato, anche con un registro di milioni di righe. |

**Conseguenza diretta.** Poiché l'accettazione è identica per costruzione, l'evidenza non
cambia contratto: `frames.ndjson`, la catena `prefix_sha256` e il verificatore offline
`execution_evidence.py` restano invariati. Il verificatore continua a ricalcolare
l'accettazione con la propria mappa in RAM, e quindi controlla in modo indipendente il
registro su disco.

## 2. Design

### 2.1 Nuovo componente: `market_data/market_files/trade_id_store.py`

È una sola classe concreta, `TradeIdStore`, con una superficie minima. Non introduce
interfacce generiche né backend intercambiabili.

```
TradeIdStore.create(path, *, binding, max_rows, max_bytes, cache_kib)   # file nuovo, esclusivo
store.lookup(ids)  -> {trade_id: identity_text}                           # una SELECT per frame
store.insert(rows)                                                        # una transazione per frame
store.rows, store.closed
store.close() -> {"rows": n, "file_bytes": b}
identity_text(trade, opaque) -> str                                       # codifica canonica
```

**Schema** (`user_version = 1`):

```
CREATE TABLE store_binding (singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    source_id TEXT NOT NULL, provenance TEXT NOT NULL, transport_generation INTEGER NOT NULL);
CREATE TABLE trade_ids (trade_id TEXT PRIMARY KEY CHECK (length(trade_id) > 0),
    identity TEXT NOT NULL, sequence INTEGER NOT NULL) WITHOUT ROWID;
```

`sequence` è la sequenza locale della receipt che ha accettato l'ID. Serve solo per audit e
diagnosi, mai per le decisioni.

### 2.2 Identità canonica (il punto critico per l'esattezza)

Oggi l'identità è una tupla Python
`(price.value, quantity.value, trade_type, exchange_timestamp_ms, opaque)` e il confronto è
`==`. I prezzi e le quantità sono `Decimal`, quindi `Decimal("2.50") == Decimal("2.5")`: una
forma decimale diversa ma numericamente equivalente **non** è un conflitto (D1.2). Una
codifica testuale ingenua, per esempio il testo del wire, cambierebbe questa semantica.

`identity_text` deve quindi soddisfare: **testo uguale ⇔ tupla uguale**. Regole:

- **Decimal:** forma esatta da `as_tuple()`, senza nessun arrotondamento di contesto (i
  numeri del wire arrivano fino a 128 caratteri, oltre la precisione 28 del contesto). Le
  cifre zero finali vengono rimosse spostandole nell'esponente. Lo zero ha un'unica forma,
  `"0"`, perché `-0 == 0`.
- **Interi** (`trade_type`, timestamp, numero di campo, wire type, payload varint): testo
  decimale in forma canonica.
- **Campi opachi:** la lista ordinata come nell'envelope. Ogni campo porta il tag di tipo
  `"i"` (int) o `"b"` (bytes, codificati in esadecimale): `1` e `b"\x01"` restano diversi,
  come nella tupla.
- **Serializzazione:** JSON compatto con separatori fissi.

La proprietà è dimostrata dai test Q1-a (§ 4).

### 2.3 Integrazione nel driver (opt-in)

- Nuovo argomento del costruttore: `trade_id_store=None`.
  - Con `None` il driver è **byte per byte quello attuale** (`_trade_ids` in RAM). Tutti i
    test esistenti, i runner e i profili congelati restano invariati.
  - Con uno store, `_trade_ids` resta `{}` e non viene mai usato.
- **Binding.** Lo store deve essere vuoto, creato dallo stesso thread del driver
  (`_health_thread`) e legato a `frame_buffer.source_id`, alla provenance e alla generazione
  di trasporto corrente. Altrimenti il costruttore fallisce.
- **`decode_proto_msg` con lo store**, nello stesso ordine di oggi:
  1. decoder e `exact_float` (invariati);
  2. deduplicazione dentro il frame, nel `dict` `new` (invariata: ha la dimensione del frame,
     al massimo 4096 deal per limite del decoder);
  3. **una** `store.lookup(ids distinti del frame)`, al posto di `self._trade_ids.get`;
  4. confronto delle identità: uguale significa duplicato non accettato; diversa significa
     `TRADE_ID_CONFLICT` (invariato);
  5. controlli di capacità con gli stessi contatori (`store.rows`, `_trade_id_bytes`) e la
     **stessa formula contabile**, quindi `TRADE_ID_CAPACITY_EXCEEDED` e
     `TRADE_ID_BYTE_CAPACITY_EXCEEDED` scattano agli stessi frame a parità di limiti;
  6. `super().decode_proto_msg(raw)`, cioè la prima mutazione CCXT: avviene come oggi
     **dopo** tutti i controlli. Un errore di lookup lascia quindi intatta la cache CCXT,
     esattamente come un conflitto;
  7. verifica depth (invariata);
  8. `store.insert(new)` in una transazione, **al posto di** `self._trade_ids.update(new)` e
     prima di `self._pending.append(entry)`. Un errore qui è terminale e il frame non viene
     mai pubblicato, come oggi per i guasti successivi a `super()`.
- **`close()`.** Dopo `super().close()`, lo store si chiude con un controllo di conteggio:
  le righe devono essere uguali alla somma degli ID accettati
  (`metrics["trade_ids_stored"]`). Una differenza registra `TRADE_ID_STORE_COUNT_MISMATCH`
  come fallimento del driver, e il runner la riporta nel summary.

### 2.4 Configurazione SQLite (dai benchmark del § 3)

- **Niente WAL.** SQLite in uso è la 3.50.4, e la regola del progetto `wal_runtime_supported()`
  richiede 3.50.7 o successive. Si usa `journal_mode = PERSIST`, cioè un rollback journal
  senza la creazione e cancellazione di file a ogni commit, che su Windows sono costose.
- `locking_mode = EXCLUSIVE` (nessun altro processo può aprire il file), `mmap_size = 0`, e
  `cache_size` fissata (proposta: 4 MiB). Ogni pragma viene riletto dopo l'impostazione, come
  in `durable_journal.py`; un valore diverso fa fallire `create`.
- `PRAGMA max_page_count`, ricavato dal budget su disco (`max_bytes`), fa da limite rigido
  allo spazio su disco: superarlo produce `SQLITE_FULL`, che diventa un fail-stop.
- **`synchronous = OFF`, commit a ogni frame con trade.**

  **"Durevole" qui significa fuori dall'heap e su disco, non resistente a un power loss.**
  Lo store serve solo alla sessione viva:
  - dopo un crash la sessione è terminale e la successione è negata;
  - ogni driver crea un registro nuovo;
  - l'evidenza autorevole resta `frames.ndjson`.

  Un crash del solo processo lascia comunque il file consistente, perché la cache dei file
  del sistema operativo conserva le scritture e il rollback journal annulla una transazione
  a metà. `synchronous = FULL` costerebbe circa 3,7 ms per frame sul feed thread (misurati,
  § 3) senza alcun beneficio per la correttezza. Resta disponibile come opzione per un uso
  futuro tra sessioni, che però non è proposto.

### 2.5 Ciclo di vita e collocazione

- **Supervised Paper runner.** Il nuovo parametro opzionale del piano
  `trade_id_store = {"max_rows", "max_bytes", "cache_kib"}`, con intervalli validati,
  crea `directory / "trade_ids.sqlite"` prima del driver. Il file viene creato esclusivo e
  fallisce se esiste già, come `frames.ndjson` (aperto in modalità `"xb"`).
- **Limiti.** Con lo store, `max_trade_ids` e `max_trade_id_bytes` diventano limiti di
  dimensione del registro su disco, non della RAM.
  - Proposta: `max_rows ≤ 50 000 000`, cioè circa 7 mesi al tasso misurato di 9 541 ID/h, e
    `max_bytes ≤ 8 GiB`.
  - Il limite di 10 000 su `trade_retention_limit` resta per la modalità in RAM.
  - Senza la chiave nel piano, il comportamento è quello di oggi: frozen = invariato.
- **A fine sessione** il file resta nella directory della sessione come artefatto di
  diagnosi, non come evidenza, con le statistiche in `summary.json`. La rimozione è una
  scelta operativa; vedi § 6.
- **Riuso.** La stessa classe serve senza modifiche a recovery-shadow, al probe e,
  facoltativamente, al verificatore offline di sessioni lunghe (store temporaneo). Ognuno la
  adotta con un task separato.

### 2.6 Tabella fail-closed

| Condizione | Quando | Esito |
|---|---|---|
| File già esistente, non vuoto, `user_version` o schema estranei | `create` | eccezione e nessun driver (`TRADE_ID_STORE_NOT_FRESH`) |
| Pragma non applicato (journal, locking, cache, `max_page_count`) | `create` | `TRADE_ID_STORE_CONFIG_REFUSED` |
| Binding diverso (source, provenance, generazione) o thread diverso | costruttore o uso | `TRADE_ID_STORE_BINDING_DIFFERS` |
| `sqlite3.Error` in `lookup` | prima di `super()` | `TRADE_ID_STORE_FAILED`: atomico, nessuna mutazione CCXT, nessun output |
| `sqlite3.Error` in `insert` o commit, incluso `SQLITE_FULL` | dopo `super()` | `TRADE_ID_STORE_FAILED`: terminale, il frame non viene pubblicato |
| Store già chiuso o in errore, poi riusato | qualunque | `TRADE_ID_STORE_FAILED` (latch) |
| Conteggio alla chiusura diverso dagli ID accettati | `close` | `TRADE_ID_STORE_COUNT_MISMATCH`, registrato nel summary |
| Capacità per numero o byte | come oggi | motivi invariati |

Ogni guasto passa dal `_fail` esistente: il latch `failure`, l'invalidazione del book
supervisor, `transport_healthy = False`. Il prefisso già finalizzato resta drenabile, come per
qualunque guasto del driver.

## 3. Fattibilità misurata (offline, questa macchina)

Script: `research/ER05_LONG_RUN_BOUNDED_MEMORY/lr_trade_store_bench.py`. È un prototipo dello
store **fuori dal driver**: replay dei batch reali, un batch per frame, della cattura live di 2
ore `er05_e2a/run_20261014_102759` (5 963 frame con trade, 18 314 ID) sopra un registro
precaricato. Le misure sono il costo per frame di lookup, inserimento e commit. Risultati in
`results/TRADE_STORE_BENCH.json`; SQLite 3.50.4, Python 3.14.7, Windows 11.

| Righe precaricate | Journal / synchronous | Nuovi ID: p50 / p99 / max per frame | Solo duplicati: p50 / p99 / max | Byte su disco per ID | Memoria privata durante il replay |
|---|---|---|---|---|---|
| 0 | PERSIST / **OFF** | 0,029 / 0,103 / 0,291 ms | 0,007 / 0,019 / 0,111 ms | 101 | +1,1 MiB (riempimento della cache) |
| 0 | MEMORY / OFF | 0,010 / 0,036 / 0,125 ms | 0,005 / 0,010 / 0,060 ms | 101 | +2,7 MiB (riempimento della cache) |
| 0 | PERSIST / FULL | 3,74 / 5,38 / 22,99 ms | 0,007 / 0,021 / 0,107 ms | 101 | +1,9 MiB |
| 0 | DELETE / FULL | 3,73 / 5,38 / 20,70 ms | 0,005 / 0,012 / 0,075 ms | 101 | +2,6 MiB |
| 1 000 000 | PERSIST / **OFF** | 0,017 / 0,071 / 0,158 ms | 0,006 / 0,011 / 0,061 ms | 100 | **−0,6 MiB** |
| 1 000 000 | PERSIST / FULL | 3,72 / 5,36 / 30,33 ms | 0,006 / 0,011 / 0,068 ms | 100 | −0,8 MiB |
| 5 000 000 | PERSIST / **OFF** | 0,018 / 0,071 / 0,152 ms | 0,006 / 0,011 / 0,071 ms | 100 | **0,0 MiB** |
| 5 000 000 | PERSIST / FULL | 3,72 / 5,35 / 32,01 ms | 0,006 / 0,012 / 0,071 ms | 100 | −0,8 MiB |

Memoria privata: tra la fine del prefill e la fine del replay (nuovi ID + duplicati), con
`cache_size` = 4 MiB. Sulle tabelle piccole la crescita è la cache che si riempie fino al
limite configurato. Sulle tabelle da 1–5 M righe la cache è già piena e la memoria non
cresce. Con 5 M righe la memoria privata totale del processo resta circa 31 MiB.

Lettura:

- **`synchronous = OFF`:** circa 0,02 ms mediani per frame. Anche a 10 frame di trade al
  secondo, il massimo del canale aggregato a 100 ms, il costo è al di sotto di 1 ms al
  secondo di feed thread.
- **`synchronous = FULL`:** circa 3,7 ms per frame, più punte fino a 32 ms. È il costo
  dell'fsync a ogni commit, ed è il motivo della scelta del § 2.4.
- **Duplicati (tutti trovati):** lookup puri da microsecondi.
- **Disco:** circa 100 byte per ID (ID e identità canonica), cioè circa 1 MB/h e 23 MB al
  giorno al tasso misurato.
- **RAM:** limitata dalla cache configurata. Non dipende dal numero di righe: lo stesso
  replay sopra 5 M righe non aumenta la memoria privata.
- **Codifica canonica (verifica preliminare):** su 200 000 coppie casuali di Decimal
  (116 827 numericamente uguali), `canonical_decimal(a) == canonical_decimal(b)` coincide con
  `a == b` in tutti i casi. Q1-a lo rende un test permanente.

Il benchmark non misura il driver vero né il runner temporizzato: quello è compito della
qualifica (Q4).

## 4. Piano di qualificazione

Tutti i test sono deterministici e offline, e usano il wire sintetico esistente (`wrapper`,
`deal`, `field` in `test_mexc_causal_driver.py`) e la fixture temporizzata nativa G3
(`ER05_FWD01_ENGINEERING_CONSOLIDATION/timed_fixture.py`, `lr_timed.py`). **Nessun test
esistente viene modificato.** `python -B run_tests.py` resta verde a ogni passo.

### Q1 — Deduplicazione esatta

- **Q1-a Codifica canonica.** Unità e proprietà con seed fissi, su ≥ 100 000 coppie
  generate:
  - `identity_text(a) == identity_text(b)` ⇔ `tuple(a) == tuple(b)`;
  - copertura: zeri finali, esponenti positivi e negativi, `0`/`-0`/`0E-8`, testo di 128
    caratteri, int e bytes nei campi opachi, ordine dei campi opachi, campi assenti o
    presenti.

  Controllo negativo: la codifica "testo del wire" fallisce il test (`2.50` contro `2.5`).
- **Q1-b Suite esistente in modalità store.** Una nuova classe di test riesegue tutti i test
  del driver che riguardano i trade, con uno store temporaneo; la classe originale resta
  intatta. In modalità store, le asserzioni su `_trade_ids` diventano le equivalenti su
  `store.lookup`.
- **Q1-c Differenziale driver contro driver.** Su ≥ 20 seed × 10 000 frame, flussi casuali
  con:
  - ID nuovi;
  - duplicati identici nello stesso frame, nel frame successivo e migliaia di frame dopo;
  - forme decimali equivalenti, che non devono confliggere;
  - conflitti di prezzo, quantità, lato, timestamp e tag opaco 6;
  - limiti di capacità in numero e in byte.

  Frame per frame, i due driver (RAM e store) devono avere identici
  `accepted_trade_indices`, metriche di dedup, `prefix_sha256`, motivo di fallimento e
  indice del frame in cui fallisce.
- **Q1-d Corpus reale.** Si confronta l'accettazione su tutte le 25 catture live archiviate
  (33 739 ID), tra la regola di oggi e lo store: deve essere identica. Si confronta anche
  `prefix_sha256` sulle catture CausalFrame.
- **Q1-e Potere dei test.** Controlli negativi:
  - uno store che perde una riga su 10 000 (iniezione) viene rilevato da Q1-c;
  - uno store che normalizza male i Decimal viene rilevato da Q1-a e Q1-c.
- **Q1-f Verificatore invariato.** L'evidenza di una sessione in modalità store passa
  `execution_evidence` e `verify_trial_evidence` senza modifiche al codice.

### Q2 — Memoria limitata

- **Q2-a Strutturale.** Dopo 100 000 ID unici in modalità store, `_trade_ids == {}` e ogni
  contenitore del driver (`_pending`, `_output`, `_depth_entries`, `metrics`) ha la stessa
  dimensione che ha dopo 1 000 ID.
- **Q2-b Soak da 100 000 cicli.** È il caso che oggi fallisce: un trade per ciclo, v4 + V3,
  stesso harness del soak `mec_20261016`. Criteri:
  - la sessione arriva a 100 000 cicli, nessun `TRADE_ID_CAPACITY_EXCEEDED`;
  - tracemalloc attribuisce al driver e allo store < 64 KiB di crescita tra i cicli 10 000
    e 100 000;
  - la RSS finale non supera di oltre 2 MiB il riferimento v4 senza trade (+4,8 MiB su
    100 000 cicli, `TIMED_REQUALIFICATION.md`).
- **Q2-c Registro grande.** Store precaricato a 5 000 000 di righe, più un replay di
  24 ore simulato a tasso doppio rispetto a quello misurato. La memoria privata deve restare
  piatta entro la `cache_size` configurata più 1 MiB.

### Q3 — Fail-closed (iniezione di guasti)

Un test per ogni riga della tabella del § 2.6. Per ciascuno si verifica:

- il motivo esatto;
- `failure` in latch;
- book supervisor invalidato;
- nessuna mutazione della cache trade CCXT, quando il guasto precede `super()`;
- nessun frame pubblicato dopo il guasto, e prefisso finalizzato invariato e drenabile;
- `close()` successivo senza eccezioni nascoste e con conteggi coerenti.

Metodi di iniezione: un file esistente o estraneo; una directory in sola lettura;
`max_page_count` minimo per provocare `SQLITE_FULL` a metà sessione; una connessione chiusa
sotto il driver; un wrapper che alza `sqlite3.OperationalError` in lookup, insert o commit; un
thread diverso; un binding con un altro `source_id`. Controllo negativo: con il wrapper che
**ingoia** l'errore del lookup, Q1-c rileva il trade accettato due volte.

### Q4 — Prestazioni sostenibili

- **Q4-a Microbenchmark** (il § 3, ripetuto sul codice reale dello store) con 0, 1 M e 5 M
  righe. Criteri, con `synchronous = OFF`:
  - p99 ≤ 1 ms per frame;
  - massimo ≤ 10 ms;
  - throughput ≥ 100 × il picco misurato (616 ID nuovi in 60 s).
- **Q4-b Requalifica temporizzata nativa G3** (fixture di `TIMED_REQUALIFICATION.md`) in
  modalità store. Loop p99, lateness, `receipt_to_consumer_ms` e cicli oltre la soglia devono
  restare entro i limiti già qualificati per v4 + V3. Nessun `LATE`, `FEED_FAULT` o
  `CAUSAL_BACKLOG_CAPACITY_EXCEEDED` nuovo.
- **Q4-c Disco.** Byte per ID misurati, e un budget `max_bytes` che copre la durata
  pianificata con un margine di 2×.

### Q5 — Integrazione e invarianza

- **Q5-a** Il runner supervisionato con la fixture temporizzata, su sessioni sotto i 10 000
  ID: `frames.ndjson` (indici accettati e prefisso), journal, evidenza e summary sono
  identici tra modalità RAM e modalità store. Fanno eccezione i soli campi nuovi di stato
  dello store.
- **Q5-b** La stessa fixture con 30 000 ID: completa in modalità store; in modalità RAM
  fallisce con `TRADE_ID_CAPACITY_EXCEEDED`, che è il controllo negativo.
- **Q5-c Piano.** La chiave `trade_id_store` è opzionale e validata. I piani congelati e
  quelli correnti, senza la chiave, costruiscono il driver con argomenti identici a oggi.
- **Q5-d** `python -B run_tests.py`: tutti i test esistenti invariati e verdi, più i nuovi.

### Esito

La qualifica produce `D_LR_9_A4_QUALIFICATION.md` con l'evidenza di ogni gate. Senza tutti i
gate verdi, la modalità store resta disattivata nei piani.

## 5. Sequenza di implementazione (dopo l'approvazione)

1. `trade_id_store.py`, con l'identità canonica e i test Q1-a e Q3 a livello di store.
2. L'integrazione opt-in nel driver, con i test Q1-b, Q1-c, Q1-e, Q2-a e Q3 a livello di
   driver.
3. La chiave di piano e il cablaggio nel runner, con Q5-c.
4. La qualifica offline: Q1-d, Q1-f, Q2-b, Q2-c, Q4 e Q5-a/b, con le evidenze in
   `stark_evidence/` e il report di qualifica.

Ogni passo è un commit separato con la suite verde.

## 6. Rischi e decisioni richieste

**Rischi**

- **I/O sul feed thread.** Le misure dicono microsecondi, ma lo scanner antivirus o un disco
  lento possono produrre punte. Q4-b le osserva nel runner reale, e la directory della
  sessione su disco locale è un prerequisito operativo.
- **Codifica canonica.** È l'unico punto in cui un errore renderebbe la dedup inesatta. Per
  questo ha test di proprietà dedicati e un controllo negativo (Q1-a, Q1-e), e il
  verificatore offline indipendente resta in RAM.
- **Crescita del disco.** È lineare ma piccola, circa 23 MB al giorno, e limitata da
  `max_page_count`.

**Decisioni richieste**

1. Approvare il design: modulo `TradeIdStore`, opt-in nel solo supervised Paper runner,
   `synchronous = OFF` con commit per frame, `journal_mode = PERSIST`.
2. Approvare i limiti proposti (`max_rows ≤ 50 M`, `max_bytes ≤ 8 GiB`, `cache_kib = 4096`).
3. Decidere se il file dello store resta nella directory della sessione a fine run (proposta:
   sì, per la diagnosi) oppure viene rimosso.
4. Approvare il piano di qualificazione Q1–Q5 e i suoi criteri numerici.
