# ER05-B — Riuso dei test, delta minimo

L'ispezione precede la scrittura del package. I test elencati restano invariati e verranno eseguiti nelle regressioni pertinenti.

| Copertura già presente | Riferimento esistente | Delta ER05-B |
|---|---|---|
| Closed loop Quote → OMS → Paper → Accounting | integration/integration_tests/test_paper_closed_loop.py::test_closed_loop_step_feeds_execution_state_into_next_decision; test_risk_paper_closed_loop.py::test_partial_fill_updates_next_risk_position_without_resetting_baselines | Questi setup quotano un livello; nuovo ciclo di tre livelli con BUY → SELL → nuovo BUY e expected contabili esatti |
| Fill e Accounting exactly-once | accounting/accounting_tests/test_paper_oms_accounting_integration.py; integration/integration_tests/test_execution_boundary_acceptance.py::test_each_fill_conserves_accounting_and_duplicate_response_is_noop | Verifica identità di quattro fill reali nella sequenza multibanda e duplicato proveniente dal Paper; nessun nuovo test unitario dell'Accounting |
| Covered partial KEEP | oms/oms_tests/test_diff_engine.py::test_diff_orders_keeps_partially_filled_order_when_desired_unchanged | KEEP reale nel closed loop con quote target positivo e inventario aggiornato, mantenendo ID/arrivo di più livelli |
| Riserve pending/cancel e capitale | integration/integration_tests/test_capital_cycle_snapshot.py; oms/oms_tests/test_pre_trade_capital.py | Verifica delle riserve aggregate durante la transizione di una ladder e feedback prima/dopo fill/cancel |
| Volume condiviso e cancel race | paper_execution/paper_tests/test_paper_exchange_fixes.py; test_paper_exchange.py; test_oms_paper_full_loop.py | Trade attraversa tre quote generate dal Quote Engine; coda zero/.2 e quantità osservate attraverso Accounting, con capitale comune |
| Risk single pass, kill, latch e baseline | integration/integration_tests/test_risk_paper_closed_loop.py; test_risk_capital_snapshot.py; risk/risk_tests | Riuso; i nuovi scenari mantengono Risk enabled e verificano ALLOW, baseline/latch carried e limiti della fixture |
| Vincoli quantità/provenance/fail-stop/unknown | integration/integration_tests/test_execution_constraint_provenance.py; paper_execution/paper_tests/test_paper_freeze_regressions.py; integration/integration_tests/test_risk_paper_failures.py | Riuso, nessuna duplicazione di ogni caso di errore |

Il package sperimentale è separato da research/research_tests e non cambia il loader run_tests.py. La suite completa storica non raccoglie i nuovi casi: vengono eseguiti esplicitamente e riportati separatamente. Non sommare i conteggi come se fossero una raccolta unica, né aggiungere skip/xfail per mascherare un gap.
