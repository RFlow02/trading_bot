# Architettura e contratti

```mermaid
flowchart LR
  M[ValidatedMexc e BookSupervisor] --> O[Observer e Selector V1]
  M --> R[ResearchMexc opt-in]
  R --> C[Recorder schema 2 con limiti]
  O --> P[Checkpoint atomici opt-in]
  C --> E[Evidence Builder offline]
  P --> E
  E --> S[Selector V2 shadow e piano fisso]
  O --> H[Esiti storici V1 preservati]
```

Nessun arco da S verso orchestratore, Quote Engine o esecuzione. Il client pubblico
continua ad usare la versione CCXT pinnata e FAIL_STOP. Nessun nuovo endpoint privato.

## Nuovi contratti pubblici

| Contratto | Significato e limite |
|---|---|
| ResearchMexc(policy=OBSERVE) | Traccia limitata di callback bootstrap, cache/nonce, load REST, seed e transizioni. Non dimostra latenza live. REST_START/END delimitano l'intero load nativo, non un RTT HTTP isolato. |
| FIRST_DELTA_SEED | Schedula il load nativo dopo il primo delta in cache; snapshotDelay invariato; single-flight; niente retry/fallback. Seed 2000 livelli, compatibilità cache e due push post-seed restano nativi. |
| capabilities(raw, now) | BOOK_READY, TICKER_READY, TRADE_READY, MARKOUT_READY separati; niente trade sintetici e niente estensione retrospettiva della freshness. |
| CapabilityObservation | Checkpoint atomici con stato consumato dall'observer, heartbeat effettivamente pubblicati e trade pendenti; massimo 4096 righe/simbolo, 256 trade/riga, 8 MiB complessivi. Perdita esplicita, nessuna eviction. |
| ResearchRecording | Riusa ValidatedMarketRecorder schema 2; queue <=256 svuotata a batch (<=512 record per hop), eventi gzip deterministici (`events.jsonl.gz`), budget sui byte non compressi `--record-max-mib` 4–512 (default 64) con riserva per il termine. Hook e lifecycle recorder non possono fermare il supervisore nativo. Perdita/guasto rende il recorder UNAVAILABLE. |
| build(recording, acquisition) | Verifica schema, pin, policy, digest, envelope/conteggi, clock, lifetime, lineage e deduplica; input fuori contratto non qualificabile. |
| evaluate_campaign(windows, plan) | Quattro dimensioni separate, sette esiti V1 copiati con digest, nessuno score V2; piano completo e ipotesi esplicite obbligatori per sufficienza condizionale. |

Il recorder mantiene la banda nativa dichiarata (default 100 bps dal touch di ogni
lato, margine sul consumer a 50 bps) e cap 5000 livelli/lato. Non conserva l'intero
book economico, la coda, gli ordini individuali o i frame wire. I limiti di memoria
sono strutturali (queue/copie/checkpoint); non rappresentano una garanzia di RSS
massima live. Il writer schema 2 usa il proprio percorso off-loop preesistente.

`manifest.json`: OPEN fino alla finalizzazione, poi COMPLETE o UNAVAILABLE; digest
eventi/checkpoint/evidenza nativa. Bootstrap conserva il proprio stato di qualifica.
I digest garantiscono integrità rispetto al manifest, non autenticità di mercato,
timestamping fiduciario o impossibilità di riscrivere insieme tutti gli input.

## Tempo, qualità e provenienza

ACTIVE identifica validità strutturale/continuità fino all'aggiornamento applicato;
non identifica freshness corrente o vitalità del trasporto. Un watch return è una
ricezione dal consumer CCXT; non è ogni messaggio wire, né il timestamp esatto di
ogni applicazione interna. Last applied nativo è distinto da last receive; quando
non registrato nello schema 2 resta non ricostruibile. Nessun heartbeat di trasporto
è dedotto dall'assenza di delta. La coda finale silenziosa non viene certificata.

Il builder conserva l'ordine di ricezione monotonic; non ordina per nascondere un
rollback. Nonce ripetuto con contenuto diverso, inversione o cambio lineage/generation
rifiutano la finestra. Un incremento del tail nonce non dimostra, da solo, l'adiacenza
wire: la provenienza di continuità rimane il supervisore verificato.

Livelli distinti: evento normalizzato validato; stato ricostruito per canale;
checkpoint osservato; campione temporalmente valido; proxy; markout; aggregato.
Nessuna certificazione retrospettiva implementata o usata come informazione live.

Replay osservato: i checkpoint permettono di riapplicare readiness/freshness,
record_market_state, formule markout/post-fill, profili e Selector nativi; il builder
esige corrispondenza esatta quando configurazione e input completi sono disponibili.
Stato quote/depth e proxy/entry-mid del checkpoint devono concordare anche con gli
eventi di canale. I checkpoint non sono spacciati per eventi wire.

Replay 500/200 ms: usa solo ricezioni <= deadline, limiti invariati e nessuna
interpolazione. L'asse temporale del confronto di canale è monotonic locale;
non è un replay equivalente della policy V1 a wall clock. Gli heartbeat alternativi
di flow/volatilità non sono inventati: la riconciliazione V1 su quelle griglie è
UNAVAILABLE. Il markout event-based usa i ticker effettivamente ricevuti; non viene
reso dipendente artificialmente dalla griglia. `known_at` è il tempo del primo match
al/dopo target entro 250 ms. Le due estremità restano nella stessa finestra/lineage.

Coverage V2 è un **limite inferiore** del tempo simultaneamente fresco, integrato
fino alla scadenza effettiva dei canali; non riempie i buchi fra deadline. Frequenza
di campioni, stati distinti, nonce distinti e informazione indipendente sono concetti
diversi. Replay limitato a 20000 deadline per simbolo/griglia e 100000 complessive;
massimo 200000 record, 2 MiB/riga. Le perdite non sono recuperate con altri campioni.

## Contratto statistico e strumenti

Finestre fisse complete, >=3 finestre non sovrapposte, >=2 regimi dichiarati,
>=20 blocchi temporali di 10 secondi per lato/orizzonte, missing <=20%, coverage
causale >=80%. Sono controlli di disegno esplorativo, non soglie economiche validate.
Le ipotesi di indipendenza/rappresentatività e missingness non informativa devono
essere preregistrate e restano esplicitamente condizionali, non provate dal software.
N effettivo indipendente rimane UNKNOWN. Intervallo binomiale esatto per la mediana
delle mediane di blocco; sensibilità ai prefissi, cancellazione di un blocco,
estremi, concentrazione, correlazione e differenze fra finestre/regimi sono riportate.

Identità/ammissione nativa restano preliminari. Tokenized Stocks è escluso per tag
esatto del venue; tag assenti, vuoti o non riconosciuti restano UNKNOWN. La piccola
allowlist di categorie crypto è una convenzione Research dichiarata, non una
garanzia esterna. Nessuna classificazione per nome del ticker. Il filtro Discovery
esistente resta invariato, compreso il veto per metadata assenti quando richiesto.

Le fee applicabili, queue position, probabilità di fill, slippage/unwind e inventario
non sono identificabili da questi record: sono UNAVAILABLE/UNIDENTIFIED. Nessun
proxy equivale a fill reale e nessuno spread quotato equivale a spread catturabile.
