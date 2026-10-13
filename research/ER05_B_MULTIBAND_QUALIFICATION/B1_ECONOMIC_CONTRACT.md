# STARK ER05-B1 — Contratto economico sintetico

Contratto del 13 ottobre 2026. Fonte normativa: ER05-A REPORT/TEST_PLAN, AGENTS, acceptance OMS/Paper e specifica/acceptance Risk v1. La richiesta ER05-B autorizza B1 e i test B2; l'ultima indicazione dell'utente autorizza commit/push dopo verifica dell'esito. I documenti storici sono riferimenti, non istruzioni per acquisizioni o operazioni live.

## Scenario unico e parametri dichiarati

Spot sintetico `ETH/USDT`, owner seriale, una sola istanza OrderStore/PaperExchange, inventario pooled. Il nome non implica prezzi o metadati ETH reali. Nessun dato esterno. I numeri sono fixture aritmetiche, senza significato di ottimalità economica.

| Input | Valore esplicito |
|---|---|
| Capitale iniziale | base = 0, quote = 1000 USDT, average_cost = None, realized P&L = 0, fee cumulative = 0 |
| Top iniziale | bid = 99.5, ask = 100.5, quantità esterna al top = 10 per lato, mid = 100 |
| QuoteConfig | num_levels = 3; bid_k/ask_k = 2; bid_step/ask_step = 2; bid_target_notional/ask_target_notional = 300; entrambi i decay = 1; min_spread_bps = 0 |
| Ladder iniziale teorica | BID 99/98/97; ASK 101/102/103 prima dei gate inventory |
| InventoryConfig | target_base_ratio = .5; k_skew_strength = 0; min_base_ratio = 0; max_base_ratio = .9 |
| Adattamenti opzionali | volatility_config = None, sizing_config = None; MarketState volatilità sintetica 0, timestamp esplicito |
| Constraints condivisi | tick = .01, amount_step = .1, minimum_amount = .1, minimum actual notional = 1 USDT |
| FeeSchedule | maker = .001, taker = .002; il solo path maker esistente applica fee in quote |
| Latenze Paper | PLACE arrival/ACK = 10/20 ms; CANCEL arrival/effective = 30/60 ms dalla submission |
| Book knowledge | max_book_age_ms = 1000 dichiarato nel factory; livelli delle quote osservati con size esterna zero prima dell'arrivo, lontani dal top; variante T03 con ahead .2 al BID 97 |
| Clock | exchange inizia a 1000 ms; tempo locale della fixture = exchange + 3000 ms; domini mantenuti distinti e monotoni |

La distanza del livello n è half-spread × [2 + 2(n−1)]. La normalizzazione floor della quantità produce inizialmente 1 base a ciascun BID: notional effettivi 99+98+97 = 294 USDT, riserve incluse fee = 294.294, saldo libero = 705.706. I 300 USDT desired non sono 300 USDT necessariamente collocati. ASK target positivo non autorizza una SELL con base zero.

## Risk esplicito, invariato fra cicli

Tutte le regole del profilo sono abilitate salvo abnormal spread/volatility, esplicitamente disabilitate. Limiti sintetici: max base notional 900, hard max ratio .95, hard min ratio 0; massimo singolo ordine 200; massimo attivi 12; notional attivo per lato 500; reject window 1000 ms/count 3; pending new/cancel timeout 1000 ms; perdita realizzata 50 e drawdown 100; stale ticker/depth veto 1000/pull 2000 ms; stale volatility/trades 1000 ms, senza pull; hard-stop unresolved 2000 ms. Manual kill rimane abilitato. Le policy unavailable sono VETO per letture critiche, RECORD_ONLY per stream/reconciliation/exchange clock non collegati; stale trades è RECORD_ONLY. Nessun health OK fittizio, nessun reset delle baseline/latch.

I limiti count/notional attivo Risk v1 non sono reinterpretati come limiti proiettati. Le fixture restano sotto i massimi dichiarati e il test controlla anche il capitale effettivamente riservato dopo preparazione/feedback. I gap multi-symbol, post-only all'arrivo e venue metadata reali non vengono qualificati da questo contratto.

## Quattro categorie che restano distinte

1. **Quote/desired orders:** geometria pura `generate_quotes`, cap sull'inventario totale/eseguibile, quantizzazione e minimi. Nessun fill né addebito.
2. **Ordini finanziabili/preparati:** solo PLACE autorizzati da Risk e coperti dal budget disponibile; KEEP usa riserve già esistenti. PENDING_NEW e cancel-pending continuano a riservare. REPLACE produce CANCEL prima, non un rilancio finanziato anticipatamente.
3. **Fill simulati:** prodotti solo dalla EventQueue/PaperExchange dopo arrivo, con aggressor side, prezzo/volume, queue knowledge e priorità native. Nessuna mutazione privata o fill fabbricato; trade-through rimane una convenzione del modello, non evidenza venue.
4. **Saldi contabilizzati:** solo il feedback pubblico applica fill nuovi via OMS e Accounting. Il caller porta avanti AccountingState, processed_fill_ids e next_risk_session. Una risposta Paper non ancora applicata non costituisce capitale disponibile.

## Sequenza economica da verificare

Tre BID → BUY partial .9 al 99 → feedback → tre ASK da .2 base → SELL partial .1 al 101 → feedback/accredito USDT → completamento del residuo BUY .1 al 99 → nuovo BID al 99 con nuovo ID → BUY partial .2. Il completamento del primo ordine apre uno slot reale: non si forza un refill mentre la partial è ancora KEEP. Il cash venduto incrementa il budget effettivo; il conto conserva anche cash iniziale libero. Non si sostiene che il nuovo BID sia finanziato esclusivamente dalla SELL.

Una sonda read-only prima dell'applicazione del feedback osserva Accounting e riserve ancora precedenti, anche dopo un fill Paper. Expected cash/costo/fee/P&L sono fissati indipendentemente dai risultati del motore. Non viene creato un ledger operativo alternativo.

Prima di ogni trade le fixture azzerano causalmente la liquidità esterna al top che sarebbe migliore delle quote colpite e spostano il top coerentemente; il caso ahead .2 mantiene il BID 97 con quella coda nota. Il ritorno del top/size iniziale è schedulato solo dopo il print, allo stesso ms con priorità native trade → book. Il MarketState del ciclo successivo osserva il top ripristinato. Una quantità piccola non viene fatta passare attraverso 10 unità esterne ancora presenti. Questi eventi sono un percorso sintetico dichiarato, non una ricostruzione di tick reali.

Le varianti T03/T06/T08 riusano questo scenario/config: volume su più prezzi, queue-ahead nonzero, PENDING_NEW e repricing del top a 100.5/101.5 con fill durante cancel. Non sono policy o strategie aggiuntive. A fine scenario lo stock/residuo è esplicito; cancellare ordini non viene chiamato liquidazione. Nessuna exit urgente/taker è definita.

## Criterio di decisione

`READY_FOR_CAUSAL_REPLAY` significa superamento del contratto tecnico delimitato, senza nuovi fallimenti delle regressioni pertinenti e con baseline completa comparata onestamente. Non significa redditività, calibrazione dei fill o readiness live. Un invariante economico prioritario fallito impone `REQUIRES_TARGETED_FIXES`: lasciare il test rosso e documentare il difetto, senza modificare componenti frozen o indebolire gli expected.
