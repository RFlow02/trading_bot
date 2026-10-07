# OMS / Paper boundary v1 — acceptance audit

Audit: 7 ottobre 2026. Verdetto: **NOT FROZEN**.

La correttezza tecnica del percorso offline canonico e' ampiamente verificata, ma il gate richiesto non e' soddisfatto universalmente dal decision cycle pubblico: accetta constraint divergenti senza rifiuto esplicito (F03). Due altri difetti riproducibili sono stati corretti; F03 rimane aperto e impedisce il freeze. Nessuna certificazione di persistenza, esecuzione live, calibrazione o redditivita'.

## 1. Scope

Acceptance audit delle implementazioni e dei test in `oms/`, `paper_execution/`, `accounting/`, `integration/`. Ispezione in sola lettura di `quote_engine/quote_files/quote_engine.py`, `inventory.py`, dipendenze numeriche `common/`, `docs/OMS_CHANGE_SUMMARY.md`, `AGENTS.md`, `run_tests.py` e `docs/roadmap/Stark_Project_Roadmap_v0.5_PRODUCTION.pdf`, in particolare OMS acceptance gate e Fill Model / Realism Ladder alle pagine 6–7.

Il percorso seguito e' baseline, ispezione, probe deterministici, regressioni rosse, correzioni minime, nuova validazione, documentazione. Nessuna nuova strategia, metrica economica, policy Risk, timeout, recovery, persistence, reconciliation, networking o calibration. `research/`, `quote_engine/`, `pair_selection/` non sono stati modificati dal task. I test research esistenti sono evidenza aggiuntiva del closed loop e del reporting, non nuove funzionalita'.

Precondizioni del contratto: un solo proprietario seriale del runtime; DTO validati e immutabili; nessuna mutazione diretta dei dizionari interni; identita' fill autentiche e univoche nel runtime; uso dello stesso `ExecutionConstraints` per normalizzazione e factory Paper; caller responsabile della freschezza di MarketState e del clock locale. Non sono garanzie di un sistema concorrente o distribuito.

## 2. Repository baseline

Repository `RFlow02/trading_bot`, checkout locale `C:/Users/flavi/Documents/Python/Progetti/trading_bot`, branch `master`. L'indice iniziale era vuoto. `git status` e `git diff` mostravano due modifiche utente preesistenti: `run_tests.py` e `pair_selection/selector_files/market_universe_updated.py`. Sono state preservate byte per byte e lasciate fuori da tutti i commit.

La fotografia iniziale contiene gli hash di 321 file tracked, zero file untracked non ignorati e 135 file runtime sotto `research/outputs/` e `research/state/`. La verifica finale controlla gli altri 317 file tracked, tutti gli untracked preesistenti e l'intero insieme/hash dei 135 file runtime. Nessun output storico e' stato cancellato, spostato, riscritto o staged. I nuovi log di audit e il checkout isolato sono esterni al repository.

## 3. HEAD / Python version

| Elemento | Valore |
| --- | --- |
| HEAD iniziale | `bd6fc343f944d38eb2edfb8e1bbb9a22b4c2ebb2` |
| Fix F01 | `5a2a0a6f80282a9ed1bae54ddd5619adcc41642b` — `fix(paper): invalidate interrupted exchange and feedback batches` |
| Fix F02 / HEAD sorgenti verificati | `2ec6fcd81a8920ede32037fde369ebdf0bd2f0d1` — `fix(oms): preserve exact execution accounting and reservations` |
| Commit acceptance | `test(execution): certify OMS and Paper v1 boundary`; contiene questo documento e due moduli di test. Il suo SHA e' riportato nel report finale, senza introdurre un riferimento Git autoreferenziale nel documento. |
| Python / pytest | Python 3.14.7 / pytest 9.1.1 |

Nessuna riscrittura di storia e nessun push. I fix sono separati dall'acceptance.

## 4. Test baseline

Prima di ogni modifica, `python -B run_tests.py`: **2044/2044**, `OK`, 160.694 s. Non e' stata usata la vecchia baseline storica di AGENTS come conteggio attuale.

Le quattro suite iniziali totalizzavano **536 test pytest**, piu' **5 subtest** gia' presenti: OMS 197, Paper 208, Accounting 52, Integration 79. Il runner completo include altre suite offline e conta funzioni/metodi tramite il proprio loader; i subtest non sono altri cinque test nel conteggio del runner.

Dopo il solo fix F01: **2047/2047**, `OK`, 155.194 s. Dopo F02: **2050/2050**, `OK`, 156.172 s. Il delta finale di 13 test e' spiegato nella sezione 27.

## 5. PYTHONHASHSEED results

Sono stati eseguiti gli stessi quattro percorsi con `python -B -m pytest -p no:cacheprovider ... -q`, impostando in PowerShell `$env:PYTHONHASHSEED` prima di avviare un nuovo processo Python.

| Stato | Seed 0 | Seed 12345 |
| --- | --- | --- |
| Baseline | 536 passed, 5 subtests passed | 536 passed, 5 subtests passed |
| Acceptance finale | 549 passed, 5 subtests passed | 549 passed, 5 subtests passed |

Il test `test_recorded_replay_matches_complete_logical_reference` confronta in entrambi i processi tutti i payload di 17 AuditEntry con un'unica referenza tipizzata indipendente. `test_full_runtime_replay_compares_events_responses_audit_and_final_store` confronta due runtime nuovi, inclusi eventi, risposte, audit e store. Inoltre il probe task-local `oms_paper_cross_seed.py` avvia due interpreti nuovi con seed 0/12345 e confronta semanticamente gli interi risultati tipizzati del replay a dodici step: **uguaglianza completa, 126 AuditEntry**. Il trasporto IPC e' solo un mezzo per riportare oggetti al processo verificatore, non una nuova API/formato di serializzazione del prodotto o un replay file persistito. Non si deduce l'uguaglianza completa dell'esecuzione dal solo fatto che i conteggi pytest coincidono. Non esiste una serializzazione canonica dell'intero runtime e non ne e' stata aggiunta una.

## 6. Current architecture

```mermaid
flowchart LR
    M[MarketState] --> Q[QuoteEngine]
    Q --> N[DesiredOrderSet / normalizer]
    N --> O[OMS diff / plan / prepare]
    O --> P[Paper adapter / EventQueue / exchange]
    P --> R[ExecutionResponses]
    R --> S[OMS lifecycle / audit / fill dedup]
    S --> A[Accounting]
    A --> C[CapitalCycleSnapshot]
    C --> Q
```

Il diagramma mostra il flusso di dati, non un ciclo di import. QuoteEngine decide; OMS gestisce intenti e lifecycle; Paper simula causalita', coda e latenza; Accounting applica solo fill nuovi; Integration orchestra e restituisce il prossimo stato immutabile. Il caller deve conservare i risultati `AccountingState` e `processed_fill_ids`. Non esiste un database che li aggiorni automaticamente.

## 7. Import/layer graph

L'analisi AST dei moduli `_files` nei cinque layer trova **35 moduli**, **118 archi interni** dopo F02 (117 prima), **zero cicli**. Sono inclusi gli `__init__` vuoti; test e package root non sono archi di produzione. L'unico nuovo arco e' `accounting.balance_engine -> accounting.accounting_engine`, per riusare il prodotto Decimal esatto. Dipendenze esterne coerenti: `common`, DTO MarketState e libreria standard.

```mermaid
flowchart TD
    I[integration] --> A[accounting]
    I --> P[paper_execution]
    I --> O[oms]
    I --> Q[quote_engine]
    A --> O
    P --> O
    O --> Q
```

QuoteEngine non importa OMS/Paper; OMS non importa Paper; Accounting usa DTO e risultati OMS senza dipendere da Integration o Paper. Integration resta il layer di orchestrazione. L'import OMS -> QuoteEngine riguarda i tipi di decisione/constraint, non esecuzione della strategia nel lifecycle.

Grafo a livello di modulo, in forma di lista di adiacenza: ogni riga elenca tutti gli import verso gli altri 35 moduli auditati. `—` significa nessun arco verso questi moduli, non assenza di import standard o `common`.

