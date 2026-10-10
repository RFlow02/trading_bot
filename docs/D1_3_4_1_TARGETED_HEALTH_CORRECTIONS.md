# D1.3.4.1 — Targeted Health Corrections

Baseline: `41c76f20704c6ca3e311892a809304062c1027a7`, repository `RFlow02/trading_bot`, branch `master`.

Incremento correttivo circoscritto: skip Health sicuro, superseding concorrente e diagnostica persistente dei dinieghi terminali. Nessuna riprogettazione Health o riconciliazione, nessuna nuova astrazione, coda, coordinatore, thread o processo di produzione. Questo report non dichiara acceptance architetturale né qualificazione live.

## Decisioni ed effetti

Il preflight continua a valutare **Risk nativo** con Health effettiva e proposte vuote. Uno skip `TimedCycleSkipped("HEALTH_VETO", offered_events)` è possibile esclusivamente con:

- Azione esattamente `VETO_NEW_ORDERS`; latch corrente e risultante `NORMAL`.
- Riconciliazione corrente `OK`, completata e temporalmente disponibile a D, con owner esclusivi invariati.
- Nessun ordine nei due indici OMS, nessun ordine o risposta trattenuti da Paper, inventario base zero, nessun fill applicato, nessun evento Paper pendente, evidenza execution completa e Paper non fallito.
- Nessun fault terminale del driver/frame buffer, sorgente non intenzionalmente chiusa, nessuna violazione di binding/provenienza o coerenza temporale.

Lo skip non porta il nuovo latch, non genera ID, non scrive START o altri record, non schedula né consuma eventi, non esegue routing o advance. Restituisce **l'intera stessa tuple** degli eventi offerti, compresi quelli che sarebbero ADMIT; il chiamante conserva il percorso bounded già esistente e deve riproporli. Stage torna `IDLE`, lease e stato `RUNNING` rimangono coerenti. Un arresto pulito della sessione vuota resta verificabile.

Il controllo è deliberatamente conservativo: anche ordini o risposte storici trattenuti impediscono questo percorso. Non si introduce un lifecycle per eliminarli e non si promette retry automatico o guarigione del feed.

| Caso | Esito prima degli effetti |
|---|---|
| Health VETO, owner riconciliati, nessuna esposizione o effetto execution/pending | Skip sicuro, eventi intatti, nessuna quarantena |
| Snapshot normalmente superseduto / ultimo snapshot disponibile dopo D | UNAVAILABLE, nessuna autorizzazione futura; skip solo alle condizioni sopra |
| Health VETO con ordini, inventario, risposte, fill o eventi pendenti | Fail-stop conservato; nessuna cancellazione sintetica o drain fuori dal percorso supervisionato |
| HARD_STOP nativo | Terminale anche a sessione vuota; latch e reason code conservati |
| Recovery UNRESOLVED, owner diversi, confronto successivo a D o errore storage | Terminale; nessun MATCH assunto o skip cieco |
| Clock/evento causale invalido, binding diverso o fault terminale della sorgente | Terminale |

L'adapter distingue ora `FEED_NOT_AVAILABLE_AT_CUTOFF` (normale indisponibilità futura) da `FEED_CLOCK_INCOHERENT` (receive/availability incoerenti oppure availability e D incoerenti quando il dato è già disponibile). Le soglie e i reason code **Risk** restano invariati; la nuova causa appartiene alla diagnostica Health. Il Clock nativo e la classificazione degli eventi continuano a precedere il nuovo skip.

## Test concorrente deterministico

Il feed pinned reale su wire sintetico pubblica un nuovo frame APPLIED/ACTIVE sul proprio thread mentre Recovery/SQLite lavora in un unico worker esclusivo. Due barrier fissano l'ordine, senza sleep: Recovery osserva D=100, il publisher cambia la quantità bid da 10 a 11 con disponibilità a 101, Recovery valuta il MarketState precedente.

La nuova prova non diventa OK retroattivamente: Risk vede `FEED_NOT_AVAILABLE_AT_CUTOFF` e VETO. Nessun START, routing, advance, mutazione owner o quarantena; eventi ADMIT e DEFER restano intatti. A D=300, lo snapshot aggiornato è disponibile, Health e Risk autorizzano il normale ciclo vuoto; l'evento ormai ammissibile viene consumato e quello futuro rimane DEFER. Il worker conclude con clean halt e shutdown. Nessun executor o buffering aggiunto al runtime.

