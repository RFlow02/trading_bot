# LONG_RUN_READINESS — verdetto

## Verdetto: `BOUNDED_MEMORY_QUALIFIED`

Vale per lo stato di STARK **e di Paper** nel workload dichiarato, senza più l'eccezione dei trade ID. **Non** è `LONG_RUN_OFFLINE_QUALIFIED`.

Decisioni approvate e implementate: D-LR-1a, D-LR-1, D-LR-2+3, D-LR-4, D-LR-5, D-LR-6, D-LR-8.

**Equivalenza** (`EQUIVALENCE_RESULTS.md`):
- suite completa: 3847 test, solo gli 8 fallimenti noti di pin OS;
- 28/28 traiettorie equivalenti fra v3 e v4;
- 42/42 scenari legacy con esiti identici in default, v3 e v4;
- crash, mutazioni, manomissioni e test gemelli (reject, duplicati di trade ID): decisioni identiche ciclo per ciclo.

**Soak da 100 000 cicli dopo D-LR-6 + D-LR-8** (`PERFORMANCE_RESULTS.md`, v4 + V3, `combined`: 245 457 ordini, 300 000 fill, 13 635 reject):

| Proprietà | Misura |
|---|---|
| Costo ordinario | p50 13,3 ms, p99 18,6 ms; prime contro ultime finestre +0,7 % / +2,7 % |
| Cicli lenti | 0 sopra 65 ms |
| GC | gen2 massima 29,6 ms; oggetti vivi fermi a ~262 k |
| Strutture residenti | al massimo 12 ordini su 245 457; **0 trade ID** su 200 000; audit, Paper, riconciliazione e registry limitati dal working set |
| Heap Python | piatto (tracemalloc: +240 KiB fra 3000 e 10 000 cicli, quasi tutti dell'harness) |
| RSS | +8,9 MiB in 100 000 cicli, di cui ~2,4 MiB dell'harness e ~6 MiB fuori dall'heap Python (allocatore e SQLite, non attribuiti) |
| Restart del successore (D-LR-8) | **12,4 s a 100 000 cicli** contro 312 s del replay; picco ~157 MiB |
| Halt | O(storia): replay completo, ~5,2 min a 100 000 cicli; picco ~150 MiB |

## Cosa cambia con D-LR-8 nella verifica

- **All'halt.** Il replay completo da GENESIS resta e certifica il journal con un seal, l'hash di ogni riga verificata.
- **Al restart, online.** Si verificano solo:
  - i byte (seal);
  - il witness finale, legato all'ultimo checkpoint.
- **Solo offline.** Un journal manomesso **e** accompagnato da un certificato con il seal ricalcolato lo rileva soltanto `verify_halted_session_offline`, obbligatoria prima di dichiarare una sessione economicamente valida.

## Perché non `LONG_RUN_OFFLINE_QUALIFIED`

1. **Deadline temporizzate.** Route ≤ 65 ms e feedback ≤ 120 ms non sono state riqualificate con le fixture temporizzate native in v4 + V3. Le suite di sessione temporizzate passano in v4, ma il soak è un loop accelerato non temporizzato. È l'unico criterio del mandato ancora aperto.
2. **Tempo di halt O(storia)** (~3,1 ms per ciclo). Si può accettare con halt periodici, perché ogni sessione ha il proprio journal. Altrimenti serve una verifica incrementale durante la sessione: è la proposta D-LR-9, che sposta lo stesso costo nel ciclo.
3. **Gradino di latenza non attribuito** fra ~31 000 e ~95 000 cicli: si annulla con la storia ancora in crescita, ma l'host non era campionato. Va ricontrollato nella riqualificazione temporizzata.

## Idoneità a sessioni live lunghe

**No**, indipendentemente da questo lavoro. Manca il rinnovo multi-epoch del Clock (`CLOCK_RENEWAL_DEPENDENCY.md`): una sessione temporizzata non può superare una singola Q0. Questo task non autorizza sessioni live, catture o ordini reali.

## Passi successivi consigliati

1. Riqualificazione temporizzata (fixture native) in v4 + V3: route, feedback, deadline, pending-cancel G3. Con il campionamento del carico dell'host.
2. Politica operativa: halt periodico (per esempio giornaliero) e verifica offline di ogni sessione sigillata prima di usarne i risultati economici.
3. Facoltativi:
   - D-LR-9 (verifica incrementale in sessione, halt rapido);
   - una verifica dei soli byte per le sessioni più vecchie dell'ultima già verificate, se il dominio accumula molte sessioni.
4. D-LR-7 (GC) non serve: le pause gen2 restano ≤ 30 ms.

## Uso oggi

- Opt-in dal runner: `checkpoint_version: 4`, `incremental_recovery: true`, `execution_diagnostics: "V3"`.
- I default (v2 + V2) e i piani esistenti (FWD_L_SAFETY_V1, E3B-4) sono invariati.
- Con D-LR-5, in v4 `RiskInputs.recent_reject_timestamps_ms` contiene solo i reject degli ultimi max(5 s, finestra Risk) più un ciclo di margine (deviazione E2). `RiskDecision` e piano OMS sono identici.
- Una sessione v4 crea un journal **schema 3**. I journal schema 2 delle campagne precedenti si verificano con il commit `cbf000e`.
