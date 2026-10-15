# ER05-SIM-01 — Audit di coerenza del simulatore

**Stato: completato.** Esito preregistrato: **`REQUIRES_MODEL_CORRECTION`**.

È un audit retrospettivo, in sola lettura, dell'acquisizione E2A e delle run E3B-4 PRIMARY. Non è una validazione dell'esecuzione:
non esiste un ordine reale con cui confrontarsi. Nessun replay e nessuna modifica a PaperExchange, Market Data, OMS, Quote Engine,
Risk, Accounting, evidenze o strategia.

- Protocollo: [PROTOCOL.json](PROTOCOL.json), SHA256 `7af1e44e…db0c`, congelato prima dei risultati.
- Tabelle complete: [results/TABLES.md](results/TABLES.md).
- Valori macchina: [results/EVALUATION.json](results/EVALUATION.json) e `results/runs/*/SIM.json`.
- Righe per print, fill e arrivo: i CSV in `results/runs/*/`.

Tutti i tempi usati qui (esecuzione dei trade, pubblicazione dei trade, pubblicazione di depth e ticker) sono nel dominio exchange.
Le loro differenze sono quindi identificate senza alcuno scenario di clock. Non lo è il tempo di esecuzione della depth, che il feed
non fornisce (contratto E3B-2).

## Sintesi

| Audit | Verdetto | Cosa lo determina |
|---|---|---|
| A — Allineamento book/trade | **MATERIAL** (APR, PAID, ETH) | Una quota grande di print avviene a prezzi che il book pubblicato non mostrava: ETH 55%, APR 42%, PAID 27% |
| B — Impatto dei nostri ordini | **MATERIAL** (tutti), non fa scattare correzioni per regola | Nei mercati piccoli i nostri ordini valgono 4–44 volte il touch e assorbono quasi sempre l'intero print |
| C — Completezza | trasporto **PASS**, contenuto **MATERIAL** (ETH) | Il 16% dei print ETH su un livello esistente non produce alcun aggiornamento di depth entro 2 s |
| D — Reject maker | **MINOR**, ma il test di coerenza tra sorgenti non discrimina | Top owned e top ticker non sono mai in disaccordo, quindi non sono sorgenti indipendenti |

Il motore non ha errori di implementazione (EXE-01). Il **book che riceve è però una fotografia pubblicata a batch di circa 100 ms**,
in ritardo rispetto ai trade, e su ETH con una coda lunga. Le parti di Paper che leggono quel book sono quindi meno affidabili di
quanto assunto finora:
- l'incrocio all'arrivo (reject maker);
- il livello considerato vuoto dentro lo spread;
- la conoscenza della coda;
- il rilevamento degli incroci passivi;
- il mid di riferimento.

Il meccanismo trade-through invece non usa il book, ma solo il prezzo del print contro il nostro, e resta robusto.

## A — Allineamento book/trade

Per ogni print ho confrontato il prezzo con il top che Paper possedeva in quell'istante: l'ultimo pubblicato prima del trade, perché
nello stesso millisecondo i trade sono elaborati prima di book e top.

| Mercato | Print | Al touch | Oltre il touch (sweep) | Dentro lo spread | Al touch opposto o oltre |
|---|---:|---:|---:|---:|---:|
| APR | 847 | 30% | 29% | 40% | 1,4% |
| PAID | 718 | 43% | 30% | 26% | 0,4% |
| SMART | 3625 | 48% | 50% | 1,4% | 0,3% |
| ETH | 18307 | 41% | 4% | 21% | **33,5%** |