| Modulo | Import interni auditati |
| --- | --- |
| `accounting.accounting_files.__init__` | — |
| `accounting.accounting_files.accounting_engine` | `accounting.accounting_files.accounting_models`<br>`oms.oms_files.execution_response_handler`<br>`oms.oms_files.order_models` |
| `accounting.accounting_files.accounting_models` | — |
| `accounting.accounting_files.balance_engine` | `accounting.accounting_files.accounting_engine`<br>`accounting.accounting_files.accounting_models`<br>`oms.oms_files.order_models` |
| `integration.integration_files.__init__` | — |
| `integration.integration_files.capital_cycle_snapshot` | `accounting.accounting_files.accounting_models`<br>`accounting.accounting_files.balance_engine`<br>`integration.integration_files.quote_inventory_bridge`<br>`oms.oms_files.order_store`<br>`oms.oms_files.pre_trade_capital`<br>`quote_engine.quote_files.inventory` |
| `integration.integration_files.oms_capital_bridge` | `accounting.accounting_files.accounting_models`<br>`accounting.accounting_files.balance_engine`<br>`oms.oms_files.order_store`<br>`oms.oms_files.pre_trade_capital` |
| `integration.integration_files.paper_closed_loop` | `accounting.accounting_files.accounting_models`<br>`integration.integration_files.paper_decision_cycle`<br>`integration.integration_files.paper_feedback_cycle`<br>`oms.oms_files.audit_trail`<br>`oms.oms_files.command_preparer`<br>`oms.oms_files.order_normalizer`<br>`oms.oms_files.order_store`<br>`paper_execution.paper_files.oms_paper_adapter`<br>`paper_execution.paper_files.paper_exchange`<br>`quote_engine.quote_files.inventory`<br>`quote_engine.quote_files.quote_engine`<br>`quote_engine.quote_files.sizing`<br>`quote_engine.quote_files.volatility` |
| `integration.integration_files.paper_decision_cycle` | `accounting.accounting_files.accounting_models`<br>`integration.integration_files.capital_cycle_snapshot`<br>`oms.oms_files.audit_trail`<br>`oms.oms_files.command_preparer`<br>`oms.oms_files.oms_engine`<br>`oms.oms_files.order_normalizer`<br>`oms.oms_files.order_store`<br>`paper_execution.paper_files.oms_paper_adapter`<br>`paper_execution.paper_files.paper_exchange`<br>`paper_execution.paper_files.paper_models`<br>`quote_engine.quote_files.inventory`<br>`quote_engine.quote_files.quote_engine`<br>`quote_engine.quote_files.sizing`<br>`quote_engine.quote_files.volatility` |
| `integration.integration_files.paper_feedback_cycle` | `accounting.accounting_files.accounting_engine`<br>`accounting.accounting_files.accounting_models`<br>`oms.oms_files.audit_trail`<br>`oms.oms_files.execution_response`<br>`oms.oms_files.execution_response_handler`<br>`oms.oms_files.order_store`<br>`paper_execution.paper_files.oms_paper_adapter`<br>`paper_execution.paper_files.paper_exchange` |
| `integration.integration_files.paper_simulation_runner` | `accounting.accounting_files.accounting_models`<br>`integration.integration_files.paper_closed_loop`<br>`oms.oms_files.audit_trail`<br>`oms.oms_files.command_preparer`<br>`oms.oms_files.order_normalizer`<br>`oms.oms_files.order_store`<br>`paper_execution.paper_files.event_queue`<br>`paper_execution.paper_files.oms_paper_adapter`<br>`paper_execution.paper_files.paper_exchange`<br>`paper_execution.paper_files.paper_models`<br>`quote_engine.quote_files.inventory`<br>`quote_engine.quote_files.quote_engine`<br>`quote_engine.quote_files.sizing`<br>`quote_engine.quote_files.volatility` |
| `integration.integration_files.quote_inventory_bridge` | `accounting.accounting_files.accounting_models`<br>`accounting.accounting_files.balance_engine`<br>`oms.oms_files.order_store`<br>`quote_engine.quote_files.inventory` |
| `oms.oms_files.action_planner` | `oms.oms_files.diff_engine`<br>`oms.oms_files.order_models`<br>`oms.oms_files.order_normalizer` |
| `oms.oms_files.audit_trail` | `oms.oms_files.action_planner`<br>`oms.oms_files.command_preparer`<br>`oms.oms_files.diff_engine`<br>`oms.oms_files.execution_response`<br>`oms.oms_files.order_models` |
| `oms.oms_files.command_preparer` | `oms.oms_files.action_planner`<br>`oms.oms_files.order_models`<br>`oms.oms_files.order_state_machine`<br>`oms.oms_files.order_store` |
| `oms.oms_files.diff_engine` | `oms.oms_files.order_models`<br>`oms.oms_files.order_normalizer` |
| `oms.oms_files.execution_response` | — |
| `oms.oms_files.execution_response_handler` | `oms.oms_files.audit_trail`<br>`oms.oms_files.execution_response`<br>`oms.oms_files.order_models`<br>`oms.oms_files.order_state_machine`<br>`oms.oms_files.order_store` |
| `oms.oms_files.oms_engine` | `oms.oms_files.action_planner`<br>`oms.oms_files.audit_trail`<br>`oms.oms_files.command_preparer`<br>`oms.oms_files.diff_engine`<br>`oms.oms_files.order_normalizer`<br>`oms.oms_files.order_store`<br>`oms.oms_files.pre_trade_capital` |
| `oms.oms_files.order_models` | — |
| `oms.oms_files.order_normalizer` | `quote_engine.quote_files.quote_engine` |
| `oms.oms_files.order_state_machine` | `oms.oms_files.order_models` |
| `oms.oms_files.order_store` | `oms.oms_files.order_models` |
| `oms.oms_files.pre_trade_capital` | `oms.oms_files.order_normalizer` |
| `paper_execution.paper_files.book_state` | `paper_execution.paper_files.paper_models` |
| `paper_execution.paper_files.clock` | — |
| `paper_execution.paper_files.event_queue` | `paper_execution.paper_files.paper_models` |
| `paper_execution.paper_files.oms_paper_adapter` | `oms.oms_files.action_planner`<br>`oms.oms_files.command_preparer`<br>`oms.oms_files.execution_response`<br>`oms.oms_files.order_models`<br>`oms.oms_files.order_normalizer`<br>`paper_execution.paper_files.clock`<br>`paper_execution.paper_files.event_queue`<br>`paper_execution.paper_files.paper_exchange`<br>`paper_execution.paper_files.paper_models` |
| `paper_execution.paper_files.paper_exchange` | `oms.oms_files.execution_response`<br>`paper_execution.paper_files.book_state`<br>`paper_execution.paper_files.clock`<br>`paper_execution.paper_files.event_queue`<br>`paper_execution.paper_files.paper_models` |
| `paper_execution.paper_files.paper_models` | — |
| `quote_engine.quote_files.__init__` | — |
| `quote_engine.quote_files.inventory` | — |
| `quote_engine.quote_files.quote_engine` | `quote_engine.quote_files.inventory`<br>`quote_engine.quote_files.sizing`<br>`quote_engine.quote_files.volatility` |
| `quote_engine.quote_files.sizing` | — |
| `quote_engine.quote_files.volatility` | — |

Ricerca statica nei core sorgenti QuoteEngine, OMS e Paper: nessun import/uso di `ccxt`, `websocket(s)`, `asyncio`, `requests`, `socket`, client di rete o persistenza diretta su file. I test e il runner possono scrivere in directory temporanee; questo non rende durevole il runtime OMS/Paper. L'analisi statica non e' un monitor di chiamate live arbitrarie introdotte da un caller.

## 8. OMS acceptance matrix

`COVERED` significa requisito verificato da almeno il test nominato, eseguito e passante nella validazione finale; non una garanzia su ogni input possibile. I prefissi di file dei test sono risolti nella sezione 27.

| Requisito | Stato | Sorgente / test nominato | Evidenza e limite |
| --- | --- | --- | --- |
| Stati e transizioni legali/illegali | COVERED | `order_state_machine.py`; `test_complete_lifecycle_transition_matrix` | 8 configurazioni, inclusi OPEN/PARTIAL con cancel_pending, per 6 operazioni: 48 risultati o rifiuti; integrati con test specifici di completamento, overfill, identita' e clock. |
| PENDING_NEW -> OPEN / REJECTED | COVERED | `order_state_machine.py`; `test_accept_order_moves_pending_new_to_open`, `test_reject_order_moves_pending_new_to_rejected` | ACK e reject espliciti; preparazione non equivale ad accettazione exchange. |
| Partial/full e protezione terminale | COVERED | `order_state_machine.py`; `test_apply_fill_moves_partial_to_filled`, `test_late_cancel_confirmation_does_not_override_filled` | Nessuna resurrezione illegale; reject/cancel non cancellano quantity gia' eseguita. |
| Fill before ACK / duplicate ACK | COVERED | `execution_response_handler.py`; `test_fill_before_ack_accepts_order_and_late_ack_is_noop` | Fill autentica l'exchange ID; ACK tardivo compatibile e' idempotente. |
| Cancel rejection / confirmation | COVERED | `order_state_machine.py`; `test_reject_cancel_clears_cancel_pending`, `test_confirm_cancel_moves_open_to_cancelled` | Conferma richiede richiesta pendente; rifiuto mantiene quantity e ordine attivo. |
| Late fill dopo cancel | COVERED | `order_state_machine.py`; `test_late_partial_fill_after_cancel_updates_quantity_and_stays_cancelled`, `test_late_fill_completing_cancelled_order_becomes_filled` | CANCELLED puo' accumulare execution truth; non torna OPEN. |
| Diff deterministico | COVERED | `diff_engine.py`; `test_diff_is_deterministic_under_both_input_permutations` | Permutazioni di input compatibili producono le stesse actions nello stesso ordine. |
| Nessun doppio PLACE / stable IDs | COVERED | `command_preparer.py`, adapter; `test_prepared_place_prevents_duplicate_place_on_next_oms_cycle`, `test_place_retry_schedules_no_duplicate_events_before_or_after_ack` | PENDING_NEW blocca nuovo PLACE; retry dello stesso PreparedCommand conserva ID, ordine e timing. |
| Idempotency fill | COVERED | `execution_response_handler.py`; `test_duplicate_fill_is_not_exposed_as_applied_fill_twice`, `test_duplicate_fill_cannot_hide_wrong_exchange_identity` | Nessun secondo applied_fill; identita' exchange viene validata prima del dedup. Durable dedup non implementato. |
| Cumulative / remaining quantity | COVERED | `order_models.py`, `order_state_machine.py`; `test_decimal_fill_sum_completes_order`, `test_apply_fill_rejects_overfill` | Aritmetica esatta sulle rappresentazioni Decimal e rifiuto di conversioni float non conservative. |
| Timestamps locali ed exchange | COVERED | lifecycle, store, adapter; `test_apply_fill_accepts_exchange_time_earlier_than_local_update`, `test_exchange_event_time_keeps_the_latest_seen` | Clock separati; event timestamp max-seen; non si confrontano direttamente i domini. |
| Cancel/replace race | COVERED | planner e lifecycle; `test_replace_waits_then_places_latest_desired_after_confirmation`, `test_partial_fill_preserves_cancel_pending` | REPLACE cancella prima; nuovo PLACE solo dopo conferma, usando desired piu' recente. |
| Exchange truth separata da intent | COVERED | planner/handler; `test_no_response_contract_and_cancel_age_survive_a_fill` | Senza risposta PENDING_NEW resta tale; CANCEL resta cancel_pending; non viene inferita esistenza/assenza sul venue. |
| Replay logico | COVERED | OMS replay; `test_recorded_replay_matches_complete_logical_reference` | Tutti i 17 record tipizzati, correlazioni, quantity, timestamp, stati finali e index. |
| Audit decision -> action -> command -> response -> state | COVERED | `audit_trail.py`, handler; stesso test golden, `test_resolve_response_decision_id_uses_place_for_fill_after_cancel` | Fill attribuito al PLACE originario anche dopo cancel; log in memoria, non registro durevole. |

