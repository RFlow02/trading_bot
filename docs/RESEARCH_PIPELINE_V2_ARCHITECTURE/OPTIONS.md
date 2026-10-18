# Alternative a confronto

Tutte le opzioni preservano:
- FAIL_STOP, adattatore pinnato e solo pubblico;
- soglie del Selector, freshness, tolleranza dei markout e default a 500 ms;
- E3B-4, Risk, OMS, Accounting, Recovery e Quote Engine.

Le stime di impegno sono ordini di grandezza in giornate di sviluppo e qualifica, codice comparabile alla base
attuale.

## Opzione A — Interventi minimi

Correzioni puntuali senza toccare i confini: esportare l'evidenza di bootstrap (F9), cablare in modo opt-in il
recorder schema 2 nel runner Targeted (F8) e aggiungere al report del Selector la classe "insufficienza contro
violazione" (F7).

- **Pro:** rischio minimo, 2–4 giorni, tutto riusato, reversibile con un flag.
- **Contro:**
  - l'evidenza continua a nascere dalla griglia (F1–F3), quindi le stesse esclusioni correlate restano;
  - ogni domanda nuova resta una nuova acquisizione live.

## Opzione B — Refactor incrementale (raccomandata)

Acquisizione registrata → Evidence Builder offline → Research Controller, con interfacce compatibili e V1 intatta
come percorso predefinito.

1. **Registrazione:** si cablano il recorder schema 2 e l'evidenza di bootstrap (cioè l'opzione A).
2. **Evidence Builder deterministico:**
   - legge le registrazioni con verifica del digest;
   - riproduce **esattamente** le decisioni V1 (stesse funzioni `is_state_ready`, `is_state_fresh`,
     `record_market_state`, `build_pair_profile`, `select_pairs` su uno schedule dichiarato);
   - affianca metriche a **tempo di evento** etichettate separatamente: markout dagli eventi del ticker, intervalli
     validi certificati dal nonce.
3. **Replay appaiato sullo stesso stream** per A/C e per le varianti di scheduling.
4. **Research Controller:** prima offline, poi in shadow, decide se prolungare l'osservazione entro budget
   pre-registrati.
5. **Solo se giustificato dai dati:** una sessione di acquisizione multi-finestra con un adattatore e un bootstrap per
   sessione.

- **Pro:**
  - affronta F1–F9 alla radice dell'evidenza senza toccare l'acquisizione live;
  - ogni passo è verificabile con identità V1 contro V2 sugli stessi byte;
  - reversibile.
- **Contro:**
  - richiede una disciplina di contratti per il builder (versioni, provenienza);
  - le metriche a tempo di evento sono un contratto nuovo, da qualificare a parte.

Impegno complessivo circa 12–20 giorni, distribuiti su fasi indipendenti.

## Opzione C — Research Pipeline V2 completa

Persistent Market Data Engine (processo lungo, multi-strumento) + Evidence Builder + Research Controller integrati.

- **Pro:** un bootstrap per sessione; continuità fra finestre; scalabilità a molti strumenti.
- **Contro:**
  - stato a lunga vita: lineage, riconnessioni, backpressure, memoria;
  - un supervisore di processo e un recovery dedicati, che rischiano di sovrapporsi a Recovery;
  - il costo operativo cresce;
  - FAIL_STOP diventa più costoso da rispettare (un GAP ferma l'intera sessione, oppure serve un reseed qualificato).

  Il beneficio principale (meno bootstrap) è ottenibile in larga parte con F4 e con una sessione multi-finestra in un
  solo processo (fase 5 di B), senza persistenza fra processi.

Impegno circa 30–50 giorni, rischio di regressione alto.

## Valutazione

| Criterio | A | B | C |
|---|---|---|---|
| Beneficio tecnico verificabile | Basso: diagnostica | **Alto**: evidenza indipendente dalla griglia, replay appaiato | Alto ma in gran parte già coperto da B |
| Complessità | Bassa | Media | Alta |
| Rischio di regressione | Minimo (opt-in) | Basso: V1 resta predefinita, shadow e identità | Alto |
| Tempo | 2–4 g | 12–20 g a fasi | 30–50 g |
| Codice riusato | Tutto | Adattatore, client, recorder, Selector, readout | Parziale |
| Costo operativo | Invariato | Disco: il soak di adozione schema 2 ha registrato 257,8 MB in 900 s per BTC+PYTH (circa 8,6 MiB/min per simbolo su mercati attivi; meno su book quieti come ZK). Il recorder copia il book a ogni aggiornamento; comprimibile 14–28× (misurato su journal analoghi) | Processo persistente |
| Scalabilità | Invariata | Molte analisi per acquisizione | Molti strumenti in parallelo |
| Test deterministici | Come oggi | **Molto migliori**: replay da byte registrati | Più difficili (stato a lunga vita) |
| Qualità dell'evidenza | Invariata | **Migliore**: provenienza, etichette, nessuna perdita da griglia | Migliore |
| Impatto sulla ricerca economica | Basso | Alto: più markout validi per proxy, campioni comparabili, meno esclusioni correlate | Alto |
| Reversibilità | Totale | Totale, per fase | Bassa |
| Valore/sforzo | Medio | **Migliore** | Basso oggi |

**Raccomandazione: B**, con l'opzione A come prima fase. La C non è giustificata dall'evidenza attuale; potrà diventarlo
solo se, dopo B, il collo di bottiglia misurato resta il ciclo di vita del feed fra processi.
