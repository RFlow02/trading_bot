# ER05-FWD-01 — Specifica delle metriche

## Domini temporali

| Simbolo | Dominio | Fonte | Identificato? |
|---|---|---|---|
| E | Exchange | esecuzione del trade (`deals[i].time`), pubblicazione (`sendTime`) | Sì, come timestamp MEXC |
| W | Wall clock locale | `ReceiveClock.wall_ns` | Sì, ma non sincronizzato con E: la differenza E−W non è separabile in rete e offset (E3B-2) |
| L | Monotonic locale | `ReceiveClock.monotonic_before/after_ns` | Sì: tutte le durate locali sono misure reali |
| S | Scenario o simulazione | Clock Q0 + CycleClock (binario L); ClockScenario T500/T1000/T2000 (binario P) | No: dichiarato |

Nessuna grandezza mescola domini senza dichiararlo. "Latenza" non si usa mai senza specificare quale delle grandezze qui sotto.

## Classi

| Classe | Significato |
|---|---|
| **OBSERVED** | Misura reale dei dati pubblici o del nostro software |
| **SIMULATED** | Prodotta da PaperExchange, OMS o Accounting su ordini mai inviati |
| **SCENARIO_DEPENDENT** | Simulata e dipendente da un'ipotesi temporale o di matching dichiarata |
| **NOT_EVALUABLE** | Non determinabile con i dati disponibili |

## A. Affidabilità operativa

| Metrica | Definizione | Dominio | Classe |
|---|---|---|---|
| Disponibilità | (tempo in ACTIVE con feed sano) / durata dichiarata | L | OBSERVED |
| Salute del feed | Conteggi e tempi di Health OK/UNAVAILABLE; stati del book; `failure` del driver | L | OBSERVED |
| Qualificazione del clock | Margine Q0 all'apertura e alla chiusura; esito `closure_check` | L, E | OBSERVED (con assunzioni Q0 dichiarate) |
| Blocco del loop | Durata di ogni iterazione (`loop_block_ms`); superamenti del guard | L | OBSERVED |
| Ritardo della schedulazione | `lateness_ms` per slot | L | OBSERVED |
| Ricezione → consumo | `receipt_to_consumer_ms` | L | OBSERVED |
| Decisione → route e decisione → completamento | Da righe di ciclo e benchmark nativo | L | OBSERVED |
| Cadenza effettiva | Intervalli tra START consecutivi; slot saltati | L | OBSERVED |
| Reject maker, veti Risk, cancel/replace | Conteggi per causa | S | SIMULATED |
| Arresti inattesi | `stop_reason` diverso da `DRAINED` e da quelli pianificati | L | OBSERVED |

## B. Affidabilità dei dati di mercato

| Metrica | Definizione | Classe |
|---|---|---|
| Buchi e recuperi | Intervalli senza frame per canale oltre la soglia di Health; riconnessioni (devono essere 0) | OBSERVED |
| Violazioni di sequenza | `publication_regressions`, `out_of_order_trade_times`, duplicati e conflitti di ID | OBSERVED |
| Coerenza della depth | Classi SIM-01 A1/A2 (posizione del print rispetto al top, riflesso nella depth entro 2 s) | OBSERVED |
| Accordo tra sorgenti di trade | Abbinamento REST↔stream su (ms, prezzo, quantità); lato, `isBestMatch`, `isRpi`; righe ambigue; copertura della finestra REST | OBSERVED (la completezza resta NOT_EVALUABLE) |
| Prevalenza `X0` | Quota di print e di notional con ID consecutivi `X0` | OBSERVED |
| Eventi non verificati | Frame `UNVERIFIED_*`, feature mancanti alla decisione | OBSERVED |

## C. Economia Paper (sempre SIMULATED; SCENARIO_DEPENDENT dove indicato)

Notazione: s = +1 BID, −1 ASK; p = prezzo del fill; q = quantità; m(t) = mid dell'owned top a t (convenzione E3B-4).

| Metrica | Definizione |
|---|---|
| Fill, turnover | Numero; Σ q·p |
| Ipotesi maker/taker | Ogni fill Paper è maker al prezzo dell'ordine; nessun fill taker |
| P&L realizzato e non realizzato, variazione di equity | Accounting (costo medio); equity = quote + base · mid finale (agente) |
| Max drawdown | Massima discesa dell'equity marcata a ogni decisione |
| Esposizione d'inventario | base · mid; rapporto base · mid / equity; massimo e media |
| Spread catturato | s·(m(t⁻) − p) / p · 10⁴ bps, pesato per notional |
| Markout h = 1, 5, 30 s | s·(m(t+h) − p) / p · 10⁴; non disponibile oltre la copertura; IC bootstrap a blocchi di 300 s |
| Scomposizione A/B/C/D | Come EXE-01 (identità esatta) |
| Equilibrio BID/ASK | Notional dei fill per lato; prima esecuzione |
| Tempo senza quote eseguibili | Quota del tempo senza ordini attivi per lato, con causa (definizione EXE-01) |

Tutte le metriche economiche sono SCENARIO_DEPENDENT rispetto a:
- il timing della venue Paper (binario L: latenza base più compensazione Q0; binario P: T500, T1000, T2000);
- la convenzione di matching (trade-through, coda sconosciuta).

## D. Incertezza di modello (riportata accanto a ogni P&L, mai compensata)

| Voce | Misura | Classe |
|---|---|---|
| Coda sconosciuta | Quota di ordini con coda UNKNOWN all'arrivo; eventi al prezzo esatto non riempiti | SIMULATED |
| Dipendenza dal trade-through | Quota di fill e di P&L da print che attraversano il prezzo | SIMULATED |
| Sensibilità `X0` | P&L e markout con ALL_PRINTS contro EXCLUDE_CONSECUTIVE_X0, come forchetta e mai come correzione | SCENARIO_DEPENDENT |
| Sensibilità al timing | Binario P: T500, T1000, T2000. Binario L: compensazione osservata per ciclo | SCENARIO_DEPENDENT |
| Incroci passivi | Limite statico degli incroci mai riempiti (EXE-01) | SIMULATED, limite superiore |
| Impatto non modellato | Quota di fill che assorbono l'intero print; limite statico SIM-01 B | NOT_EVALUABLE come valore vero |
| Fee effettiva | P&L con maker 0 e con 0,001 | SCENARIO_DEPENDENT; l'aliquota reale dell'account è NOT_EVALUABLE |

## Statistica

- **Unità.** La sessione. Dentro la sessione: bootstrap a blocchi di 300 s, 2000 ricampionamenti, seed 20261015.
- **Tra sessioni.** Conteggi di segno e mediane, mai test che trattino fill o decisioni come indipendenti.
- **Concentrazione.** Quota del P&L della sessione dovuta al 5% dei fill più grandi in valore assoluto e al singolo blocco di 300 s
  più importante. Sopra il 50% la sessione è etichettata FRAGILE.
