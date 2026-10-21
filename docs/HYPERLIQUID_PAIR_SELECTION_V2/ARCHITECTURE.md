# Full Research V2 su Hyperliquid

Baseline `b5f2047e38ef76cd953a2ddb308b0b6b92b82dcf`. Protocollo preregistrato
nel commit `0b8e5d1`, prima dei sorgenti. Le modifiche riguardano Hyperliquid;
le estensioni a tre primitive Research hanno default compatibili MEXC.

```mermaid
flowchart TD
 D[Discovery: network/pair index/token IDs/stato API] --> P[Piano fisso e hash: finestre/regimi/costi/risorse]
 P --> A[Feed pubblici: L2 full snapshot/BBO/trades]
 A --> R[DurableJournal raw wire + checkpoint + seal]
 R --> E[Builder offline: integrità/clock/lineage/riconciliazione esatta]
 E --> C[replay_symbol nativo: osservato/500ms/200ms]
 C --> V[evaluate_campaign nativo: blocchi/CI/missing/censura/autocorrelazione]
 V --> S[Research Shadow: operational_use=false]
 S --> Q[V2-Based Selection: scenario U1/costi/ranking nuovo]
 Q --> G[Registry: receipt del codice + trial locale]
 G --> K[Portfolio: bucket disgiunti]
 K --> U[U1 chiusa15m e Risk nativo]
 U --> O[OMS/Paper/Accounting/Journal nativi]
 O --> X[Replay selezione ed esecuzione]
```

Non esiste un arco di fallback V1. Il confronto V1 è diagnostico, sullo stesso
dataset. I sette gate e la completezza delle feature native rimangono condizioni
interne della V2; il loro score relativo non ordina la nuova shortlist.

| Componente | Stato | Evidenza nel codice / confine |
|---|---|---|
| Identità Spot e discovery | REUSE | `hyperliquid_spot.py`, `hyperliquid_discovery.py`; nessun ticker guessing |
| Categorie MEXC | REPLACE su HL | `hyperliquid_v2_plan.classify_hl`: registry per token ID; UNKNOWN/tokenizzato esclusi |
| `ResearchRecording` schema2 MEXC | invariato | Nessuna falsa `SessionStart` MEXC, nonce o delta |
| Recorder HL | REUSE/ADAPT | `HyperliquidRecording`: SQLite/DurableJournal, byte/disk/seal; frame/checkpoint/seal di finestra |
| CapabilityObservation | ADAPT | `capture_snapshot` separato; stesso limite 4096 righe/coin e 8MiB, default MEXC invariato |
| Normalizzazione HL | ADD | `hyperliquid_v2_channels.py`: snapshot identity `(generation,time,digest)`; ID trade reali |
| Load/provenance HL | ADD | `hyperliquid_v2_evidence.py`: piano/source pin, anchor comune, conteggi, causality, checkpoint live/offline |
| Replay canale/markout | REUSE/ADAPT | `research_evidence.replay_symbol` con callback espliciti identity/depth; default invariato |
| Statistiche/blocchi/CI | REUSE | `research_selector_v2.py`, formule e soglie native |
| Classifier/tick V2 | ADAPT | callback HL espliciti; precisione dinamica `price_quantum` |
| Economia/ranking | ADD | `hyperliquid_v2_selection.py`: separato dallo Shadow, costi e geometria U1, nessun edge dichiarato |
| Registry/Portfolio | REUSE | `_start_selection`, receipt source-bound, partition_virtual_capital |
| U1/Risk/OMS/Paper/Accounting | REUSE | stessa CampaignPaperSession, ordini persistenti, token ricevuto netto, lease/journal |
| Orchestrazione | ADAPT | `HyperliquidV2Campaign` ricostruisce l'evidenza; l'observer legacy serve soltanto stato corrente |
| Replay end-to-end | ADAPT | factory esplicita; ricostruisce V2 e confronta selezione, decisioni, feedback e report |
| CLI primaria HL | ADAPT | `run_hyperliquid_paper run` richiede piano/hash/research; non avvia più V1 automaticamente |

## Contratti conservati e varianti

Le capacità Research sono distinte: BOOK_READY, TICKER_READY, TRADE_READY,
QUOTE_READY, MARKOUT_READY. Quest'ultima non promette un futuro match. Deadline
locali non sono eventi di mercato. Un gap o overflow rende la finestra non
qualificabile; niente backfill inventato, cambio di regime o estensione adattiva.
La generazione 1 identifica una sola connessione osservata, non adiacenza wire.

I trade conservano `(time,coin,tid)` e termini Decimal normalizzati. Identici
redelivery non aggiungono proxy né rinnovano freschezza; conflitti falliscono.
L2 sostituisce tutto il book, fino a 20 livelli pubblicati. Depth nella banda
richiesta è disponibile solo se i livelli osservati coprono entrambi i margini.

Il builder usa ordine di disponibilità al bus locale, conservando anche la
ricezione del trasporto. Non riordina per nascondere regressioni. Il controller
fissa una mappa wall/monotonic unica per tutte le finestre e rifiuta divergenze
oltre 250ms. Non è una prova di accuratezza del clock exchange o di tempo fidato.
I dati REST delle candele hanno un proprio known_at; non sono proxy di fill.

La variante HL Research esplicita 8000ms per canale (valore nel piano), max lag
markout 250ms e griglie native. Il Risk Paper resta 5000ms: la variante Research
non autorizza ordini usando book operativamente stale. Baseline U1: 10 bande,
spacing 1%, KAMA su sole candele15m chiuse e contigue. Nessuna U2 nuova.

Ranking separato, congelato prima dell'acquisizione: margine scenario decrescente,
peggior mediana di regime decrescente, concentrazione occupazionale crescente,
coverage decrescente, token ID e pair index. `1-Kish/B` misura concentrazione
dell'occupazione, non N indipendente. Il downside usa il peggior limite inferiore
dei quattro intervalli di mediana di blocco. Fee pubblica conservativa >=8bps
roundtrip; unwind/latency sono budget di scenario dichiarati, non stime empiriche.
Tutte le dieci bande iniziali devono rispettare lot/min-notional e capitale.

Nessun SDK, coincurve, wallet, account endpoint o EIP-712 è necessario per questo
perimetro pubblico/locale. Il modulo di trasporto non contiene un gateway exchange.

## Fonti primarie e limiti

- [WebSocket subscriptions](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions): forme snapshot, BBO e identità dei trade.
- [Spot info](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/spot): token ID/indici/context; non categorie MEXC.
- [Fees](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees): scenario Spot tier0 maker 0.040%, taker 0.070%; nessun tier personale interrogato.

Digest e registri locali provano coerenza con i byte registrati, non autenticità
crittografica del mercato. Classificazione è una dichiarazione documentata
dell'operatore, separata dai tag venue. Annunci/listing non disponibili restano
UNKNOWN. La campagna prolungata reale e l'edge U1 restano da qualificare.
