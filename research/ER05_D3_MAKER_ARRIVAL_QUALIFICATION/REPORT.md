# STARK — ER05-D3: riparazione della compatibilità frozen e qualificazione degli arrivi maker-only

**Esito in breve.**

- **Fase A, gate superato.** Le quattro regressioni frozen di ER05-D2 sono risolte, senza toccare i test. La guardia
  proiettata non ha più un opt-out pubblico: è sempre attiva negli entry point Paper, quindi anche in Simulation,
  FreshSession e Recovery. I programmi protetti D2 e le baseline C/D1 sono byte-identici. Suite completa: solo gli 8
  negativi storici, traceback invariati.
- **Fase B, implementata e qualificata.**
  - Il PaperExchange ha una modalità esplicita `MAKER_ONLY_REJECT_CROSSED`. All'arrivo valuta la passività contro il
    top fresco già noto e rifiuta l'ordine che prenderebbe liquidità, con un `ORDER_REJECTED` al tempo dell'ACK.
  - OMS, riserve, Accounting e Risk trattano il reject con i percorsi esistenti.
  - La modalità storica resta il default e riproduce le evidenze archiviate.
- **Replay ETHUSDT D1.4B-6 rieseguito per intero**, con guardia attiva e maker-only, a fee 0 e 0,001.
  - I 6 arrivi incrociati di D2 sono ora rifiutati; i 9 fill su quegli ordini non esistono più.
  - Il programma diverge dal ciclo 3 e attiva due volte `REJECT_BURST`.
  - Risultato: 83 fill invece di 91 e 8 ricicli invece di 10.
- **Decisione: `QUALIFIED_MAKER_ARRIVAL_IN_PAPER_MODEL / NOT_VENUE_CERTIFIED`.** Il modello non conta più come maker
  gli ordini che un post-only avrebbe rifiutato. Non certifica fill, coda o reject reali MEXC.

Nessun ordine reale, nessuna acquisizione, nessuna modifica a strategia mid/spread, bande, parametri, Quote Engine,
Pair Selector, OMS, Risk, Accounting o Recovery. Base: commit `389e8fc7`, branch `master`.

## 1. Fase A — quattro regressioni frozen

Dettagli in [PHASE_A_FROZEN_FIXES.md](PHASE_A_FROZEN_FIXES.md).

- **Causa comune.** L'opt-out `projected_inventory_guard` era nelle firme pubbliche di decision cycle e closed loop.
  Tre contratti frozen vietano proprio questo: l'ultimo parametro pubblico deve restare `health_inputs`, e il
  delegate supervisionato non deve offrire più argomenti del wrapper Recovery.
- **Correzione.**
  - Gli entry point pubblici riprendono la firma frozen e fissano la guardia a True.
  - L'implementazione privata richiede il flag senza default.
  - La riproduzione storica passa da un entry point esplicito e research-only, mai usato dai package operativi
    (verificato da test).
  - In questo modo la protezione non si può più disattivare, nemmeno involontariamente, dal percorso supervisionato.
- **A1.** Il percorso legacy senza Risk richiama il builder dello snapshot con i tre argomenti frozen. La tupla della
  guardia è una seconda lettura, che sostituisce la lettura del diff OMS: il conteggio resta quello pre-D2. È
  verificata esattamente contro lo snapshot prima di quote, ID, audit o Paper. Il percorso Risk mantiene la lettura
  unica.
- **Conflitto dichiarato.** Un test nuovo di D2 imponeva una sola lettura anche nel percorso legacy e verificava
  l'esistenza dell'opt-out. È incompatibile con i contratti frozen ed è l'unico test esistente adattato, documentato.

| Gate Fase A | Esito |
|---|---|
| Nessuna nuova regressione | 3449 test; 2 FAIL e 6 ERROR, tutti storici |
| Quattro FAIL D2 | Risolti |
| Invarianti della guardia | 15 test D2, 13 D1 e 6 di Fase A |
| Replay protetti D2 | Byte-identici (fee .001 e 0) |
| Baseline verificabile | `results/phaseA_tracked.patch` e `results/PHASE_A_STATE.sha256`; commit separato |

