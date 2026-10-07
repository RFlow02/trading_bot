# Risk Engine v1 — Specifica (BOZZA per review)

Stato: **DRAFT 0.1** — nessun codice. Da rivedere (ChatGPT + review avversariale)
prima di congelare input, output, severity, reason code, sequenza di hard stop e
invarianti. Solo dopo: task Codex limitati (vedi §14).

Riferimenti: roadmap v0.5 §5D (Independent Risk Engine), `AGENTS.md`,
`docs/OMS_PAPER_V1_ACCEPTANCE.md` §16 (Risk hooks), §17 (Recovery hooks),
§26 (gap G01-G10).

Tutti i valori numerici citati come esempio sono **placeholder senza base
empirica**. Questa specifica definisce struttura e semantica, non soglie.

---

## 0. Cosa verificato nel codice vs cosa assunto

Verificato (lettura codice, HEAD af957fc):

- `build_oms_plan` converte gia' un PLACE `READY` in `WAIT` con reason string
  (`recent_reject_cooldown`, `insufficient_available_balance`): esiste un
  precedente per un "place gate" a livello di piano.
- `ActionType.REPLACE` produce **solo un CANCEL** (`replace_cancel_required`); il
  PLACE successivo nasce al ciclo seguente dal diff.
- `PENDING_NEW` produce `WAIT pending_new_exchange_ack` sia per CANCEL sia per
  REPLACE: l'OMS **non puo' cancellare un ordine in-flight** (G03).
- `DesiredOrderSet` con `orders=()` e' valido: diff verso un book vuoto emette un
  CANCEL per ogni ordine attivo non gia' `cancel_pending`.
- `OrderStore.active_orders` = PENDING_NEW + OPEN + PARTIAL (include
  `cancel_pending`). `rejected_since(symbol, since_ms)` e' inclusivo, clock
  locale, **nessuna retention/pruning** nello store (in memoria).
- `OrderState`: prezzo/quantita' `float`; `created_at_ms`/`updated_at_ms` clock
  locale; `last_exchange_event_ms` solo diagnostica.
- `AccountingState`: Decimal; `realized_pnl` **cumulativo, fee incluse**
  (non sottrarre di nuovo `fees_paid_quote`); `average_cost` puo' essere `None`.
- `MarketState`: `ticker/depth/trade_received_ms` sono `int` obbligatori (clock
  locale); `volatility_updated_ms` puo' essere `None`.

Assunto / da verificare in implementazione (vedi §15): semantica esatta di
`updated_at_ms` per `cancel_pending`; che le reason string di `PlanResult` non
siano validate contro un elenco chiuso da altri moduli (oggi e' solo `str`).

---

## 1. Scopo e non-obiettivi

Il Risk Engine e' un **layer di policy puro e indipendente** che, dato uno
snapshot coerente, decide *quanto il sistema e' autorizzato a fare* in questo
ciclo. Non decide *cosa quotare* (QuoteEngine) ne' *come eseguire* (OMS).

Non-obiettivi v1 (espliciti):

- nessuna chiamata exchange/ccxt/WebSocket, nessuna rete, nessun clock interno,
  nessuna persistenza, nessun logging come effetto collaterale;
- **nessun Recovery finto**: riconciliazione, orphan adoption, restart bootstrap,
  outbox durevole, dedup fill durevole restano hook/input futuri (G01, G04, G05,
  G06). Il Risk li consuma come segnali **UNAVAILABLE** finche' non esistono;
- nessun accounting/P&L engine (usa `AccountingState` e un baseline passato);
- nessuna modifica di prezzo/quantita' degli ordini desiderati (no resize, no
  widening: la volatilita' resta responsabilita' del QuoteEngine, v. §9 R-ABN);
- nessun directional bias, nessun uso di Flow/OBI (research-only);
- nessun portafoglio multi-symbol in v1 (valutazione per-symbol; i limiti
  portfolio sono rimandati, §13);
- nessun adapter live; il kill switch deve essere testabile **in Paper** prima
  di qualsiasi adapter live (roadmap §5D).

---

## 2. Posizione nell'architettura

```
Pair Selection -> Market Data -> Research -> Validation
                                   |
         MarketState + PairProfile + InventoryState + QuoteConfig
                                   v
                              Quote Engine  --> QuoteDecision --> DesiredOrderSet
                                                                       |
 AccountingState + OrderStore + MarketState + health signals           |
              |                                                        |
              v                                                        v
        [ Risk Engine ] --RiskDecision--> [ Risk Gate (integration) ] --> OMS --> Paper Execution
```

Dipendenze consentite:

- `risk/` **non importa** `oms/`, `quote_engine/`, `paper_execution/`,
  `accounting/`, `market_data/`. Riceve solo value object propri (dataclass
  frozen, Decimal) costruiti da un adapter.
