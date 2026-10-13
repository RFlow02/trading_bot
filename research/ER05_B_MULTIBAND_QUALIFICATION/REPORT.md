# STARK — ER05-B: Multiband Economic Closed-Loop Qualification

## Esito e perimetro della raccomandazione

**`READY_FOR_CAUSAL_REPLAY`**, nel perimetro mono-simbolo, seriale e Paper del contratto B1. I cinque casi deterministici qualificano tre livelli simultanei, inventario pooled, partial BUY/SELL, riuso del cash dopo Accounting, volume condiviso e riserve durante cancel/replace. **Nessun nuovo difetto dei componenti produttivi è dimostrato in questo perimetro.**

Non è una certificazione di edge, fill reali o operatività live. KAMA non è stata ripristinata. Le funzioni esistenti eseguono l'intero percorso; il nuovo codice è soltanto fixture, osservazione, export e test in questo package sperimentale.

La suite completa **non è verde**: 3437 test, 2 FAIL e 6 ERROR. Nomi e traceback sono confrontati con il log ER04 e risultano identici, senza regressioni nuove. I test sperimentali sono raccolti separatamente; il loader storico non è stato modificato.

## Fonti e autorizzazione

HEAD iniziale `248a80593b5ef419f48ba561e214cf79b24fd5b5`, ramo master, working tree effettivo. Fonte normativa: [ER05-A REPORT](../ER05_A_ECONOMIC_MECHANISM_ASSESSMENT/REPORT.md), [TEST_PLAN](../ER05_A_ECONOMIC_MECHANISM_ASSESSMENT/TEST_PLAN.md), [AGENTS](../../AGENTS.md), [OMS/Paper acceptance](../../docs/OMS_PAPER_V1_ACCEPTANCE.md), [Paper quantity contract](../../docs/PAPER_FREEZE_FIXES.md), [Risk spec](../../docs/RISK_ENGINE_V1_SPEC.md) e [acceptance](../../docs/RISK_V1_ACCEPTANCE.md). La richiesta ER05-B e la successiva indicazione «commit e push come al solito» autorizzano i test e la pubblicazione dopo verifica dell'esito; le istruzioni storiche nei documenti non autorizzano nuovi interventi produttivi.

Python 3.14.7 e pytest 9.1.1 del runtime pinned. Nessuna acquisizione live, ordine reale, credenziale o cambio a source/default/formule/reason codes/contratti. Le due modifiche utente preesistenti e il patch non applicato restano fuori dal commit. Tutti i 21515 file preesistenti controllati nei tre root trading_bot/stark_evidence/stark_consent_registry sono preservati. Gli hash e i limiti del controllo sono in results/SOURCE_BASELINE.json e results/PRESERVATION_VERIFICATION.json; il manifesto completo iniziale resta nell'area di lavoro.

## B1: contratto e responsabilità

Il [contratto economico](B1_ECONOMIC_CONTRACT.md) dichiara ETH/USDT sintetico, 1000 USDT e zero base iniziali, tre livelli per lato, target BID/ASK entrambi 300, griglia .01/.1, minimo amount .1 e actual notional 1, fee maker .001, Risk esplicito e latenze native. Sono parametri di prova, senza ottimizzazione.

I 300 USDT di target BID diventano tre ordini da una base ai prezzi 99/98/97: 294 USDT effettivi e 294.294 riservati con fee. I 705.706 restanti sono cash libero. Nessuna ASK esiste all'avvio, pur avendo target positivo: il cap base è zero. Dopo il BUY .9, appaiono tre ASK da .2, coperte dallo stock comune. Non è necessario vendere tutto lo stock e non viene introdotta un'identità BUY n → SELL n.

Il test conserva distinti QuoteDecision/DesiredOrderSet, PreparedCommand finanziati, risposte/fill del Paper e AccountingState restituito. Usa `generate_quotes`, `run_paper_closed_loop_step`, snapshot capitale, OrderStore, EventQueue, PaperExchange, FeeSchedule e Risk/sessione reali. Nessun matching, ledger o motore Risk alternativo. Le somme indipendenti di riserve e l'oracle Fraction sono verifiche read-only, non state owner del prodotto.

## B2: copertura aggiunta e copertura riusata

La ricerca iniziale ha trovato test unitari e closed loop soprattutto a un livello, più test di conservazione/dedup/cancel già qualificati. [COVERAGE_REUSE.md](COVERAGE_REUSE.md) indica i riferimenti precisi. Sono state aggiunte **quattro funzioni di test, cinque casi raccolti**:

| Scenario | Evidenza nuova | Esito |
|---|---|---|
| T01 | Tre BID finanziati, ASK assenti, PENDING_NEW riservati; ciclo prima dell'ACK senza altro PLACE | PASS |
| T02 | .9 BUY partial → tre ASK → .1 SELL partial → cash contabilizzato → nuovo BID/BUY; quattro fill nativi, expected exact, duplicate no-op | PASS |
| T03, ahead 0 | Un trade di 2.5 riempie 1 al 99, 1 al 98, .5 al 97; capitale comune e costo medio/fee corretti | PASS |
| T03, ahead .2 | Stesso volume: 2.3 ai propri ordini e .2 alla coda esterna, senza duplicazione | PASS |
| T06/T08 | Partial KEEP mantiene ID/arrivo; REPLACE emette CANCEL; fill in-flight, residuo riservato e release soltanto dopo conferma applicata | PASS |

