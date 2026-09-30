# Stark Project context

Verified: 2026-10-01 · code HEAD `5ef7712` · 732 offline tests passed.

Stark Project uses market making as a laboratory for science, engineering and capital research. Main project: `trading_bot`. Current skill focus: deterministic execution architecture, state machines and quantitative validation. Project purpose follows the roadmap; implementation status follows the code.

## Read in this order

1. [CURRENT_STATE.md](CURRENT_STATE.md): implemented versus planned work, checkpoint.
2. [ARCHITECTURE.md](ARCHITECTURE.md): ownership, dependencies and actual pipelines.
3. [INTERFACES.md](INTERFACES.md): fields, clocks, errors and adapter obligations.
4. [DECISIONS.md](DECISIONS.md): preserve existing economic/execution rules.
5. [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md): modeling limits and integration gaps.
6. [TEST_STATUS.md](TEST_STATUS.md): coverage, counts and commands.

## Repository / files to inspect

| Work | Implementation files; corresponding test directory |
| --- | --- |
| Market data | `market_data/market_files/{mexc_client,market_state,market_observer}.py`; `market_data/market_tests/` |
| Pair selection | `pair_selection/selector_files/{market_universe_updated,pair_metrics_updated,pair_selector}.py`; `pair_selection/selector_tests/` |
| Quote policy | `quote_engine/quote_files/{quote_engine,inventory,volatility,sizing}.py`; `quote_engine/quote_tests/` |
| OMS | `oms/oms_files/{oms_engine,order_normalizer,diff_engine,action_planner,command_preparer,order_models,order_store,order_state_machine,execution_response,execution_response_handler,audit_trail}.py`; `oms/oms_tests/` |
| Paper | `paper_execution/paper_files/{paper_exchange,paper_models,event_queue,book_state,clock}.py`; `paper_execution/paper_tests/` |
| Future accounting/P&L | `oms/oms_files/{execution_response,execution_response_handler,order_models}.py`, `common/quantities.py`, `quote_engine/quote_files/inventory.py`, `paper_execution/paper_files/paper_exchange.py`; no accounting package exists. |
| Quote capture / research | `replay/replay_files/{replay_capture,replay_models,replay_recorder}.py`; `research/research_files/{directional_signals,directional_validation}.py` |

Brace notation lists individual filenames, not Python module names.

## Source budget and maintenance

- Upload these **7 Markdown files** as Project Sources: 7/25 slots, leaving 18 for task-specific code/data. They describe the repository; they do not authorize strategy changes.
- Phase: OMS/Paper components implemented; closed-loop OMS → Paper → inventory/P&L integration remains to build.
- Code/tests at the stated HEAD outrank historical summaries. Roadmap goals and old OMS/Paper "NEXT" labels are not current implementation facts.
- No formal freeze/release tag was found. A tested baseline does not establish calibrated fills or profitability.
- Update CURRENT_STATE and TEST_STATUS after phase/test changes; update contracts/decisions/limits after behavioral changes. Refresh snapshot headers and check consistency together.
