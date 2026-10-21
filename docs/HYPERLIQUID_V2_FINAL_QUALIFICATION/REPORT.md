# STARK — V2 Final Qualification & Hyperliquid Research Campaign

## Valutazione

Il percorso software V2 è verificato offline e lo smoke pubblico è riproducibile.
**Non ci sono coppie qualificate per Paper su dati pubblici reali**. La prima
campagna lunga non è stata avviata. Il collo di bottiglia osservato è duplice:
profondità non interamente pubblicata sui mercati attivi e disponibilità dei
markout insufficiente anche quando arrivano numerosi BBO. Allungare soltanto il
tempo di raccolta non risolve automaticamente questi problemi.

Baseline richiesta e verificata: `review/hyperliquid-pair-selection-v2-v1`,
`c017d1d0ebecaf16bd2afe3231272a694c76e3df`, working tree pulito. Nuovo branch:
`qualification/hyperliquid-v2-final-v1`. Primo freeze nel commit
`9915031661d8d78abd6ca0a40bb08c646ec2031d`, sorgenti definitivi nel commit
`3de75de` dopo Q08/Q09; successivi cambi di consegna riguardano
documentazione, evidenze e receipt del codice. Repository operativo originale
preservato, incluse modifiche locali. Nessun merge master.

FULL definitiva sui sorgenti3de75de: **4547test,4544PASS,3SKIP**, 276moduli,298.01s runner (298.46s harness), exit0. Tutte4536identità della review e4512precedenti preservate con lo stesso esito;11nuove,0rimosse,0cambi di stato,0identity problems. Nessun file tracciato cambiato durante la FULL. Le FULL4544 di9915031 e4545 di4e8d838 sono conservate come run intermedi.

## M0 — Verifica autonoma della baseline

Letti integralmente REPORT, STRUCTURAL_AUDIT, ARCHITECTURE, PROTOCOL_HL_V1,
TEST_EVIDENCE e RUNBOOK precedenti. Verificati tutti i 66 hash del manifest
ARTIFACT_MANIFEST, CRC dei tre ZIP, manifest dei 438 sorgenti produttivi e
ricostruzione del capture pubblico congelato. Digest readout precedente identico:
`a6c60d2030a5be6910d1efb4fa5c75666aedc21d54cd1d5829c781b1f39fcc9f`.
Il confronto avviene su JSON canonico: tuple/list e chiavi numeriche convertite
dal JSON non sono differenze di replay. Una prima asserzione Python diretta
segnalava questi tipi; il digest dei byte canonici era già identico.

Le sette correzioni sono state rilette nei call site ed esercitate nei 32 test
mirati prima del nuovo feed, oltre che nelle FULL. L'audit è dello stesso agente,
non una revisione indipendente di un altro autore.

| Finding precedente | Verifica attuale | Esito |
|---|---|---|
| R01 HIGH, storia trades iniziale | Raw storico conservato; esclusione solo source < inizio fisso, ID verificati; in-window stale rifiutato | Confermata correzione |
| R02 HIGH, source age | Expiry comune `receipt + freshness - age`; journal vero verifica 3/90 e non 8/90 | Confermata correzione |
| R03 MEDIUM, capitale nominale | Veto dopo allocazione, fee/lot/min-notional su budget esatto; 100 rifiutato, 1000 accettato nella fixture | Confermata correzione |
| R04 MEDIUM, esaurimento builder | Cap aggregato 200000, byte streaming e fault RSS, tutte le griglie | Confermata correzione; RSS resta soft stop |
| R05 MEDIUM, età in coda | Processing wall time oltre validità svuota ranking | Confermata correzione |
| R06 LOW, CLI legacy | Config esplicita differente fallisce prima di Paper | Confermata correzione |
| R07 HIGH, bind semantico | Cambio freshness/banda/costi/fee invalida digest; receipt estranea non entra nel Registry | Confermata correzione |

La V2 usa ancora sette gate/profili V1 come prerequisiti nativi del protocollo,
non come ranking o fallback operativo. `select_verified` richiede candidato V2,
poi applica economia e ordinamento distinti. Il test sintetico su due coppie
rende `HyperliquidObserver.evaluate` non chiamabile e verifica fill, accounting
RECONCILED e replay esatto. Nessun ordine venue viene generato.

La dipendenza MEXC non è completamente eliminata: `research_evidence.py:24/29`
importa helper da mexc_client e validated_mexc; market_observer porta altri
moduli MEXC. Ciò carica CCXT Pro anche nel percorso HL. È un accoppiamento di
packaging/manutenzione, non evidenza di connessioni MEXC o autorità V1. Il grafo
conservativo e i limiti sono in STRUCTURE_EVIDENCE.json. Non viene toccato il
percorso MEXC qualificato per correggere questo debito separato.

## M1–M2 — Evidenza reale

Tre finestre fisse di 45s, sei strumenti, 135s osservati, 225s fra primo inizio e
ultima fine; 20 ottobre 2026, 17:13:54–17:17:39 UTC, tutte UTC_2. Tutte COMPLETE:
2072 frame raw, 2112 eventi normalizzati, 168 snapshot L2. Nessun gap o overflow
osservato; una redelivery trade identica non aggiunge un proxy. Verificati wire,
manifest, byte, seal, checkpoint e ordine trasporto→bus→processing. Ricostruzione
esatta in due passaggi. Non esiste una prova di sequenza wire exchange senza gap.

