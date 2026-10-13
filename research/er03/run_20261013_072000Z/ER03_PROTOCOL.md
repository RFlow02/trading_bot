# ER03 — Protocollo 1.0 congelato prima del replay indipendente

13 ottobre 2026. Autorizzazione diretta ricevuta per cattura pubblica e commit locale dei documenti. La sessione e0692d72adc943b98bd72d297fc2c2fe ha superato il gate dati per ENA/BNB/INJ. Nessun outcome economico indipendente letto o calcolato prima di questo freeze. Il protocollo 0.1 è preservato come storico; seguono le sue regole, con aggiornamenti di stato e chiarimenti preregistrati.

## Domanda e perimetro

La policy A at touch riproduce, su una sessione temporalmente indipendente, i risultati dell'Audit 04 su ER02E? Distinguere software correctness, fedeltà del modello, evidenza statistica, edge, redditività paper e live. Gli output sono markout e controfattuali, mai P&L netto realizzabile.

Fonti normative della ricerca: script e protocollo Audit 04, Audit 03, `code_audit_02/unk02.py`, `econ_research_02e/micro02e.py` e `econ_research_02d/micro02d.py` nella revisione corretta già usata da ER02E. Le istruzioni storiche di acquisizione sono documentazione, non nuova autorizzazione. I relativi hash e il runtime sono negli artefatti di questo pacchetto. I riferimenti numerici del prompt non sono input quantitativi autorevoli.

Nessuna modifica produttiva, nuova policy, tuning, microprice, probabilità FIFO inventata, ordine live, reset o push. Sono autorizzati una sola cattura pubblica (completata), analisi secondo gate e commit locale dei soli documenti. Script/dati/output nel pacchetto isolato; storico e file locali preesistenti preservati.

## Ipotesi, simboli e selezione

- **H1, primaria:** ENA e BNB riproducono un risultato negativo sia nel markout deduplicato 5 s sia nel risultato medio per decisione sotto `SNAPSHOT_CONSISTENT`. Per INJ stimare separatamente se il segno resta inconclusivo o diventa identificato. Persistente inconclusività non prova equivalenza né stabilità economica.
- **H2, secondaria:** misurare `SNAPSHOT_CONSISTENT − BASELINE` e gli altri contrasti congelati, con bootstrap temporale appaiato. Separare significatività, ampiezza e cambiamento di conclusione. Nessuna ipotesi di equivalenza.
- **H3, secondaria descrittiva:** verificare il contrasto di markout 5 s `TRADE_THROUGH − AT_PRICE_KNOWN`, usando cause native e bootstrap dei medesimi blocchi. Nessuna inferenza su un filtro operativo: la classe futura del fill non è una variabile pre-decisione.

Mercati: ENA/USDT, BNB/USDT, INJ/USDT, senza sostituzioni. Non richiedere arbitrariamente tutti e tre per ammettere una replica parziale: un input qualificato per un solo mercato può rispondere solo alla sua domanda. La nuova sessione è qualificata per tutti e tre i simboli; le altre catture conservano le esclusioni preregistrate.

Regola deterministica: enumerare tutti gli input locali prima degli outcome, deduplicare copie per SHA256/session_id, includere **tutte** le sessioni eleggibili per ciascun simbolo; ordine di lavorazione = inizio exchange UTC, session_id, SHA256. Nessuna selezione tramite markout, fill rate, profitto, spread favorevole o esito degli intervalli. Ogni esclusione ha una ragione di provenienza, qualità o temporalità registrata. Con più sessioni, risultati individuali obbligatori; nessun pooling opportunistico. Un'eventuale metrica aggregata richiede un addendum congelato prima degli outcome.

Per la futura acquisizione: una sola sessione pubblica di 1.800 s sui tre simboli, in un diverso orario civile rispetto a 20:10–20:41 Europe/Rome del 12 ottobre, con avvio concordato e registrato prima della cattura. Nessun retry automatico o sostituzione se fallisce. Conservare anche prefissi falliti. Una seconda sessione nello stesso regime non basta a generalizzare ad altri regimi.

## GATE 1 — Requisiti oggettivi sui dati

