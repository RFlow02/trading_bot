# Piano di intervento da approvare

Baseline congelata: `master` 9dcc77d3777784d240b1c481b1817c9f5c64120f. Nessuna correzione effettuata in questo branch. Obiettivo del prossimo lavoro autorizzato: rendere verificabili dati e termini della baseline prima di cercare miglioramenti di edge.

## Roadmap con dipendenze

| Fase | Output candidato | Dipendenze | Criterio di accettazione |
| --- | --- | --- | --- |
| 0: contratto numerico | Dominio di prezzi/config, validator coerente, comportamento no-quote/rifiuto | Decisione sui limiti operativi Q01/Q02 | Casi estremi riprodotti gestiti esplicitamente; nessuna eccezione inattesa nel dominio; output legacy identico |
| 1: dati e strumento HL | Adapter snapshot e metadata versionati, identità distinta MEXC, depth quote e clock | Qualificazione instrument deny-by-default, decisione quote asset | 10.000 sequenze book/gap/reconnect senza livelli fantasma, niente quote stale, mismatch rete/strumento bloccato |
| 2: termini canonici | Price/size/minimi esatti prima Risk, serializer identity, Alo obbligatorio | Fase 1 e consenso contrattuale OMS | 100.000 casi boundary; zero aumento esposizione/aggressività post gate, 100% conflitti TIF rifiutati |
| 3: costi e ledger | Fee reali per token/rebate e builder, raw fill scoped | Contratto OMS envelope/journal e Fase 2 | Duplicate REST/WS unificati; saldo e fee esatti nelle fixture, nessuna fee mancante trattata come zero |
| 4: robustezza | Volatility horizon/freshness, shock veto esterno, osservabilità quote lifetime | Fasi 1–3, policy Risk esistente | Clock/health invariati, shock non aumenta quantità o projected exposure; test trend/sigma zero espliciti |
| 5: esperimenti semplici | No-quote economico, hysteresis, massimo 3 allocation cases | Baseline riprodotta con dati/fee/latency comparabili | Preregistrazione e holdout, soglie quantitative di STRATEGY_OPTIMIZATION; CI largo → inconclusivo |
| 6: compute se giustificato | Singola passata quantize e/o cache immutabile | Profilo mostra costo rilevante | Equivalenza bit/error precedence, benchmark alternati con soglie concordate |

Le fasi HL dipendono anche dall'audit OMS: non basta una QuoteDecision corretta se l'esito remoto è incerto o il capitale non è riconciliato. Firma/nonce/agent lifecycle e startup remoto non appartengono al QE e richiedono owner separati. Nessuna fase autorizza un ordine reale o un wallet.

## Strategia di verifica e rischio di regressione

Proteggere formule, default, reason strings e ordine `volatility → inventory → depth`. Conservare gate precedence, min notional senza redistribuzione, merging/sort, snapshot capitale coerente, partial-covered KEEP, cancel-first e singolo owner. Il nuovo profilo HL non deve rimuovere lo snap o reinterpretare tick/strumenti nel percorso MEXC esistente.

Per ogni correzione separare test red/green del difetto da test di equivalenza baseline. Per ogni ipotesi strategica usare un profilo versionato con default congelato e replay causale A/B sullo stesso dataset. Non promuovere una differenza di P&L generata da rounding, fee missing o modello di fill diverso a un miglioramento di strategia.

Rischi principali: introduzione di Decimal in geometry cambia bit e soglie; validator più stretto rompe caller che passano bool/subclass; normalizzazione dinamica fonde/scarta livelli; diversi fee token cambiano capacità e inventario; hysteresis conserva quote troppo vecchie; floor volatility riduce fill; allocation viene scelta su un regime favorevole; caching si invalida su metadata nuovi. Ogni rischio richiede fixture e criteri prima del cambio, non una modifica al test per accettarlo dopo.

La suite completa attuale è verde ma non sostituisce test sul nuovo adapter. Non ampliare attività live per “verificare rapidamente” un risultato: prima fault injection offline, poi eventuale fase separata con autorizzazione esplicita.

## Rollback

Questo branch aggiunge solo audit ed evidenze: per tornare alla baseline basta non integrarlo o rimuovere il commit documentale. Per future modifiche: conservare profilo V1 e dataset/metadata/schema, tornare a esso solo dopo verifiche di compatibilità. Se esistono ordini o inventario dal nuovo profilo, fermare nuovi PLACE, mantenere osservazione/cancel/reconciliation e gestire il residuo prima di riattivare il vecchio. Revert del codice non annulla fill, fee, nonce o ordini sul venue. Nessuna cancellazione journal, reset saldo o auto-liquidazione come scorciatoia.

## Dati e decisioni umane mancanti

1. Dominio di prezzi, livelli, decay, tick/lot e budget da supportare/qualificare, rispetto ai float teoricamente accettati.
2. Strumenti HL iniziali e quote asset, metadata autorevoli e policy su delisting/cambi di precisione; non dedurre identità dal simbolo.
3. Fee account-specifiche, rebate e token, budget di costo/turnover, regola per inventario residuo; nessun account consultato in questo audit.
4. Dataset rappresentativo, capture loss-free, regimi/shock e ledger own fills eventuale per calibrare queue/latency; public prints non sono own fills.
5. Horizon di sigma, markout, massimo tempo stale/pending e soglie di no-quote/churn da preregistrare.
6. Politica di riduzione rischio distinta dal no-quote economico: quando ammettere una chiusura sfavorevole e con quali limiti.
7. Soglie sperimentali finali e costo-opportunità accettabile; nessun obiettivo di rendimento inventato.
8. Approvazione dell'implementazione, poi di qualsiasi eventuale testnet. Il master e il percorso MEXC restano la baseline finché non viene approvato un intervento distinto.
