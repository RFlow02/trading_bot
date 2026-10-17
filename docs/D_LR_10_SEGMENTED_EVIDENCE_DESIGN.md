# D-LR-10 — Evidenza a segmenti, compressione e retention: design e piano di qualificazione

**Stato (2026-10-17):** fase 1 implementata sul branch `feat/d-lr-10-segmented-evidence`; decisioni del §7 approvate.
Risultati e gate S1–S11: `research/ER05_LONG_RUN_BOUNDED_MEMORY/D_LR_10_RESULTS.md`.
**Deviazione approvata dal §3.4:** *archiviazione lossless anticipata di segmenti sigillati*: un segmento sigillato può
essere archiviato prima della verifica finale della sessione, perché l'archivio contiene gli stessi byte vincolati al
sigillo e viene riletto prima di rimuovere la copia operativa. Non è una cancellazione anticipata delle evidenze: la
cancellazione (retention) richiede sempre la verifica finale. La verifica dall'archivio dà gli stessi digest, decisioni e
verdetti dei file originali (vedi i risultati, §1).

**Stato precedente (2026-10-16):** proposta di design, con lo script di misura `lr_storage_volume.py`.

**Decisioni dell'utente già prese (2026-10-16):**
- retention del dettaglio: **14 giorni mobili**;
- storico permanente: **riepiloghi e certificati**;
- eccezioni: **dataset selezionati**, conservati in modo esplicito;
- cancellazione con politica esplicita, **budget massimo di disco**, e nessuna eliminazione automatica
  di dati non verificati o sotto indagine;
- deduplica dei trade ID: **A4** (`docs/D_LR_9_A4_TRADE_ID_STORE_DESIGN.md`, branch
  `docs/driver-trade-id-bounded-dedup`), mantenuto come design; nessun riuso dell'indice `TRADE` del
  journal (eviterebbe circa 23 MB/giorno al prezzo di una dipendenza `market_data` → `recovery`);
- formato dei record invariato nella prima fase (NDJSON compresso senza perdita); il formato binario è
  una valutazione successiva.

**Ordine di lavoro concordato:** completare la qualifica del Clock multi-epoch e congelarne la baseline;
implementare A4; poi D-LR-10; infine una qualifica integrata dei due.

---

## 1. Problema: ogni sessione ha limiti cumulativi, e il disco cresce senza fine

### 1.1 Inventario degli accumulatori (misure offline, questa macchina)

Script: `research/ER05_LONG_RUN_BOUNDED_MEMORY/lr_storage_volume.py`, risultati in
`results/D_LR_10_STORAGE_VOLUME.json`. Fonti:
- **frame nel formato del runner** (`frames.ndjson` dei trial supervisionati 4 e 5, ETH/USDT, depth e deals):
  ogni riga è un `CausalFrame` con i byte originali **e** l'envelope già decodificato, circa 3,6–4,0 KB per
  frame, circa 74 000 frame/h. I due campioni durano circa 68 s ciascuno: il ritmo va confermato su una
  cattura lunga;
- **frame grezzi** della cattura di ricerca `er05_e2a/run_20261014_102759` (2,0 h), filtrati su ETHUSDT,
  depth e deals (circa 38 600 frame/h in quella finestra), per stimare un formato compatto: byte del messaggio
  più i tre orologi della receipt;
- **journal ed evidenza** della sessione multi-epoch `flat_1800` (fixture sintetica, 1 ciclo/s), scalati per
  ciclo. La fixture è più ripetitiva dei dati reali: questi rapporti di compressione vanno rimisurati su una
  sessione reale.

