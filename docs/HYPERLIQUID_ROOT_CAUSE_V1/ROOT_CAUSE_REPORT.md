# STARK — Root Cause Investigation & Corrective Engineering V1

Baseline richiesta e verificata: `qualification/hyperliquid-v2-final-v1`,
`62947389807bdb46c33b56a16f176a427ffd67ea`, pulita. Branch di lavoro:
`fix/hyperliquid-research-root-causes-v1`. Sorgenti congelati:
`a4c69a619b5d420d2eff069ce88f0b959de2c90c`. Nessun merge master.

Sono corretti l'accoppiamento del percorso Research/CLI e un difetto temporale
di confine. La profondità non pubblicata e gran parte dei markout mancanti
restano limiti osservati. Nessuna coppia reale è qualificata e nessun Paper
pubblico è stato avviato. Il sistema non viene dichiarato production-ready.

## Risultato verificabile

| Problema | Gravità | Stato richiesto | Esito sintetico |
|---|---|---|---|
| Q04, import Research → MEXC/CCXT | MEDIUM | ROOT_CAUSE_CONFIRMED_AND_FIXED | Utility pure estratte, API legacy riesportate; Research e CLI importano/eseguono senza quei moduli |
| Q05, full depth 10bps non osservata | HIGH | ROOT_CAUSE_CONFIRMED_STRUCTURAL_LIMIT | Il feed a precisione piena è troncato; lower bound visibile separato, nessuna profondità aggregata inventata |
| Q06a, errore float alla soglia 250ms | MEDIUM | ROOT_CAUSE_CONFIRMED_AND_FIXED, su HL | Associazione temporale HL in nanosecondi interi, stessa formula e tolleranza |
| Q06b, osservazioni realmente mancanti | MEDIUM | PARTIALLY_MITIGATED | Causa di ciascun missing esplicita; alternativa L2 diagnostica, scarsità non risolta |
| Q07, estensione wire `spread` | LOW | PARTIALLY_MITIGATED | Schema osservato validato in quarantena; contratto semantico ufficiale e uso nativo restano UNRESOLVED |

Nessun CRITICAL confermato nel perimetro. Questa classificazione non dimostra
l'assenza di altri difetti. Le categorie FIXED/STRUCTURAL LIMIT/PARTIAL/OPEN non
sono equivalenti a qualifica statistica o economica.

FULL iniziale: **4547 test, 4544 PASS, 3 SKIP**, exit0,327.44s runner,
327.88s harness. FULL finale: **4571 test,4568 PASS,3 SKIP,280 moduli,314.06s runner/320.23s harness**. Tutte le4547identità
baseline devono essere preservate con lo stesso stato; il confronto completo,
i worker e i checksum sono in ROOT_CAUSE_EVIDENCE.

## M0 — Metodo e integrità

Letti i documenti delle due consegne Hyperliquid e il protocollo nativo
`docs/MARKET_RESEARCH_PAIR_SELECTION_V2/PROTOCOL_V1.md`. Esaminati moduli, test,
raw, piani, checkpoint, seal e sonde storiche. Verificati i74hash dell'ultima
consegna e i66della review precedente. I secondi vanno confrontati con c017d1d:
quattro file runtime/receipt sono legittimamente cambiati nella release seguente.
Non confondere una verifica contro il checkout successivo con corruzione storica.

Tre campagne archiviate sono ricostruite due volte ciascuna sui rispettivi
sorgenti9915031,4e8d838,6294738: digest attesi esatti, nessun errore builder,
shortlist vuote. Il nuovo codice rifiuta correttamente i vecchi source pin;
le proiezioni forensi sugli stessi wire non vengono chiamate nuove qualifiche.

Checkout operativo originale: master07b461f,1934file e stato delle modifiche
locali preservati. `sources/` non è stato toccato. Il lavoro usa clone baseline
immutabile, clone candidato e due capsule storiche isolate. Nessuna rete di
mercato durante le FULL; ambiente test senza credenziali di trading. Il guard
Python limita le socket esterne ma non è un firewall OS e i figli con -E possono
ignorare PYTHONPATH: non si afferma isolamento assoluto.

