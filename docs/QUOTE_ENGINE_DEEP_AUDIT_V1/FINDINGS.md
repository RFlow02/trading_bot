# Finding del Quote Engine

Baseline `9dcc77d3777784d240b1c481b1817c9f5c64120f`. Gravità riferita all'ambito indicato. CRITICAL richiederebbe una violazione grave dimostrata nel percorso autorizzato; nessuna trovata. **4 HIGH, 4 MEDIUM, 3 LOW**. Etichette: BUG CONFIRMED, INTEGRATION GAP, MODEL WEAKNESS, ECONOMIC LIMIT, DELIBERATE LIMIT / OPTIMIZATION. Le fixture non sono ordini o prezzi di mercato reali.

| ID | Gravità | Tipo | Stato probatorio |
| --- | --- | --- | --- |
| Q01 | MEDIUM | Bug correttezza del dominio numerico | REPRODUCED, eccezioni su estremi ammessi |
| Q02 | LOW | Bug validazione boundary | REPRODUCED; nessun feed corrotto provato |
| Q03 | LOW | Limite deliberato | REPRODUCED; snap documentato |
| Q04 | HIGH | Gap integrazione HL | REPRODUCED; nessun ordine inviato |
| Q05 | HIGH | Gap maker-only/TIF | REPRODUCED; nessun fallback produttivo implementato |
| Q06 | HIGH | Gap fee/token live | REPRODUCED; non incidente MEXC |
| Q07 | HIGH | Gap identità/feed HL | CONFIRMED / REPRODUCED |
| Q08 | MEDIUM | Debolezza modello volatility | REPRODUCED sigma; costo economico non provato |
| Q09 | MEDIUM | Limite economico | Confermato costo sintetico; edge reale UNKNOWN |
| Q10 | MEDIUM | Debolezza modello / limite economico | Meccanismo da sorgente; danno reale SUSPECTED |
| Q11 | LOW | Ottimizzazione computazionale | Costo baseline misurato; speedup UNKNOWN |

## Q01 — MEDIUM — Input validi ai costruttori possono interrompere il quoting

**BUG CONFIRMED / REPRODUCED, disponibilità agli estremi.** [quote_engine/quote_files/quote_engine.py:77–97](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L77-L97), [quote_engine/quote_files/quote_engine.py:222–225](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L222-L225), [quote_engine/quote_files/quote_engine.py:274–330](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L274-L330), [quote_engine/quote_files/quote_engine.py:604–647](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L604-L647).

Prove in [quote_probe.json](evidence/quote_probe.json): tre livelli, decay=1e-200 → ultimo peso/notional zero → ValueError; budget BID=5e-324 → stesso errore; k=1e-20 → prezzo collassa al mid e distanza zero rifiutata; BBO 1e308/1.1e308 → overflow di `(bid+ask)/2`, errore sul reference_price. Tutti finiti e ammessi dai controlli locali. Non sono condizioni operative ordinarie né una prova di ordine pericoloso: l'errore interrompe la decisione, e i wrapper devono arrestare in sicurezza.

Riproducibilità deterministica, frequenza reale sconosciuta/bassa per i valori scelti. Proposta: dominio parametrico e controllo dei risultati intermedi, midpoint stabile, rifiuto configurazione prima sessione o no-quote motivato dove previsto. Non introdurre tolleranze di completamento dei fill. Accettazione: matrice di scale 1e-12..1e12 e parametri ammessi mai con eccezioni inattese; fuori dominio rifiuto esplicito prima della preparazione; output legacy identico nel dominio qualificato.

## Q02 — LOW — Validazione numerica disomogenea nel boundary QE

