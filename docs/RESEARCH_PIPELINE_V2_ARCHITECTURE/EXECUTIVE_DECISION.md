# Decisione esecutiva — Research Pipeline V2

**Esiste un problema architetturale?** **Sì, ma non dove si pensava.** L'acquisizione è corretta e conservativa: non
ho trovato difetti di correttezza. Il problema è **come l'evidenza viene derivata e accoppiata**:
- l'evidenza nasce da una griglia di snapshot tutto-o-niente e non dagli eventi registrati (F1–F3);
- l'adattatore ritarda il bootstrap con un parametro di CCXT (F4);
- la readiness richiede un trade (F5);
- il feed vive quanto una finestra (F6);
- nulla viene registrato per un'analisi successiva (F8–F9).

Il risultato è che la pipeline esclude più volte gli stessi mercati quieti e ogni domanda nuova costa una nuova
acquisizione live.

**Quali problemi sono dimostrati** (dal codice e dalla telemetria già registrata, 12 finestre, 5.040 tentativi):
- **F2:** 1.205 rifiuti `DEPTH_STALE` su 1.205 avevano il book ACTIVE e il ticker fresco, e in 1.204 casi il book non
  era cambiato. Si scartano book validi e fermi: il 24% dei tentativi.
- **F3:** quei rifiuti eliminano anche il mid del ticker, che serve ai markout.
- **F5:** il primo trade è la condizione decisiva del warm-up in 7 finestre su 12.
- **F1:** la disponibilità dei markout dipende dal passo di campionamento (11 su 30 contro 22 su 29 proxy validi).
- **F4:** CCXT chiede lo snapshot solo dopo 25 delta (`snapshotDelay`, verificato nel sorgente pinnato); la scala
  coincide con i dati (rapporto 0,98), il dettaglio per finestra no (r = 0,29).
- **F6–F9:** ciclo di vita, mancata registrazione ed evidenza di bootstrap assente, verificati nel codice.

**Quali sono solo ipotesi:**
- che `snapshotDelay` spieghi da solo lo stallo "130 tentativi in BOOTSTRAPPING";
- il riuso del book fra chiamate (verificato solo leggendo CCXT, non eseguito);
- l'incoerenza fra top del ticker e top del book (F11);
- l'entità del guadagno dei markout a tempo di evento: va misurata.

**Il refactor è giustificato?** **Sì il refactor incrementale (opzione B), no la Pipeline V2 completa (opzione C)
oggi.** La gran parte del valore sta nel registrare l'acquisizione e derivare l'evidenza offline, riusando
adattatore, client, recorder schema 2, Selector e readout. Un motore persistente fra processi aggiungerebbe stato a
lunga vita e rischio senza un collo di bottiglia misurato che lo giustifichi.

**Quali moduli vanno toccati:**
- `research/run_pair_selection.py`, opt-in;
- `market_data/market_files/validated_mexc.py`, hook evidence-only;
- `market_data/market_files/market_observer.py`, solo per estrarre `evaluate_attempt` con identità obbligatoria;
- moduli nuovi: `research/evidence_builder/*` e `research/research_controller.py`.

Nessuna modifica a Selector (soglie), freshness, tolleranza, default a 500 ms, E3B-4, Risk, OMS, Accounting, Recovery,
Quote Engine o orchestratore.

**Quale beneficio misurabile prevediamo** (da verificare con il protocollo, sugli stessi byte):
- **Tempo validato:** recuperare come `RETRO_CERTIFIED_UNCHANGED` gran parte del circa 24% dei tentativi oggi persi
  per `DEPTH_STALE`.
- **Markout:** calcolati sugli eventi del ticker (10/s) invece che sulla griglia, quindi disponibilità vicina al
  limite imposto dal solo `entry_mid`, invece del 37% (500 ms) o del 76% (200 ms) dei proxy.
- **Bootstrap:** attribuzione completa delle cause.
- **Scelte future:** confronti A/C e di scheduling appaiati sullo stesso stream, senza confondenti di mercato.

**Quali rischi introduce:**
- un contratto di evidenza nuovo (tempo di evento, certificazione a posteriori) che non va confuso con la semantica
  live: lo mitigano etichette distinte e il divieto d'uso nelle decisioni;
- un refactor strutturale dell'observer: mitigato dall'identità obbligatoria;
- disco: circa 8,6 MiB/min per simbolo su mercati attivi, comprimibile;
- complessità del builder.

**Quanto costa:**
- fasi 0–4 circa 14–23 giornate, ciascuna rilasciabile e reversibile da sola;
- le fasi 5–6 sono proposte separate e condizionate.

**Primo intervento a più alto ROI tecnico: la fase 0.**
- Registrazione schema 2 opt-in nel runner di ricerca, più evidenza di bootstrap nel report, compresi i tempi dei
  delta prima del seed.
- Costa 2–4 giorni e non cambia nessuna decisione.
- Sblocca da sola il replay, la verifica di F4 e F11, e tutte le analisi successive senza nuove campagne per ogni
  domanda.

**Condizioni prima di procedere oltre la fase 0:**
1. FULL identica a flag spenti e differenziale identico.
2. Overhead del recorder entro un budget dichiarato prima.
3. Una registrazione live autorizzata e qualificata (salute del recorder COMPLETE).
4. Per la fase 1, la fedeltà del replay `LIVE` con 0 discrepanze non spiegate.
5. Per ogni cambio dell'adattatore (`snapshotDelay`) o di readiness, una proposta separata qualificata come
   trattamento distinto.
6. Nessuna attivazione del Research Controller prima di uno shadow riproducibile.
