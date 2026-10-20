# Prima campagna V2 — proposta congelata, non avviata

## Separazione dei campioni

Gli smoke UTC_2 e l'esperimento REST sono EXPLORATORY; non entrano nella
validazione futura. Nessuna modifica retroattiva dei loro piani o classificazioni.
`evidence/analysis/VALIDATION_PROPOSAL_PLAN.json` è una proposta VALIDATION
caricabile, con SHA dei byte, calendario e preflight in VALIDATION_PROPOSAL_FREEZE.
**HOLD**: budget operativo non approvato e ipotesi scientifiche UNKNOWN.

| Finestra proposta | UTC | Strato temporale |
|---|---|---|
| v1_1 |2026-10-21 00:03–00:13|UTC_0|
| v1_2 |2026-10-21 00:33–00:43|UTC_0|
| v1_3 |2026-10-21 08:03–08:13|UTC_1|

30min di osservazione,8h10min fra primo inizio e ultima fine, più setup REST
almeno2min prima. Un solo processo mantiene lo stesso anchor monotonic anche
fra le finestre. Se il calendario non è più futuro, serve nuova versione/hash
prima dei dati, conservando la proposta. Non far finta che siano trascorse otto ore.

Universo: HYPE @107 verificato; PURR/USDC e HFUN @1 come controlli UNKNOWN,
non candidati operativi finché privi di classificazione accettabile. Identità e
metadata esatti sono nel piano, non derivati dai ticker. Non allargare il registry
in base a quali asset hanno prodotto un risultato favorevole.

## Profilo e protocollo immutabili

Canali pubblici l2Book full precision slow, BBO e trades. Research freshness
8000/8000/8000ms, checkpoint500ms, banda10bps, griglie OBSERVED/500MS/200MS.
Risk Paper5000ms indipendente. Nessuna depth oltre i livelli ricevuti, nessun
heartbeat di mercato generato localmente, nessun trade pre-window come proxy.

Il motore rimane `research_selector_v2.evaluate_campaign`: almeno3finestre fisse
non sovrapposte in2regimi, almeno20blocchi popolati10s per BID/ASK×1s/5s,
coverage causale>=80%, missing osservabile<=20%. Censura per fine finestra distinta
da missing. Entry mid strettamente pre-trade entro250ms; primo futuro disponibile
entro250ms dall'orizzonte, niente interpolazioni o refill retroattivo.

Mediane di blocco e loro CI nativi, diagnostica lag1 centrata per finestra e
correzione multipla delle quattro celle, concentrazione occupazionale Kish,
sensibilità prefix/delete-block/estremi, fra finestre e regimi restano intatte.
UTC_0/1 sono strati orari, non regimi di volatilità dimostrati. I gate V1 nativi
e la completezza delle feature sono preservati senza usare il ranking V1.

Ipotesi da motivare PRIMA del nuovo piano approvato:

1. Rappresentatività e indipendenza dei blocchi per l'inferenza condizionale.
   Finestre fisse e separate evitano optional stopping, ma non bastano a provare
   indipendenza di blocchi adiacenti. Un lag1 non significativo non la dimostra.
   N indipendente resta UNKNOWN. Definire popolazione obiettivo e schema di
   campionamento; non generalizzare questi tre strati a ogni condizione di mercato.
2. Missingness non informativa. BBO ad attività e trade radi rendono plausibile
   una selezione degli outcome; lo smoke non giustifica ignorarla. Richiedere
   analisi missing per lato/ora/attività e sensibilità. Se l'ipotesi non è
   difendibile, mantenere NOT_ASSESSABLE: non cambiare la stringa per produrre PASS.

Le stringhe native sono PREREGISTERED_INDEPENDENT_REPRESENTATIVE_BLOCKS e
PREREGISTERED_NONINFORMATIVE. Nella proposta restano UNKNOWN intenzionalmente.
Un futuro piano con ipotesi approvate sarà un nuovo preregistro, non una modifica
dopo gli esiti. Nessuna promessa che20blocchi/cella verranno effettivamente raccolti.

