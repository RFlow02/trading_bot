# BOUNDED_STATE_DESIGN — progetto integrato B1–B6

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`, checkpoint v3. Tutto ciò che segue è **design**: niente è implementato. Le misure che motivano priorità e benefici sono in `ARCHITECTURE_AUDIT.md`, la mappa delle strutture in `MEMORY_OWNERSHIP_MAP.md`, le decisioni da approvare in `CONTRACT_CHANGE_PROPOSAL.md`.

## Principio

Si separano tre memorie.

| Memoria | Contenuto | Dimensione obiettivo |
|---|---|---|
| **RAM operativa** | Working set (ordini non ritirati, con le loro risposte e i loro fill), indici per simbolo, coda eventi, Accounting/Risk/latch, finestra dei reject, catene correnti | O(working set + carico recente) |
| **Archivio autorevole** | Journal SQLite WAL/FULL (record + indice derivato, nella stessa transazione) e file di evidenza del trial | lineare su disco, per natura |
| **Memoria temporanea** | Serializzazione del ciclo, diagnostica, halt e restart | O(working set + un record), mai O(storia) |

Il percorso ordinario non deve mai toccare la storia. La storia si legge soltanto in tre casi:

- (a) lookup "a freddo" di un ID non presente in RAM (raro);
- (b) replay streaming a halt e restart;
- (c) verifica offline.

## Nuova modalità proposta: `checkpoint_version=4` ("bounded memory")

- È opt-in, versionata e dichiarata nel GENESIS, come v3.
- v1/v2/v3 restano invariati in lettura e in scrittura.
- **Perché serve una nuova versione e non v3 modificata:** v3 promette che "gli owner conservano ogni ordine" (`checkpoint_v3.py`, docstring), e il suo witness e il replay `_restore_state_v3` presuppongono owner completi. La rimozione fisica cambia ciò che un restart ricostruisce in RAM e richiede un indice persistente, quindi è un contratto diverso.
- **Cosa v4 riusa invariato:**
  - le catene domain-separated di v3: AUDIT, CLOSED con RETIRE/REOPEN, FILLS;
  - il witness `STARK_RECOVERY_OWNERS_V3` sul working set;
  - la regola di retirement (terminale OMS, nessun cancel pendente, settled dalla riconciliazione, non toccato nel ciclo);
  - la riconciliazione incrementale.
- **Cosa v4 aggiunge:**
  - eviction fisica coerente fra live, proiezione, Paper e riconciliazione;
  - l'indice persistente;
  - il replay streaming.

## B1 — Retirement fisico + indice persistente nel journal

### Indice (schema journal 2, solo per sessioni v4)

Si aggiungono due tabelle derivate, scritte **nella stessa transazione** `BEGIN IMMEDIATE … COMMIT` del record che le giustifica. Lo schema 1 (`journal_records` unica) resta l'unico accettato per v1–v3.

```text
order_index(client_order_id TEXT PRIMARY KEY, exchange_order_id TEXT UNIQUE NULL,
            introduced_sequence INTEGER NOT NULL, retired_sequence INTEGER NULL,
            retired_payload_sha256 TEXT NULL)
fill_index(fill_id TEXT PRIMARY KEY, client_order_id TEXT NOT NULL,
           sequence INTEGER NOT NULL, identity_sha256 TEXT NOT NULL)
