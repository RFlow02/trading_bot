# ER05-A — KAMA come benchmark storico, non requisito

Questo allegato conserva l'analisi del Pine e dei dati svolta prima della correzione dell'obiettivo. Non propone un'integrazione, non cambia Quote Engine v1 e non rende OHLCV un prerequisito della sua policy mid/spread. Un confronto KAMA futuro richiederebbe una richiesta e un protocollo separati.

## Geometria presente nel file fornito

Pine v5, `indicator`, non `strategy` con execution broker. Parametri visibili: FV1=20, FV2=75, refTf="15", tf vuoto (dipende dal grafico), spacing default%, chPercent=1, ATR length = 3, general offset = 0, bid/ask offset = 1 e step = 1, numOrders = 10 configurabile da 3–10.

`N_j = round(FV_j × refTf_minutes / tf_minutes)`

`ER_j,t = abs(C_t − C_(t−N_j)) / Σ_(i=0..N_j−1) abs(C_(t−i) − C_(t−i−1))`, con ramo a volatilità zero che restituisce ER = 0. Qui C rappresenta `src`; coincide con il close salvo lo scaling descritto sotto.

`SC_j,t = [ER_j,t × (2/3 − 2/31) + 2/31]^2`

`K_j,t = K_j,t−1 + SC_j,t × (C_t − K_j,t−1)`; il ramo `na(kama[1])` semina dal prezzo.

`A_t = min(K_1,t, K_2,t) × (1 + general_offset/100)`.

Spacing% = `C_t × chPercent/100`; spacing ATR = `ta.rma(ta.tr(true), atrLookback)`. `BUY_n=A−spacing×(bidOffset+(n−1)bidStep)`; `SELL_n=A+spacing×(askOffset+(n−1)askStep)`.

Il riferimento è il minimo di due KAMA, non una singola KAMA né il loro valore medio. La distanza% è del close, non automaticamente della KAMA. Un futuro golden test deve fissare TF effettivo, rounding e semantica iniziale NA di Pine v5; non assumere che una libreria `kama()` qualsiasi abbia lo stesso seed. Se il rapporto di timeframe arrotonda N a 0, la specifica deve rifiutarlo: non improvvisare una correzione economica.

## Cosa non trasferire dal Pine

- High/low che toccano una banda non provano ordine preesistente, volume disponibile o fill. Lo stesso OHLCV non identifica quale banda sia stata toccata prima; la sequenza `if` impone un ordine virtuale.
- Indicatori su barra corrente possono cambiare durante la barra; usare il close finale per un ordine collocato prima della chiusura sarebbe lookahead. `request.security` attivo non dichiara lookahead_on; l'unico lookahead_on nel file è in un blocco correlazione commentato. Non attribuire a tutto il file quel bug inesistente. Il rischio vero è la disponibilità intrabar e la contabilità virtuale. [TradingView: repainting](https://www.tradingview.com/pine-script-docs/concepts/repainting/).
- `bidAmount=usdtBal/10`, `qtyTP=positionSize/10`, counter/cooldown e azzeramento positionSize alla decima SELL non rappresentano allocazione di lotti BUY n → SELL n. Con N<10 non diventano automaticamente una ripartizione completa del capitale.
- Il guard di massimo posizioni è commentato; non c'è un equivalente completo di riserve, partial/ack/cancel, fee e bilanci reali. I counter virtuali non devono guidare Ranking o P&L attuali.
- Quando close < 1e−7 il file scala src/high/low di 1e8, ma ATR usa TR delle serie originali: unità incompatibili nel ramo ATR. Il cambio di fattore legato al prezzo corrente può inoltre alterare la continuità della serie. Il benchmark deve usare unità di prezzo coerenti, con la differenza dal Pine dichiarata e verificata; non copiare lo scaling nel bot.
- `timenow` rende mobile il filtro lookback di 72 h rispetto al momento d'esecuzione; non è un cutoff riproducibile per un confronto storico. Mancano fee reali, costi di uscita e garanzie di disponibilità.

