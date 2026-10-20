# Migrazione V2 Hyperliquid — protocollo e mappa congelati prima del codice

Baseline richiesta: `b5f2047e38ef76cd953a2ddb308b0b6b92b82dcf`, verificata locale
e remoto il 20 ottobre 2026. Feature `feature/hyperliquid-pair-selection-v2-v1`;
revisione successiva `review/hyperliquid-pair-selection-v2-v1`. Nessun merge master.

Il mandato sostituisce l'autorità V1 della nuova pipeline HL. Il contratto V2
Research Shadow conserva significato e operational_use=false; un decision layer
separato deve verificare evidenze, disegno e fattibilità economica prima del
Registry/Portfolio/Risk. Nessun fallback V1. Nessun ordine reale, wallet o firma.

## Mappa dei componenti verificati

| Componente baseline | Dipendenza reale | Migrazione |
| --- | --- | --- |
| research_selector_v2.summarize_side/median_interval/lag-one | matematica indipendente, blocchi 10s, missing/censored | REUSE senza cambiare soglie o formule |
| evaluate_campaign | statistiche generiche; classifier Instrument MEXC e tick_size | ADAPT con classifier/tick espliciti; default MEXC invariato |
| research_evidence.load_recording | schema2, nonce/BookSupervisor, pin CCXT MEXC | adapter HL separato: non fabbricare nonce o metadata MEXC |
| research_evidence.replay_symbol | calcoli canale/markout generici; book identity via nonce | REUSE con identity/depth callback espliciti per snapshot HL |
| ResearchRecording/ValidatedMarketRecorder | envelope CCXT/schema2, nonce, gzip | mantenere MEXC; riusare DurableJournal HL per raw/checkpoint/manifest |
| CapabilityObservation | risorse generiche, acquisizione stato MEXC | riusare append limitato con checkpoint HL distinti e verificabili |
| HyperliquidSpotInstrument/L2SnapshotBook/trade_identity | già identità e snapshot HL qualificati offline | REUSE; gap/futuro/rollback rendono finestra non qualificabile |
| HyperliquidCampaign | V1 come select e wiring Paper già nativo | estrarre solo ammissione condivisa; nuova autorità V2 verificata |
| U1/Risk/OMS/Paper/Accounting/lease/journal | moduli nativi già collegati | REUSE; soglie e firme legacy preservate |
| classification metadata | HL non espone conceptPlates MEXC | identità tokenID e registry di fonti esplicite; nature UNKNOWN deny-by-default |

## Disegno statistico preservato

Almeno 3 finestre fisse non sovrapposte, 2 regimi predefiniti, 20 blocchi popolati
di 10s per ciascun lato e orizzonte 1/5s, missing osservabili <=20%, coverage causale
simultanea >=80%, markout max lag 250ms, entry mid pre-trade <=250ms. Indipendenza
e missingness non informativa richiedono dichiarazioni preregistrate; i test le
possono falsificare, non certificarle. N indipendente resta UNKNOWN. Tutte le
finestre fallite sono mantenute; nessuna estensione opzionale o regime scelto dai
risultati. Gli output nativi V2, sette gate/provenance V1 compresi, restano integri.

Variante di capacità HL, separata dai limiti operativi: freshness Research esplicita
per canale, non il default MEXC. La configurazione proposta slow-L2 usa 8000ms di
budget analitico, motivati dai precedenti smoke esplorativi (~5.5s p95); non è una
SLA né un allargamento del Risk Paper (5000ms invariato). Full-band depth deve
essere coperta dai livelli realmente pubblicati; altrimenti UNAVAILABLE.
La variante e tutti i parametri sono nel piano prima dell'acquisizione.

Regimi di validazione: fasce UTC fissate prima dei dati, esplicitamente regimi
temporali e non prova di differenti regimi di volatilità. I piani esplorativi brevi
non diventano sufficienti cambiando etichette. Ipotesi UNKNOWN non promosse.

## Decision layer separato

Solo evidenza ricostruita dai capture verificati può alimentare il layer. Richiede
RESEARCH_CANDIDATE nativo, sufficienza condizionale, identità/natura supportata,
assenza di perdita/gap/look-ahead e tutti i vincoli del piano. Ranking nuovo e
preregistrato, basato su margine conservativo U1/costi, robustezza per regime,
concentrazione e coverage; non sullo score V1. Spareggio deterministico per identità.

Economia: distinguere candidato Research da fattibilità condizionale per un trial
Paper. Geometria U1 chiusa15m realmente osservata, precisione/min-notional/budget,
fee scenario, unwind/latency budget e downside dei block intervals devono lasciare
un margine positivo fissato nel piano. Non si inferiscono fill probability, queue,
spread realizzato o rendimento dalla distanza fra bande. Qualifica Paper di
scenario non significa edge empiricamente validato. Nessun modello U2 nuovo.

## Risorse, provenance e campagne reali

Piano con SHA prima di connessioni prolungate: universo/identità, finestre UTC e
monotonic domain, regimi, ipotesi, costi, freshness, max frame/byte/checkpoint/RSS,
criteri e origine EXPLORATORY/VALIDATION. Output esclusivi, nessun overwrite.
Recorder HL con frame wire, checkpoint effettivi, conteggi, manifest e source pin;
nessun delta/nonce/heartbeat/trade sintetico. Deadline locali non rinfrescano canali.
I limiti hanno preflight numerico e monitoraggio, non una garanzia OS di RSS.

Se il disegno richiede ore/giorni, consegnare CLI e runbook senza affermare di averlo
eseguito. Acquisizione breve reale solo esplorativa: stessa pipeline completa,
esito insufficiente ammesso, nessuna promozione. Dataset sintetici soltanto test.

## Qualificazione e audit finale

FULL baseline, test deterministici/red-green/avversariali, protocollo V2 su capture
HL, comparazione V1/V2 sugli stessi input, end-to-end positivo sintetico con costi
e negativo reale, replay selezione+esecuzione, integrità e resource caps. FULL su
sorgenti congelati, confronto di tutte le identità e stati baseline. Successivo
branch di audit strutturale con riproduzioni e correzioni, nuova FULL e push.
Nessun test legacy indebolito; nessun gate Registry/Risk/OMS rimosso. Limiti residui
DONE/PARTIAL/OPEN espliciti. Non attribuire superiorità economica senza misure.
