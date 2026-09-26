# F2 - Separare entry edge e movimento del mid

Stato: risolta dopo la fix batch v1 (commit 16e3312 e ff3ab15).

- 16e3312: il selector usa il movimento del mid post-fill (markout - entry edge,
  stesso denominatore = prezzo del fill, quindi decomposizione esatta).
- ff3ab15: entry mid preso dalla ticker history solo se il ticker e' strettamente
  precedente al trade (timestamp exchange) ed entro 250 ms; altrimenti None.

Aperto: misura live della frazione di trade con entry mid valido
(test_live_entry_mid_alignment.py). I campi del selector sono stati rinominati
post_fill_move_* (gate, feature e categoria di ranking).

Il testo sotto e' l'analisi originale, conservata come storico.

## Evidenza

`consume_trade_events()` crea fill proxy al prezzo del trade, con lato maker
opposto al taker. `markout_bps()` misura, in basis point del prezzo del fill:

- BID: `(future_mid - fill_price) / fill_price * 10000`.
- ASK: `(fill_price - future_mid) / fill_price * 10000`.

Con bid 99.95, ask 100.05 e mid fermo a 100, un fill proxy BID a 99.95 ha
markout circa +5.0025 bps. Questo valore include l'entry edge e non misura
soltanto il successivo movimento avverso del mid. Il ranking che usa anche lo
spread rischia quindi di premiare due volte la componente di spread.
`entry_edge_bps()` esiste, ma il percorso attuale dell'observer non la usa.

## Decisioni necessarie prima di intervenire

1. Definire il mid iniziale: ticker o order book, ricezione locale o timestamp
   exchange, regola di allineamento e freshness senza usare dati futuri.
2. Separare markout totale dal movimento del mid con segno maker; scegliere
   esplicitamente il denominatore. Sottrarre metriche con denominatori diversi
   non produce una decomposizione esatta.
3. Decidere quali metriche alimentano ranking e hard gate e rivederne le soglie.
4. Mantenere esplicito che i trade sono proxy, non fill realmente eseguiti.

## Criteri di accettazione per una futura batch

- A mid fermo, la componente di movimento del mid e zero su BID e ASK;
  entry edge e markout totale possono essere positivi.
- Movimento favorevole/avverso verificato simmetricamente per entrambi i lati.
- Gestione esplicita di mid iniziale assente/stale, orizzonti e ritardi.
- Test della decomposizione e del ranking, con soglie e migrazione documentate.