| Accumulatore | Oggi, non compresso | zlib 9 | lzma 6 |
|---|---:|---:|---:|
| Frame, formato del runner (NDJSON con envelope decodificato) | 6,4–7,1 GB/giorno | 0,80–0,87 | **0,57–0,61** |
| Frame, formato compatto (byte originali + orologi; stima dalla cattura di ricerca) | 0,72 GB/giorno | 0,20 | **0,15** |
| Journal v4 (1 Hz) | 1,11 GB/giorno | 0,053 | 0,028 |
| Evidenza di trial V2 (1 Hz) | 0,70 GB/giorno | 0,074 | 0,056 |
| Registro trade ID (A4) | ~0,023 GB/giorno | — | — |
| **Totale con frame del runner** | **~8,5 GB/giorno** | ~1,0 | **~0,69** |
| **Totale con frame compatti** | — | — | **~0,26** |

L'envelope decodificato è ridondante per costruzione: il verificatore lo ricalcola dai byte originali e
controlla solo che coincida. Per questo il formato compatto vale circa 4× sui frame compressi, non un ritocco.

### 1.2 Limiti cumulativi che oggi fermano una sessione

| Dove | Limite | Al ritmo live ETH | Effetto |
|---|---|---|---|
| Runner: `frames.ndjson` (`max_frames`, `max_bytes`) | 200 000 frame / 256 MiB | **~55 min** (byte, a ~280 MB/h); 2,7 h (frame) | `SHADOW_EVIDENCE_CAPACITY_EXCEEDED` |
| Driver: registro trade ID | 10 000 ID / 8 MiB | ~70 min | `TRADE_ID_CAPACITY_EXCEEDED` (risolto da A4) |
| Verificatore: `captured_events` | 200 000 righe / 256 MiB, tutto in RAM | idem frame | cattura non verificabile |
| Verificatore: mappa delle identità dei trade | in RAM, cresce con gli ID | — | memoria |
| Runner: `TrialEvidence` (`evidence_max_bytes`) | 64 MiB | ~2 h a 1 Hz | `TrialEvidenceError` |
| Runner: liste di metriche per frame/ciclo (`metrics[...]`) | nessuno, crescono in RAM | ~1 float per frame | memoria |
| Journal della sessione (SQLite) | nessuno | ~1,1 GB/giorno | disco |

**Il primo limite a scattare è quello dei byte dei frame (~55 min), prima del registro trade ID (~70 min).**
A4 da solo non allunga una sessione reale.

## 2. Obiettivi e non-obiettivi

| Obiettivo | Criterio verificabile |
|---|---|
| Disco a stato stazionario limitato | Dopo 14 giorni il disco totale smette di crescere ed è sotto il budget dichiarato (§ 3.7) |
| RAM limitata | Nessun contenitore cresce con frame, cicli o ID; liste di metriche sostituite da istogrammi a dimensione fissa |
| Verifica invariata nell'esito | Per ogni sessione, la verifica a segmenti dà lo stesso verdetto, gli stessi digest e la stessa catena della verifica one-shot sulla cattura concatenata |
| Nessuna perdita prima della verifica | Un segmento non verificato, non archiviato o con un blocco attivo non può essere cancellato, nemmeno su richiesta |
| Fail-closed | Ogni incertezza (sigillo mancante, hash diverso, archivio illeggibile, budget insufficiente) ferma le aperture o la sessione; mai una cancellazione |

Non-obiettivi: nessuna modifica a Risk, OMS, Quote Engine, modello Paper, profili congelati, E3B-4 e al
contratto dei record NDJSON. Nessuna operazione live. Il journal SQLite non viene segmentato in questa fase (§ 5).

## 3. Design

### 3.1 Modello a segmenti

Un **segmento** è un intervallo contiguo e chiuso di frame `[a, b]` (numeri di sequenza della receipt) con le
righe di evidenza di trial dei cicli che quei frame hanno alimentato.

- **Confine.** Solo fra cicli completati, come le barriere del Clock: mai dentro D→completion. Il segmento si
  chiude al primo confine utile dopo `segment_max_frames` frame o `segment_max_bytes` byte o `segment_max_seconds`
  di tempo locale A0 (proposta: 50 000 frame, 64 MiB, 30 minuti).
