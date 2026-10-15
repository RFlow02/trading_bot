# ER05-SIM-02 — Allineamento del book, print `X0` e affidabilità del simulatore

**Stato: completato.** La sintesi operativa è in [RELIABILITY.md](RELIABILITY.md).

Lavoro retrospettivo sull'unica acquisizione E2A. Nessun ordine reale, nessuna modifica a PaperExchange, catalogo, runner E3B-4,
OMS, Quote Engine, Risk, Accounting, evidenze o strategia.

**Protocolli**

| Documento | SHA256 | Note |
|---|---|---|
| [PROTOCOL.json](PROTOCOL.json) | `8a47b906…5641` | |
| [Addenda 01](PROTOCOL_ADDENDUM.json) | `241b59d9…27e1` | scoperta dei print `X0` |
| [Addenda 02](PROTOCOL_ADDENDUM_02.json) | `0fbb287b…1ca8` | forchetta e test di priorità, scritta dopo la tua domanda sul rischio di eliminare selettivamente il flusso in perdita |

## Sintesi

1. **Il ritardo del book non è il problema.**
   - Spostare depth e top di 25–300 ms in avanti peggiora la coerenza con i trade in tutti i mercati, e lo stesso vale per lo
     spostamento all'indietro (prova esplorativa).
   - Il tempo di pubblicazione originale è già il miglior allineamento disponibile.
   - Verdetto preregistrato: `ADOPT_ALIGNED_BOOK_AS_RESEARCH_DEFAULT`, ma con Δ* = 0 ovunque, quindi in pratica **nessun
     cambiamento**.
   - Il verdetto viene da SMART a Δ = 100 ms, uno spostamento sbagliato (72% di print incoerenti) che cambia molto i fill: misura
     quanto il simulatore è sensibile a un book disallineato, non una correzione.
2. **La vera incoerenza ha un'altra origine: i print `X0`.**
   - Sono print nativi MEXC con ID d'ordine consecutivi (`…376X0_…377X0`).
   - Su ETH sono il 92,5% del notional; il loro lato è casuale rispetto al book; non consumano la liquidità visibile (11% contro 89%
     dei print standard).
   - Su APR e PAID sono il 10–16% dei print, tutti a prezzi senza alcun livello visibile; su SMART non esistono.
3. **Non è dimostrato che i print `X0` non avrebbero eseguito i nostri ordini.**
   - Un meccanismo plausibile (ordine piazzato e colpito dallo stesso operatore dentro lo stesso batch di 100 ms) passerebbe dal
     matching engine, e un nostro ordine migliore sarebbe stato eseguito per primo.
   - Il test di priorità di prezzo non decide per il 92% dei fill nati da `X0`.
   - Per questo l'esclusione **non** è adottata come default: è un estremo della forchetta.
4. **ETH perde a entrambi gli estremi della forchetta.** A ciclo chiuso:
   - con tutti i print: −16,41 USDT su 1686 fill;
   - senza `X0`: −6,13 USDT su 284 fill.

   Il markout a 5 s per fill è negativo con IC sotto zero in entrambi i casi (−1,38 e −1,78 bps). La conclusione "nessun edge su
   ETH" regge; la grandezza della perdita no.
5. **APR, PAID e SMART non cambiano** con l'esclusione degli `X0`, neanche a ciclo chiuso (stessi fill, stesso P&L al centesimo).
   Le loro perdite non dipendono da questo problema.

## 1. Curva di allineamento (preregistrata)

Quota di print al touch opposto o oltre, rispetto al top che Paper possiede, in funzione dell'anticipo Δ di depth e top:

| Mercato | Δ = 0 | 25 | 50 | 100 | 200 | 300 | Δ* |
|---|---:|---:|---:|---:|---:|---:|---|
| APR | 1,4% | 2,5% | 3,0% | 5,0% | 5,2% | 5,0% | 0 (bordo) |
| PAID | 0,4% | 7,5% | 8,9% | 11,1% | 11,4% | 10,9% | 0 (bordo) |
| SMART | 0,3% | 14,3% | 34,2% | 72,4% | 76,2% | 77,1% | 0 (bordo) |
| ETH | 33,5% | 33,7% | 34,3% | 38,7% | 41,7% | 43,2% | 0 (bordo) |

Lo spostamento all'indietro (esplorativo, da −300 a −10 ms) non migliora nessun mercato. Il ritardo di 50–100 ms misurato in SIM-01
è il tempo che la depth impiega a riflettere un trade, non uno sfasamento da correggere. Lo stato pubblicato prima del trade è la
miglior stima disponibile.

## 2. Sensibilità open-loop all'allineamento (preregistrata)

Stessi ordini registrati, PaperExchange non modificata, book anticipato di Δ:

| Mercato | Δ | Fill (orig. → variante) | Variazione dell'insieme di fill | Variazione degli stati maker | Markout 5 s (orig. → variante) | Comandi saltati | Verdetto (Δ = 100) |
|---|---:|---|---:|---:|---|---:|---|
| APR | 50 / 100 | 55 → 55 / 56 | 0% / 1,8% | 0,02% / 0,04% | −37,8 → −41,1 / −38,0 | 2 / 3 | ROBUST |
| PAID | 50 / 100 | 42 → 42 / 42 | 0% / 0% | 0% / 0% | −70,2 → −70,5 / −71,1 | 0 | ROBUST |
| SMART | 50 / 100 | 169 → 168 / 237 | 4,1% / 52% | 0% / 3,3% | −16,3 → −15,0 / −2,1 | 0 / 721 | SENSITIVE |
| ETH | 50 / 100 | 1686 → 1653 / 1655 | 8,8% / 9,3% | 2,0% / 2,0% | −1,38 → −1,38 / −1,38 | 179 / 179 | ROBUST |

**Comandi saltati.** In open-loop gli ordini sono quelli della run originale. Se la variante cambia lo stato di un ordine (rifiutato
invece che accettato, o ancora attivo quando arriva il rimpiazzo allo stesso prezzo), il comando registrato non vale più: viene
saltato e contato, mai inventato. Su SMART a Δ = 100 i comandi saltati sono 721: quel confronto è dominato da un book sbagliato e
da un open-loop che non può più seguire la storia originale.

## 3. I print `X0` (addenda 01)

Trovati analizzando i print ETH oltre il touch opposto: il 99,3% cade esattamente sul touch opposto, con spread di 1 tick e top
fresco (4 ms), e l'82% non diventa mai coerente. L'identificativo è il `tradeId` nativo del protobuf MEXC, non costruito da noi.

| Mercato | Print `X0` | Notional | Livello alla quantità del print consumato entro 300 ms (`X0` / standard) | Fill EXE-01 da `X0` |
|---|---:|---:|---|---|
| ETH | 15 942 su 18 307 | 92,5% | 11% / 89% | 1502 su 1686 (82 282 su 90 979 USDT) |
| APR | 232 su 847 | 10% | 0% (nessun livello visibile) / 71% | 0 |
| PAID | 163 su 718 | 16% | 0% (nessun livello visibile) / 89,5% | 0 |
| SMART | 0 | 0% | — / 98% | 0 |

**Cosa non sappiamo.**
- Il flusso pubblico non espone un flag di self-trade. Secondo la ricerca esterna che hai condiviso, quel flag esiste solo nel
  flusso privato e con STP in modalità NONE i self-trade passano dal matching engine; non l'ho verificato direttamente.
- Gli `X0` potrebbero essere self-trade, incroci interni o ordini piazzati e colpiti dentro lo stesso batch di 100 ms, mai
  pubblicati nella depth.
- In quest'ultimo caso un nostro ordine a prezzo migliore li avrebbe intercettati. **L'esclusione non è quindi una correzione
  dimostrata.**

## 4. Test di priorità di prezzo (addenda 02)

Domanda: per ogni nostro fill, il print che l'ha prodotto si è comportato come un ordine passato dal book? Se c'era liquidità
visibile di altri a un prezzo migliore e il print l'ha scavalcata, non avrebbe eseguito nemmeno noi.

| Mercato | Fill standard: plausibili / scavalcamento / indeterminati | Placebo (−2 s): liquidità migliore consumata comunque | Fill `X0`: plausibili / scavalcamento / indeterminati |
|---|---|---:|---|
| ETH | 175 / 3 / 6 | 27% (contro 95% reale) | 127 / 0 / **1375** |
| SMART | 167 / 0 / 2 | 22% (contro 99%) | — |
| PAID | 42 / 0 / 0 | 52% (contro 100%) | — |
| APR | 49 / 0 / 6 | 82% (contro 89%: poco discriminante) | — |

Il test funziona sui fill standard: li conferma plausibili, con un placebo nettamente più basso tranne che su APR. Sui fill `X0` non
può decidere: nel 92% dei casi il nostro ordine era già il miglior prezzo del book, non c'era niente da scavalcare.

Aritmetica statica sulla traccia fissa, solo descrittiva:

| ETH | USDT |
|---|---:|
| Tutti i fill | −16,41 |
| Solo fill standard | +3,58 |
| Fill plausibili | +4,34 |
| Fill `X0` indeterminati | −21,60 |

Il +3,58 **non** è un P&L: a ciclo chiuso, senza `X0`, ETH perde −6,13 (§5).

## 5. Ciclo chiuso: la forchetta

