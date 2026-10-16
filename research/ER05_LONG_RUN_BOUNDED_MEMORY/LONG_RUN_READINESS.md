# LONG_RUN_READINESS — verdetto

## Verdetto: `IMPLEMENTED_NOT_QUALIFIED`

Le decisioni approvate (D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4) sono implementate e qualificate sull'equivalenza: suite completa, 28 traiettorie, 42 scenari legacy, crash, mutazioni, traiettorie casuali (`EQUIVALENCE_RESULTS.md`).

Il soak da 100 000 cicli mostra che la proprietà architetturale richiesta vale per ordini, fill, audit, Paper, evidenza, riconciliazione, GC e restart:

| Grandezza | Baseline v3 (Fase A) | v4, dopo 100 000 cicli |
|---|---|---|
| Oggetti vivi | 2,6 M già a 9000 cicli | ~0,29 M |
| Pausa gen2 massima | ~700 ms | 37,5 ms |
| Picco del restart | 4,1 GiB già a 9000 cicli | 158 MiB |
| Loop p99 | 928 ms già a 9000 cicli | 28,9 ms |

**Resta però un residuo lineare O(reject).** Gli ordini REJECTED restano in RAM e il percorso Risk dei reject li scorre a ogni ciclo, perché D-LR-5 non è approvata. Su un workload denso di reject (13 635 in 100 000 cicli) questo produce:

| Effetto | Misura |
|---|---|
| Latenza ordinaria | p50 +50 %, p99 +33 % fra le finestre iniziali e finali (criterio ≤ 20 % non rispettato) |
| RSS | +54 MiB in 100 000 cicli |

Per questo non dichiaro `BOUNDED_MEMORY_QUALIFIED` né `LONG_RUN_OFFLINE_QUALIFIED`.

## Cosa manca, in ordine

1. **Decisione D-LR-5** (finestra dei timestamp di reject: `RiskDecision` identica, `RiskInputs` diversi, già caratterizzata in `test_long_run_characterization`). Con D-LR-5 gli ordini REJECTED potrebbero lasciare la RAM come gli altri.

   Senza D-LR-5, l'alternativa ammessa è dichiarare il residuo e limitare la durata delle sessioni in base al tasso di reject atteso. Indicativamente: ~2,9 ms per ciclo con 7000 reject in RAM, ~5,4 ms con 13 600.
2. **Rifare il soak** con lo stesso protocollo dopo D-LR-5, e confrontare le finestre iniziali e finali.
3. **D-LR-6** (trade ID in Paper): non misurato da questo workload, che ha ≤ 2 trade per ciclo. Su dati live, con molti trade per ciclo, `_seen_trade_ids` cresce: va misurato prima di una sessione lunga su feed reale.
4. **Deadline temporizzate.** Route ≤ 65 ms e feedback ≤ 120 ms vanno riqualificate con le fixture temporizzate native in v4 + V3. I loop accelerati qui non le provano.
5. **D-LR-7 (GC)**: con il v4 le pause gen2 restano ≤ 37,5 ms in 100 000 cicli. La mitigazione non sembra più necessaria, ma va rivalutata dopo D-LR-5.
6. **D-LR-8 (segmenti)**: il tempo di restart resta O(storia), ~3,4 ms per ciclo: 344 s a 100 000 cicli. Per sessioni di giorni il restart dura minuti. Il picco di memoria invece è limitato.

## Prerequisito separato: idoneità a sessioni live lunghe

**No**, indipendentemente da questo lavoro. Il rinnovo del Clock (Q0→Q1…) non esiste (`CLOCK_RENEWAL_DEPENDENCY.md`): una sessione temporizzata non può durare oltre una singola Q0. Questo task non autorizza sessioni live, catture o ordini reali.

## Per l'uso offline e Paper, oggi

- Il checkpoint v4 + diagnostica V3 è disponibile opt-in (runner: `checkpoint_version: 4`, `incremental_recovery: true`, `execution_diagnostics: "V3"`). I default restano v2 + V2 e i piani esistenti (FWD_L_SAFETY_V1, E3B-4) sono invariati.
- Per un trial finito come quello da 1800 cicli il residuo dei reject è trascurabile: anche i 13 635 reject del soak costano ~5 ms per ciclo.
- Anche D-LR-1a da sola, che non cambia contratti, abbassa il p99 v3 da 928 a 98,5 ms a 9000 cicli `combined`.