## 2. Fase B1 — audit della semantica di arrivo

Dettagli in [MAKER_ARRIVAL_AUDIT.md](MAKER_ARRIVAL_AUDIT.md).

- Il Paper storico mette in book ogni ordine all'arrivo. Se l'ordine incrocia il top fresco, la coda diventa UNKNOWN
  e l'ordine può essere riempito più tardi al proprio prezzo per trade-through.
- OMS e Paper non hanno tipo d'ordine né post-only.
- L'OMS sa già gestire `ORDER_REJECTED` (PENDING_NEW → REJECTED terminale, riserva liberata dal lifecycle). Il Risk
  osserva i reject (`REJECT_BURST`) e l'OMS applica un cooldown di 5 s sul lato.
- La forma reale del reject MEXC `LIMIT_MAKER` non è documentata nel repository e non viene inventata.

## 3. Fase B2 — implementazione minima

Diff in [CHANGE_SUMMARY.md](CHANGE_SUMMARY.md) e [results/PRODUCTION_DIFF.patch](results/PRODUCTION_DIFF.patch).

- **Modalità.** `PlaceArrivalPolicy.HISTORICAL_REST` (default, evidenze storiche) oppure `MAKER_ONLY_REJECT_CROSSED`.
  È passata esplicitamente al costruttore e registrata nell'header del replay.
- **Valutazione all'arrivo.** Si fa per ogni ordine, in entrambe le modalità, con i dati già elaborati al ms
  dell'arrivo (eventi di mercato dello stesso ms prima dell'arrivo).
  - `CROSSED`: top incrociato o toccato (locked), oppure livello opposto più recente del top con liquidità al nostro
    prezzo.
  - `UNVERIFIABLE`: top assente o scaduto, conflitto nello stesso ms, touch svuotato dopo il top. L'ordine resta in
    book come nel modello storico e l'incertezza viene registrata.
  - `PASSIVE`: tutti gli altri casi.
- **Reject.** L'ordine diventa REJECTED all'arrivo e non entra mai in book, coda o matching. Il report parte al tempo
  dell'ACK, senza identità exchange.
  - L'OMS lo applica come REJECTED e libera la riserva in quel momento.
  - L'Accounting non cambia.
  - Il Risk lo vede al ciclo successivo.
- **Invariato.** Matching dei RESTING, trade-through, coda, cancel race e latenze.

## 4. Fase B3 — test e replay completo

- **Test.** 18 test D3 deterministici (6 di Fase A e 12 maker-only), collegati anche al runner standard: 3467 test,
  nessun nuovo negativo. Elenco in [TEST_RESULTS.md](TEST_RESULTS.md).
- **Replay.** Stessi dati, frontiere, latenze, capitale, quote e Risk di ER05-C/D2. Guardia attiva, maker-only, tre
  livelli. Il reject entra nello stato del programma: nulla viene tolto da una tabella a posteriori. Ogni run
  riproduce prima D2 byte per byte.

| Misura | Fee 0: D2 | Fee 0: D3 | Fee .001: D2 | Fee .001: D3 |
|---|---:|---:|---:|---:|
| Arrivi PLACE / rifiutati | 205 / 0 | 200 / 6 | 208 / 0 | 201 / 6 |
| Fill (BID/ASK) | 91 (45/46) | 83 (46/37) | 91 (45/46) | 83 (46/37) |
| Fill su ordini arrivati incrociati | 9 | 0 | 9 | 0 |
| Fill THROUGH / AT_PRICE / ambigui | 88 / 1 / 2 | 78 / 3 / 2 | 88 / 1 / 2 | 78 / 3 / 2 |
| Turnover USDT | 6503,06 | 5834,87 | 6499,40 | 5830,11 |
| Cicli BUY→SELL→BUY | 10 | 8 | 10 | 8 |
| P&L realizzato | −0,3303 | −0,2766 | −6,4070 | −5,4270 |
| Non realizzato al mid finale | −0,0655 | −0,1438 | −0,4885 | −0,8237 |
| Fee pagate | 0 | 0 | 6,4994 | 5,8301 |
| Equity finale a mid | 999,6042 | 999,5796 | 993,1045 | 993,7493 |
| Max drawdown | 0,4552 | 0,5882 | 6,9271 | 6,3015 |
| ETH finali | 0,16646 | 0,26832 | 0,16646 | 0,26759 |
| Rapporto base realizzato massimo | 0,89999 | 0,89991 | 0,89999 | 0,89999 |
| Risk ALLOW / VETO / HARD_STOP | 338 / 0 / 10 | 336 / 2 / 10 | 338 / 0 / 10 | 336 / 2 / 10 |
| Cicli con intervento della guardia | 17 | 110 | 21 | 113 |
| Opportunità UNKNOWN | 9 | 8 | 9 | 8 |

