# G2 — Rapporto di implementazione

- **Baseline**: `837c39e70f3824f02c82e234263ef56b5175d947`.
- **Dove si è lavorato**: worktree isolato `trading_bot_g2`, branch `g2-bounded-state`. Le modifiche utente nel checkout principale
  non sono state toccate.
- **Runtime**: Python 3.14.7 / SQLite 3.54.0 pinned.
- **Cosa non è stato fatto**: nessuna dipendenza installata (Hypothesis e py-spy assenti, quindi cProfile e generatori seedati con
  `random`), nessuna rete, nessuna sessione live.

Per ogni modifica sono indicati il file, la motivazione, l'invariante preservata e il test associato. Gli esiti dei test sono in
[G2_EQUIVALENCE_REPORT.md](G2_EQUIVALENCE_REPORT.md).

## Fase 1 — Indici operativi

| File | Modifica | Motivazione | Invariante preservata | Test |
|---|---|---|---|---|
| `oms/oms_files/observed_containers.py` (nuovo) | `ObservedDict` e `ObservedList`: sottoclassi che notificano ogni mutazione; le copie e i pickle sono contenitori built-in | Rendere gli indici impossibili da disallineare per qualunque via Python | Letture, iterazione e uguaglianza identiche a `dict`/`list` | `test_g2_operational_indexes.py` (copie, deepcopy, pickle) |
| `oms/oms_files/order_store.py` | Indici degli attivi e dei REJECTED per simbolo; tracciamento delle chiavi mutate; `index_usable`, `tracking_intact`, `drain_changed_keys()`; stato in `__slots__` | Erano scansioni di tutti gli ordini a ogni ciclo (`active_orders`, `rejected_since` per cooldown e Risk) | Stessi risultati e ordinamento per `client_order_id`; con mappa sostituita o voce non esatta si torna alla scansione originale; `vars(store)` invariato | 12 sequenze casuali × 400 passi con mutazioni pubbliche, assegnazione diretta e `pop`, confrontate con le scansioni di riferimento |
| `oms/oms_files/audit_trail.py` | Indice dell'ultimo `COMMAND_PREPARED` per (ID, tipo), usato da `resolve_response_decision_id`; `entries_from()`, `entry_count()`, `append_only_intact`; lista osservata | Scansione a ritroso dell'audit per ogni risposta | Stessa decisione e stessi errori; con mutazione non-append si torna alla scansione | 8 sequenze casuali confrontate con la scansione originale; caso di mutazione |
| `oms/oms_files/audit_trail.py` + `integration/integration_files/paper_decision_cycle.py` | `latest_cancel_entries()`: al Risk passa l'ultima voce CANCEL di ogni ordine con cancel pendente. **Cambio di contratto autorizzato dall'utente il 2026-10-15** | Unica crescita residua misurata (circa 0,17 ms ogni 1000 voci di audit) | `RiskInputs` e `RiskDecision` byte-identici; si usa l'audit completo quando l'indice è disabilitato o un comando preparato non supererebbe il controllo strutturale del builder Risk | `test_g2_risk_audit_subset.py` (25 audit casuali × 3 istanti, configurazione Risk B3 di E3B-4); test esistente aggiornato **solo nella parte autorizzata** più un nuovo test sul fallback |
| `paper_execution/paper_files/paper_exchange.py` | Contenitori osservati, `reconciliation_changes()`, letture dei suffissi | Riconciliazione incrementale | Nessun effetto sul matching: lo stato G2 sta in `__slots__` e non viene mai letto dal matching | Suite Paper invariata e verde |

## Fase 2 — Checkpoint v3 (opt-in)

| File | Modifica | Invariante |
|---|---|---|
| `recovery/recovery_files/checkpoint_v3.py` (nuovo) | Catene con dominio e lunghezza; record RETIRE/REOPEN con payload canonico; `apply_closed_records()` condiviso online/offline; witness v3 | Serializer canonico invariato (`_canonical_payload`) |
| `recovery/recovery_files/state_bridge.py` | (a) `_project_audit()` estratto da `_restore_state` senza cambiare istruzioni né ordine dei controlli; (b) `_history` accetta i checkpoint v3: copertura dei delta, catene ricalcolate, cursore bounded senza memo globali; (c) `_restore_state_v3()` con replay completo da GENESIS per segmenti di ciclo; (d) dispatch in `record_state_checkpoint` e `begin_recovery_cycle` | Percorsi v1/v2 identici (journal byte-identici, vedi equivalenza); nessuna migrazione |
| `recovery/recovery_files/bounded_state.py` (nuovo) | `BoundedOwners`: proiezione isolata, confronto live/proiezione su working set e chiavi cambiate, scrittura del checkpoint v3, riconciliazione incrementale con le funzioni originali, fallback completi | Stesso verdetto della riconciliazione completa a ogni ciclo (differenziale) |
| `recovery/recovery_files/journal_prefix.py`, `durable_journal.py` | `BoundedJournalPrefix` (finestra, ID, seal/check/lettura di conferma invariati); `enable_bounded_prefix()`; `verified_records()` rifiutato in modalità bounded | Integrità e fail-stop su mutazioni esterne o bypass SQL |
| `recovery/recovery_files/fresh_session.py`, `recovery_coordinator.py` | Parametro `checkpoint_version` (default 2; 3 richiede `incremental_recovery=True`); `_bounded_reconciliation_health`; `SessionProgress`, `session_progress`, `paper_observation()` | Default invariato |
| `recovery/recovery_files/supervised_trial.py` | Il ciclo del trial usa `session_progress` e `paper_observation()` invece di `session_snapshot`, che serializzava tutti gli owner tre volte per ciclo | Stessi valori nell'evidenza: stesse tuple, `paper_orders_sha256` invariato |
| `history_inspection.py` | `_compact_mode()` per v1/v2/v3 | — |
| `recovery/recovery_benchmarks/benchmark_paper_qualification.py` | Uno stadio "exclusive" viene derivato solo da uno stadio inclusivo misurato | Prima un'esecuzione non strumentata riportava 0 fabbricati; la formula è invariata nel modo strumentato |

## Strumenti di ricerca (`research/ER05_FWD01_G2_BOUNDED_STATE/`)

| File | Uso |
|---|---|
| `g2_profile.py` | Finestre cProfile sul workload long_2000 |
| `g2_bench.py` | Benchmark lungo per ciclo e per finestra (blocco, checkpoint, riconciliazione, CPU, RSS, working set) |
| `g2_differential.py` | 28 traiettorie o una lunga; digest economico per ciclo; in v3 anche il verdetto legacy completo a ogni ciclo e il restore completo all'halt |
| `g2_equivalence.py` | Confronto dei witness |
| `g2_audit_contract_cost.py` | Costo del contratto "audit completo al Risk" |

## Cosa non è stato cambiato

- strategia E3B-4 e Quote Engine;
- `InventoryConfig`;
- soglie e policy Risk;
- matching Paper;
- latenze e cadenze;
- aritmetica Accounting e P&L;
- protocolli preregistrati;
- serializer canonico;
- frequenza della riconciliazione: è ancora a ogni ciclo, e nessun MATCH viene memorizzato;
- documenti congelati: nessuno modificato. I report FWD-01 restano la fotografia della fase precedente.

Non è stato introdotto Rust/C.
