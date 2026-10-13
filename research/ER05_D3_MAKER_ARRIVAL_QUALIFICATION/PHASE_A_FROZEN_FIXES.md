# ER05-D3 Fase A — Esito dei quattro fix frozen

Baseline: commit `389e8fc7` (ER05-D2). Suite completa sulla baseline: 3449 test, 6 FAIL e 6 ERROR. Sono gli 8
negativi storici più i 4 FAIL frozen introdotti da ER05-D2. Dopo la Fase A: 3449 test, 2 FAIL e 6 ERROR. I 4 FAIL
frozen sono risolti, non ci sono nuovi negativi e gli 8 storici hanno traceback completo identico.

Nessuno dei quattro test è stato modificato, saltato o indebolito. Non si usano mock, manipolazioni di
`inspect.signature` o percorsi diversi sotto pytest: le firme sono quelle reali delle funzioni.

## Causa comune e scelta

ER05-D2 aveva aggiunto `projected_inventory_guard: bool = True` alle firme pubbliche di `run_paper_decision_cycle` e
`run_paper_closed_loop_step`, come opt-out per riprodurre i replay storici. È un parametro pubblico che disattiva una
protezione. Tre contratti frozen vietano proprio questa forma: l'ultimo parametro pubblico deve restare
`health_inputs`, e il wrapper supervisionato Recovery deve esporre lo stesso insieme di argomenti del delegate, meno
hook, clock e Health.

La correzione elimina l'opt-out dalla superficie pubblica invece di nasconderlo.

- **Entry point pubblici.** `run_paper_decision_cycle` e `run_paper_closed_loop_step` hanno di nuovo la firma frozen
  e delegano a un'implementazione privata con `projected_inventory_guard=True` fisso. La guardia non è più un
  default: non esiste un modo di disattivarla da questi entry point, né da Simulation, FreshSession o Recovery.
- **Implementazione privata.** `_run_paper_decision_cycle` e `_run_paper_closed_loop_step` richiedono il flag
  keyword-only obbligatorio, senza default. Il percorso protetto continua a chiamare `run_paper_decision_cycle` per
  nome di modulo, così la strumentazione del benchmark Recovery (`closed.run_paper_decision_cycle`) resta valida.
- **Riproduzione storica esplicita.** `run_historical_unguarded_paper_closed_loop_step(**arguments)` è l'unico
  ingresso senza guardia. È documentato come research-only e lo usa solo `replay.run(projected_inventory_guard=False)`
  per riprodurre ER05-C/D1. Un test verifica che nessun package operativo lo citi e che il delegate di Recovery sia
  l'entry point protetto.

## Esito nominativo

| Test frozen | Prima (389e8fc) | Dopo | Come |
|---|---|---|---|
| `test_capital_snapshot_is_built_exactly_once_per_cycle` (A1) | FAIL: il builder riceveva anche `active_orders=()` | PASS | Vedi sotto |
| `test_paper_public_signatures_add_only_trailing_optional_risk_parameters` (A2) | FAIL: ultimo parametro `projected_inventory_guard` | PASS | Firma pubblica frozen; nessun opt-out pubblico |
| `FeedbackBatchJournalTests.test_feedback_hook_is_optional_final_parameter_on_both_integration_boundaries` (A3) | FAIL: stesso motivo sul closed loop | PASS | Ordine e semantica di `before_apply_feedback`, `feedback_clock`, `health_inputs` invariati |
| `RecoveryCoordinatorTests.test_supervised_signature_intentionally_omits_delegate_journal_hook` (A4) | FAIL: il delegate esponeva un argomento in più | PASS | Il delegate non espone più la disattivazione; il wrapper supervisionato riceve sempre la guardia |

**A1 — forma della chiamata allo snapshot.**

- **Percorso Risk (operativo).** Invariato: una sola lettura `active_orders`, passata al builder con
  `active_orders=`. Era già così prima di ER05-D2 e il test frozen non lo vincola. La stessa tupla alimenta capitale,
  Risk, diff OMS e guardia.
