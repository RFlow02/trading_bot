# Risk Engine v1 — Decomposizione R3

Stato: **DECOMPOSIZIONE CONGELATA**, 2026-10-07. R1, R2 e R3.1–R3.5 sono completati;
questo run implementa solo R3.5. Ogni run richiede test verdi e commit separato
prima del successivo. Riferimento normativo: `RISK_ENGINE_V1_SPEC.md`.
Le interfacce R3.6 sotto sono proposte per quel run; responsabilita',
provenienza e invarianti sono congelati. Nessun default numerico di policy.

## 1. Sequenza dei sei run

### R3.1 — MarketState -> MarketInputs

Modulo: `integration/integration_files/risk_market_inputs.py`.

```python
build_market_inputs(market_state: MarketState) -> MarketInputs
build_mark_price(market_state: MarketState) -> Reading[Decimal]
```

Legge solo MarketState, produce i sette reading di mercato e il mark per R3.2.
Nessun clock, rete, OrderStore, AccountingState, RiskConfig, policy o chiamata
OMS; nessuna mutazione. Book numerico valido solo con int/float built-in, bool
esclusi, finiti, `0 < bid < ask`. Dato non numerico =>
`UNAVAILABLE(INVALID_BOOK_DATA)`; numerico ma non valido => `AVAILABLE(False)`.
Book non valido => spread `NO_VALID_BOOK`, mark `NO_VALID_MARK`, mai zero.
Timestamp assente => `NOT_YET_OBSERVED`; invalido => `INVALID_TIMESTAMP`;
futuro => `CLOCK_REGRESSION`, mai clamp. Volatilita' None =>
`NOT_YET_OBSERVED`; zero osservato e' valido; dato sporco => `INVALID_VOLATILITY`.
Mark e spread usano `common.quantities.to_decimal`, poi solo Decimal con
localcontext esplicito e deterministico; nessun round-trip float. Precisione
aritmetica documentata nell'adapter, non soglia Risk; divisione non sempre esatta.
Input diverso da MarketState => ValueError; dati di mercato sporchi => reading.

### R3.2 — Accounting -> posizione/sessione — COMPLETATO

Modulo: `integration/integration_files/risk_accounting_inputs.py`.

```python
build_position_inputs(accounting_state: AccountingState,
                      mark_price: Reading[Decimal]) -> PositionInputs
compute_equity_quote(accounting_state: AccountingState,
                     mark_price: Reading[Decimal]) -> Reading[Decimal]
build_session_inputs(accounting_state: AccountingState,
                     mark_price: Reading[Decimal],
                     baseline_realized_pnl: Decimal,
                     baseline_equity_quote: Reading[Decimal]) -> SessionInputs
```

Usa inventory totale Decimal, non available balance. Realized P&L cumulativo
include gia' le fee: non sottrarle di nuovo. Equity = quote + base*mark;
mark mancante => equity UNAVAILABLE(NO_VALID_MARK), senza stimare prezzi.
Baseline espliciti fissati dall'orchestratore a inizio sessione; baseline equity
non misurato con mark valido resta UNAVAILABLE. Nessun baseline inventato.
`compute_equity_quote()` e' pubblico e canonico sia per baseline equity a inizio
sessione sia per equity corrente. Anche base zero + mark mancante => equity
UNAVAILABLE(NO_VALID_MARK), senza fallback quote-only. Moltiplicazione e somma
sono esatte in un Context locale completo, con precisione da cifre/esponenti e
trap Inexact/Rounded. `common.quantities.add_quantities` non viene riusato:
isola solo la precisione, ereditando rounding, trap, Emax/Emin e flag del caller.

### R3.3 — OMS/Audit -> OrderInputs — COMPLETATO

Modulo: `integration/integration_files/risk_order_inputs.py`.

```python
build_order_inputs(symbol: str, evaluated_at_ms: int,
                   active_orders: tuple[OrderState, ...],
                   reject_timestamps_ms: tuple[int, ...],
                   audit_entries: tuple[AuditEntry, ...],
                   max_proposed_order_notional_by_side: Reading[SideNotionals]) -> OrderInputs
```