## Budget operativo da approvare

Windows600s, massimo30000frame/60000eventi per finestra,200000eventi aggregati,
128MiB raw/finestra e128MiB artifact finale, coda256, RSS soft stop768MiB.
Preflight3606righe checkpoint/finestra e5,048,400byte stimati; massimo fisico
1,623,195,648byte per tre capture. Riservare almeno4GiB disco libero per raw,
readout, copie di replay e margine. Il replay richiede spazio separato; non
dedurre il massimo da una semplice extrapolazione dello smoke.

Computer osservato: Windows11, Python3.14.7, SQLite3.54.0, CCXT4.5.78,
aiohttp3.14.3,16CPU logiche; ambiente in ENVIRONMENT.json. Proposta d'esercizio:
un processo Research, nessuna FULL concorrente, almeno1GiB RAM disponibile oltre
il carico ordinario, rete/clock stabili. CPU obiettivo <=50% di un core in media
per finestra; soglia di arresto operatore >80% di un core sostenuto60s o pressione
memoria/disco. Queste soglie CPU sono budget proposti, non limiti implementati
dal sistema operativo. La CLI monitora RSS/coda/eventi/byte; l'operatore monitora
la CPU e lo spazio. Nessuna approvazione del budget è implicita in questo file.

## Fallimenti e arresti

Conservare TUTTE le finestre pianificate, anche mancanti/rifiutate. Overflow,
gap, clock rollback/divergenza>250ms, start missed>250ms, checkpoint mancanti,
ID conflittuale, hash/source/identity mismatch, cap eventi/byte/RSS o perdita
di frame di confine impediscono la promozione. Reconnect budget0 in Research.
Non sostituire i record o spostare finestre; nessuna estensione finché si ottiene
PASS. Interruzione: conservare prefisso OPEN/UNAVAILABLE, risultati e motivo;
nessun resume automatico. Nuovo studio solo con nuovo piano e registro dei tentativi.

## Decisioni e accettazione

Raw verificato→builder→statistica V2→RESEARCH_CANDIDATE→selection separata→Registry.
Niente promozione da JSON Shadow. Solo VALIDATION con classificazione supportata,
origine e sorgenti esatti può passare. Ogni famiglia di risultati conserva
RESEARCH_CANDIDATE, NOT_ASSESSABLE, CAMPAIGN_INVALID, insufficienza e scenario
economico distinti. Vuoto significa NO_V2_QUALIFIED_PAIRS, non fallimento da aggirare.

U1 scenario invariato:3000USDC virtuali totali,1000perpair,max3coppie; maker4bps
per leg, roundtrip>=8bps, unwind14bps, latency10bps, downside CI, margine>=10bps,
occupancy concentration<=.5 e peggior mediana regime>=-10bps. Capitale realmente
allocato, min-notional10 e precisione sono ricontrollati. Nessuna base iniziale
inventata. La geometria non dimostra rendimento o alpha.

Accettazione software: FULL e identità preservate, replay esatto, journal/clock
riconciliati, nessun loss silenzioso. Accettazione dataset: tutte le condizioni
native, senza inferire indipendenza da un solo test. Accettazione Paper: receipt
attuale per codice/profilo, evidenza non scaduta e tutti i gate Registry/Risk/OMS.
Successivo follow-up su nuovi dati preregistrati per markout e accounting netto;
nessuna soglia di rendimento inventata. Ogni nuova metrica/banda/profilo richiede
un esperimento separato prima di diventare protocollo di validazione.

Warm-up corretto Q08: il runner attende fino a120s prima della finestra, poi scarica le candele e attende il confine fisso. Il calendario V2 parte3min dopo ogni chiusura15m e termina prima della successiva: il warm-up vede già l’ultima candela chiusa necessaria. REST lento può ancora far mancare lo start, che viene rifiutato. Una finestra che attraversa una chiusura può restare Research valida ma avere U1_CLOSED_ANCHOR_UNAVAILABLE: non usare candele future per ripararla. La proposta V1 superata è conservata.
