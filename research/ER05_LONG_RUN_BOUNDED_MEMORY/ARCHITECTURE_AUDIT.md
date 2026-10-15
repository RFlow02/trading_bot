# ARCHITECTURE_AUDIT — Fase A: dove cresce il costo con la storia

Baseline: `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`, checkpoint v3. Non esiste un fix G3 committato, quindi la baseline è quella obbligatoria. Il codice di produzione non è stato modificato.

## Setup di misura

- **Workload.** `audit_bench` del consolidamento, non modificato:
  - policy E3B-4 congelata, owner nativi, WAL/FULL;
  - riconciliazione osservata a ogni ciclo, diagnostica V2.

  Gli eventi sono costruiti e non sono evidenza di mercato.
- **Run seriali** sul runtime dedicato 3.14.7 / SQLite 3.54.0.
- **Protocollo e comandi:** `BENCHMARK_PROTOCOL.md`. Sintesi: `results/PHASE_A_SUMMARY.json`. Dati grezzi esterni: `stark_evidence/long_run_bounded_memory_20261015/`.

| Run | Cicli | Contenuto |
|---|---|---|
| `diagnostics` | 9000 (+1) | churn PLACE/CANCEL, nessun fill e nessun reject; è il `verified_diagnostics` del consolidamento |
| `combined` | 9000 (+1) | aggiunge fill parziali e completi, race fill/cancel, reject maker; 26 998 fill, 1227 reject, 818 veto REJECT_BURST |
| `diagnostics` tracemalloc | 3000 | attribuzione della crescita per sito di allocazione (tempi non comparabili) |

La run `diagnostics` riproduce il consolidamento:

| | Questa run | Consolidamento |
|---|---|---|
| p50 / p99 / max | 61,5 / 380 / 639 ms | 62,7 / 355 / 429 ms |
| Replay | 23,9 s | 22,8 s |
| Picco di processo | 1853 MiB | 1837 MiB |

Il massimo più alto viene dal ciclo successivo all'ultimo mark: una pausa gen2 di 1010 ms indotta dall'inventario stesso, che crea set di milioni di ID. È escluso dall'analisi delle finestre.

## 1. Ripartizione del costo per ciclo (ms medi esclusivi, finestre non profilate)

**`diagnostics`**

| Stadio | cicli 0–499 | 2500–2999 | 4400–4899 | **8400–8899** |
|---|---:|---:|---:|---:|
| Diagnostica V2: `orders_digest` | 2,47 | 28,14 | 48,12 | **90,76** |
| Diagnostica V2: resto (snapshot ordinato, mappe) | 0,16 | 1,45 | 2,49 | **5,00** |
| GC (di cui gen2) | 0,14 (0,06) | 4,74 (3,84) | 14,62 (12,70) | **39,36 (35,20)** |
| Journal start + prepared + feedback | 3,91 | 3,91 | 3,97 | 7,25 |
| Checkpoint v3 | 3,01 | 2,98 | 3,04 | 4,13 |
| Riconciliazione v3 | 1,11 | 1,13 | 1,16 | 1,21 |
| Quote/decisione | 0,54 | 0,53 | 0,56 | 0,61 |
| Risk (input, ordini, engine) | 0,26 | 0,25 | 0,26 | 0,30 |
| Paper (`advance_to`) | 0,07 | 0,08 | 0,08 | 0,09 |
| OMS (`run_oms_cycle`) | < 0,01 | < 0,01 | < 0,01 | < 0,01 |
| Feedback / Accounting | 0,06 | 0,06 | 0,06 | 0,07 |
| **Ciclo intero, p50 / p99** | 11,9 / 16,8 | 39,5 / 136,9 | 61,0 / 224,4 | **111,5 / 431,2** |

Il journal raddoppia dopo ~6000 cicli (da 1,2 a 2,2 ms per stadio). È I/O SQLite ed è costante per record, non dipende dalla storia in RAM; viene annotato ma non attribuito.

**`combined`**

| Stadio | cicli 0–499 | 4400–4899 | **8400–8899** |
|---|---:|---:|---:|
| Diagnostica V2 (digest + resto) | 6,23 | 133,23 | **246,22** |
| GC (gen2) | 0,51 (0,31) | 55,65 (48,91) | **123,68 (110,79)** |
| Checkpoint v3 (proiezione: validazione e unione del frozenset dei fill) | 4,85 | 14,13 | **20,87** |
| Feedback / Accounting (OMS live: idem) | 0,64 | 9,16 | **17,18** |
| Journal I/O | 4,85 | 7,57 | 5,07 |
| Riconciliazione v3 | 1,71 | 1,98 | 1,94 |
| Risk, inclusi i timestamp di reject | 0,24 | 0,73 | 1,06 |
| Paper | 0,24 | 0,29 | 0,25 |
| **Ciclo intero, p50 / p99** | 19,0 / 49,7 | 176,9 / 559,8 | **315,3 / 991,9** |

