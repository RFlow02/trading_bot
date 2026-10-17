# D-LR-10 — Evidenza a segmenti, archivio e retention: implementazione fase 1 e risultati

**Branch:** `feat/d-lr-10-segmented-evidence`, basato sul candidato d'integrazione MEC × FWD-L V4 × D-LR-9 × A4 (`f6806b4`).
**Prove:** `stark_evidence/d_lr_10_20261017/`; per i soak, `stark_evidence/int_c_20261016/campaign/`.
**Decisioni approvate (2026-10-17):** le sei decisioni del §7 del design, più la deviazione dal §3.4 descritta qui sotto.

## 1. Deviazione approvata dal §3.4: archiviazione lossless anticipata di segmenti sigillati

Il §3.4 prevedeva di comprimere e archiviare un segmento solo dopo il suo marcatore di verifica. In una
sessione lunga il budget operativo di 2 GiB obbliga invece ad archiviare i segmenti sigillati prima della
verifica finale della sessione.

**Approvato come archiviazione lossless anticipata, non come cancellazione anticipata delle evidenze.**
- **Byte invariati:** l'archivio `.xz` contiene esattamente gli stessi byte, vincolati al record
  `EVIDENCE_SEGMENT_SEALED` del journal.
- **Rimozione della copia operativa:** avviene solo dopo che l'archivio è stato riletto e decompresso, con
  SHA-256 e dimensione uguali a quelli del sigillo.
- **Verifica della sessione:** legge i byte dall'archivio.
- **Cancellazione vera (retention a 14 giorni):** continua a richiedere sessione chiusa, `SESSION_VERIFIED_FINAL`,
  riepilogo permanente, archivio integro e nessun blocco attivo.

**Prova richiesta, superata.** La verifica dall'archivio compresso produce gli stessi digest, le stesse
decisioni e gli stessi verdetti della verifica sui file originali. Confronto sull'intero dizionario del risultato:
- verdetto e problemi;
- catena dell'evidenza e coda della cattura;
- numero di eventi;
- catena di tutti i cicli rigiocati dal replay nativo Paper (item non modellati e viste degli ordini).

Test: `test_evidence_archive.test_sealed_segments_archived_early_verify_identically` e
`test_a_closed_session_verifies_from_its_archive_alone`.

## 2. Cosa è stato implementato

| Passo | Commit | Contenuto |
|---|---|---|
| Verificatore a flusso | `5e622f1` | `streaming_evidence.verify_epoch_trial_evidence_streaming`: stessi risultati del verificatore one-shot, senza materializzare righe, record e cattura. `CaptureFrames` è un refactor strutturale di `captured_events`, senza cambi di comportamento. |
| Segmenti sigillati | `0d8cba7` | Record `EVIDENCE_SEGMENT_SEALED`, dichiarato nel GENESIS v2 (opt-in). Grammatica in `_history`: solo subito dopo un checkpoint, mai accanto a una barriera. Prepare/commit dell'owner, coda di controllo all'halt, certificato 4, successione, scrittori a segmenti, verifica dei file contro sigilli e manifest. |
| Archivio e retention | `b29485f` | Archivio lossless anticipato, archivio della sessione chiusa, riepilogo permanente, blocchi, retention con dry-run identico all'esecuzione e registro permanente, ammissione con budget. Lettura `.xz` nel verificatore. |
| Budget e harness | `beca99e` | S7: proiezione del budget, chiusura delle aperture e drain. Harness della fixture che non trattiene memoria. |
| Sonde e matrice | `c871232` | Sonda di crash del sigillo, matrice di mutazioni, fixture fisica con segmenti. |

Senza la dichiarazione nel GENESIS il comportamento resta identico: 960 test di recovery e di epoch passano.

## 3. Gate di qualificazione (§4)

