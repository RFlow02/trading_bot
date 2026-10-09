# D1 — MEXC market data → supervised Paper

Aggiornamento del 9 ottobre 2026. Repository `RFlow02/trading_bot`, baseline `fc8d8be18f96371973ec598c15f45eba9540aab2`, branch master.

**Checkpoint D1.0 — MEXC Protobuf Decoder & Trade ID Verification. FASE 0 superata e decoder isolato implementato; D1 end-to-end non è completa. Health e Clock rimangono blocker.** Il checkpoint riguarda soltanto decoder, schema pubblico, test sintetici e questa documentazione. Nessuna sessione Paper live e nessun ordine reale; modifiche frozen non autorizzate.

## Risultato empirico: esito A

È stato aperto esclusivamente il WebSocket pubblico `wss://wbs-api.mexc.com/ws`, con ACK della sottoscrizione `spot@public.aggre.deals.v3.api.pb@100ms@ETHUSDT`. Il probe aveva limite di 8 secondi di acquisizione, 64 frame, 1 MiB per frame e 4 MiB totali. Gli stessi byte originali sono stati decodificati dal descriptor installato CCXT 4.5.78 e da quello MEXC ufficiale isolato.

| Evidenza misurata | Risultato |
| --- | --- |
| Frame binari originali catturati/decodificati | 1 / 1, 188 byte |
| Deal | 1 |
| Tag 5 tradeId presente e valorizzato | 1 / 1 |
| Conflitti prezzo/quantità/tradeType/trade timestamp | 0 |
| Tag 5 nel descriptor CCXT 4.5.78 | Assente; gli stessi byte restano in unknown fields |
| Tag 5 nello schema MEXC pinned | tradeId, corrispondente al wire originale |
| SHA256 frame originale | `a3eea923d7ebf77c421efb41fc5d1fb74d980b165f2275915d8d84db6d4452d4` |

Il deal osservato ha prezzo `2483.34`, quantità `0.00422`, tradeType 1, trade timestamp `1791574029709`, wrapper sendTime `1791574029800`. L'ID originale è stato confrontato nei file di evidenza fuori Git. Questo campione conferma l'omissione del descriptor CCXT e l'esistenza dell'ID nel frame; **non** dimostra copertura universale degli ID, continuità o assenza di trade persi.

La verifica del decoder finale sugli stessi 188 byte conferma ID, quattro campi comuni e conversione numerica esatta al confine float. È emerso inoltre un tag 6 varint nel deal, non definito nel descriptor ufficiale pinned: resta un campo opaco con location/tag/type/data. Non viene chiamato version, sequence o watermark e non autorizza completezza del feed.