Snapshot immutabili e reading di proposta validato, passato invariato da R3.4.
`active_orders: tuple[OrderState, ...]` e' la stessa acquisizione logica usata
dal capitale: PENDING_NEW/OPEN/PARTIAL, compresi i cancel_pending.
Count e residuo*prezzo per lato derivano da questa tupla; notional in Decimal.
Reject history deriva dai REJECTED/updated_at_ms dello store (snapshot separato
dello stesso ciclo, non dagli attivi); si passa il reading dei timestamp locali
al Risk, che applica la propria reject window. Nessuna nuova retention.
Eta' pending-new da created_at_ms; cancel-pending dall'ultimo COMMAND_PREPARED
CANCEL corrispondente nell'AuditTrail. Mai updated_at_ms come inizio cancel:
fill e retry possono aggiornarlo. Provenienza assente per anche un solo cancel
=> UNAVAILABLE(NO_CANCEL_PROVENANCE). Nessun ordine di quel tipo =>
AgeReading.available(None), distinto da zero e UNAVAILABLE. Clock Risk/OMS.
Per client ID/symbol si usa il massimo recorded_at_ms tra i COMMAND_PREPARED
CANCEL compatibili, quindi il retry piu' recente dopo CANCEL_REJECTED; PLACE e
altri eventi/ordini non danno provenance. Futuro => CLOCK_REGRESSION; se manca
provenance per un altro cancel, prevale NO_CANCEL_PROVENANCE sull'intero reading.
Reject acquisibili dal caller con rejected_since(symbol, 0), poi updated_at_ms:
la tupla passa invariata, con ordine e duplicati, senza finestre o retention.
Residuo, prodotto e somme sono Decimal esatti con Context locale completo e
trap Inexact/Rounded; to_decimal e' riusato, gli helper che ereditano il contesto
ambientale no. Snapshot attivo con stati finali, client ID duplicati o symbol
diverso => ValueError. L'handoff dello snapshot comune Risk/Capital resta R3.6.

### R3.4 — DesiredOrderSet + composizione RiskInputs — COMPLETATO

Modulo: `integration/integration_files/risk_inputs_builder.py`.

```python
build_proposed_order_notionals(symbol: str,
                              desired_orders: DesiredOrderSet | None) -> Reading[SideNotionals]
build_health_inputs() -> HealthInputs
build_risk_inputs(*, symbol: str, evaluated_at_ms: int,
                  market_state: MarketState, accounting_state: AccountingState,
                  active_orders: tuple[OrderState, ...],
                  reject_timestamps_ms: tuple[int, ...],
                  audit_entries: tuple[AuditEntry, ...],
                  desired_orders: DesiredOrderSet | None,
                  latch: RiskLatch, control: ControlInputs,
                  baseline_realized_pnl: Decimal,
                  baseline_equity_quote: Reading[Decimal]) -> RiskInputs
```

Il builder riceve esplicitamente MarketState, AccountingState, snapshot ordini,
reject history/audit, DesiredOrderSet opzionale, evaluated_at_ms, RiskLatch,
ControlInputs e baseline sessione; compone R3.1/R3.2/R3.3 senza policy.
Nessun parametro ha default: anche desired_orders=None va passato esplicitamente.
Verifica coerenza symbol di mercato, accounting, proposte e ogni ordine attivo;
audit storico di altri simboli resta ammesso e filtrato da R3.3 per provenance.
Proposte = massimo notional di un singolo ordine per lato, non somma:
`max(to_decimal(price) * to_decimal(quantity))`, usando gli ordini gia' normalizzati.
Prodotti Decimal esatti con Context locale completo, precisione derivata dalle
cifre e trap Inexact/Rounded; nessun contesto ambientale o round-trip float.
Lato senza ordini => Decimal zero noto; set presente e vuoto => entrambi zero.
DesiredOrderSet assente => UNAVAILABLE(QUOTE_UNAVAILABLE) sull'intero reading.
Il mark R3.1 e' costruito una sola volta e passato identico a posizione e sessione;
output/reading R3.1–R3.3 e snapshot OMS ricevuti sono conservati invariati.
Health v1: stream_health, reconciliation, exchange_clock_skew sono sempre
UNAVAILABLE(NOT_WIRED), finche' esistano fonti autorevoli. Nessun OK sintetico
nel wiring ordinario. ControlInputs/manual kill e latch arrivano dal caller e
sono passati invariati; manual kill + desired_orders=None compone RiskInputs
con QUOTE_UNAVAILABLE senza valutare Risk o eseguire ordini. Baseline obbligatori
ed espliciti, mai ricavati dallo stato corrente. Nessun clock, store, IO o mutazione.
Eta' mercato nel dominio MarketState, eta' ordini nel clock evaluated_at_ms Risk/OMS:
nessun bridge implicito; G10 resta aperto. Carry del latch/baseline e handoff dello
snapshot comune Risk/Capital restano R3.6, senza claim di coerenza end-to-end.

### R3.5 — RiskDecision -> RiskGate -> OMS — COMPLETATO

Modulo: `integration/integration_files/risk_gate.py`.