Replay E3B-4 PRIMARY identico (stesso agente, policy, Risk, OMS, Paper, timing, fee). Cambia solo il flusso venue: senza print
`X0`.

| Mercato | Estremo | Fill | P&L | Max DD | Markout 5 s (IC 95%) | Termini A / B / C / D (bps del turnover) |
|---|---|---:|---:|---:|---|---|
| ETH | tutti i print | 1686 | −16,41 | 16,8 | −1,38 [−1,67; −1,14] | +0,14 / −1,03 / −0,49 / −0,42 |
| ETH | senza `X0` | 284 | **−6,13** | 8,9 | **−1,78 [−2,24; −1,34]** | +0,10 / −0,53 / −1,36 / −3,66 |
| APR | entrambi | 55 | −25,44 | 59,1 | −37,8 [−49,4; −16,0] | identici |
| PAID | entrambi | 42 | −19,07 | 21,9 | −70,2 [−169,9; 25,6] | identici |
| SMART | entrambi | 169 | −3,95 | 6,6 | −16,3 [−34,3; 4,0] | identici |

Su ETH senza `X0`:
- i fill con informazione fresca hanno markout −2,76 [−3,60; −1,77] bps;
- le condizioni migliori di RCA-01 contano solo 14 fill, non inferenziali.

La selezione avversa resta, anzi peggiora per fill. Una parte delle conclusioni precedenti va quindi riletta:

| Conclusione | Stato dopo SIM-02 |
|---|---|
| Segno negativo di ETH | **Confermato** a entrambi gli estremi |
| Grandezza della perdita di ETH (−16,41 USDT, −1,80 bps) e la sua scomposizione (B dominante) | **Valgono solo con tutti i print**. Senza `X0` domina la detenzione D (−3,66 bps) e il gap sale a 5,44 bps su un turnover 8 volte più piccolo |
| EXE-01 H6 e RCA-01 H2/H6 su ETH | Il segno del markout regge in entrambi gli estremi; i valori puntuali sono condizionati al flusso con `X0` |
| Conclusioni su APR, PAID e SMART | Invariate |

I risultati storici non sono stati riscritti: questa tabella li annota.

## 6. Cosa resta di reale incertezza

Le bande di ogni grandezza sono nella scheda [RELIABILITY.md](RELIABILITY.md). In breve:
- **ETH.** L'economia resta non identificata tra i due estremi `X0`.
- **SMART.** Il segno non è affidabile: i bias statici noti superano il P&L.
- **Mercati sottili.** Impatto e incroci senza print sono bias di segno opposto e di grandezza comparabile al P&L.
- **Timing.** Tutto ciò che dipende dall'ancoraggio del clock resta scenario.

## 7. Raccomandazione

1. **Nessuna correzione di allineamento** del book: il tempo di pubblicazione resta il default.
2. **Forchetta `X0` obbligatoria** per ogni risultato che coinvolge ETH o mercati con print `X0`. Il flusso riallineabile e filtrabile
   (`aligned_catalog_events`, default invariato) e il runner a ciclo chiuso sono pronti per farlo.
3. **Prossimo passo con più informazione: una cattura con seconda sorgente di trade.** Un flusso non aggregato o i trade REST, in
   parallelo e per la stessa finestra, sono l'unico modo, senza ordini reali, per capire cosa siano gli `X0`. Si combina con
   NEW-INDEPENDENT-CAPTURE di RCA-01: più sessioni e regimi, stessa pipeline.
4. **Incroci passivi senza print.** Una regola di fill per questi ordini, opzionale in Paper con default invariato, toglierebbe il
   bias ottimista più grande ancora presente (fino a −17 USDT su SMART). Cambia la semantica di matching, quindi va autorizzata a
   parte.

Nessuna conclusione autorizza il trading reale.

## 8. Deviazioni e limiti

- **Addenda 01.** Scritta dopo una scoperta non pianificata e dopo aver visto la scomposizione del P&L dei fill per tipo di print.
  La sua regola di adozione è stata ritirata dall'addenda 02 per questo motivo.
- **Open-loop.** Gestire i comandi non più validi (saltati e contati) è stato necessario dopo i primi tentativi falliti; tutte le run
  open-loop riportate usano lo stesso codice finale.
- **Regola preregistrata di allineamento.** Valuta Δ = 100 quando Δ* è al bordo, cioè uno spostamento che la curva mostra peggiore:
  il verdetto SENSITIVE di SMART va letto come sensibilità, non come motivo di adozione.
- **Una sola acquisizione di due ore.** Le run open-loop e a ciclo chiuso sono state eseguite una volta. Il runner a ciclo chiuso
  riproduce E3B-4 esattamente dove gli `X0` non contano.
