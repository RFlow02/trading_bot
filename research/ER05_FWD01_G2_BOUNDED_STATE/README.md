# ER05-FWD-01 G2 — Stato live limitato e checkpoint v3

## Verdetto: **G2_QUALIFIED**

Vale per il workload di accettazione dichiarato: long_2000 esteso a 9 000 cicli, più `timed_churn` fino al limite di 495 cicli del
fixture. Non autorizza alcuna sessione live.

| Target | Risultato |
|---|---|
| p99 del blocco del loop ≤ 250 ms | **12,8 ms** su 9 000 cicli; massimo 196 ms, una pausa del GC |
| Finestra finale contro iniziale ≤ +20% | **−32%** p50 e **−35%** p99 (nessuna crescita); baseline +696% già a 1 000 cicli |
| Safety, durability, restart | Equivalenza differenziale a ogni ciclo con il verdetto completo originale: 0 discrepanze. Restore completo = live. Mutazioni e crash rilevati |
| Output economici | Percorso v2 byte-identico alla baseline; v3 identico su tutti i witness economici |
| Strategia, Risk, matching, latenze, Accounting | Invariati |

9 000 cicli richiedono 107 s, contro i 3 670 s che la baseline impiegava per 2 000 cicli.

## Documenti

1. [G2_PROFILING_REPORT.md](G2_PROFILING_REPORT.md): Fase 0, hotspot e crescita.
2. [G2_ARCHITECTURE.md](G2_ARCHITECTURE.md): indici, checkpoint v3, ritiro, accumulatori, autorità del journal.
3. [G2_IMPLEMENTATION_REPORT.md](G2_IMPLEMENTATION_REPORT.md): file, motivazioni, invarianti, test.
4. [G2_EQUIVALENCE_REPORT.md](G2_EQUIVALENCE_REPORT.md): differenziali, mutazioni, crash, suite.
5. [G2_PERFORMANCE_RESULTS.md](G2_PERFORMANCE_RESULTS.md): benchmark e GC.
6. [G2_REMAINING_RISKS.md](G2_REMAINING_RISKS.md): rischi residui e decisioni aperte.

Riassunti in `results/`. L'evidenza grezza è in `stark_evidence/g2_bounded_state_20261015/`, fuori dal repository.

## Come si usa

Il v3 è **opt-in**:

```python
RecoveryCoordinator().initialize_fresh_session(..., incremental_recovery=True, checkpoint_version=3)
```

Il default resta v2. Non c'è alcuna migrazione e i journal v1/v2 si leggono come prima.

## Decisione presa dall'utente

**D1.** Il Risk riceve il sottoinsieme indicizzato dell'audit, cioè l'ultimo CANCEL degli ordini con cancel pendente, invece
dell'audit completo, e torna all'audit completo quando l'indice non può provare l'equivalenza. I `RiskInputs` e le `RiskDecision`
restano byte-identici. Autorizzata il 2026-10-15.

## Aperti, non risolti da G2

Dettaglio in [G2_REMAINING_RISKS.md](G2_REMAINING_RISKS.md).

- **Pause GC gen2**: crescono di circa 23 ms ogni 1 000 cicli e oltre circa 11 000 cicli supererebbero i 250 ms. Possibile
  `gc.freeze()` nel runner, da decidere.
- **Diagnostica del trial live**: per contratto dello schema d'evidenza calcola ancora il digest di tutti gli ordini Paper a ogni
  ciclo. Uno schema v2 incrementale richiede una decisione.
- **Reject nel profilo maker-only**: la crescita O(#reject) non è ancora misurata. Troncare la sequenza richiede una decisione.
- **G3, G4, G8, policy Health e Q0**: invariati da FWD-01.

## Idoneità

G2 non blocca più G3, G4 e G8: piano E3B-4, decisione sui timeout, riqualificazione offline. Il passo successivo naturale è
riqualificare offline il piano E3B-4 con `checkpoint_version=3`. Nessuna sessione live è autorizzata da questo lavoro.
