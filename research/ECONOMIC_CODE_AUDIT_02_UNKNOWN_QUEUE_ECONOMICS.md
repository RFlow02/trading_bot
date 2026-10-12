# Economic Code Audit 02 — Unknown Queue, Fill Censorship & Economic Model Validity

**Classificazione (regola pre-registrata): `NOT_IDENTIFIABLE`.** Il dettaglio per simbolo è più informativo dell'etichetta.

| Simbolo | Risultato |
| --- | --- |
| **ENA** | Negativo e robusto. In tutti gli scenari di fill delle opportunità ignote (0–100 %), markout dedup e risultato per decisione restano negativi con IC interamente sotto zero |
| **BNB** | Idem |
| **INJ** | **Non identificabile.** L'IC include lo zero già senza alcuna ipotesi (p = 0) e in tutti gli scenari: l'incertezza qui viene dalla scarsità di eventi più che dalla coda ignota |

L'esito complessivo viene dalla regola in ordine: non tutti e tre sono robusti e nessuno cambia conclusione fra scenari.

**Risposta alla domanda finale, per quanto identificabile:**

- **ENA e BNB.** La valutazione negativa della politica A dipende prevalentemente da un comportamento sfavorevole del mercato. Anche assumendo, in modo ottimistico, che ogni opportunità con coda ignota sia un fill senza nessuno davanti, si recupera solo il 19 % (ENA) e il 26 % (BNB) della perdita per decisione, e il segno non cambia.
- **INJ.** Lo stesso scenario estremo recupera il 67 %, ma il dato è già inconclusivo senza ipotesi.
- **I «limiti inferiore e superiore» proposti in Audit 01 non sono bound matematici.** Il markout non è monotono nella probabilità di fill: un fill ipotetico può cancellare un fill attraversato successivo, e il markout di un fill reale al prezzo non è identificabile. La terminologia va corretta in «scenari di sensitività».

**Scoperta principale.** Nel **100 %** dei casi di coda ignota della politica A, il livello al nostro prezzo è presente nei dati ma non cambia da più di 1 s, e nel 39–61 % dei casi da più di 5 s. **La coda non è ignota per mancanza d'informazione.** È ignota per la regola di freschezza per livello del PaperExchange (`max_book_age_ms` = 1.000), un parametro configurabile e mai calibrato. Con lo stream validato e continuo, un livello che non cambia ha una dimensione osservata. Una parte della censura è quindi **riducibile con dati già esistenti**, senza ipotesi sulla probabilità di fill.

Nessuna modifica al codice, nessuna acquisizione, nessun ordine, nessuna Paper. Report non committato.

## 1. Architettura e semantica della coda

Codice congelato `paper_execution/paper_files/paper_exchange.py`.

**Conoscenza all'arrivo** (`_level_knowledge`, `_fresh_level`, `_fresh_top_of_book`):

| Stato | Condizione | Effetto |
| --- | --- | --- |
| LEVEL | Esiste un `BookLevelUpdate` al nostro prezzo ricevuto da ≤ 1.000 ms | Coda davanti = quantità mostrata − scambiato da allora |
| EMPTY | Prezzo strettamente dentro uno spread fresco e non contraddetto | Coda = 0 |
| UNKNOWN | Tutto il resto, compreso un livello esistente ma non aggiornato da più di 1.000 ms, o un top che incrocia | Coda non inizializzata |

Un top fresco in seguito può inizializzare la coda solo come EMPTY o se la quantità mostrata è 0 (`_sync_queues_with_top`, `_sync_queues_with_book`). Una dimensione positiva non ricostruisce una posizione FIFO ignota.

**Trade aggressivo** (`process_aggressive_trade`):

