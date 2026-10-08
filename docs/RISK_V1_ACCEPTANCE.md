# Risk Engine v1 — Acceptance Audit & Freeze

Audit documentale: **8 ottobre 2026**, Europe/Rome. Repository: **RFlow02/trading_bot**, checkout `C:/Users/flavi/Documents/Python/Progetti/trading_bot`, branch `master`.

**FROZEN WITH DOCUMENTED GAPS**

**NOT PRODUCTION READY**

Il freeze accetta Risk Engine v1, R1, R2 e R3.1–R3.6, nel percorso **Paper offline, seriale, per simbolo e in memoria**. Non certifica esecuzione live, Recovery, sicurezza operativa completa, calibrazione del fill model o redditività. Nessun lavoro Recovery viene iniziato da questo audit.

## 1. Baseline e metodo

| Elemento | Evidenza corrente |
| --- | --- |
| HEAD sorgenti auditati / HEAD iniziale | `fe4854e38d063b8a539e22a952f3ce9882187ef6` |
| Python usato per tutti i test | **3.14.7** |
| Preflight | `git status`, `git diff`, `git rev-parse HEAD`, `python --version`, `python -B run_tests.py` eseguiti prima della scrittura del documento |
| Suite completa corrente | **2647/2647, OK, 200.452 s** |
| Indice iniziale | Vuoto |
| Modifiche locali iniziali | `pair_selection/selector_files/market_universe_updated.py` e `run_tests.py`, entrambe unstaged, preesistenti e preservate byte per byte |
| Protezione iniziale | SHA-256 di **361 file tracked**, **135 file runtime** sotto `research/outputs/` e `research/state/`; zero untracked non ignorati |
| Unica modifica autorizzata | Aggiunta di questo documento; nessun source, test, fixture, configurazione o altro documento modificato |

Evidenza primaria: codice attuale e asserzioni dei test effettivamente eseguiti. Sono stati letti `AGENTS.md`, `docs/RISK_ENGINE_V1_SPEC.md`, `docs/RISK_R3_DECOMPOSITION.md` e `docs/OMS_PAPER_V1_ACCEPTANCE.md`. La specifica descrive il contratto previsto, non è prova autonoma di implementazione. Il suo stato storico READY FOR IMPLEMENTATION non è stato riscritto.

La roadmap `docs/roadmap/Stark_Project_Roadmap_v0.5_PRODUCTION.pdf` è accessibile: 16 pagine, contenuto estratto in sola lettura; consultati anche i rendering delle pagine 8, 9 e 13. I riferimenti rilevanti sono §5C, pagina 7, Realism Ladder; §5D, pagina 8, Risk; §5E, pagina 9, Recovery; §8, pagina 13, production gate. Questi sono obiettivi futuri più ampi del freeze tecnico qui accettato.

Review svolta: lettura di `risk/risk_files/`, contratti e test `risk/risk_tests/`, adapter/Gate/sessione `integration/integration_files/risk_*.py`, orchestratori Paper, `capital_cycle_snapshot.py`, test Integration Risk e `oms/oms_files/place_gate.py` / `oms_engine.py`. Controllate le affermazioni della matrice contro sorgenti, asserzioni, raccolta del runner e risultati correnti. Nessun test nuovo è stato scritto per questo task.

## 2. Milestone verificati nella storia Git

Ogni SHA è un oggetto commit realmente presente. È stata verificata l'ancestry di ogni milestone rispetto al successivo, nell'ordine seguente, fino all'HEAD auditato. La tabella non presume che siano tutti commit adiacenti: fra R2 e R3.1 esiste anche il freeze della decomposizione R3.

| Milestone | SHA verificato | Componente | Capacità introdotta |
| --- | --- | --- | --- |
| R1 | `248077b0ea41b5bc8af37158b9f42ec16bfae1df` | `risk/risk_files/` | Core puro: DTO, letture, regole, configurazione, evaluator, latch, decisione di errore |
| R1 hardening | `7650b19cb3d03f610cfb9621f1efa155427cbf33` | `risk/risk_files/risk_config.py` | Manual kill non disabilitabile; reject burst enabled richiede count almeno uno |
| R2 | `0af7e9579e33e5370f487138e8f3ef0d5c41be7e` | `oms/oms_files/place_gate.py`, `oms_engine.py` | Gate PLACE per lato additivo, precedente all'allocazione del budget |
| R3.1 | `0dcca624b846aba56fe961dd8cf0c36bf51178f5` | `integration/integration_files/risk_market_inputs.py` | Reading mercato e mark con provenienza dei clock |
| R3.2 | `9d61ce26e9e7590f5fe7750d500d834d50340a6f` | `integration/integration_files/risk_accounting_inputs.py` | Total inventory, P&L e equity; baseline esplicite |
| R3.3 | `716b28e27daf77cde26b20e1d6d4803bda292a4f` | `integration/integration_files/risk_order_inputs.py` | Count/notional/reject/pending; età CANCEL dall'audit |
| R3.4 | `69a40fdbb3d6e8f7ef047b5f1043e6787f44e137` | `integration/integration_files/risk_inputs_builder.py` | Proposte normalizzate, Health NOT_WIRED, composizione completa RiskInputs |
| R3.5 | `36d3a52b2a73a54796992f905d20e611452c4c1d` | `integration/integration_files/risk_gate.py` | RiskDecision → book effettivo/PlaceGate → una preparazione OMS; fail-closed |
| R3.6 | `fe4854e38d063b8a539e22a952f3ce9882187ef6` | Sessione Risk, capital snapshot e orchestratori Paper | Closed loop, carry funzionale latch/baseline, diagnostica e fail-stop |

Questo audit produce un solo commit documentale, `docs(risk): freeze Risk Engine v1 with documented gaps`. La sua SHA è nel report di consegna: il documento registra l'HEAD del codice verificato, evitando un riferimento autoreferenziale al proprio commit. Nessun push.

## 3. Scope accettato

### R1: core Risk puro

`RiskInputs` e `RiskDecision` sono value object frozen, senza dipendenze da OMS o Integration. `Reading` distingue AVAILABLE/UNAVAILABLE; per le età `AgeReading.available(None)` significa nessun ordine, mentre zero significa età osservata nulla. Health ha tre stati OK/BAD/UNAVAILABLE. Gli esiti delle regole sono PASS/FAIL/NOT_EVALUABLE/DISABLED: NOT_EVALUABLE non è PASS.

