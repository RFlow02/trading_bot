# Recovery v1 — R1-F.1: Performance & Storage Optimization

Baseline `fd8f24526be8291d837373cf8e19e9ea129abda5`, branch `master`;
Paper offline, seriale, single-writer. Misure del 2026-10-08.
La specifica corrente e le istruzioni utente governano il task; report storici
e acceptance restano riferimenti. Nessuna modifica frozen o R1-E.

## Risultato e confine della garanzia

Scelta A: checkpoint atomico dopo **ogni** ciclo, audit incrementale completo,
digest del prefisso calcolato in streaming e witness dell'intero stato live
validato tramite le primitive frozen. Stesso protocollo START → PREPARED →
FEEDBACK → CHECKPOINT. Nessuna tail viene ignorata o eseguita.

Il formato v1 rimane leggibile, quello v2 richiede scelta esplicita dalla prima
cattura della sessione. Non sono riscritti database o record esistenti.
La ricostruzione restituisce owner isolati equivalenti al checkpoint storico,
senza chiamare Paper o aprire RUNNING. Nessuna dichiarazione di safe restart,
crash-safety dell'intero sistema, exactly-once Accounting o production readiness.

## Benchmark baseline e metodo

Prima delle modifiche al bridge sono state registrate **9 misure baseline**:
40/80/160 cicli, tre ripetizioni indipendenti per dimensione. La copia della
baseline contiene gli stessi byte originali R1-F; il benchmark usa Paper, OMS,
Risk, Accounting e SQLite reali. Il database nasce in una directory temporanea
per ogni nuovo processo Python, con un solo writer, e viene chiuso/riaperto
prima del restore. Gli stessi 9 workload sono stati ripetuti dopo la modifica.

Le prove a **320 sono state interrotte per richiesta dell'utente**; i risultati
parziali non sono usati. Nessuna misura o estrapolazione presentata come prova
a 320/640/1000. Le prime misure di calibrazione/profiling non entrano nelle
tabelle: tutti i dati comparati appartengono al metodo `benchmark_version=2`.

Hardware: AMD Ryzen 7 7800X3D, 8 core / 16 processori logici,
33,328,836,608 byte RAM; Windows 11 build 26300, Python 3.14.7, SQLite 3.50.4.
40/80: ripetizioni sequenziali. 160: tre processi concorrenti indipendenti su
entrambi i codici. Ogni SQLite resta single-writer. CPU e disco condivisi
possono influenzare wall time e COMMIT: il confronto conserva la stessa
politica; il raddoppio 80→160 cambia scheduling e non stima un esponente puro.

Workload deterministico: mercato alternato ogni sei cicli, eventi reali di
fill parziale iniziale e successive quantità 0.1 ogni venti cicli quando
esiste un ordine attivo; ACK, CANCEL, WAIT e NOOP; kill switch negli ultimi
tre cicli. Target Paper `1040 + 40*i`, tempi locali `5000 + 2*i` e `5001 + 2*i`,
ID stabili per ciclo. Nessuna modifica a strategie/formule. Ogni cattura v2
è preceduta dal confronto completo live/proiezione frozen; il benchmark
confronta poi **tutti** gli owner dopo il restore e il digest finale coincide
nelle nove coppie prima/dopo, oltre a byte/tipi audit, ordini, indici e fill.

Definizioni delle misure:

- Tabelle: mediana di tre misure per dimensione. P95: nearest rank sul tempo
  dei cicli di ciascuna ripetizione, poi mediana dei tre p95; non p95 pooled.
- MB = 1,000,000 byte; MiB = 1,048,576 byte. SQLite = dimensione reale del file
  dopo COMMIT, senza VACUUM; payload = byte UTF-8 del JSON canonico, senza
  overhead SQLite. Byte/ciclo = somma payload / numero cicli, inclusa genesis.
- Recovery/ciclo = begin + setup callback + callback R1-D/E completi + checkpoint.
  Engine = step/carry reali meno callback completi: OMS/Risk/Quote/Paper/Integration.
  CPU loop = CPU del processo durante l'intero loop, inclusi input ed engine.
