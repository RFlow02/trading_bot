# Full Pair Selection V2 Migration — consegna feature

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