## 9. Paper / Fill Model matrix

| Requisito | Stato | Sorgente / test nominato | Evidenza / gap |
| --- | --- | --- | --- |
| Decision latency | NOT COVERED | caller / decision cycle | Nessun parametro o path separato che ritardi la decisione. Timestamp locali non sono una simulazione di decision latency. |
| Order arrival latency | COVERED | adapter/exchange; `test_r01_trade_before_arrival_cannot_fill_and_consumes_the_level` | Trade prima dell'arrivo non riempie retroattivamente l'ordine. |
| Order ACK latency | COVERED | adapter; `test_fill_before_ack_infers_acceptance_and_late_ack_is_idempotent_on_both_sides` | Arrivo e ACK distinti; fill nel periodo intermedio possibile. |
| Cancel arrival latency | COVERED | adapter; `test_cancel_retry_schedules_no_duplicate_events_including_after_completion` | Configurazione mantiene arrival/effective separati e il timing originario dei retry. |
| Cancel effective latency | COVERED | exchange; `test_r03_trade_before_cancel_effective_is_not_omitted`, `test_same_ms_trade_is_processed_before_cancel_effective` | Cancel non rimuove fill causalmente precedenti. |
| Queue-ahead proxy | COVERED | exchange/book; `test_aggressive_trade_consumes_queue_ahead_without_filling_order` | Il flusso consuma prima queue-ahead; proxy non calibrato. |
| Price touch != fill | COVERED | exchange; stesso test, `test_unknown_queue_trade_is_recorded_as_unmodeled_without_mutating_order` | Prezzo raggiunto non basta; nessun fill al proprio prezzo con queue UNKNOWN. |
| Aggressive flow / volume conservato | COVERED | exchange; `test_s01_volume_absorbed_by_our_better_bid_does_not_also_deplete_the_level` | Priorita' per prezzo e volume usato una volta. |
| Partial fills | COVERED | exchange; `test_aggressive_trade_generates_partial_fill_after_consuming_queue` | Residuo mantenuto, nessun completamento tramite epsilon. |
| Cancel race | COVERED | exchange; `test_partial_fill_during_cancel_pending_then_cancel_removes_remaining_quantity`, `test_full_fill_wins_cancel_race_and_cancel_is_rejected` | Full fill prevale sul cancel tardivo. |
| Maker fee esplicita | COVERED | accounting; `test_each_fill_conserves_accounting_and_duplicate_response_is_noop` | maker_rate applicato a ogni fill una volta; maker 0 e' valore valido, non dato missing. |
| Taker fee nella configurazione | PARTIAL | `FeeSchedule.taker_rate` | Campo validato; non seleziona un path di esecuzione. |
| Taker execution / taker fee applicata | NOT COVERED | nessun path | Tutti i fill del boundary sono maker; non esiste classificazione di liquidita' taker. |
| Entry edge registrato autonomamente | PARTIAL | research `simulation_metrics.py`; `test_post_fill_move_separates_entry_edge_from_adverse_selection` | Entry-mid viene ricostruito per separare il movimento post-fill; manca distribuzione autonoma di entry edge nel boundary/report. |
| Markout multi-horizon nel reporting | COVERED | research metrics/report; `test_markout_samples_by_horizon_for_bid_and_ask`, `test_real_closed_loop_generates_quotes_orders_fills_accounting_and_report` | Effettivamente usato nel reporting downstream della campagna sintetica; non campo OMS/Paper core. Missing coverage resta None. |
| Adverse selection nel reporting | COVERED | research metrics/report; `test_post_fill_move_separates_entry_edge_from_adverse_selection`, `test_report_matches_existing_analytics_and_accounting_without_double_fees` | Metriche tecniche sintetiche; nessuna calibrazione empirica. |

Le quattro latenze exchange sono offset dalla submission, non quattro attese concatenate. ACK >= arrival e cancel_effective >= cancel_arrival. Il semplice loop core restituisce stati/fill, mentre il reporting research esplicito costruisce markout e adverse-selection metrics: non si attribuiscono metriche al loop quando quel path non viene chiamato.

## 10. Realism Ladder classification

**Livello attuale: L1.** Le definizioni sono quelle della roadmap v0.5, non una scala inventata per l'audit.

| Livello | Definizione roadmap | Esito |
| --- | --- | --- |
| L0 | Naive touch model, solo debugging | Paper supera il semplice touch: coda, flusso, timing, residui. |
| L1 | Queue/flow + latency + partial fill, minimum useful paper model | Soddisfatto dal modello tecnico; prove nominate nella sezione 9. Decision latency separata rimane assente. |
| L2 | Fill probabilities e cancel latency calibrate da dati live osservati | Non raggiunto: nessuna calibrazione su fill reali. |
| L3 | Replay contro captured market events per regression deterministica | Non raggiunto da questo audit: replay tipizzato/sintetico completo non e' replay OMS/Paper su dati live catturati. |

Determinismo e conservazione non misurano probabilita' reale di fill. L'esistenza di altri strumenti di capture/replay nel repository non dimostra il requisito L3 per questo closed loop.

## 11. P1–P10 adversarial probe results

| Probe | Esito tecnico / test nominato | Limite |
| --- | --- | --- |
| P1 Ordering / same ms | Pass: `test_complete_lifecycle_transition_matrix`, `test_event_queue_orders_same_ms_by_priority_then_sequence`, test late fill/ACK e cancel race delle matrici | Delivery/report e causalita' exchange distinti; non si impone uguaglianza tra storie economicamente diverse. |
| P2 No response | Pass: `test_no_response_contract_and_cancel_age_survive_a_fill` | Age PLACE disponibile; age CANCEL derivabile dall'audit; waiting/uncertain/unknown non sono stati espliciti. |
| P3 Retry | Pass: test adapter PLACE e CANCEL nominati sopra | Idempotenza solo sul PreparedCommand originale, nel medesimo runtime. Reprepare non equivale a retry. |
| P4 Clock domains | Pass: `test_local_time_guard_allows_equal_times_and_rejects_earlier_without_state_change`, `test_store_rejects_exchange_clock_regression_without_comparing_local_clock` | Nessun wall clock reale o conversione implicita fra domini. |
| P5 Capital | Pass: `test_active_orders_and_available_balance_are_read_exactly_once`, `test_existing_funded_bid_is_kept_despite_lower_available_balance`, F02 | Snapshot seriale coerente; non atomicita' multi-processo. |
| P6 Constraint source | PARTIAL: factory/campagna passano i test nominati; due probe del gate universale falliscono | F03: decision cycle accetta amount-step e quote constraints divergenti. Blocco al freeze, sezione 15. |
| P7 Replay | Pass: golden OMS e `test_full_runtime_replay_compares_events_responses_audit_and_final_store`, entrambi i seed | Nessuna nuova canonical serialization; non L3. |
| P8 Pessimism | Pass: queue, pre-arrival, same-ms e cancel tests della sezione 9 | Trade-through puo' riempire ordini a prezzi migliori; non equivale a inventare fill da touch. |
| P9 Numerics | F02 riprodotto con 3 test rossi, corretto, poi verdi | Divisione average cost e analytics hanno ancora precisione Decimal finita; nessuna conversione arbitraria globale. |
| P10 Conservation | Pass: `test_each_fill_conserves_accounting_and_duplicate_response_is_noop` e 3 regressioni F02 | Maker path completo; taker path assente. |

F01 e' emerso dai probe di failure dopo mutazione, complementari a P1/P10. I casi di retry, lot grid, four capital views, same-ms e clock gia' coperti non sono stati duplicati. I nuovi test completano matrici, visibilita' dell'age, replay payload completo, cancel-all, eventi unknown e contabilita' per singolo fill.

## 12. Event ordering semantics

`EventQueue` ordina per `(scheduled_at_ms, priority, sequence_id)`:

| Priorita' same-ms | Tipo |
| --- | --- |
| 0 | MARKET_TRADE |
| 1 | BOOK_UPDATE / TOP_OF_BOOK_UPDATE; sequence risolve il pari grado |
| 2 | ORDER_ARRIVAL |
| 3 | ORDER_ACK |
| 4 | CANCEL_ARRIVAL |
| 5 | CANCEL_EFFECTIVE |

