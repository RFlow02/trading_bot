# IMPLEMENTATION_REPORT — Fase C

**Decisioni approvate:** D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4; dopo il primo soak D-LR-5; dopo il secondo D-LR-6 (trade ID Paper) e D-LR-8 (restart dal seal). Non approvata e **non implementata:** D-LR-7 (policy GC), superflua secondo le misure.

**Baseline:** `595f120`, con il merge di `e612785` (fix G3 da master, solo file di ricerca: nessun conflitto, nessun codice di produzione coinvolto).

**Default invariati:** checkpoint v2, diagnostica V2, journal schema 1. Ogni novità è opt-in e versionata. Le firme pubbliche di Integration, OMS e Recovery sono invariate: i test che le congelano passano.

## D-LR-1a — digest V2 con cache (nessun cambio di contratto)

- `execution_evidence.OrdersDigestCache` e `SupervisedTrial._orders_digest`: lo SHA256 di `"[" + ",".join(testo canonico di ogni ordine) + "]"`, ricodificando solo gli ordini il cui oggetto è cambiato.
- `PaperOrder` è frozen con campi immutabili: lo stesso oggetto produce sempre lo stesso testo.
- Il campo `paper_orders_sha256` è byte-identico: lo verifica un test su traiettorie Paper casuali, incluso `-0.0`.
- Resta lineare (join + SHA256), come dichiarato.

## D-LR-1 — diagnostica `STARK_EXECUTION_DIAGNOSTICS_V3` (opt-in)

- **`PaperExchange`, solo osservazione.**
  - `enable_evidence_tracking()` va chiamato prima del primo ordine; poi `_retain_order`, unico punto di scrittura degli ordini, registra il valore precedente alla prima scrittura di ogni ciclo.
  - `drain_evidence_changes()` lo consegna a un solo consumatore.
  - Nuovi accessor `unmodeled_count` / `unmodeled_from`.
- **Delta esatta per valore** (`orders_delta`): una riscrittura con testo canonico identico non è un cambiamento. Paper riscrive davvero ordini terminali, per esempio con un ACK su un REJECTED o REMOVED, quindi non è stata assunta l'immutabilità dei terminali.
- **Catena:** `C_k = SHA256("STARK/EVIDENCE/PAPER_ORDERS/V3" ‖ 0x00 ‖ C_(k-1) ‖ u64(k) ‖ u64(len) ‖ delta canonica)`, con origine legata a `session_id`. Le righe riportano `paper_orders_chain_sha256` e `paper_orders_delta_count`.
- **Le view degli ordini restano identiche a V2.** Il criterio è lo stesso: ordini attivi a fine ciclo, oppure con stato cambiato rispetto alla riga precedente. Il risultato si calcola dalle sole modifiche, senza mappe complete.
- **Qualificazione** (`full_order_digest=True`, solo con checkpoint v2/v3): ogni riga riporta anche il digest V2 originale. La dichiarazione `paper_orders_full_digest` nell'header è obbligatoria e verificata.
- **Verificatore** (`native_replay`, `verify_trial_evidence`): ricalcola la catena con un Paper nativo e controlla anche il digest completo, se presente. Rifiuta catena e conteggi alterati, catene spostate di ciclo, mix V2/V3 e dichiarazioni falsificate.
- **Runner:** `owner_inputs.execution_diagnostics` accetta `V2` (default) o `V3`.

## D-LR-2+3 — checkpoint v4 (opt-in, `checkpoint_version=4` con `incremental_recovery=True`)

