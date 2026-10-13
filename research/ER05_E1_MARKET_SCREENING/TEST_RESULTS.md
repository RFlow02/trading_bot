# ER05-E1 — Qualificazione offline

Python pinned 3.14.7 / SQLite 3.54.0, `-B -s`, PYTHONUTF8=1, PYTHONDONTWRITEBYTECODE=1, pytest senza cache. Nessun test frozen, source pin o codice produttivo esistente modificato. Il codice E1 è nel package sperimentale e i suoi test vengono raccolti separatamente; il loader standard resta quello preesistente.

| Verifica finale | Esito | Evidenza |
|---|---|---|
| Nuovi test ER05-E1, processo seed 12345 | **42 PASS** | results/focused_release_seed12345.log e .json |
| Pair Selector, Quote Engine e nuovi E1, seed 0 | **288 PASS, 150 subtests PASS** | results/regressions_release_seed0.log e .json; comprende anche tutti i 42 nuovi |
| Esempio CLI offline, seed 0/12345 | snapshot.json, screening.json, screening.txt, shortlist.csv byte-identici | results/DETERMINISM.json e demo/ |
| Suite completa standard | **3467 test, 2 FAIL e 6 ERROR, 0 skip** | results/full_seed0.log e .json |
| Confronto baseline ER05-D3 | Stessi otto negativi, nomi/tipi/interi traceback identici; nessun nuovo negativo | results/SUITE_COMPARISON.json |
| Preservazione | Tutti i 26489 file preesistenti controllati identici nei quattro repository | results/PRESERVATION_VERIFICATION.json |
| Modalità pubblica con dati reali | **NOT_RUN** | Non è stata avviata un'acquisizione live |
| Economic replay/ranking | **NOT_RUN / NOT_IMPLEMENTED** | Nessuna fase economica o calibrazione attivata |

La suite globale **non è verde**. Gli otto problemi dipendono dall'ambiente che differisce dai pin frozen: due assert aspettano messaggi implementation hash/single-attempt e sei casi sollevano ValueError. Non sono stati bypassati, corretti o rietichettati. Il confronto usa gli interi blocchi traceback normalizzati solo per newline, non il solo ultimo messaggio. La baseline completa attuale contiene 3467 test, a differenza dei 3437 delle fasi precedenti; E1 non aumenta il conteggio del runner standard perché non lo modifica.

Il comando pertinente esclude soltanto test_live_market_universe.py, test live opt-in: nessuna regressione negativa è esclusa per ottenere verde. Gli import/test funzionano senza credenziali. La suite completa conserva la stessa lista live opt-in del runner corrente.

## Scenari coperti

- Active/inactive/missing flags; spot/quote errati; LIMIT_MAKER assente o non disponibile; API disabled distinta da richiesta fallita.
- Quote volume appena sotto, uguale e sopra 100.000; raw volume mancante non sostituito dal valore derivato di CCXT.
- Spread appena sotto/sopra e precisamente ai limiti 3/100 bps. Il controesempio float a mid 1000 è verificato contro l'esito del helper precedente.
- Quote zero, negative, locked/crossed, mancanti, bool, NaN e infinito.
- Tre bande teoriche/quantizzate e confronto diretto con Quote Engine/normalizer; distanze10/20/30 bps sull'esempio noto, target 100 per livello.
- Tick grandi, merge3→1 per lato, prezzi quantizzati a zero, PASS/PARTIAL/FAIL e mantenimento dei livelli originari.
- Minimo101 incompatibile con sizing100 pur passando budget 300; floor che rende actual notional inferiore al minimo 100; budget troppo basso.
- Griglia/mode mancanti o SIGNIFICANT_DIGITS non indovinati; DECIMAL_PLACES esplicito supportato.
- Input invertiti, tie rule deterministica, contatori cumulativi, nessuna blacklist BTC/ETH/USDC.
- Config errata/alterazione strategia rifiutata; parametri reference confrontati con PARAMS di ER05-C, senza chiamarne run.
- Boundary che rifiuta private/order endpoints, POST, host futures, body, query firmate e API key header.
- Client MEXC pinned nativo: **quattro GET simulati**. Il metodo HTTP di base è sostituito interamente e le risposte sono fixture. Nessuna richiesta esterna, ordine o endpoint privato raggiunto.
- Metadata raw active mancanti non interpretati come inattività dal default CCXT; stato inattivo con dati noti resta FAIL.
- Timeout API gestito con output INCOMPLETE/UNAVAILABLE e client chiuso.
- CLI fixture non crea il client, produce JSON/CSV/testo e rifiuta output preesistenti prima di qualsiasi connessione.

Non sono verificati dati reali di oggi, disponibilità attuale della venue, private account permissions/fee, FIFO, hidden liquidity, price bands, tutti i massimi ordine, condizioni temporali, fill reali o P&L. PASS della geometria riguarda minimi/griglia soltanto; PARTIAL con termine accorpato 300 può essere soggetto a ulteriori cap Risk. Non si deducono questi gate da uno snapshot.

## Correzioni durante lo sviluppo

Un expected iniziale assumeva che il float scartasse3 bps anche a mid 100: quel particolare esempio risulta leggermente sopra 3, mentre a mid 1000 risulta sotto. È stata corretta la nuova fixture, senza cambiare il test/formula preesistente. I gate Decimal erano già inclusivi in entrambi i casi. Un controllo aggiuntivo del parser active impedisce di trasformare raw metadata mancanti nel default false; la release finale è stata rieseguita nei test E1 e nelle regressioni pertinenti.

I log pubblicati si riferiscono alla release finale. Le esecuzioni preliminari restano nell'area di lavoro locale. Tutti i file preesistenti, inclusi i componenti coperti dalla suite completa, rimangono identici: non occorre riqualificare un cambio produttivo nascosto. Comandi riproducibili in REPRODUCE.md e nei metadata dei processi.
