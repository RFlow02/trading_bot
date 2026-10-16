# LONG_RUN_READINESS — verdetto

## Verdetto: `BOUNDED_MEMORY_QUALIFIED`

Vale per lo stato di STARK nel workload dichiarato, **con un'eccezione dichiarata e misurata** (la deduplica dei trade ID di Paper, D-LR-6). **Non** è `LONG_RUN_OFFLINE_QUALIFIED`.

Decisioni approvate e implementate: D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4, D-LR-5.

**Equivalenza** (`EQUIVALENCE_RESULTS.md`):
- suite completa: 3838 test, solo gli 8 fallimenti noti di pin OS;
- 28/28 traiettorie equivalenti fra v3 e v4;
- 42/42 scenari legacy con esiti identici in default, v3 e v4;
- crash, mutazioni, manomissioni e test gemelli con molti reject: decisioni OMS e Risk identiche ciclo per ciclo.

**Soak da 100 000 cicli dopo D-LR-5** (`PERFORMANCE_RESULTS.md`, v4 + V3, `combined`: 245 457 ordini, 300 000 fill, 13 635 reject):

| Proprietà | Misura |
|---|---|
| Costo ordinario | non cresce con la storia: p50 13,1 ms e p99 17,4 ms in tutte le finestre, variazione fra prime e ultime ≤ 2 % |
| Cicli lenti | 0 sopra 65 ms |
| GC | gen2 massima 31,7 ms; oggetti vivi fermi a ~262 k |
| Ordini residenti | al massimo 12 su 245 457 storici; audit, Paper, riconciliazione e registry limitati dal working set |
| Halt e restart | picco di memoria costante ~147 MiB fino a 100 000 cicli (il baseline v3 arrivava a 2,2 GiB già a 9000) |

**Eccezione: deduplica dei trade ID di Paper** (`PaperExchange._seen_trade_ids`). Una tupla per ogni trade di mercato visto, non tracciata dal GC: +29 MiB per 200 000 trade, il grosso dei +36 MiB di RSS del soak. Non dipende da ordini, fill o reject di STARK, ma dal numero di trade del feed. Su dati live, con molti trade per ciclo, crescerebbe in proporzione.

## Perché non `LONG_RUN_OFFLINE_QUALIFIED`

1. **D-LR-6 non è approvata.** La crescita O(trade) di `_seen_trade_ids` va eliminata o limitata prima di una sessione lunga sul feed reale. Design proposto: potare gli ID con timestamp precedente al clock Paper, che `_check_causality` rifiuta già prima della deduplica. Cambia solo il messaggio d'errore per un duplicato vecchio.
2. **Deadline temporizzate.** Route ≤ 65 ms e feedback ≤ 120 ms non sono state riqualificate con le fixture temporizzate native in v4 + V3; il soak è un loop accelerato non temporizzato.
3. **Tempo di restart.** Resta O(storia): ~3,1 ms per ciclo, 306 s a 100 000 cicli. I segmenti sigillati (D-LR-8) non sono approvati.

## Idoneità a sessioni live lunghe

**No**, indipendentemente da questo lavoro. Manca il rinnovo multi-epoch del Clock (`CLOCK_RENEWAL_DEPENDENCY.md`): una sessione temporizzata non può superare una singola Q0. Questo task non autorizza sessioni live, catture o ordini reali.

## Passi successivi consigliati

1. D-LR-6 (potatura dei trade ID), poi un nuovo soak.
2. Riqualificazione temporizzata (fixture native) in v4 + V3: route, feedback, deadline, pending-cancel G3.
3. Se servono restart rapidi su sessioni di giorni: D-LR-8.
4. D-LR-7 (GC) non serve più: le pause gen2 restano ≤ 32 ms in 100 000 cicli.

## Uso oggi

- Opt-in dal runner: `checkpoint_version: 4`, `incremental_recovery: true`, `execution_diagnostics: "V3"`.
- I default (v2 + V2) e i piani esistenti (FWD_L_SAFETY_V1, E3B-4) sono invariati.
- Con D-LR-5, in v4 `RiskInputs.recent_reject_timestamps_ms` contiene solo i reject degli ultimi max(5 s, finestra Risk) più un ciclo di margine (deviazione E2). `RiskDecision` e piano OMS identici.