## Dati e warmup, solo se il confronto verrà autorizzato

MEXC documenta OHLCV spot via GET /api/v3/klines, open time come identità, timestamps millisecondo e un massimo attuale di 500 per richiesta. Il CCXT 4.5.78 locale usa maxLimit = 500 per spot. La vecchia pagina GitHub API riportava 1000: non usarla come limite corrente. [MEXC klines](https://www.mexc.io/api-docs/spot-v3/market-data-endpoints/klinecandlestick-data), [intervalli](https://www.mexc.io/api-docs/spot-v3/public-api-definitions).

Il repository già ha `discovery_input_export.fetch_market_history_candles`, configurazione esplicita, export/provenienza e `canonical_candles`; il primo è un wrapper di richiesta riutilizzabile, ma non è un gestore generale di paginazione/warmup. `market_history_configuration` è volutamente 1d/limit = 2 per il lower-bound di età, non per KAMA. `canonical_candles` controlla forma/tipi/finitezza, non ogni proprietà necessaria di OHLCV o chiusura. `research/public_rest.PublicRESTRecorder` è limitato a endpoint e simbolo ETH e non ammette klines: non aggirarne l'allowlist.

Gli archivi ER02E e ER03 ispezionati contengono 2 candele giornaliere per simbolo per quel gate. Le due catture raw di 30 minuti non coprono il warmup KAMA intraday. Non è stata individuata una serie intraday qualificata nelle evidenze di questa linea; questo non prova l'assenza assoluta di altri file dell'utente. Non fare download in ER05-A.

Per un confronto futuro: dichiarare mercato/TF/N/ATR, cutoff UTC e origine del seed; salvare i raw delle pagine, parametri, request/receive boundary, versioni e hash. Pagine esplicite ≤500, overlap gestito per open time, conflitti di OHLCV rifiutati, avanzamento verificato, limiti/retry dichiarati. Controllare timestamp/griglia/ordine, OHLC coerente, volume≥0, gap e duplicati; non colmare un gap con candele inventate.

Una barra deve essere chiusa **e disponibile alla decisione**: fine intervallo prima del cutoff exchange qualificato e ricezione/publicazione entro D. Non confondere timestamp di apertura, fine barra e ricezione. L'ultima candela REST può essere incompleta; controllare la disponibilità anche se il valore è presente. OHLCV richieste oggi per un vecchio periodo possono consentire una ricostruzione storica condizionata, non attestare da sole quando quel close definitivo fosse noto allora. [CCXT manual](https://github.com/ccxt/ccxt/wiki/Manual#ohlcv-candlestick-charts).

Warmup minimo di dati: Nmax+1 close per ER, TR con previous close disponibile (ta.tr(true) ha una semantica per il primo TR) e seed RMA/SMA coerente per ATR. Questa disponibilità **non** certifica convergenza della KAMA ricorsiva. Per due seed differenti, con gli stessi close/SC validi e ER∈[0,1], `abs(ΔK_m)=abs(ΔK_0)×Π(1−SC_t)`. Il minimo SC è `(2/31)^2≈0.00416233`: per ridurre l'errore di seed a 1e−6 della differenza iniziale servono nel worst case 3313 aggiornamenti validi. Un esempio con Nmax = 75 richiede 76 close iniziali più 3313 aggiornamenti, 3389 barre, circa 35,30 giorni a 15m. È un calcolo algebrico illustrativo, non un requisito operativo fissato o una soglia selezionata per P&L.

Un futuro protocollo può scegliere seed storico/checkpoint verificato oppure tolleranza di convergenza in prezzo/tick e documentarla. Test batch-vs-incrementale, restart, NA, serie piatta, gap, revisione di barra e mutazione futura sono obbligatori. Non sostituire automaticamente la volatilità attuale con ATR, e non cambiare MarketState/QuoteConfig frozen per un confronto ancora non richiesto.