Schema ufficiale fissato al commit [`0c9c4f35dd0fadc3a46a350e909a93379d81e811`](https://github.com/mexcdevelop/websocket-proto/tree/0c9c4f35dd0fadc3a46a350e909a93379d81e811). Tutti i 16 sorgenti della chiusura degli import sono stati confrontati con i rispettivi Git blob e SHA256 prima della compilazione. Descriptor SHA256 `dd6ccca25be0f5eaa9f7ac2347a6c9f0756bce0ff70a4e3041decc158ef31a0c`, generato con grpcio-tools 1.84.0. Il compilatore non serve al runtime del decoder. Le definizioni private appartengono alla chiusura ufficiale degli import; il decoder ammette solo tre canali pubblici ETHUSDT a 100ms.

CCXT installato, versione e tre source pin validati sono invariati. Nessuna API key, operazione privata o modifica del pacchetto. Due tentativi nel sandbox sono stati interrotti prima della cattura e conservati come tentativi incompleti; non sono risultati live positivi o errori 403 accertati. Il tentativo pubblico riuscito è terminato normalmente.

## Perimetro implementato

Quattro file nuovi non frozen:

- `market_data/market_files/mexc_d1_decoder.py`: DescriptorPool indipendente, envelope immutabile, trade con ID autorevole, prezzi/quantità originali Decimal e testo, versioni depth native, zero assoluto esplicito, BBO verificato, receive wall/monotonic distinti, SHA del frame e campi sconosciuti opachi.
- `market_data/market_files/mexc_schema/descriptor.pb` e `manifest.json`: asset dello schema pinned; il descriptor è un asset compilato dello schema, non una cattura runtime.
- `market_data/market_tests/test_mexc_d1_decoder.py`: fixture sintetiche costruite indipendentemente con tag/wire type espliciti e test negativi.

Il decoder impone limiti espliciti a byte, numero di elementi, lunghezza numerica e campi opachi. Rifiuta ID assenti/vuoti, tradeType fuori 1/2, quantità trade non positive, valori malformati, timestamp trade oltre publication, body/channel/symbol incoerenti, versioni malformate/range invertiti e campi noti con wire type errato. Non esegue deduplicazione di sessione, sincronizzazione book, IO di rete, quote o routing.

Correzione rispetto alla review: i DTO frozen Paper e il book baseline accettano int/float, non Decimal. Si conservano Decimal/testo raw nel decoder, convertendo con `exact_float` soltanto se finito e `Decimal(str(float(value))) == value`. Valori non fedeli sono rifiutati, mai arrotondati; nessuna modifica a Paper o common/numbers.

ValidatedMexc, BookSupervisor e collector rimangono la baseline esistente. Non sono stati modificati Integration, Recovery, PaperExchange/matching, OMS, Accounting, Risk, QuoteEngine, source pin o Git hook. Le modifiche utente a selector e run_tests.py sono preservate.

Driver causale, tap live/book, buffer/dedup di sessione, writer/seal D1 e runner Paper **non sono ancora implementati**. Non è stata aggiunta una seconda copia del book. Cryptofeed non è stata installata o adottata, come richiesto.

## Contratto temporale scelto, ancora da implementare

Architettura C: un driver seriale e RecoveryCoordinator unico owner operativo. MarketState as-of usa soltanto exchange time ≤frontier F e availability locale ≤cutoff D, registrando distintamente receive wall/monotonic. La availability del seed è il completamento del bootstrap, non il push precedente alla richiesta REST.

Il clock pubblico deve fornire un intervallo conservativo, campione non scaduto e controllo wall/monotonic. Con U limite superiore dell'exchange clock e B budget monotonic comprensivo di seal/START/PREPARED/routing:

```text
delta = ceil(U(D+B)) - F
quattro latenze effettive = quattro latenze base + delta
nuovi arrival/effect oltre G
G <= limite inferiore clock(D) - lag, e <= progresso verificato dei canali
```

I timestamp originali restano immutati. I due processing timestamp locali del ciclo usano D come tag logico del batch, conservando separatamente gli istanti CPU delle fasi; non vengono dichiarati istanti fisici di feedback. Budget superato prima/durante routing, clock indisponibile, evento nuovo tardivo ≤frontier chiusa, gap, overflow, perdita o writer failure devono bloccare/quarantenare. La compensazione non aggiunge due volte la latenza base. Questo probe non misura clock skew: il valore per una futura Health operativa resta UNAVAILABLE finché non campionato correttamente.

## Test e fidelity

25 test nuovi del decoder superati su fixture wire indipendenti. Comprendono confronto con CCXT, isolamento del descriptor, ID/side/time invalidi, float round-trip, corruzione pin/descriptor, overflow e clock separati. La verifica fuori Git sul frame reale è PASS.

La fidelity dimostrata riguarda la decodifica: il tag depth 6 è lastOrderCreateTime, distinto da wrapper sendTime; un livello con quantità zero rimane zero, una side assente rimane vuota e non genera cancellazioni. Non equivale a un test del book live. Ledger dedup, sequenze applicate dal driver, bootstrap/rest capture, as-of, efficacia ordini, replay/digest e fault injection D1 **non ancora verificati**.

Il runner generale `python -B run_tests.py` è stato avviato con TEMP/TMP nella workspace. Il primo tentativo nel sandbox è stato interrotto dopo un blocco nel bootstrap asincrono della baseline. Il tentativo successivo, con diagnostica dei blocchi, è registrato in `full_tests_recheck.log`; il risultato conclusivo è riportato nella sezione di verifica aggiornata sotto.

### Verifica conclusiva

Il runner generale ha eseguito **3043 test in 221.628 s: 3035 passati, 2 FAIL e 6 ERROR**. Tutti i 25 nuovi test decoder sono passati. Gli otto problemi riguardano i test Research di coverage/reconnect e derivano dal controllo `environment differs from frozen pin`; i due FAIL attendono un'altra ragione di rifiuto ma vengono preceduti dal controllo dell'ambiente. I medesimi 2 FAIL/6 ERROR Research Windows erano già segnalati nella specifica D1 precedente. Non sono stati modificati i pin dell'esperimento o i test per eliminarli; **la suite generale non è verde**.

Il controllo degli hash dei 158 file protetti, comprendenti i sorgenti frozen e i due file modificati dall'utente, è registrato separatamente. La verifica del decoder sul frame originale ha nuovamente controllato i tre source pin CCXT installati: PASS.

End-to-end MEXC fixture → driver → QE/Risk/OMS → PaperExchange reale → Accounting → Coordinator/SQLite: **NON ESEGUITO**. Anche place/ACK/partial fill/cancel race, no fill retroattivi, journal crash windows e chiusura/quarantena del nuovo profilo restano aperti. Non è stato usato global MATCH per certificare un cancel pendente.

## Misure e limiti

Probe reale: elapsed 9.9247 s e CPU 0.734375 s, inclusa gestione della prova; memoria non misurata. Nessuna misura di latenza privata, ordini o ciclo operativo.

Microbenchmark locale del decoder finale su 1000 decodifiche dello stesso frame: elapsed 0.01523 s, CPU 0.015625 s, mediana 12.8 µs, p95 17.6 µs. In una misurazione separata su 100 decode, tracemalloc rileva un picco di 60577 byte: solo allocazioni Python, **non** RSS, allocazioni native protobuf o memoria del runtime D1. Sono misure di questa esecuzione sul PC locale, non capacità garantita del sistema.

Non misurati: backlog/drops della futura catena, RAM del driver/recorder, ritardi di COMMIT/routing/feedback, reconciliation e CPU del Paper live. Nessuno zero artificiale sostituisce queste metriche.

Il modello Paper conserva limiti noti: snapshot 2000 a copertura parziale, quantità pubbliche aggregate, coda reale/ordine intramillisecondo non ricostruibili, latenze ipotizzate, TTL esistente e nessuna garanzia globale di completezza trade. Un solo frame non qualifica questi aspetti né la redditività.

## Arresto frozen e prossimo confine

Integration costruisce sempre Health NOT_WIRED; `_FreshPaperSession._health_config` vieta le fonti critiche attive, `_market_preflight`/execute impongono le uguaglianze offline e START non lega ancora evidenze D1 sealed. Il live richiede modifica frozen, esplicitamente non autorizzata nella richiesta corrente.

Il diff Health riesaminato resta nella workspace, **non applicato**: quattro file Integration, 36 aggiunte/5 rimozioni, SHA256 `d3dbde0abc4f9e1d61d0430470957c1e06961e382e243c51868b7231454c1010`. Supera il controllo di applicabilità e parsing/ordine AST. L'approvazione di quel diff non comprende Recovery: il profilo clock/owner/journal richiederà un ulteriore diff esatto, ancora da preparare sui contratti concreti del driver. Nessuna autorizzazione generica è presunta.

I test proposti includono forwarding Health e rifiuto prima di mutazioni, compatibilità offline, binding sorgente owned, clock/budget, dedup/book fidelity, replay identico, SQLite reale ai quattro COMMIT e pending cancel con intent/scheduling/deadline verificati. Il checkpoint D1.0 è autorizzato separatamente e conserva questi blocchi: non costituisce acceptance D1. Il futuro incremento end-to-end resta subordinato ai diff frozen autorizzati, ai test completi e allo smoke Paper supervisionato.

## Evidenze locali fuori Git

Workspace: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/d1_implementation/`.

- `phase0/capture_20261009T192706Z_6f4be3e8/`: frame originale, ACK, manifest, confronti CCXT/ufficiale e result.json.
- `real_decoder_verification.json`: verifica finale sugli stessi byte e microbenchmark.
- `proposals/D1_INTEGRATION_HEALTH_RECHECKED_UNAPPLIED.patch`, `review_manifest.json` e `D1_FROZEN_BLOCKER_AND_TESTS.md`: proposta esatta Health, controlli statici e test futuri.
- `full_tests.log` e `full_tests_recheck.log`: tentativo interrotto e runner conclusivo.
- `protected_before.json` e `protected_verification.json`: controllo dei sorgenti frozen e delle modifiche utente.

Questi percorsi sono locali e non saranno portabili con un clone del repository. Nessuna cattura/frame runtime o credenziale è inclusa fra i nuovi file del repository.

## Verifica del checkpoint D1.0

Il commit di checkpoint include esattamente cinque file: i quattro asset di codice/schema/test sopra descritti e questo documento. Le fixture wire sono sintetiche e incorporate nei test, senza payload runtime. Frame, log, temporanei, diff frozen non applicati e le modifiche utente a selector/run_tests.py sono esclusi dal commit. Componenti frozen, Git hooks e source pin CCXT restano invariati. Il push del checkpoint su master usa il post-commit hook esistente, senza --no-verify. Il risultato della verifica fresca pre-commit è riportato qui prima della creazione del checkpoint.

Prima del checkpoint: **25/25 test decoder passati** (0.649 s); runner completo **3043 test in 192.704 s**, 3035 passati, 2 FAIL e 6 ERROR Research. L'elenco completo degli otto problemi coincide con quello del runner precedente: nessuna nuova regressione osservata, suite generale ancora non verde. Il runner include Market Data, Replay, Integration, Recovery, Paper, Risk, OMS, Accounting e QuoteEngine. Verificati hash dei 158 file protetti e di tutti i 15 file nella directory degli hook: invariati. Log freschi `d1_0_decoder_tests.log`/`d1_0_full_tests.log` e confronto `d1_0_test_verification.json` restano nella workspace fuori Git.