```

| Record | Righe dell'indice |
|---|---|
| `OMS_PREPARED_BATCH` | introduce i client ID dei PLACE |
| `PAPER_FEEDBACK_OBSERVED` | `exchange_order_id` degli ACK; una riga di `fill_index` per ogni fill ID nuovo, con l'identità globale già usata da `_fill_registry` (risposta canonica senza `processed_at_ms` e con `session_id`) |
| `RECOVERY_STATE_CHECKPOINT` v4 | imposta o azzera `retired_sequence` per ogni RETIRE/REOPEN della delta CLOSED, con l'hash del payload canonico |

### Invarianti

1. L'indice è una **funzione pura dei record**: il replay indipendente lo ricalcola in streaming e lo confronta riga per riga, in ordine di chiave. Ogni differenza (riga mancante, extra, sequence o hash diverso) è `JournalIntegrityError`: fail-closed, nessuna riparazione.
2. Il prefix digest e le catene non includono l'indice. L'indice è un acceleratore verificabile, non un'autorità.
3. Un unico COMMIT per record e indice, quindi non esiste uno stato durevole "record senza indice". Il crash test lo verifica uccidendo il processo dopo ogni COMMIT.

### Eviction (a fine `checkpoint_state`, dopo il COMMIT del checkpoint)

- **Un ordine passato da working a retired viene rimosso fisicamente da:**
  - `OrderStore` live e di proiezione (ordini, indice exchange ID);
  - `PaperExchange` (ordini, rank, `_empty_from_top_ms`);
  - stato di riconciliazione (`responses_by_id`, `paper_by_id`, `fills_by_id`, `generated_by_id`);
  - registry dei fill e dict `retired` (che oggi contiene il payload canonico di ogni ritirato).

  Le sue voci d'audit sono già coperte dalla catena AUDIT e restano nel journal.
- **AuditTrail diventa una coda con offset assoluto:**
  - `entry_count()` resta assoluto;
  - `entries_from(n)` vale per n ≥ base;
  - gli indici `_latest_prepared` / `_latest_cancel` perdono le chiavi degli ordini ritirati;
  - `entries()` completo è rifiutato in v4, come `verified_records()` nel prefisso bounded.
- **Verifica che la memoria sia davvero rilasciata.** Nei test di qualificazione, `gc.get_referrers` su un campione ritirato deve restituire zero contenitori del processo. La Fase A ha già mostrato che oggi ogni ordine OMS è trattenuto anche da un'`AuditEntry` (`MEMORY_OWNERSHIP_MAP.md`): togliere l'ordine dallo store senza troncare l'audit non libererebbe nulla.

### Evento che riferisce un ID non in RAM (percorso raro, venue-agnostico)

Avviene in `before_apply_feedback`, cioè dopo il COMMIT del feedback e prima dell'applicazione OMS. Per ogni risposta del batch:

1. `client_order_id` presente nel working set: percorso ordinario.
2. Assente: lookup in `order_index`.
   - **Ritirato noto:** reidratazione. Si legge il payload canonico dal record checkpoint `retired_sequence` (verificandone l'hash), più l'ultimo PREPARED per `resolve_response_decision_id`, e si reinserisce l'ordine in live e in proiezione. Il resto è il percorso v3 esistente: l'OMS applica la risposta come oggi (no-op, errore o fill tardivo `CANCELLED → FILLED`). Se il payload cambia, il checkpoint emette REOPEN; se non cambia, l'ordine viene nuovamente evitto.
   - **Sconosciuto anche nel journal:** errore di integrità fail-closed. È lo stesso esito di oggi: `apply_execution_response` rifiuta un `client_order_id` sconosciuto (caratterizzato).
3. Le risposte con `exchange_order_id` ma un client ID non mappato sono risolte via `order_index.exchange_order_id`, con le stesse regole.

**Costo.** Uno o due lookup B-tree (O(log n)) e la lettura di un solo record, **solo** per eventi tardivi su ordini ritirati. Con PaperExchange questo non accade: un ordine viene ritirato solo quando Paper è terminale senza eventi pendenti, e un ordine Paper terminale non cambia più (caratterizzato). Il percorso resta comunque obbligatorio per un adapter di venue reale e viene esercitato dai test di mutazione.

**Nessuna dipendenza dalla sequenzialità.** Gli ID sono chiavi opache. Un watermark sugli ID generati da STARK (`ClientOrderIdGenerator`, `PaperExchange._next_fill_id_value`) resta un'ottimizzazione facoltativa con contratto formale separato; non è proposto per la prima implementazione, perché il lookup indicizzato costa già pochi microsecondi.

## B2 — Evidenza incrementale (diagnostica `STARK_EXECUTION_DIAGNOSTICS_V3`)

**Oggi** `_collect_diagnostics` copia e ordina tutti gli ordini Paper (`orders_snapshot`), costruisce una mappa completa, calcola `orders_digest` su `asdict` di tutti gli ordini e ricostruisce `order_status` completo. Il verificatore offline ripete `orders_digest(exchange.orders_snapshot())` a ogni ciclo: O(n) online e O(n²) offline.

**Proposta**, con campo e versione distinti:

```text
paper_orders_delta = sorted canonical asdict(order) per ogni ordine Paper il cui valore
                     differisce da fine ciclo precedente (o nuovo)