- Checkpoint = cattura + storia + proiezione + serializzazione + append/COMMIT.
  Validazione = checkpoint meno append; append include canonicalizzazione,
  controlli, BEGIN/INSERT/COMMIT. COMMIT SQLite misura separatamente la chiamata
  nativa che completa la transazione. Strumentazione delega al codice reale.
- Restore = `restore_owners()` dopo chiusura/riapertura, escluso il confronto
  esterno dei risultati. Il codice di restore effettua i suoi confronti normali.
- Picco = `GetProcessMemoryInfo.PeakWorkingSetSize` del singolo processo dalla
  nascita, letto dopo restore e confronto completo, prima dell'aggregazione.
  Include Python/import/SQLite/owner live e ricostruiti; esclude altri processi
  e cache kernel. Nessun tracemalloc; non è il massimo globale della macchina.
- Record/payload letti = contatori di `_read_checked`, incluso controllo iniziale;
  byte API decodificati, **non** misura del traffico fisico del disco. Query SQL
  finale di aggregazione esclusa da questi contatori. Nessun timeout o limite
  prestazionale è usato come condizione di correttezza.

## Profiling e causa del costo

Audit completo finale, ordini storici, indici e registro fill hanno gli stessi
byte prima/dopo; le misure seguenti sono la storia cumulativa effettiva degli
owner e non un audit ridotto. Il registro fill usa i DTO delle risposte originali.

| Cicli | Audit completo byte / voci | Ordini byte / numero | Indici byte | Registro fill byte / numero |
| ---: | ---: | ---: | ---: | ---: |
| 40 | 72,117 / 100 | 2,893 / 7 | 288 | 1,021 / 3 |
| 80 | 144,404 / 199 | 5,761 / 14 | 575 | 1,361 / 4 |
| 160 | 282,861 / 388 | 11,101 / 27 | 1,108 | 2,381 / 7 |

R1-F copiava tutto questo audit in ogni checkpoint. Con delta medi limitati,
la somma delle copie dell'audit cresce quadraticamente; i checkpoint includono
anche ordini/indici/dedup/Accounting/Risk già derivabili dalla storia completa.
Il costo non viene eliminato cancellando ordini o fill: v2 conserva tutte le
voci audit e i batch originali e ricostruisce gli stessi owner storici.

| Cicli | read checked / record letti | history / proiezioni | prefix calls R1-F → R1-F.1 | Record dopo reopen inclusi nel totale |
| ---: | ---: | ---: | ---: | ---: |
| 40 | 82 / 6,440 | 80 / 40 | 1,600 → 40 | 6,923 |
| 80 | 162 / 25,680 | 160 / 80 | 6,400 → 80 | 26,643 |
| 160 | 322 / 102,560 | 320 / 160 | 25,600 → 160 | 104,483 |

Per n cicli: `_history` 2n, proiezioni n, record letti `4n²+n`, chiamate di
lettura `2n+2`; riapertura/restore aggiunge tre letture di tutti `4n+1` record,
una history e una proiezione. Questi controlli restano invariati.
Baseline: n² chiamate `_prefix_digest` nel loop, con
`(2/3)n(n+1)(2n+1)` metarecord serializzati/hashati. Ogni vecchio checkpoint
ricalcolava il prefisso già incluso nelle verifiche degli altri checkpoint.
Il numero di metarecord ripetuti è cubico; il costo in byte pesa anche la
dimensione crescente dei vecchi payload, quindi non va equiparato al solo
conteggio delle righe. A 160: 25,600 chiamate e 5,512,640 metarecord.

V2: una scansione streaming per history, senza riavvolgere ogni prefisso;
una seconda passata lineare per il digest scritto nel nuovo checkpoint.
Nel loop: n chiamate `_prefix_digest`, `6n²+3n` metarecord hashati;
a 160 sono 160 chiamate e 154,080 metarecord. Durante restore una sola
passata history verifica tutti i prefissi precedenti.

Non si saltano le letture/validazioni della storia: il contratto seriale non
dimostra esclusività fra processi né immutabilità esterna del database.
Una cache persistente o un cursore fidato richiederebbe un nuovo confine di
ownership/integrità. Nessuna di queste garanzie viene simulata in R1-F.1.