1. **Ordini nostri strettamente migliori del prezzo del trade** (`_select_crossed_orders`): la coda va a 0 e l'ordine è eseguito al **proprio** prezzo per il volume disponibile, **con qualunque coda** → TRADE_THROUGH.
2. **Ordine al prezzo del trade:**
   - con coda nota, il volume consuma prima la coda e poi l'ordine → AT_PRICE_KNOWN;
   - con coda ignota, solo `UnmodeledFillOpportunity(available_quantity = volume di mercato residuo)` → AT_PRICE_UNKNOWN.

**Quote Engine al touch:** con k = 1 il prezzo è esattamente il best bid o best ask (Audit 01, `test_c1`), il caso tipico di coda UNKNOWN. Il Quote Engine non ha né può avere informazioni di coda: per AGENTS.md è una policy pura, senza simulazione di coda.

**Event adapter (Paper V2).** I `BookLevelUpdate` vengono solo da depth `APPLIED`/`ACTIVE`, e il book ticker non è una sorgente. Nei controfattuali i livelli vengono dalle differenze fra snapshot entro 90 bps: **un livello che non cambia non genera aggiornamenti**, quindi invecchia oltre 1.000 ms anche con stream continuo.

## 2. Verifica dei finding di Audit 01

- **Gate 0:**
  - HEAD = origin = `a6cb508`; ccxt 4.5.78 = pin, 3 source pin;
  - hash ER02E 17+6+13 OK, Audit 01 6/6 OK;
  - test Audit 01 5/5 verdi;
  - `quantify01.json` e `quantify01b.json` **riprodotti identici**.
- **Collaudo della nuova simulazione:** `unk02.py` riesegue le politiche A e C con il motore congelato, conservando ora anche le opportunità non modellate. Riproduce **esattamente** le righe ER02E per ENA, BNB e INJ (A 17.874 / 17.922 / 17.898; C 16.978 / 13.528 / 17.680; 0 differenze in coda nota, coda davanti, quantità, fill e numero di opportunità).
- **F2 confermato,** con una correzione importante sui presunti bound (§3).

## 3. I «bound» di Audit 01: confutazione

Le sette domande del Gate 2, verificate con test deterministici e con i dati:

| # | Domanda | Risposta |
| --- | --- | --- |
| 1 | Tutte le opportunità possono essere eseguite insieme? | **No.** Dentro un ordine sono sequenziali e il residuo si esaurisce. Con p = 100 % ne vengono eseguite solo il 68–73 %; le altre arrivano dopo che l'ordine è già pieno |
| 2 | Il volume aggressivo basta? | La quantità registrata è il volume di **mercato** al nostro prezzo, non un fill possibile (`test_b1`: 7 contro un ordine da 2). Il fill ipotetico ≤ min(volume, residuo) è fisicamente coerente **solo** assumendo nessuna coda davanti, quindi è ottimistico |
| 3 | Più ordini controfattuali competono per lo stesso trade? | **Sì.** Ogni trade compare in media in 14,6 (ENA), 21,2 (BNB) e 19,2 (INJ) ordini sovrapposti. Ammissibile solo nella semantica «un ordine per decisione», non come programma |
| 4 | L'ordine può essere già cancellato? | **No:** il motore registra opportunità solo per ordini attivi (`test_b2`), né dopo un fill completo (`test_b3`) |
| 5 | Il residuo basta? | Imposto in ordine cronologico, e i fill modellati successivi si riducono (`test_b3`). Effetto misurato: con p = 100 % spariscono **18 / 208 / 148 fill attraversati** (ENA / BNB / INJ) |
| 6 | Il timing permette il fill? | Le opportunità cadono fra arrivo e cancel effettivo, da 260–415 ms (p10) a 3,8–4,1 s (p90) dopo l'arrivo |
| 7 | Il markout delle opportunità è identificabile? | **Solo come markout del trade** (osservazione di mercato). Il markout **condizionato all'essere eseguiti** non lo è: un fill al prezzo avviene quando la coda davanti si esaurisce, cioè quando il livello si svuota, il momento più tipico di selezione avversa |