Piano byte SHA `09cc2eb2620a98553faabdd65240d40886003c56493e3f893cb89d2ff14bbc2d`.
Readout canonico SHA `0b2b18ec9135cfb4f12d3652bccadc70ba3bb838730c5b83286222663228377d`.
Dataset e fallimenti del successivo esperimento REST sono conservati integralmente.

HYPE, UBTC, UETH: full-band 10bps mai osservabile nei 28 snapshot per strumento.
PURR, HFUN, QQQX: banda geometricamente osservabile nel campione, ma non è una
dimostrazione di liquidità sufficiente né di idoneità economica. HFUN non riceve
BBO né trade correnti; PURR ha coverage simultanea sotto80%; QQQX non ha proxy
trade correnti ed è UNKNOWN. Nessuna di queste condizioni autorizza Paper.

La freshness Research resta 8000ms; Risk Paper resta 5000ms. I dettagli di
profondità, cadenza, staleness, censura, pre-entry mid e risorse sono in
[DEPTH_AND_MARKET_DATA.md](DEPTH_AND_MARKET_DATA.md), con 18 righe CSV e JSON
completi. Non è stata calibrata una SLA da 135 secondi di osservazione.

## M3 — Registry pilota

HYPE è classificato NATIVE_CHAIN_TOKEN mediante token ID esatto, pair index107,
token index150, metadata mainnet e fonti primarie sulla sua natura nativa; la
documentazione sviluppatori di 0x fornisce una verifica esterna dell'ID.
Gli altri cinque strumenti restano UNKNOWN: nomi, isCanonical e volume non
dimostrano natura economica. Nessuna categoria MEXC viene trasferita.

`PILOT_CLASSIFICATION_REGISTRY_V1.json` congela claim, identità, fonte e timestamp.
L'aggiornamento richiede nuova versione/hash prima del prossimo piano. Non si
riclassificano i dataset congelati. Le richieste di archivio diretto delle pagine
hanno ricevuto403; il fallimento resta registrato. Le pagine sono state consultate
tramite web connector: le note di verifica lo dichiarano e non fingono archivi
originali. Il registry è un claim locale revisionabile, non un'attestazione issuer.

## M4–M5 — Campagna successiva

[VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md) contiene calendario, universo,
ipotesi, costi, risorse, criteri e regole sui fallimenti. È conservata una proposta
VALIDATION con hash e tre finestre600s in due strati UTC, non acquisita. Le ipotesi
di indipendenza/rappresentatività e missingness rimangono UNKNOWN finché non
motivate e approvate; copiarne le stringhe riconosciute non le dimostra.

La proposta è tecnicamente caricabile ma **HOLD scientifico e operativo**. L'unico
asset verificato nel pilota ha coverage full-band0. Raccomandazione: chiarire
prima una metrica di banda conservativa su feed aggregato e il problema dei
markout. Nessun piano viene adattato dopo averne osservato i risultati.
L'eventuale approvazione deve produrre un nuovo piano immutabile prima dei dati;
la proposta storica e gli smoke restano intatti.

## M6–M8 — Selezione, Paper e affidabilità

I sei stati nativi sono CAMPAIGN_INVALID: tre finestre brevi in un solo strato
non soddisfano il disegno V2. I report mantengono separatamente gate V1, shortfall
di coverage, statistiche, classificazioni e ipotesi. Ranking vuoto e
`NO_V2_QUALIFIED_PAIRS`, zero sessioni Paper pubbliche. Il confronto V1/V2 usa gli
stessi raw; non dimostra superiorità, falsi candidati evitati o rendimento.

L'economia conserva geometria U1 canonica, maker roundtrip8bps, unwind14bps,
latency10bps, downside CI, margine minimo10bps, concentrazione e regimi. Il veto
post-allocazione ricontrolla tutte le dieci bande con capitale effettivo, lot e
min-notional10USDC. Asset disponibili e rischio inventory restano nei moduli
Portfolio/OMS/Risk. Nessun credito per base non posseduta; nessuna auto-rotazione.
Geometria positiva non identifica fill probability, alpha o rendimento.

U1 rimane KAMA20/KAMA75 su15m chiuse, dieci BID/ASK, spacing1%, ordini persistenti,
maker-only, capitale disgiunto, fee/accounting nativi e replay. Il percorso
pubblico positivo resta NON ESEGUITO, perché non ci sono qualificati.

Un nuovo HIGH di perdita silenziosa al limite della finestra è corretto e
riprodotto red/green; [FINDINGS.md](FINDINGS.md). Il prefisso dopo interruzione
rimane OPEN/non qualificabile; le prove native di morte processo, gap, doppio
owner, ordini persistenti e capitale non rilasciato restano nella FULL. Non è
dimostrato né promesso resume automatico della Research dopo crash. Ogni modifica
produttiva invalida la receipt, inclusi i nuovi strumenti diagnostici perché il
manifest è volutamente conservativo. La receipt finale qualifica codice e
profilo offline, non lo studio statistico o un gateway live.