Trade al ms dell'arrivo non vede l'ordine nuovo; trade al ms del cancel effective passa prima del cancel. Snapshot book noto prima dell'arrivo influenza la coda. Contraddizioni TOP/LEVEL allo stesso ms rendono la conoscenza UNKNOWN in entrambi gli insertion order: `test_same_ms_contradiction_is_unknown_in_both_insertion_orders_and_sides`.

L'OMS ammette report fill prima dell'ACK, ACK prima del fill, duplicate ACK e late fill dopo conferma cancel. CANCELLED con late partial resta CANCELLED; se il fill completa il residuo diventa FILLED. Report incompatibili, overfill e identita' sbagliate vengono rifiutati. Nessun test altera l'ordine causale imposto dalla EventQueue. Il probe del trade diretto F01 opera al clock exchange corrente e prima di eventi lifecycle a priorita' successiva; non inserisce un trade retroattivo.

## 13. Clock-domain semantics

| Dominio | Regola | Evidenza |
| --- | --- | --- |
| Locale OMS/audit | created_at, updated_at, processed_at e guard non retrocedono; pari ms consentiti | `test_apply_fill_rejects_earlier_local_timestamp`, `test_audit_trail_rejects_timestamp_moving_backward` |
| Exchange event OMS | `last_exchange_event_ms` conserva max-seen; report di evento piu' vecchio puo' arrivare dopo | `test_exchange_event_time_keeps_the_latest_seen` |
| Paper exchange | Clock monotono; eventi market al loro exchange_timestamp; nessun inserimento causalmente tardivo | `test_r12_market_event_queued_after_its_ms_was_processed_is_rejected`, `test_s02_direct_trade_must_be_at_the_current_exchange_time` |
| Paper -> OMS | Remap sostituisce solo processed_at con tempo locale esplicito | `test_non_fill_response_remapping_changes_only_local_time_and_preserves_none`, `test_local_time_guard_remap_shares_the_clock_with_oms_cycles` |

ACK/cancel Paper possono avere exchange_timestamp None, conservato come None. Un tempo exchange 50 e un tempo locale 1400 non vengono confrontati come se condividessero origine. Idempotent no-op del lifecycle non deve fabricare un nuovo timestamp; il wrapper locale controlla comunque il vero tempo di processing. Nessun dato mancante viene trasformato in zero.

## 14. Capital boundaries

`CapitalCycleSnapshot` deriva una volta le quattro viste dallo stesso AccountingState e dalla stessa lettura degli active orders:

| Vista | Significato / consumer |
| --- | --- |
| total_inventory | Stato strategico totale, skew e side limits di QuoteEngine. |
| executable_capacity | Capacita' fisica del desired book: ASK base totale; BID quote totale al netto del fattore maker fee, conversione verso il basso. |
| available_inventory | Totale meno reservation attive, incluse PENDING_NEW e cancel_pending. |
| pre_trade_capital_budget | Stesse disponibilita' Decimal per fattibilita' di nuovi PLACE nell'OMS. |

Un KEEP gia' finanziato non perde spazio nel desired book perche' la sua reservation riduce available balance. Confermare cancel libera il residuo; richiederlo non basta. `test_cancel_pending_orders_keep_bid_and_ask_reservations`, `test_snapshot_rejects_incoherent_available_budget_or_physical_capacity`, `test_over_reserved_capital_fails_closed_on_either_side`, `test_quote_engine_receives_total_inventory_and_executable_capacity` passano.

Le funzioni bridge singole restano API del caller; il decision cycle usa il builder comune. `test_later_order_store_changes_do_not_mutate_captured_views` prova immutabilita', non isolamento di transazione. Il caller seriale deve fornire stato corrente. F02 corregge il calcolo delle reservation e dei residui; le quattro responsabilita' e le formule sono invariate.

## 15. Execution constraint provenance

Fonte canonica: un `ExecutionConstraints` immutabile contiene `quote_constraints` (tick_size, minimum_order_notional), minimum_amount e amount_step. OMS normalizza con questo oggetto; `create_paper_exchange` copia per simbolo il suo amount_step. La campagna usa `SimulationRuntimeConfig`, che rifiuta quote constraints diversi dai constraint strumentali; la validazione dello scenario controlla symbol, tick e grid delle quantita' market. `test_mismatched_symbol_tick_and_amount_grid_are_isolated_episode_failures` verifica rifiuti espliciti.

**COVERED per il percorso costruito dal factory con l'oggetto condiviso:** `test_factory_copies_each_symbol_amount_step_from_oms_constraints`, `test_paper_uses_the_oms_execution_constraint_amount_step`, `test_g01_off_grid_order_quantity_is_rejected`, `test_runtime_rejects_mismatched_constraints_and_invalid_config_types`. Non c'e' un amount step default indipendente o una modalita' venue unconstrained.

**PARTIAL come enforcement universale delle API pubbliche, difetto F03 aperto:** `run_paper_decision_cycle` riceve separatamente instrument/execution constraints ed exchange. Non respinge ogni assemblaggio divergente, anche quando entrambi gli exchange vengono costruiti dal factory. Due probe deterministici chiamano la stessa API con DTO validi: Paper amount_step 0.01 contro OMS 0.1; oppure QuoteEngine tick 0.02 contro execution quote tick 0.01. In entrambi i casi il ciclo prepara e routa ordini e Paper resta non failed. Gli expected `pytest.raises(ValueError)` falliscono con DID NOT RAISE. Un valore sul grid comune non rileva una fonte divergente.

La precondizione documentata dell'adapter e la validazione nella campagna sono utili, ma non soddisfano da sole il requisito dell'audit "discrepanza impossibile per costruzione oppure rilevata esplicitamente" per il boundary pubblico. Non si restringe artificialmente il gate ai soli caller corretti per dichiarare il freeze. Il comportamento e' classificato come boundary defect aperto, non come futuro Risk/recovery gap. La correzione proposta richiede un contratto di configurazione/preflight trasversale, descritto in F03; non viene introdotto implicitamente in questo acceptance audit.

Tick/min notional sono applicati QuoteEngine/normalizer; minimum_amount e amount_step dal normalizer; Paper verifica quantity grid e limiti di rappresentazione, non tutte le regole di un exchange reale. Non si dichiara venue rule enforcement completo. Nessun vincolo di mercato e' stato cambiato.

## 16. Risk hooks: AVAILABLE / DERIVABLE / MISSING

| Segnale | Stato | Fonte / operazione |
| --- | --- | --- |
| Active orders per symbol | AVAILABLE | `OrderStore.active_orders(symbol)` |
| PENDING_NEW / cancel_pending | DERIVABLE | Filtro esplicito degli active orders sui campi disponibili |
| Original / filled / remaining quantity | AVAILABLE | OrderState; remaining property protetta |
| Order notional / residual exposure | DERIVABLE | Price per quantity, side e simbolo; usare aritmetica conservativa |
| Exposure aggregata per symbol | DERIVABLE | Ordini, reservation e AccountingState dello stesso simbolo; richiede definizione del segno della metrica |
| Total active order count | DERIVABLE | Conteggio degli ordini attivi; enumerazione multi-symbol dal caller |
| Recent PLACE rejects | AVAILABLE | `OrderStore.rejected_since(symbol, since_ms)` sul clock locale; non contatore persistente |
| Recent CANCEL rejects / reject aggregati | DERIVABLE | Audit response e finestra di timestamp locale |
| Available balance / reserved capital | AVAILABLE | `calculate_available_balance`, snapshot, tuple reservation |
| Total base / quote inventory | AVAILABLE | AccountingState |
| Realized P&L / fees | AVAILABLE | AccountingState |
| Unrealized P&L | DERIVABLE | `calculate_unrealized_pnl` con mark valido; senza mark e' indisponibile, non zero |
| Lifecycle / timestamps / exchange ID | AVAILABLE | OrderState, inclusi campi None |
| PLACE in-flight age | DERIVABLE | Local now - created_at_ms; prova preparazione, non certezza d'invio |
| CANCEL in-flight age | DERIVABLE | Audit COMMAND_PREPARED originario; updated_at puo' avanzare con un fill |
| Data freshness / stream health policy | MISSING | Campi market leggibili; decisione di usabilita' e veto appartengono al futuro Risk/caller |
| New PLACE veto / kill switch / timeout policy | MISSING | Nessun interlock persistente o Risk Engine implementato |

I test delle sezioni 8, 14 e `test_no_response_contract_and_cancel_age_survive_a_fill` provano i segnali attuali. AVAILABLE non significa un Risk Engine gia' operativo. La struttura non offre un aggregato multi-asset valorizzato in una valuta comune.

## 17. Recovery hooks: AVAILABLE / DERIVABLE / MISSING

| Informazione | Stato attuale |
| --- | --- |
| Client/exchange IDs, terms, status, fill totale e local/exchange times | AVAILABLE finche' il processo vive |
| Decision/action/prepared command/response/result correlation | AVAILABLE nell'AuditTrail del processo |
| Prepared retry identity e original timing | AVAILABLE negli oggetti del runtime; non proof of send al mondo esterno |
| Sequence ID corrente e fill IDs processati | AVAILABLE, memoria del generator / caller |
| In-flight age e ultima transizione | DERIVABLE dall'audit e dallo stato corrente |
| Possibile exposure residua / reservation | DERIVABLE, non conferma dello stato reale exchange |
| Waiting vs uncertain vs unknown sync_state | MISSING: il lifecycle non codifica certezza d'invio/riscontro |
| Durable command outbox / acknowledged send / checkpoint | MISSING |
| Session ownership persistente e durable fill-ID -> payload | MISSING |
| Restart bootstrap / exchange query / orphan adoption | MISSING |
| Snapshot atomico OMS-accounting-audit-dedup | MISSING |