| Gate | Esito | Prova |
|---|---|---|
| S1 Equivalenza | PASS | La concatenazione dei segmenti è un unico file di evidenza e un'unica cattura. Il one-shot sulla concatenazione e il verificatore a flusso sui segmenti danno risultati identici (`SegmentedEvidenceTests`). |
| S2 Differenziale | PASS | Risultati identici su sessioni flat, fills e route_fault; su 1, 2 e 7 segmenti; su 14 alterazioni delle righe, sulla coda e sul troncamento; su 6 alterazioni della cattura; su CRLF; sulla capacità del one-shot (`test_streaming_evidence`). |
| S3 Sigillo e crash | PASS | Kill reali del processo in 5 punti del sigillo. Successione rifiutata; un'unica autorità dal replay, con il sigillo presente solo se aggiunto; evidenza mai qualificata; l'archivio rifiuta un segmento non sigillato (`seal_crash_probe/results.json`). |
| S4 Manomissione | PASS | Manifest rimosso o alterato; segmento in più, mancante o con il confine spostato; contenuto alterato o riordinato; record di sigillo alterato nel journal; sessione che non dichiara i segmenti. |
| S5 Retention | PASS | Finestra; dry-run uguale all'esecuzione; registro; `HOLD_DATASET` con rilascio; piano non più valido; riepilogo o archivio alterato; quarantena e sessioni non finali in `HOLD_INVESTIGATION`. |
| S6 Archivio | PASS | Byte operativi diversi dal sigillo, manifest mancante, segmento non sigillato, rilettura corrotta: in ogni caso nessuna rimozione della copia operativa e nessun archivio residuo. |
| S7 Budget | PASS | Con un budget insufficiente per la durata dichiarata: aperture chiuse, DRAINED, halt CLEAN, nessun file cancellato. L'ammissione rifiuta per budget e per disco libero senza cancellare. |
| S8 Memoria | PASS (vedi nota) | Verifica a flusso dei soak da 100k: 245 MiB contro gli oltre 8 GiB (MemoryError) del one-shot. Profilo heap da 1000 a 6000 cicli: +1,19 MiB, tutto nelle colonne dell'harness (array tipizzati) e nelle due `deque` del driver, limitate per costruzione a 200 000 campioni. Recovery, journal, segmenti, Clock e A4 non crescono con i cicli. |
| S9 Disco | PASS | 6 sessioni, un giorno simulato ciascuna, finestra sintetica di 3 giorni. Dal giorno 3 ogni sessione cancella esattamente quanto archiviato dalla più vecchia; il dettaglio resta fra 4,593 e 4,594 MB, sotto il limite di 4,599 MB. Tutte `SESSION_VERIFIED_FINAL`. |
| S10 Prestazioni | PASS | Fisico 180 s a cadenza di 1 s con segmenti da 60 frame: 5 rinnovi, 6 sigilli (max 6,3 ms), p99 della chiamata supervisionata 22,9 ms (22,7 ms senza segmenti), ritardo sullo slot p99 0,54 ms, CLEAN, evidenza qualificata, replay finale verificato. Offline 1800 cicli: 7 sigilli, max 10,6 ms. |
| S11 Mutazioni | PASS | 16 rilevate su 16 (`mutations_c871232/MUTATION_MATRIX.json`). |

**Soak d'integrazione verificati a flusso.** `int_soak_flat_100k_r1` e `r2`: 100 003 cicli, 294 rinnovi,
QUALIFIED_EVIDENCE in 633 s e 629 s, picco di 245 MiB. In campagna la verifica one-shot era fallita per MemoryError.

**Nota S8.** Le due `deque` di `validated_mexc` (`callback_ms`, `receive_to_update_ms`) sono limitate per
costruzione (`maxlen=200000`) e restano piatte dopo poche ore di dati live. Non le ho cambiate: le usano gli
strumenti di analisi già qualificati. Dai profili non emergono altre liste di metriche che crescono nel sistema.

**Nota S9.** Il criterio `steady` di `lr_disk_steady.py` nella prima esecuzione era sbagliato e ha stampato
`false`. Confrontava con un massimo che varia di qualche KB per la compressione. L'ho corretto e il rapporto
è stato ricalcolato dagli stessi dati, senza rieseguire le sessioni: dettaglio entro finestra × massimo
archiviato per sessione, e byte cancellati uguali all'archiviato della sessione più vecchia.

## 4. Fuori perimetro e punti aperti (da segnalare)

1. **Runner live.** `run_mexc_supervised_paper` non supporta ancora il Clock multi-epoch. Rinnovi e segmenti
   sono qualificati sulle fixture offline e fisica, non sul paper trading live: collegarli è un passo separato.