1. Session_id e SHA256 diversi da ER02E; nessuna sovrapposizione del range exchange né del range receive-wall con ER02E. Non confrontare valori receive-monotonic fra macchine/boot come se fossero UTC. Conservare ID di sessione, host/boot quando disponibili e data della scelta.
2. Raw schema 2 `RAW_MARKET_RECORDER_V2`, session start/end, JSON valido, summary coerente con raw, identità stabili delle linee originarie. Provenienza pubblica, sorgenti e versioni attestate, manifest originale o catena di attestazione indipendente verificabile. Un hash prodotto oggi attesta i byte oggi, non la loro provenienza originaria.
3. `COMPLETE`, `DURATION_REACHED`, receive window ≥ 1.800 s per una sessione completa; zero drop, reject, writer failure e blocked invalid; nessun troncamento; banda registrata ≥ 100 bps e massimo 5.000 livelli/lato, bootstrap 2.000. Per sessioni storiche con durata diversa: nessuna estensione o scelta di sottofinestre favorevoli; classificazione separata, non confermativa in questo protocollo.
4. Per ogni simbolo: book L2, trades, ticker e receive-monotonic presenti; semantica `AUTHORITATIVE_SEED_PER_SYMBOL` e `VALIDATED_CONTIGUOUS_LINEAGE`; source pin verificati; finale ACTIVE; nessun recovery/fault/lineage switch/nonce non crescente dopo il seed. Bootstrap iniziale è ammesso; invalidità dopo ACTIVE o lifecycle discontinuity non supportata dal loader congelato blocca il replay confermativo.
5. Clock Q0 **della stessa acquisizione**, pre-selection valida, closure `CONSISTENT_OBSERVATION`, expiry che copre tutti i record, zero falsificazioni del limite exchange upper rispetto alla ricezione. Preservare le assunzioni numeriche originarie; stimare nuovamente il mapping di quella sessione. Q0 ER02E non può essere trasferito a una sessione diversa. L_p1, clock sintetico o nuove ipotesi non sostituiscono Q0 nella replica primaria.
6. Griglia e quantità: tutti i prezzi osservati multipli del tick originale e almeno un prezzo con l'ultimo decimale originale; trade quantity multipla dello step originale, come `gridcheck02e.py`. Mercato presente/attivo e LIMIT_MAKER attestato in una fotografia associata alla cattura. Non adeguare tick/notional alla nuova sessione per far passare il gate.
7. Misurare per simbolo intervalli L2, ticker gap > 1 s, top changes, copertura della banda e tempo perso. I gap di heartbeat vengono trattati UNKNOWN con le regole congelate; non riempire per interpolazione. Non censurare sulla base del segno dell'outcome. Il requisito di sample sufficiente viene applicato alle inferenze dopo il replay, non usato per scartare sessioni sfavorevoli.

Le soglie di durata/configurazione derivano dalla cattura originale. Non si aggiungono soglie su redditività, spread, trade/min o quote di fill per scegliere il dataset. I criteri ER02E originari sulla policy C non diventano gate di selezione della policy A.

## GATE 2 — Configurazione e script congelati

`ER03_FROZEN_CONFIG.json` registra la semantica ricostruita e i source pin. Importare i componenti offline originari in sola lettura. Gli script storici hard-code ER02E e scrivono nella propria directory: **non lanciarli con una destinazione storica e non assumere che abbiano un'opzione per cambiare raw**. Un runner futuro deve passare raw, Q0, summary, metadati e out esplicitamente, senza monkeypatch globale, dimostrare parità su ER02E, e avere SHA prima degli outcome indipendenti.

Configurazione originaria:

