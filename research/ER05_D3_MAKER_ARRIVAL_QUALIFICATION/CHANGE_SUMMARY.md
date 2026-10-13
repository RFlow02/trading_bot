# ER05-D3 — Diff minimo dei moduli produttivi

Diff completi rispetto a `389e8fc`: [results/PRODUCTION_DIFF.patch](results/PRODUCTION_DIFF.patch) per i moduli
produttivi, [results/RESEARCH_HARNESS_DIFF.patch](results/RESEARCH_HARNESS_DIFF.patch) per l'harness di ricerca.

## Fase A — compatibilità frozen (Integration)

| File | Modifica |
|---|---|
| `integration/integration_files/paper_decision_cycle.py` | `run_paper_decision_cycle` torna alla firma frozen e delega a `_run_paper_decision_cycle(..., projected_inventory_guard=True)`. Il percorso senza Risk chiama il builder dello snapshot con i tre argomenti frozen; la tupla della guardia è verificata contro lo snapshot (`_require_snapshot_tuple`) prima di ogni effetto. Percorso Risk invariato |
| `integration/integration_files/paper_closed_loop.py` | `run_paper_closed_loop_step` torna alla firma frozen e delega a `_run_paper_closed_loop_step(..., projected_inventory_guard=True)`. Nuovo `run_historical_unguarded_paper_closed_loop_step(**arguments)`, research-only, per riprodurre ER05-C/D1. Il percorso protetto chiama ancora `run_paper_decision_cycle` per nome |

Nessuna modifica a OMS, Risk, Accounting, Recovery, Quote Engine, strategie o Pair Selector. La logica della guardia
ER05-D2 (`pre_trade_capital.py`, `oms_engine.py`, `risk_gate.py`) è invariata.

## Fase B — arrivo maker-only (PaperExchange)

| File | Modifica |
|---|---|
| `paper_execution/paper_files/paper_models.py` | `PaperOrderStatus.REJECTED`, terminale, con invarianti: nessuna identità exchange, nessun fill, coda o cancel. Nuovi `PlaceArrivalPolicy` (`HISTORICAL_REST`, `MAKER_ONLY_REJECT_CROSSED`), `MakerArrivalStatus` e `MakerArrivalAssessment` |
| `paper_execution/paper_files/paper_exchange.py` | Parametro keyword-only `place_arrival_policy`, default `HISTORICAL_REST`, validato. Ogni PLACE_ARRIVAL è valutato con `_assess_maker_arrival` e registrato (`maker_arrival_assessments()`). In modalità maker-only un arrivo `CROSSED` diventa REJECTED senza entrare in book; al tempo dell'ACK emette `ORDER_REJECTED` con motivo `post_only_would_cross` e senza `exchange_order_id`. Matching, coda, trade-through, cancel race e modalità storica invariati |
| `paper_execution/paper_files/oms_paper_adapter.py` | `create_paper_exchange(..., *, place_arrival_policy=HISTORICAL_REST)` inoltra la modalità |

Regole di valutazione all'arrivo, in tempo exchange e solo con dati già elaborati:

- **Top.** Si usa il top fresco (`max_book_age_ms`), lo stesso criterio della conoscenza della coda.
- **`CROSSED`.** Il top fresco viene incrociato (`FRESH_TOP_CROSSED`) o toccato (`FRESH_TOP_LOCKED`), oppure un
  livello opposto più recente del top mostra liquidità al nostro prezzo o migliore (`NEWER_OPPOSITE_LEVEL`).
- **`UNVERIFIABLE`.** Top assente (`TOP_UNAVAILABLE`) o scaduto (`TOP_STALE`); livello opposto con liquidità nello
  stesso ms del top che lo contraddice (`SAME_MS_OPPOSITE_LEVEL_CONFLICT`); touch incrociato svuotato dopo il top
  (`CROSSING_TOP_LEVEL_REMOVED_AFTER_TOP`). L'ordine resta in book, come nel modello storico, e l'incertezza è
  registrata.
- **`PASSIVE`.** Tutti gli altri casi (`FRESH_TOP_PASSIVE`).

## Test collegati al runner standard

| File | Contenuto |
|---|---|
| `integration/integration_tests/test_er05d3_frozen_contracts.py` | Import di `FrozenContractRepairTests` (6 test) |
| `paper_execution/paper_tests/test_er05d3_maker_arrival.py` | Import di `PaperArrivalTests` e `ClosedLoopRejectTests` (12 test) |

## Harness di ricerca

| File | Modifica |
|---|---|
| `research/ER05_C_ETH_STATEFUL_REPLAY/replay.py` | Fase A: `projected_inventory_guard=False` usa l'entry point storico esplicito. Fase B: `place_arrival_policy` opzionale; quando è passato, l'header lo registra e ogni PLACE_ARRIVAL riporta la valutazione Paper. Senza argomenti le tracce C/D1 e D2 sono byte-identiche |
| `research/ER05_C_ETH_STATEFUL_REPLAY/summarize.py` | Esito ordine `REJECTED` quando esiste un `ORDER_REJECTED`; nessun effetto sulle tracce storiche |
| `research/ER05_D2_PROJECTED_INVENTORY_GUARD/test_integration.py` | Unico test esistente adattato: assenza dell'opt-out pubblico e letture 1/2 (vedi `PHASE_A_FROZEN_FIXES.md`) |

Non sono stati modificati report, risultati o manifest storici. Restano fuori dal commit le modifiche utente
preesistenti (`run_tests.py`, `pair_selection/selector_files/market_universe_updated.py`) e la cartella
`Claude outputs/`.