Il catalogo contiene **22 regole**, valutate senza short-circuit. `RiskConfig` richiede abilitazioni esplicite e soglie quando enabled; `_UNSET` segnala omissione, non è una soglia numerica. Zero e None restano distinti. Manual kill deve essere enabled; reject count enabled deve essere almeno uno. L'evaluator aggrega severità e lati, ordina i reason code e restituisce `next_latch`. `synthesize_error_decision` produce HARD_STOP senza regredire un latch già avanzato.

### R2: PlaceGate OMS

Il gate opzionale blocca solo nuovi PLACE READY sui lati indicati, con `risk_veto:<REASON>`, prima del cooldown e della selezione dei candidati per l'allocazione capitale. Nessuna reservation o consumo ID per un PLACE vietato. CANCEL, KEEP/WAIT e il CANCEL di REPLACE mantengono le primitive OMS esistenti. `place_gate=None` conserva il comportamento legacy; OMS non importa Risk.

### R3.1–R3.4: adapter e composizione

Market usa ricevute locali di MarketState per le età interne e costruisce il mid Decimal solo con book valido. Accounting espone inventory **totale**, realized P&L cumulativo già comprensivo di fee ed equity canonica `quote + base * mark`. OMS/Audit usa tuple esplicite di attivi, reject e audit; PENDING_NEW deriva da created_at, cancel_pending dal COMMAND_PREPARED CANCEL compatibile più recente. Il builder costruisce il mark una volta e lo passa identico a posizione e sessione.

DesiredOrderSet fornisce il **massimo notional di un singolo ordine per lato**, non la somma. Book presente e vuoto: due zeri noti. Book assente: UNAVAILABLE(QUOTE_UNAVAILABLE). Il builder completo ha parametri keyword-only tutti obbligatori, compresi latch, controllo e baseline. `stream_health`, `reconciliation`, `exchange_clock_skew` sono sempre UNAVAILABLE(NOT_WIRED) nel wiring ordinario. Gli adapter non eseguono policy o I/O.

### R3.5: enforcement

ALLOW conserva il book e non aggiunge gate. DEGRADE conserva prezzi/quantità e vieta un lato; VETO_NEW_ORDERS vieta entrambi senza automaticamente svuotare il book. `cancel_resting` e HARD_STOP/cancel_all costruiscono il book effettivo vuoto e usano CANCEL/WAIT OMS. Il Gate conserva la decisione completa nel risultato Integration. Errori inattesi nelle tre fasi pure producono HARD_STOP sintetico; la preparazione OMS è fuori dal catch Risk, senza retry.

### R3.6: integrazione Paper funzionale

La modalità Risk richiede **RiskSessionState e ControlInputs espliciti**. Avvio con config, latch iniziale e baseline; il closed loop sostituisce solo il latch con l'esatto `RiskDecision.next_latch`. Simulation porta avanti accounting, fill IDs e sessione restituiti. Un piano parzialmente configurato viene rifiutato prima dello scheduling. Capital e Risk usano la stessa tupla acquisita di active_orders prima della preparazione OMS. Tutti i PreparedCommand prodotti vengono instradati; feedback applica risposte OMS e aggiorna Accounting, senza seconda valutazione Risk.

## 4. Architettura verificata e confini

```mermaid
flowchart TD
    S[Market / Accounting / OMS snapshots] --> C[Preflight e Capital: active_orders condivisi]
    C --> Q[QuoteEngine e normalizer]
    Q --> D[DesiredOrderSet del ciclo]
    D --> I[Adapter R3.1-R3.4: RiskInputs completo]
    S --> I
    C --> K[Manual kill o latch non NORMAL: skip QuoteEngine]
    K --> N[Desired assente: QUOTE_UNAVAILABLE]
    N --> I
    I --> R[evaluate_risk: RiskDecision e next_latch]
    R --> G[RiskGate: book effettivo e PlaceGate]
    G --> O[OMS: diff / plan / prepare]
    O --> P[Paper: routing / eventi / risposte]
    P --> F[Feedback: OMS lifecycle e Accounting]
    F --> T[Ciclo successivo: Accounting / fill IDs / sessione]
    R --> T
    T --> S
```

Il QuoteEngine produce DesiredOrderSet **prima** della composizione completa di RiskInputs nel percorso ordinario. Il ramo kill/latch salta quoting e normalizzazione, ma passa dagli stessi adapter, RiskGate e OMS. Un HARD_STOP rilevato dalle regole dopo quoting percorre la sequenza ordinaria e poi richiede cancellazione.

Risk è indipendente da OMS/Integration; OMS non importa Risk; Integration coordina i layer. QuoteEngine non riceve né riscrive la decisione Risk. Il Gate non muta direttamente store, audit o generator. L'ordine è dimostrato da `TG::test_normal_flow_calls_build_evaluate_gate_and_oms_once_in_order` e `TL::test_normal_cycle_prepares_routes_acks_and_carries_exact_next_latch`.

Il percorso **legacy senza Risk resta pubblico e supportato**: sessione e controllo entrambi None fanno usare l'OMS legacy. Le API raw OMS mantengono PlaceGate opzionale. L'invariante di non-bypass della specifica si applica al percorso orchestrato **Risk-enabled**, non è una protezione obbligatoria su ogni API OMS o contro un caller che aggira deliberatamente le API. I test `TG::test_result_preserves_full_decision_and_oms_result_without_command_filtering` e `TP::test_no_oms_production_file_imports_risk` verificano i confini attuali.

La decisione completa vive in `RiskOmsCycleResult`, correlata con OMS tramite decision_id. AuditTrail registra piani, comandi e lifecycle OMS, incluso il reason del veto; **non è un journal persistente della RiskDecision completa**. L'indicazione di audit nella specifica non viene usata per attribuire al runtime questa capacità non implementata.

## 5. Indice delle fonti e dei test

I prefissi seguenti risolvono i riferimenti della matrice e del testo. `prefisso::test_nome` identifica un test reale in quel file, anche quando è un metodo TestCase; non è un nome inventato di suite.