## Alternative considerate

| Criterio | A: checkpoint per ciclo compatto | B: checkpoint periodici + evidenza completa per ciclo |
| --- | --- | --- |
| Completamento | Lo stesso checkpoint atomico chiude ogni ciclo. | Occorrerebbe un nuovo record completo che attesti ogni ciclo senza checkpoint. |
| Audit e owner | Delta audit completo + witness, genesis e batch già presenti; stessa proiezione frozen. | I dati mancanti andrebbero comunque salvati nel record per ciclo e proiettati nella tail. |
| Tail | Sempre rifiutata, stesso fail-closed R1-F. | Nuovo classificatore e ripresa della tail da dimostrare in ogni finestra. |
| Costi | Elimina copie e prefix rescans; misurabile sullo stesso protocollo. | Scrivere soltanto ogni N cicli lascerebbe tail rifiutate; N arbitrario non è una soluzione. |
| Complessità | Versione payload, delta manifest, hash streaming; nessun nuovo servizio. | Nuovo protocollo di completion/replay, autorizzazioni e prove oltre il task. |

Scelta **A**, dimostrata quantitativamente nelle tabelle. B non è implementata;
nessun beneficio ipotetico di B è riportato come misurato. Nessuna frequenza
arbitraria di checkpoint, framework, ORM, registry nuovo o dipendenza nuova.

## API, formato e modifiche effettive

`state_bridge.py:370` — `record_state_checkpoint(..., payload_version=1)`:
nuovo parametro finale keyword-only. Default v1 preserva i caller precedenti;
`payload_version=2` sceglie il percorso ottimizzato dalla prima cattura.
Booleani, versioni sconosciute e cambi di formato nella stessa sessione
sollevano `JournalCompatibilityError` senza append; nessuna migrazione.
`restore_owners()` ha firma invariata e verifica esplicitamente la versione.

Schema SQLite e record R1-D/E/genesis/START restano v1 e invariati.
Record checkpoint: stessi metadati session/checkpoint/cycle/covered_sequence,
configuration_fingerprint, covered_prefix_sha256 e state_sha256; cambia
soltanto `version=2` e il contenuto esplicito di `state`:

```json
{
  "audit": {"from_entry": 0, "to_entry": 2, "entries": ["DTO completi, in ordine"]},
  "owners_sha256": "SHA-256 dello stato completo live validato"
}
```

Esempio schematico: entries reali sono i DTO completi `codec.audit_payload`,
senza conversioni numeriche o perdita di WAIT/NOOP. `from_entry` è il conteggio
già confermato, `to_entry = from_entry + len(entries)`; indice relativo a questa
sessione, incluso intervallo vuoto legittimo. Audit e witness sono un solo
append/COMMIT. Il writer verifica che il prefisso audit già confermato non sia
stato modificato e confronta **prima** lo snapshot completo con la proiezione
frozen. Lo stesso witness copre ordini, indici, audit, Accounting/cost basis,
dedup, RiskLatch/baseline, ID generator e clock locale.

`state_bridge.py:155` verifica ogni manifest/hash/prefisso e concatena i delta
una sola volta; espande solo il candidato più recente in memoria.
`state_bridge.py:293` riusa la stessa proiezione di transizioni frozen su owner
nuovi: genesis/fee/Decimal context + preparati/feedback + audit completo.
Il latch finale deriva dalla decisione durevole e le baseline dalla genesis;
il risultato completo deve corrispondere al witness. Nessun replay operativo
di Quote/Risk/Paper, nessuna nuova logica di dedup.

`state_bridge.py:59` mantiene il digest identico al root canonico v1
`{"records":[...]}`: serializza ogni metarecord una volta nella scansione,
clona il contesto SHA e aggiunge la chiusura per ogni verifica. Test di
equivalenza bit per bit su tutti i prefissi e caratteri escapati/ID grandi.
SHA-256 resta checksum di consistenza, **non autenticazione**: la riscrittura
intenzionale di storia e tutti i digest non è coperta. Genesis fidata esterna
e RiskConfig verificata restano precondizioni esplicite.