**Lettura.**

1. La **diagnostica V2** è il costo dominante in entrambi i profili: circa 80% del ciclo in `diagnostics` e 75% in `combined`. cProfile a 9000 cicli conferma: ~152 000 chiamate per ciclo a `_exact` / `_asdict_inner` in `diagnostics`, ~374 000 in `combined`.
2. Il **GC gen2** è il secondo costo e cresce con gli oggetti vivi:

   | Mark | Oggetti tracciati, `diagnostics` | Oggetti tracciati, `combined` |
   |---|---:|---:|
   | 1000 | 355 k | 493 k |
   | 5000 | 761 k | 1,50 M |
   | 9000 | 1,22 M | 2,62 M |

   La pausa gen2 massima per finestra da 1000 cicli sale da 38,6 a 327,6 ms in `diagnostics` e da 83 a 699 ms in `combined`.
3. La **deduplica dei fill** con frozenset è il terzo costo, solo con i fill. Checkpoint più feedback salgono da ~5,5 a ~38 ms per ciclo. Ogni `apply_execution_response` valida l'intero set e l'unione lo copia: O(F) per risposta, sia live sia nella proiezione.
4. **Riconciliazione e checkpoint v3** restano piatti (G2 ha funzionato), tranne la parte dovuta al frozenset dei fill. **OMS, Paper, Risk e Quote** sono trascurabili.
5. I **reject** (`rejected_since` più gli input Risk) crescono da 0,2 a 0,6 ms con 1227 reject: oggi non è un problema di costo, ma è O(R) per ciclo.

## 2. Violazioni assolute (loop non temporizzato)

| Run | > 65 ms | > 120 ms | > 250 ms | p99 ultima finestra da 1000 cicli |
|---|---:|---:|---:|---:|
| `diagnostics` 9000 | 4362 | 844 | 446 | 444 ms |
| `combined` 9000 | 7536 | 6074 | 2678 | 1032 ms |

Questi sono confronti del loop, non violazioni delle deadline route/feedback temporizzate.

## 3. Memoria

Dettaglio per struttura in `MEMORY_OWNERSHIP_MAP.md`.

| | `diagnostics` 1000 / 5000 / 9000 | `combined` 1000 / 5000 / 9000 |
|---|---|---|
| RSS del processo (MiB) | 190 / 318 / 469 | 234 / 553 / 909 |
| Oggetti tracciati dal GC | 355 k / 761 k / 1,22 M | 493 k / 1,50 M / 2,62 M |
| Journal DB (MB) | 22,4 / 113,5 / 204,5 | 35,8 / 183,7 / 330,0 |
| Restart (`restore_owners`, processo nuovo): tempo | 1,4 / 12,6 / 20,2 s | 3,7 / 45,7 / **115,2 s** |
| Restart: picco di processo | 425 / 1362 / **2159** MiB | 694 / 2448 / **4115** MiB |
| Replay + halt nel processo live | 23,9 s + 5,2 s, picco 1853 MiB | 120,4 s + 10,0 s, picco 3369 MiB |

- **Chi trattiene la storia**, in ordine di dimensione esclusiva (`sys.getsizeof`) per `combined` a 9000 cicli:

  | Radice | MiB |
  |---|---:|
  | proiezione v3 | 70,7 |
  | registry / retired / settled | 60,4 |
  | audit live | 41,5 |
  | stato di riconciliazione | 30,4 |
  | Paper | 13,0 |
  | store live | 7,3 |
  | prefisso del journal | 6,6 |

  tracemalloc conferma che il primo sito di crescita è la decodifica della proiezione (`state_codec.py`).
- **`gc.get_referrers`.** Ogni ordine OMS storico è trattenuto **sia** dallo store **sia** da un'`AuditEntry`; ogni risposta Paper è in `paper.execution_responses` **e** in `recon.paper_by_id`. Rimuovere solo uno dei contenitori non libera memoria.
- **Restart superlineare con i fill.** In `combined` il replay costa 3,7 → 45,7 → 115 s: il frozenset dei fill è O(F) per risposta anche nel replay, quindi O(F²) totale.
- **Cache di modulo `VerifiedMemo`.** Riempite durante halt e restart, con un budget totale di 256 MiB; restano residenti dopo il replay.

