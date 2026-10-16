# D-LR-9 — Risultati verificati al passaggio di consegne

Data: 2026-10-16. Branch `halt-incremental-verification`, base `0bf9ecd`.
Implementazione lasciata da Claude, verificata da Codex senza integrazione con il branch Clock o merge su master.

## Esito e portata

Il costo delle transizioni è spostato nello slack fra cicli; all'halt rimane obbligatoria la rilettura di tutti i byte con verifica del seal. **Il costo finale resta O(byte), non O(1).** Il percorso completo da GENESIS resta il default senza opt-in.

Le prove sotto supportano il comportamento offline e il beneficio misurato sul runtime dedicato Python 3.14.7 / SQLite 3.54.0. Non qualificano il Clock multi-epoch, la sua integrazione con la verifica progressiva o un trial su dati pubblici reali.

## Misure esistenti, ora concluse

Origine: `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/halt_progressive_20261016/`. Lo script `runs.log` termina `== done 12:59:55`, con tutti gli exit code 0. Nessun benchmark è stato duplicato per il passaggio di consegne.

| Prova | Replay completo indipendente | Verifica finale progressiva + rilettura | Rapporto |
|---|---:|---:|---:|
| Combined 9000 cicli | 28,065 s | 1,149 s | 24,4× |
| Combined 100000 cicli | 341,243 s | 12,907 s | 26,4× |

In entrambe le prove seal e witness coincidono; il seal del probe indipendente che rilegge soltanto i byte coincide anch'esso. A 100000 cicli: 400001 record, 1663639 righe d'indice, seal SHA256 `d3875d5823fce29f6d055226461c1d3937fbee91934f5795d9489bccd44eac5b`.

**Questi sono tempi del componente di verifica finale, non tempi di un halt clean sul workload combined.** Il workload termina con esposizione e l'halt nativo rifiuta correttamente `active exposure cannot be silently abandoned`. I 9,59 ms di `halt_ms` a 100000 cicli misurano quel rifiuto e non sono un'accelerazione di un halt pulito. La chiamata di verifica separata confronta comunque stato live, replay progressivo e seal.

Il confronto flat temporizzato accelerato da 1800 aperture / 1804 cicli verifica invece un vero esito DRAINED + CLEAN:

| Misura | Replay completo | Progressivo |
|---|---:|---:|
| Chiusura nativa (`native_finish_ms`) | 2110,175 ms | 86,839 ms |
| Loop p99 | 18,604 ms | 18,638 ms |
| Deadline fisiche/sintetiche e slot saltati | 0 violazioni | 0 violazioni |
| Witness / seal finale | Coincidenti | Coincidenti |
| Successore | ACCEPTED | ACCEPTED |
| Verifica offline completa | VERIFIED | VERIFIED |

Entrambi producono lo stesso stato finale e certificato versione 3. Il validatore FWD_L_SAFETY_V1 continua a rifiutare checkpoint 4: questa è la variante di storage di ricerca dichiarata, non una modifica del profilo congelato.

## Costo spostato e limiti

Nel soak combined da 100000 cicli, verifica per ciclo: media 3,358 ms, p99 4,564 ms, max 7,927 ms. Questi tempi sono fuori da `loop_ms`, quindi vanno sommati quando si valuta lo slack di scheduling. Il loop ha p99 18,392 ms, max 364,185 ms, 7 campioni oltre 65 ms, 1 oltre 120 e 1 oltre 250. Il run è **non temporizzato**: tali soglie sono diagnostiche e non una prova di deadline native in tempo reale. Non si attribuiscono quei picchi a una causa specifica senza un'analisi dei dati host.

Il workload mantiene i conteggi dichiarati: 245457 PLACE, 300000 fill, 13635 reject e 9090 VETO. Rimangono 6 ordini residenti, massimo 12 durante il replay indipendente. Nessuna cancellazione di storia o rimozione della verifica finale è stata usata per ottenere il guadagno.

## Regressione verificata da Codex

- Test mirati V4, replay progressivo, manomissioni e fixture temporizzata: **150 eseguiti, nessun FAIL/ERROR, due skip V4 già previsti**.
- Suite completa branch halt: **3857 test, 2 FAIL + 6 ERROR, 3 skip**.
- Baseline immutata `0bf9ecd`, stesso runtime: **3850 test, gli stessi 2 FAIL + 6 ERROR e 3 skip**.
- Gli otto problemi coincidono per ID, cause e tracce, dopo la sola normalizzazione del percorso del worktree. Nessuna nuova regressione è emersa nel confronto.

Log e confronto esatto: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/multi_epoch_handoff_20261016/`, file `halt_targeted_tests.log`, `halt_full_suite.log`, `baseline_0bf9ecd_full_suite.log`, `SUITE_COMPARISON.json`. `HALT_HANDOFF_RESULTS.json` contiene le misure estratte e gli SHA256 dei JSON originali.

## Stato di integrazione

Il branch rimane separato, con modifiche locali non committate. Il percorso multi-epoch non usa ancora questa implementazione: i suoi budget devono continuare a considerare il replay completo finché una futura integrazione non sarà qualificata. Non si trasferiscono automaticamente i tempi del benchmark al piano Clock.

## Evidenza archiviata

Dati grezzi fuori dal repository in `stark_evidence/halt_progressive_20261016/` (51 file, 4,45 GB): journal, risultati, campionamento host, `runs.sh`/`runs.log` e, in `verification/`, i log della suite completa (branch e baseline), dei test mirati e il confronto `SUITE_COMPARISON.json`. Ogni file è verificabile contro `MANIFEST.json` (SHA256 `81f899bed03dc5cc59f6e30b4d856f06ad97c031a062c2196cb03bf92f79894a`), puntatore in `results_d_lr_9/RAW_EVIDENCE.json`.

Disegno e decisione: `D_LR_9_PROGRESSIVE_VERIFICATION.md`. Richiesta di origine: ottimizzazione dell'halt chiesta esplicitamente dall'utente il 2026-10-16, che soddisfa il gate "non ottimizzare l'halt senza un nuovo gate" del piano multi-epoch.
