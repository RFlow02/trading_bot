# Audit strutturale e correzioni — branch di revisione

Baseline feature `4fd2048` (`fc8cb06` implementazione; successivo commit conserva
i dataset raw). Revisione `review/hyperliquid-pair-selection-v2-v1`, distinta
dalla feature e da master. Audit svolto dallo stesso agente: non viene presentato
come review indipendente di un altro autore. Nessun ordine o endpoint privato.

## Finding confermati

| ID | Gravità | Difetto feature | Impatto / evidenza | Fix in review |
|---|---|---|---|---|
| HLV2-R01 | HIGH | Il primo batch trades include storia pre-window, trattata come corruzione | Tre finestre pubbliche tutte UNAVAILABLE; trade iniziali fino a101697ms prima della ricezione. Blocca l'acquisizione V2 reale | Raw conservato, ID/termini verificati e deduplicati; solo trade con source time prima dell'inizio fisso esclusi dalla popolazione proxy. Nessun recupero inventato |
| HLV2-R02 | HIGH | Coverage usa solo receive age, checkpoint usa anche source age | Dato vecchio5s alla ricezione con limite8s:8/90 coverage anziché3/90. Può far superare impropriamente80% | Expiry HL `receipt_monotonic + limit − age_at_receipt`; stessa scadenza nel campionamento e nell'integrazione. Default MEXC invariato |
| HLV2-R03 | MEDIUM | Scenario economico verifica per_pair_quote, ma il Portfolio può assegnare meno | Budget nominale1000 PASS; effettivo100 non finanzia10bande dopo fee/lot. Risk conserva il veto di esecuzione, ma qualifica economica fuorviante | Ricontrollo dopo allocazione sul budget esatto e su candele correnti; solo veto aggiuntivo, capitale rifiutato torna idle |
| HLV2-R04 | MEDIUM | Limiti/RSS acquisizione non coprono aggregazione offline | Più finestre/griglie possono moltiplicare oggetti e serializzazione oltre il budget del singolo recorder | Preflight <=200000eventi campagna, byte artifact128MiB default, misura RSS durante builder e griglie, conteggio JSON streaming, niente doppio grafo conservato per Paper |
| HLV2-R05 | MEDIUM | Età evidenza valutata al receive time, non al processing time | Evidenza può scadere mentre il frame è in coda; Risk operativo resta separato | Veto con processing_wall_ms; test alla soglia90/101ms con validità100ms |
| HLV2-R06 | LOW | CLI storica accetta config/budget poi ignora l'argomento | L'operatore può credere di aver cambiato capitale o numero candidati | Config/budget eventualmente forniti devono coincidere con il piano; errore prima di Paper/output |
| HLV2-R07 | HIGH | Receipt nativa legata a codice/selector/Risk, senza bind del nuovo profilo Research/costi | Un piano può cambiare freshness/banda o costi mantenendo la stessa release receipt. Non prova idoneità dei parametri nuovi | Digest separato del profilo V2: freshness/campionamento/depth, economia, selector, fee e U1. Mismatch/missing chiude la shortlist prima del Registry |

Nessun CRITICAL confermato nel perimetro osservato. Questo non certifica assenza
di ulteriori difetti. R04 è un rischio di esaurimento confermato strutturalmente
e coperto da fault injection; non è stata provocata un'OOM reale.

## File, linee, riproducibilità

- R01: `research/research_files/hyperliquid_v2_channels.py:81–89`, builder:67,
  runner `_window`. Test `test_pre_window_trade_snapshot_is_not_a_current_fill_proxy`
  e `test_delayed_trade_within_window_is_still_invalid_not_silently_removed`.
  Un trade in-window arrivato oltre limite resta invalidante. I capture precedenti
  incompleti non vengono riqualificati retroattivamente.
- R02: `research/research_files/hyperliquid_v2_channels.py:28`,
  `research/research_files/research_evidence.py:295` e `hyperliquid_v2_evidence.py`
  callback. `test_source_age_is_not_reset_to_zero_at_local_receipt` ricostruisce
  realmente journal/checkpoint/seal e verifica esattamente3/90.
- R03: `pair_selection/selector_files/hyperliquid_v2_selection.py:28`,
  `orchestration/hyperliquid_v2_campaign.py:34`, hook condiviso
  `orchestration/hyperliquid_campaign.py:103/136`. Test
  `test_economic_and_admission_checks_use_actual_allocated_capital`.
- R04: `hyperliquid_v2_plan.py:70`, `hyperliquid_v2_resources.py:24/28`,
  `hyperliquid_v2_evidence.py:121`, `run_hyperliquid_v2.run_paper`.
  `test_offline_resource_guards_aggregate_events_bytes_and_rss` inietta saturazione.
- R05: `orchestration/hyperliquid_v2_campaign.py:25`, test
  `test_processing_time_cannot_admit_evidence_that_expired_in_queue`.
- R06: `research/run_hyperliquid_paper.py:130`, test
  `test_primary_cli_refuses_conflicting_legacy_config_before_paper`.
- R07: `hyperliquid_v2_selection.qualification_profile`,
  `hyperliquid_v2_campaign.select`; test
  `test_unqualified_research_cost_profile_never_enters_registry` e
  `test_research_freshness_depth_and_cost_changes_invalidate_semantic_profile`.
  Sonda esterna red: ranking restava `['@1']` con receipt di altro profilo;
  green:ranking vuoto. I budget risorse restano indipendenti dal profilo semantico;
  classificazioni e ipotesi sono claim del piano, da giustificare separatamente.

Le linee identificano lo stato review e possono essere verificate nel commit;
le sonde red contengono anche source manifest della feature. R01–R03 sono stati
riprodotti prima delle correzioni:2fallimenti assertivi +1errore source-clock,
poi3/3green sugli stessi input. R04–R06 hanno test di regressione/iniezione
deterministici; non viene attribuito loro un run red antecedente inesistente.

## Invarianti riesaminate

Un solo OMS nativo per sessione/coppia; nessun secondo motore esecutivo o percorso
live. Registry/Portfolio/Risk/OMS mantengono tutti i gate. Il nuovo hook aggiunge
soltanto veto; il comportamento legacy di default resta invariato. Allocazione
e idle si riconciliano, ordini restano persistenti, nessuna rotazione/auto-liquidazione.
Contabilità nel token ricevuto e fee4bps non cambiano. Quote Engine/U1, Pine KAMA,
MEXC/CCXT e gestione Recovery non vengono riscritti.

La Shadow non diventa un token di autorizzazione: all'ingresso Paper viene
ricostruita l'intera evidenza da raw sigillato, confrontato il digest decisione,
controllati origine, piano, sorgenti, config e identità della discovery corrente.
La shortlist è congelata. Zero qualificati V2 significa zero Paper, senza V1.

## Limiti e accettazione

RSS è un soft stop monitorato, non un limite OS: la singola allocazione/parsing
può superare temporaneamente il valore; wire/record e conteggi restano limitati.
Digest e file locali non attestano autenticità o tempo fidato. I regimi UTC non
dimostrano condizioni economiche diverse. Ipotesi e classificazioni richiedono
fonti e decisioni umane, e default UNKNOWN resta rifiutato.

La verifica richiesta prima del merge è:9test review +15feature, tutte4512legacy
con lo stesso esito; FULL congelata, nuova prova pubblica con capture completi,
replay V2 deterministico, zero promozioni esplorative. Il superamento non equivale
a qualifica di una campagna reale lunga né a edge economico. I risultati effettivi
sono in TEST_EVIDENCE e nei manifest pubblicati, senza inferire metriche mancanti.
