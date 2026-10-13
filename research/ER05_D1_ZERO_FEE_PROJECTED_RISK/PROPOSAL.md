# ER05-D1 — Proposta di correzione minima: vincolo pre-trade proiettato sui nuovi BID

**Stato: proposta.** Non è integrata in alcun owner produttivo. L'integrazione richiede autorizzazione separata
perché tocca il percorso decisionale frozen.

L'implementazione di riferimento e i test di accettazione sono in questo package (`projected_risk.py`,
`test_projected_risk.py`).

## Problema dimostrato (ER05-C, ripetuto a fee zero)

La protezione attuale lavora sul rapporto **attuale**: `apply_inventory_ratio_limits` azzera i BID solo se il
rapporto di oggi è ≥ `max_base_ratio`. Sotto quella soglia il budget BID è limitato soltanto dalla capacità di cassa
(`ExecutableCapacity`).

Al ciclo 69:

- rapporto 0,80, sotto 0,9: il Quote Engine propone tre BID che usano tutta la cassa residua;
- R2 proiettato (tutti i BID eseguiti, nessun SELL) = 1,00, sopra 0,9, 0,95 e 900 USDT di notional;
- i tre BID vengono collocati; dal ciclo 70 sono esposizione residente (R1 = 1,00);
- al ciclo 72 la policy li cancella, ma due vengono riempiti ai cicli 73–74, prima che il cancel sia effettivo;
- rapporto realizzato 0,91 al ciclo 73 e 1,00 al ciclo 74;
- Risk v1 reagisce solo dopo (DEGRADE al 74), perché valuta l'inventario posseduto, non quello proiettato.

Un controllo pre-trade **poteva** impedire il superamento al ciclo 69. Dal ciclo 70 nessun controllo pre-trade può
farlo: l'esposizione è già nei BID residenti e la loro rimozione dipende da cancel non istantanei.

## Correzione minima proposta

Un vincolo pre-trade, deterministico e puro, applicato **solo ai nuovi PLACE BID** dopo il diff OMS e prima della
preparazione dei comandi. KEEP, CANCEL e REPLACE-cancel restano invariati; la metà PLACE di un REPLACE è un nuovo BID
e viene vincolata.

Input (un solo snapshot coerente di capitale e ordini, come richiede AGENTS.md):

- base e quote totali dell'`AccountingState` (le riserve sono già dentro quote);
- tutti i BID OMS ancora eseguibili, con il residuo `remaining_quantity`: PENDING_NEW, attivi, parziali,
  `cancel_pending`, e quelli che lo stesso batch sta cancellando;
- mark = mid a D, lo stesso della policy e di Risk;
- maker fee del `FeeSchedule`;
- limiti esistenti: `InventoryConfig.max_base_ratio` e, se abilitato, Risk `max_base_notional`. Nessuna soglia nuova.

Regola, in aritmetica razionale esatta:

1. Stato proiettato con tutti i BID eseguibili riempiti al loro prezzo e nessun ASK eseguito:
   `B1 = B + Σr`, `Q1 = Q − Σ r·p·(1+f)`.
2. Se `B1·m / (B1·m + Q1) ≥ L` oppure `B1·m ≥ max_base_notional`: nessun nuovo BID, flag
   `NON_PREVENTABLE_RESTING_EXPOSURE` per audit e Risk. Nessuna cancellazione finta, nessuna modifica degli ordini
   esistenti.
3. Altrimenti, nuovi BID dal più vicino al touch. Per ciascuno, quantità massima in forma chiusa:
   `q ≤ (L·T − V) / (m·(1−L) + p·L·(1+f))`, con V, T aggiornati dopo i BID già ammessi, e
   `q ≤ max_base_notional/m − B_proiettato`. La quantità viene arrotondata per difetto alla griglia
   (`amount_step`). Se scende sotto `minimum_amount` o `minimum_order_notional`, il BID viene scartato.

Proprietà verificate:

- R2 ≤ L in modo esatto al mark della decisione, ed è massimale entro un passo di griglia;
- nessun effetto sugli ASK, sui KEEP e sui CANCEL;
- a fee più alta corrisponde meno spazio.

Sulla timeline ER05-C interviene solo ai cicli 69 e 79, su 348:

| Ciclo | Esito | R2 risultante |
|---|---|---|
| 69 | BID 2541.64 invariato; 2541.59 ridotto a 0,01268; 2541.54 eliminato | 0,9000 |
| 79 | BID 2541.88 invariato; 2541.87 ridotto a 0,03175; 2541.86 eliminato | 0,9000 |

Lo stesso accade con la traccia a fee zero.

**Dove integrarlo (da autorizzare).** Nel ciclo decisionale integrato (`run_paper_decision_cycle`), sulle PlannedAction
PLACE BID prima di `prepare` e quindi prima del consumo di ID e capitale. In alternativa, come gate pre-route
separato. **Non** nel Quote Engine: ridurre la capacità del book desiderato forzerebbe REPLACE degli ordini residenti
e churn. **Non** in Risk v1, che resta invariato come ultima difesa sull'inventario posseduto.

## Cosa la correzione non può fare

- **Esposizione già residente.** Non impedisce fill su BID già residenti o in cancellazione. Si riduce solo con cancel
  effettivi, che nel modello attuale arrivano ~0,24 s dopo la decisione (~2,5 s di frontiera Paper).
- **Movimento del mark.** Garantisce il limite al mark della decisione. Se il prezzo sale, il valore della base
  esistente aumenta e il rapporto può superare L senza alcun fill. Questo è il ruolo dei limiti Risk sull'inventario
  posseduto.
- **Fill reali.** Non certifica fill reali né riduce l'incertezza FIFO.

## Test di accettazione

Già eseguibili sulla implementazione di riferimento (`test_projected_risk.py`):

| # | Test | Criterio |
|---|---|---|
| A1 | `test_guard_bounds_ratio_exactly_and_is_maximal_on_grid` | R2 ≤ L esatto; un passo in più supera L |
| A2 | `test_resting_and_cancel_pending_bids_are_counted_and_never_removed` | I cancel-pending e quelli in cancellazione riducono lo spazio; non sono mai rimossi |
| A3 | `test_resting_exposure_over_limit_is_flagged_non_preventable_without_fake_cancel` | R1 ≥ L: zero nuovi BID, flag, R1 invariato |
| A4 | `test_higher_fee_reduces_new_bid_room` | Monotonia nelle fee |
| A5 | `test_notional_limit_can_bind_before_ratio` | Il limite notional Risk esistente è rispettato |
| A6 | `test_new_bid_below_minimum_after_trim_is_dropped` | Minimi venue e griglia |
| A7 | `test_projection_uses_partial_remainder_counts_cancelling_bids_and_ignores_asks` | Residui parziali, cancel nello stesso batch, ASK ignorati |
| A8 | `test_first_potential_breach_precedes_realized_breach_and_current_check_is_blind` | Primo superamento potenziale al ciclo 69, realizzato al 73; R0 < 0,9 < R2 al 69 |
| A9 | `test_breach_fills_come_from_bids_placed_at_first_potential_breach` | I fill del superamento provengono dai BID del ciclo 69 |
| A10 | `test_cancel_requested_before_breach_cannot_prevent_fills` | CANCEL richiesto prima dei fill; R1 > 0,9 nei cicli 70–73 |
| A11 | `test_guard_acts_only_on_new_bids_and_bounds_every_preventable_batch` | Interviene solo ai cicli 69/79; R2 con guardia ≤ 0,9 in entrambe le tracce |
| A12 | `test_zero_fee_replay_has_the_same_first_potential_and_realized_breach` | Robustezza al regime di fee |

Dopo un'integrazione autorizzata, da aggiungere:

| # | Criterio |
|---|---|
| P1 | Replay ER05-C rieseguito con la guardia nel percorso: nessun ciclo con R2 > L dove il flag è OK |
| P2 | Rapporto realizzato > L solo se motivato da `NON_PREVENTABLE_RESTING_EXPOSURE` o da movimento del mark, riportato |
| P3 | Nessun cambiamento di KEEP, CANCEL o ASK rispetto alla traccia senza guardia, fino al primo ciclo in cui la guardia agisce |
| P4 | Suite esistente invariata nei suoi esiti; i soli 8 negativi storici |
| P5 | Determinismo cross-process |
