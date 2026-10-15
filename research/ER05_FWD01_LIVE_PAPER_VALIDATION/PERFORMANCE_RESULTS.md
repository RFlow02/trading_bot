# Risultati delle prestazioni

Mediane di due ripetizioni, stesso workload e output richiesti. Su APR si osserva un piccolo rallentamento mediano;
la variabilità fra ripetizioni non consente di attribuirlo con sicurezza a una singola componente:

| Mercato | Ripetizioni | Wall baseline s | Wall candidato s | Speedup | CPU s | Picco RSS MiB |
|---|---:|---:|---:|---:|---:|---:|
| ETH/USDT | 2 | 122.626 | 76.347 | 1.606× | 121.445 → 75.984 | 174.1 → 173.5 |
| APR/USDT | 2 | 45.494 | 46.542 | 0.977× | 45.289 → 46.359 | 161.2 → 159.7 |

| Mercato | Eventi replay | Eventi/s baseline → candidato | Decisioni/s baseline → candidato |
|---|---:|---:|---:|
| ETH/USDT | 534631 | 4360 → 7003 | 9.79 → 15.72 |
| APR/USDT | 72510 | 1594 → 1558 | 26.40 → 25.80 |

SUMMARY.json, ORDERS.json e TRACE.jsonl.gz sono byte-identici in ogni coppia. Il target complessivo **3× non è raggiunto**.
Il book viene ancora validato con gli owner congelati; parsing, generazione di viste e audit restano costi dominanti.
La coda isolata da 5.000 eventi passa da 1.094,580 a 22,239 ms (~49,2×), con digest identico.
Questo numero NON è lo speedup dell'intera simulazione. Gli altri microbenchmark non giustificano ulteriori affermazioni di miglioramento.

Recovery, 100 cicli identici senza fill, conteggio del solo percorso online:

| Lavoro | Baseline | Incrementale |
|---|---:|---:|
| Righe analizzate da _history | 40.100 | 400 |
| Massimo righe nuove per chiamata | 400 | 3 |
| Cicli proiettati | 5.050 | 100 |
| Massimo cicli proiettati/checkpoint | 100 | 1 |

I due witness finali coincidono. Le misure strumentate di conteggio non sono una stima dei budget fisici della sessione target.
La serializzazione/digest dello stato completo, gli indici di identità e il confronto con Paper restano dipendenti dalla storia.
Il prefisso verificato contiene al massimo 64 MiB di payload; questo è un limite logico, NON un limite di RSS totale.

Latenze a100 cicli misurate con hook separati, workload identico senza fill, witness uguali:

| Stadio | Media baseline ms | Media incrementale ms | p99 baseline → incrementale ms |
|---|---:|---:|---:|
| checkpoint_total | 31.927 | 27.114 | 84.328 → 75.672 |
| commit_RECOVERY_STATE_CHECKPOINT | 1.945 | 1.947 | 6.136 → 5.505 |
| start_total | 10.118 | 2.632 | 48.151 → 4.463 |

Gli stadi sono inclusivi e la strumentazione aggiunge overhead: non sommare i tempi, né usarli per qualificare il loop live.

Traiettoria sintetica completata: **2000 cicli**, 8001 righe durevoli.
Wall 3670.094 s; CPU 3641.859 s; picco RSS 827.1 MiB.
Blocco loop p99 **1775.477 ms**; media primo decile 58.574 ms, ultimo 1538.020 ms.
Questi numeri **non qualificano** il vincolo p99 ≤250 ms e degrado ≤20%.
Il fixture lascia esposizione attiva: halt pulito negato e quarantena HALT_NOT_CLEAN, come richiesto dalla sicurezza.
Non è una sessione drenata, un profilo E3B-4 o una prova economica.

Una precedente traiettoria con trade sintetici si è fermata a 1.113 cicli per SESSION_DRAWDOWN_LIMIT.
È conservata come arresto di sicurezza; non è stata reinterpretata come prova completata. Il successivo fixture senza fill isola cancel/replace, con Risk invariato.

Scelta tecnica: Python ottimizzato. Una libreria numerica non rimuove i costi di DTO, Decimal e contratti.
Una componente Rust/C richiederebbe provare equivalenza delle serializzazioni e mantenere build/ABI Windows; non c'è evidenza di un beneficio netto
che giustifichi tale migrazione in questa patch. Nessun toolchain o dipendenza è stato installato.
