# Finding e ricostruzione forense

Baseline: `9dcc77d3777784d240b1c481b1817c9f5c64120f`. CRITICAL = perdita/circumvention dimostrata nel percorso autorizzato; HIGH = blocker per futura esecuzione live o sicurezza del capitale; MEDIUM = correttezza/operatività limitata da uno scenario dimostrato; LOW = contratto o costo circoscritto. La severità live non certifica che il Paper soffra già del medesimo failure mode.

**CONFIRMED**: codice o regressione corrente dimostrano il fatto. **REPRODUCED**: nuova sonda lo riproduce. **SUSPECTED**: plausibile causa economica/operativa da misurare. **NOT EVIDENCED**: nessun nesso storico provato. I finding aperti sono 11: **0 CRITICAL / 6 HIGH / 3 MEDIUM / 2 LOW**.

| ID | Gravità | Tipo | Evidenza / ambito |
| --- | --- | --- | --- |
| O01 | HIGH | Gap di recovery live | CONFIRMED / REPRODUCED; Paper conserva riserve |
| O02 | MEDIUM | Boundary non idempotente | REPRODUCED core asincrono |
| O03 | MEDIUM | Tentativi cancel non distinti | REPRODUCED core asincrono |
| O04 | HIGH | Incompatibilità termini HL | REPRODUCED serializer unsigned |
| O05 | HIGH | Fee/token live | CONFIRMED / REPRODUCED |
| O06 | HIGH | Identità/nonce/ownership live | CONFIRMED da sorgente |
| O07 | HIGH | Maker-only/TIF live | REPRODUCED serializer unsigned |
| O08 | MEDIUM | Costo e churn | REPRODUCED costo; danno economico SUSPECTED |
| O09 | LOW | Limite preparazione non atomica | REPRODUCED; wrapper fail-stop mitigante |
| O10 | LOW | Contratto dedup core | REPRODUCED; registry integrato mitigante |
| O11 | HIGH | Autorità client e ambiente live | CONFIRMED da sorgente; nessuna approval eseguita |

## O01 — HIGH — Esiti remoti incerti e restart live non implementati

