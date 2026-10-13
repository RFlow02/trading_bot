# ER05-B3 — Protocollo predefinito

**GATED / NON ESEGUITO.** Nessun risultato economico ER05-B3 precede questo protocollo. Parametri di prova dichiarati, senza ottimizzazione. KAMA e outcome Policy A esclusi. L'integrità dei file non basta a superare il gate causale.

## Input e criteri

Prima scelta: **ENA/USDT, ER03 `e0692d72adc943b98bd72d297fc2c2fe`**, raw SHA256 `3dc35b1c5519e7bebfd97647b9381832ce4f03bd8c358e7a94c874b742bfcbc7`. È la sessione più recente nel set storico di 30 minuti già qualificato; ENA è il primo simbolo alfabetico. Nessuna scelta per P&L. ER02E rimane replica tecnica, non concatenazione del capitale. I native ETH sono candidati a una qualifica tecnica distinta, senza cambiare automaticamente mercato/finestra per ottenere risultati.

G1 smoke: schema/hashes/counts, top e trade leggibili, timeline di ricezione. G2 replay causale qualificato del modello: G1 più identità/disposizione degli eventi, disponibilità effettiva originale, seed/continuità e coverage as-of dei prezzi attivi, clock/cutoff espliciti e constraints coerenti. Richiede controllo di prefix con native admission, determinismo e maker-arrival nel programma stateful; FIFO reale non è requisito G2. G3 inferenza economica: G2 più protocollo fuori campione, sessioni/regimi indipendenti e analisi della dipendenza. La sola brevità non boccia G2, ma nessuna sessione breve basta da sola a provare G3.

**Input primario G2 FAIL/NOT_EVALUABLE => arresto prima del harness economico.** G3 mancante non cancella un eventuale futuro risultato descrittivo G2, che deve restare esplicitamente condizionale. Uno smoke native sarebbe possibile; in questa consegna non viene eseguito un programma economico su dati di categoria inferiore per sostituire la qualifica richiesta.

## Policy, capitale e ordini

Spot, USDT iniziali1000, base0, costo None; pooled. Un PaperExchange/OrderStore e Accounting/fill IDs carried senza reset. QuoteConfig: num_levels3, k BID/ASK2, step BID/ASK2, target BID/ASK300, decay BID/ASK1, min_spread_bps0. InventoryConfig: target.5, skew_strength0, min_ratio0, max_ratio.9. VolatilityConfig/SizingConfig=None: path base mid/spread attuale, senza adattamenti opzionali. Dati volatilità assenti restano None; nessuno zero spacciato per osservazione. Nessun vincolo BUY n→SELL n.

Tick ENA .00001 e amount_step .01 referenziati dai metadati storici ER03. Minimum_amount candidato .01 e minimum_actual_notional1 sono floor sperimentali: **non certificano i minimi reali MEXC**. Venue metadata originali alla data, filtri e last trade disponibili a D sono un gate ulteriore, non sostituibili con informazioni scaricate oggi. Maker fee .001 e taker .002 in quote, sintetiche, senza claim sulle commissioni del conto. Taker path assente.

Decisioni ogni1000 ms dal primo snapshot qualificato, calendario assoluto. Ogni D usa il diff attuale: KEEP mantiene ID/coda; REPLACE emette CANCEL e attende conferma; partial coperta non forza refill. Nessun TTL dell'ordine, isteresi o compensazione manuale dei cambi prezzo. Non trasferire grid200 ms/lifetime4600 ms/at-touch ER03. Latenze base candidate dalla fixture B1: PLACE arrival/ACK10/20 ms; CANCEL arrival/effective30/60 ms dalla submission. Non calibrate. TTL conoscenza Paper1000 ms; stale/out-of-band non diventano size zero.

## Causalità e Risk