**Le conseguenze per la terminologia di Audit 01:**

- **p = 0 non è un limite inferiore.** Il markout dei fill reali al prezzo potrebbe essere peggiore di quello del trade osservato, e l'interazione con i fill attraversati cambia la composizione.
- **p = 100 % non è un limite superiore.** Se le opportunità hanno markout negativo, aggiungerle peggiora la media. Su ENA il markout di mercato delle opportunità è −1,85 [−5,15; +0,29], e la media dedup non è monotona in p (−1,88, −1,80, −1,74, −1,73, −1,79); lo stesso su INJ.
- **Terminologia corretta:** scenari di sensitività ipotetici, non bound. Audit 01 va letto con questa correzione.

## 4. Test riproducibili

`stark_evidence/code_audit_02/test_audit02.py` più `code_audit_01/test_audit01.py`, sul codice congelato: **9/9 verdi**.

| Test | Verifica |
| --- | --- |
| `test_b1_opportunity_records_full_market_volume_not_a_feasible_fill` | L'opportunità registra il volume di mercato, non un fill possibile |
| `test_b2_no_opportunity_after_cancel_effective` | Nessuna opportunità dopo il cancel |
| `test_b3_through_fill_after_opportunity_uses_the_full_remaining_quantity` | Interazione: il fill attraversato successivo prende tutto il residuo; nessuna opportunità dopo il fill completo |
| `test_b4_known_queue_at_price_fill_consumes_queue_first` | Con coda nota il volume consuma prima la coda |
| Audit 01: `test_a1`, `a2`, `d1`, `c1`, `c2` | F1, assenza di controllo self-cross nel motore, F2, politica effettiva, guardia sulle quote bloccate |

**Script e protocollo:**

- protocollo e script congelati prima degli scenari: `PROTOCOL.md` `0cfbef6c…`, `unk02.py` `c4abdccec…`;
- diagnostica `diag_age02.py`;
- hash in `pre_run.sha256` e `outputs.sha256` (19 file).

## 5. Sensitività su UNKNOWN (politica A, MAKER_VALID, Q0, ER02E)

p = probabilità **ipotetica** che un'opportunità UNKNOWN sia un fill. Selezione deterministica annidata, vincoli di quantità e residuo, nessuna coda davanti nel fill ipotetico.

