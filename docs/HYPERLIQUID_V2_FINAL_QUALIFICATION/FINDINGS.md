# Finding della qualificazione

0 CRITICAL confermati; un nuovo HIGH corretto. L'assenza di finding ulteriori non
certifica l'assenza di difetti. I limiti empirici sono distinti dai bug.

| ID | Gravità / categoria | Evidenza e impatto | Stato / azione |
|---|---|---|---|
| Q01 | HIGH, bug confermato | `research/run_hyperliquid_v2.py:78` in c017d1d: `if now>end:return` perdeva un frame ricevuto dal trasporto prima della fine ma pubblicato tardi. La finestra poteva restare COMPLETE; possibile selezione distorta sotto carico | FIXED `frame_for_window:61–69`, publish:97–102; fallimento chiuso e capture UNAVAILABLE, non dati inventati |
| Q02 | MEDIUM, gap di strumentazione | Baseline `_window.consume` non registrava il processing effettivo né CPU/RSS/coda. La latenza trasporto→bus non misura l'attesa del worker | ADAPT `research/run_hyperliquid_v2.py:113–135`: processing_ms/wall_ms nei raw; risorse nel result; nessuna retrodatazione |
| Q03 | MEDIUM, limite del disegno CLI | `research/run_hyperliquid_v2.py:33` prepare sceglieva solo top volume, impedendo un universo preregistrato rappresentante altre fasce | ADAPT prepare:33–42; `--coins` espliciti, unici,1..6, tutti verificati sulla discovery. Non è nuovo ranking |
| Q04 | MEDIUM, accoppiamento confermato | `research_evidence.py:24/29`, `market_observer.py`, `validated_mexc.py:8–12` mantengono import MEXC/CCXT; import HL richiede ancora questi pacchetti | OPEN manutenzione. Separare in futuro helper puri con identità/default invariati e FULL, senza riscrivere il percorso MEXC |
| Q05 | HIGH, limite di osservabilità empirico | `market_data/market_files/hyperliquid_spot.py:220`: 28/28 snapshot HYPE, UBTC, UETH non coprono entrambe le bande10bps. Tutti20livelli per lato; quote coverage0. Nessuna prova di assenza reale di liquidità oltre il taglio | OPEN prima della campagna lunga. Provare profilo aggregato conservativo separato; non ridurre banda o gate |
| Q06 | MEDIUM, limite di canale/statistica | `research/research_files/research_evidence.py:342/352`: HFUN riceve0BBO e0trade correnti; altri mercati hanno missing markout elevata. Research8s non risolve entry strict250ms e match futuro250ms | OPEN empirico. Non rinfrescare da heartbeat o duplicati; studiare BBO da L2 come profilo distinto e causalmente disponibile, senza riempire outcome |
| Q07 | LOW, schema sperimentale non supportato | `market_data/market_files/hyperliquid_spot.py:155`: 24/36 raw REST sono200 ma l'adapter rifiuta la chiave `spread` nelle risposte aggregate. Rifiuto corretto per il contratto attuale | OPEN per eventuale adapter sperimentale. Raw e rifiuti preservati; proiezione offline dei tre campi noti è POSTHOC e non abilitante |

## Riproducibilità di Q01

`evidence/reproduce_deadline_probe.py CHECKOUT` inietta un trasporto ricevuto
prima della deadline e ritarda esclusivamente la pubblicazione locale.

- Su c017d1d: COMPLETE, frames0, events0, `SILENT_IN_WINDOW_FRAME_LOSS`.
- Su9915031: `HL_IN_WINDOW_FRAME_DELIVERED_AFTER_DEADLINE`; il recorder viene
  chiuso UNAVAILABLE. Stessi input, nessun feed o endpoint.
- Il test aggiunto verifica anche frame realmente successivo alla finestra
  (escluso dalla popolazione ma contato) e il limite esatto, che resta incluso.

La sonda iniziale aveva un clock mock errato: non riproduceva il caso e un secondo
tentativo esauriva i checkpoint. Non sono prove del difetto. Le prove decisive
sono i log red/green pubblicati e la versione finale riproducibile della sonda.

Q02/Q03 sono gap di capacità del mandato, non falsi risultati economici già
dimostrati. Undici nuovi test coprono perdita di confine, scelta universo, unità e
strict witness della depth, scadenza source/receipt, missing capture e prefisso
crashed non sigillato. I test precedenti restano immutati.

## Invarianti e rischi delle modifiche

Solo un runner HL, un nuovo modulo diagnostico e nuovi test. Nessun cambiamento
a U1, Risk, OMS, Accounting, Journal, formule statistiche, normalizzatore o MEXC.
La nuova telemetria costa due letture RSS per record e un piccolo payload clock;
lo smoke misura il costo, non prova la capacità per giorni. La RSS osservata
campiona l'heap, non limita una singola allocazione. Il nuovo stop Q01 può far
fallire più finestre sotto carico: è il comportamento richiesto per non nascondere
perdite. Non sostituire finestre fallite finché passano.

## Q08 — MEDIUM, warm-up prima del lungo idle (corretto)

`research/run_hyperliquid_v2.py:73–86`: nella baseline le candele erano scaricate prima del wait fino alla finestra. Con il prossimo strato UTC ore dopo, la selezione economica vedeva candele vecchie e closed_anchor poteva rifiutare. Veto fail-closed, ma impediva il trial promesso anche con ricerca sufficiente. Il fix attende prima fino a start−120s, senza cambiare deadline, freshness o dati futuri. Red/green offline misura esattamente il momento della chiamata REST su un’ora di idle; il nuovo test è incluso nella FULL definitiva. Calendarizzare dopo la chiusura15m con tempo REST sufficiente; non si promettono candele chiuse durante la finestra senza acquisirle causalmente.

## Q09 — MEDIUM, cohort Paper diverso dal piano V2 (corretto)

`research/run_hyperliquid_v2.py:189–190` passava solo la dimensione del cohort;
`research/run_hyperliquid_paper.py:24–34` rifaceva top-volume; la factory V2 poi
rifiutava strumenti del piano assenti dalla discovery Paper. Un controllo UNKNOWN
fuori top-N poteva bloccare anche il candidato HYPE supportato. Nessun ordine
illecito, ma indisponibilità del percorso promesso. Fix: observation_coins esatto
nel header, pool metadata ammessi fino100, solo gli strumenti congelati ricevono
warm-up/subscription; `frozen_observation_coins` verifica unicità e ammissione,
e la Campaign applica lo stesso elenco. I default legacy senza campo sono identici.
Le prove red mostrano allargamento involontario del header e lista non trasmessa;
green61test, FULL finale ed evidenza nei log. Nessuna sostituzione del ranking V2.