## Catena causale e primo punto di perdita

```mermaid
flowchart TD
 API[API pubblica e subscription fisse] --> W[Wire conservato e hash]
 W --> A[Adapter: snapshot completo e identità trade]
 A --> N[ResearchChannels: clock e dedup]
 N --> R[Journal SQLite + checkpoint + seal]
 R --> B[Evidence Builder e replay causale]
 B --> S[Statistica V2 nativa]
 S --> D[Selection V2 separata]
 D --> G[Registry + Portfolio]
 G --> P[U1 / Risk / OMS / Paper / Accounting / Journal]
 W --> Q[Profili forensi separati senza autorità]
```

| Finding | Primo confine responsabile | Propagazione osservata fino all'admission |
|---|---|---|
| Q04 | Import di un digest/helper da moduli che definiscono recorder o motori IO | Caricamento transitorio CCXT prima di qualsiasi funzione HL; risolto senza cambiare gate |
| Q05 | API/wire full precision pubblica un prefisso del book | Normalizzatore corretto → depth completa None → BOOK/QUOTE non ready → coverage/statistica insufficiente → niente candidato/admission |
| Q06a | `replay_symbol`: conversione del tempo intero in float prima del matching | Match esatto250ms può diventare missing → conteggi/statistiche potenzialmente ridotti; non osservato nei capture consegnati |
| Q06b | Mancanza di quote causalmente disponibili nel wire entro i limiti del protocollo | Entry o futuro non identificabili → post-fill assente, oppure censura → sufficienza non inventata → shortlist vuota |
| Q07 | Disallineamento fra wire aggregato e schema nativo deliberatamente ristretto | Rifiuto parser prima del Market State, non notional corrotto; ispezione distinta senza accesso a selection |

## Q04 — Root cause architetturale

Tre cammini distinti erano reali: `research_evidence`→`market_observer`→CCXT;
`encoded/digest`→`research_recording`→`ValidatedMarketRecorder`→`validated_mexc`;
`orchestration.contracts`→`supervised_trial`→`execution_evidence`→driver MEXC.
Il runner importava inoltre Paper/replay all'avvio anche per prepare/evaluate.
Non era provata alcuna connessione o istanza exchange a causa dell'import.

Estrazione minima di12funzioni con corpi/signature/default AST identici in quattro
moduli common; vecchi nomi MEXC/observer/recorder/Recovery restano riesportati.
I due digest mantengono convenzioni diverse: quello Research include newline,
quello degli artifact Recovery no. Import specifici del loader MEXC restano
locali a quel loader; quelli Paper si caricano al confine Paper/replay.

Prova RED sulla629: il blocco degli import non necessari interrompe il percorso.
GREEN: stesso blocco, import di Evidence/Channels/plan/selector/CLI/diagnostica e
uso puro riusciti. Chiusura runtime osservata:518→50moduli, CCXT presente→assente,
moduli MEXC presenti→nessuno. Sono due misure di import, non un benchmark ripetuto.

