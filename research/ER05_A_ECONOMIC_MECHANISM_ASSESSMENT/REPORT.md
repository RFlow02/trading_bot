# STARK — ER05-A: Economic Mechanism Preservation Assessment

## Esito

**Il Quote Engine attuale conserva i meccanismi fondamentali a livello di architettura per un singolo mercato: più livelli dinamici, distribuzione del capitale e riciclo dell'inventario attraverso quote BID/ASK. Il passaggio intenzionale da KAMA a mid-price/spread cambia la geometria e il comportamento economico, non elimina questi meccanismi. Non emerge un motivo tecnico per reintegrare automaticamente KAMA.**

Il riciclo è aggregato per simbolo: i BUY alimentano Accounting, la disponibilità di base finanzia le ASK e i SELL restituiscono quote currency. Non è un circuito indipendente BUY n → SELL n. Questa è una differenza di modello economico da rendere esplicita, non un difetto da correggere prima di aver deciso se l'identità per banda sia davvero necessaria.

La continuità dell'intero processo multi-mercato resta **parziale**: il Pair Selector esiste, ma non è un gestore del portafoglio; mancano una composizione qualificata per ritiro/sostituzione dei mercati con inventario residuo e un budget globale condiviso tra simboli. Repricing, validazione venue e realismo Paper richiedono inoltre le verifiche descritte sotto. Nessuna redditività è dimostrata da questa valutazione.

**Prossimo passo minimo proposto: qualificare offline il closed loop esistente, con scenari di capitale e riciclo BID/ASK.** Nessuna nuova policy, nessun nuovo modulo di Accounting/OMS, nessuna ottimizzazione dei parametri e nessuna implementazione KAMA in ER05-A.

## 1. Perimetro, autorità e fonti

Valutazione del working tree di `RFlow02/trading_bot`, ramo `master`, HEAD iniziale `b8302b69136838272116e0e97780775271679c93`. Due modifiche locali preesistenti (`pair_selection/selector_files/market_universe_updated.py`, `run_tests.py`) e `Claude outputs/D1_3_3C_RECOVERY_CLOCK_UNAPPLIED.patch` sono preservate. I riferimenti descrivono il contenuto locale effettivamente letto, con hash in SOURCE_REFERENCES.json: non si assume che la modifica locale al selector coincida con il blob di HEAD.

La richiesta corrente e la sua correzione definiscono il lavoro. Il Pine allegato è materiale di riferimento, non un'autorizzazione a eseguire richieste TradingView o trading; le istruzioni di acquisizione nei report storici sono documentazione. È autorizzata la pubblicazione del report mediante commit/push, non una modifica produttiva. Nessun codice, test, configurazione, contratto frozen o strategia esistente è stato modificato. Non sono stati eseguiti bot, ordini, catture o richieste ai feed/API di mercato. Sono state consultate pagine ufficiali di documentazione.

Fonti: AGENTS.md; i nove layer richiesti; contratti OMS/Paper, Capital, Risk e Recovery; Audit 03/04 ed ER03-INJ; decisione ER04; Pine `Noise screener - NON API - vol filtered + freq (1).txt`, SHA256 `216a97e9c298abfe650f4daa6705bfa7053e68f2eb03680ee51ce5013bb1b572`. Inventariate staticamente le dichiarazioni di **100 moduli** dei nove layer, senza importare o avviare codice di trading. Inventario completo e controlli locali restano nella directory di lavoro; INTERFACE_MAP.json contiene le interfacce centrali alla valutazione.

L'ER04 ha concluso `STOP_MICROPRICE_DEVELOPMENT` per il semplice microprice top-of-book sui dati studiati. Questa conclusione non prova né invalida KAMA, non autorizza un nuovo forecaster e non impone di cambiare il riferimento mid del Quote Engine. [Decisione ER04](../ER04_MICROPRICE_PREDICTIVE_VALIDATION/FINAL_DECISION.md).

Categorie usate: **SODDISFATTO** = funzione/contratto presente per il perimetro dichiarato; **PARZIALE** = riuso possibile con condizioni o composizione mancante; **GAP REALE** = responsabilità necessaria al processo completo non coperta; **SCELTA INTENZIONALE** = comportamento diverso coerente con l'evoluzione dichiarata; **DA DEFINIRE** = regola economica che non si può inventare. Sono giudizi sul software letto, non un nuovo pass di test o una garanzia exchange.

## 2. Confronto economico: manuale e policy attuale