Tabelle complete, con azioni OMS, comandi, esiti ordini, riserve e capitale, in
[results/fee_0/COMPARISON_TABLE.md](results/fee_0/COMPARISON_TABLE.md) e
[results/fee_0_001/COMPARISON_TABLE.md](results/fee_0_001/COMPARISON_TABLE.md). Arrivi e reject leggibili in
`results/fee_*/MAKER_ARRIVALS.md`.

**Cosa succede nel programma.**

- **Ciclo 3.** I tre BID decisi su un top a D arrivano dopo 10 ms con l'ask sceso a 2540,95, sotto il loro prezzo
  (2541,00–2541,02), e sono rifiutati. In D2 erano rimasti in book ed erano stati riempiti per trade-through al loro
  prezzo peggiore.
- **Ciclo 4.** Tre reject in 1000 ms: Risk `VETO_NEW_ORDERS (REJECT_BURST)`. Saldi e fill divergono da D2 dal ciclo
  3, comandi e Risk dal ciclo 4.
- **Ciclo 173.** Lo stesso accade sul lato ASK (2541,50–2541,52 contro un bid di 2541,66). I 6 fill ASK di D2 su
  quegli ordini spariscono e al ciclo 174 si ripete il veto, mentre i CANCEL procedono. Senza quelle vendite il
  programma tiene più ETH: la guardia lavora molto più spesso, con più DROP di BID, e il riciclo cala.
- **Cicli 44–45 (e 203–204 a fee 0).** BID ammessi esattamente al limite vengono poi spinti oltre (notional 900,05 o
  rapporto 0,90001) da un mark salito di circa 0,5 USDT. La guardia segnala `NON_PREVENTABLE_RESTING_EXPOSURE` e non
  aggiunge BID. Il rapporto realizzato non supera 0,9.
- **Saldi e controlli.** Nessun saldo negativo, nessuna violazione prevenibile, fill unici, Accounting uguale
  all'oracle indipendente.

**Lettura economica.**

- **Fee 0.** Equity maker-only più bassa di 0,025 USDT.
- **Fee 0,001.** Equity più alta di 0,645 USDT, soprattutto per 0,67 USDT di fee in meno su un turnover minore. A fine
  sessione resta più inventario a mark.
- **Limiti della lettura.** Una sola sessione di 6 minuti; 78 degli 83 fill restano trade-through, una convenzione
  Paper. Il segno della differenza non è informativo. Il risultato rilevante è di fedeltà: 9 fill che un post-only
  non avrebbe avuto non sono più contabilizzati.

## 5. Limiti e prossimo passo

Dettagli in [LIMITATIONS.md](LIMITATIONS.md).

- **Fedeltà ancora da qualificare.** Restano fuori: forma reale del reject MEXC, latenze reali, FIFO e hidden
  liquidity, matching trade-through dei RESTING validi, fee del conto, completezza del feed.
- **Modalità operative.** Recovery, FreshSession e Simulation restano in modalità storica. Il passaggio a maker-only
  richiede una decisione esplicita e la qualificazione della riconciliazione Recovery, che oggi segnalerebbe un ordine
  rifiutato presente nel Paper.

**Prossimo passo.** Qualificare a parte il matching degli ordini RESTING validi (convenzione trade-through) e
decidere se rendere maker-only la modalità dei percorsi operativi, dopo la qualificazione Recovery.