File esistente modificato: `recovery/recovery_files/state_bridge.py` (78 linee
aggiunte, 15 rimosse, saldo +63; nessuna modifica a state_codec o journal).
File aggiunti:

- `recovery/recovery_tests/test_state_bridge_optimization.py`: 26 test TestCase,
  inclusi i 17 scenari originali ripetuti con selettore fixture sul vero API v2.
- `recovery/recovery_benchmarks/benchmark_state_bridge.py`: harness riproducibile.
- `docs/RECOVERY_V1_R1_F1_BENCHMARK_RESULTS.json`: tutte le 18 misure grezze,
  ambiente, scheduling e identità degli otto problemi preesistenti.
- `docs/RECOVERY_V1_R1_F1_PERFORMANCE.md`: questo report.

## Garanzie conservate, finestre di crash e test

| Finestra | Risultato/test v2 |
| --- | --- |
| C01 dopo START | Tail senza checkpoint rifiutata, nessun fallback allo snapshot precedente. |
| C02 dopo PREPARED / routing | Tail rifiutata; COMMIT intent non prova esito Paper. |
| C03 / F02 dentro advance_to | Fault dopo effetto reale Paper, risposta non restituita; runtime invalidato e tail rifiutata. Reconciliation necessaria, finestra non recuperabile dal bridge. |
| C04 feedback confermato prima applicazione | Batch durevole ma tail rifiutata; nessun fill dichiarato già contabilizzato. |
| C05 durante OMS/Accounting | Fault dopo mutazioni reali con snapshot non carried; stato parziale rifiutato. |
| C06 dopo carry, prima checkpoint | Anche ciclo apparentemente completo senza checkpoint è tail rifiutata. |
| C07 COMMIT negato o ACK perso | Errore propagato, nessun retry; lettura indipendente/riapertura distingue ID assente o confermato. Nessun successo fittizio. |
| C08 processo ucciso prima/dopo COMMIT | SQLite reale: prima tail rifiutata, dopo owner completi equivalenti; non ripristina Paper né autorizza RUNNING. |

Differential cross-process dopo distruzione degli owner originali, inclusa
storia reale con WAIT/NOOP. Trappole su submit_place/submit_cancel/advance_to e
route durante restore dimostrano assenza di routing. Owner separati e ripetibili;
Accounting/cost basis e Decimal esatti, counter >2^53, baseline UNAVAILABLE,
config/genesis e clock/context/indici/provenienza, hard-stop latch conservato.
Fill identici duplicati passano al dedup frozen; quantità/prezzo/tempo/reason
e ownership incompatibili falliscono prima della proiezione dedup.

Delta mancante/duplicato/riordinato/alterato sono rifiutati anche ricalcolando
state_sha256 e conteggi del manifest; modifica di NOOP rilevata dal witness
completo, revisione del prefisso audit live rifiutata prima dell'append.
Journal assente/incompleto/alterato, gap/sessione estranea/record sconosciuto,
versioni miste, gate chiuso e RUNNING irraggiungibile hanno test espliciti.

Validazione nell'ordine richiesto, su copia isolata dei byte di lavoro:

| Esecuzione | Risultato reale |
| --- | --- |
| Tutta Recovery, unittest discovery | 122 test OK, 18.197 s. |
| Frozen OMS/Paper/Accounting/Risk/Integration, pytest | 1,139 test + 624 subtest OK, 2.66 s. |
| `python -B run_tests.py`, runner invariato | 2,858 test, 219.692 s; 2 FAIL + 6 ERROR preesistenti, nessuna nuova regressione. |
| Differential / crash / fault v2 dopo il runner | 26 test OK, 7.187 s; inclusi process death, cross-process e SQLite reale. |
| Producer originale fd8f245 in processo separato → restore R1-F.1 | Owner completi uguali; byte del database v1 invariati. |
| Benchmark comparativo | 9 baseline + 9 ottimizzati, tutte le coppie equivalenti. |