Recovery dovra' distinguere intenti preparati da invii possibili, riconciliare verita' exchange, stabilire owner/sessione, non riusare identita', applicare fill una volta e ricostruire cash/cost basis coerenti. Non e' stata implementata alcuna parte di questo layer.

## 18. In-flight state contract

PLACE preparato senza ACK: `PENDING_NEW`, exchange_order_id None, filled_quantity 0; age di preparazione da created_at. Il planner produce WAIT `pending_new_exchange_ack`, non un altro PLACE. Il solo PENDING_NEW non distingue comando non inviato, inviato con ACK perso o ordine realmente assente.

CANCEL preparato: OPEN/PARTIAL con `cancel_pending=True`. Filled quantity puo' aumentare durante l'attesa e updated_at cambia; l'age cancel corretta usa l'AuditEntry del comando, non l'ultima modifica dello stato. Conferma/rifiuto cambia il lifecycle in modo esplicito. Un futuro timeout deterministico e' derivabile nel processo con local now e audit; dopo restart manca l'evidenza durevole.

`test_no_response_contract_and_cancel_age_survive_a_fill` verifica assenza di risposte, WAIT, clock separati, fill intermedio e age cancel originaria. Nessuna scadenza automatica, nessun ordine dichiarato assente per semplice silenzio.

Cancel-all senza QuoteDecision: enumerare gli active orders, oppure passare `DesiredOrderSet(symbol, ())` a OMS, pianificare/preparare/routare CANCEL per OPEN/PARTIAL. `test_cancel_all_uses_oms_primitives_without_a_quote_decision` verifica che ordini terminali siano esclusi, cancel gia' pendenti non duplicati e PENDING_NEW resti WAIT. L'ultimo non e' cancellabile prima di conoscere l'exchange ID; un futuro Risk deve bloccare nuovi PLACE e ripetere/reconciliare dopo ACK. Nessun kill switch e' stato aggiunto.

## 19. Unknown/orphan behavior

`test_unknown_order_events_fail_closed_without_store_mutation` invia i cinque tipi di risposta per client ID sconosciuti, di sessione precedente/manuali, con payload valido. Handler: ValueError esplicito; entrambi gli index OrderStore e il set fill-ID restano invariati. Wrapper auditato: RESPONSE_RECEIVED del tentativo fallito, nessun ORDER_STATE_UPDATED. Handler raw: nessuna registrazione automatica.

Exchange ID nuovo per client PENDING_NEW conosciuto, via ACK/fill valido, e' normale assegnazione iniziale. Exchange ID divergente per ordine gia' autenticato viene rifiutato; non viene adottato un ordine estraneo. Non si instrada una risposta per il solo exchange ID ignoto senza client ID. Nel feedback reale un errore unknown/unmatched invalida la run: `test_unmatched_response_invalidates_paper_run`.

Non esistono orphan adoption, registry di sessioni persistente, inventory esterna o query exchange. Reconciliation dovra' classificare questi eventi, mantenere evidence durevole e definire ownership/adoption; ignorarli o inventare uno stato sarebbe una nuova policy.

## 20. Restart-state losses

Process death perde ordini conosciuti/pendenti e index; reservation derivate; correlazioni audit; fill gia' applicati; sequence generator; AccountingState con cash, base, cost basis, realized P&L e fee; clock e market knowledge Paper; coda eventi e progressione del replay; flag failed. Il capitale disponibile non e' ricostruibile dal solo capitale iniziale.

Oggi non esiste rehydrate del runtime. Ripartire con prefix/sequence riusati puo' collidere; ripartire senza dedup puo' riapplicare un fill; ricreare cash senza history puo' perdere fee e P&L. Salvare solo gli ordini non salva la coerenza con accounting/audit/dedup. Servira' checkpoint coerente o riconciliazione autorevole con un protocollo esplicito; questo audit non definisce il protocollo.

## 21. In-memory-only state

| Componente | Stato effimero |
| --- | --- |
| OrderStore | orders_by_client_id, client_id_by_exchange_id; snapshot OrderState |
| AuditTrail | Lista ordinata di AuditEntry completi |
| processed_fill_ids | frozenset passato/restituito dal caller, non registro nel database |
| ClientOrderIdGenerator | Prefix/session e next_sequence |
| AccountingState | Snapshot immutabile conservato e sostituito dal caller |
| PaperExchange | Ordini, queue-ahead, book/top freshness e knowledge, empty-from-top, trade dedup, unmodeled opportunities, ID counters, last processed key, failed flag |
| EventQueue / SimulatedClock | Eventi pending, sequence, clock exchange |
| LocalTimeGuard | Ultimo tempo locale accettato |

Gli immutable DTO non rendono persistenti gli oggetti che li contengono. EventQueue e store pubblici non sono un controllo di accesso: mutazioni dirette fuori dalle API possono invalidare il contratto seriale.

## 22. Failure semantics

| Errore / momento | Classificazione | Comportamento / test |
| --- | --- | --- |
| Invalid DTO, quantity, capital, normalizer prima di OMS | Recoverable validation failure | Nessuna mutazione del ciclo; correggere input e riprovare. `test_snapshot_rejects_incoherent_available_budget_or_physical_capacity` |
| Piano/event preflight prima di scheduling | Recoverable validation failure | `test_runner_event_preflight_failure_is_recoverable`, `test_invalid_later_step_is_rejected_before_any_plan_execution` |
| Local regression prima di advance | Recoverable validation failure | `test_local_time_failure_happens_before_paper_advance` |
| Inconsistent state / immutable terms / fill decrease | Reject esplicito | `test_store_rejects_fill_regression_even_with_newer_timestamp`; dentro batch feedback l'errore invalida la run |
| Malformed response / unknown order / wrong exchange ID / overfill | Reject esplicito; runtime-invalidating se dentro feedback | `test_duplicate_fill_cannot_hide_wrong_exchange_identity`, unknown acceptance test, `test_unmatched_response_invalidates_paper_run` |
| Stale MarketState | Caller contract / quality limit | Quote decision non certifica freshness; report puo' classificare quality failure. `test_stale_snapshot_uses_start_exchange_time_and_threshold_boundary` |
| OMS preparation dopo prima mutazione / ID consumato | Runtime-invalidating nel decision cycle | `test_later_oms_preparation_failure_invalidates_paper_with_partial_state`, `test_oms_preparation_interrupt_preserves_partial_state_and_invalidates_paper` |
| Routing parziale | Runtime-invalidating | `test_second_routing_failure_invalidates_paper_run`, `test_routing_interrupt_preserves_prepared_and_routed_state_and_invalidates_paper` |
| Constraint source divergente nel decision cycle pubblico | **Failure non rilevata, F03 aperto** | Ordini preparati/routati su valori compatibili con entrambi i grid; manca gate trasversale prima delle mutazioni |
| Advance/trade interrotto dopo match | Runtime-invalidating, F01 corretto | `test_advance_interrupt_after_fill_invalidates_partial_batch`, `test_direct_trade_interrupt_after_fill_invalidates_run` |
| OMS fill applicato poi accounting interrotto | Runtime-invalidating, F01 corretto | `test_standalone_feedback_interrupt_after_oms_fill_invalidates_runtime` |
| Accounting failure dopo altri report applicati | Runtime-invalidating | `test_later_accounting_failure_preserves_partial_feedback_and_invalidates_context` |
| Paper gia' failed | Refuse ogni mutazione/retry | `test_s05_every_mutating_call_is_refused_after_a_failure`, `test_paper_failure_propagates_and_adapter_refuses_new_commands_and_retries` |
| Queue UNKNOWN al proprio prezzo | Conservativo / unmodeled, non runtime-invalidating | Nessun fill inventato; opportunity esplicita |

Non esiste rollback globale. State e audit gia' mutati restano visibili per diagnosi, mentre Paper failed vieta prosecuzione. Anche KeyboardInterrupt/SystemExit vengono propagati, senza convertirli in successo/report ordinario. Il raw OMS cycle da solo non e' transazionale: dopo una mutazione parziale il caller deve scartare il runtime, come fa l'orchestrazione integrata.

## 23. Closed-loop acceptance

`test_closed_loop_step_feeds_execution_state_into_next_decision` e `test_runner_uses_fill_state_to_change_next_decision` verificano il ciclo reale MarketState -> QuoteEngine -> normalizer -> OMS -> Paper -> responses -> OMS -> Accounting -> CapitalCycleSnapshot -> decisione successiva. Il replay acceptance usa dodici step sintetici con tutti questi componenti reali; non un mock del QuoteEngine.

`test_full_runtime_replay_compares_events_responses_audit_and_final_store` confronta step/eventi, risultati tipizzati, store finale e index, audit completo, ordini Paper, opportunity non modellate, ID sequence, clock locale/exchange, failed e queue residua. `test_real_closed_loop_generates_quotes_orders_fills_accounting_and_report` verifica inoltre il path research che costruisce il report. `test_delayed_ack_in_next_step_correlates_to_originating_decision` prova correlazione oltre il confine di uno step.