File baseline: `research/research_files/research_evidence.py:19–29`,
`market_data/market_files/market_observer.py:1–16`,
`orchestration/contracts.py:13`, `validated_mexc.py:8–12`.
File finali: common/*, `research_evidence.py:19–30/54–56`, runner:177/220–221.
Impatto: packaging, avvio e superficie di dipendenze, non nuova autorità V2.
Riproducibilità: test_decoupling.py e Q04_EXACT_BODY_PROOF.json.

Il percorso completo Paper conserva dipendenze native, fra cui utility in
`integration/integration_files/hyperliquid_paper.py:36` e i validatori di evidenza
MEXC in Recovery. Non è stata eliminata CCXT dall'intero repository. La prova
senza CCXT riguarda esattamente Research/CLI pure e non l'esecuzione Paper.

## Q05 — Root cause della depth

L'endpoint REST documenta al massimo20livelli/lato e aggregazione nSigFigs2–5;
mantissa1/2/5 è ammessa solo con5. WS dichiara snapshot,20livelli slow o5fast.
Non è un delta da accumulare. Le fonti ufficiali consultate non specificano
rounding direzionale, intervalli/inclusività dei bucket o prezzo dei costituenti.
[Info ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint),
[WS ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

Nel campione45s×3,28snapshot per asset HYPE/UBTC/UETH:0%full-band. Calcolo
STARK verificato: cutoff per lato dal touch,10bps=.001, somma price×size in USDC,
testimone strettamente esterno necessario. Nessun errore di unità, omissione
di delta o bug di copertura dimostrato. I20livelli non provano book esaurito.

Due book completi con lo stesso prefisso pubblicato e diverse code dentro la
banda sono indistinguibili al client. Analogamente, anche conoscendo un bucket
[100.1,100.2), label100.1/size10 non distingue size a100.1 da size a100.19.
Con touch ASK comune100 e cutoff10bps=100.1, quel bucket contribuisce1001oppure0.
Gli altri livelli, touch e spread possono essere identici. Il prodotto label×size può sovrastimare.
Il campo spread non restituisce i prezzi costituenti né entrambi i touch esatti.

L'adapter separato `hyperliquid_experimental_depth.py:24` misura solo il lower
bound del prefisso **full precision** con aritmetica razionale esatta; richiede
provenance esplicita della richiesta, mantiene full depth UNKNOWN quando manca
il witness.200oracle deterministici con80livelli, prefissi1..20, scale1e-20..1e20,
confini/asimmetrie e concentrazione non mostrano sovrastima. Non è un adapter
aggregato né una sostituzione della metrica nativa. Il limite di risorse numeriche
è esplicito e fallisce chiuso.

Un'alternativa ufficiale esiste: snapshot L4 da stato del nodo e stream di
aggiornamenti; serve un'infrastruttura diversa, non una paginazione l2Book.
[Schema L1/L4](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/nodes/l1-data-schemas),
[nodo ufficiale](https://github.com/hyperliquid-dex/node).
Non è stato installato/avviato un nodo. La strada aggregata richiede un contratto
verificabile o un oracle L4 prima di un adapter qualificante; un fit sui dati
visibili non dimostra i costituenti invisibili.

## Q06 — Due cause da non confondere

### Difetto software confermato e corretto

Trade ricevuto a118ms, target1s=1118ms, futuro1368ms: il delta intero è250ms.
In float, `1.368-(.118+1)` vale circa.2500000000000002 e la baseline lo rifiuta.
RED conserva input/output e asserzione EXACT_250MS_FALSE_MISSING.

`research_evidence.py:296–375` offre ora `markout_clock_ns=True`, attivato
esplicitamente dal builder HL:102. Bisect, target, fine finestra, lag e known_at
usano gli interi originali; prezzo/markout/entry edge non cambiano formula.
250000000ns accettati,250000001ns rifiutati, nessun epsilon o allargamento.
I test coprono tempi di attività diversi, target esatto, ±1ns e censura.
Default MEXC invariato: il suo difetto float di confine rimane noto e richiede
un incarico/riqualifica legacy separati, non viene dichiarato risolto globalmente.

### Limite di osservabilità empirico

434outcome ricostruiti individualmente con trade ID, event order, tre clock,
ultimo/nearest pre-trade source mid, target, primo futuro e lag. Il matcher
indipendente intero e la baseline concordano su tutti; dopo il fix nessun cambio
di validità, valore economico o summary sui capture conservati. Il nuovo bug
non viene presentato come spiegazione delle loro numerose assenze.

Nel solo campione principale288outcome:91validi,12censurati,185missing osservabili.
Cause primarie esclusive:120primi futuri oltre250ms,6nessun futuro nella finestra,
53entry stale quando il futuro è disponibile,6nessun entry BBO ricevuto.
Le cause possono coesistere: il JSON conserva separatamente entrambi gli assi;
la tabella assegna prima censura, poi disponibilità futuro, poi entry.

Il profilo BBO+L2 usa soltanto snapshot reali, source e receive originali e expiry
separata. Non crea eventi da checkpoint o carry-forward, non interpola e non
allarga il lag. Conflitti fra quote dello stesso source time non creano entry
valide. Nei tre studi storici produce93/37/1validi contro91/35/0della baseline:
cinque match diagnostici aggiuntivi su434, senza qualifica o stima di edge.
Non è una soluzione dimostrata alla missingness; il feed BBO è pubblicato al
cambiamento del blocco, non un timer garantito. La semantica event-driven è
descritta nella [specifica WS](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

## Q07 — Estensione osservata, semantica ancora aperta

24/36HTTP200storici e4/6nuovi payload (solo modalità aggregate) contengono
`spread`. I campi coin/time/levels e i livelli px/sz/n restano presenti; non è
stata ricevuta una versione API esplicita. Documentazione ufficiale e tipi del
[Python SDK ufficiale](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/blob/master/hyperliquid/utils/types.py)
consultati non descrivono questa estensione né ne definiscono la semantica.
La risposta dell'endpoint ufficiale prova la presenza wire, non la definizione
di un nuovo contratto statistico. Non si inventa una conferma ufficiale mancante.

`hyperliquid_aggregate_quarantine.py:10–36` riconosce due forme esplicite osservate
(core,core+spread), valida richiesta/identità/tempo/struttura/ordine/livelli,
spread decimale finito non negativo, rifiuta chiavi/versioni/modi sconosciuti.
Mantiene spread solo metadata UNVERIFIED, notional/full depth None e
native_v2_eligible=false. Un valore diverso da ask−bid arrotondati non è trattato
come conflitto: proprio quella equivalenza non è provata. Il parser nativo resta
ristretto e continua a rifiutare spread. Versione locale del profilo != versione
Hyperliquid. Questa mitigazione sintattica non chiude Q05 o il contratto Q07.

## End-to-end, rischi e conclusioni

59test mirati prima del nuovo feed:36.007s, PASS. Positivo sintetico completo
Research→builder→V2→selection→Registry→Portfolio→U1→Risk→OMS→Paper→Accounting→Journal,
due coppie, fill locali, Accounting RECONCILED e replay esatto, V1 evaluate vietato.
Negativi nativi conservati: gap, duplicati/conflitti, checkpoint tamper, sorgenti,
origini, capitale effettivo, costi, stale processing e recovery senza reset.

Nuovo piano EXPLORATORY prima dei dati:12s,due strumenti,una connessione,
sei subscription,zero reconnect,frame5000/event10000/raw16MiB/RSSsoft768MiB,
watchdog processo180s.63frame/62eventi COMPLETE,CPU.421875s,RSS osservata57.64MiB,
coda max3,3frame realmente post-window contati esclusi. Manifest/seal/checkpoint
verificati; digest replay `064b405e73f18fe1dbc0335247626e99809ab55f3eb7accbab2af9d2c71fc132`.
Proiezione baseline/corretta sugli stessi nuovi raw:0differenze negli outcome,
stesse coverage; i dati restano insufficienti e CAMPAIGN_INVALID. Le6REST
aggregate separate sono tutte200e preservate. Nessun tentativo sostituito.
Un errore di import dello script esterno è conservato: avvenne prima di piano,
cartella studio o rete, non è un capture scartato.

Rischi residui: missingness informativa/clock exchange non fidato, nessuna prova
di perdita wire zero,20livelli non esaustivi, bucket/spread non definiti, asset
UNKNOWN, ipotesi statistiche UNKNOWN, RSS soft stop e nessun soak/power-loss fisico.
Nuovi profili non hanno receipt operativa. La receipt nativa, se aggiornata dopo
la FULL, qualifica solo codice/profilo offline e richiede sempre dati autentici
e tutti i gate. Test verdi non dimostrano rendimento, fill probability o edge.

Il piano di integrazione/rollback e il prossimo esperimento sono nel documento
dedicato. Review svolta dallo stesso agente: non è una revisione indipendente.
Nessun wallet, chiave, firma, ordine, trasferimento o endpoint privato impiegato.
