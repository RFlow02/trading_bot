# STARK â€” D1.4B-10.1: Evidence Integrity Hardening

Baseline: `0d317b5df2c9454d889dad031a89a89f888dbbec`, repository `RFlow02/trading_bot`.

## Esito e perimetro

**SOFTWARE: ACCEPTED.** Il verdetto riguarda integritÃ  e classificazione delle evidenze, non redditivitÃ , completezza del feed o autorizzazione a una nuova Paper.

La correzione respinge payload diagnostici falsificati, opportunitÃ  duplicate, input di replay alterati e aggregati non confermati. Distingue un risultato negativo da una prova insufficiente; dati diagnostici mancanti non diventano zero.

Nessuna acquisizione live, nessun ordine reale, nessun nuovo consenso operativo. Validazione con fixture sintetiche offline e copie byte-identiche dei trial storici. La sessione operativa e il modello FIFO non sono stati modificati.

Evidenze della lavorazione: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/d1_4b10_1/`. Script e copie di baseline stanno fuori dal repository.

## Gate 0 â€” baseline e difetti riprodotti

All'inizio HEAD, master, origin/master e GitHub master coincidevano sulla baseline. Preservati l'hook `post-commit`, le modifiche locali a `market_universe_updated.py` e `run_tests.py`, la cartella non tracciata `Claude outputs/`, il piano e il registro monouso.

Conservati gli hash di 126 file: modifiche locali, hook, piano, registro e artefatti dei Trial 2, 3 e 4. Nessuna differenza alla verifica di preservazione. I replay storici usano copie create prima dell'implementazione.

Riproduzioni sullo snapshot isolato del commit originale:

| Controesempio | Prima |
| --- | --- |
| Lato/prezzo/quantitÃ  falsificati, stesso ID e timestamp | `QUALIFIED_EVIDENCE` |
| Prezzi di nove trade del Trial 3 modificati | 9 â†’ 0 opportunitÃ , ancora `FAITHFUL` |
| Duplicazione con nuovo indice contiguo | accettata dal verificatore originale |
| 66 opportunitÃ  nel fixture | report: 64, troncamento non esposto |
| OpportunitÃ  senza `trade` | `KeyError: 'trade'` |
| Shadow senza cicli con replay | `KeyError: 'mismatches'` |

La prima esecuzione delle sei regressioni sulla baseline ha prodotto 11 assertion failure e 4 errori. I casi sono conservati nei test; le riproduzioni esatte 9 â†’ 0 e dei KeyError sono in `exact_audit_counterexamples.json`.

## Root cause

Il journal frozen registra tipo, identitÃ , ordine e tempi di processamento, ma non l'intero payload di mercato o la coda Paper. L'identitÃ  del trade non dimostra prezzo, lato, quantitÃ , volume residuo o unicitÃ  dell'opportunitÃ . La contiguitÃ  degli indici da sola non impedisce la duplicazione dello stesso evento.

Il replay originale confrontava una proiezione dei metadati e delle risposte. Input economicamente diversi potevano produrre gli stessi ACK/CANCEL e restare `FAITHFUL`. Il report sommava solo i dettagli bounded e scartava i residui aggregati. Le strutture interne malformate erano dereferenziate senza una risposta controllata.

## Gate A/B â€” prove semantiche e replay

### Diagnostica V2 additiva

`SupervisedTrial._collect_diagnostics` registra nella riga CYCLE esistente:

- `inputs_sha256`: impronta esatta degli eventi effettivamente ammessi, in ordine, con tipo, payload completo, ricevuta, availability e provenance;
- `paper_orders_sha256`: impronta dell'intero snapshot nativo degli ordini Paper, inclusi quantitÃ , lifecycle, coda e fill cumulati;
- `amount_step` e `base_latency`: vincoli originali giÃ  posseduti dal runner;
- `capture_first_sequence`: prima sequenza nel flusso offerto alla sessione, mantenuta stabile. Non attribuisce alla sessione il bootstrap giÃ  consumato dal fixture prima della genesis.

Schema: `STARK_EXECUTION_DIAGNOSTICS_V2`. Le impronte viaggiano nella riga e nella fsync giÃ  esistenti, dopo il ritorno dell'owner. Nessuna nuova fsync per ciclo, nessuna modifica a route, feedback, Clock o autoritÃ  di matching.

### Fonte originale

Il nuovo modulo coeso `recovery/recovery_files/execution_evidence.py` contiene soltanto verifiche offline e riuso del PaperExchange nativo:

- `captured_events` decodifica i bytes originali col decoder pinned, confronta l'envelope completo, verifica ricevute e tempi, contiguitÃ , sorgente/generazione, decisioni di identitÃ  native e catena `prefix_sha256`;
- la conversione usa i numeri originali e le stesse regole dell'adapter: trade accettati, livelli APPLIED/ACTIVE, top copiato dal feed owner, esclusioni esplicite;
- il top derivato non viene ricostruito da un secondo book: il suo contenuto rilevante viene confrontato con l'impronta degli input realmente ammessi;
- `CapturedEvents` conserva bytes e eventi immutabili. Una lista slegata dalla cattura non Ã¨ una prova completa;
- impronte e confronti distinguono float esatti, interi e booleani. Nessuna tolleranza aggiunta. La decodifica numerica dei report rispetta il codec int/float del journal.

### `native_replay`

Richiede una cattura verificabile e prove CYCLE con catena e coda ancorate tramite `expected_final_sha256`. Verifica gli input completi contro la cattura e le impronte registrate; poi usa **lo stesso PaperExchange frozen** con frontiers, comandi e latenza originali.

Confronta ogni campo di `_event_metadata`, inclusi sequenza, prioritÃ , simbolo e tempi, ogni campo di `_response`, inclusi motivo e fill ID, e l'intero snapshot degli ordini. Le latenze V2 permettono di controllare anche ordini ancora pendenti senza inventare tempi di arrivo da eventi futuri mancanti.

Le opportunitÃ  di ogni ciclo sono prodotte dal modello nativo, non da un matcher alternativo. `verify_trial_evidence` confronta ordine, trade, quantitÃ  disponibile, ragione UNKNOWN, timing, provenance, dettagli bounded, contatori e aggregati con quelle opportunitÃ . Controlla anche l'unicitÃ  della coppia ordine/trade/tempo.

Il fault della raccolta resta latchato. Non vengono backfillati record, riprovati cicli o mutati ordini per recuperare una diagnostica mancante.

## Significato dei verdetti

| Verdetto | Significato |
| --- | --- |
| `QUALIFIED_EVIDENCE`, schema V2 | catena e coda valide, binding al journal e diagnostica dei cicli completati verificata contro input e modello nativo |
| `diagnostic_scope=COMPLETED_CYCLES` | una riga CYCLE_FAILED resta distinta: non si dichiara una diagnostica completa per il ciclo fallito |
| `FAITHFUL` | cattura originale verificata, prova semantica ancorata, input/stato/metadati/risposte coincidenti sull'intero replay dichiarato |
| `NOT_FAITHFUL` | contraddizione, input alterato/non source-backed o dato malformato; nessuna opportunitÃ  positiva attribuita al replay |
| `INSUFFICIENT_EVIDENCE` | mancano prove complete o il loro ancoraggio; non significa zero opportunitÃ  |
| `NO_CYCLES` | nessun START: nessun replay operativo possibile, senza eccezioni |
| `UNQUALIFIED` | diagnostica incoerente, incompleta, non supportata o non verificabile |
| legacy `NOT_RECORDED` | classificazione storica preservata; nessun campo diagnostico inesistente viene attribuito al trial |

Una dichiarazione diagnostica V1 con cicli completati non viene promossa a verifica semantica V2. Le evidenze legacy prive della dichiarazione mantengono la verifica storica, con diagnostica `NOT_RECORDED`.

## Gate C/D â€” report e input incompleti

`execution_quality_report` distingue:

- opportunitÃ  totali verificabili, dettagli registrati e opportunitÃ  troncate;
- volume dettagliato, aggregato troncato e totale;
- `event_details_complete` e `totals_verified`;
- conoscenza FIFO non disponibile (`fifo_unavailable`), separata da KNOWN/UNKNOWN;
- totali per ordine non disponibili quando il residuo troncato non Ã¨ attribuibile dai record. I dettagli mancanti non vengono inventati.

I contatori cumulativi e gli aggregati troncati sono controllati dal replay nativo, non soltanto tra loro. Un aggregato numericamente plausibile ma falso viene respinto.

Il risultato `NO_CYCLES` ha sempre `mismatches` e campi coerenti. I campi interni mancanti, i numeri non finiti, i contatori malformati e le catture corrotte producono risultati controllati. Una diagnostica in fault o non qualificata restituisce totali non disponibili, non zero. I fill CERTIFIED continuano a provenire esclusivamente dal journal.

## Gate E â€” equivalenza

Confrontate le stesse quattro traiettorie sulla baseline isolata e sul codice corretto:

| Traiettoria | Esito prima/dopo |
| --- | --- |
| UNKNOWN, trade al prezzo durante cancel pending | identico |
| KNOWN, fill parziale e trade oltre il limite | identico |
| Availability differita | identico |
| LATE, fail-closed e quarantena | identico |

Confrontati record del journal, ordini Paper, risposte, state_json, frontier, opportunitÃ  native e marker. Normalizzati solo identificatori casuali/percorso del fixture e i tre digest che includono tali identificatori; i contenuti corrispondenti sono confrontati integralmente.

PaperExchange, FIFO, QuoteEngine, OMS, Risk, Accounting, Recovery, DurableJournal, consensi, piano e budget non sono stati modificati. La fixture conserva ora il prefisso originale di bootstrap, necessario per controllare la catena della cattura; questo non cambia gli eventi offerti nÃ© la traiettoria.

## Gate F â€” regressioni, mutation test e benchmark

18 nuovi test regressivi, con subtest avversariali su prezzo, taker side, order side, quantitÃ , volume residuo, nuovo indice duplicato, associazione ordine, provenance, availability, trade non processato, stato, proof mancanti, ancoraggio, tipi esatti e frame manomessi.

Test di capacitÃ  a 63/64/65 e 66 opportunitÃ : totali e volume corretti; residui non attribuiti arbitrariamente ai singoli ordini. Test di diagnostica in fault: totali null, fill ancora letti dal journal. Tutti i 78 test mirati sono verdi.

Mutation test conclusivi: **16/16 rilevate semanticamente sulla versione finale**, con gli hash dei sorgenti conservati in mutations.json. Le mutazioni vivono solo in memoria in interpreti separati. Un kill richiede assertion failure semantiche e assenza di errori di parsing/import/sintassi; non si conta un errore di caricamento come successo.

Full suite finale: **3.435 test in 365,908 secondi; nessuna nuova regressione**, 2 FAIL + 6 ERROR storici Research. Restano richiesti gli otto esiti Research con identitÃ  e traceback identici.

Benchmark sul fixture con burst di 66 trade, 18 cicli e 8 verifiche complete; osservazioni empiriche, non garanzie di worst case:

| Misura | Baseline | Correzione |
| --- | ---: | ---: |
| raccolta diagnostica, p50 | 0,272 ms | 0,365 ms |
| raccolta diagnostica, massimo campionato | 0,595 ms | 1,933 ms |
| verifica completa, p50 | 3,959 ms | 31,535 ms |
| verifica completa, massimo campionato | 9,648 ms | 44,989 ms |
| evidenza del fixture | 131.037 B | 136.870 B |

La verifica completa avviene offline/dopo il trial. Il costo di raccolta Ã¨ fuori dal tratto Dâ†’route/feedback. La dimensione resta limitata dalla capacitÃ  esistente dell'evidenza; un overflow non diventa una conferma positiva.

## Replay storici su copie

| | Trial 3 | Trial 4 |
| --- | --- | --- |
| evidenza legacy | QUALIFIED, NOT_RECORDED | QUALIFIED, NOT_RECORDED |
| PLACE / ACK / CANCEL_CONFIRMED / fill | 1 / 1 / 1 / 0 | 1 / 1 / 1 / 0 |
| tempo a riposo | 4.635 ms | 4.626 ms |
| nuovo replay | INSUFFICIENT_EVIDENCE | INSUFFICIENT_EVIDENCE |
| opportunitÃ /coda ricostruite come verificate | non disponibili | non disponibili |

Mancano le prove originali dei payload ammessi e dello stato Paper per ciclo. La coincidenza dei soli metadati/ACK/CANCEL non dimostra la fedeltÃ  delle opportunitÃ . I precedenti risultati 9 e 3 restano nei report storici, invariati; non vengono ricertificati o sovrascritti.

## File e limiti

- `execution_evidence.py`: cattura verificata, codec numerico esatto, impronte e replay nativo.
- `supervised_trial.py`: sole prove diagnostiche additive V2, dopo la chiamata owner.
- `trial_evidence.py`: controlli semantici, tipi, unicitÃ , aggregati e risultati controllati.
- `execution_quality_report.py`: replay rigoroso, truncation esplicita e dati non disponibili.
- fixture/test: prefisso completo, prove positive e controesempi senza indebolire assert preesistenti.

L'ancoraggio dipende dalla conservazione affidabile del digest finale esterno. Gli hash dimostrano coerenza con quanto registrato, non autenticitÃ  contro un amministratore che riscriva insieme dati e ancore. Restano condizionali completezza dei trade WS, publication delay, robustezza hardware/power loss e validitÃ  economica del FIFO. Il modello non espone l'etÃ  del livello all'arrivo: il campo live rimane `NOT_EXPOSED_BY_PAPER_EXCHANGE`.

La consegna termina con verifica, report e commit/push. Nessun nuovo esperimento Paper viene avviato.
