# G2 — Fase 0: audit architetturale e profiling

## Verifiche preliminari

- **Baseline** `837c39e`. Coincide con `origin/master` e con HEAD del checkout principale.
- **Working tree**: le sole modifiche dell'utente (`run_tests.py`, `market_universe_updated.py`, `Claude outputs/`, `ER05_E1_live_01/`)
  non riguardano la recovery e non sono state toccate. Il lavoro si è svolto in un worktree isolato. Un secondo worktree pulito
  (`trading_bot_g2_base`, detached alla baseline) è stato usato per tutte le misure baseline.
- **Strumenti**: `py-spy` e `Hypothesis` non sono installati e non sono stati installati. Si sono usati cProfile e `random` seedato.
- **Contratti di partenza**: suite completa baseline con 3 529 test, di cui 8 fallimenti preesistenti, tutti `environment differs
  from frozen pin` (host OS 26300 contro il pin 26200, già documentato in FWD-01).
  Log: `stark_evidence/g2_bounded_state_20261015/full_suite_baseline.log`.

## Percorsi di dipendenza del ciclo (offline e temporizzato)

```
[timed] _reconciliation_health ── inspect_verified_prefix ── _restore_state(verified previous) ── _state + digest (stato COMPLETO)
                               └─ read_snapshot == _state(live) (COMPLETO) ── reconcile_paper_state (TUTTI gli ordini e TUTTE le risposte Paper)
START  begin_recovery_cycle ── _verified_history (cursore) + set di tutti i cycle_id e record_id
DECIDE run_paper_decision_cycle ── OrderStore.active_orders / rejected_since (scansione di tutti gli ordini)
                                └─ AuditTrail.entries() (copia completa) ── build_risk_inputs (tre cicli Python su tutto l'audit)
ROUTE  OMS ── PaperExchange (indice degli attivi già presente dalla baseline)
FEEDBACK resolve_response_decision_id (audit letto a ritroso) ── Accounting
CHECKPOINT record_state_checkpoint ── _state(live) COMPLETO ── _restore_state: _state(prev) + digest + confronto del prefisso audit
           + _state(proj) + uguaglianza completa ── v2: confronto del prefisso audit + digest COMPLETO ── digest witness COMPLETO
```

## Fonti O(n) verificate

| # | Sorgente sospetta | Verificata? | Sul percorso critico? |
|---|---|---|---|
| 1 | `state_bridge`: serializzazione e hashing della storia completa | Sì | **Dominante** (ciclo 2000: `record_state_checkpoint` 3 400 ms per ciclo profilato; `_state` 1 224 ms; `digest` 1 973 ms) |
| 2 | Riconciliazione per Health | Sì | **Dominante** nei cicli temporizzati, dove fa parte del ciclo (ciclo 2000: 4 643 ms per chiamata profilata; `inspect_verified_prefix` 3 518; `reconcile_paper_state` 612) |
| 3 | `order_store`: scansione di tutti gli ordini | Sì | Minore ma lineare |
| 4 | `audit_trail`: provenance letta a ritroso | Sì | Piccolo per ordini recenti; lineare per ordini rimasti aperti a lungo |
| 5 | `paper_decision_cycle`: `RiskInputs` sull'audit completo | Sì | Diventa **l'unica crescita residua** dopo il checkpoint v3 (`build_risk_inputs` 1,3 → 10,7 ms profilati tra i cicli 200 e 2000; circa 0,17 ms ogni 1 000 voci, `g2_audit_contract_cost.py`) |
| 6 | **Non segnalato** — `VerifiedJournalPrefix` trattiene tutti i payload: budget di 64 MiB | Sì | Fail-stop a circa **3 980 cicli** di questo workload (16,8 KB di journal per ciclo): le sessioni lunghe richieste erano impossibili |
| 7 | **Non segnalato** — `supervised_trial.cycle` chiama `session_snapshot` 3 volte per ciclo (`_state` completo e JSON) e la diagnostica hasha tutti gli ordini Paper | Sì | Percorso live reale, fuori dal benchmark; vedi Rischi |
| 8 | **Non segnalato** — `begin_recovery_cycle` ricostruisce i set di tutti i `cycle_id` e `record_id`; memo globali fino a 128 MB | Sì | Minore |

## Crescita osservata (baseline, workload long_2000, `g2_profile.py`)

Workload FWD-01 long_2000: `offline_churn`, trade sintetici rimossi, recovery incrementale v2, una riconciliazione dell'harness per
ciclo. Profiling attivo solo in 3 finestre da 10 cicli; i tempi profilati sono gonfiati da cProfile. Evidenza:
`stark_evidence/g2_bounded_state_20261015/baseline_profile_2000/`.

| Finestra | Blocco del loop, mediana non profilata | Ciclo profilato (`tottime`) | Checkpoint profilato | Riconciliazione profilata |
|---|---:|---:|---:|---:|
| ~100 | 81,0 ms | — | — | — |
| 200 | — | 247 ms | 234 ms | 304 ms |
| ~1 000 | 719,9 ms | 1 404 ms | 1 381 ms | 1 729 ms |
| ~1 900–2 000 | 1 665,6 ms | 3 444 ms | 3 400 ms | 4 643 ms |

Crescita del blocco non profilato: circa 0,84 ms per ciclo, coerente con gli 0,86 ms del brief. Wall time totale: 3 844 s per 2 000
cicli.

**Condizioni di misura.** Durante parte del profilo baseline giravano test brevi su un altro processo. I rapporti tra stadi sono
affidabili; i valori assoluti della baseline non sono usati per qualificare nulla. Le misure di accettazione sono in
[G2_PERFORMANCE_RESULTS.md](G2_PERFORMANCE_RESULTS.md), eseguite in sequenza senza altro carico.

## Strumentazione con tempi "exclusive" a zero

Nel modo **non strumentato** (quello del long_2000) l'harness `benchmark_paper_qualification.trajectory` calcolava:

`decision_quote_risk_oms_exclusive = max(0, durations.get('decision_inclusive', 0) − …)`

Senza stadi misurati, il risultato era uno **0 fabbricato**. In `PERFORMANCE.json` di FWD-01 (`long_2000`) ogni campione riporta
`decision_quote_risk_oms_exclusive: 0` e `feedback_accounting_exclusive: 0`.

Correzione: lo stadio exclusive si deriva solo se lo stadio inclusivo è stato misurato; altrimenti la chiave è assente. La formula
resta identica nel modo strumentato.

## Proposta esecutiva (seguita)

1. Indici operativi con fallback alla scansione originale.
2. Checkpoint v3 opt-in: working set più accumulatori; riconciliazione incrementale con le funzioni originali.
3. Prefisso del journal limitato.
4. Equivalenza differenziale a ogni ciclo contro l'algoritmo completo, mutazioni, crash.
5. Benchmark fino a 9 000 cicli.

Il punto 5 della tabella (audit completo al Risk) richiedeva una decisione sul contratto. È stata chiesta all'utente e autorizzata
(sottoinsieme indicizzato con fallback).