Accounting e fill dedup vengono riportati avanti esplicitamente, non sostituiti con inventory iniziale o available balance al posto del totale. L'input market puo' essere sintetico; questo non rende finto il loop tecnico, ne' reale la probabilita' di fill.

## 24. Float / Decimal observations

| File | Operazione | Tipo numerico | Rischio / protezione |
| --- | --- | --- | --- |
| `oms/oms_files/order_models.py`, `oms/oms_files/order_state_machine.py` | Cumulative / remaining fills | API float, Decimal(str) interno + common.quantities | Exact sum e conversione verificata; overfill rifiutato; no epsilon di completamento. |
| `oms/oms_files/order_normalizer.py` | Quantize/min-notional | Decimal grid, ritorno float; notional price*quantity float | Snap 1e-12 preesistente preservato; geometry/limiti a precisione float, non nuova conversione globale. |
| `paper_execution/paper_files/paper_exchange.py` | Queue, aggressive volume, fills | Decimal interno, float pubblico verificato | Grid canonico, limite 15 cifre significative, rifiuto non rappresentabile; same_price usa tolleranza relativa 1e-12 esistente. |
| `accounting/accounting_files/accounting_engine.py` | Cash/base/fee/cost products e cumulative realized P&L | Decimal; exact finite product + common.add_quantities dopo F02 | Prima F02 poteva perdere fee/lotti accettati a scale ampie. Corretto senza cambio di formula. |
| stesso file | Weighted average cost division | Decimal context del caller | Divisione puo' essere non terminante; precisione ordinaria preservata, nessuna promessa di cost basis razionale infinita. |
| stesso file | Unrealized / total P&L analytics | Decimal context ordinario | Valutazioni a precisione finita; richiedono mark valido; non un nuovo libro cash. |
| `accounting/accounting_files/balance_engine.py` | Residui/reservation/somme/available | Decimal esatto dopo F02 | Piccoli residui non persi contro grandi saldi; over-reservation fail closed. |
| `integration/integration_files/quote_inventory_bridge.py` | Total inventory float, fee-aware capacity | Decimal -> float verificato / conversione capacity down | Un total non esattamente rappresentabile e' rifiutato, non arrotondato; capacity non sovrastimata. |
| `integration/integration_files/capital_cycle_snapshot.py`, `integration/integration_files/oms_capital_bridge.py` | Quattro viste / budget | Snapshot typed, Decimal available | Nessun nuovo accumulo economico in float; vista strategica distinta da quella disponibile. |
| `quote_engine/quote_files/quote_engine.py`, `quote_engine/quote_files/inventory.py` | Geometry, ratios, desired notionals | Float con guardie finite | Sola lettura; scientific/economic policy numerica esistente non reinterpretata. |

Conservation test dopo quattro fill: BID 0.1/0.2 a 100, ASK 0.1/0.2 a 110, maker 0.001, taker configurato 0.5 per provare che il path usa solo maker. Stati attesi indipendenti:

| Fill | Base | Quote | Average cost | Realized P&L | Fee cumulative |
| --- | --- | --- | --- | --- | --- |
| BID 0.1 | 0.1 | 989.990 | 100.100 | 0 | 0.010 |
| BID 0.2 | 0.3 | 969.970 | 100.100 | 0 | 0.030 |
| ASK 0.1 | 0.2 | 980.959 | 100.100 | 0.979 | 0.041 |
| ASK 0.2 | 0 | 1002.937 | None | 2.937 | 0.063 |

Ogni duplicate fill e' accounting no-op; full liquidation azzera base e cost basis (None, non costo zero); incremento cash finale coincide con realized P&L senza sottrarre fee una seconda volta. Esistono anche test di purchase con inventory precedente e fill price diverso dal limit price.

### F01 — interruzioni dopo mutazione

- **FILE / COMPONENTE:** `paper_execution/paper_files/paper_exchange.py` (advance e trade diretto); `integration/integration_files/paper_feedback_cycle.py` (API standalone).
- **PROBLEMA:** guardie `except Exception` non catturavano KeyboardInterrupt/SystemExit. Un match o OMS fill poteva essere gia' applicato, senza batch restituito/accounting completo, con Paper ancora non failed e quindi riutilizzabile.
- **EVIDENZA:** tre test deterministici fallivano prima del fix; entrambi i tipi di interruzione in ciascun probe. Eventi book 1010, arrival 1040, trade 1050, ACK 1070 rispettano la EventQueue. Il feedback probe interrompe dopo OMS PARTIAL 0.4 e prima del nuovo AccountingState.
- **SEVERITA':** HIGH per silent continuation di stato tecnico parziale; non claim di perdita finanziaria live.
- **MODIFICA PROPOSTA / APPLICATA:** tre guardie ora catturano BaseException, marcano failed e rilanciano la stessa eccezione. Nessun rollback o swallowing; stesso fail-stop dei wrapper gia' presenti.
- **RISCHI:** dopo interrupt non si puo' riusare il runtime; lo stato diagnostico parziale resta visibile. Success path e reason strings invariati.
- **TEST NECESSARI / ESEGUITI:** due test in `test_paper_boundary_interrupts.py`, uno in `test_paper_feedback_interrupts.py`; 3 rossi -> verdi; full suite 2047/2047. **CLOSED**.

### F02 — arrotondamento dei termini economici accettati

- **FILE / COMPONENTE:** `accounting/accounting_files/accounting_engine.py`, `balance_engine.py`.
- **PROBLEMA:** precisione Decimal ordinaria (28 cifre) su somme/prodotti di importi finiti accettati perdeva piccoli cash/base/fee/P&L/reservation. Es.: quote 1e30, BID 1 a 100, maker 0.001 registrava fee 0.1 ma cash pari a 1e30 - 100 invece di 1e30 - 100.1.
- **EVIDENZA:** tre regressioni deterministiche rosse con context 28 e expected calcolato indipendentemente a precisione 80: BID, ASK, residual reservation/available. Include prodotto di quantity/price float da 15 cifre significativo ciascuno.
- **SEVERITA':** MEDIUM: difetto aritmetico su scale accettate, non evidenza di impatto su venue reale.
- **MODIFICA PROPOSTA / APPLICATA:** riuso di `common.quantities.add_quantities` per accumuli/differenze; helper privato con precisione locale sufficiente ai prodotti Decimal finiti. Formule, fee schedule, default e precisione delle divisioni average-cost restano gli stessi.
- **RISCHI:** risultati corretti possono essere diversi sui soli casi di rounding dimostrati; conversioni float successive continuano a rifiutare valori non rappresentabili. Nessuna garanzia di precisione illimitata delle analytics.
- **TEST NECESSARI / ESEGUITI:** i tre test `test_accounting_boundary_precision.py`; 3 rossi -> verdi; full suite 2050/2050. **CLOSED**.

### F03 — constraint provenance non verificata dal boundary pubblico

- **FILE / COMPONENTE:** `integration/integration_files/paper_decision_cycle.py`, `paper_execution/paper_files/oms_paper_adapter.py`, `paper_exchange.py`; enforcement piu' forte presente solo in `research/research_files/simulation_campaign.py`.
- **PROBLEMA:** factory comune garantisce il grid solo se il caller riutilizza la stessa configurazione. Il decision cycle riceve tre fonti separatamente e non prova l'allineamento; differenze che producono ordini sul grid comune passano silenziosamente.
- **EVIDENZA:** due probe esterni alla suite del repository, `oms_paper_constraint_probe.py::test_provenance_rejects_divergent_paper_and_oms_grids` e `oms_paper_constraint_probe.py::test_provenance_rejects_divergent_quote_and_execution_constraints`, entrambi rossi: DID NOT RAISE ValueError. Oggetti e API reali, nessun bypass EventQueue/matching, nessuna modifica al runtime storico. Log task-local `oms_paper_constraint_red.log`: **2 failed**. Non vengono confusi con i 2057 test passanti del runner.
- **SEVERITA':** MEDIUM, boundary acceptance defect; non claim di impatto live. Invariant richiesto: una fonte di execution constraints canonica oppure rifiuto esplicito della discrepanza prima di preparazione/routing.
- **MODIFICA PROPOSTA:** un task esplicito che stabilisca e testi il contratto comune di configurazione del runtime. Preflight instrument vs execution quote constraints e binding/verifica Paper vs OMS amount grid, prima di mutare OMS/Paper. Non utilizzare accesso ad attributi privati come garanzia pubblica e non spostare policy nel QuoteEngine. Nessuna nuova API, metadata o policy trasversale viene aggiunta qui.
- **RISCHI:** nuovi vincoli di costruzione/API e nuova semantica di rifiuto devono essere definiti; non sono una correzione di arithmetic/fail-stop gia' previsto. Cambiare tale contratto implicitamente contrasterebbe la bug policy di questo audit. Il solo percorso canonico verde non chiude il difetto generale.
- **TEST NECESSARI:** portare entrambi i probe a regressioni del repository quando viene definita la correzione; provare anche min amount/min notional, wrong symbol, zero/default espliciti, stessa fonte valida e assenza di mutazioni prima del rifiuto. **OPEN — blocca il freeze**.

I probe restano come evidenza esterna, senza test skipped/xfail e senza introdurre deliberatamente una suite repository rossa. Reproduzione task-local: `python -B -m pytest -p no:cacheprovider oms_paper_constraint_probe.py -q`. Il file e il log sono nella directory del task di audit esterna al checkout; il report finale ne fornisce un collegamento. Configurazioni essenziali per riprodurli con le fixture `integration/integration_tests/test_paper_decision_cycle.py`:

