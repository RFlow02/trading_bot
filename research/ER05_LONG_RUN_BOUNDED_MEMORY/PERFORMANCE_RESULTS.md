# PERFORMANCE_RESULTS — Fasi C ed E

> **Riqualificazione temporizzata** (deadline native, RSS e latenze sotto carico con attività dell'host, soak ripetuto con campionatore): `TIMED_REQUALIFICATION.md`.
>
> **Aggiornamento dopo D-LR-6 e D-LR-8.** Le conclusioni valide sono nella sezione finale, "Terzo soak: D-LR-6 e D-LR-8" (sintesi `results/PHASE_C6_SUMMARY.json`, comandi `phase_c6_runs.sh`). Le sezioni precedenti restano come storia della campagna: primo soak e soak dopo D-LR-5 (`results/PHASE_C5_SUMMARY.json`, `phase_c5_runs.sh`).

Branch `long-run-bounded-memory`, con merge di `e612785`. Host: Windows, 16 core logici, runtime dedicato 3.14.7 / SQLite 3.54.0, run seriali, `PYTHONHASHSEED=0`.

Workload: `lr_bench.py`, cioè gli eventi, il mercato e la policy E3B-4 congelata di `audit_bench`. I conteggi coincidono con la Fase A, a meno del ciclo in più che la Fase A eseguiva (9001 contro 9000 cicli), e sono identici fra v3 e v4. Eventi costruiti, loop **non temporizzato**: le deadline route/feedback (65/120 ms) non sono valutate qui.

Comandi: `stark_evidence/long_run_bounded_memory_20261015/phase_c_runs.sh`. Sintesi: `results/PHASE_C_SUMMARY.json`. Dati grezzi in `phase_c/`.

## 9000 cicli: baseline, solo D-LR-1a, v4

| Run (`combined`: fill, reject, race) | Loop p50 / p99 / max | Cicli > 65 / 120 / 250 ms | RSS inizio → fine (picco) | Gen2: numero / max | Oggetti GC (finale) | Restart a 9000: tempo / picco |
|---|---|---|---|---|---|---|
| Fase A, baseline v3 + V2 (`595f120`) | 183,6 / 928 / 1601 ms | 7536 / 6074 / 2678 | 234 → 909 MiB (3369) | — / 699 ms | 2,62 M | 115 s / 4115 MiB (completo) |
| v3 + V2 con D-LR-1a (cache del digest) | 40,9 / 98,5 / 564 ms | 1784 / 8 / 4 | 195 → 556 MiB (582) | 8 / 482 ms | 2,31 M | 116 s / 468 MiB (streaming su v3) |
| **v4 + V3** | **16,4 / 26,3 / 55 ms** | **0 / 0 / 0** | **153 → 158 MiB (162)** | **1 / 24 ms** | **0,26 M, stabili** | **27,7 s / 147 MiB** (streaming); il replay completo sullo stesso journal: 109 s / 2193 MiB |

| Run (`diagnostics`: churn senza fill) | Loop p50 / p99 / max | Cicli > 250 ms | RSS | Restart a 9000 |
|---|---|---|---|---|
| Fase A, baseline v3 + V2 | 61,5 / 380 / 639 ms | 446 | 165 → 469 MiB | 20,2 s / 2159 MiB |
| **v4 + V3** | **12,9 / 22,5 / 50 ms** | **0** | **152 → 154 MiB** | **15,4 s / 146 MiB** |

**In memoria, a 9000 cicli `combined` con v4:**

| Struttura | Residenti |
|---|---|
| Voci d'audit | 34 |
| Ordini Paper | 6 |
| Risposte Paper | 8 |
| Fill nel set di deduplica | 2 |
| Working set | 6 |
| Ordini OMS | 1233, di cui 1227 REJECTED, trattenuti perché D-LR-5 non è approvato |

In archivio: 22 089 ordini, 26 992 fill, 240 495 voci d'audit, 22 083 eviction. Indice del journal: 131 697 righe.

**Lookup nell'indice per ciclo**, latenza media costante nei 9000 cicli:

| Lookup | Numero per ciclo | Latenza |
|---|---|---|
| `CYCLE` (unicità) | 3 | ~0,030 ms |
| `FILL` (fill nuovi) | ~6 | ~0,019 ms |
| `RETIRE` (ordini nuovi in proiezione) | ~2,5 | ~0,018 ms |

Totale ~0,25 ms per ciclo. Le reidratazioni effettive (percorso a freddo) sono **0**, come previsto con Paper.

## Soak: 100 000 cicli `combined`, v4 + V3

- Durata: 2688 s di wall (44,8 min), 1300 s di CPU.
- Volumi: 245 457 ordini, 300 000 fill, 13 635 reject, 245 451 eviction.
- Journal: 3,99 GB su disco, WAL stabile a 4,2 MB.

| Grandezza | Valore |
|---|---|
| Loop p50 / p95 / p99 / max | 18,2 / 24,7 / 28,9 / 380,8 ms |
| Cicli > 65 / > 120 / > 250 ms, in totale | **2 / 1 / 1**. L'unico ciclo sopra 250 ms è a 13 000 cicli (380,8 ms); il secondo sopra 65 ms (92 ms) è a ~92 000 |
| GC gen2 | 13 raccolte, massimo 37,5 ms |
| Oggetti tracciati dal GC | 261 k → 290 k |
| RSS (picco di processo) | 150 → 204 MiB (209) |
| Restart streaming (processo nuovo) | vedi tabella sotto |

| Cicli | Tempo di restart streaming | Picco di processo |
|---|---|---|
| 25 000 | 79 s | 146 MiB |
| 50 000 | 163 s | 151 MiB |
| 75 000 | 251 s | 155 MiB |
| 100 000 | 344 s | 158 MiB |

Il picco del restart è quasi costante; il tempo è O(storia), ~3,4 ms per ciclo, come dichiarato.

**Crescita fra finestre comparabili.** Media delle prime 5 finestre da 1000 cicli contro le ultime 5:

| | Inizio | Fine | Variazione |
|---|---|---|---|
| p50 | 14,0 ms | 21,1 ms | **+50 %** |
| p95 | 16,0 ms | 22,2 ms | +39 % |
| p99 | 19,2 ms | 25,5 ms | +33 % |

**Il criterio "≤ 20%" non è soddisfatto nel workload `combined`.** Attribuzione:

- **Percorso dei reject.** `rejected_since(symbol, 0)` e gli input e la regola Risk lavorano su tutti i reject: O(R) per ciclo, ed è il residuo di D-LR-5, non approvata. Micro-misura dello stesso codice:

  | Reject in RAM | Costo per ciclo |
  |---|---|
  | 135 | 0,05 ms |
  | 6 954 | 2,9 ms |
  | 13 635 | 5,4 ms |

  Spiega la maggior parte dei ~7 ms di aumento del p50. La diagnostica resta piatta a 0,14 ms in tutte le finestre.
- **RSS.** La crescita, ~0,54 MiB ogni 1000 cicli contro ~35 MiB nel baseline, ha la stessa causa: gli ordini REJECTED residenti, live e proiezione, 13 641 a fine soak.
- **Rumore e I/O.** La serie del p50 per finestra oscilla di 3–6 ms in modo non monotono (per esempio 17,2 → 13,4 → 17,8). Nella run `diagnostics` v4, senza reject, il p50 fa un gradino singolo a ~3000 cicli (9,3 → 13 ms) e poi resta piatto, con RSS e oggetti piatti: coerente con il costo I/O del journal che cambia passo con la dimensione del file, già osservato in Fase A. Il carico dell'host non è stato campionato.

## Criteri del mandato (§9) per il workload dichiarato

| Criterio | Esito |
|---|---|
| Loop p99 ≤ 250 ms | **sì**: 28,9 ms su 100 000 cicli, 1 solo ciclo sopra |
| Route ≤ 65 ms e feedback ≤ 120 ms, temporizzati | **non valutato** (loop non temporizzato; servono le fixture native) |
| Crescita della latenza ordinaria ≤ 20 % | **no** sul workload `combined` (p50 +50 %, p99 +33 %), per il residuo O(reject); entro il gradino I/O su `diagnostics` |
| RSS operativo stabile a working set comparabile | **parziale**: stabile senza reject (152 → 154 MiB); +54 MiB in 100 000 cicli con 13 635 reject |
| Nessuna crescita lineare con gli ordini storici | **sì per ordini non rifiutati, fill, audit, Paper ed evidenza; no per i REJECTED** (D-LR-5) |
| Picco di halt/restart limitato e indipendente dalla storia | **memoria sì** (146–158 MiB fino a 100 000 cicli); il **tempo** resta O(storia), dichiarato (B4 non approvato) |
| Replay equivalente | **sì**: vedi `EQUIVALENCE_RESULTS.md` |
| Nessuna regressione dei controlli di sicurezza | **sì** nei test eseguiti; vedi `EQUIVALENCE_RESULTS.md` |

## Limiti

- Un solo soak, un solo host, eventi costruiti, cicli accelerati.
- 100 000 cicli a 1 s di cadenza sarebbero ~27 h 47 min reali: questo benchmark non lo dimostra (vedi `CLOCK_RENEWAL_DEPENDENCY.md`).
- Il carico concorrente dell'host non è stato campionato in questa campagna.
- Il ciclo singolo da 381 ms non ha una causa attribuita con certezza; le pause GC massime registrate sono 37,5 ms.


## Soak dopo D-LR-5: 100 000 cicli `combined`, v4 + V3

Stesso workload e stessi comandi del primo soak. I conteggi sono **identici** al primo soak: 245 457 ordini, 300 000 fill, 13 635 reject, 9090 veto REJECT_BURST. Durata: 2003 s di wall (33,4 min), 877 s di CPU.

| Grandezza | Primo soak (senza D-LR-5) | **Dopo D-LR-5** |
|---|---|---|
| Loop p50 / p95 / p99 / max | 18,2 / 24,7 / 28,9 / 380,8 ms | **13,1 / 14,0 / 17,4 / 49,7 ms** |
| Cicli > 65 / 120 / 250 ms | 2 / 1 / 1 | **0 / 0 / 0** |
| Prime contro ultime 5 finestre: p50 / p95 / p99 | +50 % / +39 % / +33 % | **−0,1 % / −2,0 % / 0,0 %** |
| Serie del p50 per finestra | 13,4 → 24,5, non monotona | **13,0–13,1 in tutte le finestre** |
| Ordini OMS in RAM a fine soak | 13 641 | **6** (massimo 12) |
| Oggetti tracciati dal GC | 261 k → 290 k | **261 k → 263 k** |
| GC gen2 | 13 raccolte, massimo 37,5 ms | 13 raccolte, **massimo 31,7 ms** |
| RSS (picco di processo) | 150 → 204 MiB (209) | **153 → 189 MiB (193)** |
| Restart streaming: picco a 25k / 50k / 75k / 100k cicli | 146 / 151 / 155 / 158 MiB | **146 / 148 / 146 / 148 MiB** |
| Restart streaming: tempo a 100k cicli | 344 s | 306 s (O(storia), ~3,1 ms per ciclo) |

**La RSS cresce ancora di 36 MiB in 100 000 cicli** mentre gli oggetti tracciati restano piatti, quindi crescono strutture non tracciate dal GC:

- **~29 MiB: deduplica dei trade ID di Paper** (`PaperExchange._seen_trade_ids`), cioè le tuple `(symbol, trade_id)` di ogni trade di mercato mai visto, non tracciate dal GC. Misura diretta: 200 000 ID, quelli del soak (2 trade per ciclo), occupano 29,3 MiB. È il residuo di **D-LR-6, non approvata**. Su un feed live con decine di trade per ciclo crescerebbe proporzionalmente.
- **~2,4 MiB:** array per ciclo dell'harness (tre `array('d')` da 100 000 valori), non codice di prodotto.
- **Il resto:** allocatore e cache SQLite, non attribuiti riga per riga.

Le altre strutture sono limitate dal working set, ovvero dall'intervallo di 5 s dei reject: ordini e audit OMS, ordini e ledger Paper, riconciliazione, registry dei fill, prefisso del journal.

## Criteri del mandato (§9) dopo D-LR-5, workload dichiarato

| Criterio | Esito |
|---|---|
| Loop p99 ≤ 250 ms | **sì**: 17,4 ms, 0 cicli sopra 250 ms (e 0 sopra 65 ms) su 100 000 |
| Route ≤ 65 ms e feedback ≤ 120 ms, temporizzati | **non valutato**: loop non temporizzato |
| Crescita della latenza ordinaria ≤ 20 % | **sì**: −0,1 % (p50), 0,0 % (p99) |
| RSS operativo stabile a working set comparabile | **sì per lo stato di STARK; no per la deduplica dei trade ID di Paper** (+29 MiB per 200 000 trade, D-LR-6) |
| Nessuna crescita lineare con gli ordini storici | **sì**: al massimo 12 ordini residenti su 245 457 |
| Picco di halt/restart limitato e indipendente dalla storia | **sì in memoria** (~147 MiB da 25 000 a 100 000 cicli); tempo O(storia) dichiarato |
| Replay equivalente | **sì**: vedi `EQUIVALENCE_RESULTS.md` |
| Nessuna regressione dei controlli di sicurezza | **sì** nei test eseguiti |

## Terzo soak: D-LR-6 e D-LR-8, 100 000 cicli `combined`, v4 + V3

Stesso workload e stessi comandi; conteggi **identici** alle due campagne precedenti. Durata 2136 s di wall (incluse le probe di restart, eseguite in modo sincrono in processi separati), 929 s di CPU. Journal: 4,01 GB, WAL 4,2 MB.

| Grandezza | Dopo D-LR-5 | **Dopo D-LR-6 + D-LR-8** |
|---|---|---|
| Loop p50 / p95 / p99 / max | 13,1 / 14,0 / 17,4 / 49,7 ms | **13,3 / 16,6 / 18,6 / 48,3 ms** |
| Cicli > 65 / 120 / 250 ms | 0 / 0 / 0 | **0 / 0 / 0** |
| Prime contro ultime 5 finestre: p50 / p95 / p99 | −0,1 % / −2,0 % / 0,0 % | **+0,7 % / +1,1 % / +2,7 %** |
| Trade ID trattenuti da Paper a fine ciclo | fino a 200 000 | **0 in tutte le finestre** |
| Oggetti tracciati dal GC | 261 k → 263 k | **261 k → 263 k** |
| GC gen2 | 13 raccolte, massimo 31,7 ms | **13 raccolte, massimo 29,6 ms** |
| RSS (picco di processo) | 153 → 189 MiB (193) | **150 → 159 MiB (163)** |
| Restart del successore a 100k cicli | 306 s (replay streaming) | **12,4 s** (seal) |

**Lookup `TRADE` (D-LR-6).** Tre per trade: pre-check della coda, processamento, verifica prima di dimenticare l'ID. 6000 ogni 1000 cicli, ~19 µs ciascuno: **~0,115 ms per ciclo**, costante dalla prima all'ultima finestra (113,6 → 115,3 ms per finestra).

**Andamento della latenza.** La media per finestra è 12,2 ms fino a ~31 000 cicli. Fra ~31 000 e ~95 000 sale a 12,5–13,2 ms (p95 per finestra fino a 18,9 ms, p99 fino a 20,9 ms). Nelle ultime 5 finestre, con più storia che in qualunque punto precedente, torna a 12,24–12,32 ms. Un gradino che si annulla con la storia ancora in crescita **non dipende dalla storia**. La causa non è attribuita: il carico dell'host non è campionato. I costi nuovi misurati (lookup `TRADE`) sono costanti e spiegano ~0,1 ms della media.

**RSS.** +8,9 MiB in 100 000 cicli (+36 MiB prima di D-LR-6). Attribuzione con tracemalloc su una run separata da 10 000 cicli (`lr_trace_v4.py`, dati in `phase_c6/trace_v4_10000/`): fra 3000 e 10 000 cicli l'heap Python cresce di **~240 KiB**, quasi tutti dell'harness (array per ciclo di `lr_bench`, lista delle pause GC). Il codice di STARK contribuisce pochi KiB (`durable_journal`, `journal_prefix`), che non crescono con gli ordini. Il residuo RSS (~2,4 MiB sono gli array dell'harness a 100 000 cicli; i restanti ~6 MiB, cioè ~65 byte per ciclo) **è fuori dall'heap Python**: allocatore e memoria di SQLite, non attribuiti riga per riga.

### Restart: halt sigillato contro replay (processo nuovo, journal copiato)

| Cicli | Replay streaming (= costo dell'halt e del vecchio restart) | **Seal (nuovo restart)** | Rapporto | Picco seal / streaming |
|---|---|---|---|---|
| 9 000 | 27,7 s | **1,13 s** | 24× | 156 / 147 MiB |
| 25 000 | 79,5 s | **3,27 s** | 24× | 157 / 146 MiB |
| 50 000 | 162,1 s | **6,51 s** | 25× | 157 / 146 MiB |
| 75 000 | 244,8 s | **9,78 s** | 25× | 156 / 147 MiB |
| 100 000 | 311,7 s | **12,4 s** | 25× | 157 / 150 MiB |

Il seal ricalcolato coincide, a ogni punto, con quello prodotto dal replay sullo stesso journal. Il restart resta **O(byte del journal)**, ~0,12 ms per ciclo, perché rilegge e hasha ogni riga, ma non riesegue nessuna transizione. **L'halt resta O(storia)**: rifà il replay completo che il certificato attesta (~3,1 ms per ciclo, ~5,2 min a 100 000 cicli).

Il successore verifica **ogni** sessione precedente del dominio, non solo l'ultima, quindi il costo è la somma dei byte di tutte le sessioni. Con il seal sono ~12 s ogni 100 000 cicli di storia, prima erano ~5 min.

## Criteri del mandato (§9) dopo D-LR-6 e D-LR-8, workload dichiarato

| Criterio | Esito |
|---|---|
| Loop p99 ≤ 250 ms | **sì**: 18,6 ms, 0 cicli sopra 65 ms su 100 000 |
| Route ≤ 65 ms e feedback ≤ 120 ms, temporizzati | **non valutato**: loop non temporizzato |
| Crescita della latenza ordinaria ≤ 20 % | **sì** fra prime e ultime finestre (+0,7 % p50, +2,7 % p99). Il gradino intermedio (p95 per finestra fino a +33 %) rientra con la storia ancora in crescita, quindi non dipende dalla storia |
| RSS operativo stabile a working set comparabile | **sì per tutte le strutture di STARK e di Paper** (heap Python piatto); residuo non-Python di ~6 MiB su 100 000 cicli, dichiarato |
| Nessuna crescita lineare con gli ordini storici | **sì**: al massimo 12 ordini residenti, 0 trade ID |
| Picco di halt/restart limitato e indipendente dalla storia | **memoria sì** (~150–157 MiB). **Tempo:** restart O(byte), 25 volte più veloce; halt O(storia) |
| Replay equivalente | **sì**: vedi `EQUIVALENCE_RESULTS.md` |
| Nessuna regressione dei controlli di sicurezza | **sì** nei test eseguiti, con lo spostamento di verifica dichiarato per D-LR-8 |