Problemi Research separati: pin Windows 26200 contro host 26300;
il confronto delle otto intestazioni ERROR/FAIL con il log precedente R1-F
coincide esattamente. Pin e test invariati, nessuna esclusione o skip:

- `ERROR: unittest.case.FunctionTestCase (test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop)`
- `ERROR: unittest.case.FunctionTestCase (test_failed_trials_retained_without_replacement_exactly_two_rounds)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial)`
- `ERROR: unittest.case.FunctionTestCase (test_repeated_deep_error_has_precedence_over_coverage_evidence)`
- `ERROR: unittest.case.FunctionTestCase (test_smoke_runs_exactly_two_fresh_instances_not_evidence)`
- `FAIL: unittest.case.FunctionTestCase (test_source_pins_checked_before_exchange_factory)`
- `FAIL: unittest.case.FunctionTestCase (test_config_rejects_changed_source_and_hidden_snapshot_retries)`

I primi sette sono in `research/research_tests/test_mexc_book_coverage_runner.py`;
l'ultimo in `research/research_tests/test_mexc_reconnect_lifecycle.py`.
La suite generale **non è verde**; le suite pertinenti e i test nuovi sono verdi.

## Benchmark prima/dopo

Riduzione assoluta = baseline − ottimizzato; un valore negativo indica
peggioramento osservato. Percentuali calcolate sulle mediane, non arrotondate
prima del calcolo. Raw data e tutti i campi sono nel JSON allegato.

| Cicli | Metrica | R1-F | R1-F.1 | Riduzione assoluta | Riduzione % |
| ---: | --- | ---: | ---: | ---: | ---: |
| 40 | SQLite MB | 2.043904 | 0.393216 | 1.650688 | 80.76% |
| 40 | Payload byte/ciclo | 49,163.22 | 8,128.62 | 41,034.60 | 83.47% |
| 40 | Recovery medio ms/ciclo | 141.910 | 57.322 | 84.588 | 59.61% |
| 40 | Checkpoint medio ms | 67.019 | 24.297 | 42.722 | 63.75% |
| 40 | Restore ms | 264.584 | 49.903 | 214.681 | 81.14% |
| 40 | Picco processo MiB | 63.695 | 48.922 | 14.773 | 23.19% |
| 80 | SQLite MB | 7.016448 | 0.765952 | 6.250496 | 89.08% |
| 80 | Payload byte/ciclo | 85,966.74 | 8,036.11 | 77,930.62 | 90.65% |
| 80 | Recovery medio ms/ciclo | 585.121 | 84.773 | 500.348 | 85.51% |
| 80 | Checkpoint medio ms | 293.619 | 39.651 | 253.968 | 86.50% |
| 80 | Restore ms | 1,246.313 | 97.004 | 1,149.310 | 92.22% |
| 80 | Picco processo MiB | 100.523 | 51.816 | 48.707 | 48.45% |
| 160 | SQLite MB | 25.739264 | 1.478656 | 24.260608 | 94.26% |
| 160 | Payload byte/ciclo | 159,269.61 | 7,943.07 | 151,326.53 | 95.01% |
| 160 | Recovery medio ms/ciclo | 3,760.160 | 171.376 | 3,588.784 | 95.44% |
| 160 | Checkpoint medio ms | 1,903.414 | 87.439 | 1,815.975 | 95.41% |
| 160 | Restore ms | 9,505.299 | 239.197 | 9,266.102 | 97.48% |
| 160 | Picco processo MiB | 239.734 | 57.426 | 182.309 | 76.05% |

Tempi separati e CPU reale:

| Cicli | Metrica | R1-F | R1-F.1 | Riduzione assoluta | Riduzione % |
| ---: | --- | ---: | ---: | ---: | ---: |
| 40 | Recovery p95 ms | 336.653 | 79.905 | 256.748 | 76.26% |
| 40 | Begin medio ms | 62.316 | 19.073 | 43.243 | 69.39% |
| 40 | Validazione checkpoint media ms | 59.738 | 17.920 | 41.819 | 70.00% |
| 40 | Append checkpoint medio ms | 7.432 | 6.520 | 0.913 | 12.28% |
| 40 | COMMIT SQLite checkpoint medio ms | 6.163 | 5.813 | 0.350 | 5.68% |
| 40 | Engine medio ms/ciclo | 0.721 | 0.880 | -0.159 | -22.08% |
| 40 | CPU intero loop s | 4.844 | 1.312 | 3.531 | 72.90% |
| 40 | CPU restore ms | 265.625 | 62.500 | 203.125 | 76.47% |
| 80 | Recovery p95 ms | 1,657.518 | 129.107 | 1,528.411 | 92.21% |
| 80 | Begin medio ms | 278.794 | 31.034 | 247.760 | 88.87% |
| 80 | Validazione checkpoint media ms | 285.488 | 33.281 | 252.207 | 88.34% |
| 80 | Append checkpoint medio ms | 8.239 | 6.684 | 1.555 | 18.88% |
| 80 | COMMIT SQLite checkpoint medio ms | 6.034 | 5.977 | 0.057 | 0.94% |
| 80 | Engine medio ms/ciclo | 0.709 | 0.870 | -0.161 | -22.68% |
| 80 | CPU intero loop s | 44.109 | 4.781 | 39.328 | 89.16% |
| 80 | CPU restore ms | 1,250.000 | 93.750 | 1,156.250 | 92.50% |
| 160 | Recovery p95 ms | 12,494.253 | 294.591 | 12,199.662 | 97.64% |
| 160 | Begin medio ms | 1,840.873 | 66.987 | 1,773.886 | 96.36% |
| 160 | Validazione checkpoint media ms | 1,892.319 | 77.014 | 1,815.305 | 95.93% |
| 160 | Append checkpoint medio ms | 11.207 | 10.384 | 0.823 | 7.34% |
| 160 | COMMIT SQLite checkpoint medio ms | 7.245 | 9.205 | -1.960 | -27.05% |
| 160 | Engine medio ms/ciclo | 0.796 | 0.928 | -0.132 | -16.59% |
| 160 | CPU intero loop s | 568.766 | 20.672 | 548.094 | 96.37% |
| 160 | CPU restore ms | 8,781.250 | 187.500 | 8,593.750 | 97.86% |

Storage, letture API e lavoro di hashing:

| Cicli | Metrica | R1-F | R1-F.1 | Riduzione assoluta | Riduzione % |
| ---: | --- | ---: | ---: | ---: | ---: |
| 40 | Payload totali byte | 1,966,529 | 325,145 | 1,641,384 | 83.47% |
| 40 | Checkpoint medio byte | 43,384.4 | 2,349.8 | 41,034.6 | 94.58% |
| 40 | Checkpoint massimo byte | 76,337 | 4,604 | 71,733 | 93.97% |
| 40 | Payload letti nel loop MB | 57.150116 | 13.478160 | 43.671956 | 76.42% |
| 40 | Metarecord hashati nel loop | 88,560 | 9,720 | 78,840 | 89.02% |
| 80 | Payload totali byte | 6,877,339 | 642,889 | 6,234,450 | 90.65% |
| 80 | Checkpoint medio byte | 80,284.1 | 2,353.5 | 77,930.6 | 97.07% |
| 80 | Checkpoint massimo byte | 151,806 | 4,604 | 147,202 | 96.97% |
| 80 | Payload letti nel loop MB | 386.928000 | 52.206744 | 334.721256 | 86.51% |
| 80 | Metarecord hashati nel loop | 695,520 | 38,640 | 656,880 | 94.44% |
| 160 | Payload totali byte | 25,483,137 | 1,270,892 | 24,212,245 | 95.01% |
| 160 | Checkpoint medio byte | 153,644.4 | 2,317.8 | 151,326.5 | 98.49% |
| 160 | Checkpoint massimo byte | 296,235 | 4,613 | 291,622 | 98.44% |
| 160 | Payload letti nel loop MB | 2,801.365425 | 205.306635 | 2,596.058790 | 92.67% |
| 160 | Metarecord hashati nel loop | 5,512,640 | 154,080 | 5,358,560 | 97.20% |