- Il **Risk Gate** vive in `integration/` (come `quote_inventory_bridge`,
  `oms_capital_bridge`): costruisce `RiskInputs` dallo stesso snapshot coerente
  del ciclo, chiama `evaluate_risk`, traduce `RiskDecision` in (a) book desiderato
  vuoto per il cancel-all e (b) `PlaceGate` per l'OMS.
- Il QuoteEngine **non conosce** il Risk. Il Risk non puo' essere aggirato dal
  codice strategia: l'unico percorso verso `run_oms_cycle` passa dal Gate
  (invariante I-4).

Separazione dalle viste di capitale (`AGENTS.md`):

| Vista | Chi la usa |
|---|---|
| Total inventory | QuoteEngine (skew/side limits strategici) **e** Risk (limiti hard indipendenti) |
| Executable capacity | solo desired-book fisico |
| Available balance | solo fattibilita' dei nuovi PLACE nell'OMS (`pre_trade_capital`) |

Il Risk **non sostituisce** `pre_trade_capital` e non usa available balance come
proxy di inventory. Il gate Risk si applica **prima** dell'allocazione budget,
cosi' un PLACE vietato dal Risk non consuma budget.

---

## 3. Tipi di input: tri-state

### 3.1 `Reading[T]` — misure numeriche

```
SignalStatus = AVAILABLE | UNAVAILABLE

Reading[T]:
  status: SignalStatus
  value:  T | None      # AVAILABLE => value is not None (0 e' un valore valido)
  cause:  str | None    # UNAVAILABLE => codice stabile (NOT_WIRED, NO_VALID_MARK,
                        #                SOURCE_ERROR, NOT_YET_OBSERVED)
```

Invarianti: `AVAILABLE` con `value=None` e `UNAVAILABLE` con `value` valorizzato
sono entrambi errori di costruzione. **Mai** convertire `UNAVAILABLE` in `0`,
`0` in `UNAVAILABLE`, ne' `UNAVAILABLE` in `False`.

### 3.2 `HealthSignal` — flag prodotti da altri layer

```
HealthState = OK | BAD | UNAVAILABLE
HealthSignal: state: HealthState, cause: str | None
```

