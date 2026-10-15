# G2 — Risultati di performance

## Come sono state fatte le misure

- **Harness**: `g2_bench.py`, nessun cProfile.
- **Esecuzione**: in sequenza, senza altri processi (`stark_evidence/g2_bounded_state_20261015/final/run_final*.sh`).
- **Workload**: quello del long_2000 di FWD-01 (`offline_churn`, trade sintetici rimossi, una riconciliazione dell'harness per ciclo).
- **Metrica del blocco**: tempo in cui il loop asyncio resta bloccato dalla chiamata del ciclo.
- **Finestre**: da 100 cicli. La finestra "iniziale" copre i cicli 100–199, quella "finale" gli ultimi 100.
- **Riassunto compatto**: [results/BENCHMARKS.json](results/BENCHMARKS.json).

## Accettazione (v3, 9 000 cicli, senza fill)

| Target | Risultato | Esito |
|---|---|---|
| p99 del blocco del loop ≤ 250 ms | p99 su 9 000 cicli **12,8 ms**; massimo 196,0 ms | ✅ |
| Aumento finestra finale contro iniziale ≤ 20% | p50 11,7 → 7,9 ms (−32%); p95 −32%; p99 17,7 → 11,5 ms (−35%); media −33% | ✅ (nessuna crescita) |
| p99 di checkpoint e riconciliazione | Checkpoint p99 per finestra 3,4–10,3 ms, con una finestra a 148 ms per una pausa del GC; riconciliazione p99 1,1–1,4 ms, piatta | ✅ |
| Nessuna perdita di safety o durability | Equivalenza differenziale, mutazioni, crash: [G2_EQUIVALENCE_REPORT.md](G2_EQUIVALENCE_REPORT.md) | ✅ |
| Restart v3 equivalente al replay completo | `restore_owners` uguale agli owner live in tutte le traiettorie | ✅ |
| Output economici storici byte-identici | Il percorso v2 di default produce journal byte-identici alla baseline; il v3 ha witness economici identici | ✅ |
| Nessun cambiamento di strategia | Nessuna modifica a strategia, Risk, matching, latenze o Accounting | ✅ |

- **Tempo totale**: 106,6 s wall e 71,8 s CPU per 9 000 cicli. La baseline impiegava 3 670 s per 2 000 cicli (FWD-01).
- **Working set**: 2 ordini per tutta la sessione.
- **Storia**: 9 000 ordini e 89 992 voci di audit trattenuti, come richiesto dal contratto.
- **RSS**: 152 → 299 MiB, circa 16,5 MiB ogni 1 000 cicli. È storia trattenuta, non working set. Il picco di 952 MiB arriva
  dall'halt, che esegue il replay completo.

### Andamento per finestre (blocco del loop)

| Finestra | p50 | p95 | p99 | max | Ordini | Voci di audit | RSS MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | 12,0 | 13,3 | 18,7 | 18,7 | 100 | 992 | 152 |
| 1 000 | 7,9 | 13,4 | 53,3 | 53,3 | 1 100 | 10 992 | 168 |
| 3 000 | 7,7 | 8,3 | 11,8 | 11,8 | 3 100 | 30 992 | 200 |
| 5 000 | 7,7 | 8,4 | 16,9 | 16,9 | 5 100 | 50 992 | 234 |
| 6 000 | 7,8 | 9,4 | 153,4 | 153,4 | 6 100 | 60 992 | 252 |
| 8 900 | 7,9 | 8,7 | 11,5 | 11,5 | 9 000 | 89 992 | 299 |

## Confronto con la baseline (finestre equivalenti)

| Esecuzione | Cicli | Finestra 100–199 p50 | Finestra finale p50 | Crescita |
|---|---:|---:|---:|---:|
| Baseline v2 (worktree pulito 837c39e) | 1 000 | 82,8 ms | 659,3 ms (900–999) | +696% |
| Candidato in modalità v2 (solo Fase 1) | 1 000 | 85,4 ms | 630,0 ms | +638% |
| **Candidato v3** | **9 000** | **11,7 ms** | **7,9 ms** (8 900–8 999) | **−32%** |
| Baseline v2, `timed_churn` | 495 | 124,6 ms | 382,5 ms | +207% |
| **Candidato v3, `timed_churn`** | **495** | **11,9 ms** | **11,7 ms** | **−1%** (p99 20,9 → 39,1: un solo campione su 95) |

Le sole correzioni della Fase 1 **non** cambiano la curva in v2: domina il checkpoint v2 sullo stato completo. Il guadagno viene
dal v3, che elimina la serializzazione, l'hashing e la riconciliazione della storia completa a ogni ciclo.

## Profilo (cProfile, tempi gonfiati)

Fonte: [results/PROFILES.json](results/PROFILES.json).

| | Ciclo 200 | Ciclo 1 000 | Ciclo 2 000 / 5 000 | Ciclo 9 000 |
|---|---:|---:|---:|---:|
| Baseline, ciclo | 247 ms | 1 404 ms | 3 444 ms (2 000) | — |
| Baseline, riconciliazione | 304 ms | 1 729 ms | 4 643 ms (2 000) | — |
| v3, ciclo | 15,9 ms | 16,5 ms | 17,4 ms (5 000) | 12,5 ms |
| v3, riconciliazione | 2,4 ms | 2,5 ms | 2,4 ms (5 000) | 2,4 ms |

Tra le finestre 200 e 9 000 del v3 nessuna funzione cresce oltre il rumore. L'unica variazione è `sqlite3.execute`, cioè la
varianza di I/O.

## Picchi: GC di CPython

Con `--gc-log` (stesso workload) i picchi principali coincidono con raccolte della generazione 2:

| Ciclo | Blocco | Di cui GC gen2 |
|---:|---:|---:|
| 1 072 | 62,3 ms | 50,2 ms |
| 2 671 | 86,4 ms | 74,4 ms |
| 4 268 | 117,1 ms | 104,2 ms |
| 6 010 | 155,3 ms | 143,0 ms |
| 8 184 | 222,7 ms | 214,4 ms |

- **Costo**: cresce con la storia trattenuta, circa 23 ms ogni 1 000 cicli.
- **Frequenza**: le raccolte diventano più rade con l'età della sessione.
- **Proiezione**: per 9 000 cicli restano sotto i 250 ms; oltre circa 11 000 cicli la proiezione li supera. Vedi
  [G2_REMAINING_RISKS.md](G2_REMAINING_RISKS.md).
- **Altri picchi**: alcuni picchi minori senza GC (fino a 96 ms) sono compatibili con l'I/O del checkpoint WAL di SQLite.
- **Varianza tra esecuzioni**: in questa ripetizione il p99 complessivo vale 21,2 ms, contro 12,8 ms nella prima.

## Con fill sintetici

Il run con fill si ferma per Risk a 1 113 cicli (`SESSION_DRAWDOWN_LIMIT` → HARD_STOP), come in FWD-01.

- Fino ad allora il p99 vale 11,7 ms.
- Il massimo, 291 ms, è il ciclo terminale di HARD_STOP: il marker di quarantena serializza l'intero stato, percorso invariato
  rispetto all'originale.
- La "crescita" calcolata sull'ultima finestra (13 cicli) riflette quel solo ciclo terminale e non la regime.
