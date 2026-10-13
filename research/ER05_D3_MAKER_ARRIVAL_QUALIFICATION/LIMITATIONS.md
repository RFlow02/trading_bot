# ER05-D3 — Limiti residui

La modalità maker-only toglie una distorsione precisa: non conta come esecuzione maker un ordine che, all'arrivo,
avrebbe preso liquidità. Non rende realistica la simulazione nel suo insieme.

| Limite | Stato dopo D3 | Perché resta |
|---|---|---|
| Forma reale del rifiuto MEXC `LIMIT_MAKER` | Non verificata | Nessun ordine reale. Il Paper emette `ORDER_REJECTED` al tempo dell'ACK, senza `orderId`. La venue potrebbe invece rispondere con un errore sincrono o con accettazione e cancellazione: l'effetto economico (nessun fill, riserva liberata) è uguale, il lifecycle OMS no |
| Passività all'arrivo con dati incompleti | Registrata, non decisa | Con top assente, scaduto o contraddetto nello stesso ms l'esito è `UNVERIFIABLE` e l'ordine resta in book come nel modello storico. Nel replay ETH tutti i 200/201 arrivi avevano un top fresco: zero casi, ma su altre catture potrebbero esserci |
| Liquidità del lato opposto oltre il top | Parziale | L2 aggregato. Si usano il top fresco e i livelli più recenti del top; un livello svuotato dopo il top rende l'esito `UNVERIFIABLE`, non `PASSIVE` |
| Latenza di arrivo | Ipotesi di protocollo | 10/20 ms per arrivo e ACK, più la compensazione della CycleClock. Una latenza reale diversa cambia quali ordini arrivano incrociati |
| Matching degli ordini RESTING validi | Invariato, da qualificare a parte | Trade-through e at-price con coda nota restano convenzioni Paper. Nel replay maker-only 78 fill su 83 sono `THROUGH` |
| FIFO reale, hidden liquidity, cancellazioni davanti in coda | Non osservabili | Nessun L3 |
| Opportunità UNKNOWN | Solo misurate | 8 per regime: mai trasformate in fill |
| Fee effettive del conto | Non verificate | Due regimi sintetici (0 e 0,001) |
| Completezza del feed | Ereditata da ER05-C | Stessa cattura e stesse regole di frontiera |
| Superamenti dovuti al mark | Non prevenibili pre-trade | Cicli 44–45 (e 203–204 a fee 0): BID ammessi al limite e mark salito dopo. La guardia li marca `NON_PREVENTABLE_RESTING_EXPOSURE` e non aggiunge BID; il rapporto realizzato non supera 0,9 |
| Recovery e FreshSession | Restano in modalità storica | Default del costruttore. Riconciliazione, checkpoint e resume di un run maker-only non sono qualificati: la riconciliazione segnalerebbe `REJECTED_HISTORY_WITH_PAPER_ORDER` |
| Simulation runner e altre campagne | Restano in modalità storica | Default invariato per non cambiare evidenze e test frozen. Il passaggio richiede una decisione esplicita e la qualificazione Recovery |
| Edge economico | Non inferibile | Una sola sessione di circa 6 minuti, 83 fill; nessuna statistica |

**Un ordine maker valido all'arrivo non equivale a un fill garantito.** Il modello garantisce solo che un ordine
rifiutato non riceva mai fill. Che un ordine accettato venga riempito dipende dalle convenzioni di matching non
qualificate elencate sopra.