| Prefisso sorgente | File |
| --- | --- |
| RM | `risk/risk_files/risk_models.py` |
| RC | `risk/risk_files/risk_config.py` |
| RE | `risk/risk_files/risk_engine.py` |
| RR | `risk/risk_files/risk_rules.py` |
| PG | `oms/oms_files/place_gate.py` |
| OE | `oms/oms_files/oms_engine.py` |
| MA | `integration/integration_files/risk_market_inputs.py` |
| AA | `integration/integration_files/risk_accounting_inputs.py` |
| OA | `integration/integration_files/risk_order_inputs.py` |
| IB | `integration/integration_files/risk_inputs_builder.py` |
| RG | `integration/integration_files/risk_gate.py` |
| RS | `integration/integration_files/risk_session_state.py` |
| CS | `integration/integration_files/capital_cycle_snapshot.py` |
| PD | `integration/integration_files/paper_decision_cycle.py` |
| CL | `integration/integration_files/paper_closed_loop.py` |
| SR | `integration/integration_files/paper_simulation_runner.py` |

| Prefisso test | File |
| --- | --- |
| TU | `risk/risk_tests/test_risk_purity.py` |
| TC | `risk/risk_tests/test_risk_config.py` |
| TM | `risk/risk_tests/test_risk_models.py` |
| TE | `risk/risk_tests/test_risk_engine.py` |
| TR | `risk/risk_tests/test_risk_rules.py` |
| TP | `oms/oms_tests/test_place_gate.py` |
| TA | `integration/integration_tests/test_risk_accounting_inputs.py` |
| TO | `integration/integration_tests/test_risk_order_inputs.py` |
| TB | `integration/integration_tests/test_risk_inputs_builder.py` |
| TG | `integration/integration_tests/test_risk_gate.py` |
| TS | `integration/integration_tests/test_risk_session_state.py` |
| TK | `integration/integration_tests/test_risk_capital_snapshot.py` |
| TL | `integration/integration_tests/test_risk_paper_closed_loop.py` |
| TV | `integration/integration_tests/test_risk_paper_simulation.py` |
| TF | `integration/integration_tests/test_risk_paper_failures.py` |

## 6. Acceptance matrix

COVERED significa che il requisito delimitato è implementato ed è verificato dal test nominato, eseguito con esito verde in questa run. Non significa prova per ogni input, restart o venue. PARTIALLY COVERED indica una parte verificata e un limite operativo aperto; NOT COVERED indica una capacità assente; OUT OF SCOPE delimita questo freeze. Le colonne fonte/test rimandano ai file precisi di §5.

