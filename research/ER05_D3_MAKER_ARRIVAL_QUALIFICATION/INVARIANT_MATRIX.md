# ER05-D3 — Matrice degli invarianti

PASS = verificato da test o replay in questo lavoro. NOT_EVALUABLE = fuori dal perimetro osservabile.

| Invariante | Esito | Evidenza |
|---|---|---|
| Firme pubbliche frozen di decision cycle e closed loop (`health_inputs` ultimo) | PASS | A2 e A3 frozen; `test_public_signatures_have_no_guard_opt_out` |
| Wrapper supervisionato Recovery = delegate meno hook, clock e Health | PASS | A4 frozen; il delegate è l'entry point protetto (`test_supervised_recovery_delegates_to_guarded_entry_point_only`) |
| Builder snapshot con la chiamata frozen a 3 argomenti nel percorso legacy | PASS | A1 frozen; `test_snapshot_call_shape_and_single_coherent_tuple` |
| Una sola lettura `active_orders` nel percorso Risk | PASS | Stesso test (1 lettura); `test_snapshot_identity_and_phase_order_*` esistente |
| Seconda lettura legacy verificata prima di ogni effetto | PASS | `test_incoherent_second_read_refused_before_quote_oms_or_paper_effects` |
| Guardia sempre attiva negli entry point pubblici, con e senza Risk | PASS | `test_public_paths_are_guarded_by_default_with_and_without_risk`; il TypeError su `projected_inventory_guard` non produce effetti |
| Nessun opt-out raggiungibile dai package operativi | PASS | Scansione sorgenti in `test_supervised_recovery_delegates_to_guarded_entry_point_only` |
| Programmi protetti ER05-D2 invariati dopo Fase A e Fase B | PASS | Quattro output per regime con gli stessi SHA canonici di D2 (`results/DETERMINISM.json`) |
| Baseline storiche C/D1 riproducibili con configurazione esplicita | PASS | `baseline_reproduced` dopo entrambe le fasi |
| Modalità storica del Paper invariata (default) | PASS | Test frozen `paper_execution`; `test_historical_policy_keeps_frozen_crossed_rest_and_trade_through_fill`; D2 byte-identico |
| Modalità maker-only esplicita, validata e registrata | PASS | `test_policy_is_explicit_validated_and_historical_by_default`; header `place_arrival_policy` nelle tracce |
| PLACE maker valido accettato, BUY e SELL | PASS | `test_passive_bid_and_ask_are_accepted_and_rest` |
| PLACE incrociato o locked rifiutato, BUY e SELL, prima di ogni fill | PASS | `test_crossed_and_locked_buy_and_sell_rejected_before_any_fill` |
| Nessun fill o opportunità UNKNOWN su un ordine rifiutato | PASS | Stesso test, trade through successivi; replay: 0 fill su ordini rifiutati |
| Nessun cancel instradabile verso un ordine rifiutato | PASS | Il planner aspetta su PENDING_NEW; `submit_cancel` su REJECTED solleva |
| Timestamp uguali visibili all'arrivo; aggiornamento successivo = race, non reject | PASS | `test_equal_timestamp_visible_and_later_update_is_a_race_not_a_reject` |
| Top assente, stale o ambiguo: incertezza registrata, nulla inventato | PASS | `test_missing_stale_and_ambiguous_evidence_is_recorded_not_invented`; replay: 0 casi |
| Livello opposto più recente del top come evidenza | PASS | `test_newer_opposite_level_is_crossing_evidence_and_empty_newer_level_is_not` |
| Invarianti dello stato REJECTED del Paper | PASS | `test_rejected_paper_order_invariants` |
| Reject → OMS REJECTED, riserva liberata solo all'applicazione del report | PASS | `test_reject_lifecycle_reserves_accounting_audit_and_risk_observation` |
| Accounting invariato da un reject; audit `ORDER_REJECTED` | PASS | Stesso test |
| Risk osserva i reject dal percorso esistente; cooldown OMS | PASS | `recent_reject_timestamps_ms`, `recent_reject_cooldown`; `test_three_rejects_trigger_existing_reject_burst_veto`; replay: REJECT_BURST ai cicli 4 e 174 |
| KEEP, CANCEL, partial e cancel race validi invariati in maker-only | PASS | `test_valid_keep_cancel_partial_and_cancel_race_flows_are_unchanged`: trace identica alla modalità storica |
| Guardia proiettata attiva anche in maker-only | PASS | `test_projected_guard_stays_active_in_maker_only_runs`; replay: 0 violazioni prevenibili e 0 BID nuovi nei cicli non prevenibili |
| Nessun saldo negativo; ASK mai scoperte | PASS | Controllo capitale a ogni ciclo (`capital_checks_ok`); minimo base 0, minimo quote circa 100 USDT |
| Fill unici; Accounting = oracle indipendente | PASS | `unique_fill_ids`, oracle quote/base/fee esatti in entrambi i regimi |
| Il reject cambia stato e decisioni successive (replay stateful) | PASS | Prima divergenza fill al ciclo 3, comandi e Risk al 4; 348 cicli rieseguiti |
| Determinismo cross-process | PASS | Seed 0/12345: tutti gli output byte-identici |
| Suite globale: nessun nuovo negativo, 4 frozen risolti | PASS | `results/SUITE_COMPARISON.json` |
| Suite globale verde | FAIL | 8 negativi storici invariati (pin di ambiente frozen), non correlati |
| Superamento proiettato da movimento del mark | NOT_EVALUABLE pre-trade | Cicli 44–45 (e 203–204 a fee 0) marcati `NON_PREVENTABLE_RESTING_EXPOSURE`; rapporto realizzato ≤ 0,9 |
| Forma reale del reject MEXC, FIFO, hidden liquidity, fee del conto | NOT_EVALUABLE | Nessuna esecuzione reale; vedi `LIMITATIONS.md` |
| Recovery e resume di un run maker-only | NOT_EVALUABLE | Recovery resta in modalità storica; non qualificato |