```python
instrument = InstrumentConstraints(0.01, 0.0)
execution = ExecutionConstraints(instrument, 0.1, 0.1)
# Probe 1: factory Paper da replace(execution, amount_step=0.01),
#          decision cycle con execution originale.
# Probe 2: factory Paper da execution originale,
#          decision cycle con replace(instrument, tick_size=0.02).
# Entrambi: run_paper_decision_cycle prepara e routa PLACE;
#          pytest.raises(ValueError) non vede alcuna eccezione.
```

## 25. Scientific limitations

"Tutti i risultati Paper sono tecnici, non evidenza economica; il modello di coda non e' mai stato calibrato su fill reali."

Deterministic paper correctness != realistic fill probability. Paper P&L != demonstrated edge. Queue model != calibrated market truth. Replay determinism != live execution validity.

Questa acceptance non valida real maker fill probability, real exchange latency, queue calibration, adverse-selection calibration, profitability o live correctness. UNKNOWN resta una mancanza di osservazione, non coda nota pari a zero. Zero level autorevole puo' ripristinare empty; un positive snapshot non inventa una posizione FIFO sconosciuta: `test_zero_level_restores_unknown_queue_for_resting_and_new_orders`, `test_positive_snapshot_does_not_invent_an_unknown_fifo_position`.

## 26. Known gaps

Ogni riga usa il formato finding: componente, problema, evidenza, severita', modifica proposta, rischio e test futuri. Non sono bug corretti in silenzio o nuove feature introdotte dall'audit.

| ID / FILE-COMPONENTE | PROBLEMA / EVIDENZA | SEVERITA' | MODIFICA PROPOSTA | RISCHI / TEST NECESSARI |
| --- | --- | --- | --- | --- |
| G01 / OrderStore, AuditTrail, fill IDs, generator, AccountingState, Paper | Solo memoria; nessun checkpoint/recovery path nei sorgenti | INFO, limite di scope | Future persistence/reconciliation con snapshot coerenti | Restart perde dedup/capital/ownership; richiede crash/replay/exactly-once tests. |
| G02 / planner, audit | Waiting/uncertain/unknown assenti; age derivabile ma niente timeout | INFO | Future sync-state/timeout policy | Silenzio non prova assenza ordine; test ACK perso e invio incerto. |
| G03 / Risk/cancel-all | CANCEL primitive disponibili; PLACE veto e kill switch mancanti | INFO | Future interlock Risk fuori QuoteEngine | Pending senza ACK non cancellabile subito; test race veto/ACK/cancel. |
| G04 / execution handler | Unknown order exception, nessuna orphan/session adoption | INFO | Future ownership/reconciliation policy | Non assumere un manual/previous-session order del bot; test collision/session boundary. |
| G05 / fill dedup | frozenset non durevole, non indice fill-ID -> payload globale | INFO | Future authenticated/durable dedup | Collisioni fra payload/ordini richiedono owner/session e consistency policy; test recovery/collision. |
| G06 / store ownership | Dizionari mutabili, nessun revision CAS | LOW, limite del contratto seriale | Future orchestrazioni devono preservare owner e snapshot corrente; eventuale concurrency hardening con task esplicito | Same-ms fabricated snapshots fuori contratto non garantiti; test concorrenza se supportata. |
| G07 / PaperLatencyConfig | Decision latency separata assente | INFO, Fill Model parziale | Modellarla solo in futuro task di realismo | Non attribuire delay exchange al tempo decisione; test decision/feed timing. |
| G08 / FeeSchedule / execution | Taker_rate presente ma taker execution assente | INFO | Futuro path/liquidity classification esplicito | Non dichiarare taker coverage dal campo; test side/liquidity/fee solo se implementato. |
| G09 / research metrics e Paper | Entry edge autonomo parziale; L2/L3 non dimostrati | INFO, limite scientifico | Future evidence/captured replay/calibration fuori audit | Report sintetico non prova edge; test data provenance e calibrazione futura. |
| G10 / market caller e analytics | Freshness/veto del caller; float geometry e finite Decimal division/valuation | LOW, limiti espliciti | Future Risk data usability e precision policy documentata | Missing mark non zero; stale snapshot non autorizza live; test futurepolicy senza cambiare QuoteEngine. |

Non si garantisce correctness a fronte di mutazione diretta degli interni o di violazione delle precondizioni di identita'. Nessuno di questi limiti viene reinterpretato come un sistema live o restart-safe gia' disponibile. F01/F02 sono correctness defect chiusi con red evidence e fix separati. F03 e' un boundary defect **aperto**, separato da questa lista di futuri gap; non viene nascosto nella categoria FROZEN WITH DOCUMENTED GAPS.

## 27. Test evidence

I nomi univoci delle matrici indicano queste suite/moduli. Ogni test dichiarato COVERED compare nella raccolta finale e viene eseguito, non solo individuato nei sorgenti.

| Prefisso | Moduli test |
| --- | --- |
| `oms/oms_tests/` | `test_oms_boundary_acceptance.py`, `test_order_state_machine.py`, `test_oms_hardening.py`, `test_execution_handler.py`, `test_command_preparer.py`, `test_oms_replay.py`, `test_audit_trail.py` |
| `paper_execution/paper_tests/` | `test_oms_paper_adapter.py`, `test_paper_exchange.py`, `test_paper_exchange_fixes.py`, `test_paper_freeze_regressions.py`, `test_paper_boundary_interrupts.py` |
| `accounting/accounting_tests/` | `test_accounting_boundary_precision.py`, `test_accouting_engine.py`, `test_accounting_execution_bridge.py`, `test_accounting_pnl.py`, `test_balance_engine.py` |
| `integration/integration_tests/` | `test_execution_boundary_acceptance.py`, `test_paper_feedback_interrupts.py`, `test_capital_cycle_snapshot.py`, `test_paper_decision_cycle.py`, `test_paper_feedback_cycle.py`, `test_paper_closed_loop.py`, `test_paper_simulation_runner.py`, `test_quote_inventory_bridge.py` |
| `research/research_tests/` (nessuna modifica) | `test_simulation_campaign.py`, `test_simulation_report.py`, `test_simulation_metrics.py` |

Indice puntuale dei test nominati nelle matrici e nei risultati; i percorsi seguenti disambiguano i nomi e sono stati controllati sulla raccolta e sul log della suite completa.

