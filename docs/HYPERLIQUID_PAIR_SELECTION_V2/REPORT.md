# Full Pair Selection V2 Migration — feature e revisione

**Stato finale del codice:** migrazione implementata, sette finding della review
corretti, FULL4536test (4533ok,3skip), tutte4512identità legacy con lo stesso esito.
Nessun merge su master. Il branch da revisionare è
`review/hyperliquid-pair-selection-v2-v1`; la feature `4fd2048` resta conservata
come confronto antecedente ai fix. Le sezioni feature sotto descrivono anche
quello stato storico, distinguendolo dalle correzioni finali.

L'adapter e il decision layer sono qualificati **offline per il profilo nominato**,
con prove pubbliche esplorative. Non sono qualificati statisticamente su uno studio
lungo reale e non dimostrano un edge. [STRUCTURAL_AUDIT.md](STRUCTURAL_AUDIT.md)
riporta gravità, file/linee, riproduzioni, correzioni e limiti.

Baseline richiesta e verificata: `review/hyperliquid-autonomous-paper-v1`,
`b5f2047e38ef76cd953a2ddb308b0b6b92b82dcf`. Branch implementazione:
`feature/hyperliquid-pair-selection-v2-v1`. Review finale su branch distinto,
`review/hyperliquid-pair-selection-v2-v1`, senza merge automatico.

Il nuovo percorso HL usa l'intera catena Research V2 e un livello separato di
qualificazione per U1 Paper. Non usa il ranking V1 come autorità e non ha fallback
V1. La V2 nativa rimane Research Shadow, operational_use=false ed economic_status
NOT_DEMONSTRATED. Qualifica di scenario Paper non significa profittabilità.

## Consegna e stato reale

| Deliverable | Stato | Prova e limite |
|---|---|---|
| Migrazione architetturale V2 | DONE codice | [ARCHITECTURE.md](ARCHITECTURE.md), matrice per componente |
| Piano/risorse prima del feed | DONE | validate_plan, PREREGISTRATION, finestre UTC8h, hash e source pin |
| Recorder raw/capability/checkpoint HL | DONE codice; PARTIAL live | DurableJournal nativo, eventi wire, checkpoint, seal; throughput prolungato da misurare |
| Evidence Builder HL | DONE offline | replay normalizzazione e confronto esatto live/offline; tre griglie native |
| Statistica V2 completa | DONE offline | mediana di blocchi, CI, missing/censura, falsificazione lag1, regimi/sensibilità native |
| Classificazione HL | DONE meccanismo; OPEN popolamento | registry tokenID documentato; nessuna conversione conceptPlates; UNKNOWN escluso |
| Decision layer distinto | DONE offline | scenario U1/costi, concentrazione/regimi, ranking preregistrato nuovo |
| V2→Registry→Portfolio→U1→Risk→OMS→Paper | DONE sintetico | test multi-pair con V1 evaluate reso non chiamabile; capitale disgiunto e replay esatto |
| CLI acquisizione/evaluate/Paper/replay | DONE codice | [RUNBOOK.md](RUNBOOK.md); output esclusivi e no reset |
| Qualifica statistica su campagne reali lunghe | OPEN | non eseguita; uno smoke non sostituisce finestre/regimi/sufficienza |
| Edge o superiorità economica V2 | UNKNOWN | nessun follow-up indipendente o confronto Paper qualificato reale |
| FULL finale e confronto tutte identità | evidenza separata | [TEST_EVIDENCE.md](TEST_EVIDENCE.md) |
| Audit struttura e fix finali | branch review separato | non equivale a revisione indipendente da un altro team |

Aggiornamento review: i sette finding sono risolti nel codice e coperti da test:
3HIGH,3MEDIUM,1LOW,0CRITICAL confermati. Il meccanismo Research/costi è vincolato
alla receipt del profilo esatto, oltre ai gate nativi Registry/Portfolio/Risk/OMS.
Il test positivo contiene ora fill sintetici su due coppie, contabilità RECONCILED
e replay identico, con il metodo di selezione V1 esplicitamente non chiamabile.

## Disegno e modelli

Il protocollo [PROTOCOL_HL_V1.md](PROTOCOL_HL_V1.md) è stato committato prima del
codice. Mantiene >=3 finestre non sovrapposte, >=2 regimi dichiarati, >=20 blocchi
10s per ciascuna delle quattro celle BID/ASK ×1/5s, missing osservabili<=20%,
coverage causale>=80%, entry strict-pretrade250ms, markout lag250ms. Non vengono
imputati outcome mancanti o creati trade/heartbeat. I test di dipendenza possono
falsificare l'indipendenza, non provarla. N indipendente effettivo resta UNKNOWN.

La variante HL separa freshness Research8000ms e Risk Paper5000ms. Regimi UTC8h
sono temporali, non regimi di volatilità accertati. Il ranking non cambia le
statistiche retroattivamente; richiede candidato nativo e poi valuta:

`margine = geometria U1 canonica nearest-band − fee roundtrip − unwind budget − latency budget − downside CI`

Per downside si usa il peggiore limite inferiore, troncato a zero, fra quattro
intervalli delle mediane di blocco. Si controllano mediane di regime e concentrazione
occupazionale `1−Kish/B`. Tutte le dieci bande buy iniziali devono essere finanziabili
con lot/min-notional dopo fee. Lo scenario è preregistrato e non stima probabilità
di fill, queue, spread realizzato, costo effettivo di unwind o rendimento atteso.

## V1/V2 sullo stesso dataset