Come leggere le classi:
- **Al touch opposto o oltre** (per esempio una vendita al prezzo dell'ask pubblicato) è possibile solo se il book pubblicato è
  vecchio.
- **Dentro lo spread** vuol dire che c'era liquidità che il book non mostrava: comparsa ed eseguita dentro lo stesso batch, oppure
  nascosta.

Ritardo con cui la depth riflette il trade al suo livello (pubblicazione dell'aggiornamento meno esecuzione, ms):

| Mercato | p10 | Mediana | p90 | Max | Intervallo di pubblicazione della depth (mediana) |
|---|---:|---:|---:|---:|---:|
| APR | 14 | 57 | 90 | 104 | 100 |
| PAID | 12 | 48 | 94 | 113 | 100 |
| SMART | 13 | 54 | 92 | 105 | 100 |
| ETH | 31 | 97 | **1097** | 1998 | 100 |

Il ritardo mediano resta sotto la soglia preregistrata di 150 ms ovunque. Il verdetto MATERIAL viene dalla seconda condizione, cioè
i print incoerenti con il top.

**Cosa implica per il simulatore.**

- **Reject maker.** Paper decide se un arrivo incrocia usando un top che può essere vecchio di un batch (ETH: fino a oltre 1 s nel
  10% dei casi). Ne seguono rifiuti spuri o mancati.
- **Livello vuoto dentro lo spread.** Paper considera vuoto, e quindi con coda zero, un prezzo strettamente dentro lo spread
  pubblicato. I print dentro lo spread (40% su APR) dimostrano che lì c'era spesso liquidità invisibile.
- **Coda e incroci passivi.** Sono calcolati sullo stesso book in ritardo.
- **Mid di riferimento.** Il mid usato per i markout (owned top) segue i trade con circa 100 ms di ritardo. La somma B+C di EXE-01
  non cambia, ma la loro ripartizione sì: B risulta meno negativo e C più negativo del vero.
- **Non toccati.** L'esistenza e il prezzo dei fill trade-through (print contro nostro prezzo) e la contabilità.

## B — Impatto dei nostri ordini

| Mercato | Fill | Fill che assorbono l'intero print | Ordine ÷ quantità al touch (mediana) | Notional in sweep che la nostra presenza avrebbe accorciato | Spostamento medio della fine sweep | Limite statico della distorsione di C |
|---|---:|---:|---:|---:|---:|---:|
| APR | 55 | 78% | 4,1 | 60% | 36 bps | +4,38 USDT |
| PAID | 42 | 79% | 44 | 90% | 28 bps | +2,61 USDT |
| SMART | 169 | 87% | 31 | 64% | 15 bps | +1,36 USDT |
| ETH | 1686 | 33% | 0,03 | 34% | 0,26 bps | +2,32 USDT |

Paper non ha impatto di mercato: dopo un nostro fill i prezzi restano quelli storici. Se però il nostro ordine assorbe il volume del
taker, lo sweep si ferma prima e il prezzo scende meno. Nei mercati piccoli siamo più grandi di tutto il touch, quindi:
- **il movimento dopo il fill (C) è sistematicamente troppo avverso**. È un bias pessimista;
- il limite statico (ricalcolo della fine dello sweep, senza risimulare il percorso) vale fino a +4,4 USDT su APR.

**Bilancio dei bias noti.** Va confrontato con il bias ottimista degli incroci passivi senza print misurato in EXE-01 (−0,3 / −3,0 /
−17,0 / −3,2 USDT):

- **APR, PAID, SMART.** I due bias hanno grandezze paragonabili al P&L (−25,4 / −19,1 / −4,0). L'economia simulata di questi mercati
  non è affidabile oltre qualche USDT, in nessuna delle due direzioni.
- **ETH.** I bias valgono circa ±3 USDT contro −16,4. La conclusione negativa su ETH regge.

## C — Completezza

- **Trasporto: PASS.** Cattura COMPLETE, nessun recupero o breaker, zero eventi persi o rifiutati. I canali depth e ticker non sono
  rimasti senza dati al più per circa 10 s (depth APR; ticker ≤ 0,4 s ovunque).
- **Contenuto: MATERIAL su ETH.**
  - Il 16% dei print su un livello esistente non ha alcun aggiornamento di depth entro 2 s.
  - Altri 2009 print hanno un aggiornamento non in diminuzione.
  - Sugli altri mercati la regola resta NOT_EVALUABLE, perché zero print sono senza aggiornamento.
- **Interpretazione più probabile: compensazione nel batch.** Su ETH i market maker ricaricano subito il livello. Se nel batch la
  variazione netta è zero, il flusso a differenze non invia nulla. Non dimostra trade mancanti; la cattura stessa dichiara la
  completezza del feed NOT_QUALIFIED.
- **Gestione in Paper.** La coda davanti a noi è consumata dai trade e limitata dalla depth, quindi questo schema è gestito in modo
  coerente. Il problema è che su ETH la depth non può verificare i singoli trade, e la sua coda di ritardo (p90 1,1 s) rende il book
  di Paper vecchio di oltre un secondo nei momenti più attivi.
- **Mercati sottili.** Lo stato `STALE` dei trade nei log di salute indica solo assenza di scambi. Nessun audit sui dati E2A può
  distinguere "nessun trade" da "trade mancante".

## D — Coerenza dei reject maker

- **D1 non discrimina.** Paper usa quasi sempre il top owned (ETH 7781 arrivi su 7958). Il top ticker dà sempre lo stesso esito di
  incrocio (disaccordo 0% in tutti i mercati). Le due sorgenti sono pubblicate allo stesso ritmo e allineate: lo zero non dimostra
  che i reject siano corretti, solo che una seconda sorgente E2A non li smentisce.
- **Fill entro 100 ms dall'arrivo** ("pick-off" immediati): APR 9 fill, −4,2 USDT (16,5% del |P&L|, sotto la soglia del 25%);
  altrove ≤ 1%.
- La vera domanda, se l'incrocio all'arrivo sia giudicato su un book troppo vecchio, ricade nell'audit A.

## Cosa non è stato toccato e cosa resta inosservabile

- **Tempi non osservabili.** Tempo di esecuzione della depth, posizione reale in coda, liquidità nascosta, reazione degli altri
  partecipanti ai nostri ordini (impatto vero).
- **Completezza dei trade sui mercati sottili.** Non verificabile.
- **Nessuna modifica.** Motore, dati e strategia non sono stati modificati; nessuna correzione è stata applicata.

## Correzioni proposte (compito separato, da autorizzare)

In ordine di rapporto tra informazione e costo:

1. **SIM-02, sensibilità all'allineamento temporale del book. Nessuna modifica al motore.**
   - Rieseguire lo strumento open-loop di EXE-01 (PaperExchange non modificata, comandi registrati) su una copia del catalogo in cui
     gli eventi di depth e top sono anticipati del ritardo misurato (per esempio 50 e 100 ms; ETH anche al p90).
   - Misurare quanto cambiano reject, fill, incroci passivi e livelli "vuoti" rispetto all'originale.
   - Costo: minuti per APR, PAID e SMART, circa 30 min per ETH.
   - Esito utile in ogni caso: se i risultati cambiano poco, il ritardo del book è un bias documentato; se cambiano molto, serve una
     correzione di Paper.
2. **Correzione mirata di Paper**, solo se SIM-02 la giustifica. Candidati, ognuno con test e default invariato:
   - prezzo dentro lo spread trattato come coda sconosciuta e non vuota quando il batch è recente;
   - verifica maker all'arrivo che tenga conto dell'età del top;
   - regola di fill per gli incroci passivi senza print, il bias ottimista più grande noto (EXE-01).
3. **Impatto.** Nessuna correzione possibile con E2A: richiederebbe un modello di impatto non calibrabile. Resta un bias
   documentato. Le conclusioni economiche sui mercati sottili vanno date con una banda di ±qualche USDT.

**Ordine rispetto a NEW-INDEPENDENT-CAPTURE (RCA-01).** Conviene fare SIM-02 prima di analizzare nuove catture con le stesse
pipeline. Altrimenti i nuovi dati erediterebbero gli stessi bias di book e di impatto.

## Limiti

- Una sola acquisizione di due ore, quattro mercati. Le soglie sono preregistrate ma arbitrarie: sono documentate nel protocollo e
  non sono state cambiate.
- Il controllo D1 si è rivelato non informativo per costruzione dei dati: lo dichiaro come limite del disegno, non come prova di
  correttezza.
- I conteggi di A includono tutti i print del catalogo fino alla fine della run, anche quelli prima della prima decisione.