- **Indipendenza dalle barriere del Clock.** Un confine di segmento e una barriera di epoch possono coincidere,
  ma non sono legati: il Clock rinnova per scadenza, i segmenti chiudono per volume.
- **File.** `frames-<k>.ndjson` ed `evidence-<k>.ndjson`, ognuno con righe **byte-identiche** al formato di oggi.
  La catena `prefix_sha256` dei frame e la catena `previous_sha256` dell'evidenza **continuano** da un segmento
  al successivo: la concatenazione dei segmenti è esattamente il file di oggi.
- **Limiti.** `max_frames`, `max_bytes` ed `evidence_max_bytes` diventano limiti **per segmento**. Il limite di
  sessione diventa il budget di disco (§ 3.7), non un conteggio cumulativo.

### 3.2 Sigillo: sequenza crash-safe

Alla chiusura del segmento `k`, fra due cicli, sul thread del proprietario della sessione:

1. `flush` + `fsync` dei file del segmento; nessuna scrittura successiva su di essi.
2. Calcolo di SHA256 di ciascun file, ultimo `prefix_sha256`, ultimo `previous_sha256`, conteggi.
3. Scrittura atomica di `segment-<k>.manifest.json` (file temporaneo, `fsync`, rename, `fsync` della directory).
4. **Record di controllo nel journal** `EVIDENCE_SEGMENT_SEALED` (versione 1, nessuna riga d'indice), con
   gli stessi valori del manifest più lo SHA256 del manifest. È un record **fra cicli** con la stessa
   grammatica di `CLOCK_EPOCH_TRANSITION`: control tail ammesso, certificabile all'halt, coperto dal seal V2.
5. Solo dopo il COMMIT del punto 4 si apre il segmento `k+1`.

Un crash prima del punto 4 lascia un segmento **non sigillato**: non è mai evidenza qualificata. La sessione
crashata è comunque terminale e la successione è negata (regola esistente). Uno strumento forense può leggerlo,
ma nessun processo può verificarlo, archiviarlo o cancellarlo come segmento valido.

Il sigillo nel journal è l'ancora autorevole: il journal è chiuso dal seal D-LR-8 all'halt, quindi un manifest
riscritto dopo il fatto non combacia più con il proprio record.

### 3.3 Verifica progressiva e continuità dello stato causale

Il verificatore **non si fida di snapshot prodotti dal componente sotto verifica**. La continuità fra segmenti
è garantita così:

- un **verificatore indipendente in streaming** (lo stesso principio di D-LR-9) legge i segmenti in ordine e
  porta con sé **il proprio** stato: catena dei prefissi, mappa delle identità dei trade (in un proprio store
  A4 temporaneo, quindi a RAM limitata), `PaperExchange` nativo ricostruito dai delta, catena dell'evidenza,
  cursore del journal;
- alla fine di ogni segmento confronta il proprio stato con il sigillo (hash dei file, ultimo prefisso, ultima
  evidenza) e con il journal (checkpoint e owner witness), poi scrive un **marcatore di verifica**
  `segment-<k>.verified.json` con il digest del **proprio** stato al confine;
- il segmento `k+1` si verifica **solo** a partire dallo stato in memoria dello stesso processo di verifica.
  Se il verificatore si interrompe, riparte dall'inizio della sessione (fase 1). Una ripartenza da un
  proprio snapshot autenticato è possibile solo in una fase successiva, con un contratto dedicato.

**Stati di verifica distinti.** Un segmento verificato durante la sessione ha lo stato
`SEGMENT_VERIFIED_PROVISIONAL`: dimostra che quel tratto è coerente, non che la sessione è qualificata. Solo dopo
un halt qualificato (certificato D-LR-8/4) e la verifica dell'ultimo segmento la sessione riceve
`SESSION_VERIFIED_FINAL`. Una sessione in quarantena o senza halt qualificato non raggiunge mai lo stato finale:
i suoi segmenti restano provvisori e ricevono `HOLD_INVESTIGATION` (§ 3.6).

Per questo `captured_events` e `native_replay` vanno resi incrementali (oggi leggono tutta la cattura in RAM,
fino a 256 MiB). Il criterio di correttezza è un differenziale: per ogni sessione, verdetto, digest per ciclo e
catene della verifica a segmenti sono identici alla verifica one-shot sulla concatenazione dei segmenti.

### 3.4 Compressione e archivio

Dopo il marcatore di verifica, uno strumento **fuori dal processo di trading**:

1. comprime ogni file del segmento in un contenitore `.xz` (lzma, preset 6) senza alterarne i byte;
2. scrive l'archivio nella radice di archivio configurata (può essere un altro disco);
3. **rilegge l'archivio**, decomprime in streaming e verifica SHA256 contro il manifest;
4. solo allora rimuove la copia operativa e aggiorna l'indice di retention (§ 3.6).

Il formato interno resta NDJSON byte-identico: qualunque verificatore può decomprimere e rigiocare.

**Fase 2 — formato compatto dei frame.** Una riga conserva solo ciò che il verificatore non può ricalcolare:
byte originali del messaggio, receipt e orologi (`available_at`, `decoded_at`, `applied_at`), verdetti del
driver (`accepted_trade_indices`, `disposition`, `book_state`, `book_nonce`, `top`) e `prefix_sha256`.
L'envelope decodificato sparisce, perché il verificatore lo ricostruisce dai byte. Stima: da ~0,6 a ~0,15
GB/giorno di frame compressi. È un nuovo contratto di evidenza (schema versionato, lettore per entrambi i
formati, differenziale di verifica), quindi è separato dalla fase 1, ma è la riduzione più grande disponibile.

### 3.5 Metriche e evidenza in RAM

Le liste per frame e per ciclo (`receipt_to_consumer_ms`, `lateness_ms`, `loop_block_ms`, …) diventano
istogrammi a bucket fissi più massimo, conteggio e un campione limitato dei valori estremi. I quantili
riportati devono coincidere con quelli di oggi entro la risoluzione del bucket, dichiarata. I valori per ciclo
restano comunque nell'evidenza di trial, che è su disco e segmentata.

### 3.6 Retention: tre livelli

| Livello | Contenuto | Durata | Cancellazione |
|---|---|---|---|
| **Operativo** | segmento aperto e segmenti sigillati non ancora archiviati; journal e store A4 della sessione viva | ore | mai finché non verificati e archiviati |
| **Dettaglio** | archivi compressi dei segmenti; journal e store A4 compressi dopo la chiusura della sessione | **14 giorni mobili** dalla chiusura del segmento (o della sessione) | dallo strumento di retention, solo se ammesso (sotto) |
| **Permanente** | per sessione: manifest e sigilli, certificato di halt, report di verifica, riepilogo economico (fill, PnL, fee, inventario), rischio (latch, motivi di stop), Clock (epoch, rinnovi), metriche di qualifica | sempre | mai |
| **Dataset selezionati** | sessioni o intervalli scelti esplicitamente, copiati integri | sempre, entro un budget | solo con rimozione esplicita del dataset |

**Regole di cancellazione dello strumento di retention** (esecuzione manuale o pianificata, sempre con
dry-run e registro delle azioni). Un elemento di dettaglio è cancellabile solo se **tutte** sono vere:

- è più vecchio di 14 giorni;
- il suo sigillo esiste nel journal, il marcatore di verifica è valido e l'archivio è stato riletto con hash corretto;
- il riepilogo permanente della sessione esiste ed è stato verificato contro il journal;
- nessun **blocco** è attivo: `HOLD_DATASET` (dataset selezionato) o `HOLD_INVESTIGATION` (sessione sotto
  indagine, quarantena, verifica fallita o non eseguita);
- una sessione in quarantena o con verifica non `QUALIFIED` riceve automaticamente `HOLD_INVESTIGATION`:
  solo una rimozione esplicita del blocco la rende cancellabile.

Ogni cancellazione scrive una riga nel registro permanente: cosa, quando, quali hash e perché era ammessa.

**Riproducibilità dichiarata.** Dopo la scadenza del dettaglio il replay non è più ricostruibile. Il riepilogo
permanente di ogni sessione deve quindi dichiarare esplicitamente lo stato raggiunto **prima** della scadenza
(`SESSION_VERIFIED_FINAL` con data e hash del report di verifica, oppure lo stato provvisorio o il blocco
attivo) e la data di cancellazione dei dati originali. Un riepilogo senza questa dichiarazione non è ammesso.

### 3.7 Budget di disco

| Area | Budget proposto | Stima a regime (1 Hz, ETH, NDJSON + lzma) |
|---|---|---|
| Operativo | 2 GiB + journal vivo | qualche centinaio di MB (segmenti da 64 MiB) + journal della sessione viva (§ 5) |
| Dettaglio (14 giorni) | 16 GiB in fase 1, 6 GiB in fase 2 | fase 1: ~0,69 GB/giorno × 14 ≈ 9,7 GB; fase 2: ~0,26 × 14 ≈ 3,6 GB; margine ~1,6× |
| Permanente | 1 GiB/anno | KB–pochi MB per sessione |
| Dataset selezionati | 20 GiB | scelto dall'utente |

Il budget è un vincolo di sicurezza, non un obiettivo: se il dettaglio previsto per la durata residua
dichiarata non entra nel budget, la sessione **chiude le aperture e drena** (come la riserva di stop del
Clock). Non si cancella mai nulla di non ammesso per fare spazio.

**Ammissione di una nuova sessione.** Il disco raggiunge lo stato stazionario solo se le sessioni diventano
cancellabili, e una sessione in quarantena può restare oltre i 14 giorni. Una nuova sessione parte solo se lo
spazio libero copre, insieme:
- il dettaglio di tutte le sessioni con un blocco attivo (quarantena, indagine, dataset non ancora copiato);
- il dettaglio previsto delle sessioni non ancora scadute;
- la riserva del journal vivo della nuova sessione (§ 5, J3) e il suo dettaglio previsto per la durata
  massima dichiarata.

Se non basta, la sessione non parte e il motivo indica quali blocchi occupano lo spazio.

### 3.8 A4 dentro D-LR-10

- Lo store A4 resta **unico per sessione** e non viene segmentato: per restare esatto deve coprire tutta la
  sessione.
- Entra nel livello di dettaglio alla chiusura della sessione (compresso, 14 giorni).
- Il verificatore usa un proprio store temporaneo con la stessa codifica canonica, al posto della mappa in RAM.

## 4. Piano di qualificazione

Tutti i test sono deterministici e offline; nessun test esistente viene modificato.

| Gate | Prova | Criterio |
|---|---|---|
| S1 Equivalenza | Sessioni con 1, 2 e molti segmenti, confini su cicli diversi | Concatenazione dei segmenti byte-identica al file di oggi; catene continue |
| S2 Differenziale di verifica | Verifica a segmenti contro verifica one-shot, su fixture flat/churn/fills e sulle catture reali | Verdetto, digest per ciclo e catene identici |
| S3 Sigillo e crash | Kill di processo reale fra ogni passo di § 3.2 | Nessun segmento non sigillato qualificato; il journal ricostruisce lo stato giusto; successione negata |
| S4 Manomissione | Segmento, manifest, marcatore o archivio alterati, rimossi o scambiati; sigillo mancante o duplicato | Rilevato; nessuna cancellazione; verifica `UNQUALIFIED` |
| S5 Retention | Età, sigillo, verifica, archivio, riepilogo, `HOLD_DATASET`, `HOLD_INVESTIGATION`, quarantena | Cancellato solo ciò che è ammesso; registro completo; dry-run identico all'esecuzione |
| S6 Archivio | Archivio corrotto, troncato, su disco esterno assente | Nessuna rimozione della copia operativa |
| S7 Budget | Budget insufficiente per la durata residua | Chiusura delle aperture e drain; nessuna cancellazione forzata |
| S8 Memoria | Soak 100 000 cicli + 24 h equivalenti sintetici | RAM piatta (tracemalloc per componente); nessuna lista di metriche cresce |
| S9 Disco | Soak con retention accelerata (finestra ridotta solo nel piano sintetico) | Disco totale a stato stazionario entro il budget |
| S10 Prestazioni | Fixture temporizzata nativa G3 e Clock multi-epoch | Loop p99, lateness, deadline route/feedback/completion entro i limiti già qualificati; sigillo fra cicli entro lo slot |
| S11 Mutazioni | Cancellazione prima della verifica, sigillo ignorato, catena non continuata, budget aggirato, blocco ignorato | Ogni mutazione colpisce un test |

## 5. Fuori perimetro e decisioni aperte

- **Journal della sessione viva.** Cresce di ~1,1 GB/giorno non compresso finché la sessione è aperta (SQLite
  non si comprime in uso). Opzioni:
  - **J1** rotazione periodica della sessione: richiede un halt pulito, cioè inventario piatto;
  - **J2** journal a segmenti con record di continuazione autenticati: nuovo contratto di recovery, grande;
  - **J3 (proposta per la fase 1)** durata massima della sessione dichiarata nel piano (per esempio 7 giorni,
    già prevista dalla policy del Clock) e compressione del journal alla chiusura. Lo spazio del journal vivo
    è **riservato esplicitamente** all'ammissione (circa 1,1 GB/giorno × durata massima: ~8 GB per 7 giorni,
    da rimisurare su una sessione reale).