| Campo | Semantica effettiva |
|---|---|
| Policy | A: BID al best bid, ASK al best ask del book già ricevuto entro D |
| Quantità | `floor(Decimal(20)/Decimal(repr(price))/step)*step`; float al confine originale |
| Decisioni | 200 ms sul clock receive-monotonic; due lati indipendenti |
| Inizio/fine | D0 = primo book valido + 5.000 ms; ultimo D ≤ ultimo book valido − (4.600 + 3.000) ms |
| Route | 65 ms aggiunti a D **prima** della conversione Q0 upper |
| Place | arrival = Q0.upper(D + 65 ms) + 40 ms; submit a arrival − 40 ms; ack parameter 70 ms dal submit, non altri 70 ms aggiunti all'arrivo |
| Cancel | cancel_arrival = Q0.upper(D + 4.600 + 65 ms) + 30 ms; submit = cancel_arrival − 30 ms; effective = submit + 60 ms |
| Lifetime | 4.600 ms sul clock della decisione prima della conversione del cancel; non TTL dall'ack |
| Book/history | max_book_age 1.000 ms; history 1.500 ms |
| Tick/step | ENA 0.00001/0.01; BNB 0.01/0.0001; INJ 0.001/0.01 |
| MAKER_VALID | Escludere i fill CROSSED in base al ticker all'arrivo; UNKNOWN_TOP resta ammesso come nello storico |
| Denominatori | Decisioni totali incluse CROSSED, con risultato/fill zero dopo il filtro; UNKNOWN non equivale a fill simulato |
| Programma | `stride = ((D−D0)//ms) % 5000 == 0`, per lato |

Scenari: BASELINE (vecchio diff senza seed), CONTINUITY_V1 (Audit03 seed + vecchio diff), SNAPSHOT_CONSISTENT (full snapshots, tie UNKNOWN), SNAPSHOT_NATIVE_PRIORITY (sensibilità trade-before-book, se riproducibile). Stesse decisioni, prezzi, quantità e latenza in ogni modello; matching, FIFO simulata e cancel nativi. Se uno scenario richiesto non è riproducibile, non dichiarare robustezza su tutti i modelli.

Seed: ultimo snapshot prima di arrival−1.500 ms e già ricevuto entro D. Ogni fotografia osservabile, anche invariata, aggiorna integralmente le quantità/resetta consumo precedente. Zero su rimozioni soltanto entro banda osservabile 90 bps. Non aumentare arbitrariamente ahead degli ordini già attivi. Priorità nativa: trade 0, book/top 1, place 2. Un tie al ms non osserva un ordine wire; primaria prudente UNKNOWN, sensibilità native priority esplicitamente condizionata.

## GATE 3 — Validazione e regression

Verificare tutti i manifest, source pin e input; raw/summary/SESSION_END; nonce/lineage/ACTIVE e bootstrap attestato; zero lookahead dei prezzi e seed; receive/exchange con Q0; T1–T10 e causa nativa; full/projection; duplicati della medesima linea, conflitti d'identità e print distinti identici; zero doppio consumo del medesimo volume dentro un matching; ahead/residual/fill non negativi, quantità totale ≤ order quantity, fill parziali e cancel-effective.

Rieseguire suite repository senza modificare test o skip, distinguendo nomi e traceback dagli 8 problemi storici. La suite Audit04 storica era 3.437 test, 2 FAIL, 6 ERROR, 0 skip. Il nuovo freeze deve registrare il risultato corrente reale; un'esecuzione incompleta non è un pass. Non bypassare problemi nuovi per ottenere verde.

Prima degli outcome nuovi, replay completo di ER02E e confronto esatto di righe/statistiche con artefatti Audit04. La preparazione ha verificato hash, primarie archiviate e replay campionato. Il nuovo runner ha testato tutti i campi delle decisioni e 36 righe native sul riferimento; prima della candidata deve completare il replay integrale dei quattro modelli, con parità esatta.

## GATE 4 — Metriche e statistica

Markout a 1 e 5 s = `sign*(mid(t+h)−fill_price)/fill_price*10000`, sign +1 BID/−1 ASK. Mid dal ticker exchange più recente ≤ t+h, età ≤ 1.000 ms, come `ticker_mid`; nessun microprice. Futuro usato soltanto come benchmark.

Unità primaria dedup: `(side, trade_exchange_ms, fill_price)`, attribuita al D più precoce. Conservarla per confrontabilità; non equivale a singolo print con ID exchange né a indipendenza. Conservare parallelamente source-line della causa nativa e segnalare collisioni dell'unità storica.