| Meccanismo | Strategia manuale / benchmark Pine | Stack attuale | Valutazione e implicazione |
|---|---|---|---|
| Riferimento delle bande | Minimo delle due KAMA, con general offset | Mid del top valido; distanza funzione dell'half-spread | **SCELTA INTENZIONALE.** Cambiano esposizione direzionale, prezzi, frequenza dei riordini e distanza dal mercato; non manca un centro di riferimento |
| Multibanda | Fino a 10 bande per lato, distanza % del close o ATR | `num_levels`, `bid_k/ask_k`, `bid_step/ask_step`; due lati o uno solo | **SODDISFATTO strutturalmente.** Il numero effettivo può ridursi dopo tick merge e filtri minimi |
| Adattamento | KAMA/close/ATR muovono livelli su timeframe del grafico | Mid/spread cambiano con MarketState; volatilità, inventory skew e depth sizing opzionali | **SCELTA INTENZIONALE.** Non equivale alla dinamica lenta della KAMA; non importare automaticamente ATR o gli offset storici |
| Distribuzione USDT | Budget iniziale su BUY; Pine usa `/10` anche con meno bande | Target per lato distribuito con pesi geometrici normalizzati | **SODDISFATTO.** Ripartizione differente ed esplicita; budget target non è un'autorizzazione a spendere riserve già impegnate |
| Inventario dopo BUY | Quantità acquistata su SELL, preferibilmente banda speculare | Accounting per simbolo; quote ASK dimensionate da inventario/capacità | **SODDISFATTO come riciclo aggregato.** Nessun trasferimento automatico di un lotto a una SELL della stessa banda |
| SELL sotto costo | Consentita seguendo la banda | ASK basate sulla geometria; nessun floor al costo in Quote Engine, OMS o `apply_maker_fill` | **SODDISFATTO.** Accounting realizza la perdita; Risk può interrompere per perdita/drawdown, senza riprezzare al costo |
| Capitale riutilizzato | Proventi SELL tornano ai BUY | Feedback accredita quote; prossimo snapshot rende possibile nuovo BID | **SODDISFATTO condizionato al carry del nuovo stato.** Non è reinvestimento illimitato: target, ratio e Risk restano vincoli |
| Ordini persistenti | Restano fino a fill/riallineamento/sospensione | Desired vs actual, KEEP, CANCEL, replace in due fasi | **SODDISFATTO tecnico.** Non c'è un TTL intrinseco uguale alla lifetime 4600 ms dei controfattuali ER03 |
| Priorità in coda | Costo di cancel/replace implicito nella manualità | KEEP su stesso prezzo e quantità; KEEP anche dopo partial coperta | **PARZIALE.** Ogni nuovo prezzo diverso può richiedere replace; nessuna isteresi temporale/economica qualificata |
| Selezione mercati | Operatore + screener/counter virtuali | Gate0, shortlist, PairProfile, hard gates e ranking; discovery registrata | **SODDISFATTO come selezione/ricerca.** Non garantisce fill o P&L, né attiva automaticamente i mercati del portfolio |
| Sospensione/abbandono | Fermare ingressi e gestire crypto residua | Kill/Risk/cancel/drain esistono; runner Paper supervisionato vincolato | **PARZIALE / GAP di composizione.** Cancel/drain degli ordini non liquida né trasferisce inventario |
| Allocazione tra mercati | USDT condivisi, crypto immobilizzata sul mercato acquistato | Stato Accounting/budget per simbolo; discovery budget non è wallet esecutivo globale | **GAP REALE** se si vuole operare più simboli simultaneamente sullo stesso conto |

Questi elementi non rendono le due strategie economicamente equivalenti. La geometria KAMA tende a conservare una memoria del prezzo; il mid segue il mercato attuale e la larghezza dello spread. Una banda SELL del modello mid può scendere più rapidamente con il book; una variazione di spread può aumentare/ridurre quote anche senza uno spostamento KAMA equivalente. Sono conseguenze della scelta, non nuove stime quantitative.

Il modello attuale è un inventario comune gestito con limiti/target. Non massimizza necessariamente la liquidazione di tutto ciò che è stato acquistato: `ask_target_notional`, minimum amount/notional, dust e `min_base_ratio` possono lasciare base in portafoglio. Se l'intento economico è vendere sempre il 100% di ogni acquisto prima del prossimo BUY, questo non è il contratto attuale e richiede una decisione esplicita. Non va spacciato per bug del Quote Engine.

## 3. Mappa dei moduli e delle interfacce riutilizzabili

