# STARK — ER05-C: primo replay tecnico stateful su dati reali MEXC (ETH/USDT, D1.4B-6)

**Esito tecnico: `STATEFUL_REPLAY_EXECUTED_CONDITIONAL`.** Stark ha eseguito 348 decisioni consecutive su ~6 minuti di
eventi pubblici reali ETH/USDT, con un solo stato continuo:

- 212 PLACE e 205 CANCEL instradati con latenza;
- 93 fill nativi del PaperExchange;
- saldi aggiornati da Accounting a ogni feedback;
- 10 cicli completi di riciclo BUY → SELL → BUY;
- un intervento DEGRADE di Risk;
- un drain finale con manual kill, con zero ordini residui.

Tutti gli invarianti di correttezza software verificabili passano: causalità, fill, contabilità, capitale e
determinismo. Una proprietà di modello non regge: in 6 casi un ordine arriva in Paper già incrociato con il top
(passività maker violata). Quei casi sono marcati e non bloccano, come previsto dal protocollo. La traccia è
deterministica fra processi. Nessun modulo produttivo è
stato modificato, nessun fill è stato creato dall'harness e nessun dato è stato corretto.

**Non è una validazione economica.** Il dato è una sola sessione di 6 minuti. Quasi tutti i fill (89 su 93) derivano
dalla convenzione Paper *trade-through*, non da una posizione FIFO osservata. FIFO reale, fill reali ed edge restano
NOT_EVALUABLE.

La traccia leggibile è in [results/TRACE.md](results/TRACE.md); quella completa, machine-readable, in
[results/TRACE.json](results/TRACE.json).

## 1. Perimetro e autorità

| Voce | Valore |
|---|---|
| Repository | RFlow02/trading_bot, master, HEAD iniziale `9cecfc58389381e6e4f07c41884a546bc8d94528` |
| Fonti lette | AGENTS.md; ER05-A (REPORT); ER05-B (REPORT, contratto B1, matrice); ER05-B3 (REPORT, DATA_READINESS, PROTOCOL, ACQUISITION_PLAN, LIMITATIONS) |
| Richiesta | Replay tecnico stateful sul candidato ETHUSDT D1.4B-6/public_shadow indicato da B3 |
| Commit | L'utente ha chiesto «poi committa e pusha» dopo la revisione finale |

- **Codice nuovo.** Tutto in questo package isolato: harness, renderer, riepilogo e test. Non è raccolto dal runner
  storico.
- **Codice non toccato.** Quote Engine, OMS, PaperExchange, Accounting, Risk, Recovery, Market Data, test esistenti,
  default, formule e reason code.
- **Operazioni escluse.** Nessuna acquisizione live, nessun ordine reale, nessuna credenziale, nessuna nuova policy.

## 2. Input e verifiche (prima di qualsiasi ciclo)

| Verifica | Esito |
|---|---|
| `manifest.json` D1.4B-6 = `manifest.sha256`; frames, summary, REST, metadata e plan = voci del manifest | PASS |
| `captured_events()` (reader nativo esistente) ri-decodifica tutti i 7478 frame wire e ricontrolla envelope, identità trade e catena prefix digest | PASS: 107 397 eventi, 1345 trade accettati, 0 duplicati |
| Seed REST `depth` 2000: `lastUpdateId` 63514983816 = nonce dello snapshot nel summary | PASS |
| Binding seed → catena depth | PASS (vedi nota) |
| Disponibilità monotona nell'ordine di ricezione | PASS |
| Qualification Q0 | Expiry copre tutto il replay |

Il binding seed → catena depth comprende:

- 39 frame con `to_version` ≤ seed, tutti `SUPERSEDED_BY_SNAPSHOT`;
- il primo APPLIED (seq 84) copre seed+1;
- 3464 APPLIED contigui, senza gap di versione;
- nonce = `to_version` su ogni frame.

La qualification Q0 usata è quella operativa della sessione, `local_discipline_declaration` con drift locale 100 ppm,
installata dal runner originale (vedi [PROTOCOL_ADDENDUM_1.md](PROTOCOL_ADDENDUM_1.md)).

