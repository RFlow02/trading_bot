# MEMORY_OWNERSHIP_MAP — dove vive la storia e chi la trattiene

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`, checkpoint v3.

Fonti:
- il codice reale (file e righe citati);
- l'inventario ai mark 1000/5000/9000 del workload `diagnostics` (`lr_profile.py`);
- la crescita per sito di allocazione misurata con tracemalloc fra 1000, 2000 e 3000 cicli;
- `gc.get_referrers` su campioni storici.

Numeri sintetici in `results/PHASE_A_SUMMARY.json`; dati grezzi in `stark_evidence/long_run_bounded_memory_20261015/phase_a/`.

Legenda della crescita: **/c** = elementi aggiunti per ciclo nel workload `diagnostics` (1 PLACE + 1 CANCEL per ciclo, nessun fill e nessun reject). Per fill e reject vedi il profilo `combined` in `ARCHITECTURE_AUDIT.md`.

## 1. RAM operativa: owner live

| Struttura | Dove | Crescita | Chi la referenzia | Consumatori che vogliono la storia completa | Consumatori che vogliono solo lo stato corrente |
|---|---|---|---|---|---|
| Ordini OMS (`OrderState`) | `OrderStore.orders_by_client_id` (ObservedDict), `client_id_by_exchange_id`, `_indexed`; `_active_ids` / `_rejected_ids` per simbolo | +1 /c (9001 a 9000 cicli) | lo store **e ogni `AuditEntry`** (`prepared_command.order`, `order_state`). `gc.get_referrers` sull'ordine più vecchio, CANCELLED e ritirato: `{AuditEntry: 1, live.store: 1}` | `_state()` (fallback, halt, snapshot, quarantena); `rejected_since(symbol, 0)`, che finisce nei `RiskInputs`; **correzione (Fase C):** anche `run_oms_cycle` legge `rejected_since(symbol, now - REJECT_COOLDOWN_MS)` (cooldown di 5 s sul lato appena rifiutato). Non era stato individuato in Fase A; lo ha trovato il test differenziale di D-LR-5 | `active_orders` (indice), lookup per risposta |
| Audit (`AuditEntry` e sotto-DTO) | `AuditTrail._entries` (ObservedList), `_latest_prepared`, `_latest_cancel` | +11 voci /c (98 996 a 9000); `_latest_prepared` +2 /c; `_latest_cancel` +1 /c | solo la lista live (campione: `{live.audit.entries: 1}`) | `entries()` completo in `_state()`; fallback Risk (`latest_cancel_entries` None); fallback del checkpoint se non append-only | `entries_from(n)` (checkpoint, riconciliazione), indici |
| Fill dedup | `processed_fill_ids` (frozenset, live) | +fill (0 in `diagnostics`) | sessione e risultati del ciclo | OMS: ogni risposta valida l'intero set e lo copia all'unione | membership dei fill ID del batch |
| Accounting / Risk session / latch / generatori / guard | owner singoli | costante | — | — | tutti |

## 2. RAM operativa: proiezione v3 e riconciliazione (`BoundedOwners`)

| Struttura | Dove | Crescita | Nota |
|---|---|---|---|
| Owner di proiezione (store, audit, fills, accounting) | `prefix.state.store/audit/fills` | come il live: +1 ordine e +11 voci /c | **seconda copia completa della storia**: oggetti decodificati da `state_codec` (`order`, `audit_entry`, `response`, `prepared`). È il primo sito di crescita per tracemalloc: ~6,4 MiB ogni 1000 cicli in `state_codec.py` (righe 34, 45, 49, 63, 81, 100, 104) |
| `retired` | dict client ID → payload canonico al retirement | +1 /c (8998) | il payload è anche nel record CLOSED del journal |
| `settled` | set | +1 /c (8998), mai potato per i ritirati | |
| `registry` | fill_id → (identità, risposta) | +fill | |
| `recon.responses_by_id`, `paper_by_id`, `fills_by_id`, `generated_by_id`, `generated`, `maker_rejected` | `_ReconciliationState` | +2 risposte /c ciascuno (17 997) | `paper_by_id` trattiene ogni `ExecutionResponse` Paper (campione: `{paper.execution_responses: 1, recon.paper_by_id[*]: 1}`) |
| `BoundedJournalPrefix.record_ids` | set di tutti i record ID | +4 /c (36 001) | tracemalloc: `journal_prefix.py:143` |
| Cursore di history v3 | `prefix.history["state"]` → `cycle_ids` | +1 /c | |

## 3. RAM operativa: Paper (simulatore di venue)

| Struttura | Dove | Crescita | Nota |
|---|---|---|---|
| `PaperOrder` | `_orders_by_client_id` (ObservedDict), `_order_rank` | +1 /c (9001) | il matching usa solo `_active_order_ids` (`_market_orders`); i terminali non vengono più toccati (caratterizzato) |
| `ExecutionResponse` Paper | `_execution_responses` (ObservedList) | +2 /c (17 999) | condivise con `recon.paper_by_id` |
| `MakerArrivalAssessment` | `_maker_arrivals` | +1 /c | |
| `_empty_from_top_ms` | dict | +0,25 /c (2249), mai potato per i terminali | |
| `_seen_trade_ids` | set di (symbol, trade_id) | +trade (0 in `diagnostics`; con dati live, molti per ciclo) | **Dopo D-LR-6 (v4):** solo gli ID non ancora durevoli, 0 a fine ciclo; la storia è nell'indice del journal (righe `TRADE`) |
| `_unmodeled` | list | +opportunità | copiato per intero a ogni ciclo dalla diagnostica |
| Event queue | `EventQueue._events` | **limitata** (0 a fine ciclo) | |

## 4. Memoria temporanea per ciclo (diagnostica V2)

| Struttura | Dove | Costo | Nota |
|---|---|---|---|
| `paper_orders` | `paper.orders_snapshot()`: tupla ordinata di **tutti** gli ordini | O(n log n) | in `paper_observation()` |
| `orders_digest(paper_orders)` | `asdict` + `_exact` + `json.dumps` + SHA256 di tutti gli ordini | O(n) per ciclo: a 9000 cicli ~152 000 chiamate `_exact` e `_asdict_inner` per ciclo (cProfile) | **costo dominante del ciclo** |
| `orders` (mappa completa), `changed` (scansione completa), `order_status` (ricostruita completa) | `SupervisedTrial` | O(n) per ciclo | `order_status` è anche trattenuta (+1 /c) |
| `unmodeled_fill_opportunities()` | copia completa | O(U) | |

Questa spazzatura per ciclo (~150 000 oggetti) alimenta anche il GC giovane e la frammentazione dell'heap.

## 5. Memoria temporanea di halt e restart

| Fase | Struttura | Misura (processo nuovo, journal copiato) |
|---|---|---|
| `read_records()` | `fetchall()` + `JournalRecord` + tupla, con `PRAGMA integrity_check`; `_ROW_VERDICTS` (cache di modulo fino a 64 MiB che trattiene le righe) | 9000 cicli: 36 001 record, 167,6 MB di payload, 7,3 s |
| `_history` | liste `completed` (payload di ogni ciclo) e `scan["segments"]` (tutte le voci d'audit canoniche), poi la lista appiattita; memo `_RECORD_*` (fino a 128 MiB) | — |
| `_restore_state_v3` | owner completi nuovi + `_state()` completo + registry | `restore_owners` a 9000 cicli: **20,2 s, picco di processo 2159 MiB** (1000: 1,4 s / 425 MiB; 5000: 12,6 s / 1362 MiB) |
| halt nativo | `read_records` + `inspect_recovery_history` (secondo replay completo) + `snapshot()` completo + `reconcile_paper_state` completo | nel processo live a 9000 cicli: replay 23,9 s, halt 5,2 s, picco di processo 1853 MiB |

## 6. Archivio autorevole (disco)

| Struttura | Crescita |
|---|---|
| Journal SQLite (DB) | 22,4 MB a 1000 cicli, 113,5 MB a 5000, 204,5 MB a 9000: ~22,8 KB per ciclo |
| WAL | limitato dall'autocheckpoint, ~4,2 MB |
| File di evidenza del trial | lineare, con capacità dichiarata (`max_bytes`) |

## 7. Conteggi globali

| Mark | Oggetti tracciati dal GC | Di cui in gen2 | RSS di processo |
|---|---|---|---|
| 1000 | 355 274 | 354 330 | 190 MiB |
| 5000 | 760 987 | — | 318 MiB |
| 9000 | 1 215 271 | 1 215 174 | 469 MiB |

- Gli oggetti tracciati crescono di ~107 per ciclo. Una pausa gen2 percorre tutti gli oggetti vivi, quindi cresce linearmente con la storia.
- Crescita dell'heap Python per tracemalloc: ~16,5 MiB ogni 1000 cicli, di cui ~2 MiB sono righe dell'harness (`audit_bench.py:68,115`) e non costo del prodotto.
- RSS: ~35 MiB ogni 1000 cicli. La differenza rispetto all'heap tracciato si spiega con l'overhead dell'allocatore e la frammentazione dovuta alla spazzatura per ciclo, più la cache SQLite. È una stima, non attribuita riga per riga.
- `sys.getsizeof` sugli oggetti raggiungibili, esclusivo per radice a 9000 cicli:

  | Radice | MiB | Oggetti |
  |---|---|---|
  | proiezione v3 | 32,3 | 841 444 |
  | audit live | 18,3 | 373 519 |
  | registry/retired/settled | 10,9 | — |
  | prefisso del journal | 6,5 | — |
  | Paper | 3,9 | — |
  | store live | 2,6 | — |
  | stato di riconciliazione | 1,9 | — |

  Questo metodo sottostima il costo reale (allocatore, frammentazione), ma l'ordinamento coincide con quello di tracemalloc.

## 8. Ciclo di vita: casi limite verificati nel codice

- **Ordine terminale che torna rilevante.** Solo `CANCELLED` + fill tardivo (`apply_fill`) cambia un ordine OMS terminale. ACK, cancel confirm e reject tardivi sono no-op o errore, ma richiedono comunque l'ordine nello store (`apply_execution_response` rifiuta un client ID sconosciuto). Caratterizzato in `test_long_run_characterization`. v3 gestisce il caso con REOPEN.
- **Paper.** `FILLED` / `REMOVED` / `REJECTED` non cambiano più: nessun evento Paper può riferire un ordine terminale senza eventi pendenti, e la regola di retirement v3 richiede proprio "nessun evento pendente".
- **Fill duplicati e riuso di fill ID.** La deduplica OMS è globale fra ordini (caratterizzato). L'identità globale (`_fill_registry`) fa fallire il checkpoint se lo stesso fill ID arriva con un'identità diversa.
- **Crash e replay.** Il journal è l'unica autorità. Ogni struttura in RAM delle sezioni 1–4 è ricostruita da GENESIS (sezione 5). Nessuna è persistita a parte il journal e l'evidenza.
- **Race cancel/fill e risposte duplicate.** Restano nel working set finché non sono settled: la regola di retirement esclude cancel pendenti ed eventi pendenti.
- **Event queue.** Non cresce: contiene solo eventi futuri.
