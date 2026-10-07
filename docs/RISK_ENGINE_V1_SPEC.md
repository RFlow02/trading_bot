# Risk Engine v1 — Specifica

Stato: **READY FOR IMPLEMENTATION** (spec v1.0, 2026-10-07). Tutte le domande
bloccanti della bozza 0.1 sono chiuse (§16). Restano solo verifiche
non bloccanti da eseguire durante l'implementazione (§16.2).

Riferimenti: roadmap v0.5 §5D (Independent Risk Engine), `AGENTS.md`,
`docs/OMS_PAPER_V1_ACCEPTANCE.md` §16 (Risk hooks), §17 (Recovery hooks),
§26 (gap G01-G10).

Tutti i valori numerici citati sono **esempi di struttura, non soglie**. La
specifica non fissa nessun default numerico (§10).

Cambiamenti rispetto alla bozza 0.1: sequenza del ciclo corretta (Risk dopo il
QuoteEngine, un solo passaggio); latch con riconciliazione UNAVAILABLE che resta
in DRAINED; errore inatteso del Risk = HARD_STOP; `cancel_resting` per regola;
nessun operator reset; semantica `Reading[int | None]` per le eta' con
provenienza del cancel dall'audit; `PlaceGate` autorizzato come task R2;
configurazione senza default numerici; rinomina `STALE_MARKET_DATA` ->
`STALE_DEPTH` e `IN_FLIGHT_TIMEOUT` -> `PENDING_NEW_TIMEOUT` /
`CANCEL_PENDING_TIMEOUT`.

---

## 0. Verificato nel codice (HEAD af957fc)

- `build_oms_plan` converte gia' un PLACE `READY` in `WAIT` con reason string
  (`recent_reject_cooldown`, `insufficient_available_balance`): precedente per un
  place gate a livello di piano, eseguito **prima** dell'allocazione del budget.
- `ActionType.REPLACE` produce **solo un CANCEL** (`replace_cancel_required`); il
  PLACE successivo nasce al ciclo seguente dal diff.
- `PENDING_NEW` produce `WAIT pending_new_exchange_ack` sia per CANCEL sia per
  REPLACE: l'OMS **non puo' cancellare un ordine in-flight** (G03).
- `DesiredOrderSet(orders=())` e' valido: il diff emette un CANCEL per ogni ordine
  attivo non gia' `cancel_pending`.
- `OrderStore.active_orders` = PENDING_NEW + OPEN + PARTIAL (include
  `cancel_pending`). `rejected_since(symbol, since_ms)` e' inclusivo, clock
  locale, **senza retention** (store in memoria).
- `OrderState`: prezzo/quantita' `float`; `created_at_ms`/`updated_at_ms` clock
  locale; `last_exchange_event_ms` solo diagnostica. `updated_at_ms` cambia anche
  su fill: **non** indica quando e' iniziato un cancel.
- `prepare_cancel_command` imposta `cancel_pending` nello store e `run_oms_cycle`
  registra un `AuditEntry(COMMAND_PREPARED, recorded_at_ms=processed_at_ms,
  prepared_command=...)`; il planner non emette un secondo CANCEL finche'
  `cancel_pending` (WAIT `cancel_already_pending`). `AuditTrail.entries()` e'
  in memoria, ordinata, non limitata.
- `AccountingState`: Decimal; `realized_pnl` **cumulativo, fee incluse**
  (non sottrarre di nuovo `fees_paid_quote`); `average_cost` puo' essere `None`.
- `MarketState`: `ticker/depth/trade_received_ms` sono `int` obbligatori (clock
  locale); `volatility_updated_ms` puo' essere `None`.

---

## 1. Scopo e non-obiettivi

Il Risk Engine e' un **layer di policy puro e indipendente** che, dato uno
snapshot coerente e il book desiderato, decide *quanto il sistema e' autorizzato a
fare* in questo ciclo. Non decide *cosa quotare* (QuoteEngine) ne' *come
eseguire* (OMS).

Non-obiettivi v1:

- nessuna chiamata exchange/ccxt/WebSocket, rete, clock interno, persistenza,
  logging come effetto collaterale;
- **nessun Recovery finto**: riconciliazione, orphan adoption, restart bootstrap,
  outbox durevole, dedup fill durevole restano hook/input futuri (G01, G04, G05,
  G06). Il Risk li consuma come segnali **UNAVAILABLE** finche' non esistono;
- nessun accounting/P&L engine (usa `AccountingState` e un baseline passato);
- nessuna modifica di prezzo/quantita' degli ordini desiderati (no resize, no
  widening: la volatilita' resta del QuoteEngine);
- nessun directional bias, nessun uso di Flow/OBI (research-only);
- **per-symbol**: nessun limite portfolio/global in v1 (§14);
- nessun operator reset in-process: un HARD_STOP e' latched per l'intera sessione;
- nessun adapter live; il kill switch deve essere testabile **in Paper** prima di
  qualsiasi adapter live (roadmap §5D).

---

## 2. Posizione nell'architettura e sequenza del ciclo

`RiskInputs` contiene metriche derivate dal `DesiredOrderSet`, quindi il Risk
viene **dopo** il QuoteEngine, con un solo passaggio per ciclo:

```
snapshot base (capital, accounting, order store, market state)
   -> QuoteEngine -> QuoteDecision -> DesiredOrderSet
   -> costruzione RiskInputs completa (stesso snapshot + DesiredOrderSet)
   -> evaluate_risk(inputs, config) -> RiskDecision
   -> RiskGate (integration)
   -> OMS (run_oms_cycle) -> Paper Execution
```

Dipendenze consentite:

- `risk/` **non importa** `oms/`, `quote_engine/`, `paper_execution/`,
  `accounting/`, `market_data/`. Riceve solo value object propri (dataclass
  frozen, Decimal) costruiti da un adapter.
- Il **Risk Gate** vive in `integration/` (come `quote_inventory_bridge`,
  `oms_capital_bridge`): costruisce `RiskInputs`, chiama `evaluate_risk`, traduce
  `RiskDecision` in desired book effettivo e `PlaceGate` per l'OMS. `oms/` non
  importa `risk/`.
- Il QuoteEngine **non conosce** il Risk. Il Risk non puo' essere aggirato dal
  codice strategia: l'unico percorso verso `run_oms_cycle` passa dal Gate (I-4).
- `risk/` non vede mai `QuoteDecision`: vede solo metriche derivate dal book
  desiderato (§4).

Viste di capitale (`AGENTS.md`):

| Vista | Chi la usa |
|---|---|
| Total inventory | QuoteEngine (skew/side limits strategici) **e** Risk (limiti hard indipendenti) |
| Executable capacity | solo desired-book fisico |
| Available balance | solo fattibilita' dei nuovi PLACE nell'OMS (`pre_trade_capital`) |

