# ER05-D2 — Test e confronto delle regressioni

Esecuzione locale offline con Python pinned 3.14.7/SQLite 3.54.0, `-B -s`, PYTHONUTF8=1, PYTHONDONTWRITEBYTECODE=1; pytest senza cache. Nessun test precedente è stato modificato, saltato o indebolito. Il runner run_tests.py è quello del working tree iniziale, inclusa la modifica utente preesistente non committata da questa fase. I test live restano opt-in secondo il runner.

| Verifica finale | Esito | Evidenza |
|---|---|---|
| ER05-D2 (15) + ER05-D1 invariati (13), seed 0 | 28 PASS | results/focused_final_seed0.log |
| Stessi test, processo distinto seed 12345 | 28 PASS | results/focused_final_seed12345.log |
| Regressioni OMS/Integration/Accounting/Risk/Paper/Quote/B/C/D1/D2, seed 0 | 1400 PASS, 2 FAIL; 687 subtests PASS | results/regressions_final_seed0.log e .json |
| Stesse regressioni, processo distinto seed 12345 | 1400 PASS, 2 FAIL; 687 subtests PASS | results/regressions_seed12345.log e .json |
| Suite completa finale | 3449 test, **6 FAIL e 6 ERROR**, 0 skip | results/full_final_seed0.log e .json |
| Baseline storica | 3437 test, 2 FAIL e 6 ERROR | Log B3 richiamato e hash in results/SUITE_COMPARISON.json |
| Otto problemi storici | Nomi, tipo e **intero traceback** identici | results/SUITE_COMPARISON.json, confronto LF senza rimuovere stack frame |
| Replay completo fee .001 e 0, processi seed 0/12345 | 348 cicli ciascuno, no stop, 91 fill unici; canonical trace/comparison/projection byte-identici | results/DETERMINISM.json e fee_*/ |
| Baseline native C/D1 senza guardia | Canonical byte equality in entrambi i processi | baseline_reproduced e SHA in COMPARISON.json |

L'aumento 3437→3449 deriva dai 12 test della TestCase isolata collegata al loader tramite un nuovo import. I tre test supplementari test_adapters.py sono qualificati dal comando pytest mirato; non si modifica il loader per includerli. I conteggi pytest raccolgono anche lo stesso bridge dell'integration package: non vanno sommati come test indipendenti alla suite completa.

## Quattro nuove incompatibilità dimostrate

1. `test_capital_snapshot_is_built_exactly_once_per_cycle`: il mock richiede la chiamata esattamente a tre argomenti; ora anche il ciclo legacy passa `active_orders=...`. La funzione è chiamata una volta e il vero OrderStore è letto una volta nei test nuovi. L'assert originale resta FAIL.
2. `test_paper_public_signatures_add_only_trailing_optional_risk_parameters`: richiede health_inputs come ultimo argomento, dopo il prefisso precedente; il nuovo flag keyword-only viene aggiunto in coda per preservare tutte le vecchie posizioni.
3. `FeedbackBatchJournalTests.test_feedback_hook_is_optional_final_parameter_on_both_integration_boundaries`: medesima aspettativa sul parametro finale del closed loop. Hook e journal non sono modificati; l'assert di firma resta FAIL.
4. `RecoveryCoordinatorTests.test_supervised_signature_intentionally_omits_delegate_journal_hook`: il set degli argomenti Paper contiene ora projected_inventory_guard, mentre il wrapper supervisionato intenzionalmente non espone opt-out. Usa il default protetto; l'uguaglianza frozen dei set resta FAIL.

I primi due sono anche nei log pertinenti; gli ultimi due sono rilevati dalla suite completa Recovery. Sono **regressioni nuove della compatibilità frozen**, spiegate dalle modifiche autorizzate: non vengono ribattezzate come storiche né ignorate perché i test funzionali passano. Richiedono una revisione del contratto accettato prima di dichiarare chiuso il gate globale. Questa fase conserva gli assert.

Gli otto problemi preesistenti falliscono per `environment differs from frozen pin`; due test aspettavano invece `implementation hash` o `single-attempt`. La proposta non modifica quei pin o l'ambiente per ottenere verde. Il confronto non è limitato al messaggio finale: tutti gli stack frame sono identici alla baseline.

## Copertura e limiti

Test nuovi: batch di tre livelli; oracolo enumerativo indipendente; sottoinsiemi/partial BUY e price improvement; fee/ratio/notional/minimi; griglia ed exact roundtrip; partial/pending/cancel corrente; REPLACE due fasi; breach residente e preservazione KEEP/ASK/CANCEL; dati invalidi/mark assente/equity nulla/equality/limiti 0 e 1; mismatch snapshot senza effetti; precedenza funding/veto/cooldown; default realmente attivo con/senza Risk; B riciclo e cancel race riusati; hard ratio Risk e notional nel vero adapter; controesempi D1 invariati.

Il full runner ha eseguito anche gli owner Recovery e i loro test di journal/restore/fresh session. Non aggiungiamo un nuovo schema o una nuova promessa di resume: i source pin storici rimangono invalidi quando il codice cambia. Il guard non certifica queue/arrivo maker, fee reali, L3, dati mancanti o P&L live.

## Sviluppo e correzioni prima della versione finale

Le esecuzioni iniziali evidenziavano ulteriori assert di firme OMS/Risk e del numero di chiamate al funding. Queste superfici sono state corrette nel codice, mantenendo le firme originali e limitando il precheck di funding al BID protetto. I test non sono stati cambiati. Due expected iniziali dei nuovi test erano erronei: l'ordine di ritorno del diff non coincide con l'ordine di allocazione nearest-to-touch; `.01 @ 99` non raggiunge minimum notional 1. Le fixture/expected nuove sono state corrette rispettando tali regole. Il controesempio candidato di negative cash richiede limite invalido >1: con L=1 e input validi la formula stessa preserva il cash. Non si attribuisce alla proposta un falso bug matematico.

I risultati sopra si riferiscono esclusivamente alla versione finale, rieseguita dopo le correzioni. I log preliminari rimangono nell'area di lavoro locale; non sono baseline storiche o risultati finali. Comandi completi in REPRODUCE.md e metadata .json dei processi. Nessuna dichiarazione di suite verde o zero regressioni.