| Requisito | Stato | Sorgente | Test | Limite |
| --- | --- | --- | --- | --- |
| Purezza del core Risk | COVERED | RM, RC, RR, RE | `TU::test_production_imports_and_calls_are_pure`; `TU::test_no_module_level_mutable_runtime_state` | Guard AST e lettura del codice; nessuna certificazione di codice arbitrario aggiunto dal caller |
| RiskConfig senza soglie numeriche implicite | COVERED | RC | `TC::test_no_numeric_threshold_defaults`; `TC::test_enabled_requires_threshold_not_absence_or_none` | Le fixture forniscono valori espliciti, non policy live calibrate |
| Validazione degli input | COVERED | RM, IB | `TM::test_group_type_validation`; `TM::test_market_value_types_ages_and_optional_age_misuse`; `TB::test_structural_validation_precedes_adapter_work` | DTO/shape/symbol; non prova di verità esterna |
| Reading AVAILABLE/UNAVAILABLE e tri-state delle età | COVERED | RM, RR | `TM::test_available_none_requires_explicit_optional_age`; `TR::test_pending_none_zero_and_unavailable_are_distinct` | Health ha tre stati; SignalStatus ne ha due; nessuna conversione unknown → zero/False |
| Evaluazione deterministica | COVERED | RE, RR | `TE::test_inputs_and_config_unchanged_and_decision_exactly_repeatable`; `TE::test_risk_does_not_depend_on_ambient_decimal_context` | Stessi input/config, non dati live diversi |
| Precedenza severità e unione lati | COVERED | RE | `TE::test_independent_bid_ask_degrades_become_veto`; `TE::test_hard_stop_dominates_veto_and_preserves_every_reason` | ALLOW < DEGRADE < VETO_NEW_ORDERS < HARD_STOP |
| Catalogo e reason codes stabili | COVERED | RR, RE | `TE::test_golden_catalogue`; `TE::test_multiple_same_severity_reasons_follow_catalogue` | Catalogo ordinato append-only; diagnostica non è una timeline operativa persistente |
| Manual kill | COVERED | RC, RE, PD | `TC::test_manual_kill_switch_cannot_be_disabled`; `TL::test_manual_kill_then_false_control_cannot_restart_and_drains_without_health_ok` | Funziona in Paper con sessione esplicita; G01/G03 restano |
| Blocco PLACE per lato e precedente al capitale | COVERED | PG, OE, RG | `TG::test_degrade_bid_waits_while_ask_place_is_prepared`; `TG::test_degrade_ask_waits_while_bid_place_is_prepared`; `TP::test_blocked_place_does_not_enter_capital_allocation` | DEGRADE vieta un lato; VETO vieta entrambi, senza resize |
| HARD_STOP con cancel-all | COVERED | RE, RG, PD | `TG::test_hard_stop_cancels_resting_orders_and_preserves_next_latch`; `TL::test_real_equity_drawdown_triggers_hard_stop_without_resetting_equity` | Protocollo in memoria, non cancellazione immediata di in-flight |
| Latch funzionale fra cicli della stessa sessione | COVERED | RE, CL, SR | `TL::test_manual_kill_then_false_control_cannot_restart_and_drains_without_health_ok`; `TV::test_simulation_carries_partial_fill_accounting_fixed_baselines_and_final_drained_latch` | Nessun reset automatico in-session; restart safety assente |
| Cancel-all indipendente dal quoting | COVERED | PD, RG | `TL::test_manual_kill_then_false_control_cannot_restart_and_drains_without_health_ok`; `TG::test_none_with_manual_kill_evaluates_once_and_calls_oms_once_for_cancel` | Preflight/capital snapshot devono comunque essere validi |
| PENDING_NEW attende ACK, senza cancel inventato | COVERED | OE, RG, PD | `TL::test_pending_new_waits_during_kill_then_cancels_only_after_paper_ack`; `TG::test_hard_stop_does_not_fake_cancel_for_pending_new` | È coverage del WAIT e del successivo cancel, non chiusura di G03 |
| Età cancel_pending con provenienza AuditTrail | COVERED | OA | `TO::test_fill_after_cancel_updates_order_timestamp_but_not_cancel_age`; `TO::test_one_missing_provenance_makes_whole_cancel_age_unavailable`; `TO::test_real_cancel_reject_retry_uses_new_command_prepared_entry` | Mai fallback a updated_at; audit assente/tronco → NO_CANCEL_PROVENANCE |
| Snapshot unico Risk/Capital | COVERED | PD, CS, IB | `TK::test_snapshot_identity_and_phase_order_for_open_partial_cancel_pending_and_empty`; `TK::test_explicit_empty_snapshot_never_reads_nonempty_store` | Identità della tupla in un owner seriale; non atomicità distribuita |
| Equity e P&L Decimal | COVERED | AA, RR | `TA::test_equity_matches_fraction_oracle_for_representative_decimals`; `TA::test_fees_paid_quote_does_not_change_any_adapter_output_or_subtract_again` | Prodotto/somma equity esatti sui valori Decimal ricevuti; mid finito, non prezzo di liquidazione |
| Baseline sessione fisse | COVERED | RS, CL, SR | `TS::test_session_is_frozen_and_replace_changes_only_explicit_latch`; `TL::test_unavailable_startup_equity_baseline_is_not_remeasured_with_later_valid_mark` | Baseline UNAVAILABLE resta tale; le policy determinano il blocco |
| Paper fill → Accounting → Risk successivo | COVERED | CL, SR, AA | `TL::test_partial_fill_updates_next_risk_position_without_resetting_baselines`; `TL::test_real_accounting_loss_triggers_hard_stop_against_initial_realized_baseline` | Fill/P&L sintetici con assunzioni Paper |
| Fail-closed Risk nelle tre fasi pure | COVERED | RG, RE | `TF::test_risk_construction_failure_is_safe_diagnostic_hard_stop`; `TF::test_risk_evaluation_failure_is_safe_diagnostic_hard_stop`; `TF::test_risk_translation_failure_is_safe_diagnostic_hard_stop_without_translator_retry` | Exception soltanto; sintesi/mapping guasti propagano, non falsa garanzia di successo |
| Fail-stop Paper dopo ingresso OMS | COVERED | RG, PD, CL, SR | `TF::test_real_oms_mutation_error_invalidates_paper_preserving_original_and_no_retry`; `TF::test_real_oms_mutation_keyboardinterrupt_invalidates_paper_and_no_retry`; `TF::test_real_oms_mutation_systemexit_invalidates_paper_and_no_retry` | Errori originali e stato parziale conservati; nessun rollback |
| Determinismo multi-ciclo | COVERED | CL, SR | `TV::test_identical_simulations_match_complete_results_oms_audit_and_input_values_remain_unchanged` | Due runtime nuovi con stessi input; seed verdi non equivalgono da soli a confronto cross-process di ogni payload |
| Compatibilità legacy | COVERED | OE, PD, CL, SR | `TP::test_cycle_none_has_identical_plans_commands_store_audit_and_client_ids`; `TL::test_legacy_path_uses_legacy_oms_and_preserves_paper_accounting_values`; `TV::test_legacy_simulation_matches_risk_allow_paper_and_accounting_without_hidden_control` | Risk resta esplicito/opzionale; consumer Research Risk-enabled da adeguare se usano quote_decision direttamente |
| Diagnostica risk_error | COVERED | RG | `TF::test_risk_evaluation_failure_is_safe_diagnostic_hard_stop`; `TF::test_result_construction_backwards_compatibility_defaults_risk_error_to_none` | Fase/tipo ASCII limitato, senza messaggio/traceback; non osservabilità completa |
| Health signals autorevoli | NOT COVERED | IB | `TB::test_all_three_signals_are_unavailable_with_exact_not_wired_cause` verifica il limite | Tre segnali NOT_WIRED; nessun OK inferito |
| Reconciliation autorevole | NOT COVERED | IB, RE | `TL::test_safe_restart_uses_health_ok_only_in_isolated_pure_risk_input` verifica solo protocollo puro | Segnale OK isolato nel test; nessun provider Recovery nell'orchestrazione |
| Persistenza e riavvio sicuro | NOT COVERED | RS, CL, SR; OMS/Paper acceptance §17–21 | Nessun crash/restart test di Recovery implementato | G01, latch, baseline, dedup e ownership non reidratati |
| Freschezza operativa dello snapshot, G10 | PARTIALLY COVERED | MA, PD | `TL::test_reused_market_snapshot_keeps_internal_ages_and_leaves_g10_open`; `TB::test_market_and_order_ages_use_separate_clock_domains` | Età interne corrette; riuso dello snapshot non rilevato automaticamente rispetto al ciclo |
| Live readiness | OUT OF SCOPE | Nessun adapter live Risk in questo percorso; roadmap §8 | Nessuna verifica live in questa run | Freeze Paper non autorizza capitale o production |
| VETO senza pull distinto da cancel_resting | COVERED | RR, RG | `TL::test_veto_without_pull_keeps_funded_orders_and_is_not_cancel_all`; `TG::test_cancel_resting_cancels_open_and_partial_orders_on_both_sides` | CANCEL del normale diff strategico resta consentito |
| Nessun filtro CANCEL downstream | COVERED | PD, RG | `TG::test_result_preserves_full_decision_and_oms_result_without_command_filtering`; `TL::test_manual_kill_then_false_control_cannot_restart_and_drains_without_health_ok` | Routing può fallire parzialmente e invalida Paper |
| Quote assente distinto da no-quote legittimo | COVERED | IB, RG, PD | `TF::test_quote_exception_without_risk_cancel_preserves_original_error_and_no_oms`; `TF::test_legitimate_no_quote_is_present_empty_book_with_known_zero_proposals` | Dopo cancel riuscito il quote_error originale non è nel risultato |

## 7. Evidenze di test correnti e storiche