Il seed REST è **verificato ma non iniettato** nel Paper: il runtime Stark alimenta Paper solo con eventi del driver
dopo ACTIVE. Esclusi in modo esplicito:

| Categoria | Quantità |
|---|---:|
| bookTicker (non è fonte Paper) | 3525 |
| Depth di bootstrap | 40 |
| Eventi pre-sessione | 14 |

## 3. Come è composto il replay (soli owner esistenti)

Ogni secondo, dalla prima disponibilità di un top `APPLIED/ACTIVE` (decisione D, sulla timeline monotonic della
cattura):

1. **Frontiera.** `target = min(lower(D) − P, frontiera_precedente + max_step)`, con P = 1000 ms e max_step = 1000 ms.
   La `CycleClock` esistente valida la frontiera e calcola la compensazione di routing, ~2,44–2,51 s rispetto alla
   frontiera precedente.
2. **Ammissione.** Gli eventi già disponibili a D (prefisso in ordine di ricezione) passano per
   `CycleClock.require_paper_event` (ADMIT, DEFER oppure LATE, che solleva errore). Si applica la regola di
   completezza di FreshSession: un evento dentro la frontiera non disponibile provoca lo stop. Non è mai successo.
3. **MarketState a D.** Top autorevole dell'ultimo frame disponibile a D (età massima 124 ms) e ultimo trade
   disponibile. Depth, volumi e volatilità restano `None`: non ricostruiti, nessun secondo reducer, e non usati da
   questa policy.
4. **Ciclo.** `run_paper_closed_loop_step` esegue `generate_quotes` (mid/spread, 3 livelli, inventario pooled) →
   gate Risk → OMS (KEEP/PLACE/CANCEL/REPLACE) → PaperExchange (arrivo, ACK, cancel, matching nativo) → feedback →
   Accounting.
5. **Carry.** `AccountingState`, `processed_fill_ids`, `RiskSessionState`, OrderStore, AuditTrail, generatore ID,
   LocalTimeGuard e un solo PaperExchange passano al ciclo successivo, senza reset.

Negli ultimi 10 s il `manual_kill_switch` drena il book con i percorsi esistenti, senza nuovi PLACE. I parametri sono
quelli del protocollo ER05-B3: 1000 USDT, target 300/300, k 2, step 2, latenze 10/20/30/60, fee .001/.002 sintetiche e
Risk B3. Sono in [PROTOCOL.md](PROTOCOL.md), congelato prima dell'esecuzione (SHA in
[results/PROTOCOL_FREEZE.json](results/PROTOCOL_FREEZE.json)).

## 4. Cosa ha fatto Stark (estratti dalla traccia)

- **t+1 s.** Mercato 2541.03/2541.04, base 0. Il Quote Engine produce tre BID (2541.02/.01/.00, 0.03935 ETH ciascuno)
  e nessuna ASK, perché non c'è inventario. Risk ALLOW. OMS: 3 PLACE. Restano disponibili 699.73 USDT: 300.27 sono
  riservati con fee.
- **t+3 s.** Gli ordini arrivano in Paper alle 18:06:48.037 exchange. Il mercato è già sceso: il top Paper è
  2540.84/2540.95, quindi i tre BID arrivano **incrociati** (segnalati). Un SELL attraversa i prezzi e Paper li
  riempie: tre fill *through*, non certificabili come maker. Saldi: 699.73 USDT e 0.11805 ETH, costo medio 2543.55
  (fee incluse).
- **t+4 s.** Con inventario disponibile compaiono le tre ASK (2540.89/.90/.91, 0.03934 ciascuna), coperte dallo stock
  pooled. ETH disponibile residuo: 0.00003.
- **t+6 s.** Un trade al prezzo di un'ASK con coda ignota viene registrato come *opportunità non modellata*: nessun
  fill creato.
- **t+7 s.** Le tre ASK vengono attraversate: base ≈ 0 e USDT 999.31. Primo ciclo BUY → SELL chiuso, P&L realizzato
  −0.61 (fee incluse). Il nuovo BID è finanziato dal cash dopo il feedback.
