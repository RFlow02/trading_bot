# ER05-D1 — Protocollo: replay a maker fee zero e Projected Inventory Risk

Scritto e sottoposto a hash (`results/PROTOCOL_FREEZE.json`) **prima** di eseguire il replay a fee zero e prima di
calcolare qualsiasi esposizione proiettata. È un'analisi descrittiva, condizionale al modello Paper. Non è
un'ottimizzazione della strategia.

## Vincoli

- **Strategia e owner.** Strategia mid/spread, 3 livelli, parametri di quotazione, Pair Selector, Risk v1 e owner
  produttivi restano invariati.
- **Ambito delle modifiche.** Nessuna modifica a moduli frozen o produttivi. Il solo cambio al codice di ricerca
  ER05-C è un override opzionale delle fee in `replay.run()`. Il default riproduce byte per byte la traccia ER05-C
  pubblicata (`461cee69…` / `1a38781e…`), verificato prima di questo protocollo.
- **Operazioni escluse.** Nessuna acquisizione live, nessun ordine reale.

## Parte A — replay a maker fee zero

- **Esecuzione.** Stesso input (D1.4B-6), stessa qualification, cadenza, latenze, capitale, QuoteConfig,
  InventoryConfig e Risk di ER05-C. Unica differenza: `maker_rate = 0` (taker invariato a 0.002, inutilizzato dal
  path maker). Il programma è rieseguito per intero: riserve, capacità finanziabili, quantità e ordini successivi
  possono divergere.
- **Separazione dei run.** Il replay originale (maker .001) resta quello pubblicato. Il run a fee zero viene eseguito
  in due processi (PYTHONHASHSEED 0 e 12345) e deve essere byte-identico.
- **Confronto esatto.**
  - Equity a mid finale e massimo drawdown.
  - P&L realizzato e non realizzato; fee.
  - Inventario e cash finali.
  - Fill per lato, quantità e notional; turnover; cicli BUY → SELL → BUY.
  - Ordini, REPLACE e CANCEL.
  - Primo ciclo di divergenza delle azioni e dei fill.
  - Arrivi incrociati e fill su ordini incrociati.

  Questi ultimi sono riportati separatamente e **non** presentati come esecuzioni valide MEXC.

## Parte B — Projected Inventory Risk

**Stato pre-trade al ciclo k.**

- Saldi e ordini attivi dopo il feedback del ciclo k−1. Fra due feedback non cambia nulla.
- Mark m_k = mid del MarketState a D_k.
- Nuovi BUY del batch = PLACE BID preparati al ciclo k.

**Scenario prudenziale.** Tutti i BUY eseguibili vengono riempiti al proprio prezzo limite e nessun SELL viene
eseguito. I BUY eseguibili comprendono:

- residui parziali;
- ordini in attesa d'arrivo;
- ordini `cancel_pending`;
- BID per cui il ciclo k stesso emette CANCEL/REPLACE, che restano eseguibili fino al cancel effettivo e non sono mai
  rimossi in anticipo.

Formule, con f = maker fee (le riserve sono già dentro Q):

```
B* = B + Σ remaining(BID attivi) [+ Σ qty(nuovi BID)]
Q* = Q − Σ remaining·price·(1+f) [− Σ qty·price·(1+f) dei nuovi]
R  = B*·m / (B*·m + Q*)
```

È la stessa definizione di `calculate_base_ratio` e della regola Risk.

| Livello | Definizione | Prevenibile da un controllo pre-trade? |
|---|---|---|
| R0 | Rapporto attuale, quello che oggi vedono Quote Engine e Risk | — |
| R1 | Con i soli BID già attivi, inclusi cancel-pending | No: si riduce solo con cancel effettivi, non istantanei |
| R2 | R1 più i nuovi BID del batch | Sì: un controllo pre-trade può limitare la parte R2 − R1 |

**Limiti esistenti, invariati.**

- `InventoryConfig.max_base_ratio` = 0.9 (strategico).
- Risk `hard_max_base_ratio` = 0.95.
- Risk `max_base_notional` = 900 USDT.

**Esiti da riportare.**

- Primo ciclo in cui R2 supera ciascun limite (primo superamento potenziale).
- Primo ciclo in cui R1 lo supera (non prevenibile pre-trade).
- Primo superamento realizzato nella traccia, cioè il rapporto dopo il feedback.

Tutto calcolato su ER05-C (fee .001) e, per robustezza, sul run a fee zero.

**Proposta minima.** Un vincolo pre-trade proiettato sui soli nuovi PLACE BID: room = notional massimo tale che
R2 ≤ limite, con valore dei nuovi BID al mark e prezzo prudenziale minimo del batch.

- I nuovi BID vengono ridotti o rimossi, a partire dal più lontano dal touch, finché room è rispettato, con quantità a
  griglia e minimi venue.
- KEEP e CANCEL non vengono toccati.
- Se R1 ≥ limite: room = 0 e flag `NON_PREVENTABLE_RESTING_EXPOSURE`. Nessuna cancellazione immediata finta.

La proposta è un'implementazione di riferimento con test di accettazione nel package di ricerca. Viene valutata
staticamente sulla timeline ER05-C, senza rieseguire un counterfactual che richiederebbe di modificare il percorso
produttivo. Integrarla in un owner richiede autorizzazione separata.