| Owner | Interfacce effettive | Riuso e limite |
|---|---|---|
| `pair_selection` | `filter_gate0`, `minimum_order_notional`, `is_budget_compatible`; `PairProfile`, `SelectorConfig`, `evaluate_hard_gates`, `select_pairs` | Riuso invariato di eleggibilità/ranking su input qualificati. Il budget minimo non verifica griglia, fee, massimi né condivisione tra simboli. Frequency/cycle proxy non sono esecuzioni |
| `market_data` | `build_market_state`, `raw_book_consumable`, `is_state_ready`, `is_state_fresh`, `update_volatility_sample`; driver/supervisor MEXC | Top, depth, trades e volatilità campionata esistono. Quote Engine delega freshness/health al caller. Nessun OHLCV/KAMA/ATR nello stato corrente, coerente con la policy attuale |
| `quote_engine` | `generate_quotes(MarketState, QuoteConfig, InstrumentConstraints, …) -> QuoteDecision`; `QuoteLevel`; `quantize_price`, `calculate_level_notionals`, `normalize_side_quotes` | Policy pura, senza exchange, ordini o storico persistente. Riuso invariato per le bande mid/spread, budget e normalizzazione. Merge/renumber dimostrano che `level` è un livello di quotazione, non un'identità di lotto |
| `quote_engine.inventory/sizing` | `InventoryState`, `ExecutableCapacity`, `calculate_base_ratio`, `calculate_inventory_capacities`, `apply_inventory_ratio_limits`, `cap_target_notionals_by_depth` | Totali per ratio/skew; capacità fisica per side target. La depth è quella rappresentata nello stato, non osservazione della coda reale di ogni futura banda |
| `integration` capitale | `build_capital_cycle_snapshot`, `build_quote_executable_capacity`, `build_pre_trade_capital_budget` | Snapshot comune: totale strategico, capacità desiderata e saldo disponibile sono tre concetti separati. Non sottrarre le riserve due volte al desired book |
| `oms` normalizzazione | `ExecutionConstraints`, `normalize_quote_decision -> DesiredOrderSet`, `quantize_amount_down` | Floor alla griglia, minimum amount e minimum actual notional. Il normalizer non fa preflight venue completo e non conserva `QuoteLevel.level` |
| `oms` lifecycle | `diff_orders`, `orders_match`, `covered_after_fills`, `plan_action`, `run_oms_cycle`, `OrderStore`, `ClientOrderIdGenerator`, `AuditTrail` | KEEP, attesa ack/cancel pending, replace=CANCEL prima e PLACE in ciclo successivo, cooldown reject e funding Decimal. Non è un allocatore per banda |
| `paper_execution` | `create_paper_exchange`, `route_prepared_command`, `PaperExchange`, `EventQueue`, `PaperLatencyConfig`, `LocalTimeGuard` | Matching/partial/cancel/latency simulati, volume condiviso. Non è un adapter per ordini reali. Un order type maker con reject all'arrivo non è nel DTO Paper |
| `accounting` | `AccountingState`, `FeeSchedule`, `apply_execution_result`, `apply_maker_fill`, `calculate_available_balance` | Autorità unica per base/quote, costo medio, realized P&L e fee; riserva anche cancel-pending. Cost basis medio del simbolo, non BUY n indipendenti |
| `risk` | `RiskConfig`, `RiskInputs`, `RiskDecision`, `RiskLatch`, `evaluate_risk` | Veto, degrade, hard stop, loss/drawdown, health e timeout. Config esplicita e semantica frozen; non aggiungere un secondo motore Risk per la strategia |
| `integration` ciclo | `run_paper_decision_cycle`, `run_paper_feedback_cycle`, `run_paper_closed_loop_step`, `run_risk_oms_cycle` | La composizione **attuale** già usa Quote Engine v1. Feedback restituisce Accounting e fill IDs da passare al ciclo successivo. Risk una volta, OMS una volta, fail-stop dopo effetti parziali |
| `recovery` | `DurableJournal`, prepared/feedback callbacks, `record_state_checkpoint`, `restore_owners`, `RecoveryCoordinator`, riconciliazione/lineage | Riuso del protocollo esistente per i suoi owner. Restore logico non ricostruisce PaperExchange e non autorizza resume della coda; stato KAMA/lotto ipotetico non è nel checkpoint |

