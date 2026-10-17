# Journal con dizionario fisso (contenitore 7): prototipo e risultati

**Branch:** `proto/journal-dictionary`, isolato e basato su D-LR-10 (`1d63ba9`). **Stato:** prototipo, opt-in.
Il V4 (contenitore 4) e tutti i profili qualificati restano invariati. Il prototipo non è integrato in D-LR-10.
**Prove:** `stark_evidence/journal_codec_20261017/`.

## Problema e soluzione

Il journal scriveva circa 13 KB di payload per ciclo, quasi tutti strutture che si ripetono ciclo dopo ciclo.
Le voci principali sono la valutazione completa di Risk con circa 30 regole in PASS (4,3 KB) e le istantanee
degli ordini a riposo nell'audit (3 KB). L'opzione J3 si limitava a mettere a budget questa inefficienza.

Il contenitore 7 memorizza ogni payload come stream zlib con un dizionario fisso e versionato.
Nient'altro cambia: ogni lettore riceve lo stesso testo canonico del contenitore 4.

## I quattro controlli richiesti

1. **Dizionario recuperabile in modo autonomo.** I byte esatti e lo SHA-256 del dizionario stanno dentro il
   journal (tabella `journal_codec`). Lo stesso file immutabile, con il digest come nome, è distribuito con il
   codice: `journal_dictionaries/783ced56…zdict`, marcato `binary` in `.gitattributes`.
   La costruzione è riproducibile: due esecuzioni indipendenti producono lo stesso digest
   (`lr_journal_dictionary.py`). Il digest viene verificato prima di ogni decompressione; poi zlib controlla
   l'identità del dizionario (DICTID) e l'Adler-32 di ogni stream.

   Scelta di progetto: il GENESIS **non** dichiara il dizionario. Così una sessione nel contenitore 7 memorizza
   esattamente i record canonici di una sessione nel contenitore 4, e sigillo e certificato restano identici.
   Il sigillo dell'halt è calcolato sul testo canonico, quindi vincola ciò che il dizionario deve produrre.

2. **La sicurezza del Recovery non si indebolisce.** Vengono rifiutati:
   - un record corrotto, troncato o con byte in coda;
   - un dizionario sbagliato o alterato;
   - un tag errato (testo grezzo dopo il GENESIS, oppure GENESIS compresso);
   - un'espansione oltre 16 MiB;
   - un risultato non UTF-8.

   Il rifiuto avviene in tutti i lettori: `_read_checked`, `iter_checked`, `fetch_record` e il sigillo.
   L'ordine di durabilità è invariato: un solo INSERT nella stessa transazione, la sequenza confermata prima
   del COMMIT, gli stessi fsync.

3. **Misure sul file SQLite reale** (sessioni da 1800 cicli, `CODEC_BENCH.json`).

   | Scenario | File contenitore 4 | File contenitore 7 | Rapporto | CPU p99 (B vs A) | Tempo reale p99, coppie con lo stesso stato del disco |
   |---|---|---|---|---|---|
   | flat | 12 885 B/ciclo | 3 283 B/ciclo | 3,92× | +2,5% | -1,3%, +5,3% |
   | churn | 16 704 | 3 803–3 821 | 4,38× | +2,2% | +2,1%, -0,5% |
   | fills | 15 441 | 3 621–3 626 | 4,26× | +6,8% | **+128,7%** (vedi sotto), +3,9% |

   In tutte le run `freelist_count` = 0 e WAL = 0 a fine sessione. Gli indici (`record_id` e indice derivato)
   restano invariati, 0,9–1,3 MB per 1800 cicli, e sono la parte non compressa che limita il rapporto a circa 4×
   invece del 13× del solo payload. Tutte le 12 run danno QUALIFIED_EVIDENCE e FINAL_REPLAY_VERIFIED.

   **fills_01_B:** 45 cicli sopra 30 ms, 42 dei quali concentrati fra i cicli 287 e 328 (gli altri 3 isolati), con CPU normale per ciclo
   (mediana 36 Mcycles). È uno stallo transitorio dell'host, quasi certamente il disco passato allo stato lento
   e poi rientrato prima della sonda finale. Non è un effetto della compressione: l'altra coppia fills dà +3,9%
   e l'aumento CPU resta +6,8%. Il criterio sul tempo reale per quella coppia va considerato non valutabile,
   non superato.

   Stima giornaliera: circa 1,1 GB → circa 0,27 GB al giorno di journal vivo.

4. **Differenziali su sessioni intere, crash, mutazioni, restart.**
   - Una sessione posseduta deterministica nei contenitori 4 e 7 dà record decodificati, sigillo, byte di
     `clean_halt.json` e replay (sigillo, witness, Clock, cicli) identici. Successione e verifica offline sono
     accettate.
   - Sessioni fixture flat, churn e fills (240 cicli, identità fissa) danno journal decodificati e sigilli
     identici, con lo stesso verdetto di evidenza e replay.
   - Restart: riapertura e append continuano compressi; il GENESIS è grezzo e i record successivi compressi.
   - Crash durante il COMMIT (`crash_probe/results.json`): 12 su 12. Kill reali dentro la transazione e subito
     dopo il COMMIT, per START, PREPARED, FEEDBACK, CHECKPOINT, barriera e sigillo. Il journal si riapre, il
     record è assente o intatto, sigillo e replay sono coerenti, la successione è rifiutata.
   - Matrice di mutazioni (`mutations_final/MUTATION_MATRIX.json`): 8 rilevate su 8. Nella prima esecuzione
     3 erano sopravvissute: due per test associati in modo sbagliato e una per un test troppo debole sul tag.
     Le ho corrette; la prima esecuzione è conservata in `mutations_3c535a0`.

## Limiti e prossimi passi

- **Indici non compressi.** Sono il limite al rapporto (~4×). Ridurli cambierebbe lo schema dell'indice: una
  proposta separata.
- **Dizionario costruito su churn e fills.** Un dizionario v2 costruito anche su sessioni reali potrebbe
  migliorare; sarebbe un nuovo file e un nuovo digest, mai una modifica di quello attuale.
- **Integrazione.** Non integrato nel candidato D-LR-10 né nel runner. Per integrarlo servono la tua decisione
  e una qualifica integrata.