Tutti i comandi correnti sono stati eseguiti sul checkout originale auditato, con `python -B`; pytest usa `-p no:cacheprovider`. Log e inventari sono esterni al repository, nel workspace del task. Nessun test/fixture/source è stato modificato. Tutte le esecuzioni elencate hanno exit code zero, senza skipped/xfail introdotti.

| Verifica corrente del 2026-10-08 | Test passati | Subtest passati | Tempo / dettaglio |
| --- | --- | --- | --- |
| Preflight / suite completa, `python -B run_tests.py` | **2647** | Non aggiunti al conteggio unittest | **200.452 s, OK**, prima della scrittura |
| Risk, `risk/risk_tests` | **217** | **76** | 0.31 s |
| R3.1–R3.5, cinque moduli adapter/builder/Gate | **266** | **511** | 0.49 s |
| R3.6, cinque nuovi moduli del milestone | **63** | Nessun conteggio separato pytest | 0.46 s |
| Integration Risk, tutti i dieci `test_risk_*.py` | **329** | **511** | 0.80 s; comprende 266 + 63 |
| R2 PlaceGate, `oms/oms_tests/test_place_gate.py` | **32** | **32** | 0.10 s |
| Risk + tutti gli Integration Risk, processo fresco seed **0** | **546** | **587** | 1.12 s; 217 + 329 |
| Risk + tutti gli Integration Risk, processo fresco seed **12345** | **546** | **587** | 1.07 s |

I conteggi sono sovrapposti: non vanno sommati come nuovi test. I 587 subtest sono 76 + 511, non altri 587 metodi/funzioni nel totale 2647.

R3.6 è stato eseguito come gruppo esplicito di cinque file. La raccolta effettiva verifica **8** funzioni in `test_risk_session_state.py`, **6** in `test_risk_capital_snapshot.py`, **15** closed loop in `test_risk_paper_closed_loop.py`, **14** simulation in `test_risk_paper_simulation.py`, **20** failure/fail-stop in `test_risk_paper_failures.py`: totale **63**. Pertanto closed loop + simulation sono 29 test realmente eseguiti, i fail-stop/failure 20, snapshot Risk/Capital 6; non sono run individuali addizionali.

I cinque moduli R3.1–R3.5 selezionati sono `integration/integration_tests/test_risk_market_inputs.py`, `test_risk_accounting_inputs.py`, `test_risk_order_inputs.py`, `test_risk_inputs_builder.py`, `test_risk_gate.py`. Le run Integration Risk e hashseed hanno selezionato tutti i `test_risk_*.py` tramite `pathlib.Path(...).glob(...)`, ordinati, senza affidarsi all'espansione dei wildcard PowerShell. Per ciascun seed la variabile PYTHONHASHSEED è stata impostata prima dell'avvio di un nuovo interprete Python. Entrambe le run hanno eseguito Risk e Integration Risk insieme.

`run_tests.py::load_tests` carica TestCase e, nei moduli senza wrapper TestCase, aggiunge ogni funzione locale `test_*` come `unittest.FunctionTestCase`; esclude le funzioni importate tramite controllo `__module__`. È stata ispezionata la suite effettivamente costruita: **2647 test**, con corrispondenza uno-a-uno fra le 63 funzioni R3.6 dei sorgenti e i FunctionTestCase presenti. Il risultato completo non è un conteggio AST di sole funzioni e non omette i test pytest-style.

La suite completa corrente è anche la baseline finale di esecuzione: il task cambia soltanto Markdown. Il controllo finale degli hash verifica gli stessi byte di tutti i sorgenti/test/config/fixture usati dalla run verde, incluse le due modifiche locali. Non si attribuisce una seconda esecuzione completa successiva alla scrittura quando non è stata svolta.

### Evidenza storica Codex R3.6, separata dalla run corrente

`docs/RISK_R3_DECOMPOSITION.md`, sezione R3.6, riporta baseline precedente **2584**, **63** nuovi test, suite finale **2647**, 151.918 s, e due run seed **415 test + 133 subtest** ciascuna. Queste ultime selezionavano Risk, R3.5, nuovi R3.6 e 70 test legacy/provenance; non erano tutti i 546 Risk/Integration Risk selezionati oggi. La differenza dei conteggi non indica una regressione. Sono evidenze storiche riportate da Codex, non sostituiscono la baseline e i seed eseguiti in questo audit.

Non è stato fornito a questa run un report verificabile di un altro reviewer indipendente. Non gli vengono attribuiti risultati o una suite completa. La review corrente è la lettura e verifica documentale descritta in §1; i test forniscono evidenza eseguibile distinta dalla review.

### Verifiche non eseguite

Nessuna nuova run live/network, nessun crash/restart Recovery, long-run live o calibrazione economica: capacità fuori scope o non implementate. Il runner completo esclude intenzionalmente i cinque script opt-in `test_ccxt_stream.py`, `test_multi_stream.py`, `test_live_observer.py`, `test_live_multi_profile.py`, `test_live_market_universe.py`. Nessuna loro esecuzione è dichiarata. Nessun nuovo confronto serializzato completo fra due processi seed: il determinismo multi-ciclo è verificato dalle asserzioni complete fra runtime indipendenti nel test TV, eseguite in ciascun seed.

## 8. Invarianti congelati e loro dominio