## Stato dei milestone

| Milestone | Stato | Limite residuo |
|---|---|---|
| M0 baseline, sette fix, FULL, identità, ancestry | DONE | Review dello stesso agente; CCXT/MEXC import coupling OPEN |
| M1 empirica L2 | DONE per smoke / PARTIAL per universo | UTC_0 assente; profondità oltre20 livelli non identificata |
| M2 calibrazione | DONE diagnostica / PARTIAL SLA | Research8s e Risk5s preservate; tails/rete prolungata OPEN |
| M3 classificazione | DONE pilota | Un asset supportato verificato; altri UNKNOWN; taxonomy/issuer review OPEN |
| M4 disegno statistico | PARTIAL | Piano congelato; ipotesi scientifiche non firmate, osservabilità insufficiente |
| M5 acquisizione iniziale | DONE | Campagna prolungata NON ESEGUITA, budget non approvato |
| M6 motore completo | DONE sintetico + rifiuto reale | Validazione positiva su dataset adeguato OPEN |
| M7 U1 Paper V2 | DONE sintetico | Zero qualificati reali; Paper pubblico positivo non eseguito |
| M8 reliability | DONE offline nel perimetro | RSS soft stop; power loss/soak/crash resume non certificati |

## Raccomandazione e decisioni umane

Merge condizionale del codice offline dopo review delle dipendenze e delle
evidenze; nessun merge automatico. Non promuovere il sistema come production-ready.
Il prossimo investimento utile è risolvere l'osservabilità, non avviare subito
otto ore di cattura con gli stessi limiti. [MERGE_AND_ROLLBACK.md](MERGE_AND_ROLLBACK.md)
documenta ordine, conflitti e rollback. [RUNBOOK.md](RUNBOOK.md) rende riproducibili
le operazioni autorizzate e separa il futuro avvio da questo lavoro.

Restano da decidere: tassonomia dei token HIP-1/claim custodial; fonti esatte per
gli asset UNKNOWN; contratto di bucket aggregati e metrica conservativa; giustificazione
di indipendenza/missingness; budget CPU/RAM/disco e calendario; soglie di follow-up
fuori campione. Nessuna scelta richiede wallet o trading live in questa fase.

## Correzione Q08 dopo la prima FULL

Il controllo del calendario ha rilevato warm-up scaricato prima di ore di attesa, quindi potenzialmente inutilizzabile per U1. Nuovo MEDIUM corretto: REST comincia al massimo120s prima della finestra; le deadline non vengono spostate. Sonda red su c017d1d (fetch immediato), green su4e8d838 (fetch a start−120s),33test mirati35.018s incluso E2E2coppie prima del nuovo feed. La FULL4544 di9915031 resta evidenza intermedia, non viene chiamata qualifica dei nuovi sorgenti. Il dataset empirico45s rimane legato a9915031; viene conservato e ricostruito con quella versione. Lo smoke finale15s separato è registrato sui nuovi sorgenti, senza sostituire finestre o promuovere dati esplorativi.

## Smoke intermedio Q08 sui sorgenti4e8d838

Nuovo piano distinto,3finestre15s,sei strumenti: 675frame,686eventi, status acquisizione complete=True, errori builder=[]. Replay canonico esatto SHA `85d695613dffcef0ace5e407d927f4c4f8053a7bed5d6e3108d93e45e35db9f0`, piano byte SHA `95766b92562db97c1e1d7e1e03f5ce76a7c477e8dbc93014cd7df7002c04cebb`. Tutti i sei stati ['CAMPAIGN_INVALID'];ranking vuoto,0Paper pubblico/ordini. RELEASE_SMOKE.zip conserva tutti i raw e risultati. Lo studio45s precedente resta nel proprio ZIP e con il source pin9915031; non viene sostituito o ricalcolato con sorgenti estranei.

## Q09 — universo congelato e qualifica definitiva

Corretto il confine pubblico Paper: il runner non ricostruisce più un diverso cohort top-volume quando riceve observation_coins dal piano V2. Il campo resta nel header/replay; identità e ammissione correnti sono comunque ricontrollate. Default legacy invariato e nessun ranking V1 usato. Due prove red su c017d1d, green nella batteria61test/52.240s (35V2+26review Paper), inclusi E2E2coppie prima del nuovo micro-smoke.

Sorgenti definitivi `3de75deee723b44ad39a915c87d594c5c17b3fc9`. Micro-smoke distinto di10s su due strumenti, 101frame/99eventi, COMPLETE,0errori builder e replay identico SHA `4aed050f7498fd246c2d7c1fcb4bf6a2b424199a43816134e953a5d6d0861f78`; piano SHA `0849795afe6d5af055f1ae6ad77242e87cd3eb88a7c4e4aa6881ab92ea7dddbe`. FINAL_GATE_PROBE.zip è ricostruibile sul branch corrente. Gli studi9915031 e4e8d838 restano storici source-bound e non vengono promossi con questo nuovo codice. Nessuna campagna lunga o sessione Paper pubblica.