Regressioni osservate: engine +0.159/+0.161/+0.132 ms per ciclo rispettivamente
a 40/80/160 (+22.08/+22.68/+16.59%); COMMIT SQLite del checkpoint a 160
da 7.245 a 9.205 ms (+1.960 ms, +27.05%). Codice engine/frozen invariato:
questa misura non isola scheduling, GC e contention; la causa delle oscillazioni
non viene attribuita con certezza. Sono riportate senza nasconderle. L'append
complessivo e i costi Recovery migliorano anche a 160. Le misure sono
instrumentate, non un throughput di produzione; transazioni SQLite e componenti
frozen non sono simulate.

## Crescita osservata e complessità residua

| Metrica | R1-F 80/40 | R1-F.1 80/40 | R1-F 160/80 | R1-F.1 160/80 |
| --- | ---: | ---: | ---: | ---: |
| SQLite byte | 3.433× | 1.948× | 3.668× | 1.930× |
| Payload totali | 3.497× | 1.977× | 3.705× | 1.977× |
| Recovery ms/ciclo | 4.123× | 1.479× | 6.426× | 2.022× |
| CPU intero loop | 9.106× | 3.643× | 12.894× | 4.324× |
| Restore ms | 4.710× | 1.944× | 7.627× | 2.466× |
| Picco processo | 1.578× | 1.059× | 2.385× | 1.108× |

Nel workload misurato v2 conserva una crescita del file circa proporzionale
ai cicli e riduce materialmente CPU, memoria e restore. Non è una prova
universale di complessità lineare: volume/eventi per ciclo e corpi DTO possono
crescere; i tempi 160 risentono dei tre processi concorrenti. Nessun risultato
per 320/640/1000 viene dedotto da queste proporzioni.

Rimangono due scansioni complete nel loop e una proiezione frozen per ogni
checkpoint. Con record medi limitati, i record visitati complessivamente
sono quadratici; il costo delle ricerche AuditTrail frozen può essere superiore
in storie sfavorevoli. Il capture materializza ancora lo stato completo per
il confronto e il witness. Nessuna cache mutable parallela agli owner.
La history conserva i DTO della storia e un solo audit concatenato; il restore
legge tre volte il journal per il contratto DurableJournal già esistente.
Conservare queste verifiche costa lavoro, ma evita di introdurre un confine
fidato non dimostrato. Nessuna retention, compattazione o eliminazione di
ordini storici/fill: informazioni necessarie alla futura reconciliation mantenute.

## Gap residui per Recovery A e stato Git

F02 e verità autorevole di Paper restano aperti: nessuno stato interno Paper,
queue/eventi/clock/sequenze/ordini attivi Paper è ripristinato. Nessuna risposta
non restituita da advance_to viene inventata. Global fill consistency copre
soltanto i feedback osservati in questa sessione/journal; non copre altri journal
o effetti Paper mancanti. Batch durevole non equivale a fill già contabilizzato.

Recovery A deve verificare reconciliation autorevole, ownership esclusiva
effettiva e gestione delle tail irrisolte, persistenza/provenienza fidata della
genesis, binding delle configurazioni future e autorizzazione reale del Gate.
Nessun CANCEL-only, resume automatico, restore Paper o apertura RUNNING.
Compatibilità v2 richiede l'intero prefisso/genesis: nessuna abbreviazione della
storia o conversione in place viene fornita.

Diff verificato: nessun frozen, R1-E, runner, strategia/formula o configurazione
modificato. Hash verificati su tutti i 396 file tracked originali (tranne il solo
bridge nell'incremento consegnato) e i 135 file runtime; 500 path distinti
protetti considerando le sovrapposizioni. Le modifiche utente preesistenti a
`market_universe_updated.py` e `run_tests.py` sono preservate byte per byte.
Al termine della validazione: hook post-commit invariato, index vuoto e
HEAD fd8f245 invariato. La successiva istruzione utente "committa" autorizza
il commit dei soli cinque file R1-F.1; il normale hook post-commit rimane
attivo per la pubblicazione su GitHub. Le modifiche utente restano escluse.