1. Nel ciclo ordinario Risk-enabled che completa build/evaluation/translation, **una valutazione Risk e una chiamata OMS**, nell'ordine Quote → Desired → RiskInputs → Risk → Gate → OMS. Se la costruzione fallisce, evaluate_risk non è chiamato: si sintetizza il HARD_STOP. Se il book manca e Risk non richiede cancel, c'è una valutazione ma **zero chiamate OMS**. Preflight fallito, interrupt pre-OMS e sintesi/mapping falliti non completano un ciclo ordinario. Non si generalizza il conteggio di successo a queste uscite.
2. PlaceGate blocca PLACE READY **prima dell'allocazione capitale** e della preparazione/reservation; non azzera artificialmente il budget e non elimina comandi già preparati.
3. CANCEL non viene filtrato a valle. Ogni PreparedCommand del risultato OMS viene passato al routing una volta nel ciclo completato. Un errore durante routing può lasciare effetti parziali: nessuna garanzia exactly-once esterna.
4. HARD_STOP non inventa CANCEL/ACK per PENDING_NEW. Il planner produce WAIT finché non conosce l'ACK; il ciclo successivo può cancellare. Cancel già pendente resta attivo/reservato e non viene duplicato.
5. `RiskLatch_t → next_latch → RiskLatch_t+1` è funzionale. Nessun reset in-session; controllo manuale tornato False e regole tornate PASS non riabilitano quoting. Un caller può deliberatamente avviare una nuova sessione: ciò non equivale a restart sicuro.
6. Config e baseline realized/equity iniziali mantengono identità durante carry, anche dopo fill e variazioni del mark. Equity corrente cambia con Accounting/mark; la baseline non viene ricalcolata.
7. Risk e capitale condividono la stessa acquisizione logica e identità della tupla active_orders prima della preparazione. Le letture successive del diff OMS appartengono all'esecuzione, non ricostruiscono lo snapshot di input. Nessuna atomicità multi-owner è implicata.
8. Nessun confronto fra il clock MarketState ed evaluated_at_ms senza bridge autorevole. Età mercato interne; latch/reject/pending nel clock locale Risk/OMS; Paper exchange clock separato. G10 rimane aperto.
9. Errori OMS non causano nuova evaluation, sintesi Risk o retry OMS. Paper è invalidato dopo ingresso nella preparazione o effetti downstream; lo stato parziale non viene rollbackato.
10. Exception inattese di costruzione/evaluation/translation producono `RISK_EVALUATION_ERROR`, HARD_STOP sintetico e cancel-all se sintesi/mapping possono completare. KeyboardInterrupt/SystemExit pre-OMS non vengono convertiti in successo o error decision.
11. QuoteEngine/normalizer fallito → desired None e QUOTE_UNAVAILABLE; no-quote legittimo → DesiredOrderSet presente e vuoto, proposte zero. Soltanto una cancellazione richiesta da Risk consente di trasformare il primo in un book effettivo vuoto.

Le asserzioni puntuali della matrice e `TG::test_normal_flow_calls_build_evaluate_gate_and_oms_once_in_order` delimitano questi invarianti. Non sono garanzie transazionali, di persistenza o di esecuzione venue.

## 9. Evidenza Paper reale a sette cicli

Test: `TV::test_simulation_carries_partial_fill_accounting_fixed_baselines_and_final_drained_latch`. Esegue i componenti reali Paper/OMS/Accounting/Risk con fixture sintetiche esplicite. La funzione `plan` fornisce manual kill al quarto step e controllo False negli step successivi. La tabella riporta le sequenze **asserite** dal test, con numerazione umana 1–7:

| Ciclo | RiskAction | next_latch.phase | Comandi preparati | Numero routed |
| --- | --- | --- | --- | --- |
| 1 | ALLOW | NORMAL | PLACE | 1 |
| 2 | ALLOW | NORMAL | CANCEL | 1 |
| 3 | ALLOW | NORMAL | PLACE | 1 |
| 4, manual kill | HARD_STOP | HARD_STOP_CANCELLING | CANCEL | 1 |
| 5, controllo False | HARD_STOP | HARD_STOP_CANCELLING | Nessuno | 0 |
| 6, controllo False | HARD_STOP | HARD_STOP_DRAINED | Nessuno | 0 |
| 7, controllo False | HARD_STOP | HARD_STOP_DRAINED | Nessuno | 0 |

Il test asserisce il risultato finale: base **Decimal("0.4")**, quote **Decimal("959.976016")**, average cost **Decimal("100.05996")**, realized P&L **0**, fee quote **Decimal("0.039984")**, **un fill ID processato**. Non si attribuisce al test un'asserzione su un particolare identificatore fill, su un prezzo fill o su tutti i singoli payload di feedback.

Il test complementare `TL::test_partial_fill_updates_next_risk_position_without_resetting_baselines` asserisce realmente stato ordine PARTIAL dopo il fill, gli stessi valori contabili e inventory 0.4 / 959.976016 negli input Risk del ciclo successivo. Le baseline restano iniziali. Questo supporta l'interpretazione della sequenza come fill parziale → Accounting aggiornato → Risk successivo.

Nel test a sette cicli, ogni input latch è identico al latch precedente; ogni prossimo latch è identico a quello della RiskDecision; config e baseline mantengono identità iniziale. La sessione finale è l'esatta next_risk_session dell'ultimo step, fase DRAINED, trigger locale **5006**, last evaluation **5012**, reason contiene **RECONCILIATION_UNAVAILABLE**. Store senza attivi e Paper non failed sono asseriti. Non c'è ripresa automatica dopo kill False.

Questo è un test tecnico del closed loop, **non una validazione di execution su un exchange reale**. Paper usa le proprie assunzioni di queue/flow, maker fee, arrivo/ACK e cancel latency. Il modello L1 non dimostra fill probability, posizione FIFO reale o edge netto. `TL::test_safe_restart_uses_health_ok_only_in_isolated_pure_risk_input` passa un OK sintetico solo a input Risk isolati; non dimostra reconciliation nel loop Paper.

## 10. Failure boundaries verificati

### Risk error prima dell'OMS

Il catch di `run_risk_oms_cycle` comprende **Exception**, nelle fasi construction, evaluation e translation. Produce una decisione sintetica HARD_STOP, `RISK_EVALUATION_ERROR`, entrambi i lati bloccati, cancel_all e evaluation vuota. `risk_inputs` è None soltanto se la costruzione non è riuscita; dopo evaluation/translation failure resta disponibile.

`risk_error` contiene fase e nome del tipo eccezione ASCII filtrato, massimo 80 caratteri per il tipo; non contiene messaggio, traceback o dati sensibili. I tre test TF di fault injection verificano decisione, fase, tipo, assenza dei dettagli sensibili artificiali, sintesi singola, CANCEL reali e latch restituito. Il traduttore guasto non è ritentato; viene usata una mappatura minima della decisione sintetica. Se sintesi/mapping falliscono, l'errore originale di quella fase propaga senza OMS. BaseException pre-OMS propaga senza sintesi: `TF::test_risk_base_exceptions_before_oms_remain_pure_and_recoverable` e `TF::test_synthesis_and_emergency_mapping_failure_propagate_without_paper_side_effects`.

