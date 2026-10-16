# CONTRACT_CHANGE_PROPOSAL — decisioni da approvare al gate

> **Stato al 2026-10-16:** approvate e implementate D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4, D-LR-5 (dopo il primo soak), D-LR-6 e D-LR-8 (dopo il secondo) (`IMPLEMENTATION_REPORT.md`). D-LR-6 è stata implementata con un design **diverso** da quello proposto qui sotto, perché la proposta originale avrebbe indebolito la deduplica (vedi la sezione D-LR-6). Non approvata e non implementata: D-LR-7, che le misure rendono superflua.

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`. Al momento della proposta nessuna di queste modifiche era implementata. Ogni decisione è indipendente salvo dipendenze esplicite. Il beneficio atteso viene dalla ripartizione misurata a 9000 cicli (`ARCHITECTURE_AUDIT.md`, finestra cicli 8400–8900, ms medi per ciclo):

| Stadio | ms/ciclo |
|---|---|
| Diagnostica V2 (`orders_digest` 90,8 + resto 5,0) | 95,8 |
| GC (gen2 35,2) | 39,4 |
| Journal I/O (start / prepared / feedback) | 7,3 |
| Checkpoint v3 | 4,1 |
| Riconciliazione v3 | 1,2 |
| Quote/decisione | 0,6 |
| Risk (input + engine) | 0,3 |
| Paper | 0,1 |
| OMS | < 0,01 |

Il restart a 9000 cicli richiede 20,2 s con un picco di 2159 MiB in un processo nuovo.

Con fill e reject (profilo `combined`, 26 998 fill, finestra cicli 8400–8900):

| Stadio | ms/ciclo |
|---|---|
| Diagnostica V2 | 246 |
| GC | 124 |
| Deduplica fill (checkpoint + feedback) | 38 |
| Journal I/O | 5 |
| Riconciliazione | 1,9 |
| Risk, inclusi i reject | 1,1 |

Loop p99 928 ms. Restart 115 s con un picco di 4115 MiB.

---

## D-LR-1 — Evidenza diagnostica incrementale (B2)

**Proposta.** Schema `STARK_EXECUTION_DIAGNOSTICS_V3` con:
- `paper_orders_chain_sha256`: catena domain-separated delle delta di ordini Paper, legata alla sessione;
- `paper_orders_delta_count`.

Si aggiunge una dichiarazione nel `TRIAL_HEADER` (`V2` | `V3` | `V2_AND_V3`); il default resta V2. Servono anche accessor Paper in sola lettura (`unmodeled_from(start)`) e un tracker di ordini cambiati dedicato all'evidenza, separato da quello consumato dalla riconciliazione.

| Voce | Dettaglio |
|---|---|
| File e interfacce | `supervised_trial.py`, `execution_evidence.py`, `trial_evidence.py`, `paper_exchange.py` (solo osservazione), runner e piano |
| Nuovo contratto | campo e schema distinti. **Non** equivalente a `paper_orders_sha256`: l'equivalenza è E3 (il fold delle delta riproduce lo SHA256 completo, verificato offline) |
| Rischi di regressione | owner invariati, la diagnostica è solo osservazione; rischio sull'insieme dei candidati, mitigato dalla delta esatta calcolata offline |
| Complessità | media |
| Beneficio atteso | circa −95 ms/ciclo a 9000 cicli, più la riduzione della spazzatura per ciclo (~150 000 oggetti) che alimenta GC giovane e frammentazione. Costo O(working set) |
| Migrazione / compatibilità | opt-in; trial V2 storici verificati come oggi; mix V2/V3 rifiutato |
| Test | `EQUIVALENCE_REQUIREMENTS.md` § B2 |

**Alternativa meno invasiva, nessun cambio di contratto (D-LR-1a).** Il campo V2 `paper_orders_sha256` resta **byte-identico**. Si tiene in cache la stringa canonica JSON di ogni ordine Paper, si ricalcolano solo quelli cambiati, e si calcola lo SHA256 di `"[" + ",".join(cache in ordine di client ID) + "]"`. Verificato: identico a `digest()` per costruzione di `json.dumps` con `separators=(",",":")`.

Micro-benchmark (516 byte per ordine):

| Ordini | Join + SHA256 (D-LR-1a) | Digest V2 attuale |
|---|---|---|
| 9 000 | 4,2 ms | 93 ms |
| 100 000 | 48 ms | 995 ms |
| 1 000 000 | 514 ms | 16,6 s |

È un ottimo tampone, ma resta **lineare**: non qualifica sessioni di giorni. Va combinato con l'eliminazione delle mappe complete `order_status` / `orders`, che possono diventare O(candidati) senza cambiare l'output.

**Raccomandazione:** approvare D-LR-1a come primo passo, senza deviazione di contratto, e D-LR-1 come soluzione strutturale.

---

## D-LR-2 — Checkpoint v4: retirement fisico e indice persistente (B1)

**Proposta.** `checkpoint_version=4`, opt-in, con journal **schema 2** (solo v4): tabelle derivate `order_index` / `fill_index` scritte nella stessa transazione del record. Comprende:

- eviction fisica coerente di ordini e audit ritirati da owner live, proiezione, riconciliazione e Paper;
- `AuditTrail` come coda con base assoluta; `entries()` completo rifiutato in v4;
- `OrderStore` con `evict` e `restore` osservati;
- reidratazione nel callback `before_apply_feedback` per ID non in RAM;
- errore fail-closed per un ID sconosciuto anche nel journal.

| Voce | Dettaglio |
|---|---|
| File e interfacce | `durable_journal.py`, nuovo `checkpoint_v4.py`, `bounded_state.py`, `order_store.py`, `audit_trail.py`, `paper_exchange.py`, `fresh_session.py`, `state_bridge.py`, `history_inspection.py` |
| Nuovi contratti | schema journal 2; payload checkpoint v4; semantica "owner = working set" in v4. In v4 `PaperExchange.orders_snapshot()` restituisce solo il working set |
| Rischi di regressione | alti, perché è il cuore del lavoro; mitigazioni in `RISKS_AND_ROLLBACK.md` |
| Complessità | alta |
| Beneficio atteso | oggetti vivi O(working set) invece di ~107 oggetti tracciati per ciclo; pause gen2 limitate (oggi 35 ms/ciclo in media e oltre 300 ms di massimo a 8000 cicli); RAM operativa stabile; la riconciliazione resta ~1 ms |
| Migrazione / compatibilità | nessuna migrazione; v1/v2/v3 e schema 1 invariati; il mix è rifiutato |
| Test | `EQUIVALENCE_REQUIREMENTS.md` § B1 |
| Dipende da | D-LR-3, perché il perimetro del frozenset dei fill segue l'eviction, e D-LR-4, perché halt e restart di v4 non devono rimaterializzare la storia |

**Alternativa meno invasiva.** Restare su v3 con D-LR-1a e la policy GC (D-LR-7). La RAM cresce ancora di ~35 MiB ogni 1000 cicli e le pause gen2 crescono con la storia. Va bene per sessioni finite dell'ordine di 1–3 ore, non per giorni.

**Alternativa senza schema 2.** Nessun indice persistente; il lookup a freddo avviene con una scansione del journal, O(storia), solo sul percorso raro. Con Paper quel percorso non si verifica mai. Però la deduplica dei fill ha bisogno di una membership globale **a ogni fill nuovo**, quindi senza indice servirebbe un set in RAM di fill ID: lineare, ~100 byte per fill. La sconsiglio come soluzione finale.

---

## D-LR-3 — Perimetro di `processed_fill_ids` in v4 (B6 fill)

**Proposta.** In v4 il frozenset passato all'OMS contiene i fill del working set più gli ID reidratati per il batch. Ogni fill ID del batch assente in RAM viene cercato in `fill_index` **prima** dell'applicazione OMS. Il verdetto OMS per risposta (applicata, duplicato, errore) resta identico, compreso il riuso di un fill ID fra ordini diversi (caratterizzato). L'identità globale viene confrontata via `identity_sha256`.

| Voce | Dettaglio |
|---|---|
| Nuovo contratto | `processed_fill_ids` non è più globale in RAM nelle sessioni v4. `FeedbackResult.processed_fill_ids` e l'Accounting restano E0 sulle decisioni |
| Costo | un lookup indicizzato per fill nuovo; validazione O(working set) invece di O(F) per risposta |
| Alternativa | conservare il set globale. Resta O(F) in RAM e O(F) per risposta in tempo: già 38 ms/ciclo con 27 000 fill, e O(F²) nel replay, che rende il restart superlineare (3,7 → 45,7 → 115 s) |
| Alternativa intermedia senza cambio di perimetro | stesso frozenset globale, con la validazione dei soli ID nuovi in OMS e la proiezione. Toglie la validazione O(F) per risposta, ma l'unione resta una copia O(F) per fill: richiede comunque di cambiare il contratto interno di `apply_fill_event`/`apply_execution_response`, che oggi valida il set completo |

---

## D-LR-4 — Replay streaming e halt v4 (B3)

**Proposta.**
- Iteratore validato del journal (`fetchmany`) e `HistoryScanner` a un record alla volta, estratto da `_history` e riusato da essa.
- Replay v4 con eviction, confronto dell'indice in streaming, nessuna memo di modulo.
- L'halt v4 riconcilia il working set più la catena CLOSED. Gli ordini ritirati hanno già avuto un MATCH completo al momento del settle.
- Il marker di quarantena v4 registra lo snapshot del working set più il riferimento al journal.

| Voce | Dettaglio |
|---|---|
| Nuovi contratti | semantica della verifica di halt v4 (non più riconciliazione completa in RAM); schema diagnostico del marker di quarantena |
| Beneficio atteso | picco di halt e restart indipendente dalla storia (oggi lineare: 425 → 1362 → 2159 MiB a 1k / 5k / 9k cicli); niente cache di modulo residue (fino a 256 MiB) |
| Costo spostato | il tempo di restart resta O(storia); vedi D-LR-8 |
| Alternativa | streaming soltanto per v3 (stesso esito, owner completi in RAM). Dimezza circa il picco ma resta O(storia) |

---

## D-LR-5 — Finestra dei timestamp di reject (B6 reject)

**Proposta.** `recent_reject_timestamps_ms` contiene solo i timestamp con `updated_at_ms ≥ evaluated_at_ms − reject_window_ms`, con lo stesso ordine relativo e gli stessi duplicati. **`RiskDecision` identica (E2), `RiskInputs` diversi.**

- Consumatori verificati nel codice: Risk Engine regola 5, `RiskOmsCycleResult.risk_inputs` (in memoria), `error.risk_inputs` (il benchmark legge solo `health`), differenziale G2.
- Nessuna persistenza in journal o evidenza.
- Caratterizzato con 400 casi e un controllo negativo.

**Alternativa.** Conservare tutti i timestamp (solo interi). La crescita resta O(R) ma è più lenta di quella degli ordini.

---

## D-LR-6 — Potatura di `_seen_trade_ids` in Paper

**Proposta.** Tenere solo i trade ID con timestamp ≥ clock Paper. Un duplicato più vecchio viene rifiutato prima da `_check_causality`, quindi l'insieme degli eventi rifiutati resta identico, ma cambia il **messaggio** d'errore. Il percorso diretto `process_aggressive_trade` va verificato.

Priorità bassa per l'offline, alta per un trial su dati live con molti trade per ciclo. **Non misurato** dai workload attuali, che hanno ≤ 2 trade per ciclo.

**Correzione all'implementazione (2026-10-16).** La premessa era sbagliata. `_check_new_trade_id` rifiuta lo **stesso ID anche con un timestamp diverso e successivo** (ID riusato o riconsegnato con un altro tempo): oggi è un fail-stop. Potando gli ID più vecchi del clock, quella consegna verrebbe **accettata in silenzio**: un indebolimento, non solo un messaggio diverso. Nessuna struttura in RAM di dimensione limitata può dare una deduplica esatta su ID opachi.

**Design implementato** (solo v4): la storia degli ID va su disco.
- Ogni trade processato è già nel journal (`processed_event_metadata` del record di feedback). L'indice derivato aggiunge le righe `TRADE`, con chiave `[symbol, trade_id]`, nella stessa transazione: è lo **schema journal 3**. Lo schema 2, mai rilasciato, viene rifiutato.
- Paper tiene in RAM solo gli ID non ancora durevoli. Dopo il COMMIT del feedback li dimentica, ma solo dopo aver verificato che l'indice li contenga.
- La deduplica controlla RAM oppure indice. Rifiuta esattamente le stesse consegne con lo stesso errore.
- Costo spostato: uno o due lookup SQLite per trade (pre-check della coda e processamento), misurati nel soak.

---

## D-LR-7 — Policy GC del runner (B5)

**Proposta.** Decidere **dopo** D-LR-1/2/4 con nuove misure. Solo policy del runner, mai `gc.disable()`. I risultati preliminari dell'harness sono in `ARCHITECTURE_AUDIT.md` § GC.

Nell'harness, `gc.collect(1); gc.freeze()` ogni 100 cicli nello slack ha dato, a 9000 cicli:

| | Standard | Freeze ogni 100 cicli |
|---|---|---|
| Loop p99 | 366 ms | 122 ms |
| Massimo | 553 ms | 181 ms |
| Cicli > 250 ms | 386 | 0 |
| Gen2 massima | 379 ms | 7 ms |
| RSS | 344 MiB | 347 MiB |

Costo: ~15 900 oggetti di garbage ciclico trattenuti fino all'`unfreeze`, circa 1,8 per ciclo.

È una possibile mitigazione-ponte senza cambio di output (E0), applicabile anche prima di D-LR-2. Richiede comunque approvazione, perché cambia il comportamento del runner, e una politica di `unfreeze` periodico per le sessioni lunghe.

---

## D-LR-8 — Segmenti sigillati per il restart (B4)

Solo design. Il restart online da un seal verifica i byte del journal e le transizioni successive al seal; la verifica completa delle transizioni precedenti diventa **solo offline**, obbligatoria prima di dichiarare la validità economica. Non è proposto per l'implementazione ora.

**Approvata il 2026-10-16 e implementata nella forma più semplice: il seal coincide con l'halt pulito.** Un journal appartiene a una sola sessione, e una sessione riparte solo dopo un halt pulito (dopo un crash la successione è negata, come prima), quindi non servono segmenti intermedi.
- **All'halt v4** il replay streaming completo da GENESIS (invariato: live = replay, witness, riconciliazione MATCH) calcola nello stesso passaggio il **seal**. È uno SHA256 domain-separated di ogni riga di record e di indice che ha verificato, con codifica tipizzata e prefissata dalla lunghezza (`journal_seal.py`).
- **Il certificato `clean_halt.json` passa alla versione 3**, con due campi in più:
  - `seal`: conteggi e digest;
  - `final_witness`: il witness canonico dello stato finale, il cui digest è l'`owners_sha256` dell'ultimo checkpoint.
- **Il successore**, invece del replay, verifica:
  - schema e `PRAGMA integrity_check`;
  - il digest di tutte le righe, uguale al seal;
  - gli estremi del journal;
  - il digest del witness, uguale all'ultimo checkpoint.

  Esposizione, latch e Accounting li legge dal witness.
- **Solo offline:** la riesecuzione delle transizioni, con `verify_halted_session_offline(directory, config)`, obbligatoria prima di dichiarare la validità economica.
- **Confine dichiarato.** Le manomissioni del journal dopo l'halt vengono rilevate online, perché il seal le vede. Non viene rilevato online un journal manomesso **insieme** a un certificato riscritto con un seal ricalcolato: lo rileva la verifica offline. Il certificato v2 lo avrebbe rifiutato online. Il test `test_declared_boundary_a_forged_seal_is_caught_offline_not_online` documenta esattamente questo caso.
- **Compatibilità.** I certificati v1/v2 restano validi e seguono il percorso di prima (replay). Le sessioni v1–v3 non cambiano.

---

## Ordine raccomandato e richiesta di approvazione

1. **D-LR-1a**, nessun cambio di contratto: vantaggio immediato e misurabile.
2. **D-LR-1**, evidenza V3.
3. **D-LR-2 + D-LR-3**, checkpoint v4, schema journal 2, fill.
4. **D-LR-4**, streaming e halt v4.
5. **D-LR-5** e **D-LR-6**, deviazioni piccole e separate.
6. **D-LR-7**, dopo le nuove misure. In alternativa come ponte insieme a D-LR-1a, se servono subito sessioni finite più lunghe con la v3.
7. **D-LR-8**, solo se richiesto.

Per ogni decisione serve un sì o un no esplicito. Non procedo all'implementazione senza approvazione.

**Restano fuori da questo task e invariati:**
- il rinnovo Clock (`CLOCK_RENEWAL_DEPENDENCY.md`);
- i contratti G3/G4 in qualificazione;
- la strategia E3B-4.
