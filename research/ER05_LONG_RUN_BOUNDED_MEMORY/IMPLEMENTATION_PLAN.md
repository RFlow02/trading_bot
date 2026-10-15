# IMPLEMENTATION_PLAN — Fase C incrementale (dopo approvazione)

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`. Ogni passo:

1. viene approvato al gate (`CONTRACT_CHANGE_PROPOSAL.md`);
2. aggiunge prima i test;
3. si confronta con la baseline v3 secondo `BENCHMARK_PROTOCOL.md`;
4. mantiene la modalità legacy;
5. si chiude con un commit separato.

Una divergenza non spiegata ferma il piano.

## C0 — Strumenti e test di baseline (FATTO in Fase A, sola lettura)

- `lr_profile.py`, `lr_gc_experiment.py`.
- `test_long_run_characterization.py`.
- Comandi e dati grezzi fuori dal repository.

## C1 — Evidenza incrementale B2 (diagnostica V3)

| Aspetto | Contenuto |
|---|---|
| File | `recovery/recovery_files/supervised_trial.py` (`_collect_diagnostics`); `recovery/recovery_files/execution_evidence.py` (costanti di schema, verificatore V3, fold delle delta); `recovery/recovery_files/trial_evidence.py` (dichiarazione nel `TRIAL_HEADER`); `paper_execution/paper_files/paper_exchange.py` (accessor in sola lettura `unmodeled_from(start)` e un secondo tracker di ordini cambiati per l'evidenza, solo osservazione); runner (`research/run_mexc_supervised_paper.py`), con l'opzione dichiarata nel piano. |
| Interfacce | Campo `paper_orders_chain_sha256` e `paper_orders_delta_count`; schema `STARK_EXECUTION_DIAGNOSTICS_V3`; dichiarazione `execution_diagnostics: V2 \| V3 \| V2_AND_V3` nell'header. V2 resta il default. |
| Test | Fold delle delta = `orders_digest` completo a ogni ciclo (in V2_AND_V3); mutazioni: delta omessa, riordinata, catena alterata, sessione diversa, mix V2/V3; owner e journal byte-identici con V2 e con V3. |
| Complessità | Media. Circa 150–250 righe di produzione e un verificatore. |
| Beneficio atteso | Si elimina lo stadio `diag_*` misurato in Fase A (vedi `ARCHITECTURE_AUDIT.md`). Il costo diventa O(working set). |

## C2 — Retirement fisico B1 + fill B6 (checkpoint v4, journal schema 2)

| Aspetto | Contenuto |
|---|---|
| File | `durable_journal.py` (schema 2 opt-in, scrittura dell'indice nella transazione di `append`, lookup); `checkpoint_v3.py` (riuso delle primitive); nuovo `checkpoint_v4.py` (regole di eviction e reidratazione, pure); `bounded_state.py` (eviction coerente proiezione/riconciliazione, registry dei fill per ordine); `oms/oms_files/order_store.py` (`evict`/`restore` osservati); `oms/oms_files/audit_trail.py` (coda con base assoluta, rimozione delle chiavi indice); `paper_exchange.py` (eviction dei terminali settled); `fresh_session.py` (`checkpoint_version=4`, hook di reidratazione in `before_apply_feedback`); `state_bridge.py` (scrittura v4, reader v4). |
| Interfacce nuove | `checkpoint_version=4`; tabelle `order_index` e `fill_index`; payload checkpoint v4 (v3 più `index_sha256` incrementale opzionale); nessun cambiamento ai DTO OMS e Paper. |
| Test | Tutti quelli in `EQUIVALENCE_REQUIREMENTS.md` per B1: differenziale E1 contro v3 per ciclo, mutazioni, crash, `gc.get_referrers` sui ritirati, `CANCELLED → FILLED` tardivo, riuso cross-ordine di fill ID, indice incoerente. |
| Complessità | Alta. È il cuore del lavoro, circa 600–900 righe di produzione. |
| Beneficio atteso | RAM operativa O(working set). Oggetti vivi in gen2 limitati, quindi pause GC limitate. Riconciliazione e checkpoint senza strutture O(storia). |

## C3 — Replay streaming B3

| Aspetto | Contenuto |
|---|---|
| File | `state_bridge.py` (estrazione di `_history` in un `HistoryScanner` a un record alla volta, riusato da `_history` stessa per non duplicare la macchina a stati); `durable_journal.py` (iteratore `iter_records(batch)` con la stessa validazione di `read_records`); `history_inspection.py`, `fresh_session.halt` / `quarantine` (v4: snapshot del working set). |
| Test | Differenziale streaming contro replay completo su tutti i journal di test, tail incompleti, corruzioni, gap, sessione estranea; picco RAM del restart in processo nuovo indipendente dalla lunghezza della storia (1k / 5k / 9k / 100k cicli). |
| Complessità | Media-alta. |
| Beneficio atteso | Picco di halt e restart indipendente dalla storia (oggi ~1,8 GiB di picco di processo a 9000 cicli nel consolidamento). |

## C4 — Reject B6 (se approvato) e trade ID Paper (se approvato)

| Aspetto | Contenuto |
|---|---|
| File | `oms/oms_files/order_store.py` (finestra per simbolo) oppure `integration/integration_files/paper_decision_cycle.py` (snapshot windowed); `paper_exchange.py` (potatura di `_seen_trade_ids`). |
| Test | Property test E2 (già presente come caratterizzazione); burst avversariali; consumatori di `RiskInputs`. |

## C5 — GC B5

Si rimisura dopo C1–C3. Se le pause restano sopra il budget si adotta una policy del runner tra quelle descritte, con misura separata di pause, lateness, RSS e p99.

## C6 — Soak 100 000 cicli (Fase E) e qualificazione (Fase D)

Il dettaglio è in `BENCHMARK_PROTOCOL.md` ed `EQUIVALENCE_REQUIREMENTS.md`.

## Migrazione e compatibilità

- **Nessuna migrazione di dati.** Le sessioni storiche restano leggibili con i loro reader; v4 vale solo per le sessioni nuove che la dichiarano.
- **Ritorno alla baseline.** I piani esistenti (FWD_L_SAFETY_V1, E3B-4) restano v3 e V2 finché un nuovo piano non dichiara v4 e V3. La validazione di `plan.py` andrà estesa con una dichiarazione esplicita, mai implicita.