2. **Journal della sessione.** È ora la voce di disco dominante: 23 MB per 1800 cicli, circa 15 volte il
   dettaglio compresso, circa 1,1 GB al giorno. Resta nel dominio delle sessioni perché la successione
   (D-LR-8) ne rilegge i byte. Per potarlo serve un'estensione del contratto di lineage (approvazione).
   Fino ad allora vale J3: durata massima dichiarata e riserva all'ammissione.
3. **Verifica provvisoria per segmento durante la sessione.** Non implementata. La verifica semantica avviene
   a fine sessione, anche dall'archivio; durante la sessione i segmenti sono vincolati al sigillo per byte.
4. **Formato compatto dei frame:** fase 2, come approvato.
5. **Verificatore a flusso più severo nei casi malformati.** Con più righe malformate insieme, o valori di tipo
   inatteso, può riportare un primo problema diverso dal one-shot. Il verdetto non cambia e non è mai più
   permissivo.

## 5. Aggiornamento 2026-10-17: verifica provvisoria e runner live

**Verifica provvisoria per segmento (§3.3), ora implementata.**
- `segment_verifier.ProvisionalSegmentVerifier` porta con sé il proprio stato da un segmento all'altro:
  - journal tramite lo StreamingVerifier D-LR-9;
  - indice incrementale della cattura;
  - catena dell'evidenza;
  - replay nativo Paper;
  - controlli per riga della verifica finale.
- Per ogni segmento scrive `segment-k.verified.json`: `SEGMENT_VERIFIED_PROVISIONAL` con il digest del proprio
  stato, oppure `SEGMENT_REFUSED`, che blocca la verifica dei segmenti successivi. Un marker provvisorio non
  qualifica mai la sessione.
- Prove:
  - a ogni sigillo la catena dei cicli rigiocati coincide con quella della verifica finale allo stesso numero di
    cicli;
  - un restart dall'inizio produce marker identici;
  - un segmento alterato o un manifest mancante vengono rifiutati;
  - i segmenti già archiviati si verificano dagli `.xz`.
- In modalità `--follow` gira come processo separato sul journal vivo.

**Runner live (chiave di piano opzionale `multi_epoch`, approvata il 2026-10-17).**
- La chiave è rifiutata dai profili congelati e richiede checkpoint v4, recovery incrementale e diagnostica V3.
- La Q0 diventa l'epoca 0.
- `LiveRenewer` esegue, tra un ciclo e l'altro, campagne limitate sull'endpoint PUBBLICO del tempo di MEXC e
  installa la nuova epoca tramite la barriera dell'owner.
- Opzionali: segmenti sigillati, drain per budget del disco, processo di verifica provvisoria.
- Verifica finale con il verificatore a flusso.
- Senza la chiave, il percorso del runner resta invariato. Nessuna esecuzione live: qualificato offline e con la
  cadenza fisica.

**Run fisica di 180 s con il `LiveRenewer` del runner, segmenti da 60 frame e verifica provvisoria**
(`physical_180_live_renewer`):

| Voce | Risultato |
|---|---|
| Arresto | DRAINED, halt CLEAN |
| Rinnovi | 5, barriere 8,7–12,7 ms |
| Sigilli | 6, al massimo 6,4 ms |
| Marker provvisori | 6 su 6 `SEGMENT_VERIFIED_PROVISIONAL` |
| Chiamata supervisionata p99 | 23,4 ms |
| Decisioni oltre lo slot | 0 su 183 |
| Evidenza | QUALIFIED_EVIDENCE |
| Replay finale | FINAL_REPLAY_VERIFIED |

La prima esecuzione è conservata come `physical_180_live_renewer_postprocess_failed`. La sessione era identica
(DRAINED, CLEAN, 5 rinnovi, 6 sigilli, 6 marker provvisori), ma il post-processing della fixture fisica cercava
ancora un file `trial_evidence.ndjson` unico. Correzione: legge i segmenti.

**Nota S10.** La run di S10 (`physical_180_segments`) aveva lo stesso limite nel post-processing: mancava il
conteggio delle decisioni oltre lo slot. La run qui sopra lo include, con 0 violazioni.

**Punti ancora aperti:** il journal vivo, per il quale il prototipo del contenitore 7 è su un branch separato;
il formato compatto dei frame (fase 2).