### Errore dopo ingresso nella preparazione OMS

`oms_preparation_boundary` annota **l'eccezione originale** con `oms_preparation_started=True` e la rilancia. Il boundary comprende chiamata OMS e costruzione del suo risultato Risk. Paper invalida la run; mantiene identità/tipo/args dell'errore, senza retry, seconda evaluation o decisione sintetica Risk. I test TF OMS error/KeyboardInterrupt/SystemExit verificano il PENDING_NEW già preparato, ID consumato e audit parziale; la nuova prosecuzione viene rifiutata. Non si inventa un rollback.

Routing, carry sessione, advance, feedback Accounting e costruzione risultati dopo effetti hanno analoghi confini fail-stop: `TF::test_later_routing_error_preserves_real_prepared_and_partially_routed_state`, `TF::test_advance_failure_after_decision_invalidates_and_propagates_without_feedback_retry`, `TF::test_accounting_feedback_failure_after_real_oms_ack_invalidates_original_runtime`, `TF::test_session_carry_failure_after_decision_is_fail_stop_without_feedback_or_reset` e `TV::test_final_result_failure_after_completed_steps_invalidates_runtime_and_preserves_original`.

La chiamata diretta al decision cycle mantiene errori puri pre-OMS recoverable. Il closed loop può avere già accettato il clock locale; simulation invalida anche failure pre-OMS avvenute durante esecuzione dopo scheduling. Preflight dell'intero piano resta puro. Questa distinzione evita di attribuire rollback o atomicità ai wrapper.

### Errore QuoteEngine o normalizer

Nel percorso Risk-enabled una Exception di quoting/normalizzazione viene conservata localmente; desired resta None. Risk valuta questi input e il ciclo procede con book effettivo vuoto soltanto se richiede cancel_all/cancel_resting. Senza tale richiesta, `DesiredOrdersUnavailableError` è emesso fuori dal catch Risk e Paper rilancia l'**errore di quoting originale**, senza OMS: test TF quote/normalization failure e no-OMS.

Con CANCEL riuscito, TF quote/normalization pull verificano cancellazione reale, desired None e `risk_error is None`: un errore quote non viene falsamente chiamato errore Risk. **Il quote_error originale non è preservato nel risultato completato**; in caso di normalizzazione fallita può restare QuoteDecision, mentre desired è None. Il caso no-quote legittimo resta invece presente/vuoto. KeyboardInterrupt/SystemExit del quoting diretto si propagano prima del Risk e non invalidano Paper nella chiamata diretta. Nessuna garanzia transazionale o exactly-once viene dedotta da questi test.

## 11. Gap aperti e rischi residui

I gap G01–G10 conservano gli ID e la classificazione storica di `docs/OMS_PAPER_V1_ACCEPTANCE.md` §26. Le mitigazioni successive Risk vengono esplicitate, senza riscrivere il precedente documento o dichiarare chiuso il problema più ampio.

| ID | Problema | Stato attuale | Impatto | Fase proprietaria |
| --- | --- | --- | --- | --- |
| G01 | Stato non persistente | OrderStore, AuditTrail, generator, fill dedup, Accounting, Paper, RiskLatch e baseline in memoria; nessun rehydrate coerente | Crash/restart perde identità, correlazioni, accounting, latch e limiti di sessione | Persistence / Recovery |
| G03 | In-flight PENDING_NEW e cancel-all | Risk ora implementa PLACE veto, kill e protocollo cancel; OMS continua a WAIT prima dell'ACK. R3.6 testa ACK → cancel successivo | Nessun cancel immediato garantito senza ACK o dopo disconnessione; kill non production-grade | Risk implementato nel Paper; residuo OMS/exchange / Recovery |
| G10 | Freschezza operativa dello snapshot | Età MarketState interne corrette; nessun bridge né controllo automatico del riuso rispetto al ciclo. Originali limiti numerici/valuation G10 restano | Uno snapshot riusato può mantenere età zero e ALLOW; non prova mercato corrente | Market orchestration / health e futura precision policy |
| R-H01 | Health NOT_WIRED | Stream health, reconciliation e exchange clock skew sempre UNAVAILABLE nel builder | Policy RECORD_ONLY può consentire operazioni senza questi segnali; non si inventa OK | Fonti health autorevoli / Operations / Recovery |
| R-H02 | Latch e restart safety | HARD_STOP persiste fra cicli solo se il caller conserva la sessione restituita; non fra riavvii | Una nuova sessione senza restore può perdere l'hard stop precedente | Recovery |
| R-B01 | Baseline equity iniziale indisponibile | Mark iniziale mancante → baseline UNAVAILABLE per tutta la sessione, anche con mark valido successivo e base iniziale zero | Drawdown NOT_EVALUABLE; con policy RECORD_ONLY la regola potrebbe non bloccare operazioni | Configurazione Risk operativa / bootstrap Recovery |
| R-O01 | Error observability limitata | oms_preparation_started è attributo effimero sull'eccezione; quote_error perso nel risultato di CANCEL riuscito; risk_error solo fase/tipo; decisione completa nel risultato, non journal persistente | Diagnosi e correlazione richiedono conservare risultati/errore; mancano telemetria e storia Risk durevole | Observability / Operations, con persistence |
| R-A01 | Audit/Reject retention | `rejected_since(symbol, 0)` e `audit.entries()` acquisiscono storie complete; window solo nel Risk, senza retention/indice temporale dedicato | Scansioni e memoria crescono; non certificata stabilità di long-run | Profiling / retention con contratto autorevole futuro |
| R-C01 | Consumer Research e quote_decision None | Risultati Risk-enabled possono saltare/fallire quoting; legacy rimane coperto | Consumer con accesso diretto a quote_decision devono gestire None prima di usare questi risultati | Research integration futura esplicita |
| R-F01 | Fill-model e limiti scientifici | Paper L1 con queue/flow, latency e partial fill; nessuna calibrazione live L2 o dimostrazione L3 di questo boundary | Non prova probabilità fill, queue position reale, adverse selection calibrata o edge netto | Fill Model / Validation / Research |
| R-P01 | Policy e dimensione Risk | Per-symbol; soglie esplicite da caller/fixture, nessun profilo LIVE calibrato, nessun controllo automatico di coerenza con soglie strategiche InventoryConfig nel builder | Non dimostra protezione portfolio/global, scelta appropriata delle soglie o policy di capitale reali | Risk policy / Validation prima di operatività reale |

