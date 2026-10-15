# Scheda di affidabilità del simulatore (Paper + catalogo E2A)

Aggiornata a ER05-SIM-02. Riassume EXE-01, RCA-01, SIM-01 e SIM-02 in un'unica risposta a una domanda: **di cosa ci si può fidare,
e di cosa no**.

- Vale per la configurazione E3B-4: una cattura MEXC di due ore, quattro mercati, timing dichiarato.
- Nessuna voce qui è una prova di redditività reale.
- Nessun bias viene compensato con un altro per produrre un P&L "corretto".

## In una frase

Il simulatore è **affidabile come software**: contabilità esatta, deterministico, ogni fill riproducibile. Come modello del mercato
reale invece:
- è **affidabile sul segno delle perdite** di APR, PAID ed ETH;
- **non** lo è sulla loro grandezza;
- **non** lo è nemmeno sul segno quando il P&L vale pochi USDT (SMART);
- **non** dimostra alcun edge in nessun mercato.

## Livelli di fiducia per grandezza

| Grandezza | Fiducia | Perché | Fonte |
|---|---|---|---|
| Contabilità, identità del P&L, determinismo | **Alta** | Invarianti PASS ovunque; ri-esecuzione open-loop identica; output identici con hash seed diversi | EXE-01, RCA-01, SIM-01, SIM-02 |
| Esistenza e prezzo dei fill da print **standard** | **Alta** (APR: media) | Il print consuma la liquidità visibile migliore o al suo prezzo nel 95–100% dei casi, contro un placebo del 22–52% (APR: 89% contro 82%, poco discriminante) | SIM-02 test di priorità |
| Fill nati da print **`X0`** (ID d'ordine consecutivi) | **Non identificata** | Su ETH sono il 92,5% del notional e l'89% dei nostri fill. Non consumano il book visibile, ma potrebbero essere ordini veri piazzati e colpiti dentro lo stesso batch di 100 ms. Il test di priorità non decide (92% indeterminati). Il flusso pubblico non espone il flag di self-trade | SIM-02 |
| Fill al prezzo esatto (coda) | **Bassa copertura** | Coda sconosciuta per il 65–91% degli ordini all'arrivo: il modello li esclude (pessimista), con peso statico ≤ 3,5% del P&L | EXE-01 |
| Ordini incrociati dal book senza print | **Bias ottimista** | Paper non li riempie, un venue reale sì. Limite statico: APR −0,3, PAID −3,0, SMART −17,0, ETH −3,2 USDT | EXE-01 |
| Impatto dei nostri ordini | **Bias pessimista** | Paper non ha impatto: nei mercati sottili siamo 4–44 volte il touch. Il movimento dopo il fill risulta troppo avverso: limite statico +4,4 APR, +2,6 PAID, +1,4 SMART, +2,3 ETH USDT | SIM-01 |
| Allineamento temporale del book | **Nessuna correzione necessaria** | Spostare la depth in qualunque direzione peggiora la coerenza con i trade: il tempo di pubblicazione è già il migliore disponibile. Un errore di 50–100 ms cambia poco ETH, APR e PAID (fill ±9%, markout invariato), ma molto SMART a 100 ms: i mercati con poche esecuzioni sono fragili ai dettagli del book | SIM-02 curva e open-loop |
| Reject maker, buchi di ciclo di vita, deterioramento prima dell'arrivo | **Dipendenti dallo scenario** | Crescono con l'ancoraggio fittizio del clock (ETH reject 9% → 14% → 21%); non identificabili da E2A | RCA-01 |
| Fee maker 0% | **Non verificata** | Metadata pubblici, non dell'account; con 10 bps ogni conclusione su ETH peggiora di un ordine di grandezza | E3B-4 |
| Latenza, coda e impatto reali | **Non osservabili** | Servirebbe esecuzione reale | — |

## Cosa dice il simulatore sul P&L, mercato per mercato

| Mercato | P&L simulato (PRIMARY) | Varianti testate | Bande di bias note (statiche) | Lettura onesta |
|---|---:|---|---|---|
| APR | −25,4 | timing −38 / −25 / −65; senza `X0` identico | incroci −0,3; impatto +4,4 | **Perdita robusta nel segno**, grandezza incerta di ±qualche USDT. Meccanismo: inventario comprato in discesa |
| PAID | −19,1 | timing −14 / −19 / −7; senza `X0` identico | incroci −3,0; impatto +2,6 | **Perdita robusta nel segno**, grandezza incerta |
| SMART | −4,0 | timing −3,6 / −4,0 / −7,5; senza `X0` identico | incroci −17,0; impatto +1,4 | **Segno non affidabile**: i bias sono più grandi del P&L |
| ETH | −16,4 | timing −17 / −16 / −12; **senza `X0` −6,1** (284 fill invece di 1686) | incroci −3,2; impatto +2,3 | **Negativo a entrambi gli estremi** della forchetta `X0`; markout a 5 s negativo con IC sotto zero in entrambi (−1,38 e −1,78 bps). Grandezza non identificata tra circa −6 e −16 |

## Come usare il simulatore senza illusioni

- **Usarlo per:**
  - confrontare varianti di politica sullo stesso input, quando la differenza è grande rispetto alle bande sopra;
  - scoprire meccanismi (accumulo, selezione, ciclo di vita);
  - smentire idee: se una variante perde anche qui, quasi certamente non guadagna nel reale.
- **Non usarlo per:**
  - affermare che una strategia guadagna;
  - stimare un P&L con precisione migliore di qualche USDT nei mercati sottili;
  - decidere su effetti che dipendono dall'ancoraggio del clock;
  - tarare parametri sul P&L di questa sessione.
- **Per ogni nuovo risultato:**
  - riportare la forchetta `X0` (con e senza);
  - riportare le tre varianti di timing;
  - dichiarare le bande di bias statiche accanto al P&L.

## Cosa la renderebbe più affidabile (in ordine di valore)

1. **Nuova cattura con una seconda sorgente di trade**: flusso non aggregato o trade REST per la stessa finestra. È l'unico modo
   per capire cosa sono i print `X0` senza ordini reali. Costo: zero rischio, solo tempo.
2. **Più sessioni e regimi indipendenti** (NEW-INDEPENDENT-CAPTURE di RCA-01). Tutto qui viene da due ore.
3. **Regola di fill per gli incroci senza print** in Paper, come opzione con default invariato. Toglierebbe il bias ottimista più
   grande. Va autorizzata a parte, perché cambia la semantica di matching.
4. Esecuzione reale, quando e se sarà il momento: è l'unica cosa che misura coda, latenza e impatto. Non è raccomandata su questa
   base.
