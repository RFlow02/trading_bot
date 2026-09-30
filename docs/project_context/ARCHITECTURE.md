# Architecture

Verified: 2026-10-01 · code HEAD `5ef7712`. Status/counts: [CURRENT_STATE.md](CURRENT_STATE.md).

## Components and authoritative state

| Package / state owner | Responsibility and key files |
| --- | --- |
| `market_data` / raw state, deques | `market_files/mexc_client.py`: five tasks per symbol (ticker/depth/trade/flow/volatility), readiness/freshness/task supervision. `market_state.py`: `MarketState` snapshots. `market_observer.py`: buffers, profiles, proxy markouts and optional snapshot callback. |
| `pair_selection` / window results | `selector_files/market_universe_updated.py`: eligibility/budget/prescreen. `pair_metrics_updated.py`: exchange-independent measurements. `pair_selector.py`: `PairProfile`, `SelectorConfig`, hard gates and cohort ranking via `select_pairs()`. |
| `research` / analysis outputs | `research_files/directional_signals.py`, `directional_validation.py`: Flow/OBI and forward-return diagnostics, not directional quoting. |
| `quote_engine` / no execution state | `quote_files/quote_engine.py`: pure `generate_quotes()` → `QuoteDecision`; `inventory.py`, `volatility.py`, `sizing.py` adjust policy. `InventoryState` is an input snapshot, not a fill ledger. |
| `oms` / `OrderStore` | `oms_files/oms_engine.py`: reconcile/plan/prepare. `order_state_machine.py`: transitions. `execution_response_handler.py`: reports. Caller owns fill-ID dedup state; `AuditTrail` owns chronological in-memory evidence. |
| `paper_execution` / venue truth | `paper_files/paper_exchange.py`: orders/queues/trade dedup/failed flag. `book_state.py`: `PaperBookState` levels/TOP/traded-volume ledger. `event_queue.py` and `clock.py`: event ordering/exchange clock. |
| `replay` / quote evaluations | `replay_files/replay_capture.py`: `ReplayCapture`, `build_replay_hook()`. `replay_models.py`: frames/session/config registries. `replay_recorder.py`: JSON/JSONL storage; no raw-market execution replay driver. |
| `common` | `numbers.py`: numeric validation. `quantities.py`: exact fill arithmetic/completion and checked float conversion shared by OMS/Paper. |

```mermaid
flowchart LR
  X[CCXT Pro / MEXC] --> M[Streams / MarketState]
  U[Universe shortlist] --> O[Observer / profiles]
  M --> O
  O --> S[Pair Selector / research]
  M --> Q[Quote Engine]
  Q --> N[Order normalization]
  N --> OMS[OMS / prepared commands]
  OMS -. adapter missing .-> P[PaperExchange / EventQueue]
  P --> R[ExecutionResponse]
  R --> H[OMS handler / OrderStore]
  R -. future unique-fill accounting .-> I[Inventory / P&L ledger missing]
  I -. future feedback .-> Q
  Q --> C[Optional quote capture]
```

Solid arrows are implemented interfaces, not an already-connected service. Paper imports the OMS response DTO, not its store. Quote policy imports the `MarketState` DTO, not exchange transport. Observer calls metrics/research; selector/research depend on neutral metrics. Generic numeric rules remain in `common`.

## Actual execution paths

- Live research: `market_data/market_tests/test_live_multi_profile.py` loads metadata/tickers → shortlist → `observe_pair_profiles()` → proxy markout reports → `select_pairs()`. It does not execute OMS/Paper orders.
- Deterministic components/tests: `generate_quotes()` → `normalize_quote_decision()` → `run_oms_cycle()` → prepared commands; reports update OMS through `apply_execution_response()` or its audited wrapper.
- Paper tests schedule typed market/order events and call `advance_to()`; direct trades share matching/ledger logic. Paper→OMS tests manually route responses.
- Observer's optional callback can capture quotes via `build_replay_hook()`. Existing live demos do not wire that hook into an OMS/Paper service.

## State machines and clocks

- OMS: `PENDING_NEW → OPEN/PARTIAL/FILLED` or `REJECTED`; cancellation uses separate `cancel_pending`, then `CANCELLED`. Authentic late fills can update CANCELLED and complete it; never revive it to OPEN.
- Paper: `PENDING_ARRIVAL → RESTING → FILLED`, or `RESTING → CANCEL_PENDING → REMOVED/FILLED`. ACK changes report knowledge/timing, not venue lifecycle status.
- `LEVEL/EMPTY/UNKNOWN` describes computed market knowledge; `PaperOrder.queue_initialized/queue_ahead_quantity` holds simulated FIFO knowledge. Dynamic cycle metrics separately use `WAITING/BID_HIT/ASK_HIT`.
- Paper clock, scheduling and order submitted/arrival/ACK/cancel times are exchange milliseconds. Feed/report delays belong outside matching.
- Market state keeps exchange and local receive/observation ms separately. Observer samples/proxy fill times use local seconds; entry-mid lookup uses exchange ms.
- OMS creation/update/processing timestamps are local, monotonic per order; audit chronology is global to its trail. `last_exchange_event_ms` is separate max-seen metadata.

## Boundaries

Quote Engine must not supervise freshness, execute orders, simulate queues, account for fills or manage risk. OMS must not infer venue truth from prepared intent or simulate fills. Paper must not select markets, generate quotes, add feed latency or update balances/P&L. Flow-quality/Flow/OBI diagnostics do not classify wash trading or establish profitability. Risk/capital/recovery are separate future layers.