Riferimenti centrali: [Quote Engine](../../quote_engine/quote_files/quote_engine.py#L514), [snapshot capitale](../../integration/integration_files/capital_cycle_snapshot.py), [normalizer](../../oms/oms_files/order_normalizer.py), [diff](../../oms/oms_files/diff_engine.py), [planner](../../oms/oms_files/action_planner.py), [Accounting](../../accounting/accounting_files/accounting_engine.py), [ciclo decisione](../../integration/integration_files/paper_decision_cycle.py), [feedback](../../integration/integration_files/paper_feedback_cycle.py), [Risk gate](../../integration/integration_files/risk_gate.py), [checkpoint](../../recovery/recovery_files/state_bridge.py).

```mermaid
flowchart LR
  PS[Pair Selector: eleggibilità e ranking] --> I[Integration: mercato ammesso]
  MD[Market Data: snapshot valido e fresco] --> Q[Quote Engine v1: mid e spread]
  C[CapitalCycleSnapshot] --> Q
  Q --> N[DesiredOrderSet normalizzato]
  N --> R[Risk e OMS: piano e riserve]
  R --> P[Paper: matching condiviso]
  P --> F[Feedback OMS: fill nuovi]
  F --> A[Accounting: base e quote]
  A --> C
  RC[Recovery: evidenza e checkpoint] --- I
  I --> Q
```

Il collegamento Selector → mercato ammesso nel diagramma indica la responsabilità di composizione richiesta, non un controller portfolio già dimostrato. I layer restano quelli esistenti; non serve introdurre un nuovo sottosistema per quote, capitale o accounting.

## 4. Geometria e allocazione attuali: cosa viene davvero preservato

Per un book valido:

`M = (best_bid + best_ask)/2`

`H = (best_ask − best_bid)/M × 10000 / 2`

`distance(side,n) = H × (k_side + step_side × (n−1))`

`BID_n = M × (1 − distance/10000)`; `ASK_n = M × (1 + distance/10000)`.

Prezzi BID quantizzati verso il basso, ASK verso l'alto; livelli allo stesso tick accorpati; ordini sotto minimo esclusi. Pesi `w_n = decay^(n−1)` e `B_n = target × w_n / Σw`: con decay = 1 la divisione è uniforme per il numero di livelli configurato. Dopo scarto dei minimi i fondi non sono ridistribuiti automaticamente. Non garantire esattamente N ordini per lato.

`generate_quotes` applica, quando abilitati, **volatilità → inventario → depth sizing**, con precedenza dei gate originaria. Lo skew usa l'inventario totale, non i soli saldi liberi; i limiti di ratio possono sopprimere un lato. Sono regole intenzionali di gestione dello stock, differenti dal counter/cooldown del Pine. La volatilità disponibile è quella campionata dal feed, non ATR.

Al tempo dello snapshot valido, quote positive attorno al mid con distanze positive sono passive rispetto al top osservato; quantizzazione verso l'esterno conserva tale intenzione. Questo non garantisce passività all'arrivo exchange, dopo latenza e movimenti del book.

**Dipendenze dati della policy attuale.** Servono top/depth consumabili, timestamp exchange e locali distinti, continuità/health/freshness verificate dal caller e campioni di mid validi per la volatilità quando abilitata. Una volatilità in bps assente o scaduta va trattata secondo i gate esistenti, non sostituita con un ATR ricostruito. Occorrono inoltre constraints di simbolo e griglia quantità coerenti, fee esplicite, Accounting iniziale con cost basis dello stock e ordini/fill IDs riconciliati. Il replay deve documentare quando ciascun input era disponibile e la copertura dei livelli effettivamente quotati. OHLCV e warmup KAMA non sono dipendenze della policy mid/spread; la loro analisi resta nel benchmark storico separato.

L'assenza di una callback per policy alternativa in `run_paper_decision_cycle` era rilevante solo per l'ipotesi iniziale di reintegrazione KAMA. **Per l'obiettivo corretto non è un gap:** la funzione chiama proprio la policy che dobbiamo qualificare. Non falsificare MarketState per cambiare il mid, non reinterpretare `bid_k/ask_k` come parametri KAMA, non introdurre un plugin solo per questo assessment. Il contratto `QuoteDecision → normalize_quote_decision` è un confine di confronto utile qualora una futura richiesta separata autorizzi un benchmark alternativo; oggi non serve implementarlo.

## 5. Capitale e riciclo: sequenza minima già disponibile

1. Un owner seriale cattura Accounting e ordini attivi coerenti. `build_capital_cycle_snapshot` ricava totale, executable capacity e budget disponibile, comprese le riserve di ordini PENDING_NEW/OPEN/PARTIAL e cancel-pending.
2. Quote Engine genera l'intero desired book con i target. `normalize_quote_decision` produce quantità alla griglia; Risk e OMS decidono quali nuovi PLACE sono ammissibili e finanziati. Gli ordini KEEP già coperti non vanno cancellati perché il saldo libero è ridotto dalle loro stesse riserve.
3. Un BUY partial nuovo viene applicato da OMS una sola volta. `ExecutionApplyResult.applied_fill` alimenta Accounting: base aumenta di q, quote scende di q×p più fee maker in quote, costo medio cambia. Il residuo BUY continua a riservare fondi.
4. L'orchestratore porta il nuovo Accounting e `processed_fill_ids` al ciclo seguente. La nuova base alimenta la capacità ASK; l'attivazione/quantità dipende da target e ratio, non da un counter di attraversamento della KAMA.
5. Un SELL partial sottrae base e accredita proventi netti; Accounting realizza P&L anche negativo. Il residuo ASK resta riservato. I fondi liberati tornano al budget BID del ciclo successivo, con gli stessi gate.

Riusare la funzione di feedback, non chiamare `apply_maker_fill` una seconda volta per la strategia. Le fee sono già nei cash flow/costo/P&L; `fees_paid_quote` è cumulativo informativo, non un'altra detrazione.

Il cap ASK usa una quantità base fisica, mentre `QuoteLevel.notional` è quote currency e il normalizer divide per il prezzo. Nel modello v1 gli ASK sono sopra il riferimento mid; i target limitati dal valore base al mid sono una capacità conservativa per la ladder. Verificare comunque le quantità aggregate con il budget Decimal. Non usare questo ragionamento automaticamente per un benchmark KAMA con prezzi differenti dal mid.

Un esempio concettuale, senza simulazione eseguita: all'avvio con sola USDT, capacità ASK zero; dopo un BUY valido compare base e può comparire ASK; dopo un SELL torna USDT e può aumentare la capacità di nuovo BUY. Se il chiamante riusa il vecchio Accounting, il riciclo si interrompe nonostante tutte le funzioni siano corrette. Il test end-to-end deve controllare proprio il carry dello stato.

**Associazione BUY/SELL.** Accounting a costo medio è sufficiente al meccanismo aggregato e va mantenuto come autorità unica. `DesiredOrder` contiene simbolo, lato, prezzo e quantità; non contiene level/band/lot ID. Merge, filtri e replace possono cambiare numero e associazione dei livelli. Non dedurre BUY n → SELL n dai numeri rinumerati, dal prezzo o dal solo client order ID.

Solo se una futura decisione richiedesse circuiti speculari indipendenti, servirebbe una proiezione di attribuzione nello stato dell'orchestratore esistente, legata a PreparedCommand/client ID e **fill effettivamente nuovi**, con riconciliazione alla base di Accounting. Essa non sarebbe un secondo wallet, una nuova fonte P&L o un nuovo lifecycle OMS. Oggi questa proiezione non è necessaria e **non è proposta come implementazione**. Il costo medio pooled resta diverso dal risultato attribuibile a un singolo lotto, anche se si conservano annotazioni analitiche.

## 6. Repricing, partial fill e maker passivo

### Copertura esistente

`orders_match` confronta prezzo e quantità residua. `covered_after_fills` permette KEEP se stesso simbolo/lato/prezzo e `remaining <= desired <= original`: una partial non forza cancel/refill per recuperare la quantità originale. Se desired è sotto remaining o sopra original, non è coperta. Anche una partial KEEP implica che il desired target non venga ripristinato immediatamente: è un compromesso intenzionale tra esposizione e priorità.

Un REPLACE di un ordine OPEN/PARTIAL produce prima CANCEL; PENDING_NEW aspetta ack, cancel-pending aspetta conferma. Il ciclo successivo considera lo stato aggiornato e il nuovo target, evitando rilancio anticipato del vecchio residuo. FILL prima di ack, ack tardiva e dedup fill sono gestiti dal contratto OMS. Riserve persistono fino a evento terminale applicato, non fino alla richiesta di cancellazione. [OMS](../../oms/oms_files/oms_engine.py), [response handler](../../oms/oms_files/execution_response_handler.py).

### Condizioni ancora da qualificare

- Prezzo diverso di un tick può generare replace. Il codice non dimostra una soglia di movimento, un dwell time o una policy di coalescing. Il costo di priorità è plausibile ma non quantificato: non dichiarare perdita sistematica osservata senza un esperimento.
- Un nuovo ciclo con saldo/base mutati può cambiare quantità, pur lasciando prezzo uguale. Isteresi sulle quantità deve rispettare limiti di rischio e non trattenere esposizione eccessiva. Nessuna soglia nuova è scelta qui.
- Le bande sono dinamiche, ma più aggiornamenti mentre un cancel è in flight richiedono che si usi l'ultimo desired set dopo la conferma, non il prezzo congelato alla prima richiesta.
- Evitare un secondo ordine attivo allo stesso lato/prezzo: `_select_trade_target` nel PaperExchange rifiuta più ordini al prezzo perché manca un modello di coda condivisa. Il merge della ladder è utile ma non prova che un nuovo desired price non coincida con un altro ordine ancora in flight.
- Un desired set internamente non crossed non basta durante la transizione: una nuova ASK potrebbe incrociare un vecchio BID ancora attivo o viceversa. Va verificata la compatibilità con **tutti** gli ordini propri aperti/pending-cancel, non soltanto con le nuove quote.

Per un'eventuale estensione futura, il punto naturale di stabilizzazione è l'orchestrazione già esistente prima della normalizzazione/OMS, basata su prezzi/quantità quantizzati e ordini attivi. Safety pull, Risk e limiti hanno priorità su qualsiasi debounce. Non alterare `diff_orders` per occultare differenze e non trasformare un ordine realmente cambiato in KEEP. Prima misurare con test e tracce se una stabilizzazione aggiuntiva serve davvero.

### Vincoli MEXC e limiti di garanzia

`filter_gate0` richiede active spot USDT, API-enabled ID e LIMIT_MAKER nei metadati forniti. `ExecutionConstraints` copre tick/minimum notional/amount step/minimum amount; il preflight del ciclo verifica coerenza esatta con la griglia Paper. Ciò non equivale a controllo completo di massimi, permission per lato, filtri dinamici, fee/account o rate budget.

`venue_preflight.check_candidate` e `VenueContract` sono specializzati **ETH/USDT**; il runner supervisionato ha un piano e consenso vincolati a quel mercato. Non basta cambiare una stringa per applicarli alle coppie del Selector. La documentazione exchange distingue tipi ordine, limiti e permessi di simbolo; un futuro adapter reale deve verificare LIMIT_MAKER e la sua risposta, senza fallback taker silenzioso. [MEXC exchange information](https://www.mexc.io/api-docs/spot-v3/market-data-endpoints/exchange-information), [ordine](https://www.mexc.io/api-docs/spot-v3/spot-account-trade/new-order), [STP](https://www.mexc.com/support/article/introduction-to-self-trade-prevention-stp-17827791526132).

Il CCXT 4.5.78 installato mappa `postOnly` al tipo LIMIT_MAKER, ma il routing del repository analizzato è **Paper**: leggere quella funzione non implementa né qualifica un adapter reale. `PaperOrder` non ha un campo post-only e `_process_place_arrival` può accettare una quota che incrocia il top classificandone la coda UNKNOWN; non simula il reject maker della venue. Le condizioni devono quindi essere riportate come vincolo/limite, non come garanzia già soddisfatta.

## 7. Pair Selector, capitale globale e uscita da un mercato

Il Selector conserva l'intento di cercare mercati adatti a liquidity provision tramite eleggibilità tecnica, spread/persistenza, depth, frequenza di oscillazioni, coverage e volatilità relativa. Queste metriche hanno definizioni proprie, non sono i contatori virtuali di equity del Pine. Il filtro history prova un lower bound della storia mediante OHLCV giornaliere; non basta per un indicatore ricorsivo intraday. [Selector](../../pair_selection/selector_files/pair_selector.py), [Gate0 e budget](../../pair_selection/selector_files/market_universe_updated.py), [history](../../pair_selection/selector_files/market_history.py).

`research/discovery_manager.py` coordina cache, batch, osservazioni, esclusioni e conferme di ricerca. Non contiene la gestione dei fill/Accounting di un portafoglio attivo. La selezione di N simboli non equivale a N sessioni finanziate con lo stesso saldo USDT.

Prima di un futuro controller multi-mercato vanno fissati, in **integration** e usando gli owner attuali:

- Allocazioni disgiunte di USDT per simbolo e riserve globali coerenti. La somma dei budget, fee cushion e riserve non deve superare il wallet reale; non duplicare la stessa USDT in più AccountingState indipendenti. Il bridge attuale per simbolo non fornisce questa garanzia.
- Stato di ammissione osservabile e datato: quando smettere di aprire nuovi BUY, quando mantenere/riprezzare ASK, quando cancellare tutto per health/safety. Il semplice veto nuovi PLACE può lasciare ordini KEEP; non equivale a ritirare esposizione già aperta.
- Ritiro ordinato: stop ingressi → cancellazione dei BUY residui → applicazione di fill/cancel in flight → riconciliazione → gestione della base residua. Drain zero ordini significa soltanto zero ordini, non zero inventario.
- Vendita passiva mantenendo le condizioni di safety, eventuale permanenza di stock/dust, e liquidazione urgente soltanto sotto una regola economica/autorizzazione specifica. Non trasformare il delisting o l'inammissibilità in vendita immediata assicurata.
- Il provento venduto può essere riallocato; la crypto invenduta non può diventare il budget USDT di un altro simbolo. Vietata una conversione contabile che nasconda esposizione o perdita.

I limiti Risk v1 su active order count e active side notional osservano lo **stato attivo**, mentre il limite per ordine osserva il massimo proposed order notional. Non sono un controllo preventivo completo dell'intero batch futuro: una ladder di nuovi PLACE può portare count/notional oltre una soglia che sarà osservata al prossimo ciclo. Il budget Decimal impedisce overspend nel proprio simbolo ma non sostituisce questi limiti. Serve una verifica del piano complessivo se i limiti devono valere prima di ogni invio; non ridefinire i Reading frozen come quantità proiettate. [Order inputs](../../integration/integration_files/risk_order_inputs.py), [regole](../../risk/risk_files/risk_rules.py).

Queste mancanze riguardano l'orchestrazione del processo completo, non la giustificazione per cambiare il riferimento delle quote. Non proporre un nuovo portfolio engine finché non si sia qualificata la sequenza minima mono-simbolo e chiarita la condivisione del conto.

## 8. Recovery: riuso e cosa non promette

Il journal registra prepared commands prima del route, execution responses prima dell'applicazione e checkpoint coerenti dei logical owner. Dedup, Accounting, ordini, audit, Risk latch e ID/time sono ricostruibili secondo il contratto. Il restore rifiuta tail incompleti e schemi sconosciuti; l'owner seriale e la quarantena preservano effetti parziali.

Non viene ripristinato PaperExchange né la FIFO simulata/venue. Il codice di restore non è un'autorizzazione a resume di una sessione attiva. La ripartenza corrente usa il suo protocollo fresh/reconciliation. KAMA state, warmup o un ipotetico mapping BUY/SELL per banda non sono campi dello stato owner frozen: non inserirli ad hoc nei payload o nei fingerprint esistenti. Per il riciclo pooled attuale questi campi non servono.

Un controller futuro deve preservare il carry di Accounting e dei fill IDs anche in caso di stop; non inizializzare un nuovo mercato con capitali che appartengono ancora a ordini/stock del vecchio. Eventuali nuovi owner o nuovi schema richiedono una revisione e un versionamento espliciti; non aggiornare retroattivamente i manifest storici. [State bridge](../../recovery/recovery_files/state_bridge.py), [fresh session](../../recovery/recovery_files/fresh_session.py), [trial contract ETH](../../recovery/recovery_files/trial_contract.py).

## 9. Limiti Paper e inferenza economica

1. Ahead da L2 è stimata, non FIFO L3; cancellazioni davanti/dietro, hidden liquidity, replenishment e impatto del proprio ordine sono incompleti o non osservati.
2. Per trade-through il modello svuota ahead ed esegue al prezzo dell'ordine anche con coda precedente ignota. Volume condiviso e price/time priority del simulatore non provano quella esecuzione sulla venue.
3. Timestamp al millisecondo e priorità native trade→book→place/cancel sono convenzioni. ER03-INJ mostra sensibilità a UNKNOWN/inizializzazione ed eventi dedup con più cause. Nessuna prudenza è un bound rigoroso della realtà.
4. TTL, continuità, perdita di copertura e adapter di eventi influenzano conoscenza/fill. Il semplice snapshot-diff legacy aveva gap di seed e snapshot invariata; l'adapter research Audit04 è qualificato nel suo perimetro, non un nuovo contratto produttivo.
5. Rifiuto post-only, regole venue complete, fee effettive in asset diversi, disponibilità di private execution evidence e concorrenza di altri utenti non sono rappresentati dal solo PaperExchange. Accounting attuale applica maker fee in quote e non certifica uno schema commissionale reale in base asset.
6. Il motore deve essere unico per il mercato e la ladder simultanea: non sommare i fill di simulazioni indipendenti per banda/ciclo come se condividessero capitale e print. Il controfattuale ER03 a 200 ms non è quel programma operativo.
7. Markout non è P&L netto. Non aggiungere spread già incluso nel prezzo fill, non sottrarre fee già applicate, non omettere inventory/dust finale, capitali impegnati, liquidazione e finestre senza fill.

ER03/Audit04 testavano policy A al touch con decisioni controfattuali e parametri congelati; non hanno validato automaticamente la ladder mid/spread v1 con riciclo di capitale. Un eventuale confronto successivo deve conservare quei report come riferimenti e dichiarare il proprio protocollo, senza cambiarne i numeri o riutilizzare i medesimi outcome per tuning.

## 10. Invarianti da preservare

| Invariante | Owner e criterio verificabile |
|---|---|
| Fonte unica del capitale | Solo Accounting cambia base/quote/costo/P&L da fill nuovi; annotazioni strategiche non cambiano saldi |
| Coerenza del ciclo | Stesso simbolo e snapshot coerente per quote, riserve, Risk e OMS; local monotonic distinto da exchange time |
| Tre viste del capitale | Totale per ratio/skew; executable per desired targets; disponibile solo per nuovi PLACE |
| Funding e fee | Nuove riserve quote+fee entro il budget disponibile; riserve totali entro i saldi totali quote/base; cancel-pending riserva fino a terminale |
| Idempotenza | Fill duplicato non riaccredita né stock né cash; ack tardiva non raddoppia ordine |
| Geometria | Prezzi positivi/finite, lato ordinato, quote non locked/crossed; tick e griglia quantità coerenti |
| Quantità | Fill cumulativo ≤ original; residui/dust espliciti; minimum actual notional dopo floor; nessun arrotondamento crea capacità |
| Lifecycle | PENDING_NEW/partial/cancel pending non sono terminali; replace non libera fondi anticipatamente |
| Priorità | KEEP su termini coperti conserva ordine; un replace nuovo non eredita la queue position del vecchio |
| Safety | Risk una valutazione/ciclo, veto/pull/hard-stop/latch prevalgono su desideri/isteresi; errori dopo mutazioni sono fail-stop |
| Mercato sospeso | Ordini chiusi e inventario venduto sono due condizioni differenti; nessuna riallocazione di crypto come USDT |
| Freeze | Nessun cambio a API/reason/default/strategie o source pin storici in questa fase; nuovi contratti solo con revisione/versione |

## 11. Gap prioritari e decisioni economiche

| Priorità | Elemento | Classe | Azione minima |
|---|---|---|---|
| P0 | Carry Accounting/fill IDs e riciclo multi-livello effettivo | Già disponibile, da qualificare nello scenario target | Test end-to-end del ciclo esistente senza nuova policy |
| P0 | Distinzione inventory pooled vs cicli speculari | DA DEFINIRE; pooled non è un gap | Esplicitare l'intento. Proposta minima: mantenere pooled, senza nuovo mapping |
| P0 | Maker all'arrivo e coesistenza ordini durante replace | PARZIALE, limite tecnico/economico | Falsificatori di race; classificare run incompatibili col mandato maker, senza cambiare matcher |
| P0 per multi-market | Wallet/budget globale e inventario su mercati ritirati | GAP REALE di composizione | Spec per conto comune, stop ingressi e gestione residui prima di generalizzare |
| P1 | Limiti proiettati dell'intero batch | PARZIALE | Dimostrare o specificare preflight prima dei PLACE; non cambiare Risk v1 |
| P1 | Churn per mid/spread e quantity updates | Comportamento reale del diff, impatto da misurare | Contare cancel/replace/KEEP in scenari; isteresi solo se motivata e approvata |
| P1 | Venue constraints su simboli Selector | PARZIALE: normali DTO + guard ETH | Definire copertura dei metadati per simbolo; nessuna generalizzazione silenziosa |
| P2 opzionale | OHLCV/KAMA/ATR come confronto storico | Non richiesti dalla policy v1 | Conservare la specifica in HISTORICAL_KAMA_BENCHMARK.md; non avviarne integrazione |

Decisioni da chiudere nella review: obiettivo di stock target o vendita completa dopo ogni BUY; target per lato/decay e quota cash non impiegata; riuso dei proventi entro budget fisso oppure budget basato su equity; initial inventory/costo medio; comportamento sotto min_base_ratio; exit passiva versus stop completo versus liquidazione urgente; tolleranza del repricing; modalità di allocazione tra simboli. Il codice consente scelte diverse; non scegliere numeric threshold tramite P&L né assumere i default del Pine come regole operative.

## 12. Piano incrementale minimo, dopo approvazione

| Fase futura | Contenuto | Gate per proseguire |
|---|---|---|
| ER05-B1: contratto economico | Un simbolo, policy mid/spread invariata, stock pooled, budget e fee/constraints espliciti; fissare comportamento di exit/residui | Specifica approvata; niente KAMA, nuove feature o tuning |
| ER05-B2: qualificazione deterministica | Usare `run_paper_closed_loop_step` e gli owner attuali su fixture avversariali; verificare buy→stock→sell→cash→buy, partial e cancel | Invarianti contabili e lifecycle esatti; test del piano TEST_PLAN.md |
| ER05-B3: replay mono-mercato | Solo se autorizzato separatamente, replay causale con ladder simultanea, stato carried e volume condiviso; quote/cancel/fill trace completa | Fonte dati/coverage/timing qualificati; confronto con reference deterministica; nessun nuovo fit |
| ER05-C eventuale: composizione dei gap | Solo i gap confermati: market admission/exit, budget conto comune, stabilizzazione necessaria o guard venue; nelle responsabilità esistenti | Nuova revisione/attestazione distinta, vecchi contratti/report preservati; test/recovery progettati |
| Valutazione economica separata | Protocollo e dati temporalmente non usati per tuning, fee/inventory/residui/P&L net espliciti | Non confondere correttezza con edge o live readiness |

Non serve un nuovo modulo di strategia KAMA, un ledger contabile per banda, un secondo OMS, un altro reducer L2 o un framework generico di policy. Le prime fasi possono qualificare funzioni pubbliche già esistenti in un harness isolato. Se un gap futuro richiede modifiche produttive, l'approvazione del report non le esegue automaticamente: occorrono scope preciso e autorizzazione alla fase corrispondente.

## 13. Verifica di ER05-A e decisione finale

Questa consegna è analisi statica e documentale. Sono stati controllati sorgenti/AST, riferimenti, geometrie algebriche, limiti dichiarati e preservazione dei file; non è stata eseguita una nuova simulazione economica, non sono stati scritti test di strategia e non è stata rieseguita la suite completa solo per pubblicare documenti. L'ultima suite archiviata ER04 riportava 3437 test, 2 FAIL e 6 ERROR storici, 0 skip: è una baseline documentata, non un nuovo pass ER05-A.

**Risposta:** multibanda, budget e riciclo di inventario sono preservati nello stack mono-simbolo, con differenze intenzionali di riferimento, adattamento e gestione dello stock. L'identità per banda non è preservata, ma non è necessaria al riciclo pooled; va discussa come eventuale requisito, non introdotta di default. Selector e Recovery hanno responsabilità reali già implementate, mentre il collegamento con portfolio/ritiro mercati e la garanzia maker reale restano incompleti.

**Raccomandazione: `QUALIFY_EXISTING_POLICY_MECHANISMS_OFFLINE`.** Mantenere Quote Engine v1 e Pair Selector, fissare le regole economiche aperte e verificare il closed loop prima di costruire nuovi comportamenti. **KAMA resta benchmark storico; nessuna reintegrazione proposta o avviata.**