Ogni finestra mantiene risultati/gate/profili V1 nativi e il proprio digest. L'output
comparison riporta gli esiti V1 e gli stati V2 sul medesimo insieme di frame.
Le feature native mancanti impediscono il candidato V2, non vengono riempite.
La shortlist nuova dipende da V2 e dal filtro economico, non da score/rank V1.

Copertura, conteggi markout, censura, missing, CI e differenze di regime sono
osservabili nei readout. Stabilità predittiva, falsi candidati rilevati dopo,
avoided-loss e confronto Paper U1 reale restano UNKNOWN senza follow-up fuori
campione. Il miglioramento metodologico non prova superiorità economica.

## Rischi e decisioni residue

- Independente rappresentatività dei blocchi e missingness non informativa
  richiedono motivazioni umane e nuovi dati; l'esito è condizionale.
- Pubblicazioni L2 lente e banda20livelli possono impedire coverage/full depth;
  non aumentare la freshness Risk per far passare il trial.
- Natura degli asset, annunci e condizioni operative non sono completamente
  verificabili dai metadata. Il registry resta esplicito e deny-by-default.
- Fee4bps maker è uno scenario pubblico conservativo. Tier/account fee non sono
  interrogati. Slippage/unwind/latency sono budget, da calibrare indipendentemente.
- Digest non sono attestazioni di autenticità. Il filesystem e le release receipt
  sono parte del confine di fiducia locale; non sono credenziali trading.
- Processi lunghi dipendono da scheduler, rete, SQLite e risorse locali. Il recorder
  non elimina il rischio di overflow: fallisce chiuso senza qualificare i gap.
- Il trial non offre ripartenza con saldo azzerato. Residui/ordini rimangono nel
  dominio persistente; recovery e decisioni dell'operatore restano necessarie.

Rollback: fermare il controller e preservare capture/runtime/ordini. Nuovi commit
di revert su branch di review, nessun reset di master o cancellazione di evidenze.
Invalidare la receipt della versione cambiata. Non riattivare V1 silenziosamente.
Il codice operativo MEXC e le formule U1/Risk/OMS/Accounting non sono riscritti.

Non si dichiara production-ready il sistema. Serve ancora una campagna reale
preregistrata lunga, con classificazioni e ipotesi motivate, seguita da review
dell'evidenza e trial Paper qualificato. Nessun wallet, firma, chiave o ordine reale.

## Risultato della revisione preliminare sulla feature

FULL4527 PASS, ma la prova pubblica è DATA_INVALID: lo storico trades iniziale
precede la finestra e viene erroneamente trattato come corruzione. Le sonde
esterne riproducono anche un eccesso di coverage per source age e un controllo
economico sul budget nominale. Sono difetti confermati da correggere nel branch
review prima di considerare questa migrazione per un merge. La feature conserva
questa evidenza, non dichiara risolti problemi che richiedono il successivo fix.

La review corregge quei tre problemi e aggiunge limiti del builder, veto al
processing time, controllo degli argomenti CLI e bind del profilo semantico.
La receipt finale qualifica il codice/profilo; i dati devono comunque passare
finestre, regimi, statistiche, classificazione, costi e tutti i controlli nativi.

## Piano incrementale dopo la revisione umana

1. Verificare questo branch rispetto a `4fd2048`, poi rispetto alla baseline
   richiesta `b5f2047`. Coordinare il merge delle dipendenze precedenti: master
   resta `07b461f`, senza merge automatici eseguiti da questo lavoro.
2. Scegliere token ID e fonti per la classificazione. Accettazione: identità
   esatta e claim antecedenti al piano; UNKNOWN, tokenizzato o ambiguo esclusi.
3. Motivare ipotesi di indipendenza/rappresentatività e missingness. Preregistrare
   >=3finestre e >=2regimi, con risorse e criteri immutabili. Accettazione nativa:
   20blocchi/cella,80%coverage,<=20%missing e nessuna falsificazione; nessun optional stopping.
4. Misurare se20livelli L2 coprono realmente la banda di profondità. I dati
   esplorativi UBTC hanno mostrato depth full-band UNAVAILABLE e coverage0:
   non modificare a posteriori banda o freshness per ottenere PASS. Nuove varianti
   richiedono motivazione, piano e nuova qualifica del profilo.
5. Solo con evidenza reale sufficiente avviare U1 Paper locale, congelando la
   shortlist e il dominio di capitale. Accettazione: code/profile receipt attuali,
   book operativo fresco, capitale effettivo finanziabile, Risk/OMS invariati,
   contabilità riconciliata e replay completo.
6. Raccogliere follow-up fuori campione e confronto V1/V2 sugli stessi universi,
   costi e finestre. Misurare stabilità, falsi candidati, markout, risultati Paper
   netti e costi di uscita se osservabili; altrimenti UNKNOWN. Nessun rendimento
   minimo inventato e nessuna presunzione di superiorità V2.

## Questioni umane ancora aperte

- Quali asset e quali fonti giustificano le classificazioni del registry?
- Quali ipotesi statistiche sono difendibili, e bastano regimi temporali UTC o
  serve un protocollo distinto per regimi di volatilità?
- Quali budget unwind/latency e margini di scenario usare? Un loro cambiamento
  non riusa automaticamente la receipt del profilo fornito.
- Quando eseguire lo studio lungo sul computer, con clock stabile e margine CPU,
  e come gestire finestre fallite senza selezione opportunistica dei tentativi?
- Come valutare la liquidità non visibile oltre20livelli e i costi di uscita?
- Quali criteri fuori campione useremo prima di una qualifica economica futura?
- Quali merge delle dipendenze e quale gestione dei residui di inventario
  approvare manualmente? Nessun reset o rilascio automatico del capitale.