- **t+62 → t+78 s.** L'inventario sale da 0.50 a 0.80, poi a 0.91 di ratio.
  - Il Quote Engine riduce la size BID (0.02595), poi smette di proporre BID oltre il massimo 0.9.
  - I due BID già finanziati e residenti, però, vengono attraversati prima che i CANCEL diventino effettivi. Il CANCEL
    agisce ~241 ms (p50) dopo la decisione in tempo exchange, ~2.5 s dopo la frontiera precedente.
  - Ratio ≈ 1.0 (USDT 0.03). Risk passa a **DEGRADE: MAX_INVENTORY_EXCEEDED** per 5 cicli.
  - Le ASK rivendono 0.106 ETH e la ratio rientra.
- **t+339 → t+348 s.** **MANUAL KILL**: HARD_STOP, latch `HARD_STOP_DRAINED`, CANCEL di tutti gli ordini, nessun PLACE.
  Fine con 0 ordini attivi, 695.15 USDT e 0.11715 ETH di stock residuo, non liquidato.

## 5. Numeri descrittivi della sessione (non inferenza)

| Misura | Valore |
|---|---|
| Decisioni eseguite / saltate / fallite | 348 / 0 / 0 |
| Risk | ALLOW 333, DEGRADE 5 (inventario), HARD_STOP 10 (drain) |
| Azioni OMS pianificate | KEEP 1032, REPLACE 713, PLACE 223, CANCEL 16 |
| Comandi instradati | PLACE 212 (108 BID, 104 ASK), CANCEL 205 |
| Risposte | ACK 212, CANCEL_CONFIRMED 141, CANCEL_REJECTED `order_already_filled` 64, FILL 93 |
| Esito ordini | 71 interamente eseguiti, 140 cancellati senza fill, 1 cancellato parziale |
| Durata arrivo → terminale | p50 3.05 s, max 40 s |
| Fill BUY | 47; 1.40102 ETH, 3561.06 USDT, VWAP 2541.77 |
| Fill SELL | 46; 1.28387 ETH, 3263.04 USDT, VWAP 2541.56 |
| Causa dei fill | 89 *through*, 1 al prezzo, 3 ambigui (stesso ms) |
| Fill su ordini arrivati incrociati | 9 |
| Opportunità `unknown_queue` (mai fill) | 9 |
| Cicli di riciclo BUY → SELL → BUY | 10 |
| Esposizione massima in ETH a mid | 997.8 USDT |
| Riserva USDT media / costo stock medio | 256.5 / 310.1 USDT |
| P&L realizzato (Accounting, fee incluse) | −6.846 USDT |
| Fee totali | 6.824 USDT |
| Non realizzato al mid finale 2540.975 | −0.332 USDT |
| Equity a mid | 1000 → 992.82, max drawdown 7.20 USDT |

Fee e costo medio sono già dentro il P&L e non vengono sottratti due volte. Il mark al mid **non** è un prezzo di
liquidazione. Al netto delle fee sintetiche (.001), il risultato lordo è circa −0.35 USDT su ~6800 USDT di turnover.

Con questi numeri, 6 minuti e la convenzione through dominante, non si può dire nulla su edge o redditività.

**Sensibilità post-hoc, non preregistrata.** Con le latenze originali del trial D1.4B-6 (40/70/30/60) l'esito è
identico: stessi fill, saldi ed equity, con arrivi ~30 ms più tardi. Domina la compensazione di clock (~2.4 s),
non la latenza base.

## 6. Invarianti verificati

| Verifica | Risultato |
|---|---|
| Test del package (`test_replay.py`) | 12/12, in due processi (seed 0 e 12345) |
| Traccia JSON e Markdown | Byte-identiche fra i due processi |
| Regressioni dei componenti riusati e test ER05-B | 1375 passed + 698 subtest |

Dettaglio in [LIMITATIONS_MATRIX.md](LIMITATIONS_MATRIX.md) e [VALIDATION.md](VALIDATION.md). In sintesi:

- **Causalità.**
  - Ogni evento ammesso era disponibile a D e dentro (frontiera precedente, target].
  - Il MarketState non cambia se si mutano i frame futuri.
  - Il tempo locale è strettamente crescente e la frontiera è contigua.
