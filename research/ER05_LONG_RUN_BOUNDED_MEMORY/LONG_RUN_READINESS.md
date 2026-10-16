# LONG_RUN_READINESS — verdetto

## Verdetto: `LONG_RUN_OFFLINE_QUALIFIED`

Riguarda il percorso v4 + V3 (checkpoint v4, diagnostica V3, fix G3 integrato) nei workload dichiarati, offline. **Non** vale come idoneità a sessioni live lunghe: vedi sotto.

**Decisioni implementate:** D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4, D-LR-5, D-LR-6, D-LR-8.

**Blocker chiusi dalla riqualificazione temporizzata** (`TIMED_REQUALIFICATION.md`, `results/PHASE_T_SUMMARY.json`, nessun criterio fallito):

| Blocker precedente | Chiusura |
|---|---|
| Deadline temporizzate non riqualificate in v4 + V3 | Fixture nativa G3 in v4 + V3, flat/churn/fills fino a 1800 aperture. Valori peggiori: D→route 31,4 ms (budget 65), D→feedback 31,6 ms (120), D→completamento 40,7 ms (120). 0 violazioni e 0 slot saltati, anche con la CPU dell'host al 58 % |
| Gradino di latenza non attribuito | soak da 100 000 cicli ripetuto con campionatore: il gradino coincide con attività concorrente (ChatGPT, Snipping Tool, CPU host +1,4 punti) e rientra; prime contro ultime finestre p99 +1,2 % |
| Tempo di halt O(storia) | resta tale, ma è **limitato** per le sessioni temporizzate: ~2,1 s a 1800 cicli, perché la Q0 limita la sessione. Il restart dal seal richiede 72–91 ms |

**Prove riassunte:**
- **Fail-closed:** guasti di route, feedback e completamento, ritardo e scadenza Q0: quarantena o stop identici fra v3 e v4, successore rifiutato.
- **Pending-CANCEL (G3):** 469 cicli ristretti con 0 PLACE e 451 conferme, identici.
- **Halt sigillato e restart:** verificati, inclusa la verifica offline completa.
- **Crash:** 8/8 tagli coerenti, con witness identici fra v3 e v4.
- **Equivalenza:**
  - 10/10 gemelli temporizzati EQUIVALENT;
  - 8/8 scenari identici all'archivio G3;
  - suite completa 3850 test, solo gli 8 problemi noti di pin OS;
  - 28/28 traiettorie, 42/42 scenari legacy.
- **Memoria** (`PERFORMANCE_RESULTS.md`): RSS temporizzata +2–3 MiB su 1800 cicli in v4 (+10–19 MiB in v3); soak da 100 000 cicli +4,8 MiB, al massimo 6 ordini residenti, 0 trade ID, heap Python piatto.

## Condizioni e limiti

1. **Profilo FWD_L_SAFETY_V1.** Fissa `checkpoint_version` 3: il suo validatore rifiuta il piano v4, e questo lavoro non lo ha modificato. Per usare v4 + V3 in un trial FWD-L serve una tua approvazione esplicita di un profilo che ammetta solo quelle due chiavi di storage.
2. **D-LR-8.** La riesecuzione delle transizioni di una sessione sigillata è una verifica **offline** (`verify_halted_session_offline`), obbligatoria prima di dichiarare la validità economica.
3. **Fixture accelerate e input costruiti:** nessuna sessione in tempo reale, nessuna cattura live, nessuna chiusura pubblica reale.
4. **L3/L4 economici** non eseguiti.
5. **Halt O(storia):** ~3,1 ms per ciclo. Diventerebbe rilevante solo con sessioni più lunghe di una Q0, cioè con il rinnovo Clock.

## Idoneità a sessioni live lunghe

**No.** Il rinnovo multi-epoch del Clock **non è qualificato** e resta un prerequisito indipendente (`CLOCK_RENEWAL_DEPENDENCY.md`): una sessione temporizzata non può superare una singola Q0. Questo lavoro non autorizza sessioni live, catture o ordini reali, e non è stato fatto nessun merge su master.

## Uso oggi

- **Opt-in dal runner:** `checkpoint_version: 4`, `incremental_recovery: true`, `execution_diagnostics: "V3"`. Fuori dal profilo FWD_L_SAFETY_V1, che resta a v3.
- I default (v2 + V2) e i piani esistenti (FWD_L_SAFETY_V1, E3B-4) sono invariati.
- **D-LR-5:** in v4, `RiskInputs.recent_reject_timestamps_ms` contiene solo i reject degli ultimi max(5 s, finestra Risk) più un ciclo di margine (deviazione E2). `RiskDecision` e piano OMS sono identici.
- **Journal:** una sessione v4 crea un journal schema 3. I journal schema 2 delle campagne precedenti si verificano con il commit `cbf000e`.