Risultato di ciascuna decisione: `sum(fill_qty*fill_price*markout_5s_bps)/20`, in bps del nominale di riferimento. La media include tutte le decisioni; le decisioni senza fill sono zero. `unk02.per_decision` storico tratta missing markout come zero: ER02E ha missing primarie zero; su un nuovo input un fill senza benchmark va dichiarato missing e blocca la sua inferenza confermativa, non diventa uno zero economico. Questo controllo di disponibilità è esplicitato prima degli outcome. Rapporto per notional = somma notional×markout / somma notional dei fill con benchmark, con missing dichiarati.

Metriche secondarie: decisioni totali/MAKER_VALID/CROSSED/UNKNOWN_TOP; fill rate su totali e separatamente maker-valid con denominatori; fill records, eventi dedup, qty quantili/partial, dedup 1 s/5 s, rapporto pesato, UNKNOWN e cause, L2 positiva inizializzata, opportunità censurate records/distinte, programma stride 5 s per lato. Native cause per fill: at-price/trade-through da trade causativo, mai proxy che cerca un print uguale nello stesso ms.

H3: frequenza native records e dedup; medie condizionate e IC; contrasto fra classi sugli stessi blocchi temporali. Verificare collisioni quando più trade causativi di classi diverse condividono l'unità dedup originale. Conservare le metriche filtrate per classe originarie e dichiarare eventuali sovrapposizioni; se la classe dell'evento aggregato non è univoca, H3 event-level è NOT_IDENTIFIABLE, senza attribuzione arbitraria.

Bootstrap principale identico: blocchi `D_ms//60000`, chiavi ordinate, 2.000 draws con `random.Random(9)`, campionamento con replacement di B blocchi per draw; percentili originali `[int(.025*n), min(n−1,int(.975*n)−1)]`. Riportare B disponibili, B con fill/eventi/ogni classe, n eventi e draws utilizzabili. Differenze fra modelli: stesso resampling sulle righe appaiate; dedup: differenza delle due medie/rapporti dentro il medesimo draw, anche se gli insiemi di eventi differiscono. Non intersecare IC marginali.

Differenze fra sessioni temporalmente separate: bootstrap indipendente dei rispettivi blocchi, due flussi deterministici seed 9 e seed 10, 2.000 coppie di draw e statistica `nuova−originale` dentro ogni draw. Non appaiare orari assoluti o righe fra sessioni diverse. Questa è un'aggiunta ER03 necessaria, distinta dal confronto appaiato Audit04. I CI per ciascuna sessione mantengono seed 9.

Campione sufficiente per inferenza: ≥ 30 eventi dedup validi e ≥ 10 blocchi con eventi per metrica/gruppo, soglie storiche ER02F/G; dichiarare anche precisione e numero di blocchi totali. Due-mila draws non aumentano B. Se una classe o un draw è privo di dati, statistica unavailable, nessun zero inventato. Riportare B e quota draws validi; < 95% draws validi = INSUFFICIENT_EVIDENCE per quel contrasto (regola ER03 preliminare aggiunta, prima degli outcome).

IC95 principali restano nominali, per comparabilità. Famiglia H1 confermativa = {ENA, BNB}×{dedup5s, decisione}, quattro test; aggiungere correzione Bonferroni con IC bootstrap 98,75%, stessi draw e percentile discretizzato originale. Dichiarare sia giudizio nominale storico sia giudizio familywise. INJ, H2 e H3 sono secondari, senza affermazioni confirmatorie di famiglia. Mancata significatività non prova equivalenza; 30 minuti e circa 29–31 blocchi implicano precisione limitata e dipendenza di regime. Analisi 30/120 s dei blocchi solo sensitivity separata, mai sostituzione della principale.

## GATE 5/6 — Interpretazione fissata

Per ENA/BNB, se campione adeguato e entrambe le co-primarie SNAPSHOT_CONSISTENT hanno IC95 superiore < 0, negatività nominale replicata nel modello primario. Etichetta `REPLICATED_WITHIN_TESTED_MODELS` soltanto se entrambe sono negative con IC95 superiore < 0 in tutti e quattro i modelli riproducibili. Una conferma congiunta ENA+BNB richiede inoltre la regola familywise. Riportare sempre stime, ampiezze e differenze fra sessioni: una direzione replicata può avere dimensione diversa.