R-P01 delimita anche la nota di coerenza hard/strategic ratio in spec §9.1: gli adapter attuali non ricevono InventoryConfig e non certificano automaticamente tale relazione. Non viene dichiarata COVERED; resta una responsabilità di configurazione/validazione futura, fuori dal contratto puro degli adapter qui congelato. Nessuna nuova formula o policy viene introdotta dall'audit.

### Altri gap OMS/Paper: classificazione originale e mitigazioni effettive

| Gap storico | Classificazione originale §26 | Effetto reale di Risk v1 / parte ancora aperta |
| --- | --- | --- |
| G02, sync-state/timeout | INFO | Risk misura pending age, applica timeout configurati e segnala IN_FLIGHT_UNRESOLVED. Non aggiunge waiting/uncertain/unknown, query exchange o prova dell'invio/assenza ordine |
| G04, orphan/session adoption | INFO | Nessuna adoption, ownership persistente o reconciliation implementata; HARD_STOP su BAD è solo consumo di un segnale quando disponibile |
| G05, durable fill dedup | INFO | Carry dei fill IDs in Paper; nessun registro durevole fill-ID → payload globale |
| G06, store ownership/concorrenza | LOW, contratto seriale | Snapshot condiviso mitiga incoerenza fra Risk/Capital nel ciclo seriale; niente CAS, transazione multi-owner o concurrency hardening |
| G07, decision latency | INFO, Fill Model parziale | Nessuna decision latency separata aggiunta; offset arrival/ACK/cancel non la sostituiscono |
| G08, taker execution | INFO | Taker rate in configurazione non crea un path taker; Risk non lo implementa |
| G09, entry edge/L2/L3 | INFO, limite scientifico | Nessuna nuova calibration o captured-live acceptance. Test sintetici deterministici non dimostrano edge |

G01 e G03 erano INFO, limiti di scope; G10 LOW con limiti di freshness e precisione. I reason Risk per dati stale/invalidi e il PlaceGate mitigano la parte di veto su **reading valutabili** di G03/G10, senza chiudere persistenza, freshness operativa o cancellazione in-flight. F01/F02/F03 del precedente OMS/Paper acceptance restano classificati CLOSED; questo audit non modifica quel freeze.

Sul piano numerico, R3.2 equity e R3.3/R3.4 notional usano contesti Decimal locali esatti per prodotto/somma; il core RR usa Fraction per confronti ratio/loss evitando drift ambientale. R3.1 mark/spread usano precisione Decimal **34**: divisione/geometry non sono universalmente esatte. Geometria QuoteEngine float e divisione average-cost/valuation con precisione finita non sono diventate aritmetica illimitata. Il mid non certifica un prezzo di uscita.

## 12. Condizioni per le fasi future

**Paper Risk Acceptance:** accettata entro contratti, precondizioni seriali e limiti di questo documento. La qualità tecnica dimostrata non completa il paper exit gate della roadmap su long-run, restart/reconnect ed evidenza economica.

**Recovery Acceptance:** non implementata e non iniziata da questo task. Richiederà almeno persistenza coerente fra OMS/audit/accounting/dedup, bootstrap SAFE, reconciliation autorevole, gestione in-flight e orfani con ownership esplicita, fill dedup durevole, ripristino di RiskLatch e baseline e failure injection attraverso crash/restart. Nessun nuovo protocollo Recovery è progettato qui.

**Live / Production Acceptance:** non autorizzata da Risk v1. Richiederà inoltre health autorevole, G10 risolto con provenienza dei clock, policy Risk per operatività reale e soglie validate, protezione loss/drawdown quando baseline/mark mancano, supervisione e kill switch operativi, limiti/procedure di deployment e incident response, validazione di execution/rischio in condizioni realistiche. Portfolio/global, exchange errors non-reject e calibrazione economica rimangono separati dal per-symbol v1. Questo elenco è un insieme minimo di lavori e verifiche future, non prova che implementarli basti a garantire sicurezza o redditività.

## 13. Protezione del repository e validazione documentale

L'unico file aggiunto/staged dal task è `docs/RISK_V1_ACCEPTANCE.md`. Nessun codice o test è stato modificato per ottenere verde; nessuna semantica, formula, soglia, fixture, reason string o configurazione è cambiata. `AGENTS.md`, specifica Risk, decomposizione R3, precedente acceptance OMS/Paper e roadmap restano invariati.

La validazione finale controlla tutte le fonti e i nomi di test citati, gli SHA e la loro successione, gli stati della matrice e i gap rispetto alle fonti originali; esegue `git diff --check` e controlla il diff staged. Gli hash raw dei **361 tracked preesistenti**, delle due modifiche utente incluse e dei **135 runtime** verificano conservazione byte per byte. Il set dei file runtime resta identico. Dopo il commit l'indice è vuoto; le sole modifiche unstaged sono quelle utente iniziali. Nessun generated artifact cancellato, spostato, riscritto o staged; nessun file non correlato o segreto aggiunto; nessuna riscrittura della storia o push. Helper/log di audit restano esterni al repository.

## 14. Decisione di freeze

**FROZEN WITH DOCUMENTED GAPS**

R1, R1 hardening, R2 e R3.1–R3.6 sono completati nel dominio tecnico accettato. Baseline completa, suite mirate, raccolta effettiva del runner e due seed sono verdi; la review del codice/test non ha individuato un nuovo bug bloccante nei confini verificati. Questo è il risultato delle verifiche svolte, non una prova di assenza universale di difetti.

I gap sono espliciti e rimangono aperti. Nessuna modifica aggiuntiva è richiesta per questo freeze Paper. Recovery è la successiva fase di progettazione, da affrontare in un task separato; non viene iniziata qui. Nessun claim di live readiness, production readiness, sicurezza operativa completa o redditività.

**Risk Engine v1: FROZEN WITH DOCUMENTED GAPS.**

**Recovery non iniziato.**

**NOT PRODUCTION READY.**