```python
apply_risk_decision(decision: RiskDecision,
                    desired_orders: DesiredOrderSet | None) -> tuple[DesiredOrderSet | None, PlaceGate | None]
run_risk_oms_cycle(*, symbol: str, evaluated_at_ms: int, decision_id: str,
                   market_state: MarketState, accounting_state: AccountingState,
                   active_orders: tuple[OrderState, ...],
                   reject_timestamps_ms: tuple[int, ...],
                   audit_entries: tuple[AuditEntry, ...],
                   desired_orders: DesiredOrderSet | None,
                   latch: RiskLatch, control: ControlInputs,
                   baseline_realized_pnl: Decimal,
                   baseline_equity_quote: Reading[Decimal],
                   risk_config: RiskConfig, order_store: OrderStore,
                   id_generator: ClientOrderIdGenerator, audit_trail: AuditTrail,
                   capital_budget: PreTradeCapitalBudget) -> RiskOmsCycleResult
```

Tutti i parametri sono espliciti e senza default. Sequenza unica:
`build_risk_inputs -> evaluate_risk -> apply_risk_decision -> run_oms_cycle`.
Il runner riceve proposte gia' normalizzate; non richiama QuoteEngine/normalizer.
Passa snapshot e baseline invariati a R3.4, budget invariato all'OMS e
`evaluated_at_ms` come `processed_at_ms`: nessun secondo clock o bridge MarketState.

| Decisione | Book effettivo | PlaceGate |
|---|---|---|
| ALLOW | originale invariato | None |
| DEGRADE | originale invariato | lato bloccato dalla decisione |
| VETO senza pull | originale invariato | BID e ASK bloccati |
| VETO + cancel_resting | set vuoto su entrambi i lati | BID e ASK bloccati |
| HARD_STOP / cancel_all | set vuoto su entrambi i lati | BID e ASK bloccati |

`cancel_all` prevale anche quando coesiste `cancel_resting`. Il reason del Gate
e' un codice gia' nella RiskDecision, preferendo primary_reason e validando ASCII
`[A-Z0-9_]+`; una decisione bloccante senza reason utilizzabile e' un errore di
contratto. Nessun fallback inventato. Il planner OMS conserva `risk_veto:<REASON>`
e blocca PLACE prima di allocare capitale; CANCEL/KEEP/REPLACE mantengono le
semantiche OMS. VETO senza pull ammette i CANCEL del normale diff strategico.
Nessuna mutazione diretta di store/audit/ID dal Gate o filtro di PreparedCommand.

Set vuoto presente = quoting riuscito senza ordini, percorso OMS normale.
None = book assente: apply_risk_decision conserva None se Risk non richiede
cancellazioni. Il runner solleva `DesiredOrdersUnavailableError` con codice
`DESIRED_ORDERS_UNAVAILABLE`, fuori dal catch Risk, senza chiamare OMS o sintetizzare
un falso errore Risk. L'errore originale QuoteEngine resta da propagare in R3.6.
Manual kill, hard stop latched o altre cancellazioni Risk funzionano anche con
None: R3.4 mantiene QUOTE_UNAVAILABLE, Risk valuta una volta, Gate costruisce
il set vuoto e OMS percorre CANCEL/WAIT senza nuovi PLACE. G03 non viene aggirato.

Exception inattesa durante costruzione/evaluation/Gate => synthesize_error_decision,
HARD_STOP + RISK_EVALUATION_ERROR e percorso vuoto di emergenza. Il traduttore
apply_risk_decision guasto non viene rieseguito; una mappatura interna minima usa
la decisione sintetica. Errori della sintesi o di tale mappatura si propagano.
Il catch e' soltanto Exception: KeyboardInterrupt/SystemExit si propagano.
Il catch termina prima di OMS. Qualunque errore OMS, anche interrupt/exit dopo
mutazioni parziali, si propaga senza retry, rollback fittizio o nuova decisione
sintetica. Il caller R3.6 dovra' invalidare il runtime Paper secondo il fail-stop
gia' esistente; nessuna modifica Paper in R3.5.

RiskOmsCycleResult e' frozen ed espone decision_id, risk_inputs, risk_decision,
original_desired_orders, effective_desired_orders, place_gate e oms_result.
RiskInputs e' None solo se la costruzione fallisce; dopo errori di evaluation/Gate
resta visibile. RiskDecision e' completa, con evaluation (vuota per errore sintetico),
reason codes, blocked sides e next_latch. Questa e' l'evidence Risk in Integration;
AuditTrail resta OMS-specifico, collegato tramite decision_id, senza nuovi eventi.
RiskLatch resta posseduto dal caller, senza carry implicito fra cicli.
G10 e Recovery restano aperti; l'handoff dello snapshot comune Risk/Capital resta R3.6.

