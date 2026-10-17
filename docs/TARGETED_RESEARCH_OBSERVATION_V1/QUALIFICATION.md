# Qualificazione offline — Targeted Research Observation V1

Base: `origin/master` aggiornato al commit `b946ea0e106f847134eb5cb52ca281e11ee1b2cb`. Branch dedicato: `feat/targeted-research-observation-v1`. Nessuna modifica a master, nessuna acquisizione MEXC live e nessun ordine.

- **21 nuovi test**, inclusi nel controllo mirato: **143 test PASS**.
- Suite completa sulla base: **4124 test**, `FAILED (failures=2, errors=6, skipped=3)`.
- Suite completa sul branch finale: **4145 test**, `FAILED (failures=2, errors=6, skipped=3)`.
- Le **8 identità non verdi** e i test saltati coincidono esattamente con la base. La suite completa non viene dichiarata verde; nessun test, pin o soglia è stato indebolito. I dettagli dei problemi preesistenti sono nei due log integrali e in `evidence/qualification.json`.
- Tutti gli otto casi preesistenti arrivano a `environment differs from frozen pin`: sei ERROR diretti, più due FAIL nei test che si aspettavano invece i messaggi `implementation hash` e `single-attempt`. Nessun pin viene aggiornato per superarli.
- **13 scenari differenziali**: report integrali e sequenze di chiamate Legacy/Balanced identici byte per byte, con clock, git head e percorso configurazione congelati. Include shortlist, prescreen-only, universo senza ticker validi, quote non valide, storia, feed interrotto e sostituzione Balanced. SHA-256 comune: `de70a43dd3bb0f73a5916e95c38fc3be8b5fb1e6dffa693488d674378c684f48`.
- **4 mutazioni rilevate** in una copia temporanea: sostituzione delle coppie richieste, bypass listing, perdita buffer parziali, rimozione vincolo Research. I 21 test originali passano; ogni difetto introduce un esito non verde. Codice originale ripristinato in ogni caso.
- I profili del vero observer, costruiti offline dai medesimi campioni, sono identici con e senza raccolta delle evidenze. Un feed interrotto conserva tre campioni parziali per coppia senza inventare campioni post-fill.
- Il controllo di confine verifica 13 funzioni native identiche a livello AST, incluse formule post-fill e parametri observer. Quote Engine, OMS, Paper, Risk, Accounting, Recovery, Instrument, Pair Selector, filtri Universe/listing, Balanced e configurazioni restano invariati.
- Tre blocchi PowerShell validati sintatticamente; gli argomenti dell'esempio sono stati passati a `_research` senza chiamare `observe`: IOTX/USDT, ZK/USDT, 600 secondi, intervallo nativo 0,5 secondi.

## Correzioni durante lo sviluppo

Una prima aspettativa del nuovo test prevedeva `MAX_ITERATIONS`; la precedenza nativa ferma prima per `MAX_CONSECUTIVE_NO_SESSION`. È stata corretta l'aspettativa, senza cambiare la logica del controller. Il controllo completo del branch è stato riavviato dopo le correzioni e usa il codice finale.

La revisione ha individuato una perdita di evidenza nel nuovo percorso: un errore dei ticker poteva far perdere al report i metadata già acquisiti. Ora metadata e autorizzazioni API vengono conservati subito; ogni richiesta riceve `ADMISSION_UNAVAILABLE` con la fase del fallimento. Un test avversario copre questa correzione.

Il controllo finale degli artefatti ha rilevato anche una conversione dei fine riga nei log delle mutazioni su Windows. Il relativo runner ora scrive byte UTF-8 esatti: ogni hash dichiarato coincide con il file salvato. Le quattro mutazioni sono state rieseguite e rilevate dopo questa correzione; nessun sorgente Research è cambiato.

## Limiti

Nessuna prova live di ammissione, qualità o coverage per IOTX o ZK: i test usano metadata e campioni sintetici. La durata nominale di 600 secondi non garantisce 600 secondi di osservazione utile. Non cambiano i filtri di ammissione: una coppia esclusa rimane esclusa.

La copertura degli annunci di delisting resta UNKNOWN, secondo il controllo esistente. I campioni post-fill sono proxy da trade pubblici. `COMPLETE`, un profilo rankable o una copertura migliore non significano profitto, edge o rilascio. Il file Selector resta esplorativo. Nessun aggiornamento dei pin del registro, nessuna nuova qualifica e nessuna estensione del TTL dell'orchestratore.

## Riproducibilità

`evidence/offline_test_runner.py` esegue `run_tests.load_tests` con blocco delle connessioni esterne, oppure accetta nomi di moduli per le verifiche mirate. `differential_runner.py ROOT OUTPUT_JSON` riproduce i 13 scenari. `mutation_runner.py ROOT OUTPUT_DIR` opera esclusivamente su una copia temporanea; la directory di output deve essere nuova ed esterna al checkout.

`evidence/qualification.json` registra gli hash dei sorgenti finali; `EVIDENCE_MANIFEST.json` lega tutti gli artefatti ai byte originali. I log completi riguardano la base e il branch finale, con lo stesso runtime e lo stesso harness offline. Il precedente avvio interrotto della suite sul branch non viene usato come risultato di qualifica.