**Quota di righe con fill e risultato per decisione** (bps dell'ordine da 20 USDT), con IC95:

| p | ENA: righe con fill / per decisione | BNB: righe con fill / per decisione | INJ: righe con fill / per decisione |
| --- | --- | --- | --- |
| 0 | 10,8 % / −0,228 [−0,376; −0,100] | 10,0 % / −0,071 [−0,094; −0,048] | 9,4 % / −0,039 [−0,187; +0,115] |
| 0,10 | 11,2 % / −0,226 | 11,8 % / −0,069 | 9,8 % / −0,040 |
| 0,25 | 11,7 % / −0,213 | 14,1 % / −0,064 | 10,2 % / −0,035 |
| 0,50 | 12,3 % / −0,203 | 16,9 % / −0,060 | 10,8 % / −0,028 |
| 1,00 | 13,1 % / −0,184 [−0,304; −0,084] | 21,0 % / −0,053 [−0,078; −0,027] | 11,8 % / −0,013 [−0,168; +0,148] |
| Δ appaiato (1,00 − 0) | +0,044 [−0,003; +0,109], **19 %** | +0,018 [+0,004; +0,034], **26 %** | +0,027 [+0,000; +0,059], **67 %** |

**Markout dedup 5 s** (eventi distinti), IC95:

| p | ENA | BNB | INJ |
| --- | --- | --- | --- |
| 0 | −1,88 [−2,99; −0,66] (365 ev.) | −0,67 [−0,92; −0,41] (435) | −0,99 [−3,01; +0,90] (302) |
| 0,25 | −1,74 [−2,79; −0,64] | −0,49 [−0,69; −0,28] | −0,98 [−2,89; +0,86] |
| 1,00 | −1,79 [−2,84; −0,64] (403) | −0,51 [−0,71; −0,29] (571) | −1,03 [−3,04; +0,87] (343) |

**Programma non sovrapposto** (una decisione ogni 5 s per lato, senza inventario), markout dedup 5 s a p = 0 → p = 1:

- ENA −2,35 → −2,18 (per decisione −0,245 → −0,214);
- BNB −1,05 → −0,49 (−0,070 → −0,053);
- INJ −0,51 → −0,54 (−0,026 → +0,0003, cioè ≈ 0).

**Ammissibilità:**

- **Per decisione** (un solo ordine nel mercato): ammissibile per ogni p, ma ottimistica nella coda (nessuno davanti).
- **La griglia di 200 ms come programma: non ammissibile** per nessun p. Il nozionale per minuto della griglia è 24–26 volte quello del programma non sovrapposto (ENA 1.203 contro 46 USDT/min a p = 0).
- **Programma non sovrapposto:** ammissibile come diagnostica, ma senza inventario né capitale.

**Nessuno scenario è un P&L realizzabile.**

## 6. Risultati per classe (Gate 1; p = 0, MAKER_VALID)

| | Classe | Ordini | Eventi distinti (record per evento) | Arrivo → trade p50 | Coda nota all'arrivo | Markout 1 s [IC95] | Markout 5 s [IC95] |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ENA | AT_PRICE_KNOWN | 745 | 133 (6,4) | 2,5 s | 45 % | −0,49 [−1,24; +0,12] | −0,75 [−2,27; +0,41] |
| | AT_PRICE_UNKNOWN (mercato) | 675 | 72 (14,6) | 1,6 s | 0 % | −1,42 [−2,79; −0,35] | −1,85 [−5,15; +0,29] |
| | TRADE_THROUGH | 1.285 | 232 (7,5) | 2,5 s | 38 % | −2,81 [−4,41; −1,40] | **−2,52 [−3,88; −1,07]** |
| BNB | AT_PRICE_KNOWN | 531 | 119 (6,0) | 2,5 s | 47 % | +0,11 [−0,01; +0,22] | −0,04 [−0,31; +0,24] |
| | AT_PRICE_UNKNOWN (mercato) | 2.284 | 175 (21,2) | 2,2 s | 0 % | +0,06 [−0,06; +0,18] | −0,03 [−0,28; +0,19] |
| | TRADE_THROUGH | 1.388 | 316 (8,2) | 2,7 s | 40 % | −0,80 [−1,03; −0,58] | **−0,91 [−1,20; −0,61]** |
| INJ | AT_PRICE_KNOWN | 833 | 128 (8,1) | 2,2 s | 62 % | +1,40 [+0,45; +2,45] | +0,85 [−0,92; +2,58] |
| | AT_PRICE_UNKNOWN (mercato) | 696 | 57 (19,2) | 2,0 s | 0 % | +0,23 [−1,09; +1,71] | +0,13 [−1,31; +1,91] |
| | TRADE_THROUGH | 910 | 174 (8,3) | 2,5 s | 51 % | −3,00 [−5,40; −0,68] | **−2,34 [−4,59; −0,09]** |

- **Stato del book all'arrivo:** quasi tutte le opportunità UNKNOWN sono ordini AT_TOUCH (98–99 %); i fill attraversati comprendono anche ordini INSIDE e BEHIND.
- **Transizioni:** fra gli ordini con almeno un'opportunità, il 24 % (ENA), il 9 % (BNB) e il 33 % (INJ) riceve **dopo** un fill attraversato. Il mercato ha toccato il nostro prezzo e poi l'ha superato: se il fill al prezzo fosse avvenuto, il markout sarebbe stato comunque quello di un livello poi sfondato.
- **Cosa è cosa:** AT_PRICE_UNKNOWN è un'osservazione di mercato, non un'esecuzione; AT_PRICE_KNOWN e TRADE_THROUGH sono esecuzioni simulate. Nessuna delle tre è un fill reale identificato.

## 7. Fill, evento, decisione e capitale

- **Per fill:** conta 6–21 volte lo stesso trade (ordini sovrapposti). Con p = 1 migliora molto (BNB −0,99 → −0,45) perché aggiunge eventi a molteplicità alta: **è un effetto di frequenza, non di qualità.**
- **Per evento (dedup):** quasi invariato al variare di p (ENA −1,88 → −1,79; BNB −0,67 → −0,51; INJ −0,99 → −1,03). Le opportunità sono **pochi eventi distinti** (72 / 175 / 57) ripetuti su molti ordini.
- **Per decisione:** è l'unità che incorpora frequenza e qualità. Migliora del 19–67 % con p = 1, senza cambiare segno.
- **Per capitale:** il programma non sovrapposto resta negativo su ENA e BNB; su INJ passa da −0,026 a ≈ 0 senza diventare distinguibile da zero. Senza inventario né capitale vincolato non si può parlare di P&L.

## 8. Ipotesi del Gate 5 ed errori confermati

| Ipotesi | ENA | BNB | INJ | Esito |
| --- | --- | --- | --- | --- |
| **H1** la censura altera materialmente A (Δ ≥ 50 % con IC ≠ 0, o cambia la conclusione dell'IC) | No (19 %, IC include 0) | No (26 %) | **Sì** (67 %, IC [+0,000; +0,059], al limite) | Solo INJ, che è comunque inconclusivo |
| **H2** fill attraversati peggiori dei fill al prezzo (AT_PRICE_KNOWN) | −1,77 [−3,16; +0,02], nominalmente no | **−0,86 [−1,21; −0,55]** | **−3,19 [−4,78; −1,56]** | Sì su BNB e INJ, al limite su ENA |
| **H3** più fill non garantisce di meglio per decisione | Sì | No (migliora, IC > 0) | No | Misto: con fill ipotetici al prezzo la decisione migliora un po', ma mai abbastanza da cambiare segno |
| **H4** ordini indipendenti sovrastimano le opportunità monetizzabili | Sì | Sì | Sì | **Confermata:** 15–21 record per trade; griglia 24–26 volte il programma |
| **H5** A richiede una valutazione diversa da C | Sì (sensitività relativa A 0,19 contro C 0,0002) | No (0,26 contro 0,065, rapporto 4 < 5) | Sì (0,67 contro 0,034) | Prevalente: C quasi immune alla censura, A no |

**Errori confermati:**

- **Logico** (nostro, Audit 01): «limite inferiore / superiore» era sbagliato, sono scenari non monotoni. Corretto qui.
- **Di misura** (già noto, riconfermato): la media per fill dei controfattuali sovrappesa i trade che colpiscono molti ordini sovrapposti.
- **Nessun nuovo difetto di codice.** Il comportamento del motore è coerente con la sua specifica; la distorsione nasce dalla combinazione di regole prudenti (F2) e dalla regola di freschezza per livello (§9).

## 9. Implicazioni per Quote Engine e PaperExchange

| Tema | Classe |
| --- | --- |
| Censura UNKNOWN (fill attraversati sì, fill al prezzo no) | Discrepanza di fedeltà (F2), riprodotta |
| **Coda UNKNOWN causata dalla freschezza per livello**: 100 % dei casi A, ultimo aggiornamento del livello > 1 s (39–61 % > 5 s) | **Parametro configurabile non calibrato** (`max_book_age_ms` = 1.000 nel costruttore del PaperExchange; finestra eventi `WINDOW_BEFORE_MS` = 1.500 nei controfattuali) |
| Fill ipotetico senza coda davanti; markout del trade = markout del fill | Assunzioni economiche, non verificate |
| Posizione FIFO reale, cancellazioni davanti a noi, iceberg | Limiti di osservabilità |
| Post-only / rifiuto degli incroci (F1); modello di coda per livelli invariati | Funzionalità mancanti |
| Quote Engine: nessuna informazione di coda, per design | Corretto per AGENTS.md. L'unica leva esistente è k < 1, cioè prezzo dentro lo spread con coda EMPTY e nota, che è la politica C: anche quella negativa (ER02E–G). Non serve un nuovo algoritmo per evitare la coda UNKNOWN; serve misurarla meglio |
| Self-cross (H-2 di Audit 01) | Il motore lo accetta (`test_a2`). Va verificato con un **test d'integrazione separato** (due lati, salto di prezzo, REPLACE = cancel e poi place). Proposto come lavoro successivo, non svolto qui |

## 10. Limiti ancora non identificabili

- Markout condizionato al fill al prezzo con coda reale (svuotamento del livello).
- Probabilità reale di fill delle opportunità UNKNOWN: gli scenari p non sono calibrati.
- Posizione FIFO reale, cancellazioni davanti a noi e quantità nascoste.
- INJ: troppo pochi eventi (29 blocchi, IC ±2 bps) per qualunque conclusione su A.
- Una sola sessione di 30 minuti per tutti i simboli; inventario, capitale, fee effettive e costo d'uscita assenti.

## 11. Classificazione finale

| Regola (in ordine) | Esito |
| --- | --- |
| `NEGATIVE_ROBUST`: tutti e tre negativi con IC < 0 in tutti gli scenari | No: INJ include zero già a p = 0 |
| `MODEL_SENSITIVE`: per almeno un simbolo cambia segno o conclusione dell'IC fra scenari | No: nessun cambio, in nessun simbolo |
| `MODEL_BIAS_CONFIRMED`: distorsione riprodotta **con entità identificata** | No: l'entità dipende da p, non identificato |
| **`NOT_IDENTIFIABLE`** | **Sì, per regola** |

**Lettura:**

- **ENA e BNB:** individualmente `NEGATIVE_ROBUST` rispetto alla coda ignota.
- **INJ:** non identificabile.
- **Distorsione F2:** reale; vale al massimo il 19–67 % della perdita per decisione nello scenario più favorevole considerato. Su ENA e BNB non basta a cambiare la conclusione.

## 12. Un solo prossimo intervento consigliato

**Identificare la coda dei livelli invariati con i dati esistenti, invece di assumerla.**

- **Cosa:** rieseguire offline la politica A sulle catture ER02E con lo stesso motore congelato, cambiando **solo** due parametri esistenti e configurabili dei controfattuali (nessuna modifica a codice congelato):
  - `max_book_age_ms` del costruttore del PaperExchange;
  - la finestra di eventi caricata prima dell'arrivo.
- **Regola di continuità:** un livello resta «noto» finché lo stream è continuo e validato. ER02E ha verificato zero intervalli senza heartbeat e zero recovery. La coda davanti diventa allora quantità mostrata − scambiato dall'ultimo aggiornamento, quindi **identificata, non ipotizzata**, e prudente perché le cancellazioni davanti a noi non la riducono.
- **Protocollo da congelare prima:**
  - esito primario = quota di coda ancora UNKNOWN e markout per decisione e per evento con MAKER_VALID;
  - confronto appaiato con ER02E;
  - stessi IC.
- **Perché:** il 100 % delle code UNKNOWN di A ha un livello osservato ma vecchio. Questo trasforma la sensitività ipotetica di Audit 02 in una misura fondata sui dati.
- **Esiti:**
  - **se A resta negativa con code identificate,** la valutazione negativa è attribuibile al mercato e alla politica;
  - **se no,** è la regola di freschezza del simulatore a distorcere la valutazione, e la scelta del parametro andrebbe presa anche per la Paper V2, come decisione esplicita e separata.

Mi fermo qui.