`NOT_REPLICATED` se nel modello primario almeno una co-primaria identifica una direzione positiva (IC95 inferiore > 0), con sample adeguato; specificare la metrica. Se il segno/IC cambia fra modelli, `NOT_IDENTIFIABLE` per una conclusione robusta al modello, con flag MODEL_SENSITIVE; non assumere edge positivo. IC che includono zero o potenza insufficiente = `INSUFFICIENT_EVIDENCE`, senza prova di equivalenza. INJ: riportare direzione eventualmente identificata oppure `INSUFFICIENT_EVIDENCE`/`NOT_IDENTIFIABLE`, senza trasformare persistente incertezza in replica economica.

H2: materiale secondo Audit04 se Δ con IC che esclude zero recupera/perde ≥ 50% della perdita BASELINE negativa, oppure cambia la conclusione di segno/IC; rapporto di recupero della perdita non definito per baseline ≥ 0; con baseline negativa e IC che include zero, rapporto nominale calcolabile ma instabile e senza prova di perdita identificata; riportare Δ assoluto. Nessun margine di equivalenza introdotto. H3 supportata descrittivamente se contrasto trade-through−at-price < 0 con IC95 superiore < 0 e sample adeguato; non dimostra prevedibilità o efficacia di un filtro.

`METHODOLOGICAL_BLOCKER` per manifest/source/causalità/invarianti incompatibili irrisolti; `INSUFFICIENT_EVIDENCE` quando manca la sessione qualificata. Mappatura e stato per simbolo, metrica, ipotesi e gate; niente etichetta unica che nasconda esiti diversi. Anche una mancata replica non determina redditività live.

Review adversarial obbligatoria: selezione outcome-dependent, contaminazione da copie/same-session ER02F/G, lookahead su receive-monotonic, seed/tie futuri, aggressor volume duplicato, denominatori/MISSING, pseudoreplicazione 200 ms, cancellazioni, causalità native, differenze di bootstrap, collisioni dedup, proxy L2≠FIFO, programma stride≠P&L accounting. Separare osservazioni raw, assunzioni, inferenze e ipotesi operative.

## Stato e chiarimenti vincolanti

GATE1 PASS. Prima degli outcome: test qualificatore 5/5, regression Audit04 12/12, test runner su tutte le decisioni storiche e 36 righe modello 1/1. La suite produttiva corrente già eseguita con stesso HEAD/sorgenti: 3437, 2 FAIL e 6 ERROR storici, 0 skip, stessi nomi/traceback; nessun codice produttivo o test precedente modificato.

La ricostruzione dei loader usa gli stessi code object originari in namespace privati con RAW esplicito; la traccia nativa usa sottoclassi osservative come Audit04. Nessun monkeypatch globale. Per generare decisioni usare D completo in ns; campi serializzati e seed mantengono le convenzioni originali. PRE_FREEZE_CLARIFICATIONS.md e REPLAY_SPECIFICATION.md sono parte del freeze.

INJ è un risultato secondario di direzione/precisione. Il suo stato comparativo resta INSUFFICIENT_EVIDENCE/NOT_IDENTIFIABLE dove non esiste una direzione originaria identificata; riportare esplicitamente l'eventuale nuova direzione identificata, senza chiamare equivalenti due risultati inconclusivi. H1 ENA/BNB mantiene tutte le regole nominali e familywise sopra indicate.

Primarie nominali e IC principali restano quelli originali. Analisi aggiuntive preregistrate: differenze fra sessioni con resampling indipendente seed9/10, Bonferroni H1, gate benchmark mancante e >=95% draw validi. Nessuna sensitivity 30/120s obbligatoria se il campione non richiede una diagnosi ulteriore; qualsiasi aggiunta sarà etichettata esplorativa, mai retroattivamente preregistrata.

Procedere solo se replay storico completo e invarianti nuovi superati. Poi risultati JSON/CSV, report, limits/decision, review avversaria e commit dei soli documenti. Se un gate essenziale fallisce, documentare e fermarsi senza modificare matching o dati per ottenere parità. Nessun P&L netto o profittabilità live dichiarata.