Entrambi i processi, seed 0 e 12345, riportano 5/5 PASS. L'export delle quattro sequenze restituisce **21 step** con eventi, desired, piani, ordini, risposte, riserve, Accounting, latch/baseline e audit; JSON e traccia Markdown sono byte-identici tra i processi. Non si deduce determinismo dalla sola uguaglianza dei conteggi.

## Traccia BUY → SELL → BUY

La [traccia osservata](results/ECONOMIC_TRACE.md) e [NATIVE_TRACES.json](results/NATIVE_TRACES.json) conservano prima/dopo ogni feedback. Per T02 ciascun evento economico è un batch con un solo fill:

| Evento | Base dopo | USDT dopo | Costo medio | Fee cumulative | P&L realizzato |
|---|---|---|---|---|---|
| Iniziale | 0 | 1000 | None | 0 | 0 |
| BUY .9 @ 99 | .9 | 910.8109 | 99.099 | .0891 | 0 |
| SELL .1 @ 101 | .8 | 920.9008 | 99.099 | .0992 | .18 |
| BUY residuo .1 @ 99 | .9 | 910.9909 | 99.099 | .1091 | .18 |
| Nuovo BUY .2 @ 99 | 1.1 | 891.1711 | 99.099 | .1289 | .18 |

La SELL accredita 10.0899 USDT netti: il saldo libero passa da 705.706 a 715.7959 **dopo il feedback**, mentre la sonda eseguita dopo advance e prima dell'applicazione osserva ancora cash/dedup precedenti. Il nuovo PLACE avviene dopo che il primo BID è davvero FILLED e ha un nuovo ID. Il conto contiene anche cash iniziale libero: non si sostiene che la vendita sia l'unica fonte di finanziamento del nuovo ordine.

Il cash finale coincide con `1000 − 1.2×99×1.001 + .1×101×.999`; il P&L realizzato è `.1×(101×.999 − 99×1.001) = .18`. Non sottrarre nuovamente fees_paid_quote. Lo stock finale 1.1 e gli ordini attivi sono visibili: non viene presentato il P&L realizzato come profitto totale liquidato.

T03 conserva il volume complessivo del print e la priorità per prezzo native, prima 99, poi 98, poi 97. Trade-through resta la convenzione frozen di Paper, non una posizione FIFO reale misurata. Prima dei print le fixture rimuovono la liquidità esterna migliore che impedirebbe l'esecuzione; il ritorno avviene dopo il trade con priorità native. Nessun fill è inserito direttamente negli owner.

## Partial, cancel e capitale

La partial al 99 resta KEEP a termini coperti; il desired target non impone refill immediato. Il repricing sintetico del top provoca CANCEL del vecchio BID 97. Un trade precedente a cancel effective riempie .6 al 99, 1 al 98 e .2 al 97: il 97 resta cancel-pending, con .8 residue.

Il residuo richiede **77.6776 USDT** inclusa fee. La richiesta di cancel e il fill intermedio non liberano quella riserva; solo la conferma applicata aumenta il budget disponibile di 77.6776, senza cambiare cash/base. I nuovi PLACE durante l'attesa usano cash realmente libero, verificato con le riserve aggregate.

L'associazione REPLACE può cambiare con i fill: il diff ordina per lato/prezzo e riassocia il 97 pendente al desired 98; gli slot 99/100 sono finanziabili separatamente. Dopo conferma compare 98 con nuovo ID. Questo è coerente con il contratto pooled e con OMS, non perdita dell'identità di un lotto promesso. [DEVELOPMENT_NOTES.md](DEVELOPMENT_NOTES.md) distingue le correzioni dei nuovi expected/fixture da eventuali difetti produttivi.

## Invarianti, gap dimostrati e limiti

La [matrice](INVARIANT_MATRIX.md) delimita PASS/FAIL/NOT_TESTED. **Nessun gap economico/lifecycle prioritario nuovo è dimostrato nelle fixture B1.** Nessuna correzione ai frozen è proposta come necessaria per questo passaggio.

Osservazioni delimitanti direttamente presenti nelle tracce: Health upstream rimane UNAVAILABLE/NOT_WIRED secondo la policy esplicita; la cap ASK e i minimi mantengono stock non venduto; slot/level non sono lotti economici. Sono limiti o scelte già dichiarati, senza una nuova promessa di chiusura.

Maker rejection all'arrivo, conflitti propri avversariali, churn quantitativo, limiti proiettati aggressivi, multi-mercato/budget globale, ritiro del mercato e crash/restore del programma economico non sono testati da B2. I test esistenti di errori/safety eseguiti sono regressioni del loro perimetro. Non trasformarli in garanzie aggiuntive. La coda sintetica nota, le latenze e i prezzi non sono calibrati; nessuna inferenza economica su probabilità di fill o P&L reali.

## Verifica e prossimo passo

Risultati e comandi sono in [TEST_RESULTS.md](TEST_RESULTS.md), [REPRODUCE.md](REPRODUCE.md) e results/. Regressioni pertinenti: **1348 passed, 687 subtests passed**. Suite completa: **3437, 2 FAIL, 6 ERROR, 0 skip**, stessi problemi/traceback ER04. Nessun test è stato escluso o indebolito per ottenere verde.

Il prossimo passo giustificato è un replay causale mono-mercato della **stessa policy**, con dati/coverage/disponibilità a D qualificati, un solo motore per la ladder e carry contabile continuo. Prima fissare il protocollo di replay e le regole di dato, senza tuning sui risultati. Questa consegna non esegue né autorizza automaticamente capture, nuove strategie, correzioni produttive o live trading.

**Decisione finale: `READY_FOR_CAUSAL_REPLAY` per il contratto tecnico B1; suite globale ancora non verde e limiti Paper espliciti.**