- **Audit del journal (dopo A4 e D-LR-10).** Byte per tipo di record, frequenza, ridondanza, latenza di
  scrittura e costo del recovery. Oggi per ciclo: `OMS_PREPARED_BATCH` ~4,6 KB, `RECOVERY_STATE_CHECKPOINT`
  ~3,6 KB, `PAPER_FEEDBACK_OBSERVED` ~1,6 KB, `RECOVERY_CYCLE_STARTED` ~0,9 KB. Da qui un'eventuale V5 opt-in,
  confrontata con V4 tramite replay differenziali, crash test e verificatori indipendenti.
- **Riduzione alla fonte del journal** (oggi ~13 KB/ciclo, soprattutto `OMS_PREPARED_BATCH` e
  `RECOVERY_STATE_CHECKPOINT`): possibile, ma cambia il contratto v4. Proposta separata.
- **Formato compatto dei frame:** fase 2 (§ 3.4), da qualificare con un proprio differenziale.

## 6. Sequenza di implementazione (dopo l'approvazione)

1. Metriche a istogramma e limiti per segmento, senza cancellazione (S1, S8 parziale).
2. Sigillo nel journal e manifest (S3, S4).
3. Verificatore in streaming a segmenti (S2).
4. Compressione e archivio (S6).
5. Strumento di retention con blocchi e registro (S5, S7, S9).
6. Qualifica integrata con A4 e con il Clock multi-epoch (S10, S11).

Ogni passo è un commit separato con la suite verde e senza attivazione nei piani congelati.

## 7. Decisioni richieste

1. Il sigillo come record di controllo nel journal (`EVIDENCE_SEGMENT_SEALED`, nuova grammatica fra cicli).
2. Confine dei segmenti: proposta 50 000 frame / 64 MiB / 30 minuti, il primo raggiunto, sempre fra cicli.
3. Budget di disco della tabella § 3.7.
4. Journal della sessione viva: J3 per la fase 1.
5. Compressione `lzma` preset 6 per l'archivio (fase 1).
6. Formato compatto dei frame come fase 2 (circa 4× in meno sui frame compressi).