Domini monotonic locale/exchange separati. Availability.after<=D.before per ogni input. Q0/anchor/expiry originali della stessa sessione; niente Q0 ER02E trasferita a ER03, né reanchor retroattivo. Admission CycleClock: F_previous<event.exchange_ts<=F_target<=L(D)-P; DEFER conserva evento, LATE invalida. Submission al frontier con compensation derivata dall'upper exchange di D+route, una volta; nessun ordine al vecchio timestamp dello snapshot. P candidato1000 ms è un'ipotesi da falsificare, non una certezza ricavata da percentili. Route budget candidato65 ms, feedback120 ms, max_step1000 ms: ipotesi di simulazione, non deadline CPU operative qualificate. Qualification originale mancante/inutilizzabile => NOT_EVALUABLE.

Risk candidato: max base notional900, hard_max_ratio.95, hard_min_ratio0; singolo ordine200; attivi12; capitale attivo per lato500; reject window1000/count3; pending-new/cancel-pending3000 ms; realized-loss50 e drawdown100; stale ticker/depth veto1000/pull2000; stale trades1000 RECORD_ONLY; stale-volatility e abnormal spread/vol DISABLED; manual kill e clock regression attivi; hard-stop unresolved5000 ms. Critici unavailable=VETO. Health/reconciliation/skew non attestati=UNAVAILABLE RECORD_ONLY nel solo modello offline, mai OK inventato. Config/latch/baseline carried. Count proiettato e riserve verificati separatamente: Risk v1 legge count attivo e massimo singolo proposto. Nessun nuovo Risk/ledger.

## Fine sessione e stop

Cutoff ingresso10 s prima dell'ultima availability originale della finestra completa. Ultime10 s CANCEL/drain tramite manual-kill e feedback esistenti, senza nuovi PLACE. Non prolungare il feed né aggiungere fill. ACK/cancel irrisolti all'ultimo frontier => stato incompleto, nessuna economia finale qualificata. Stock residuo valorizzato con ultimo mid causale fresco; drain ordini non è liquidazione né CLEAN operativo con stock.

Precision error/failure dopo effetti, LATE, conflitto identità, gap, perdita coverage attiva o maker-cross all'arrivo => stop e traccia parziale conservata; niente retry/rollback o esclusione delle righe sfavorevoli. UNKNOWN al prezzo produce opportunità, mai fill certo. Through mantiene la convenzione native, con classificazione separata. Un ordine crossed non viene monetizzato come maker valido.

PASS correttezza: confronto completo cross-process, fill-ID/contabilità riconciliati, capitale sicuro, volume condiviso per print, no-lookahead, maker osservabile e lifecycle nativo. FAIL=violazione osservata; NOT_EVALUABLE=prova/dato mancante o programma non eseguito, mai zero. Profitto positivo non è criterio PASS.

## Misure, soltanto dopo G2

Traccia: input/source/timing, desired, plan, ordini finanziati, feedback e saldi per evento, Risk, fill IDs e frontier. Equity=quote+base*mid; realized=Accounting, unrealized=base*(mid-average_cost), total=realized+unrealized, controllo contro equity finale-iniziale. Fee già nei flussi/costo/P&L: non risottrarle né aggiungere spread. Missing/stale mark=>NOT_EVALUABLE. Mid non è prezzo eseguibile di liquidazione.

Drawdown peak-to-trough sulla serie osservata, distinto dalla regola Risk rispetto alla baseline; max exposure=base*mid. Serie cash totale/disponibile/riservato, capitale in stock=base*average_cost, base e tempo di permanenza. Immobilizzazione: integrale reservation USDT e capitale costo stock sugli intervalli osservati, senza ledger per banda o durata di lotti inesistenti.

BUY/SELL: numero fill/ordini distinti, quantità/notional, partial e print causativo. Ciclo di riciclo = sequenza non sovrapposta **BUY→SELL contabilizzato→BUY successivo**, con fill nuovi e ordine temporale; automa di sola misura. Non attribuire esclusivamente al SELL il finanziamento del nuovo BUY se esisteva cash libero; non contare quote/cross virtuali senza fill. KEEP/CANCEL/REPLACE/PLACE/WAIT per action; life arrival→terminale, censura delle residue. At-price/through dal print causativo, UNKNOWN separata. Costi non modellati: hidden/FIFO, impatto, reject venue, fee in altri asset, exit/taker/slippage e costi operativi. Nessuna inferenza di edge dalla sola sequenza.
