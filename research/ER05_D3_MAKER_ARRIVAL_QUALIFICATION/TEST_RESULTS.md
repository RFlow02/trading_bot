# ER05-D3 — Test e regressioni prima e dopo ciascuna fase

Runtime pinned Python 3.14.7/SQLite 3.54.0, `-B -s`, `PYTHONUTF8=1`, `PYTHONDONTWRITEBYTECODE=1`, pytest
`-p no:cacheprovider`. Nessun test live. Il runner `run_tests.py` è quello del working tree, inclusa la modifica utente
preesistente non committata. Log completi in `results/logs/`.

## Suite completa (`run_tests.py`)

| Momento | Test | Esito | Negativi | Confronto |
|---|---:|---|---|---|
| Baseline `389e8fc` (ER05-D2) | 3449 | 6 FAIL, 6 ERROR | 8 storici + 4 frozen D2 | `full_baseline_389e8fc_seed0.log` |
| Dopo Fase A | 3449 | 2 FAIL, 6 ERROR | 8 storici | 4 risolti, 0 nuovi, traceback identici |
| Dopo Fase B | 3449 | 2 FAIL, 6 ERROR | 8 storici | 4 risolti, 0 nuovi, traceback identici |
| Finale, con i 18 test D3 nel runner | 3467 | 2 FAIL, 6 ERROR | 8 storici | 4 risolti, 0 nuovi, traceback identici |

Ogni confronto è fatto per nome, tipo e **intero traceback**, sia contro la baseline 389e8fc sia contro il log
storico B3 (`fdeb95c0…`): `results/SUITE_COMPARISON.json`. Gli 8 negativi storici falliscono per
`environment differs from frozen pin`; due test aspettano `implementation hash` o `single-attempt`. Non sono stati
toccati né i pin né l'ambiente. **La suite globale non è verde.**

## Regressioni pytest (OMS, Integration, Accounting, Risk, Paper, Quote, Recovery, ER05-B/C/D1/D2/D3)

| Momento | Esito | Nota |
|---|---|---|
| Fase A | 1907 passed, 1 failed, 4594 subtest | La failure è `test_runtime_attestation::test_observation_reports_the_library_actually_loaded` |
| Fase B (con i test D3) | 1919 passed, 1 failed, 4609 subtest | Stessa failure |
| Stesso comando sulla baseline pulita `389e8fc` | Stessa failure di attestazione, più i 4 frozen D2 (uno come subtest) | Copia estratta in una cartella temporanea: i test ER05-C non trovano la cattura per percorso relativo (FileNotFoundError), effetto della copia e non del codice |

La failure di attestazione (`RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME`) è preesistente e riguarda solo la sessione pytest
combinata. Il test passa da solo e nel runner ufficiale. La Recovery è eseguita integralmente anche dalla suite
completa.

## Test mirati, due processi

`focused_final_seed0.log` e `focused_final_seed12345.log`: **62 passed, 23 subtest** in entrambi.

- **ER05-D3: 18 test.**
  - `test_phase_a.py` (6): firme senza opt-out; guardia sempre attiva con e senza Risk; entry point storico
    esplicito; delegate Recovery protetto e nessun riferimento operativo; forma dello snapshot e letture 1/2; seconda
    lettura incoerente rifiutata senza effetti.
  - `test_maker_arrival.py` (12): policy esplicita e validata; maker valido accettato (BUY/SELL, entrambe le policy);
    incrociato e locked rifiutati prima di ogni fill (BUY/SELL); modalità storica invariata; timestamp uguali e race;
    top assente, stale e ambiguo; livello opposto più recente; invarianti REJECTED; lifecycle del reject con riserve,
    Accounting, audit, Risk e cooldown; REJECT_BURST; guardia attiva in maker-only; KEEP, CANCEL, partial e cancel
    race identici alla modalità storica.
- **ER05-D2: 15 test.** Uno adattato, vedi `PHASE_A_FROZEN_FIXES.md`.
- **ER05-D1: 13 test.** Invariati.
- **ER05-C: 12 test.** Invariati.
- **I 4 test frozen.**

## Replay e determinismo

| Verifica | Esito |
|---|---|
| Programmi protetti ER05-D2, fee .001 e 0, dopo Fase A | `TRACE.json`, `TRACE.md`, `COMPARISON.json` e `PROJECTED_TRACE.json` byte-identici agli SHA canonici pubblicati da D2 |
| Gli stessi, dopo Fase B | Byte-identici |
| Baseline ER05-C/D1 senza guardia | Riprodotte byte per byte dopo entrambe le fasi (`baseline_reproduced`) |
| Replay maker-only fee 0 e .001, seed 0 e 12345 | 348 cicli, nessuno stop; tutti e 7 gli output byte-identici tra processi |
| D2 riprodotto dentro ogni run maker-only | Sì, asserito prima del confronto |

Dettaglio e SHA in `results/DETERMINISM.json`.

## Sviluppo, correzioni e prove preliminari

- **Primo run dei test maker-only.** Un'asserzione nuova leggeva l'audit con il campo sbagliato (`response` invece
  di `execution_response`). È stata corretta nel test; il comportamento verificato era già corretto.
- **Riga rimossa.** Una seconda asserzione aggiunta durante la correzione (`order_state` dell'entry di risposta) è
  stata tolta: quell'entry non porta lo stato, che è verificato sull'OrderStore.
- **Terminazioni di riga.** Il primo salvataggio di `replay.py` era in CRLF; è stato riportato a LF come nell'HEAD
  prima di qualsiasi run. Tutti i risultati sopra sono della versione finale.
- **Evidenze verbatim.** Log e patch in `results/` conservano i byte originali, compresi spazi finali di righe di
  contesto o output dei runner. `.gitattributes` li dichiara `-whitespace`; codice e documenti superano
  `git diff --check`.