### R3.6 — Closed loop + latch

Orchestrazione proposta nelle funzioni esistenti run_paper_decision_cycle,
run_paper_closed_loop_step e run_paper_simulation, con parametri/output additivi
per configurazione Risk, baseline e latch espliciti. Paper decision -> feedback
-> AccountingState successivo; il caller porta avanti anche RiskLatch.
Test multi-ciclo: hard stop latched, drain, reconciliation UNAVAILABLE,
in-flight G03, manual kill senza quote, fail-closed/interrupt e coerenza snapshot.
Nessuna persistence/recovery in R3; nessuna dichiarazione di readiness live.

## 2. Invarianti congelati

- RiskDecision completo nel risultato Integration: evaluation, reason_codes,
  blocked_sides, cancel_resting, cancel_all, next_latch disponibili al caller.
- Ownership funzionale: RiskLatch_t -> evaluation -> next_latch -> RiskLatch_t+1.
  Nessuno stato globale, singleton mutabile, stato Risk nascosto o persistence.
- Stesso insieme logico di attivi per Risk e capitale; nessuna mutazione dello
  store tra acquisizione snapshot e costruzione RiskInputs. Test completo in R3.6.
- cancel_all/manual kill indipendenti dal quoting; QUOTE_UNAVAILABLE supportato.
- Fail-closed cattura Exception, mai BaseException.
- risk resta puro: non importa integration, market_data, oms, accounting,
  quote_engine, paper_execution o replay. Adapter solo in integration.
  Nessun ciclo di dipendenze; OMS resta indipendente da Risk.

## 3. Provenienza dei clock

Eta' mercato = MarketState.local_timestamp_ms meno ticker/depth/trade_received_ms
o volatility_updated_ms. Sono proprieta' dello snapshot nel dominio MarketState.
RiskInputs.evaluated_at_ms e' il diverso clock di ciclo Risk/OMS per latch,
reject window e regressione tra valutazioni. Mai mescolare domini senza bridge
esplicito. Questa e' una chiarificazione di provenienza, non una nuova policy.
G10 resta aperto: freshness dello snapshot gia' costruito rispetto al ciclo
corrente resta responsabilita' dell'orchestratore/caller.

Evidenza nel repository:

- mexc_client.py:23,75,192,199: ricezioni live da time.time()*1000;
  :34,101,265: timestamp exchange copiati dagli eventi e tenuti separati.
- mexc_client.py:439,427: timestamp locale del campione di volatilita', pubblicato
  solo con stima disponibile. market_observer.py:472,540 passa lo stesso now_ms
  al builder; market_state.py:35,54 conserva i timestamp ricevuti senza conversione.
- replay_models.py:147,259 serializza/deserializza gli stessi campi senza clock
  correnti; raw_market_models.py:56 distingue exchange/wall-clock/monotonic.
- paper_simulation_runner.py:38,95,198 distingue Paper exchange time e local
  processed time; test_paper_simulation_runner.py:40,141 usa snapshot 1000 e
  decision_processed_at_ms 5000. Sottrarli darebbe una falsa eta' 4000.
- Timestamp ticker/depth/trade exchange non sono ricevute locali; mai usati per
  freshness locale senza bridge autorevole. R3.1 non costruisce alcun bridge.

## 4. Tabella delle fonti RiskInputs

Disponibilita' oggi indica le fonti/semantiche gia' esistenti e composte da R3.4.
Le cause sono reading/health, non default di policy.