Il Risk **non sostituisce** `pre_trade_capital` e non usa available balance come
proxy di inventory. Il place gate si applica **prima** dell'allocazione budget:
un PLACE vietato dal Risk non consuma budget.

---

## 3. Tipi di input: tri-state

### 3.1 `Reading[T]` — misure

```
SignalStatus = AVAILABLE | UNAVAILABLE

Reading[T]:
  status: SignalStatus
  value:  T | None
  cause:  str | None   # solo UNAVAILABLE; codice stabile (NOT_WIRED, NO_VALID_MARK,
                       #   SOURCE_ERROR, NOT_YET_OBSERVED, NO_CANCEL_PROVENANCE,
                       #   QUOTE_UNAVAILABLE, CLOCK_REGRESSION)
```

Invarianti di costruzione:

- `UNAVAILABLE` => `value is None` e `cause` valorizzata.
- `AVAILABLE` => `value is not None`, **tranne** per i `Reading` dichiarati
  esplicitamente `Reading[T | None]` (oggi solo `oldest_pending_new_age_ms` e
  `oldest_cancel_pending_age_ms`, §4.4), dove `AVAILABLE + None` significa
  "nessun elemento", mai "sconosciuto".
- `0` e' un valore valido. Mai convertire `UNAVAILABLE` in `0`, `None`/assenza in
  `0`, ne' `UNAVAILABLE` in `False`.

### 3.2 `HealthSignal` — flag prodotti da altri layer

```
HealthState = OK | BAD | UNAVAILABLE
HealthSignal: state: HealthState, cause: str | None
```

Il Risk non produce questi segnali. Dove l'upstream puo' fornire una *misura*
(es. eta' in ms), si preferisce `Reading` e il giudizio OK/BAD resta nel Risk con
la soglia del `RiskConfig`.

### 3.3 Esito per regola

```
RuleStatus = PASS | FAIL | NOT_EVALUABLE | DISABLED
```

- `NOT_EVALUABLE`: input necessario `UNAVAILABLE` (stessa filosofia di
  `DISCOVERY_GATE_V1`). **Non e' PASS.**
- `DISABLED`: regola spenta **esplicitamente** in config. Non e' NOT_EVALUABLE.

Ogni regola abilitata ha in config una `UnavailablePolicy`:

```
UnavailablePolicy = RECORD_ONLY | DEGRADE | VETO_NEW_ORDERS | HARD_STOP
```

(`DEGRADE` solo per regole di un singolo lato.) Quando la regola e'
`NOT_EVALUABLE` si applica quella severity piu' il codice `*_UNAVAILABLE` (il
nome del segnale in `unavailable_signals`). `RECORD_ONLY` non cambia l'azione ma
registra il segnale in `unavailable_signals` e nell'audit: decisione esplicita e
visibile, non un silenzioso "OK".

Profilo `PAPER_V1` (default di policy per i test; **non numerico**): segnali
critici per la correttezza del paper (book valido, eta' ticker/depth, mark per i
limiti in notional/ratio, eta' pending) = `VETO_NEW_ORDERS`; segnali non ancora
cablati (riconciliazione, stream health, exchange clock skew) = `RECORD_ONLY`.
Un profilo `LIVE` **non e' definito in v1**; prerequisito: tutti i segnali critici
con policy >= `VETO_NEW_ORDERS` e Recovery esistente.

---

## 4. Strutture dati

### 4.1 Input

```
RiskInputs (frozen)
  symbol: str
  evaluated_at_ms: int              # clock locale monotono, passato dal chiamante
  latch: RiskLatch                  # NORMAL al primo ciclo di sessione
  control: ControlInputs            # manual_kill_switch: bool
  position: PositionInputs
  orders: OrderInputs
  market: MarketInputs
  health: HealthInputs
  session: SessionInputs
```

### 4.2 Posizione e sessione

```
PositionInputs
  base_quantity, quote_quantity: Reading[Decimal]   # TOTAL inventory (non available)
  mark_price: Reading[Decimal]                       # mid se book valido, altrimenti UNAVAILABLE(NO_VALID_MARK)

SessionInputs
  baseline_realized_pnl: Decimal             # fissato dall'orchestratore a inizio sessione
  realized_pnl: Reading[Decimal]             # da AccountingState (fee gia' incluse)
  baseline_equity_quote: Reading[Decimal]    # UNAVAILABLE se non misurato all'avvio con mark valido
  equity_quote: Reading[Decimal]             # quote + base*mark; UNAVAILABLE senza mark valido
```

### 4.3 Mercato e salute

```
MarketInputs
  book_valid: Reading[bool]                  # 0 < bid < ask, finiti
  ticker_age_ms, depth_age_ms, trade_age_ms: Reading[int]   # solo received_ms locali
  volatility_age_ms: Reading[int]            # UNAVAILABLE se volatility_updated_ms e' None
  spread_bps, volatility_bps: Reading[Decimal]              # solo regole opzionali

HealthInputs
  stream_health: HealthSignal                # v1: UNAVAILABLE finche' non esiste una fonte
  reconciliation: HealthSignal               # v1: UNAVAILABLE (Recovery assente)
  exchange_clock_skew: HealthSignal          # v1: UNAVAILABLE
```

Le **eta' di mercato** sono proprieta' dello snapshot `MarketState`: l'adapter
usa `MarketState.local_timestamp_ms - *_received_ms`, e per la volatilita'
`MarketState.local_timestamp_ms - volatility_updated_ms`, interamente nel
dominio temporale di MarketState (mai exchange timestamp). Eta' negativa =>
`UNAVAILABLE(CLOCK_REGRESSION)`.
`RiskInputs.evaluated_at_ms` resta il clock locale del ciclo Risk/OMS per latch,
reject window e clock regression del Risk; non e' intercambiabile con il clock
MarketState senza un bridge esplicito di provenienza. G10 resta aperto: la
freshness di uno snapshot gia' costruito rispetto al ciclo corrente resta
responsabilita' dell'orchestratore/caller. Questa e' una chiarificazione di
provenienza dei clock, non una nuova policy Risk.

### 4.4 Ordini

```
OrderInputs
  active_order_count: Reading[int]
  active_notional_by_side: Reading[{BID: Decimal, ASK: Decimal}]      # residuo * prezzo, ordini attivi
  max_proposed_order_notional_by_side: Reading[{BID: Decimal, ASK: Decimal}]
        # dal DesiredOrderSet, sola lettura; 0 se non ci sono ordini proposti su quel lato
        # UNAVAILABLE(QUOTE_UNAVAILABLE) se il DesiredOrderSet non esiste (§6.3)
  recent_reject_timestamps_ms: Reading[tuple[int, ...]]               # updated_at_ms dei REJECTED, clock locale
  oldest_pending_new_age_ms:    Reading[int | None]
  oldest_cancel_pending_age_ms: Reading[int | None]
```

Semantica `oldest_*_age_ms`:

| Stato | Significato |
|---|---|
| `AVAILABLE` + `None` | nessun ordine di quel tipo |
| `AVAILABLE` + `int` | eta' valida in ms (il piu' vecchio) |
| `UNAVAILABLE` | eta' non determinabile |