- **Percorso legacy senza Risk.** Il builder torna a essere chiamato con i tre argomenti posizionali frozen e fa la
  propria lettura. La guardia legge la tupla una seconda volta, subito dopo.
  - Il conteggio coincide con il percorso legacy pre-D2: lettura del builder più lettura del diff OMS. La lettura OMS
    è sostituita da quella della guardia, quindi non c'è una terza lettura.
  - La seconda lettura è controllata. `_require_snapshot_tuple` ricalcola il saldo disponibile dalla tupla della
    guardia con `calculate_available_balance` e lo confronta esattamente con il budget dello snapshot.
  - Una differenza alza `ValueError` prima di quote, ID, audit e Paper. Il test
    `test_incoherent_second_read_refused_before_quote_oms_or_paper_effects` lo verifica.
  - Nel percorso OMS restano anche i controlli D2 sulla coerenza fra contesto proiettato e budget disponibile.

## Conflitto residuo documentato

Un solo test nuovo di ER05-D2 (non frozen) codificava la forma rimossa:
`test_default_closed_loop_single_snapshot_strategy_and_risk_caps` in
`research/ER05_D2_PROJECTED_INVENTORY_GUARD/test_integration.py`.

- **Firma.** Verificava `parameters['projected_inventory_guard'].default is True`, cioè l'esistenza dell'opt-out
  pubblico che A2–A4 vietano. Ora verifica che il parametro non esista nelle firme pubbliche.
- **Letture.** Verificava una sola lettura `active_orders` anche nel percorso legacy. Ora richiede 1 lettura nel
  percorso Risk e 2 in quello legacy, con le motivazioni sopra.
- **Asserzioni funzionali invariate.** BID tagliati, report di guardia presente, solo BID nel batch.

È l'unico test esistente cambiato. Il cambiamento segue una decisione esplicita del task, la precedenza dei
contratti frozen, non un cambiamento di comportamento non voluto. Il requisito "una sola lettura" di D2 e il
contratto frozen A1 sono incompatibili nel percorso legacy, perché lo snapshot non può esporre la tupla senza
cambiare i suoi quattro campi frozen (`test_snapshot_contains_only_four_typed_views_with_one_symbol`). Si preferisce
la seconda lettura verificata.

## Gate di Fase A

| Criterio | Esito | Evidenza |
|---|---|---|
| Nessuna nuova regressione | PASS | `results/SUITE_COMPARISON.json`: nessun nuovo negativo rispetto alla baseline 389e8fc né al log storico B3 |
| Quattro FAIL ER05-D2 risolti | PASS | Stesso file, `resolved_negatives` |
| Invarianti del Projected Inventory Guard | PASS | 15 test D2, 13 test D1 e 6 test di Fase A; replay protetti byte-identici |
| Replay protetti ER05-D2 invariati | PASS | Fee .001 e 0: `TRACE.json`, `TRACE.md`, `COMPARISON.json` e `PROJECTED_TRACE.json` con gli stessi SHA canonici di `ER05_D2.../results/DETERMINISM.json` |
| Baseline C/D1 senza guardia | PASS | `qualify` ER05-D2 riproduce le tracce archiviate byte per byte (`baseline_reproduced`) |
| Baseline verificabile prima del PaperExchange | PASS | Patch e SHA in `results/PHASE_A_STATE.sha256` e `results/phaseA_tracked.patch`; commit separato di Fase A |

La regressione pytest combinata mostra una failure in `test_runtime_attestation::test_observation_reports_the_library_actually_loaded`
(`RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME`). È preesistente: si ripete identica rieseguendo lo stesso comando sulla
baseline pulita 389e8fc estratta altrove. Il test passa da solo e nel runner ufficiale `run_tests.py`. Dipende da un
modulo importato fuori dal runtime nella sessione pytest combinata; non è collegato a questo lavoro.