- **Journal schema 2**, poi **3** con D-LR-6 (`durable_journal`, `journal_index`):
  - tabella derivata `journal_index(kind, key, sequence, client_order_id, value)`, insert-only, con PK `(kind, key, sequence)` e indice per sequence;
  - ogni riga è una funzione pura del proprio record, scritta nella **stessa transazione**;
  - tipi di riga: `CYCLE`, `PLACE`, `CANCEL`, `EXCHANGE`, `FILL` (con l'hash dell'identità globale del fill), `RETIRE`/`REOPEN` (con l'hash del payload);
  - lo schema 1 resta l'unico per v1–v3; nessuna migrazione implicita;
  - il prefisso verificato conta le righe d'indice nel controllo `total_changes`;
  - v4 non tiene più in RAM gli insiemi di tutti i record ID e cycle ID: le query usano gli indici UNIQUE/PK di SQLite.
- **Stato logico identico a v3.** Stessa regola di retirement, stesso witness, stessi record RETIRE/REOPEN. I payload dei checkpoint v4 sono byte-identici a v3 salvo `version`, fingerprint e prefisso (verificato su ogni traiettoria differenziale).
- **Retirement fisico** (`BoundedOwners.evict_retired`), dopo il COMMIT del checkpoint:
  - ordini ritirati rimossi da `OrderStore` (live e proiezione) e da Paper (`evict_settled`: solo terminali senza eventi pendenti);
  - rimossi anche dalla riconciliazione e da registry, `settled` e `retired`;
  - fill degli ordini ritirati tolti dal set di deduplica (live e proiezione);
  - `AuditTrail` diventa una coda con base assoluta (`discard_before`), ledger Paper con base assoluta;
  - i tagli avvengono solo fino a quanto la riconciliazione ha già ingerito, con un ciclo di ritardo.
- **Ordini REJECTED:** vedi D-LR-5 sotto. Prima di D-LR-5 restavano tutti nello store OMS.
- **Percorso a freddo** (`rehydrate`, raro):
  - avviene dopo il COMMIT del feedback e prima dell'applicazione OMS, tramite un passo interno di `_run_paper_closed_loop_step` / `_run_paper_feedback_cycle`, senza cambiare le firme pubbliche;
  - una risposta su un ordine non residente lo reidrata dal record RETIRE del proprio checkpoint, con verifica dell'hash, insieme alle decisioni PLACE/CANCEL per `resolve_response_decision_id`;
  - un fill ID già registrato nel journal entra nel set di deduplica, con verifica dell'identità globale;
  - la proiezione fa lo stesso in modo indipendente;
  - le ricerche vedono l'indice com'era al record corrente (`before`): un replay non vede fatti futuri;
  - un ID sconosciuto anche al journal viene rifiutato dall'OMS esattamente come oggi.
- **Fallback:** dove v3 ricostruiva la storia completa (container sostituito, audit non append-only, ledger Paper alterato), v4 fallisce chiuso.
- **Diagnostica:** con v4 è ammessa solo V3, senza digest completo. Il trial e il runner rifiutano V2.
- **Altro.**
  - `_can_skip_health_veto` aggiunge "nessuna eviction avvenuta", così uno store vuoto dopo le eviction non vale come storia vuota.
  - Il preflight temporizzato usa per il Risk lo stesso sottoinsieme d'audit autorizzato in D1 (G2), con input Risk identici e fallback completo.
  - Lo scarto delle opportunità non modellate segue il checkpoint precedente, indipendentemente dalla diagnostica, che resta pura osservazione (verificato dal test con diagnostica accesa e spenta).

## D-LR-5 — finestra dei reject (deviazione E2 approvata, solo v4)

- **Regola.** Un ordine REJECTED ritirato resta negli store OMS (live e proiezione) solo finché la sua data di rifiuto può ancora contare, cioè finché `updated_at_ms` ≥ decisione corrente − max(cooldown reject OMS, finestra REJECT_BURST se la regola è attiva). Il cooldown OMS è `REJECT_COOLDOWN_MS` = 5000 ms.

  Poi viene rimosso come ogni altro ordine ritirato (`reject_cutoff`, `BoundedOwners.evict_retired`). Il replay streaming applica la stessa regola.
- **Due consumatori leggono i REJECTED:**
  - Risk REJECT_BURST (`rejected_since(symbol, 0)` → `recent_reject_timestamps_ms`);
  - il cooldown dell'OMS (`run_oms_cycle`: `rejected_since(symbol, now − 5000)` blocca i PLACE sul lato appena rifiutato).

  La prima versione considerava solo il Risk. Il test differenziale gemello ha mostrato un PLACE in v4 che v3 non emetteva; la regola ora copre entrambi.
- **Esito.** I tempi di decisione non diminuiscono mai, quindi un rifiuto rimosso non rientra in nessuna finestra futura: piano OMS e `RiskDecision` sono identici. `RiskInputs.recent_reject_timestamps_ms` contiene i rifiuti di quell'intervallo più al massimo un ciclo di margine: è la deviazione dichiarata.
- **Nessuna modifica** a Risk Engine, regole, OMS, ciclo decisionale o v1–v3.

## D-LR-6 — deduplica dei trade ID con la storia su disco (solo v4)

- **Perché non la proposta originale.** Potare gli ID più vecchi del clock Paper avrebbe fatto accettare in silenzio lo stesso trade ID consegnato di nuovo con un timestamp successivo, che oggi è un fail-stop. Il caso è stato trovato durante l'analisi del codice, prima dell'implementazione.
- **Indice.** Nuovo tipo `TRADE` (chiave `[symbol, trade_id]` in JSON), derivato da `processed_event_metadata` del record `PAPER_FEEDBACK_OBSERVED`, nella stessa transazione. Lo schema del journal indicizzato diventa **3** (`CHECK` sui tipi); lo schema 2, mai rilasciato, viene rifiutato esplicitamente. Le evidenze del secondo soak usano lo schema 2 e restano verificabili con il commit `cbf000e`.
- **Paper** (`bound_trade_ids`, `settle_trade_ids`; slot `_lr_durable_trade_seen`):
  - con la ricerca durevole installata (una volta sola, prima di qualunque trade), `_seen_trade_ids` contiene solo gli ID non ancora durevoli;
  - `_check_new_trade_id` rifiuta se l'ID è in RAM **oppure** nell'indice, con lo stesso messaggio;
  - `settle_trade_ids`, dopo il COMMIT del feedback, dimentica gli ID dei trade processati, ma solo dopo aver verificato che l'indice li contenga; altrimenti è un errore.
- **Sessione v4.** Installa la ricerca (`_trade_durable`) all'avvio e chiama `settle_trade_ids` nel passo interno post-COMMIT (`_rehydrate`), che già esisteva. Nessuna firma pubblica cambia.
- **Default invariati:** senza v4 Paper conserva tutti gli ID come prima. Il verificatore offline `native_replay` ricostruisce un Paper completo e non cambia.

## D-LR-8 — restart dal seal dell'halt (solo v4)

- **`journal_seal.py`.**
  - `SealDigest`: due SHA256 domain-separated, uno sui record in ordine di sequence e uno sulle righe d'indice per (sequence, kind, key), combinati con i conteggi. Ogni colonna è codificata con tipo e lunghezza.
  - `journal_seal(connection)`: schema, `PRAGMA integrity_check`, tutte le righe. Solo I/O e hash, nessuna transizione.
- **Replay streaming.** Calcola il seal nello stesso passaggio, sulle stesse righe che verifica, e restituisce anche il witness finale (`StreamingReplay.seal` / `.witness`, campi opzionali in coda).
- **Halt v4.** Invariato nella verifica. Il certificato diventa `version: 3` con `seal` e `final_witness`; prima di scriverlo controlla che il seal copra il journal fino all'ultimo checkpoint e che il witness corrisponda.
- **`_verify_previous` con certificato v3:** stesse chiavi più quelle nuove, estremi del journal, `journal_seal` uguale al seal, record finale = checkpoint v4, digest del witness = `owners_sha256` dell'ultimo checkpoint. Gli owner (stati degli ordini, sessione Risk, Accounting) vengono letti dal witness e vale lo stesso controllo di esposizione. I certificati v1/v2 seguono il percorso di prima.
- **`verify_halted_session_offline(directory, config)`:** il replay completo da GENESIS, che deve produrre esattamente seal e witness del certificato. È la verifica obbligatoria prima della validità economica.
- **Benchmark:** nuova probe `sealed`, che misura in un processo nuovo quello che fa il successore.

## D-LR-4 — replay streaming, halt e restart v4

- **`streaming_replay.replay_journal`.**
  - Legge con un cursore `fetchmany` (`iter_checked`), con la stessa validazione di `read_records`, e non riempie le memo di modulo.
  - Usa la stessa macchina a stati `_history` (cursore bounded) e le stesse transizioni del replay completo (`_project_audit`, `apply_closed_records`).
  - Verifica il witness a **ogni** checkpoint e ricalcola l'indice riga per riga (righe mancanti, extra, diverse o spostate: errore).
  - Su v4 applica le stesse eviction e reidratazioni della sessione; i journal v3 li rilegge senza eviction.
- **Halt v4**, quando la storia è effettivamente tagliata:
  - replay streaming indipendente;
  - owner live uguali al replay (ordini residenti, indice exchange, Accounting, sessione Risk, fill, conteggio audit, generatore, guard);
  - witness uguale;
  - riconciliazione bounded MATCH.

  Finché tutto è residente, si usa l'halt v3 completo.
- **Snapshot di sessione e marker di quarantena v4:** working set più catene e conteggi, al posto dello stato completo, solo quando la storia è stata tagliata.
- **Sessioni precedenti** (`_verify_previous`): per un journal indicizzato legge solo gli estremi e il replay streaming (con D-LR-8, per un certificato v3, solo il seal). Controlla GENESIS e RiskConfig anche quando c'è solo il GENESIS (difetto trovato e corretto durante i test).
- **Apertura** di un journal schema 2 esistente: validazione streaming senza memo.

## Riqualificazione temporizzata (dopo `76f2d3e`, solo harness e test)

- `ER05_FWD01_ENGINEERING_CONSOLIDATION/timed_fixture.py`: due hook opzionali, `variant` e `verifier`. Con i default il comportamento è quello di G3: lo conferma l'esito identico all'archivio G3 in 8/8 scenari. L'header del trial riporta la versione di checkpoint reale; con un piano V3 la fixture passa `diagnostics=V3` al trial.
- `lr_timed.py`:
  - variante di storage dichiarata, con differenza verificata e verdetto del validatore del profilo registrato;
  - L2 streaming e confronto live/replay per v4;
  - verifiche post-run: certificato, successore o suo rifiuto, verifica offline;
  - confronto dei gemelli con le differenze dichiarate;
  - tagli di crash coerenti su record e indice;
  - driver della campagna e riepilogo con i criteri.
- `lr_host.py`: campionatore dell'attività dell'host.
- Nessun file di prodotto, contratto, profilo, Risk, OMS o policy modificato.

## Strumenti aggiunti

| Strumento | Uso |
|---|---|
| `lr_bench.py` | workload `audit_bench` con versione e diagnostica selezionabili, finestre da 1000 cicli, probe di restart |
| `lr_differential.py` | le 28 traiettorie, v3 contro v4 |
| `lr_legacy42.py` | i 42 scenari legacy in default, v3 e v4 |

Il benchmark di qualificazione usa ora `audit.entry_count()` invece di `len(audit.entries())`: lo stesso numero su v1–v3.

## Test aggiunti

| File | Test | Contenuto |
|---|---|---|
| `test_execution_diagnostics_v3.py` | 41 | primitive, fold delta = digest completo, tracking contro forza bruta, suite di osservabilità e di integrità rieseguite in V3, falsificazioni |
| `test_long_run_bounded_v4.py` | 140 | vedi sotto |

`test_long_run_bounded_v4.py` copre:
- le suite di sessione esistenti (supervised, timed, pending-cancel, incremental) rieseguite in v4;
- il differenziale gemello v3/v4 su traiettorie casuali;
- il percorso a freddo: fill duplicato, fill tardivo con REOPEN, ACK tardivo, ID sconosciuto, riuso di un fill ID;
- la residenza in memoria, con `gc.get_referrers` e un controllo negativo;
- halt e successione con conteggio dei record materializzati;
- le manomissioni di indice e record, e un crash reale dopo ogni COMMIT;
- unità di audit, Paper e schema 2;
- il trial V3 su sessioni v4 e la validazione del piano;
- D-LR-5: gemelli con molti reject (decisioni identiche, REJECTED residenti limitati) e input Risk come sottosequenza che conserva l'intervallo rilevante.
- D-LR-6:
  - gemelli v3/v4 con duplicati nello stesso ciclo e in un ciclo successivo, con un altro timestamp: stesso errore allo stesso ciclo, 0 ID trattenuti in v4, righe `TRADE` = ID visti da v3;
  - controlli negativi: un ID non durevole non si può dimenticare; con la sola RAM il duplicato tardivo passa, con l'indice viene rifiutato;
  - contratto di Paper, righe d'indice, manomissione di una riga `TRADE`, schema 2 rifiutato.
- D-LR-8:
  - il successore di un halt sigillato non esegue nessun replay e il seal leggero è uguale a quello del replay;
  - manomissioni di record e indice e modifiche a seal, conteggi, witness e chiavi del certificato: tutte rifiutate online;
  - un certificato v2 su journal v4 viene ancora riverificato con il replay;
  - il confine dichiarato (seal riscritto: rilevato solo offline);
  - il digest lega ogni colonna e ogni confine.

Negli override dei test ereditati, gli oracoli che leggevano la storia completa (riconciliazione legacy, ledger Paper completo, conteggio delle opportunità) leggono il loro equivalente v4: il journal più la coda trattenuta, il conteggio assoluto, l'evidenza della riconciliazione bounded. Nessuna asserzione viene tolta. Ogni override è commentato.