Il Risk non produce questi segnali: li riceve (stream health, riconciliazione).
Dove l'upstream puo' fornire una *misura* (es. eta' in ms), si preferisce
`Reading` e il giudizio OK/BAD resta nel Risk con la soglia del `RiskConfig`.

### 3.3 Esito per regola (non e' un input, e' l'esito della valutazione)

```
RuleStatus = PASS | FAIL | NOT_EVALUABLE | DISABLED
```

- `NOT_EVALUABLE`: input necessario `UNAVAILABLE` (stessa filosofia di
  `NOT_EVALUABLE` in `DISCOVERY_GATE_V1`). **Non e' PASS.**
- `DISABLED`: regola spenta esplicitamente da config. **Non e' NOT_EVALUABLE.**

Ogni regola ha in `RiskConfig` una `UnavailablePolicy`:

```
UnavailablePolicy = RECORD_ONLY | DEGRADE | VETO_NEW_ORDERS | HARD_STOP
```

(`DEGRADE` ammesso solo per regole che concernono un singolo lato.) Il significato:
quando la regola e' `NOT_EVALUABLE` si applica quella severity **piu'** il reason
code `*_UNAVAILABLE` nell'output. `RECORD_ONLY` significa "non cambia l'azione ma
il codice compare in `unavailable_signals` ed e' nell'audit": decisione esplicita
e visibile, non un silenzioso "OK".

Profilo `PAPER_V1` (default per i test): segnali critici per la correttezza del
paper (book valido, eta' ticker/depth, mark per limiti inventory) =
`VETO_NEW_ORDERS`; segnali non ancora cablati (riconciliazione, clock skew
exchange, stream health) = `RECORD_ONLY`.
Un profilo `LIVE` **non e' definito in v1**; prerequisito dichiarato: tutti i
segnali critici `required` con policy >= `VETO_NEW_ORDERS` e Recovery esistente.

---

## 4. Strutture dati

```
RiskInputs (frozen)
  symbol: str
  evaluated_at_ms: int              # clock locale monotono, passato dal chiamante
  latch: RiskLatch                  # stato precedente (vedi §8), NORMAL al primo ciclo
  control: ControlInputs            # manual_kill_switch: bool
  position: PositionInputs
  orders: OrderInputs
  market: MarketInputs
  health: HealthInputs
  session: SessionInputs

PositionInputs
  base_quantity, quote_quantity: Reading[Decimal]     # total inventory (non available)
  mark_price: Reading[Decimal]                         # mid da book valido, altrimenti UNAVAILABLE(NO_VALID_MARK)

OrderInputs
  active_order_count: Reading[int]
  active_notional_by_side: Reading[{BID: Decimal, ASK: Decimal}]   # residuo * prezzo
  max_proposed_order_notional_by_side: Reading[{BID: Decimal, ASK: Decimal}]  # dal DesiredOrderSet, sola lettura
  recent_reject_timestamps_ms: Reading[tuple[int, ...]]            # updated_at_ms, clock locale
  oldest_pending_new_age_ms: Reading[int | none-if-absent]         # vedi nota
  oldest_cancel_pending_age_ms: Reading[...]

MarketInputs
  book_valid: Reading[bool]                  # 0 < bid < ask, finiti
  ticker_age_ms, depth_age_ms, trade_age_ms: Reading[int]   # solo received_ms locali
  volatility_age_ms: Reading[int]
  spread_bps, volatility_bps: Reading[Decimal]              # solo per regole opzionali

HealthInputs
  stream_health: HealthSignal              # v1: tipicamente UNAVAILABLE
  reconciliation: HealthSignal             # v1: UNAVAILABLE (Recovery assente)
  exchange_clock_skew: HealthSignal        # v1: UNAVAILABLE

SessionInputs
  baseline_realized_pnl: Decimal           # fissato dall'orchestratore a inizio sessione
  realized_pnl: Reading[Decimal]           # da AccountingState (gia' fee incluse)
  baseline_equity_quote: Reading[Decimal]
  equity_quote: Reading[Decimal]           # quote + base*mark; UNAVAILABLE senza mark valido
```

Note di progetto:

- Le **eta'** sono calcolate dall'adapter come `evaluated_at_ms - received_ms`
  usando **solo timestamp locali** (mai exchange timestamp, mai misti). Una eta'
  negativa (clock che torna indietro) -> `UNAVAILABLE(CLOCK_REGRESSION)` e il Risk
  applica anche `R-CLK` (§9).
- "Nessun ordine pending" e' un valore valido (`AVAILABLE` con valore "assente"),
  distinto da `UNAVAILABLE`. Il tipo esatto di `oldest_*_age_ms` va definito
  esplicitamente in implementazione (es. `Reading[int | None]` con `None` =
  nessun ordine, mai 0).
- `PositionInputs` usa **total inventory**, non available balance.
- Tutti i Decimal sono esatti; i prezzi `float` di `OrderState` vengono convertiti
  con `common/quantities.to_decimal` dall'adapter, non dal Risk.
- Validazione costruzione: errori di programmazione (tipo sbagliato, negativo,
  non finito, simbolo incoerente) -> `ValueError`, come nel resto del repo.
  **Non** sono `UNAVAILABLE`.

---

## 5. Output

```
RiskAction (ordinato): ALLOW < DEGRADE < VETO_NEW_ORDERS < HARD_STOP

RiskDecision (frozen)
  spec_version: "RISK_ENGINE_V1"
  symbol, evaluated_at_ms
  action: RiskAction
  blocked_sides: frozenset[{"BID","ASK"}]  # lati su cui i nuovi PLACE sono vietati
  cancel_resting: bool                     # chiede cancel degli ordini resting (non latched)
  cancel_all: bool                         # protocollo hard stop (latched)
  reason_codes: tuple[str, ...]            # ordine deterministico, §7
  primary_reason: str | None
  unavailable_signals: tuple[str, ...]     # NOT_EVALUABLE, ordinati
  evaluation: tuple[RuleResult, ...]       # tutte le regole, sempre, stesso ordine
  next_latch: RiskLatch
```

Semantica per azione:

| Azione | Nuovi PLACE | Ordini resting | Note |
|---|---|---|---|
| `ALLOW` | permessi | invariati | `blocked_sides = {}` |
| `DEGRADE` | vietati su **un solo** lato | invariati (REPLACE: cancel passa, place gated) | nessun resize, solo side-disable |
| `VETO_NEW_ORDERS` | vietati su entrambi | invariati, salvo `cancel_resting=True` | non latched; si rilascia da solo quando le regole tornano PASS |
| `HARD_STOP` | vietati su entrambi | **cancel-all** | latched, §8 |

Normalizzazione (deterministica): se l'unione dei lati bloccati dalle regole
`DEGRADE` copre entrambi i lati, l'azione sale a `VETO_NEW_ORDERS`.
`DEGRADE` implica `|blocked_sides| == 1`. `VETO_NEW_ORDERS`/`HARD_STOP` implicano
`blocked_sides == {BID, ASK}`.

**Non esiste un singolo `risk_ok: bool`.** Il chiamante riceve sempre l'azione e
le ragioni; un `bool` derivato sarebbe una perdita di informazione.

### 5.1 Perche' `cancel_resting` su VETO (punto aperto, §15 Q1)

Vietare solo i *nuovi* ordini lascia ordini resting su un mercato che il sistema
non osserva piu' (dati stale): e' il caso classico di adverse selection. La
roadmap chiede "stop quoting" per stale data, che non e' un hard stop latched
(un blip di stream non deve richiedere riavvio). `cancel_resting=True` copre
questo caso senza introdurre un quinto livello. Alternativa scartata: usare
`HARD_STOP` anche per stale data -> troppo pesante e latched.
Rischio noto: **flapping** (cancel/place a ogni oscillazione). v1 non ha
isteresi (richiederebbe stato); il cooldown e la soglia a due livelli
(`stale_veto_ms` < `stale_pull_ms`) mitigano. Da valutare con dati Paper.

---

## 6. Il Risk Gate (integrazione) e la modifica OMS necessaria

Sequenza per ciclo (stesso snapshot coerente):

1. snapshot capitale/ordini/accounting/market -> `RiskInputs` (adapter).
2. `decision = evaluate_risk(inputs, config)`.
3. Se `decision.cancel_all`: `DesiredOrderSet(symbol, orders=())` (QuoteEngine
   saltato) -> `run_oms_cycle` emette CANCEL con le primitive **esistenti**.
4. Altrimenti: QuoteEngine come oggi -> `DesiredOrderSet`.
5. `run_oms_cycle(..., place_gate=PlaceGate(...))` con `blocked_sides` dalla
   decisione. Se `cancel_resting=True` senza `cancel_all`, il Gate passa all'OMS
   un desired book vuoto (cancel dei resting) mantenendo il place gate; se pull su
   tutti i lati o solo su quelli stale e' una decisione aperta (§15 Q1).
6. La `RiskDecision` entra nell'audit del ciclo.

**Perche' serve una modifica OMS (additiva).** Un book desiderato filtrato non
basta: togliere un ordine dal desired book farebbe **cancellare** il resting
corrispondente, cioe' `VETO_NEW_ORDERS` diventerebbe cancel-all. Servono due
leve distinte: *desired book vuoto* (cancel) e *place gate* (blocco PLACE senza
toccare i resting). Il gate si inserisce dove vive gia' il cooldown:

```
PlaceGate(blocked_sides: frozenset[str], reason: str)    # in oms/, value object
build_oms_plan(..., place_gate: PlaceGate | None = None)
  # per ogni PLACE READY il cui lato e' in blocked_sides:
  #   PlanResult(WAIT, (), reason=f"risk_veto:{code}")
  # eseguito PRIMA dell'allocazione capital_budget
```

- `place_gate=None` preserva il comportamento attuale (2069 test invariati).
- `oms/` non importa `risk/`: l'adapter mappa `RiskDecision -> PlaceGate`.
- Questa e' una modifica a un layer **FROZEN WITH DOCUMENTED GAPS**: richiede un
  task esplicito separato (R2, §14) e non va nascosta dentro il task R1.
- Alternativa scartata: azzerare `PreTradeCapitalBudget` per bloccare i PLACE ->
  confonde "Risk veto" con "fondi insufficienti" (reason
  `insufficient_available_balance`) e viola la separazione dei capital boundaries.
- Alternativa scartata: filtrare i `PreparedCommand` a valle -> `prepare_place_command`
  ha gia' creato `PENDING_NEW` nello store: stato inconsistente.

---

## 7. Precedenza e reason code

Tutte le regole sono **sempre valutate** (nessun short-circuit): l'audit e' uniforme
e i codici completi.

Calcolo:

1. Per ogni regola: `RuleStatus` e, se `FAIL` o `NOT_EVALUABLE`, la severity
   (`fail_action` o `UnavailablePolicy`) e i lati bloccati.
2. `action = max(severity)` secondo `ALLOW < DEGRADE < VETO_NEW_ORDERS < HARD_STOP`;
   poi normalizzazione di §5; poi **latch** (§8) che puo' solo alzare.
3. `blocked_sides` = unione; `cancel_resting` = OR; `cancel_all` solo se HARD_STOP.
4. `reason_codes` = **tutti** i codici delle regole che contribuiscono (FAIL e
   NOT_EVALUABLE con policy diversa da `RECORD_ONLY`), ordinati per
   `(severity desc, indice fisso della regola nel catalogo §9, codice)`.
   `primary_reason = reason_codes[0]`.
5. `RECORD_ONLY` non entra in `reason_codes` ma entra in `unavailable_signals`.
6. Con `HARD_STOP` latched, `HARD_STOP_LATCHED` e' sempre presente, seguito dai
   codici d'origine persistiti nel latch.

Stabilita' dei codici (invariante I-6): i reason code sono stringhe ASCII
maiuscole, **mai rinominate o riusate**; si aggiungono soltanto. Un test "golden"
fissa l'elenco completo e il loro ordine di catalogo.

Soglie: confronto **stretto** `misura > limite` = breach (uguale al limite = PASS),
salvo dove indicato; tutto in Decimal.

---

## 8. Hard stop come protocollo (latch)

Il Risk e' puro: lo stato del protocollo e' **input e output** (`RiskLatch` in
`RiskInputs`, `next_latch` in `RiskDecision`), tenuto in memoria
dall'orchestratore. Nessuna persistenza (G01): un riavvio del processo perde il
latch, ed e' esattamente il motivo per cui Recovery serve prima del live.

```
RiskLatch (frozen)
  phase: NORMAL | HARD_STOP_CANCELLING | HARD_STOP_DRAINED | REQUIRES_SAFE_RESTART
  triggered_at_ms: int | None
  trigger_codes: tuple[str, ...]
  last_evaluated_at_ms: int | None     # per R-CLK
```

Transizioni (sola direzione in avanti; **nessun ritorno a NORMAL dentro la
sessione**):

| Da | Condizione | A | Azione emessa |
|---|---|---|---|
| NORMAL | qualunque regola con severity `HARD_STOP` (FAIL o policy), o `manual_kill_switch` | HARD_STOP_CANCELLING | HARD_STOP, `cancel_all=True`, blocca entrambi i lati |
| HARD_STOP_CANCELLING | `active_order_count` AVAILABLE e `== 0` | HARD_STOP_DRAINED | HARD_STOP, `cancel_all=True` (idempotente) |
| HARD_STOP_CANCELLING | count > 0 o UNAVAILABLE | resta | HARD_STOP, `cancel_all=True`; se `oldest_pending_new_age_ms > in_flight_hard_timeout_ms` aggiunge `IN_FLIGHT_UNRESOLVED` |
| HARD_STOP_DRAINED | `reconciliation.state == OK` | REQUIRES_SAFE_RESTART | HARD_STOP |
| HARD_STOP_DRAINED | `reconciliation.state == BAD` | resta | HARD_STOP + `RECONCILIATION_MISMATCH` |
| HARD_STOP_DRAINED | `reconciliation.state == UNAVAILABLE` | REQUIRES_SAFE_RESTART | HARD_STOP + `RECONCILIATION_UNAVAILABLE` (registrato: **non si dichiara riconciliato**) |
| REQUIRES_SAFE_RESTART | sempre | resta | HARD_STOP |

Mappa sulla roadmap: CANCEL ALL = CANCELLING; FREEZE NEW ORDERS = blocco lati
dal primo ciclo di HARD_STOP; RECONCILE STATE = DRAINED (oggi solo registrato,
UNAVAILABLE); REQUIRE SAFE RESTART = stato terminale.

Proprieta':

- **Monotonia**: da una fase `HARD_STOP_*` l'azione non scende mai sotto
  `HARD_STOP` anche se tutte le regole tornano PASS (invariante I-5).
- **Uscita**: solo creando un nuovo `RiskLatch(NORMAL)` = nuova sessione/restart
  esplicito dell'orchestratore. v1 non ha "operator reset" in-process (meno
  superficie; richiesto come scelta consapevole, §15 Q2).
- **Limite noto e dichiarato (G03)**: un ordine `PENDING_NEW` non e' cancellabile
  dall'OMS. Il cancel-all lo vede come `WAIT pending_new_exchange_ack` a ogni
  ciclo; il Risk puo' solo restare in CANCELLING e segnalare
  `IN_FLIGHT_UNRESOLVED`. In Paper l'ack arriva e il problema si risolve; in live
  serve la policy di timeout/riconciliazione di Recovery. Il kill switch v1 **non
  e' production-grade** per questo motivo, ed e' scritto.
- Il cancel-all viene ripetuto a ogni ciclo finche' esistono ordini attivi
  (idempotente: `cancel_pending` -> WAIT).

---

## 9. Catalogo regole v1

Ordine di catalogo = ordine di tie-break. `Disp.` = disponibilita' dell'input oggi
(da §16 del documento di accettazione OMS/Paper).

### 9.1 Rischio di posizione/capitale (implementabile ora)

| # | Reason code | Condizione | Lato bloccato | Fail action (default) | Input | Disp. |
|---|---|---|---|---|---|---|
| R-INV-MAX | `MAX_INVENTORY_EXCEEDED` | `base_notional > max_base_notional` o `base_ratio > hard_max_base_ratio` | BID | DEGRADE | total base, quote, mark | AVAILABLE (richiede mark: altrimenti NOT_EVALUABLE) |
| R-INV-MIN | `MIN_INVENTORY_BREACHED` | `base_ratio < hard_min_base_ratio` | ASK | DEGRADE | idem | idem |
| R-ORD-NOTIONAL | `MAX_ORDER_NOTIONAL_EXCEEDED` | max notional proposto sul lato `> max_order_notional` | lato | DEGRADE | `DesiredOrderSet` (sola lettura) | AVAILABLE |
| R-ORD-COUNT | `MAX_ACTIVE_ORDERS_EXCEEDED` | `active_order_count > max_active_orders` | entrambi | VETO_NEW_ORDERS | `OrderStore.active_orders` | AVAILABLE |
| R-CAP | `CAPITAL_LIMIT` | notional residuo attivo per lato `> per_symbol_capital_limit` | lato | DEGRADE | active orders residuo*prezzo | AVAILABLE (DERIVABLE) |
| R-REJ | `REJECT_BURST` | numero di reject con `ts >= now - reject_window_ms` `>= reject_burst_count` | entrambi | VETO_NEW_ORDERS | `rejected_since` | AVAILABLE (clock locale, non persistente) |
| R-INFL | `IN_FLIGHT_TIMEOUT` | `oldest_pending_new_age > in_flight_timeout_ms` o cancel_pending oltre soglia | entrambi | VETO_NEW_ORDERS | `created_at_ms`/`updated_at_ms` | DERIVABLE |
| R-LOSS-R | `SESSION_REALIZED_LOSS_LIMIT` | `realized_pnl - baseline_realized_pnl < -max_session_realized_loss` | entrambi | HARD_STOP | `AccountingState.realized_pnl` | AVAILABLE |
| R-LOSS-E | `SESSION_DRAWDOWN_LIMIT` | `equity - baseline_equity < -max_session_drawdown` | entrambi | HARD_STOP | equity con mark | richiede mark valido, altrimenti NOT_EVALUABLE |
| R-KILL | `MANUAL_KILL_SWITCH` | `control.manual_kill_switch` | entrambi | HARD_STOP | input esplicito | AVAILABLE |

Note:

- I limiti hard del Risk sono **indipendenti** da quelli strategici di
  `InventoryConfig` (`min/max_base_ratio`, `k_skew_strength`). Vincolo di
  coerenza, verificato **nell'adapter/config check, non nel Risk**:
  `risk.hard_max_base_ratio >= InventoryConfig.max_base_ratio` e simmetrico per il
  minimo (il Risk e' l'ultima rete, non il primo vincolo).
- R-LOSS-R e R-LOSS-E sono separate: la perdita realizzata e' sempre valutabile;
  l'equity richiede un mark. Mancanza di mark = `NOT_EVALUABLE`, non zero e non
  "nessuna perdita non realizzata". Il mid e' un mark ottimistico (non e' prezzo di
  uscita): limite dichiarato.