| Risk input | Fonte | Disponibilita' oggi | Run produttore |
|---|---|---|---|
| symbol | symbol coerente MarketState/AccountingState/ordini/proposta | AVAILABLE dopo controllo; mismatch errore | R3.4 |
| evaluated_at_ms | tempo processed esplicito del caller Risk/OMS | AVAILABLE int locale, nessun clock letto | R3.4 |
| latch | RiskLatch del caller; next_latch precedente | AVAILABLE, NORMAL solo all'avvio esplicito | R3.4, carry R3.6 |
| latch.phase | caller/next_latch R1 | AVAILABLE, monotono dopo HARD_STOP | R3.6 |
| latch.triggered_at_ms | prima attivazione hard stop R1 | None in NORMAL, int dopo trigger | R3.6 |
| latch.trigger_codes | codici persistiti nel valore R1 | tupla vuota in NORMAL, codici dopo trigger | R3.6 |
| latch.last_evaluated_at_ms | clock ciclo conservato da R1 | None iniziale, int dopo valutazione | R3.6 |
| control.manual_kill_switch | comando bool esplicito del caller | AVAILABLE, mai desunto dal mercato | R3.4 |
| position.base_quantity | AccountingState.base_quantity totale | AVAILABLE Decimal, non available balance | R3.2 |
| position.quote_quantity | AccountingState.quote_quantity totale | AVAILABLE Decimal | R3.2 |
| position.mark_price | mid Decimal da R3.1 | AVAILABLE o UNAVAILABLE(NO_VALID_MARK) | R3.1, assemblato R3.2 |
| orders.active_order_count | unica tupla ordini attivi | AVAILABLE, zero se tupla vuota | R3.3 |
| orders.active_notional_by_side | residuo*prezzo degli stessi attivi | AVAILABLE SideNotionals Decimal, zero noto per lato vuoto | R3.3 |
| orders.max_proposed_order_notional_by_side | DesiredOrderSet del ciclo | AVAILABLE massimo per lato; assente UNAVAILABLE(QUOTE_UNAVAILABLE) | R3.4 |
| orders.recent_reject_timestamps_ms | REJECTED.updated_at_ms, snapshot store | AVAILABLE tupla, anche vuota; storia non persistente | R3.3 |
| orders.oldest_pending_new_age_ms | evaluated_at_ms-created_at_ms attivi PENDING_NEW | AVAILABLE int/None; futuro UNAVAILABLE(CLOCK_REGRESSION) | R3.3 |
| orders.oldest_cancel_pending_age_ms | ultimo audit COMMAND_PREPARED CANCEL per ogni cancel_pending | AVAILABLE int/None; UNAVAILABLE(NO_CANCEL_PROVENANCE/CLOCK_REGRESSION) | R3.3 |
| market.book_valid | best_bid/best_ask numerici e finiti, 0<bid<ask | AVAILABLE True/False; dato non numerico UNAVAILABLE(INVALID_BOOK_DATA) | R3.1 |
| market.ticker_age_ms | local_timestamp_ms-ticker_received_ms | AVAILABLE int; UNAVAILABLE(NOT_YET_OBSERVED/INVALID_TIMESTAMP/CLOCK_REGRESSION) | R3.1 |
| market.depth_age_ms | local_timestamp_ms-depth_received_ms | AVAILABLE int; medesime cause timestamp | R3.1 |
| market.trade_age_ms | local_timestamp_ms-trade_received_ms | AVAILABLE int; medesime cause timestamp | R3.1 |
| market.volatility_age_ms | local_timestamp_ms-volatility_updated_ms | AVAILABLE int; medesime cause timestamp | R3.1 |
| market.spread_bps | (ask-bid)/mid*10000 in Decimal | AVAILABLE; book invalido UNAVAILABLE(NO_VALID_BOOK) | R3.1 |
| market.volatility_bps | MarketState.volatility_bps osservato | AVAILABLE Decimal anche zero; UNAVAILABLE(NOT_YET_OBSERVED/INVALID_VOLATILITY) | R3.1 |
| health.stream_health | nessuna fonte Risk autorevole cablata | UNAVAILABLE(NOT_WIRED) | R3.4 |
| health.reconciliation | Recovery assente | UNAVAILABLE(NOT_WIRED) | R3.4 |
| health.exchange_clock_skew | nessun bridge health autorevole cablato | UNAVAILABLE(NOT_WIRED) | R3.4 |
| session.baseline_realized_pnl | AccountingState.realized_pnl a inizio sessione | Decimal obbligatorio del caller, senza default | R3.2 |
| session.realized_pnl | AccountingState.realized_pnl corrente | AVAILABLE cumulativo fee incluse | R3.2 |
| session.baseline_equity_quote | misura iniziale quote+base*mark conservata dal caller | AVAILABLE; senza mark iniziale UNAVAILABLE(NO_VALID_MARK) | R3.2 |
| session.equity_quote | totale corrente quote+base*mark | AVAILABLE; senza mark UNAVAILABLE(NO_VALID_MARK) | R3.2 |

## 5. Domande aperte non bloccanti

L'attuale CapitalCycleSnapshot usa una sola tupla di attivi ma non la espone
(`capital_cycle_snapshot.py:65`). In R3.6 va definito il passaggio di quella
stessa acquisizione logica al builder Risk, senza mutazioni intermedie; la
coerenza e' gia' obbligatoria, resta da scegliere il minimo handoff concreto.
Nessun'altra domanda di policy bloccante identificata. G10 e i gap Recovery/
persistence/in-flight gia' documentati restano aperti; il kill switch resta
NOT production-grade e OMS/Paper FROZEN WITH DOCUMENTED GAPS.