| File test | Test nominati |
| --- | --- |
| `accounting/accounting_tests/test_accounting_boundary_precision.py` | `test_ask_preserves_exact_cash_realized_pnl_and_fee_at_wide_scales`<br>`test_bid_preserves_exact_cash_base_fee_and_notional_at_wide_scales`<br>`test_reservations_and_available_balance_preserve_small_residual_terms` |
| `integration/integration_tests/test_capital_cycle_snapshot.py` | `test_active_orders_and_available_balance_are_read_exactly_once`<br>`test_cancel_pending_orders_keep_bid_and_ask_reservations`<br>`test_later_order_store_changes_do_not_mutate_captured_views`<br>`test_over_reserved_capital_fails_closed_on_either_side`<br>`test_snapshot_rejects_incoherent_available_budget_or_physical_capacity` |
| `integration/integration_tests/test_execution_boundary_acceptance.py` | `test_each_fill_conserves_accounting_and_duplicate_response_is_noop`<br>`test_full_runtime_replay_compares_events_responses_audit_and_final_store` |
| `integration/integration_tests/test_paper_closed_loop.py` | `test_closed_loop_step_feeds_execution_state_into_next_decision`<br>`test_delayed_ack_in_next_step_correlates_to_originating_decision` |
| `integration/integration_tests/test_paper_decision_cycle.py` | `test_existing_funded_bid_is_kept_despite_lower_available_balance`<br>`test_later_oms_preparation_failure_invalidates_paper_with_partial_state`<br>`test_oms_preparation_interrupt_preserves_partial_state_and_invalidates_paper`<br>`test_quote_engine_receives_total_inventory_and_executable_capacity`<br>`test_routing_interrupt_preserves_prepared_and_routed_state_and_invalidates_paper`<br>`test_second_routing_failure_invalidates_paper_run` |
| `integration/integration_tests/test_paper_feedback_cycle.py` | `test_later_accounting_failure_preserves_partial_feedback_and_invalidates_context`<br>`test_local_time_failure_happens_before_paper_advance`<br>`test_unmatched_response_invalidates_paper_run` |
| `integration/integration_tests/test_paper_feedback_interrupts.py` | `test_standalone_feedback_interrupt_after_oms_fill_invalidates_runtime` |
| `integration/integration_tests/test_paper_simulation_runner.py` | `test_invalid_later_step_is_rejected_before_any_plan_execution`<br>`test_runner_event_preflight_failure_is_recoverable`<br>`test_runner_uses_fill_state_to_change_next_decision` |
| `oms/oms_tests/test_audit_trail.py` | `test_audit_trail_rejects_timestamp_moving_backward`<br>`test_resolve_response_decision_id_uses_place_for_fill_after_cancel` |
| `oms/oms_tests/test_command_preparer.py` | `test_prepared_place_prevents_duplicate_place_on_next_oms_cycle` |
| `oms/oms_tests/test_execution_handler.py` | `test_duplicate_fill_is_not_exposed_as_applied_fill_twice`<br>`test_fill_before_ack_accepts_order_and_late_ack_is_noop` |
| `oms/oms_tests/test_oms_boundary_acceptance.py` | `test_cancel_all_uses_oms_primitives_without_a_quote_decision`<br>`test_complete_lifecycle_transition_matrix`<br>`test_no_response_contract_and_cancel_age_survive_a_fill`<br>`test_recorded_replay_matches_complete_logical_reference`<br>`test_unknown_order_events_fail_closed_without_store_mutation` |
| `oms/oms_tests/test_oms_hardening.py` | `test_diff_is_deterministic_under_both_input_permutations`<br>`test_duplicate_fill_cannot_hide_wrong_exchange_identity`<br>`test_replace_waits_then_places_latest_desired_after_confirmation`<br>`test_store_rejects_exchange_clock_regression_without_comparing_local_clock`<br>`test_store_rejects_fill_regression_even_with_newer_timestamp` |
| `oms/oms_tests/test_order_state_machine.py` | `test_accept_order_moves_pending_new_to_open`<br>`test_apply_fill_accepts_exchange_time_earlier_than_local_update`<br>`test_apply_fill_moves_partial_to_filled`<br>`test_apply_fill_rejects_earlier_local_timestamp`<br>`test_apply_fill_rejects_overfill`<br>`test_confirm_cancel_moves_open_to_cancelled`<br>`test_decimal_fill_sum_completes_order`<br>`test_exchange_event_time_keeps_the_latest_seen`<br>`test_late_cancel_confirmation_does_not_override_filled`<br>`test_late_fill_completing_cancelled_order_becomes_filled`<br>`test_late_partial_fill_after_cancel_updates_quantity_and_stays_cancelled`<br>`test_partial_fill_preserves_cancel_pending`<br>`test_reject_cancel_clears_cancel_pending`<br>`test_reject_order_moves_pending_new_to_rejected` |
| `paper_execution/paper_tests/test_oms_paper_adapter.py` | `test_cancel_retry_schedules_no_duplicate_events_including_after_completion`<br>`test_factory_copies_each_symbol_amount_step_from_oms_constraints`<br>`test_fill_before_ack_infers_acceptance_and_late_ack_is_idempotent_on_both_sides`<br>`test_local_time_guard_allows_equal_times_and_rejects_earlier_without_state_change`<br>`test_local_time_guard_remap_shares_the_clock_with_oms_cycles`<br>`test_non_fill_response_remapping_changes_only_local_time_and_preserves_none`<br>`test_paper_failure_propagates_and_adapter_refuses_new_commands_and_retries`<br>`test_place_retry_schedules_no_duplicate_events_before_or_after_ack` |
| `paper_execution/paper_tests/test_paper_boundary_interrupts.py` | `test_advance_interrupt_after_fill_invalidates_partial_batch`<br>`test_direct_trade_interrupt_after_fill_invalidates_run` |
| `paper_execution/paper_tests/test_paper_exchange.py` | `test_aggressive_trade_consumes_queue_ahead_without_filling_order`<br>`test_aggressive_trade_generates_partial_fill_after_consuming_queue`<br>`test_full_fill_wins_cancel_race_and_cancel_is_rejected`<br>`test_partial_fill_during_cancel_pending_then_cancel_removes_remaining_quantity`<br>`test_unknown_queue_trade_is_recorded_as_unmodeled_without_mutating_order` |
| `paper_execution/paper_tests/test_paper_exchange_fixes.py` | `test_event_queue_orders_same_ms_by_priority_then_sequence`<br>`test_g01_off_grid_order_quantity_is_rejected`<br>`test_r01_trade_before_arrival_cannot_fill_and_consumes_the_level`<br>`test_r03_trade_before_cancel_effective_is_not_omitted`<br>`test_r12_market_event_queued_after_its_ms_was_processed_is_rejected`<br>`test_s01_volume_absorbed_by_our_better_bid_does_not_also_deplete_the_level`<br>`test_s02_direct_trade_must_be_at_the_current_exchange_time`<br>`test_s05_every_mutating_call_is_refused_after_a_failure`<br>`test_same_ms_trade_is_processed_before_cancel_effective` |
| `paper_execution/paper_tests/test_paper_freeze_regressions.py` | `test_paper_uses_the_oms_execution_constraint_amount_step`<br>`test_positive_snapshot_does_not_invent_an_unknown_fifo_position`<br>`test_same_ms_contradiction_is_unknown_in_both_insertion_orders_and_sides`<br>`test_zero_level_restores_unknown_queue_for_resting_and_new_orders` |
| `research/research_tests/test_simulation_campaign.py` | `test_mismatched_symbol_tick_and_amount_grid_are_isolated_episode_failures`<br>`test_real_closed_loop_generates_quotes_orders_fills_accounting_and_report`<br>`test_runtime_rejects_mismatched_constraints_and_invalid_config_types` |
| `research/research_tests/test_simulation_metrics.py` | `test_markout_samples_by_horizon_for_bid_and_ask`<br>`test_post_fill_move_separates_entry_edge_from_adverse_selection` |
| `research/research_tests/test_simulation_report.py` | `test_report_matches_existing_analytics_and_accounting_without_double_fees`<br>`test_stale_snapshot_uses_start_exchange_time_and_threshold_boundary` |

Nuovi test: **13 funzioni in 5 moduli**, nessun test esistente modificato:

| Modulo | Test aggiunti |
| --- | --- |
| `test_paper_boundary_interrupts.py` | `test_advance_interrupt_after_fill_invalidates_partial_batch`; `test_direct_trade_interrupt_after_fill_invalidates_run` |
| `test_paper_feedback_interrupts.py` | `test_standalone_feedback_interrupt_after_oms_fill_invalidates_runtime` |
| `test_accounting_boundary_precision.py` | `test_bid_preserves_exact_cash_base_fee_and_notional_at_wide_scales`; `test_ask_preserves_exact_cash_realized_pnl_and_fee_at_wide_scales`; `test_reservations_and_available_balance_preserve_small_residual_terms` |
| `test_oms_boundary_acceptance.py` | `test_complete_lifecycle_transition_matrix`; `test_no_response_contract_and_cancel_age_survive_a_fill`; `test_cancel_all_uses_oms_primitives_without_a_quote_decision`; `test_recorded_replay_matches_complete_logical_reference`; `test_unknown_order_events_fail_closed_without_store_mutation` |
| `test_execution_boundary_acceptance.py` | `test_full_runtime_replay_compares_events_responses_audit_and_final_store`; `test_each_fill_conserves_accounting_and_duplicate_response_is_noop` |

Validazione finale, ciascun comando in un processo separato, senza cache pytest:

| Comando | Esito |
| --- | --- |
| `python -B -m pytest -p no:cacheprovider oms/oms_tests -q` | 202 passed |
| `python -B -m pytest -p no:cacheprovider paper_execution/paper_tests -q` | 210 passed |
| `python -B -m pytest -p no:cacheprovider accounting/accounting_tests -q` | 55 passed, 5 subtests passed |
| `python -B -m pytest -p no:cacheprovider integration/integration_tests -q` | 82 passed |
| Quattro suite combinate, seed 0 | 549 passed, 5 subtests passed |
| Quattro suite combinate, seed 12345 | 549 passed, 5 subtests passed |
| Cross-seed replay tipizzato, interpreti separati 0/12345 | PASS: dodici step, 126 AuditEntry e intero stato/queue/response semanticamente uguali |
| `python -B run_tests.py` | 2057/2057, OK, 154.426 s |

Evidenza task-local esterna al repository: `oms_paper_before.json`, `oms_paper_inventory.json`, baseline full/hashseed log, `oms_paper_interrupts_red.log`, `oms_paper_fix_focused.log`, `oms_paper_fix_full.log`, `oms_paper_accounting_red.log`, `oms_paper_arithmetic_focused.log`, `oms_paper_arithmetic_full.log`, log finali individuali/hashseed/full, `oms_paper_cross_seed.py`/log, `oms_paper_constraint_probe.py` e `oms_paper_constraint_red.log`. Gli expected delle regressioni non derivano dal valore restituito dalla funzione sotto test. Non sono stati committed log o output di ricerca. I due probe F03 restano rossi e sono riportati esplicitamente; la suite completa verde non significa gate universale superato.

Files modificati: quattro file produzione (due fail-stop, due accounting aritmetico), cinque nuovi file test, questo documento: **10 file**. Nessun altro source o test esistente modificato. Ogni correzione e' stata seguita dalla suite completa prima del suo commit; acceptance e' separata.

## 28. Final freeze verdict

**NOT FROZEN**.

F01/F02 sono chiusi. **F03 rimane aperto**: il public decision cycle non soddisfa il gate di provenance/fail-closed richiesto. Anche se il percorso canonico e le suite esistenti sono verdi, non si certifica l'intero boundary come substrate congelato prima di chiudere questa discrepanza con un contratto esplicito e regressioni verdi. Nessun redesign o nuovo hook trasversale e' stato introdotto per forzare un verdetto positivo.

Restano mancanti persistence/restart recovery, reconciliation/ownership, in-flight timeout/sync-state, Risk veto/kill switch e durable dedup. Il Fill Model e' L1 con decision latency e taker path assenti; entry edge autonomo parziale; niente calibration/captured-live acceptance. Il documento non autorizza uso live/production.

Nessun test indebolito o cancellato; nessun comportamento valido cambiato senza regressione dimostrata; nessuna formula/default/reason string cambiata; nessun refactor speculativo. Modifiche utente e file preesistenti preservati, nessun segreto o research output committed.

`python -B run_tests.py: 2044 -> 2057`