- Il baseline di sessione lo fissa l'orchestratore (il Risk non ha stato
  persistente). `realized_pnl` e' cumulativo: senza baseline il cap sarebbe
  sbagliato dopo un restart.
- R-REJ: con il cooldown OMS di 5 s per lato, la soglia deve essere coerente
  (non puo' scattare con il solo comportamento normale del cooldown). Valori da
  calibrare con dati Paper, non da questa specifica.
- R-CAP e' "capitale impegnato a rischio" ed e' **diverso** da available balance:
  non lo sostituisce e non e' sostituito.

### 9.2 Rischio operativo/salute (segnali da altri layer; alcuni UNAVAILABLE oggi)

| # | Reason code | Condizione | Lato | Fail action | Input | Disp. oggi |
|---|---|---|---|---|---|---|
| R-BOOK | `INVALID_BOOK` | `book_valid == False` | entrambi | VETO_NEW_ORDERS | MarketState | AVAILABLE |
| R-STALE-T | `STALE_TICKER` | `ticker_age > stale_veto_ms` | entrambi | VETO (+`cancel_resting` oltre `stale_pull_ms`) | `ticker_received_ms` locale | AVAILABLE |
| R-STALE-D | `STALE_MARKET_DATA` (depth) | `depth_age > stale_veto_ms` | entrambi | idem | `depth_received_ms` | AVAILABLE |
| R-STALE-V | `STALE_VOLATILITY` | `volatility_age > ...` | entrambi | VETO | `volatility_updated_ms` (puo' essere None -> NOT_EVALUABLE) | AVAILABLE/None |
| R-STALE-TR | `STALE_TRADES` | `trade_age > ...` | entrambi | RECORD_ONLY (trade usati da vol/flow; flow e' research-only) | `trade_received_ms` | AVAILABLE |
| R-CLK | `CLOCK_REGRESSION` | `evaluated_at_ms < latch.last_evaluated_at_ms` | entrambi | VETO_NEW_ORDERS | latch | AVAILABLE |
| R-STREAM | `STREAM_FAILURE` | `stream_health == BAD` | entrambi | VETO (+`cancel_resting`) | HealthSignal | **UNAVAILABLE** (RECORD_ONLY) |
| R-RECON | `RECONCILIATION_MISMATCH` | `reconciliation == BAD` | entrambi | HARD_STOP | HealthSignal | **UNAVAILABLE** (RECORD_ONLY: Recovery assente) |
| R-SKEW | `EXCHANGE_CLOCK_ANOMALY` | `exchange_clock_skew == BAD` | entrambi | VETO | HealthSignal | **UNAVAILABLE** |
| R-ABN | `ABNORMAL_SPREAD` / `ABNORMAL_VOLATILITY` | `spread_bps > max_spread_bps` / `volatility_bps > max_volatility_bps` | entrambi | DISABLED di default | MarketState | AVAILABLE ma soglie senza base empirica |

Note:

- Gli stali usano **solo** `*_received_ms` locali. Non si confrontano mai exchange
  timestamp con il clock locale senza correzione esplicita (R-SKEW esiste per
  questo e per ora e' UNAVAILABLE).
- R-ABN e' **DISABLED** in v1: la volatilita' amplia gia' le distanze nel
  QuoteEngine; aggiungere widening qui sarebbe doppio conteggio. Resta come
  "disable on extreme" opzionale solo con policy esplicita e soglie validate.
- Errori exchange non-reject (timeout, 5xx): non registrati da nessun layer oggi
  -> **fuori v1** (hook futuro; non inventare l'input).

### 9.3 Gate sui "pre-requisiti" (riepilogo disponibilita')

- AVAILABLE ora: inventory totale, order count/notional, reject burst, in-flight
  age, realized P&L, eta' dei dati di mercato, kill switch manuale, clock
  regression.
- UNAVAILABLE ora (consumati come tri-state, nessuna finzione): reconciliation,
  stream health, exchange clock skew.
- Dipendenti da mark valido: equity/drawdown, limiti inventory in notional/ratio.

---

## 10. Invarianti (da testare)

- **I-1 Purezza/determinismo**: stesso `RiskInputs`+`RiskConfig` => stesso
  `RiskDecision`, bit-for-bit; nessun import di rete/ccxt/`time`/`random`/`os.environ`;
  input non mutati.
- **I-2 Tri-state**: nessun `UNAVAILABLE` produce mai `PASS`; `0` e `UNAVAILABLE`
  non si confondono; `UNAVAILABLE` non e' `False`.
- **I-3 Output separati**: l'API non espone un `risk_ok: bool`; azione, lati,
  `cancel_resting`, `cancel_all` sono campi distinti.
- **I-4 Non aggirabile**: l'unico percorso orchestrato verso `run_oms_cycle` passa
  dal Risk Gate; la strategia non riceve ne' puo' modificare la decisione.
- **I-5 Monotonia hard stop**: la sequenza di fasi del latch non regredisce; HARD_STOP
  non scende per nessuna sequenza di input successivi.
- **I-6 Reason code stabili**: elenco e ordine fissati da test golden.
- **I-7 Fail-closed sull'errore del Risk**: il Gate cattura `Exception` (non
  `BaseException`, lezione F01) e sintetizza `VETO_NEW_ORDERS` con
  `RISK_EVALUATION_ERROR`; un'eccezione non diventa mai ALLOW.
- **I-8 Il Risk non altera il desired book**: non cambia prezzi/quantita'; puo'
  solo (via Gate) svuotarlo (cancel-all) o gatare i PLACE.
- **I-9 Separazione capitale**: un PLACE vietato dal Risk non consuma
  `PreTradeCapitalBudget`; il Risk non legge available balance come proxy.
- **I-10 Retrocompatibilita'**: `place_gate=None` => tutti i test OMS/Paper/
  Integration esistenti invariati.

---

## 11. Piano di test

R1 (puro, `risk/risk_tests/`): ogni regola PASS/FAIL/NOT_EVALUABLE/DISABLED con
valori esattamente al confine (`==` limite = PASS); precedenza con regole
simultanee (conflitti DEGRADE bid+ask -> VETO; VETO+HARD_STOP -> HARD_STOP,
codici completi e ordinati); normalizzazione §5; latch transitions complete e
monotonia su sequenze generate deterministicamente (no random non seedato);
golden dei reason code; purezza (import graph + input non mutati); 0 vs
UNAVAILABLE; clock regression; profilo `PAPER_V1`.

R2 (OMS, additivo): `place_gate` blocca PLACE per lato, non tocca CANCEL/KEEP,
non consuma budget, `None` = invariato, reason `risk_veto:*` in audit;
REPLACE con lato bloccato -> cancel passa, place successivo gated.

R3 (integrazione + Paper): **kill switch testabile** — ciclo di closed-loop con
ordini resting in Paper, `manual_kill_switch=True` => nessun nuovo PLACE, tutti
i resting cancellati tramite Paper, store senza attivi, latch in
REQUIRES_SAFE_RESTART con `RECONCILIATION_UNAVAILABLE`; ordine `PENDING_NEW`
non confermato => resta in CANCELLING + `IN_FLIGHT_UNRESOLVED`; VETO mantiene i
resting; eccezione nel Risk => VETO; baseline P&L e loss cap end-to-end.
Nessun test esistente va indebolito; suite attesa >= 2069 + nuovi.

---

## 12. Cosa NON cambierei / non fare in v1

- non spostare logica di sizing/widening nel Risk (QuoteEngine ha gia'
  volatilita'->inventario->depth);
- non introdurre isteresi, ML, soglie adattive o regime detection;
- non sostituire `pre_trade_capital` (resta il gate di fattibilita' fondi);
- non anticipare Recovery: nessun flag `reconciled=True` fittizio.

---

## 13. Rimandato

- limiti portfolio/global (multi-symbol);
- errori exchange non-reject e relative soglie;
- operator reset in-process e isteresi/min-OK-cycles;
- profilo `LIVE`, persistenza del latch (dipende da §5E Persistence/Recovery);
- soglie calibrate: richiedono dati Paper e, per il fill model, calibrazione L2/L3.

---

## 14. Decomposizione in task (ognuno chiuso e testabile)

- **R1** — pacchetto `risk/` puro: modelli, tri-state, regole, evaluator, latch,
  test. Nessuna modifica ad altri pacchetti.
- **R2** — OMS: `PlaceGate` + parametro additivo in `build_oms_plan`/`run_oms_cycle`
  (task esplicito: tocca il layer frozen).
- **R3** — Integration: Risk Gate, costruzione `RiskInputs` da snapshot coerente,
  audit della decisione, kill switch e2e in Paper.

R1 puo' partire prima che Recovery esista grazie al tri-state.

---

## 15. Domande aperte (da decidere prima del freeze della spec)

1. **`cancel_resting` su VETO** (§5.1): includerlo in v1 (raccomandato) o limitare
   il pull dei resting a HARD_STOP? Se incluso: pull su tutti i lati o solo su
   quelli stale?
2. **Nessun operator reset in-process**: accettabile per v1 (riavvio = nuova
   sessione) o serve un reset esplicito con precondizioni?
3. **Tipo di `oldest_*_age_ms`** e semantica di `updated_at_ms` per
   `cancel_pending` — verificare nel codice in R3 prima di fissare R-INFL.
4. **Autorizzazione R2**: conferma che toccare l'OMS (additivo) e' coerente con il
   freeze, oppure alternativa a livello di integration (scartate in §6).
5. **Soglie**: nessun default numerico nel codice; tutti i limiti obbligatori nel
   `RiskConfig` (le fixture di test li forniscono). OK?
6. **Scope portfolio**: confermare che v1 e' per-symbol coerente con
   `run_paper_decision_cycle`.
7. `rejected_since` non ha retention: nel lungo periodo lo store cresce
   (debito tecnico gia' noto, non del Risk; da non risolvere qui).

---

## HANDOFF

- **Stato verificato**: planner OMS (place gate possibile al punto del cooldown;
  REPLACE=solo CANCEL; PENDING_NEW non cancellabile; desired book vuoto valido),
  `OrderStore`, `OrderState`, `AccountingState`, `MarketState`, hook §16/§17.
- **Problemi reali**: nessun bug nuovo; vincoli: il kill switch v1 non e'
  production-grade (G03 in-flight, G01 no persistenza latch, Recovery assente);
  VETO senza modifica OMS non e' implementabile senza confondersi con cancel-all.
- **Modifiche consigliate ora**: congelare la spec dopo review delle §15 Q1-Q5;
  poi R1 → R2 → R3 come task Codex separati.
- **Modifiche rimandate**: portfolio, errori exchange non-reject, operator reset,
  isteresi, profilo LIVE, calibrazione soglie.
- **Test da eseguire**: `python -B run_tests.py` (baseline attesa 2069) dopo ogni
  task; nuovi test deterministici per I-1…I-10.
- **Domande ancora aperte**: §15.