C_0 = SHA256("STARK/EVIDENCE/PAPER_ORDERS/V3" || 0x00 || session_id)
C_k = SHA256("STARK/EVIDENCE/PAPER_ORDERS/V3" || 0x00 || C_(k-1) || u64_be(k) || u64_be(len) || canonical(delta_k))
riga CYCLE: paper_orders_chain_sha256 = C_k, paper_orders_delta_count = |delta_k|
```

- **Calcolo online.** I candidati sono gli attivi a inizio ciclo ∪ gli attivi a fine ciclo ∪ gli ID toccati dal ciclo: comandi, risposte, eventi processati, assessment maker. La delta esatta si ottiene confrontando ogni candidato con l'ultimo valore canonico del working set di evidenza. Un ordine fuori dai candidati è invariato per contratto Paper (terminale e immutabile), e la verifica offline lo controlla comunque. Costo: O(candidati).
- **Verifica offline.** Il replay nativo ricostruisce Paper, calcola la delta esatta per valore e la catena, e confronta con la riga. Poiché ogni delta contiene i record completi degli ordini cambiati, il fold delle delta ricostruisce la mappa completa a ogni ciclo, e da essa lo SHA256 completo originale: l'equivalenza E3 è verificabile senza il campo V2.
- **Qualificazione.** Una modalità `DIAGNOSTICS_V2_AND_V3` registra entrambi i campi nella stessa sessione, per il confronto diretto. Non è il default.
- **Altri cambiamenti:**
  - `unmodeled` usa un accessor `unmodeled_from(start)` invece della copia completa;
  - le view degli ordini usano lo stesso insieme candidati della baseline (attivi o stato cambiato) senza la mappa completa;
  - `inputs_sha256` resta invariato.

## B3 — Replay streaming per halt e restart

**Oggi.** `read_records()` esegue `fetchall()` di tutte le righe e crea la tupla di `JournalRecord`. Poi `_history` produce le liste `completed` e `scan["segments"]` con tutti i payload, `_restore_state_v3` crea owner completi e un `_state()` completo. In più l'halt chiama `snapshot()` (lo stato canonico completo del live) e `reconcile_paper_state` completo, e le cache `VerifiedMemo` di modulo (fino a 64+64+64+32+32 MiB) restano popolate dopo il replay.

**Proposta (v4):**

- **Lettura.**
  - Un cursore SQLite ordinato per `sequence`, letto in blocchi `fetchmany(256)`.
  - Ogni riga è validata con lo stesso `_validate_row`, entra nel prefix digest in streaming e passa a un `HistoryScanner` incrementale: la stessa macchina a stati di `_history`, un record alla volta.
  - Al checkpoint di ogni ciclo si applica il segmento alla proiezione di replay (`_project_audit` + `apply_closed_records`, come oggi), con eviction fisica degli ordini RETIRE. Poi payload e segmento vengono scartati.
  - Indice ricalcolato in streaming e confrontato con le tabelle (B1).
  - Nessuna memo di modulo nel replay streaming: ogni record è visto una volta.
- **Stato minimo ricostruito:**
  - working set;
  - catene AUDIT / CLOSED / FILLS con i conteggi;
  - Accounting, latch, generatore di ID, guard del clock locale;
  - finestra dei reject;
  - stato della riconciliazione del working set.
- **Verifiche incrementali:**
  - sequence contigue;
  - binding di sessione e configurazione;
  - versione GENESIS;
  - progressione del latch e del clock locale;
  - coerenza PREPARED/FEEDBACK/CHECKPOINT;
  - witness v3 per ogni checkpoint;
  - catene;
  - indice.
- **Tail, WAL e corruzione:**

  | Situazione | Esito |
  |---|---|
  | Tail START/PREPARED/FEEDBACK senza checkpoint | `RecoveryIncompleteError` come oggi |
  | WAL non checkpointato | letto dalla connessione SQLite (consistenza snapshot di lettura) |
  | `PRAGMA integrity_check` | resta: costo O(dimensione DB) in I/O, non in RAM |
  | Record corrotto o mancante | errore fail-closed al punto esatto |
- **Halt v4:**
  - replay streaming;
  - confronto witness;
  - riconciliazione completa **del working set**, perché gli ordini ritirati sono già stati confrontati con MATCH esatto quando si sono stabilizzati e la catena CLOSED li vincola;
  - `snapshot()` del solo working set.

  Il marker di quarantena registra lo snapshot del working set più il riferimento al journal: è un cambio di schema diagnostico, da dichiarare.
- **Equivalenza.** In qualificazione si esegue anche il replay completo v3 e si confronta.

## B4 — Tempo di restart (solo design)

Il replay streaming è O(working set) in memoria ma resta O(storia) in tempo. Si propone un record `SEGMENT_SEAL` ogni K cicli, che vincola:

- il prefix digest;
- le catene;
- lo stato canonico completo del working set;
- l'indice (hash ordinato).

Il restart online partirebbe dall'ultimo seal: hash streaming di tutti i record (I/O e SHA256, senza transizioni OMS), confronto del seal, replay delle sole transizioni dopo il seal.

| Livello | Cosa copre |
|---|---|
| **Verificato online** | integrità byte del journal, coerenza del seal, transizioni post-seal |
| **Solo offline (obbligatorio)** | le transizioni OMS/Accounting dei cicli prima del seal, cioè il replay streaming completo da GENESIS |

Una sessione non è dichiarabile economicamente valida finché la verifica offline non è passata. Questo è un indebolimento esplicito della verifica online al restart: richiede una decisione separata e non è proposto per la prima implementazione.

> **Aggiornamento 2026-10-16: implementato come D-LR-8**, approvato dopo il secondo soak, con il seal all'halt pulito invece che ogni K cicli. Un journal appartiene a una sola sessione e la successione segue sempre un halt pulito, quindi non ci sono "transizioni dopo il seal" da rieseguire. Dettagli e confine di verifica in `CONTRACT_CHANGE_PROPOSAL.md` § D-LR-8.

## B5 — Garbage collector

La riduzione strutturale (B1–B3) abbassa gli oggetti vivi in gen2 a O(working set), quindi le pause gen2 diventano limitate per costruzione. Gli esperimenti preliminari, fatti solo nell'harness, sono in `ARCHITECTURE_AUDIT.md`. La proposta è decidere la mitigazione GC **dopo** B1 e B2, con le nuove misure, e solo come policy del runner, mai `gc.disable()` globale. Opzioni, in ordine di preferenza:

1. nessuna mitigazione, se le pause post-B1 restano sotto budget;
2. `gc.freeze()` dopo bootstrap;
3. `gc.collect(1); gc.freeze()` periodico nello slack, con le soglie automatiche come rete di sicurezza e un report della perdita massima all'`unfreeze` finale;
4. gen2 programmata nello slack, solo se la pausa sta nel margine cadenza − deadline del ciclo successivo.

## B6 — Reject e fill

- **Fill.** Il set globale `processed_fill_ids` (frozenset) è contratto OMS: `apply_execution_response` valida ogni ID per ogni risposta e l'unione copia il set, quindi O(F) per risposta.
  - **Proposta coerente con B1.** In v4 il frozenset passato all'OMS contiene i fill ID degli ordini nel working set, più gli ID reidratati per il batch corrente.
  - Prima dell'applicazione, ogni fill ID nuovo del batch che non è in RAM viene cercato in `fill_index`. Se esiste, l'ID viene aggiunto al set (e il suo ordine reidratato), così il verdetto OMS (applicato, duplicato, errore) è identico a oggi per ogni risposta, inclusa la deduplica cross-ordine caratterizzata.
  - L'identità globale (`_fill_registry`) è controllata con `identity_sha256`.
  - **Costo:** un lookup indicizzato per fill nuovo (O(log n), microsecondi), più O(working set) per la validazione del frozenset ridotto.
  - **Deviazione:** il perimetro di `processed_fill_ids` cambia (non è più globale in RAM). Accounting e `RiskDecision` restano E0.
- **Reject.** `rejected_since(symbol, 0)` materializza tutti gli ordini REJECTED a ogni ciclo, e i REJECTED terminali non potrebbero essere ritirati senza cambiare `RiskInputs`.
  - **Proposta:** una finestra per simbolo dei timestamp di reject con `updated_at_ms ≥ evaluated_at_ms − reject_window_ms`. Stesso ordine relativo per client ID e stessi duplicati. La potatura è monotona grazie al `LocalTimeGuard`.
  - **Esito:** `RiskDecision` identica (E2, caratterizzata in `test_long_run_characterization`); `recent_reject_timestamps_ms` contiene solo i timestamp nella finestra.
  - **Consumatori di `RiskInputs` verificati nel codice:** Risk Engine (regola 5, unica lettura); `RiskOmsCycleResult.risk_inputs` (solo memoria); `error.risk_inputs` (il benchmark legge solo `health`); il differenziale di ricerca G2. `RiskInputs` non è persistito nel journal né nell'evidenza del trial.
  - **Alternativa senza deviazione:** conservare tutti i timestamp. Resta O(R) in memoria e tempo, solo interi, con una crescita più lenta.
- **Trade ID Paper.** `_seen_trade_ids` cresce con ogni trade di mercato, e in un trial su dati live sono molti per ciclo.
  - Un duplicato con timestamp precedente al clock Paper è già rifiutato da `_check_causality`, che in `_advance_to` viene prima della deduplica.
  - Quindi il set può essere potato agli ID con timestamp ≥ clock corrente senza cambiare quali eventi vengono rifiutati. Cambierebbe però il **messaggio** di errore per un duplicato vecchio (causalità invece di duplicato), e il percorso diretto `process_aggressive_trade` va verificato.
  - Da approvare come deviazione separata; non misurato dai workload `audit_bench`, che hanno 2 trade per ciclo.

## Ordine di implementazione proposto

L'ordine si basa sulla ripartizione misurata a 9000 cicli (`ARCHITECTURE_AUDIT.md`).

1. Strumenti e test di baseline: fatti in Fase A.
2. **B2 evidenza incrementale.** Costo dominante a 9000 cicli, nessuna modifica agli owner, rischio basso.
3. **B1 retirement fisico + indice** (v4, journal schema 2), insieme a **B6 fill**, perché il perimetro del frozenset dipende dall'eviction.
4. **B3 replay streaming:** prerequisito perché halt e restart di una sessione v4 non materializzino la storia.
5. **B6 reject** (deviazione E2) e trade ID, se approvati.
6. **B5 GC:** rimisurato dopo 2–4.
7. **B4 segmenti:** solo design finché non viene richiesto.