Lo slot resta l'ultima osservazione immutabile, senza storico as-of o fallback alla prova superseduta. Il comportamento scelto è uno skip conservativo finché uno snapshot coerente può essere offerto a un cutoff successivo.

## Diagnostica persistente

`quarantine.json` conserva i campi di controllo esistenti (`version`, `session_id`, `stage`, `reason`) e aggiunge, quando esiste una decisione nativa validata, il solo campo diagnostico opzionale `risk_decision`. Riusa esattamente `_risk()` di `prepared_batch_journal`: action, reason code ordinati, primary reason, unavailable signals, valutazioni e next latch non vengono ricostruiti arbitrariamente.

Vale per dinieghi Health prima di START e HARD_STOP dei normali cicli timed/offline. Errori Recovery senza una decisione mantengono l'identità originale e non inventano una decisione Risk. Il marker resta esclusivo, sincronizzato e best effort: un errore di scrittura non può rendere pulita la sessione o mascherare l'errore iniziale. Il journal SQLite, codec, versioni e record sono invariati; il marker non acquisisce autorità di restore.

## Verifica

- Test pertinenti Health, timed, supervision, continuity, Coordinator, Clock e Risk Integration: **202 PASS**, 278 subtest PASS.
- Health finale dopo il guard della sorgente intenzionalmente chiusa: **23 PASS**, 25 subtest PASS. Sette metodi nuovi; tre aspettative VETO aggiornate al comportamento esplicitamente richiesto. Un'asserzione iniziale del nuovo test riferiva un campo MarketInputs inesistente ed è stata corretta usando il contratto reale, senza cambiare Risk.
- **Unica suite completa finale:** 3.212 test. 3.204 PASS. 2 FAIL e 6 ERROR Research storici; 245.461 s. exit 1 atteso per gli otto problemi noti.
- Confronto baseline: identità, tipo FAIL/ERROR e cause degli otto problemi confrontati esattamente con il runner D1.3.4 salvato; nessuna nuova regressione. I sei ERROR e i due FAIL restano legati a `environment differs from frozen pin`, con le due aspettative regex storiche non soddisfatte.
- `git diff --check`, perimetro, hash hook e modifiche utente, assenza di staging estraneo: PASS; soltanto i cinque file elencati appartengono all’incremento. Hash delle tre modifiche/patch utente e dei 15 hook identici alla baseline conservata.

La riconciliazione nativa è identica alla baseline, verificata sul testo dell'intero metodo; nessun cache, shortcut o ottimizzazione. Le riletture e i confronti completi del journal rimangono un costo crescente con la storia. In questo incremento non è stata indicata o misurata una cadenza live da qualificare: non si deduce una violazione o una garanzia dai tempi della suite sintetica. Nessun nuovo benchmark.

## File dell'incremento

1. `recovery/recovery_files/fresh_session.py`
2. `recovery/recovery_files/health_evidence.py`
3. `recovery/recovery_files/recovery_coordinator.py`
4. `recovery/recovery_tests/test_health_integration.py`
5. `docs/D1_3_4_1_TARGETED_HEALTH_CORRECTIONS.md`

Esclusi e preservati: le due modifiche utente (`market_universe_updated.py`, `run_tests.py`) e la patch utente non applicata in `Claude outputs/`. Catture, log, XML, benchmark e script temporanei sono fuori dal repository.

Risk e relative soglie, OMS, QuoteEngine, Accounting, PaperExchange, Clock, journal/schema/codec, source pin CCXT e hook Git invariati. Nessuna patch frozen preesistente applicata; i tre file Recovery/Health corretti appartengono al perimetro richiesto. `paper_qualified=False` e i blocker operativi restano: P/B/skew e composizione live richiedono evidenze reali, disponibilità delle feature e lag sotto carico; esposizione dopo fail-stop resta irrisolta senza il percorso autorizzato. Nessun ordine reale, Lifecycle o incremento successivo avviato.