**BUG CONFIRMED, impatto limitato da ingressi supervisionati.** [quote_engine/quote_files/quote_engine.py:77–97](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L77-L97), [quote_engine/quote_files/quote_engine.py:360–377](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L360-L377); confronto con [oms/oms_files/order_normalizer.py:77–99](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_normalizer.py#L77-L99).

`bool_prices` accetta True come bid=1; `missing_string_price` fa trapelare TypeError da math.isfinite. Alcuni campi config accettano bool mentre inventory/OMS lo rifiutano. La sonda chiama il core direttamente: non dimostra che il feed qualificato consegni questi valori. Impatto: contratti/errori incoerenti e cattiva diagnosi di input corrotti, non un difetto economico di segno.

Proposta: validator numerico comune con policy esplicita int/float no bool; mantenere gate precedence per input validi. Accettazione: None/string/bool/NaN/inf/oversized int e subclass su tutti i campi danno rifiuti documentati, nessuna quote da bool; suite legacy invariata.

## Q03 — LOW — Snap deliberato non soddisfa non-aggressività stretta

**DELIBERATE LIMIT / INTEGRATION CONTRACT, non bug legacy nascosto.** [quote_engine/quote_files/quote_engine.py:182–209](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L182-L209); [oms/oms_files/order_normalizer.py:77–99](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_normalizer.py#L77-L99); [docs/OMS_CHANGE_SUMMARY.md:30–40](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/docs/OMS_CHANGE_SUMMARY.md#L30-L40).

Tick=1, BID 99.9999995→100, ASK 100.0000005→100; lotto=1, quantità .9999999999995→1. L'aumento è piccolo e limitato allo snap nominale 1e-6 tick / 1e-12 lotti, non una crescita arbitraria del 25% (Q04). Questa semantica è documentata e testata. Nel percorso attuale il Risk vede già il normalizzato; non è una mutazione dopo l'autorizzazione.

Proposta: per HL definire un normalizer canonico con monotonicità stretta e idempotenza, senza cambiare il default MEXC. Accettazione: BID_norm≤BID_intent, ASK_norm≥ASK_intent, qty_norm≤qty_intent su valori esatti Decimal di riferimento; nessun cambiamento al payload dopo Risk. Se si mantengono tolleranze, devono appartenere al contratto e al gate, mai essere invisibili.

## Q04 — HIGH — Tick fisso e serializzazione HL non proteggono termini approvati

**INTEGRATION GAP CONFIRMED / REPRODUCED.** [quote_engine/quote_files/quote_engine.py:164–209](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L164-L209); [oms/oms_files/order_normalizer.py:13–49](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_normalizer.py#L13-L49); [CCXT amount/price](evidence/ccxt_async_hyperliquid.py.txt#L1563-L1596).

Con fixture sz step .001, CCXT arrotonda .0016→.002 e BID 12.34567→12.346. Sono valori intenzionalmente non pre-normalizzati al grid HL: il problema è l'assenza di un contratto live che impedisca una modifica post-Risk. V1 tick_size/amount_step/minima non rappresenta tutte le condizioni congiunte del prezzo HL dinamico. Impatto futuro: rifiuto venue, costo ed esposizione superiori all'approvato, più aggressività.

Proposta: metadata versionati, normalizzazione direzionale prima di Risk, `serialize(validate(canonical))` identity. Accettazione: 100.000 casi inclusi soglie di cifre/decimali e interi, nessun termine modificato dopo gate, nessuna esposizione maggiore e payload valido. [Vincoli ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size).

## Q05 — HIGH — Conflitto postOnly/TIF e modello Paper di arrivo

**INTEGRATION GAP REPRODUCED.** [CCXT request](evidence/ccxt_async_hyperliquid.py.txt#L2121-L2171); [paper_execution/paper_files/paper_exchange.py:89–102](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/paper_execution/paper_files/paper_exchange.py#L89-L102).

`postOnly=True` da solo produce Alo, insieme a `timeInForce=Gtc` produce Gtc. Nessun ordine trasmesso. Paper default HISTORICAL_REST lascia un crossed arrival nel modello storico; esiste policy MAKER_ONLY_REJECT_CROSSED, che va selezionata/qualificata per una comparazione maker. Una quote passiva al decision BBO può incrociare dopo il delay.

Proposta: schema maker-only senza parametri conflittuali, verifica del payload e reject all'arrivo senza fallback taker. Accettazione: 100% delle combinazioni in conflitto rifiutate prima del signer; scenari crash/spike fra decisione e arrivo non generano fill taker. Non cambiare il Paper storico per far sembrare equivalente una nuova simulazione. [ALO ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/exchange-endpoint).

## Q06 — HIGH — Fee effettive non qualificabili con i parser/ledger correnti

**INTEGRATION GAP CONFIRMED / REPRODUCED.** [CCXT WS](evidence/ccxt_pro_hyperliquid.py.txt#L780-L797), [CCXT REST](evidence/ccxt_async_hyperliquid.py.txt#L3417-L3437); [accounting/accounting_files/accounting_models.py:12–26](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/accounting/accounting_files/accounting_models.py#L12-L26); [accounting/accounting_files/accounting_engine.py:26–80](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/accounting/accounting_files/accounting_engine.py#L26-L80).

Fixture con feeToken TEST, fee .01 e builderFee .002: WS dà USDC .01, REST TEST .012; raw builderFee è già compresa secondo [formato ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions). Paper non rappresenta fee negative e valute eseguite diverse dalla quote. Impatto: costi e P&L sperimentali errati se usati per valutare HL senza adeguamento; non prova perdite nella baseline MEXC.

Proposta: raw fill immutabile, fee/rebate per token, ledger esatto, tariffa prevista separata da quella realizzata. Accettazione: REST/WS convergono allo stesso evento e costo, builder contato una volta, saldi in ogni token riconciliati. Nessun edge calcolato con fee missing trattata come zero.

## Q07 — HIGH — Identità USDC e snapshot L2 non compatibili con il percorso MEXC invariato

**INTEGRATION GAP CONFIRMED / REPRODUCED.** [common/instrument.py:29–51](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/common/instrument.py#L29-L51); [market_data/market_files/market_state.py:35–82](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/market_data/market_files/market_state.py#L35-L82); [CCXT L2 reset](evidence/ccxt_pro_hyperliquid.py.txt#L291-L320).

Instrument attuale rifiuta quote non USDT e impone l'identità MEXC. Due fixture L2 10/11→9/12 lasciano solo il secondo book: aggiornamento snapshot, non delta. Trattarlo come delta manterrebbe livelli morti, alterando spread, depth, sigma e sizing. Questa applicazione errata non è stata introdotta nel codice: è il failure mode della portabilità ingenua.

Proposta: adapter e instrument metadata HL separati; derive BBO e depth dalla stessa fotografia valida, invalidazione su gap/reconnect, clock locale/exchange distinti, nessuna invenzione di intervallo di update MEXC. Accettazione: dieci snapshot sostitutivi e reconnect non lasciano livelli precedenti, depth in quote esatta, registry deny-by-default e simboli/account/rete non intercambiabili. La decisione stale diretta non prova una falla del wrapper.

## Q08 — MEDIUM — Sigma per campione non misura drift o rischio temporale da sola

**MODEL WEAKNESS, formula correttamente implementata.** [market_data/market_files/mexc_client.py:338–382](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/market_data/market_files/mexc_client.py#L338-L382); [quote_engine/quote_files/volatility.py:22–66](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/volatility.py#L22-L66).

`trend_population_sigma`: mid 100,110,121 a campioni regolari dà sigma=0 nonostante due aumenti del 10%; la media sottratta rimuove il drift. Inoltre sigma/S è adimensionale soltanto se l'orizzonte/campionamento di sigma sono comparabili fra fonti; non è annualizzato e gap non sono riscalati. Al widening cap, distanze tornano proporzionali allo spread e possono essere troppo piccole in uno shock a spread stretto. Non è un errore delle percentuali né prova di performance negativa.

Proposta: documentare orizzonte/frequenza/staleness, aggiungere veto esterno sugli shock; eventuale RMS/absolute floor solo come ipotesi versionata. Accettazione: campioni irregolari/stale sempre marcati non equivalenti; shock sintetici con budget fissato non aumentano quantità/esposizione; su holdout nessun peggioramento markout oltre soglia predefinita. Rischio overfitting medio, costo di opportunity loss da misurare.

## Q09 — MEDIUM — Spread minimo non è un criterio di convenienza economica

**ECONOMIC LIMIT CONFIRMED, nessun edge negativo storico attribuito.** [quote_engine/quote_files/quote_engine.py:360–377](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L360-L377); [quote_engine/quote_files/quote_engine.py:514–602](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L514-L602).

Il core non riceve fee, expected markout o probabilità di esecuzione. `min_spread_bps` guarda solo spread di mercato, non quello effettivamente catturabile da due fill. Sonda sintetica: comprare 99.99 e vendere 100.01 con fee .0003 a entrambe le esecuzioni dà **-0.04 quote per base**, senza drift/altro costo. Non è la tariffa del conto né una previsione di rendimento STARK. Chiudere l'inventario può comunque giustificare un prezzo sfavorevole: distinguere quote economic veto e riduzione rischio.

Proposta: economic eligibility separata da ranking e Risk, con fee reali e markout netto fuori campione; no quote quando non supera una soglia documentata, salvo policy di riduzione esplicita. Accettazione: costi superiori allo spread recuperabile impediscono nuovi round-trip discrezionali nei test; fee sconosciuta mantiene esito UNKNOWN; test riduzione inventario separati. Nessuna ottimizzazione di profitti in sample viene promossa automaticamente.

## Q10 — MEDIUM — Exact reprice e fill model non dimostrano qualità della coda

**ECONOMIC LIMIT / MODEL WEAKNESS; costo reale SUSPECTED.** [oms/oms_files/diff_engine.py:50–90](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/diff_engine.py#L50-L90); [oms/oms_files/diff_engine.py:121–211](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/diff_engine.py#L121-L211); [docs/QUOTE_DISTANCE_FILL_PROXY_V1.md:27–59](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/docs/QUOTE_DISTANCE_FILL_PROXY_V1.md#L27-L59).

Il desired varia con ogni mid/spread/depth; niente hysteresis nel QE puro. Il diff confronta prezzi esatti e cancel-first può comportare perdita di queue tenure e intervallo senza quote. Le quantità geometriche non sono tarate su fill probability e minimi possono eliminare i livelli lontani senza redistribuzione. Le ricerche queue-free dichiarano esplicitamente che non sono own fills e non validano profittabilità.

Proposta: misurare lifetime/churn/fill/markout per causa, sperimentare holdoff/hysteresis e allocazioni su dati causali con fee e vincoli canonici. Accettazione: almeno 20% meno cancel/fill su holdout, nessun aumento oltre budget di inventory/drawdown e peggioramento markout ≤0.5 bp al limite superiore CI95%; soglie proposte da concordare, non risultati. Rischio overfitting medio-alto se si selezionano molti grid cases.

## Q11 — LOW — Quantizzazione duplicata è un candidato, non un collo di bottiglia provato

**OPTIMIZATION CANDIDATE.** [quote_engine/quote_files/quote_engine.py:577–585](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L577-L585); [quote_engine/quote_files/quote_engine.py:604–647](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L604-L647); [quote_engine/quote_files/quote_engine.py:676–686](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L676-L686).

Ogni prezzo viene quantizzato per la validazione e poi nella normalizzazione. Benchmark tre livelli/lato: mediana 48 µs; mille: 13.487 µs, senza Risk/network/journal. Non è dimostrato che un secondo Decimal division domini il ciclo completo. Nessuno speedup inventato.

Proposta: profilo, poi eventualmente validare e normalizzare in una passata con stesso ordine degli errori. Accettazione: output/error precedence bit-identici nelle fixture legacy e candidati, nessuna regressione >10% a L≤3 su 30 run alternati; beneficio ≥20% a L=100 prima di accettare la complessità. Basso rischio overfitting economico, medio rischio di differenze numeriche.

## Rischi ipotetici senza finding di bug attuale

- Input stale ignorato dal **core puro**: previsto da contratto; serve test di Health/Risk integrato, non spostare la supervisione nel QE.
- Inventory ratio attuale non limita ogni future fill: ruolo del projected inventory guard e Risk/budget, non inversione di segno dello skew.
- OBI/flow presenti nel DTO non sono predittori attivi; aggiungerli richiede nuova ricerca. Nessuna evidenza giustifica ML/RL in questa fase.
- Costi del queue reset e adverse selection sono plausibili, ma nessun nesso causale con un incidente o profitto reale è stato provato.