## 4. Ordine degli interventi deciso dalla misura

1. **Diagnostica**: D-LR-1a subito, D-LR-1 strutturale. È il costo dominante e senza rischio per gli owner.
2. **Retirement fisico + deduplica dei fill** (D-LR-2 + D-LR-3): riduce gli oggetti vivi (quindi il GC) e il costo O(F) dei fill.
3. **Replay streaming** (D-LR-4): picco di restart 2,2–4,1 GiB a 9000 cicli, lineare o superlineare.
4. **GC** (D-LR-7): rimisurato dopo 1–3; vedi gli esperimenti preliminari più sotto.
5. **Reject e trade ID** (D-LR-5 / D-LR-6): oggi piccoli; necessari per sessioni con molti reject o molti trade.

Coincide con l'ordine preferito del mandato. Nessuna modifica era motivata dalla misura.

## 5. GC: esperimenti preliminari (solo harness, B5)

Workload `diagnostics`, 9000 cicli, policy applicate nello slack fra cicli; risultati in `results/PHASE_A_SUMMARY.json` → `gc_experiments`.

| Policy | Loop p50 / p99 / max (9000 cicli) | Cicli > 250 ms | Ultima finestra da 1000: p99 / max gen2 | RSS finale | Costo nello slack (p99 / max) | Oggetti liberati all'`unfreeze` finale |
|---|---|---:|---|---:|---|---:|
| standard | 65,5 / 366,4 / 552,5 | 386 | 448,1 / 378,6 ms | 344 MiB | — | 405 035 |
| `freeze` dopo bootstrap | 62,2 / 293,5 / 369,3 | 286 | 318,9 / 237,2 ms | 346 MiB | 0 | 405 240 |
| `collect(1)` + `freeze` ogni 100 cicli | 56,2 / **121,7** / **181,3** | **0** | 145,6 / **6,8 ms** | 347 MiB | 0,6 / 0,6 ms | 420 908 |
| `collect(2)` ogni 100 cicli nello slack | 65,1 / 349,5 / 421,9 | 379 | 378,4 / 295,8 ms | 344 MiB | 250 / 250 ms | 405 035 |

**Lettura.**

- **Freeze periodico.** Elimina le pause gen2 lunghe: la gen2 massima scende da 379 a 7 ms e non resta nessun ciclo sopra 250 ms, senza variazione di RSS.
  - **Limite di perdita misurato.** All'`unfreeze` finale si liberano ~15 900 oggetti in più rispetto allo standard. È garbage ciclico creato prima di un freeze e diventato irraggiungibile dopo: circa 1,8 oggetti per ciclo. In una sessione lunga va limitato, ad esempio con un `unfreeze` + `collect` periodico in un momento di slack ampio, oppure va accettato con una misura.
- **Gen2 programmata nello slack.** Non aiuta: le raccolte automatiche continuano a scattare dentro il ciclo, e quelle nello slack costano fino a 250 ms.
- **Il freeze non riduce la crescita dovuta alla diagnostica.** Il p50 sale comunque da ~18 a ~104 ms. Cura il sintomo GC, non la crescita della storia.

Per questo la mitigazione GC (D-LR-7) è proposta come **ponte** solo dopo o insieme a D-LR-1a, e va rimisurata dopo il retirement fisico. Questi sono risultati dell'harness: il runner di produzione non è stato modificato.

## 6. Limiti di questa misura

- Workload costruito e non temporizzato; un solo host (Windows, 16 core logici). Durante le run non c'erano altri benchmark, ma il carico desktop non è stato campionato come nel consolidamento.
- Le dimensioni con `sys.getsizeof` sottostimano il costo reale dell'allocatore; l'ordinamento coincide con tracemalloc.
- Il probe di restart gira su una copia byte-per-byte del journal, in un processo nuovo e in serie con il processo misurato: non tocca la sessione. La sua memoria sull'host può influire sul ciclo successivo al mark, ma non sui tempi dentro i mark.
- `_seen_trade_ids` (Paper) e la crescita dei reject sono misurati solo con ≤ 2 trade per ciclo e 1227 reject in 9000 cicli.
- Non sono misurati: il feed live (`MexcCausalDriver`), la costruzione delle feature, l'evidenza del trial su file.