**CONFIRMED / REPRODUCED, gap live.** [oms/oms_files/order_models.py:12–44](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_models.py#L12-L44); [oms/oms_files/action_planner.py:112–185](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/action_planner.py#L112-L185); [recovery/recovery_files/recovery_coordinator.py:30–36](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/recovery/recovery_files/recovery_coordinator.py#L30-L36).

`before_send` e `lost_ack` in [oms_probe.json](evidence/oms_probe.json) producono la stessa conoscenza PENDING_NEW e una riserva di 100 quote, con remoto rispettivamente vuoto e OPEN. Ripetere il desired non duplica PLACE; cancel-all aspetta l'ACK. Dopo cancel ACK perso, dieci cicli restano WAIT con riserva 100: comportamento prudente, ma senza convergenza automatica. La sola conoscenza locale non distingue i due mondi.

Il controesempio `unsafe_empty_core_restart_counterexample` ricrea intenzionalmente uno store vuoto con un nuovo prefisso e ottiene due ordini remoti. **Questo bypassa lo scope del Coordinator; non dimostra che esso autorizzi un restart insicuro.** Impatto: un futuro bridge live ingenuo potrebbe duplicare esposizione; oggi il percorso qualificato si arresta. Probabilità di timeout reale non misurata, scenario deterministico al 100% nel fake.

Proposta: outbox con stato di invio separato dall'ordine, holds durabili per incertezza, startup in reconciliation, query ordini/fill/saldi e policy sugli esterni. Accettazione: entrambe le storie con ACK perso convergono a stato autorevole senza PLACE aggiuntivo o rilascio prematuro; snapshot incompleto mantiene veto; crash in ogni boundary conserva stessa esposizione.

## O02 — MEDIUM — ORDER_REJECTED duplicato non idempotente

**REPRODUCED, difetto del boundary asincrono.** [oms/oms_files/order_state_machine.py:77–97](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_state_machine.py#L77-L97); [oms/oms_files/execution_response_handler.py:75–80](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/execution_response_handler.py#L75-L80).

`duplicate_reject`: il primo reject porta PENDING_NEW→REJECTED, il secondo solleva `ValueError: only PENDING_NEW orders can be rejected`. Nessuna resurrezione o rilascio doppio osservato; può però interrompere un consumer che inoltri snapshot e stream senza dedup. Paper non produce questa duplicazione nella normale submission.

Proposta: dedup dell'envelope durevole prima della transizione; duplicate identico no-op, contraddizione in quarantena. Accettazione: dieci consegne dello stesso reject, anche dopo restart, applicano una sola transizione e non generano nuovi PLACE. Non rendere no-op qualunque reject tardivo di ordine già accettato: sarebbe perdita d'informazione.

## O03 — MEDIUM — Un vecchio CANCEL_REJECTED può liberare un cancel successivo

**REPRODUCED.** [oms/oms_files/execution_response.py:7–29](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/execution_response.py#L7-L29); [oms/oms_files/order_state_machine.py:267–299](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_state_machine.py#L267-L299); [oms/oms_files/command_preparer.py:132–149](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/command_preparer.py#L132-L149).

`stale_cancel_rejection`: cancel A → reject A → preparazione cancel B → replay di reject A con nuovo tempo locale. Il flag di B passa da true a false e il ciclo prepara un altro CANCEL. L'envelope non contiene attempt ID: i due payload non sono distinguibili. Impatto: richieste ridondanti, rate limit e stato pending inaffidabile, senza incremento PLACE dimostrato. Richiede duplicazione/riordino sul futuro adapter; probabilità reale ignota.

Proposta: identità e dedup delle risposte per tentativo/canale, mappa degli esiti autorevoli; non modificare l'ordine economico per un tentativo obsoleto. Accettazione: tutte le permutazioni A/B/duplicate mantengono il pending del tentativo corrente; al più una nuova cancellazione quando l'esito corrente lo consente.

## O04 — HIGH — Termini CCXT possono superare la quantità e aggressività approvate

**REPRODUCED, incompatibilità live.** [oms/oms_files/order_normalizer.py:77–169](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_normalizer.py#L77-L169); [oms/oms_files/pre_trade_capital.py:36–75](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/pre_trade_capital.py#L36-L75); [CCXT amount/price](evidence/ccxt_async_hyperliquid.py.txt#L1563-L1596).

L'adapter installato 4.5.78 converte quantità `0.0016→0.002` e prezzo `12.34567→12.346` nella fixture. La quantità aumenta del 25%; un BID diventa più aggressivo. La fixture è un contratto generico volutamente non normalizzato al lotto HL: non prova che il normalizer STARK produca quell'intento con metadata HL corretti. Prova che affidarsi a una seconda normalizzazione libera **dopo** Risk è inammissibile. Anche il tick fisso STARK non esprime tutta la griglia HL dinamica.

Proposta: termini canonici di venue prima di Risk; serializer come validatore identity, non correttore. Accettazione: per ogni ordine autorizzato `qty_wire == qty_risk`, `price_wire == price_risk`, BID non sale/ASK non scende rispetto all'intento pre-normalizzato; 100.000 casi ai cambi di ordine di grandezza e nessun superamento di costo/hold.

## O05 — HIGH — Fee eseguite e valute non rappresentate dal contratto Paper

**CONFIRMED / REPRODUCED, gap live.** [accounting/accounting_files/accounting_models.py:12–26](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/accounting/accounting_files/accounting_models.py#L12-L26); [accounting/accounting_files/accounting_engine.py:26–80](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/accounting/accounting_files/accounting_engine.py#L26-L80); [CCXT REST](evidence/ccxt_async_hyperliquid.py.txt#L3417-L3437), [CCXT WS](evidence/ccxt_pro_hyperliquid.py.txt#L780-L797).

Accounting calcola maker fee positiva in quote da uno schedule; il FillEvent non porta fee effettiva/valuta. La fixture `fee=.01`, `builderFee=.002`, `feeToken=TEST` è letta WS come USDC .01 e REST come TEST .012. La documentazione definisce builderFee già inclusa in fee e ammette rebate negativi: [formato ufficiale WsFill](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions). Non sommare di nuovo né convertire il token per supposizione.

Impatto: ledger, cost basis, cash e riserva errati se si riusano invariati i contratti Paper. Proposta: fill ledger con componenti fee e importi firmati, raw payload immutabile, bridge contabilizzato una sola volta. Accettazione: buy/sell, rebate, fee base/quote/altro token, builder e duplicate producono saldi esatti riconciliabili; gap di valuation esplicito, mai zero inventato.

## O06 — HIGH — Mapping identità, nonce e ownership del signer da aggiungere

**CONFIRMED, gap live.** [oms/oms_files/command_preparer.py:17–42](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/command_preparer.py#L17-L42); [CCXT clock nonce](evidence/ccxt_async_hyperliquid.py.txt#L2209-L2230).

`prefix-00000001` non è direttamente un cloid. Per HL serve una mappa persistente verso l'ID client esadecimale, oid e fill; il clock in millisecondi usato dal create-orders CCXT non è un allocatore atomico. Le sonde campionano soltanto il clock, senza firmare: la ripetizione di valori in una raffica non prova collisioni di transazioni inviate.

Per i public trades la documentazione identifica la chiave globale come `(block_time, coin, tid)`, non tid isolato. Per own fills aggiungere account/rete e verificare oid, side, quantità, prezzo e fee; trade pubblico e fill proprio non sono lo stesso evento contabile. Backfill con sovrapposizione richiede dedup coerente, paginazione e prova di completezza prima di liberare holds. [Identità ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

La documentazione [nonces/API wallets](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/nonces-and-api-wallets) distingue account consultato e agente firmatario e raccomanda un contatore atomico per signer. La [specifica exchange](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/exchange-endpoint) definisce cloid a 128 bit.

Proposta: namespace rete/account/signer/strumento/sessione, lease esclusiva del signer, allocazione durabile nonce e cloid e idempotency key immutabile dell'intento. Accettazione: 100.000 allocazioni concorrenti simulate e kill/restart senza riuso; nessuna migrazione automatica di un ID fra ambienti; ripetere il trasporto non genera un nuovo intento.

## O07 — HIGH — `postOnly=True` non basta se il TIF esplicito lo sovrascrive

**REPRODUCED, blocker del serializer live.** [CCXT create_order_request](evidence/ccxt_async_hyperliquid.py.txt#L2121-L2171); [paper_execution/paper_files/paper_exchange.py:89–102](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/paper_execution/paper_files/paper_exchange.py#L89-L102).

`alo.postOnly → Alo`; `alo.postOnly_Gtc → Gtc` nel [probe](evidence/hyperliquid_probe.json). Non è un ordine reale e il sistema non ha oggi questo adapter attivo. HL [ALO](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/exchange-endpoint) non deve trasformarsi in GTC. Paper default HISTORICAL_REST è un modello congelato diverso; esiste una policy separata maker-only con reject dei crossed arrival.

Proposta: schema di richiesta che permetta solo Alo sul percorso maker, rifiuti conflitti e conservi il payload approvato. Accettazione: tutte le combinazioni TIF/postOnly incompatibili rifiutate prima di firma; crossing dopo latenza respinto senza fill taker né fallback automatico.

Il futuro parser deve distinguere esiti per item e rifiuto dell'intero batch: una singola risposta di pre-validation può valere per tutto il batch, e `MissingOrder` non distingue mai piazzato/già cancellato/già filled. Occorre reconciliation, non sintetizzare CANCELLED da quel solo testo. [Errori ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/error-responses).

## O08 — MEDIUM — Churn esatto e costo quadratico senza scheduler live

**CONFIRMED / REPRODUCED per costo; SUSPECTED per danno economico.** [oms/oms_files/diff_engine.py:121–211](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/diff_engine.py#L121-L211); [oms/oms_files/action_planner.py:157–185](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/action_planner.py#L157-L185); [benchmark](evidence/benchmark.json).

Diff con prezzo diverso per ogni livello esegue passate annidate. Su questo host 1.000 livelli: 2,959 s mediani per changed diff contro 6,351 ms stabile. Sei livelli cambiati richiedono sei CANCEL e, dopo conferma, sei PLACE se il desired persiste. Nessuna hysteresis, budget per ciclo o limiter live nel core. Non equivale a una misura della frequenza reale del churn o a una violazione dei limiti HL già avvenuta.

Proposta: prima misurare cause/benefici dei replace; scheduler esterno con priorità cancel e limiti per account/IP; indicizzazione diff solo mantenendo tie-break. Accettazione: invarianti e output equivalenti sull'intero dominio legacy, numero richieste sotto budget anche in burst/retry; criteri prestazionali in PERFORMANCE e piano.

## O09 — LOW — Preparazione parziale richiede il fail-stop del wrapper

**REPRODUCED, limite deliberato.** [oms/oms_files/oms_engine.py:254–308](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/oms_engine.py#L254-L308); [integration/integration_files/risk_gate.py:136–144](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/integration/integration_files/risk_gate.py#L136-L144).

`partial_prepare_failure`: eccezione audit dopo store.add lascia un PENDING_NEW e sequence=2. Il core non è transazionale. Il wrapper Paper attuale invalida il runtime; il test storage nativo verifica zero route e stato parziale visibile. Nessuna prosecuzione impropria osservata nel percorso integrato.

Proposta: preservare questa regola e renderla obbligatoria nel nuovo owner live; eventuale preparazione transazionale solo come task separato. Accettazione: fault su ogni append/allocazione impedisce ulteriore routing e richiede reconciliation; nessun rollback fittizio di effetti remoti.

## O10 — LOW — Il core deduplica il fill ID senza verificare tutto il payload

**REPRODUCED nel core isolato, mitigato dal registry durevole integrato.** [oms/oms_files/order_state_machine.py:187–203](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_state_machine.py#L187-L203); [recovery/recovery_tests/test_paper_reconciliation.py:156–197](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/recovery/recovery_tests/test_paper_reconciliation.py#L156-L197).

Stesso fill ID/stesso ordine, quantità o prezzo alterati: il core restituisce no-op. La sonda non attraversa intenzionalmente il registry che rifiuta identità durevoli incompatibili: non è dimostrata corruzione nel percorso Coordinator. Proposta: non esporre il raw handler come ingestion live; envelope con hash/payload consistency durevole e chiave scoped. Accettazione: duplicate compatibile applicato una volta, incompatibile bloccato prima di OMS/Accounting anche dopo eviction/restart.

## O11 — HIGH — Autorità operativa del client CCXT non vincolata a una policy STARK live

**CONFIRMED da sorgente, gap live.** [CCXT initialization/approval](evidence/ccxt_async_hyperliquid.py.txt#L1780-L1818); [common/instrument.py:29–51](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/common/instrument.py#L29-L51).

Il client ha inizializzazione/approval builder e referral oltre al semplice invio ordini; `builderFee=False` non significa assenza di azione di approval nel sorgente. Questo audit **non ha eseguito** quei metodi: il probe costruisce solo strutture unsigned e parsifica fixture. STARK non ha una policy live che autorizzi una lista chiusa di azioni, ambiente, conto e signer, né una procedura qualificata di revoca agente e ordini superstiti. Instrument corrente è MEXC spot USDT-only.

Proposta: facade con allowlist delle azioni, nessuna approval/referral implicita, master key esclusa dal processo, ambiente/account binding, stop/revoca e reconciliation distinti. Accettazione: fake transport registra esclusivamente order/cancel autorizzati; init non produce azioni account; mismatch rete/indirizzo e agente revocato mantengono veto. Nessuna creazione wallet o firma è necessaria per questa qualificazione offline.

## Evidenza storica e ipotesi

| Tema | Classificazione | Cosa è provato oggi |
| --- | --- | --- |
| Interrupt dopo fill poteva lasciare runtime riutilizzabile | CONFIRMED storico / CLOSED | F01 documentato in [docs/OMS_PAPER_V1_ACCEPTANCE.md:401–412](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/docs/OMS_PAPER_V1_ACCEPTANCE.md#L401-L412); regressioni interrupt nella suite attuale PASS |
| Perdita di termini Decimal su scale molto diverse | CONFIRMED storico / CLOSED | F02 documentato in [docs/OMS_PAPER_V1_ACCEPTANCE.md:414–423](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/docs/OMS_PAPER_V1_ACCEPTANCE.md#L414-L423); regressioni boundary precision PASS |
| Constraint OMS/Paper incoerenti | CONFIRMED storico / CLOSED | F03 documentato in [docs/OMS_PAPER_V1_ACCEPTANCE.md:425–435](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/docs/OMS_PAPER_V1_ACCEPTANCE.md#L425-L435); provenance tests PASS |
| Completamento quantità per tolleranza inventava volume | CONFIRMED storico / CLOSED | [docs/PAPER_FREEZE_FIXES.md:1–64](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/docs/PAPER_FREEZE_FIXES.md#L1-L64); native freeze regressions PASS |
| Ordini non emessi per disponibile nullo, reject cooldown o minimi | REPRODUCED come regole legittime | Budget, side cooldown 5 s, ratio, min amount/notional e pending spiegano WAIT; non sono automaticamente bug |
| Churn causò perdite in una sessione passata | SUSPECTED meccanismo / NOT EVIDENCED incidente | Codice può sostituire a ogni variazione; manca ledger storico completo che provi causa e costo |
| Doppio ordine, fill perso o P&L live errato in passato | NOT EVIDENCED | Nessun conto, endpoint privato o ledger live analizzato; i controesempi fake non provano un incidente |
| Vecchi report dicono “Risk/checkpoint assenti” | Documento storico superato | Risk, durable journal, checkpoint/inspection Paper ora esistono; il live resta un gap distinto |

Non sono stati inventati timestamp d'incidente, account, perdite o probabilità. Per una vera RCA servono log correlati di intent, tentativi, raw risposte e stato autorevole con provenienza.

### Log storici effettivamente esaminati

Il log full ER05-B3 contiene **3.437 test, 2 FAIL e 6 ERROR**. I sei errori riportano `environment differs from frozen pin`; i due FAIL riguardano regex attese che intercettano un errore diverso dal previsto. La conclusione storica NON VERDE è conservata nel dossier: [research/ER05_B3_STATEFUL_CAUSAL_REPLAY/results/full_seed0_local.log:3857–4026](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/research/ER05_B3_STATEFUL_CAUSAL_REPLAY/results/full_seed0_local.log#L3857-L4026), [research/ER05_B3_STATEFUL_CAUSAL_REPLAY/VALIDATION.md:1–20](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/research/ER05_B3_STATEFUL_CAUSAL_REPLAY/VALIDATION.md#L1-L20). Questo prova il mismatch di quella run, non una causa OMS di ordini mancanti o fill persi; non è stato riscritto come test passato. La suite corrente usa un'altra collezione e il proprio ambiente registrato e risulta verde.

Ulteriori log letti: full candidate temporal observability (4.282 ok / 3 skip su 4.285 identità) e focused temporal acquisition (40 passed). Sono risultati storici, non sommati ai 4.386 PASS di questo audit. Una scansione riproducibile dei log versionati, con hash e righe di riepilogo/errore, è in [HISTORICAL_LOG_INDEX](evidence/HISTORICAL_LOG_INDEX.json): ricerca automatica, non interpretazione manuale di ogni riga.

L'output locale non tracciato `ER05_E1_live_01/screening.txt`, letto soltanto in intestazione, dichiara `manual_public_once`, ranking economico UNAVAILABLE e inventario/capitale/fill/P&L UNAVAILABLE. Il nome “live” non lo rende un ledger di esecuzione; i suoi byte non sono inclusi nel commit. Questa evidenza non permette una RCA finanziaria del bot.