Provenienza (calcolata dall'adapter, mai dal Risk):

- **PENDING_NEW**: `evaluated_at_ms - created_at_ms` del piu' vecchio
  `PENDING_NEW` attivo (`created_at_ms` e' il momento in cui l'OMS ha preparato
  il PLACE e non cambia fino all'ack).
- **CANCEL_PENDING**: **NON** da `updated_at_ms` (un fill lo aggiorna mentre il
  cancel resta pendente). Provenienza: l'ultimo
  `AuditEntry(COMMAND_PREPARED)` dell'`AuditTrail` il cui
  `prepared_command.command.command_type == CANCEL` e
  `prepared_command.order.client_order_id` coincide con l'ordine;
  eta' = `evaluated_at_ms - entry.recorded_at_ms`. Poiche' il planner non emette
  un nuovo CANCEL mentre `cancel_pending`, l'ultimo entry corrisponde al cancel
  attualmente pendente. Se **anche un solo** ordine `cancel_pending` non ha un
  entry corrispondente (audit assente, tronco, ordine impostato fuori dal ciclo
  OMS) => l'intero reading e' `UNAVAILABLE(NO_CANCEL_PROVENANCE)`: non si stima
  e non si ricade su `updated_at_ms`.

Note generali:

- `PositionInputs` usa **total inventory**, non available balance.
- Prezzi `float` di `OrderState` -> Decimal con `common/quantities.to_decimal`
  nell'adapter, non nel Risk.
- Costruzione: errori di programmazione (tipo sbagliato, negativo, non finito,
  simbolo incoerente) -> `ValueError`. **Non** sono `UNAVAILABLE`; l'input
  *mancante* in condizioni normali e' sempre `UNAVAILABLE` e non solleva.

---

## 5. Output

```
RiskAction (ordinato): ALLOW < DEGRADE < VETO_NEW_ORDERS < HARD_STOP

RiskDecision (frozen)
  spec_version: "RISK_ENGINE_V1"
  symbol, evaluated_at_ms
  action: RiskAction
  blocked_sides: frozenset[{"BID","ASK"}]  # lati con nuovi PLACE vietati
  cancel_resting: bool                     # pull di TUTTI gli ordini resting, non latched
  cancel_all: bool                         # protocollo hard stop, latched
  reason_codes: tuple[str, ...]            # ordine deterministico, §7
  primary_reason: str | None
  unavailable_signals: tuple[str, ...]     # NOT_EVALUABLE, ordinati
  evaluation: tuple[RuleResult, ...]       # tutte le regole, sempre, stesso ordine
  next_latch: RiskLatch
```

Semantica:

| Azione | Nuovi PLACE | Ordini resting | Note |
|---|---|---|---|
| `ALLOW` | permessi | invariati | `blocked_sides = {}` |
| `DEGRADE` | vietati su **un solo** lato | invariati (REPLACE: il cancel passa, il place successivo e' gated) | nessun resize, solo side-disable |
| `VETO_NEW_ORDERS` | vietati su entrambi | invariati, salvo `cancel_resting=True` | non latched; si rilascia quando le regole tornano PASS |
| `HARD_STOP` | vietati su entrambi | **cancel-all** | latched per la sessione, §8 |

Normalizzazione: se l'unione dei lati bloccati da regole `DEGRADE` copre entrambi
i lati, l'azione sale a `VETO_NEW_ORDERS`. `DEGRADE` implica
`|blocked_sides| == 1`; `VETO_NEW_ORDERS`/`HARD_STOP` implicano
`blocked_sides == {BID, ASK}`. `cancel_resting=True` implica `VETO_NEW_ORDERS` o
superiore; `cancel_all` solo con `HARD_STOP`.

**Non esiste un singolo `risk_ok: bool`.**

### 5.1 `cancel_resting` e' specifico per regola

`cancel_resting` **non** e' una conseguenza automatica di un VETO. E' un attributo
della regola, abilitato in v1 **solo** per i failure di *market observability*:

- `INVALID_BOOK`;
- stale `ticker` / `depth` oltre la soglia **pull** (`pull_after_ms`);
- `STREAM_FAILURE` con `HealthState.BAD`.

Non e' abilitato per inventory, order-count, reject burst, pending timeout,
volatilita' stale, clock regression, perdita di sessione (che e' HARD_STOP).

Razionale: vietare solo i nuovi ordini lascia ordini resting su un mercato che il
sistema non osserva piu' (adverse selection). Poiche' il failure e' globale sullo
stato di mercato, il pull riguarda **entrambi i lati**. Vale solo per esito `FAIL`:
una misura `UNAVAILABLE` (NOT_EVALUABLE) applica la propria `UnavailablePolicy`
(es. VETO) **senza** pull, perche' non sappiamo che il mercato sia davvero non
osservabile.

Rischio noto: **flapping** (cancel/place a ogni oscillazione della soglia). v1 non
ha isteresi (richiederebbe stato); la soglia a due livelli (`veto_after_ms` <
`pull_after_ms`) e il cooldown OMS per reject lo attenuano. Da valutare con dati
Paper; non si risolve nella v1.

---

## 6. Il Risk Gate e la modifica OMS

### 6.1 Sequenza per ciclo

1. Snapshot base coerente (capitale, accounting, order store, market state).
2. QuoteEngine -> `QuoteDecision` -> `DesiredOrderSet`.
3. Costruzione completa di `RiskInputs` dallo **stesso snapshot** e dal
   `DesiredOrderSet`; `evaluate_risk(inputs, config)`.
4. Gate:
   - `cancel_all=True` **oppure** `cancel_resting=True`: desired book effettivo =
     `DesiredOrderSet(symbol, orders=())` (cancel con le primitive OMS esistenti);
   - altrimenti: desired book effettivo = quello del QuoteEngine, invariato.
   In ogni caso `PlaceGate(blocked_sides, reason)` dalla decisione.
5. `run_oms_cycle(..., place_gate=PlaceGate | None)`.
6. La `RiskDecision` (azione, codici, `evaluation`) viene registrata nell'audit
   del ciclo.

**Un solo passaggio Risk per ciclo**: nessun pre-check prima del QuoteEngine.

### 6.2 Perche' serve il `PlaceGate` nell'OMS (R2, autorizzato)

Filtrare il desired book non basta: togliere un ordine dal book fa **cancellare**
il resting corrispondente, quindi `VETO_NEW_ORDERS` diventerebbe cancel-all. Servono
due leve distinte: *desired book vuoto* (cancel) e *place gate* (blocco PLACE senza
toccare i resting). Il gate si inserisce dove vive gia' il cooldown:

```
PlaceGate(blocked_sides: frozenset[str], reason: str)   # value object in oms/
build_oms_plan(..., place_gate: PlaceGate | None = None)
run_oms_cycle(..., place_gate: PlaceGate | None = None)
  # per ogni PLACE READY il cui lato e' in blocked_sides:
  #   PlanResult(WAIT, (), reason=f"risk_veto:{code}")
  # eseguito PRIMA dell'allocazione capital_budget
```

- `place_gate=None` **preserva integralmente** il comportamento frozen attuale
  (tutti i test esistenti invariati).
- `oms/` non importa `risk/`: l'adapter mappa `RiskDecision -> PlaceGate`.
- Autorizzato come task **R2 separato** (additivo su un layer frozen); non va
  nascosto dentro R1.
- Scartato: azzerare `PreTradeCapitalBudget` (confonde Risk veto con fondi
  insufficienti e viola i capital boundaries). Scartato: filtrare i
  `PreparedCommand` a valle (`prepare_place_command` ha gia' creato `PENDING_NEW`).

### 6.3 Il kill switch non dipende dal QuoteEngine

`RiskInputs` accetta l'assenza del `DesiredOrderSet`:
`max_proposed_order_notional_by_side = UNAVAILABLE(QUOTE_UNAVAILABLE)`. Se il
QuoteEngine fallisce, il Risk viene comunque valutato, e i percorsi
`manual_kill_switch` e HARD_STOP latched **devono** poter emettere il cancel-all
con desired book vuoto senza `QuoteDecision`. La propagazione esatta dell'errore
del QuoteEngine in condizioni normali resta quella esistente (R3 non la cambia,
ma lo testa).

### 6.4 Errore inatteso del Risk: fail-closed HARD_STOP

Normali input mancanti => `UNAVAILABLE`/`NOT_EVALUABLE`, **mai** eccezioni. Un'eccezione
inattesa (nella costruzione di `RiskInputs`, in `evaluate_risk`, nel Gate) e' un
bug e produce `HARD_STOP`:

- il Gate cattura `Exception` (non `BaseException`: interrupt/cancellazioni si
  propagano, lezione F01);
- helper puro nel pacchetto risk (testabile):
  `synthesize_error_decision(symbol, evaluated_at_ms, prior_latch)` -> `RiskDecision`
  con `action=HARD_STOP`, `cancel_all=True`, `blocked_sides={BID,ASK}`,
  `reason_codes=("RISK_EVALUATION_ERROR", "HARD_STOP_LATCHED", ...)`,
  `evaluation=()`, e `next_latch` in `HARD_STOP_CANCELLING` (se il latch
  precedente era gia' in una fase HARD_STOP, la fase non regredisce);
- conseguenza accettata: un bug nel Risk ferma la sessione fino a restart
  esplicito.

---

## 7. Precedenza e reason code

Tutte le regole sono **sempre valutate** (nessun short-circuit): audit uniforme e
codici completi.

Calcolo:

1. Per ogni regola: `RuleStatus` e, se `FAIL` o `NOT_EVALUABLE`, severity
   (`fail_action` o `UnavailablePolicy`), lati bloccati, flag `pull`.
2. `action = max(severity)`, normalizzazione §5, poi **latch** (§8) che puo' solo
   alzare.
3. `blocked_sides` = unione; `cancel_resting` = OR dei `pull` delle regole in
   `FAIL`; `cancel_all` solo se HARD_STOP.
4. `reason_codes` = **tutti** i codici delle regole che contribuiscono (FAIL, e
   NOT_EVALUABLE con policy diversa da `RECORD_ONLY`), ordinati per
   `(severity desc, indice fisso di catalogo §9, codice)`;
   `primary_reason = reason_codes[0]`.
5. `RECORD_ONLY` non entra in `reason_codes` ma in `unavailable_signals`.
6. Con HARD_STOP latched, `HARD_STOP_LATCHED` e' sempre presente, seguito dai
   `trigger_codes` persistiti nel latch e dagli eventuali codici di fase
   (`RECONCILIATION_UNAVAILABLE`, `RECONCILIATION_MISMATCH`,
   `IN_FLIGHT_UNRESOLVED`).

Stabilita' (I-6): reason code = stringhe ASCII maiuscole, **mai rinominate o
riusate**; si aggiungono soltanto. Un test golden fissa elenco e ordine di
catalogo.

Soglie: breach se `misura > limite` (uguale = PASS), salvo dove indicato; Decimal.

---

## 8. Hard stop come protocollo (latch)

Il Risk e' puro: lo stato del protocollo e' **input e output** (`RiskLatch` in
`RiskInputs`, `next_latch` in `RiskDecision`), tenuto in memoria
dall'orchestratore. Nessuna persistenza (G01): un riavvio del processo perde il
latch — motivo per cui Recovery serve prima del live.

```
RiskLatch (frozen)
  phase: NORMAL | HARD_STOP_CANCELLING | HARD_STOP_DRAINED | REQUIRES_SAFE_RESTART
  triggered_at_ms: int | None
  trigger_codes: tuple[str, ...]
  last_evaluated_at_ms: int | None     # per CLOCK_REGRESSION; next = max(prev, evaluated_at_ms)
```

Sequenza della roadmap: CANCEL ALL -> FREEZE NEW ORDERS -> RECONCILE STATE ->
REQUIRE SAFE RESTART. Transizioni (solo in avanti; **nessun ritorno a NORMAL**
nella sessione):

| Da | Condizione | A | Azione emessa |
|---|---|---|---|
| NORMAL | qualunque regola con severity `HARD_STOP` (FAIL o policy), `manual_kill_switch`, o errore Risk (§6.4) | HARD_STOP_CANCELLING | HARD_STOP, `cancel_all=True`, entrambi i lati bloccati (FREEZE dal primo ciclo) |
| HARD_STOP_CANCELLING | `active_order_count` AVAILABLE e `== 0` | HARD_STOP_DRAINED | HARD_STOP, `cancel_all=True` |
| HARD_STOP_CANCELLING | count `> 0` o UNAVAILABLE | resta | HARD_STOP, `cancel_all=True`; se `hard_stop_unresolved_after_ms` e' impostato e `oldest_pending_new_age_ms` lo supera, aggiunge `IN_FLIGHT_UNRESOLVED` |
| HARD_STOP_DRAINED | `reconciliation.state == OK` | REQUIRES_SAFE_RESTART | HARD_STOP |
| HARD_STOP_DRAINED | `reconciliation.state == BAD` | **resta DRAINED** | HARD_STOP + `RECONCILIATION_MISMATCH` |
| HARD_STOP_DRAINED | `reconciliation.state == UNAVAILABLE` | **resta DRAINED** | HARD_STOP + `RECONCILIATION_UNAVAILABLE` |
| REQUIRES_SAFE_RESTART | sempre | resta | HARD_STOP |

Proprieta':

- **Si avanza a `REQUIRES_SAFE_RESTART` solo se `reconciliation == OK`.** UNAVAILABLE
  non e' OK e non si dichiara mai riconciliato (nessun Recovery finto).
  Conseguenza voluta: in v1, senza fonte di riconciliazione, una sessione in hard
  stop resta in `HARD_STOP_DRAINED` fino al restart esplicito dell'operatore.
  `REQUIRES_SAFE_RESTART` e' raggiungibile solo con un segnale sintetico `OK` nei
  test o quando Recovery esistera'.
- **Monotonia (I-5)**: da una fase `HARD_STOP_*` l'azione non scende mai sotto
  HARD_STOP, anche se le regole tornano PASS.
- `cancel_all=True` in **tutte** le fasi HARD_STOP: idempotente (un ordine
  riapparso viene cancellato; `cancel_pending` -> WAIT) e ripetuto ogni ciclo.
- **Nessun operator reset in-process.** L'unica uscita e' creare un nuovo
  `RiskLatch(NORMAL)` = nuova sessione deliberata dell'orchestratore.
- **Limite noto (G03)**: un ordine `PENDING_NEW` non e' cancellabile dall'OMS. Il
  Risk resta in CANCELLING e segnala `IN_FLIGHT_UNRESOLVED`. In Paper l'ack
  arriva; in live serve la policy di timeout/riconciliazione di Recovery. Il kill
  switch v1 **non e' production-grade** per questo e per G01.

---

## 9. Catalogo regole v1

L'ordine del catalogo e' l'ordine di tie-break. Ogni soglia in tabella e' un
campo **obbligatorio quando la regola e' enabled** (§10). `Disp.` = disponibilita'
dell'input oggi (acceptance doc §16).

### 9.1 Rischio di posizione/capitale

| # | Reason code | Condizione | Lato bloccato | Fail action (v1) | Input | Disp. |
|---|---|---|---|---|---|---|
| R-INV-MAX | `MAX_INVENTORY_EXCEEDED` | `base_notional > max_base_notional` o `base_ratio > hard_max_base_ratio` | BID | DEGRADE | total base/quote, mark | AVAILABLE; senza mark NOT_EVALUABLE |
| R-INV-MIN | `MIN_INVENTORY_BREACHED` | `base_ratio < hard_min_base_ratio` | ASK | DEGRADE | idem | idem |
| R-ORD-NOTIONAL | `MAX_ORDER_NOTIONAL_EXCEEDED` | max notional proposto sul lato `> max_order_notional` | lato | DEGRADE | `DesiredOrderSet` (lettura) | AVAILABLE (UNAVAILABLE se QuoteEngine assente) |
| R-ORD-COUNT | `MAX_ACTIVE_ORDERS_EXCEEDED` | `active_order_count > max_active_orders` | entrambi | VETO_NEW_ORDERS | `OrderStore.active_orders` | AVAILABLE |
| R-CAP | `CAPITAL_LIMIT` | notional residuo attivo per lato `> per_symbol_capital_limit` | lato | DEGRADE | ordini attivi residuo*prezzo | DERIVABLE |
| R-REJ | `REJECT_BURST` | n. reject con `ts >= now - reject_window_ms` `>= reject_burst_count` | entrambi | VETO_NEW_ORDERS | `rejected_since` | AVAILABLE (non persistente, no retention) |
| R-PNEW | `PENDING_NEW_TIMEOUT` | `oldest_pending_new_age_ms > pending_new_timeout_ms` | entrambi | VETO_NEW_ORDERS | `created_at_ms` | DERIVABLE |
| R-PCXL | `CANCEL_PENDING_TIMEOUT` | `oldest_cancel_pending_age_ms > cancel_pending_timeout_ms` | entrambi | VETO_NEW_ORDERS | provenienza audit (§4.4) | AVAILABLE o UNAVAILABLE(NO_CANCEL_PROVENANCE) |
| R-LOSS-R | `SESSION_REALIZED_LOSS_LIMIT` | `realized_pnl - baseline_realized_pnl < -max_session_realized_loss` | entrambi | HARD_STOP | `AccountingState.realized_pnl` | AVAILABLE |
| R-LOSS-E | `SESSION_DRAWDOWN_LIMIT` | `equity - baseline_equity < -max_session_drawdown` | entrambi | HARD_STOP | equity con mark | richiede mark e baseline, altrimenti NOT_EVALUABLE |
| R-KILL | `MANUAL_KILL_SWITCH` | `control.manual_kill_switch` | entrambi | HARD_STOP | input esplicito | AVAILABLE |

Note:

- I limiti hard del Risk sono **indipendenti** da quelli strategici di
  `InventoryConfig`. Vincolo di coerenza verificato nell'adapter/config check, non
  nel Risk: `hard_max_base_ratio >= InventoryConfig.max_base_ratio` e simmetrico
  per il minimo (il Risk e' l'ultima rete, non il primo vincolo).
- R-LOSS-R e R-LOSS-E sono separate: la perdita realizzata e' sempre valutabile;
  l'equity richiede un mark. Mark o baseline mancante = `NOT_EVALUABLE`, non zero.
  Il mid e' un mark ottimistico (non e' un prezzo di uscita): limite dichiarato.
- Il baseline di sessione lo fissa l'orchestratore (Risk senza stato persistente);
  `realized_pnl` e' cumulativo.
- R-REJ: con il cooldown OMS (5 s per lato) la soglia deve essere coerente (non
  deve scattare con il solo comportamento normale del cooldown). Valori da
  calibrare con dati Paper.
- R-CAP e' "capitale impegnato a rischio": **diverso** da available balance, non lo
  sostituisce e non ne e' sostituito.
- Il Risk non rilegge `updated_at_ms` come proxy di eta' di cancel.

### 9.2 Rischio operativo/salute

| # | Reason code | Condizione | Lato | Fail action (v1) | `pull` | Input | Disp. oggi |
|---|---|---|---|---|---|---|---|
| R-BOOK | `INVALID_BOOK` | `book_valid == False` | entrambi | VETO_NEW_ORDERS | **si** | MarketState | AVAILABLE |
| R-STALE-T | `STALE_TICKER` | `ticker_age > veto_after_ms`; pull se `> pull_after_ms` | entrambi | VETO_NEW_ORDERS | **si** (oltre `pull_after_ms`) | `ticker_received_ms` | AVAILABLE |
| R-STALE-D | `STALE_DEPTH` | `depth_age > veto_after_ms`; pull se `> pull_after_ms` | entrambi | VETO_NEW_ORDERS | **si** (oltre `pull_after_ms`) | `depth_received_ms` | AVAILABLE |
| R-STALE-V | `STALE_VOLATILITY` | `volatility_age > veto_after_ms` | entrambi | VETO_NEW_ORDERS | no | `volatility_updated_ms` (None -> NOT_EVALUABLE) | AVAILABLE/None |
| R-STALE-TR | `STALE_TRADES` | `trade_age > veto_after_ms` | entrambi | RECORD_ONLY (trade usati da vol/flow; flow research-only) | no | `trade_received_ms` | AVAILABLE |
| R-CLK | `CLOCK_REGRESSION` | `evaluated_at_ms < latch.last_evaluated_at_ms` | entrambi | VETO_NEW_ORDERS | no | latch | AVAILABLE |
| R-STREAM | `STREAM_FAILURE` | `stream_health == BAD` | entrambi | VETO_NEW_ORDERS | **si** | HealthSignal | **UNAVAILABLE** (RECORD_ONLY) |
| R-RECON | `RECONCILIATION_MISMATCH` | `reconciliation == BAD` (in NORMAL) | entrambi | HARD_STOP | no | HealthSignal | **UNAVAILABLE** (RECORD_ONLY: Recovery assente) |
| R-SKEW | `EXCHANGE_CLOCK_ANOMALY` | `exchange_clock_skew == BAD` | entrambi | VETO_NEW_ORDERS | no | HealthSignal | **UNAVAILABLE** |
| R-ABN | `ABNORMAL_SPREAD` / `ABNORMAL_VOLATILITY` | `spread_bps > max_spread_bps` / `volatility_bps > max_volatility_bps` | entrambi | VETO_NEW_ORDERS | no | MarketState | AVAILABLE; soglie senza base empirica |

Note:

- Gli stali usano **solo** `*_received_ms` locali; mai exchange timestamp senza
  correzione esplicita (R-SKEW e' UNAVAILABLE per questo).
- Il pull vale solo per esito `FAIL` (§5.1). `pull_after_ms >= veto_after_ms`.
- R-ABN: abilitazione **esplicita** in config (nelle fixture v1: `enabled=False`).
  La volatilita' amplia gia' le distanze nel QuoteEngine; widening qui sarebbe
  doppio conteggio.
- Errori exchange non-reject (timeout, 5xx): non registrati da nessun layer oggi
  -> **fuori v1**; non si inventa l'input.

### 9.3 Disponibilita' (riepilogo)

- AVAILABLE ora: inventory totale, order count/notional, reject burst, eta'
  PENDING_NEW, eta' CANCEL_PENDING (se provenienza audit), realized P&L, eta' dei
  dati di mercato, kill switch manuale, clock regression.
- UNAVAILABLE ora (tri-state, nessuna finzione): reconciliation, stream health,
  exchange clock skew.
- Dipendenti da mark valido: equity/drawdown, limiti inventory in notional/ratio.

---

## 10. Configurazione (`RiskConfig`)

Principi:

- **Nessun default numerico arbitrario.** Nessuna soglia ha un valore di default
  nel codice; le fixture di test forniscono i valori.
- Ogni regola ha un campo `enabled` **esplicito, obbligatorio** (nessun default
  implicito). `enabled=False` -> `RuleStatus.DISABLED`.
- Se `enabled=True`, le soglie della regola sono **obbligatorie**: soglia assente
  o `None` => `ValueError` alla costruzione del config. `None` e assenza **non** si
  trattano mai come `0`; `0` e' una soglia valida con significato proprio.
- Ogni regola enabled ha `UnavailablePolicy` e, dove previsto, `fail_action`
  espliciti (il profilo `PAPER_V1` li fornisce come set non numerico).
- Regole stale: `veto_after_ms` obbligatorio; `pull_after_ms` obbligatorio come
  campo, di tipo `int | None` dove `None` significa **pull esplicitamente
  disabilitato**; se `int`, `>= veto_after_ms`.
- `hard_stop_unresolved_after_ms: int | None` (esplicito; `None` = nessun
  `IN_FLIGHT_UNRESOLVED`).
- Eccezione obbligatoria v1: `manual_kill_switch.enabled` deve essere `True`;
  il kill switch manuale non e' disabilitabile (`False` => `ValueError`).
- Con `reject_burst.enabled=True`, `reject_burst_count >= 1`; zero => `ValueError`.
  `reject_window_ms` resta un intero non negativo: `0` e' valido. Per la regola
  disabilitata restano valide le precedenti semantiche di soglie assenti/`None`.
- Il config e' frozen, validato alla costruzione, nessuna lettura di environment.

---

## 11. Invarianti (da testare)

- **I-1 Purezza/determinismo**: stesso `RiskInputs`+`RiskConfig` => stesso
  `RiskDecision`, bit-for-bit; nessun import di rete/ccxt/`time`/`random`/
  `os.environ`; input non mutati.
- **I-2 Tri-state**: nessun `UNAVAILABLE` produce `PASS`; `0`, `None` ("nessun
  ordine") e `UNAVAILABLE` restano distinti; `UNAVAILABLE` non e' `False`.
- **I-3 Output separati**: nessun `risk_ok: bool`; azione, lati, `cancel_resting`,
  `cancel_all` sono campi distinti.
- **I-4 Non aggirabile**: l'unico percorso orchestrato verso `run_oms_cycle`
  passa dal Gate; la strategia non riceve ne' modifica la decisione.
- **I-5 Monotonia hard stop**: le fasi del latch non regrediscono; HARD_STOP non
  scende per nessuna sequenza di input successivi; nessun reset in-process.
- **I-6 Reason code stabili**: elenco e ordine fissati da test golden.
- **I-7 Fail-closed**: un'eccezione inattesa del Risk (costruzione input, valutazione,
  Gate) produce HARD_STOP con `RISK_EVALUATION_ERROR`, mai ALLOW o VETO; input
  mancanti normali **non** sollevano.
- **I-8 Il Risk non altera il desired book**: non cambia prezzi/quantita'; puo'
  solo (via Gate) svuotarlo (cancel_all / cancel_resting) o gatare i PLACE.
- **I-9 Separazione capitale**: un PLACE vietato non consuma
  `PreTradeCapitalBudget`; il Risk non usa available balance come proxy.
- **I-10 Retrocompatibilita'**: `place_gate=None` => tutti i test OMS/Paper/
  Integration esistenti invariati.
- **I-11 Sequenza**: il Risk e' valutato esattamente una volta per ciclo, dopo il
  QuoteEngine, con il `DesiredOrderSet` di quel ciclo.
- **I-12 Provenienza cancel**: `oldest_cancel_pending_age_ms` non deriva mai da
  `updated_at_ms`; senza entry audit e' `UNAVAILABLE`.

---

## 12. Piano di test

**R1** (puro, `risk/risk_tests/`): ogni regola in PASS/FAIL/NOT_EVALUABLE/DISABLED
con valori esattamente al confine (`==` limite = PASS); config: `enabled` mancante,
soglia mancante con `enabled=True`, `None` != `0`, `pull_after_ms < veto_after_ms`;
precedenza con regole simultanee (DEGRADE bid+ask -> VETO; VETO+HARD_STOP ->
HARD_STOP; codici completi e ordinati); normalizzazione §5; `cancel_resting` solo
sulle tre regole di observability, solo su FAIL, mai su inventory/order-count/
reject/pending; latch: tutte le transizioni, **DRAINED resta DRAINED con
reconciliation UNAVAILABLE e BAD**, avanza solo con OK, monotonia su sequenze
deterministiche; `synthesize_error_decision`; golden dei reason code; purezza
(import graph + input non mutati); `Reading[int | None]` (AVAILABLE+None vs 0 vs
UNAVAILABLE); clock regression.

**R2** (OMS, additivo): `place_gate` blocca PLACE per lato, non tocca CANCEL/KEEP/
WAIT, non consuma budget, `None` = invariato, reason `risk_veto:*` nel piano e
nell'audit; REPLACE su lato bloccato -> il cancel passa, il place successivo e'
gated.

**R3** (integrazione + Paper):

- sequenza: Risk valutato dopo il QuoteEngine, una volta per ciclo;
- **kill switch in Paper**: ordini resting + `manual_kill_switch=True` => nessun
  nuovo PLACE, tutti i resting cancellati tramite Paper, store senza attivi, latch
  in `HARD_STOP_DRAINED` con `RECONCILIATION_UNAVAILABLE` (con segnale sintetico
  `OK` -> `REQUIRES_SAFE_RESTART`);
- kill switch/HARD_STOP latched funzionano anche se il QuoteEngine fallisce
  (desired assente);
- `PENDING_NEW` non confermato => resta in CANCELLING + `IN_FLIGHT_UNRESOLVED`;
- VETO da inventory/reject mantiene i resting; stale oltre pull svuota il book;
- eta' cancel-pending dall'audit: entry presente -> int corretto; fill durante
  cancel pending non cambia l'eta'; entry assente -> `UNAVAILABLE`;
- eccezione nel Risk -> HARD_STOP + `RISK_EVALUATION_ERROR`; `BaseException` si
  propaga;
- baseline P&L e loss cap end-to-end.

Nessun test esistente va indebolito; suite attesa >= 2069 piu' i nuovi.

---

## 13. Cosa NON fare in v1

- non spostare sizing/widening nel Risk (QuoteEngine ha gia'
  volatilita' -> inventario -> depth);
- non introdurre isteresi, ML, soglie adattive o regime detection;
- non sostituire `pre_trade_capital`;
- non anticipare Recovery: nessun `reconciled=True` fittizio;
- non rendere `cancel_resting` conseguenza automatica di un VETO;
- non aggiungere un secondo passaggio Risk (pre-QuoteEngine).

---

## 14. Rimandato e debito tecnico documentato

Rimandato:

- limiti portfolio/global (multi-symbol): v1 e' per-symbol, coerente con
  `run_paper_decision_cycle`;
- errori exchange non-reject e relative soglie;
- operator reset, isteresi / min-OK-cycles;
- profilo `LIVE`, persistenza del latch (dipende da §5E Persistence/Recovery);
- calibrazione delle soglie (richiede dati Paper e calibrazione fill model L2/L3).

Debito tecnico noto, **non risolto** da Risk v1:

- `OrderStore.rejected_since` e `AuditTrail.entries` senza retention (memoria
  crescente; scansione lineare nell'adapter): **da profilare** prima di
  intervenire, non ottimizzazione prematura da fare ora.
- `balance_engine` importa `_exact_product` privato (non legato al Risk).

---

## 15. Decomposizione in task

- **R1** — pacchetto `risk/` puro: modelli, tri-state, config, regole, evaluator,
  latch, `synthesize_error_decision`, test. Nessuna modifica ad altri pacchetti.
- **R2** — OMS: `PlaceGate` + parametro additivo `place_gate: PlaceGate | None = None`
  in `build_oms_plan`/`run_oms_cycle` (task esplicito su layer frozen).
- **R3** — Integration: Risk Gate, costruzione `RiskInputs` dallo stesso snapshot e
  dal `DesiredOrderSet`, provenienza eta' pending/cancel, audit della decisione,
  kill switch e2e in Paper.

R1 puo' partire prima che Recovery esista grazie al tri-state. Ordine: R1 -> R2 ->
R3; ogni task chiuso e con suite verde prima del successivo.

---

## 16. Decisioni chiuse e verifiche

### 16.1 Decisioni (chiudono le domande aperte della bozza 0.1)

| # | Tema | Decisione |
|---|---|---|
| D1 | Sequenza | QuoteEngine -> DesiredOrderSet -> RiskInputs completo -> evaluate_risk -> Gate -> OMS; un solo passaggio (§2, §6) |
| D2 | Latch + riconciliazione | DRAINED + UNAVAILABLE/BAD resta DRAINED; avanza solo con OK (§8) |
| D3 | Errore del Risk | eccezione inattesa => HARD_STOP + `RISK_EVALUATION_ERROR`; input mancanti normali => UNAVAILABLE (§6.4) |
| D4 | `cancel_resting` | per regola; solo INVALID_BOOK, stale ticker/depth oltre pull, STREAM_FAILURE BAD; entrambi i lati (§5.1) |
| D5 | Reset | nessun operator reset in-process; HARD_STOP latched per la sessione (§8) |
| D6 | Eta' pending | `Reading[int | None]`; PENDING_NEW da `created_at_ms`; CANCEL_PENDING da audit COMMAND_PREPARED, altrimenti UNAVAILABLE (§4.4) |
| D7 | OMS | `PlaceGate | None = None` autorizzato come R2; `None` preserva il comportamento frozen; `oms/` non importa `risk/` (§6.2) |
| D8 | Soglie | nessun default numerico; `enabled` esplicito; soglia obbligatoria se enabled; `None`/mancante != 0 (§10) |
| D9 | Scope | per-symbol; portfolio/global rimandato (§14) |
| D10 | Debito | `rejected_since` senza retention resta debito documentato, fuori da Risk v1 (§14) |

### 16.2 Verifiche non bloccanti durante l'implementazione

1. Provenienza del cancel: verificato che `CANCEL_REJECTED` azzera `cancel_pending`
   e il ciclo successivo puo' riprovare il cancel (nuovo `COMMAND_PREPARED`); quindi
   per un ordine ancora `cancel_pending` l'ultimo entry audit CANCEL e' quello
   corrente. Da coprire con test in R3 (cancel -> reject -> nuovo cancel). Se emerge
   un caso senza provenienza univoca, la regola resta `UNAVAILABLE`, non si stima.
2. Che nessun consumatore validi `PlanResult.reason` contro un elenco chiuso
   (oggi e' solo `str`) prima di introdurre `risk_veto:*`.
3. Che `HealthSignal` di stream health abbia, prima del live, una fonte reale
   (oggi UNAVAILABLE): non blocca R1-R3.

---

## HANDOFF

- **Stato verificato**: planner OMS, `AuditTrail`/`prepare_cancel_command`,
  `OrderStore`, `OrderState`, `AccountingState`, `MarketState`, hook acceptance
  §16/§17, all'HEAD af957fc. Nessun codice Risk scritto; nessun test eseguito.
- **Problemi reali**: nessun bug nuovo. Limiti dichiarati: kill switch non
  production-grade (G03 in-flight, G01 no persistenza latch, Recovery assente);
  con reconciliation UNAVAILABLE una sessione in hard stop resta DRAINED fino al
  restart esplicito; flapping possibile sul pull stale (nessuna isteresi in v1).
- **Modifiche consigliate ora**: implementare R1 -> R2 -> R3 come task Codex
  separati; ogni task con suite verde (baseline 2069) prima del successivo.
- **Modifiche rimandate**: portfolio/global, errori exchange non-reject,
  isteresi, operator reset, profilo LIVE, persistenza latch, calibrazione soglie,
  retention di `rejected_since`/audit.
- **Test da eseguire**: `python -B run_tests.py` dopo ogni task; nuovi test
  deterministici per I-1...I-12 (§12).
- **Domande ancora aperte**: nessuna bloccante. Verifiche non bloccanti in §16.2.

---

## Appendix A — Stable reason code catalogue (I-6)

Catalogo derivato dalle costanti attuali in `risk/risk_files/risk_rules.py`.
`RULE_CATALOGUE` e `UNAVAILABLE_CATALOGUE` sono accoppiati per indice, nello
stesso ordine del codice; `None` indica che non esiste una variante unavailable.

| Indice | RULE_CATALOGUE | UNAVAILABLE_CATALOGUE |
|---|---|---|
| 0 | `MAX_INVENTORY_EXCEEDED` | `MAX_INVENTORY_UNAVAILABLE` |
| 1 | `MIN_INVENTORY_BREACHED` | `MIN_INVENTORY_UNAVAILABLE` |
| 2 | `MAX_ORDER_NOTIONAL_EXCEEDED` | `PROPOSED_ORDER_NOTIONAL_UNAVAILABLE` |
| 3 | `MAX_ACTIVE_ORDERS_EXCEEDED` | `ACTIVE_ORDER_COUNT_UNAVAILABLE` |
| 4 | `CAPITAL_LIMIT` | `ACTIVE_NOTIONAL_UNAVAILABLE` |
| 5 | `REJECT_BURST` | `REJECT_HISTORY_UNAVAILABLE` |
| 6 | `PENDING_NEW_TIMEOUT` | `PENDING_NEW_AGE_UNAVAILABLE` |
| 7 | `CANCEL_PENDING_TIMEOUT` | `CANCEL_PENDING_AGE_UNAVAILABLE` |
| 8 | `SESSION_REALIZED_LOSS_LIMIT` | `REALIZED_PNL_UNAVAILABLE` |
| 9 | `SESSION_DRAWDOWN_LIMIT` | `SESSION_EQUITY_UNAVAILABLE` |
| 10 | `MANUAL_KILL_SWITCH` | `None` |
| 11 | `INVALID_BOOK` | `BOOK_UNAVAILABLE` |
| 12 | `STALE_TICKER` | `TICKER_AGE_UNAVAILABLE` |
| 13 | `STALE_DEPTH` | `DEPTH_AGE_UNAVAILABLE` |
| 14 | `STALE_VOLATILITY` | `VOLATILITY_AGE_UNAVAILABLE` |
| 15 | `STALE_TRADES` | `TRADE_AGE_UNAVAILABLE` |
| 16 | `CLOCK_REGRESSION` | `None` |
| 17 | `STREAM_FAILURE` | `STREAM_HEALTH_UNAVAILABLE` |
| 18 | `RECONCILIATION_MISMATCH` | `RECONCILIATION_UNAVAILABLE` |
| 19 | `EXCHANGE_CLOCK_ANOMALY` | `EXCHANGE_CLOCK_UNAVAILABLE` |
| 20 | `ABNORMAL_SPREAD` | `SPREAD_UNAVAILABLE` |
| 21 | `ABNORMAL_VOLATILITY` | `VOLATILITY_UNAVAILABLE` |

`PHASE_CATALOGUE`, nell'ordine del codice:

1. `RISK_EVALUATION_ERROR`
2. `HARD_STOP_LATCHED`
3. `IN_FLIGHT_UNRESOLVED`

I codici `*_UNAVAILABLE` rappresentano segnali non disponibili e compaiono in
`unavailable_signals` secondo la semantica dell'evaluator; la policy decide
anche se contribuiscono a `reason_codes`. Il protocollo puo' aggiungere
`RECONCILIATION_UNAVAILABLE` ai reason di fase. I codici sono append-only:
non si rinominano e non si riusano.

### R1 implementation notes

1. **NO_VALID_EQUITY**: equity totale zero => regole di inventory-ratio
   `NOT_EVALUABLE` con causa `NO_VALID_EQUITY`; nessun rapporto inventato da
   `0/0`. Coerente con `calculate_base_ratio` del QuoteEngine, che restituisce
   `None` quando non esiste una equity totale significativa.
2. **cancel_all vs cancel_resting**: durante HARD_STOP `cancel_all=True` e
   `cancel_resting=True` possono coesistere senza contraddizione. In R3
   `cancel_all` e' un superset stretto / istruzione piu' forte di `cancel_resting`.
3. **Manual kill switch**: il motore lo onora in ogni fase rilevante; la
   configurazione v1 non permette di disabilitarlo.