- **Fill.**
  - Solo nativi, ID unici, ciascuno dopo l'arrivo del proprio ordine.
  - Le opportunità `unknown_queue` non diventano mai fill. Un fill allo stesso ms ha sempre un trade distinto che
    attraversa il prezzo.
- **Contabilità.**
  - Cash, base e fee coincidono esattamente con un oracolo Fraction indipendente.
  - Il P&L realizzato differisce di 5e−25 (divisione Decimal del costo medio).
- **Capitale.**
  - Saldi mai negativi.
  - Riserve indipendenti uguali allo snapshot nativo a ogni ciclo.
  - Le ASK non superano mai lo stock posseduto.
- **Drain.** Nessun PLACE sotto kill e nessun ordine residuo.
- **Preservazione.** I 584 file dello snapshot ER04 (codice produttivo, test, documenti) sono identici byte per byte.
  Dopo ER04 sono stati aggiunti solo package di ricerca ER05. Le due modifiche utente preesistenti sono invariate.

## 7. Osservazioni di meccanismo emerse dai dati reali (non bug dimostrati)

1. **Il massimo di inventario non è un limite proiettato.** Il Quote Engine smette di proporre BID oltre `max_base_ratio`
   0.9, ma i BID già finanziati restano attivi finché il CANCEL non diventa effettivo. Con tre livelli e fill
   congiunti per trade-through la ratio arriva a ~1.0. Risk interviene dopo (DEGRADE, il livello configurato).
   - È il gap «limiti proiettati del batch» già indicato da ER05-A, ora osservato su dati reali.
   - È coerente con AGENTS.md: le riserve esistenti non rimuovono ordini già finanziati.
2. **La compensazione di clock ritarda ogni comando in Paper.** Con P = 1000 ms e larghezza Q0 ~0.4 s, PLACE e CANCEL
   agiscono ~0.19–0.24 s dopo la decisione e ~0.45 s dopo la pubblicazione del top usato. È il comportamento
   conservativo già progettato, non una scelta del replay.
   - Su ETH con spread di 1 tick e quote a 1–3 tick dal mid, molti ordini vengono attraversati o arrivano incrociati
     (6).
   - Conseguenza: churn elevato. Su 1984 azioni pianificate in 348 cicli ci sono 713 REPLACE; 64 CANCEL arrivano dopo
     un fill.
3. **Il dominio dei fill through è una convenzione Paper.** Un trade stampato oltre il nostro prezzo implica che un
   ordine realmente residente sarebbe stato eseguito prima. Questo vale solo se l'ordine fosse davvero lì, alla
   latenza assunta. Per gli ordini arrivati incrociati, un LIMIT_MAKER reale sarebbe stato rifiutato e un LIMIT
   sarebbe stato taker a un altro prezzo. Quei 9 fill sono marcati e non certificabili.

## 8. Cosa resta non identificabile

- **Esecuzione reale.**
  - FIFO reale, cancellazioni davanti e hidden liquidity: L2 aggregato a 100 ms, nessuna L3.
  - Risposta reale della venue (LIMIT_MAKER reject, impatto del nostro ordine, fee del conto).
- **Latenza.** La latenza operativa reale; il replay assume calcolo istantaneo alla decisione e feedback alla scadenza
  del budget.
- **Health.** Stream, reconciliation e clock-skew sono NOT_WIRED/RECORD_ONLY nel modello offline, mai un OK inventato.
  Il percorso timed di FreshSession (journal durevole, health nativa) non è eseguito.
- **Completezza del feed.** I trade pubblici non hanno un confronto indipendente WS/REST (B3: 0 verificati).
- **Economia.** Edge, significatività, regimi e redditività live. Una sola sessione di 6 minuti di un mercato scelto
  per scopi precedenti.

## 9. Prossimo passo prioritario

**Qualificare offline un limite proiettato di inventario e notional per il batch di ordini già finanziati**, cioè
inventario e ordini attivi più il fill completo dei BID/ASK in volo. Va fatto con test deterministici e riuso di questa
traccia come caso reale. La modifica eventuale a un componente frozen richiede autorizzazione esplicita e non è fatta
qui.

Solo dopo ha senso una cattura nativa più lunga (30–60 min, più sessioni) per ripetere ER05-C in modo descrittivo
comparabile.
