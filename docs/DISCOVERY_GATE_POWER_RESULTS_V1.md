# Discovery Gate D — risultati dello studio di potenza v1

Studio offline del 2026-10-08, `RFlow02/trading_bot`, branch `master`.
HEAD iniziale: `e19b7f43c012b56c3f975e13a11446b10ff07be5`; Python **3.14.7**.

## 1. Preregistrazione e verdetto

Protocollo: [DISCOVERY_GATE_POWER_PROTOCOL_V1.md](DISCOVERY_GATE_POWER_PROTOCOL_V1.md),
commit **`9294c5abc3f9ebc70cfdfee829cf349fc30445ed`**, creato prima dell'implementazione e di qualsiasi
esecuzione della simulazione. Il protocollo è stato eseguito **senza modifiche**.
SHA-256 del documento congelato: `45c46606ee9d65b90b8ad046c988ec79b141c92c3b40cd610dd91c218e095a3b`.

**Verdetto:** D discrimina la quota incondizionata di movimenti negativi nelle
ipotesi preregistrate, ma non identifica da sola lo sbilanciamento dei segni
condizionato ai movimenti nonzero. La capacità discriminante dipende da z,
numerosità e dipendenza. S1 non attiva l'alert di sensibilità; S2 attiva
`TIE_DRIVEN_PERMISSIVENESS_AT_SENTINEL`. È indicata una **review metodologica**.
Questo risultato non autorizza una modifica automatica del Discovery Gate.

Non è misurazione empirica di MEXC, backtest, validazione Paper, stima del P&L
o dichiarazione di edge economico. Le etichette favorevole/nulla/sfavorevole
si riferiscono soltanto agli scenari sintetici di segno.

## 2. Esecuzione e contratto degli zeri

La griglia è q=0.35/0.40/0.45/0.50/0.55/0.60, z=0/0.10/0.30,
con n uniformi 10/30/60 e profilo eterogeneo 10/20/30/40. Ordine delle quattro
celle: **BID 1s; BID 5s; ASK 1s; ASK 5s**. Il floor 10 è quello della
configurazione congelata; queste numerosità non sono frequenze di mercato.

Sono state prodotte 216 righe: 72 analitiche indipendenti e 144 scenari MC,
ciascuno con esattamente 10000 repliche (totale 1440000). Seed globale
20261008; seed di scenario SHA-256 e `random.Random` locale come nel protocollo.
Nessun tuning, test post-hoc, ricerca di un risultato desiderato o replica aggiuntiva.

| Sorgente invariata e righe | Verifica della semantica |
| --- | --- |
| `pair_selection/selector_files/pair_metrics_updated.py:890–898` | Solo `value < 0` è negativo. Zero e -0.0 contano nel denominatore, non nel numeratore. Vuoto/None come intera sequenza produce None. La funzione non filtra da sola NaN/inf/None dentro la sequenza. |
| stesso file:17–23, 755–778, 841–870 | Prezzi mancanti/non finiti/non positivi o lato invalido producono None; il movimento è markout meno entry edge, disponibile solo se entrambi lo sono. |
| `research/research_files/quote_distance_fill_proxy.py:472–492` | Un futuro book assente, oltre 250 ms, non successivo al trade o con generazione/lineage incompatibile rende il movimento mancante. |
| stesso file:286–291, 463–469 | Le distribuzioni escludono None; risultati non finiti fanno fallire l'analisi, non vengono silenziosamente conteggiati come validi. |
| `research/research_files/quote_distance_fill_proxy_v2_r1.py:394–397, 452–456` | Denominatore ALL = len dei movimenti post-fill diversi da None per lato/orizzonte, inclusi gli zeri. Non è il conteggio totale dei fill. |
| `research/research_files/quote_distance_fill_proxy_v2_r2.py:541, 550–554, 411–428` | R2 usa ALL di R1 per il gate; anche le classi di evidenza conservano gli zeri e omettono None. |
| `research/research_files/discovery_gate.py:20, 24, 155–164` | Floor 10; soglia letta da GATE_CONFIG attualmente 0.50; il criterio D fallisce solo con rapporto > soglia. La parità passa. |

Il generatore produce tre esiti validi -1/0/+1, etichette di segno, non bps.
`p_neg=(1-z)*q`, `p_zero=z`, `p_pos=(1-z)*(1-q)`. La nulla è q=0.50:
con z=0.30, p_neg=0.35. Zero non è un guadagno: la sua inclusione nel
denominatore riduce meccanicamente il rapporto negativo.

## 3. Benchmark binomiale esatto

Per ogni cella i, K_i è binomiale con n_i e p_neg. La formula applicata è:

```
p_i = sum(comb(n_i,k) * p_neg**k * (1-p_neg)**(n_i-k)
          per k=0,...,n_i tale che k/n_i <= t)
t = discovery_gate.GATE_CONFIG["max_negative_post_fill_ratio"]
P(PASS_D | INDEPENDENT) = prodotto_i p_i
P(rifiuto_D) = 1 - P(PASS_D)
```

Con t attuale 0.50, k massimo è floor(n_i/2). Il simulatore legge la soglia
esistente e non contiene un cutoff indipendente hardcoded. La somma usa
aritmetica razionale dei parametri decimali, poi float di presentazione.
L'analisi è esatta in senso combinatorio, non una stima Monte Carlo.
Una review numerica indipendente con Decimal a 80 cifre ha verificato tutte
le marginali; i test verificano anche l'enumerazione trivalente per piccoli n.

Probabilità marginali esatte, con z=0 (tutti i numeri nelle tabelle sono **%**):

| q | n=10 | n=20 | n=30 | n=40 | n=60 |
| --- | --- | --- | --- | --- | --- |
| 0.35 | 90.51 | 94.68 | 96.99 | 98.27 | 99.41 |
| 0.40 | 83.38 | 87.25 | 90.29 | 92.56 | 95.55 |
| 0.45 | 73.84 | 75.07 | 76.91 | 78.70 | 81.83 |
| 0.50 | 62.30 | 58.81 | 57.22 | 56.27 | 55.13 |
| 0.55 | 49.56 | 40.86 | 35.52 | 31.56 | 25.76 |
| 0.60 | 36.69 | 24.47 | 17.54 | 12.98 | 7.46 |

## 4. Numerosità e quota di zeri

PASS congiunto esatto sotto indipendenza, z=0:

| q | 10/10/10/10 | 30/30/30/30 | 60/60/60/60 | 10/20/30/40 |
| --- | --- | --- | --- | --- |
| 0.35 | 67.10 | 88.50 | 97.66 | 81.68 |
| 0.40 | 48.32 | 66.47 | 83.36 | 60.80 |
| 0.45 | 29.73 | 34.99 | 44.83 | 33.55 |
| 0.50 | 15.07 | 10.72 | 9.24 | 11.80 |
| 0.55 | 6.03 | 1.59 | 0.44 | 2.27 |
| 0.60 | 1.81 | 0.09 | 0.00 | 0.20 |

Con q<0.50 e z=0, aumentare n migliora la separazione dalla soglia e riduce il
rifiuto dei favorevoli. Con q>0.50 e z=0 riduce il PASS. Alla nulla q=0.50,
una singola cella con n pari ha PASS superiore al 50% perché la parità è ammessa:
62.30% a n=10, 57.22% a n=30, 55.13% a n=60. Sotto indipendenza, il PASS
congiunto è rispettivamente 15.07%, 10.72%, 9.24%; il limite asintotico con
quattro celle è 6.25%, mentre la singola cella tende al 50%. I test coprono
anche n dispari, per cui sotto simmetria senza zeri il PASS marginale è 50%.

Non esiste un unico tasso di rifiuto per la categoria favorevole: per esempio,
nel profilo eterogeneo senza zeri, q=0.35 dà 18.32% di rifiuto indipendente,
q=0.40 dà 39.20%. I profili uniformi non sono sostituti del profilo eterogeneo.

Effetto di z alla nulla q=0.50 nel profilo 10/20/30/40:

| z | P(negativo) | Marginali esatte (ordine celle) | PASS indipendente | Rifiuto indipendente |
| --- | --- | --- | --- | --- |
| 0.00 | 50.00 | 62.30; 58.81; 57.22; 56.27 | 11.80 | 88.20 |
| 0.10 | 45.00 | 73.84; 75.07; 76.91; 78.70 | 33.55 | 66.45 |
| 0.30 | 35.00 | 90.51; 94.68; 96.99; 98.27 | 81.68 | 18.32 |

D non distingue (q=0.35,z=0) da (q=0.50,z=0.30) quando ha accesso soltanto
alla quota negativa: entrambi hanno p_neg=0.35. In questi modelli anche il
processo degli indicatori negativi ha la stessa legge, quindi il vero PASS D
coincide nei due scenari per ciascun modello/profilo. Differenze tra le stime
MC sono rumore di simulazione, dovuto ai distinti seed preregistrati.
È un limite di identificazione di q, non un test post-hoc.

Anche q=0.60 con z=0.30 ha p_neg=0.42: pur prevalendo i negativi fra i nonzero,
nel profilo eterogeneo il PASS indipendente è 50.10%. Con p_neg<0.50, aumentando
n il PASS tende a uno nei tre modelli studiati. Più dati non correggono
l'assenza di discriminazione rispetto a q quando gli zeri diluiscono p_neg.

## 5. Dipendenza e limiti teorici

A usa il prodotto binomiale. B usa la miscela preregistrata con alpha=0.50:
uniforme comune per posizione, selettori indipendenti per cella e uniformi
indipendenti estratti anche quando non utilizzati. La correlazione degli
indicatori negativi nella stessa posizione, se non degeneri, è alpha²=0.25.
C usa gli stessi uniformi, con prefissi di lunghezza diversa.
Questi sono scenari sintetici di sensibilità, non correlazioni empiriche.

Confronto nel profilo 10/20/30/40; B e C riportano stima e IC Wilson 95%:

| q | z | p_neg | A indipendente esatto | B miscela [IC] | C condiviso [IC] | Fréchet teorico |
| --- | --- | --- | --- | --- | --- | --- |
| 0.35 | 0.00 | 35.00 | 81.68 | 82.92 [82.17, 83.64] | 86.77 [86.09, 87.42] | [80.45, 90.51] |
| 0.40 | 0.00 | 40.00 | 60.80 | 64.31 [63.37, 65.24] | 75.06 [74.20, 75.90] | [53.48, 83.38] |
| 0.50 | 0.00 | 50.00 | 11.80 | 17.13 [16.40, 17.88] | 36.22 [35.28, 37.17] | [0.00, 56.27] |
| 0.50 | 0.30 | 35.00 | 81.68 | 82.64 [81.89, 83.37] | 87.31 [86.64, 87.95] | [80.45, 90.51] |
| 0.60 | 0.00 | 60.00 | 0.20 | 0.84 [0.68, 1.04] | 6.91 [6.43, 7.42] | [0.00, 12.98] |
| 0.60 | 0.30 | 42.00 | 50.10 | 54.49 [53.51, 55.46] | 67.84 [66.92, 68.75] | [36.76, 79.84] |

Per n uguali, C produce marginali e PASS congiunto identici replica per replica;
la probabilità teorica coincide con quella di una cella. Per n differenti,
l'uguaglianza non vale: alla nulla senza zeri, C ha PASS congiunto 36.22%
[35.28%,37.17%], contro marginali teoriche 62.30/58.81/57.22/56.27%.
La dipendenza perfetta degli esiti nella stessa posizione non equivale a
dipendenza perfetta degli eventi di PASS quando cambiano le lunghezze.

La maggiore probabilità di PASS osservata in B/C rispetto ad A in questi esempi
non rende i tre modelli limiti universali. I soli limiti matematici riportati
sono, dalle marginali binomiali esatte, `max(0,sum(p_i)-3)` e `min(p_i)`.
Vincolano probabilità vere: una stima MC può leggermente superarli per rumore.
Non si correggono né si troncano le stime MC per farle rientrare nei limiti.

## 6. Sentinelle preregistrate

| Sentinella | Diagnostica | Stima | IC 95% | Criterio | Alert | Stabilità MC |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | joint_rejection | 17.08 | [16.36, 17.83] | >20% | Nessuno | STABLE_MC |
| S2 | joint_pass | 82.64 | [81.89, 83.37] | >20% | TIE_DRIVEN_PERMISSIVENESS_AT_SENTINEL | STABLE_MC |

S1: q=0.35,z=0; S2: q=0.50,z=0.30. Entrambe usano MIXED e 10/20/30/40.
S1 rifiuta 1708 repliche su 10000 (17.08%, IC 16.36–17.83%), non oltre il 20%.
S2 passa 8264 repliche su 10000 (82.64%, IC 81.89–83.37%), oltre il 20%.
Gli intervalli non toccano il criterio, quindi nessuna sentinella è
`NEAR_CRITERION`. Non sono state aggiunte repliche per cambiare la classificazione.

Il risultato S1 non significa sensibilità adeguata in ogni scenario favorevole.
Il risultato S2 richiede una review metodologica del rapporto negativo rispetto
alle etichette di segno e agli zeri. Il 20% resta un criterio diagnostico dello
studio, non una soglia del gate, un test di significatività o parametro di trading.
Nessuna modifica del gate o apertura/alterazione di campagne è stata effettuata.

## 7. Incertezza e limiti delle conclusioni

Gli IC sono Wilson bilaterali al 95%, con quantile normale inv_cdf(0.975),
calcolati su 10000 indicatori IID fra repliche per ogni marginale/congiunto.
Il rifiuto usa l'intervallo complementare del PASS. L'ampiezza totale massima
è circa 1.96 punti percentuali vicino al 50%; l'errore standard massimo è
0.50 punti. Le tabelle complete includono anche le incertezze marginali.
I risultati analitici non hanno errore MC (resta l'arrotondamento di presentazione).
Gli intervalli sono puntuali, non simultanei su tutta la griglia; non misurano
l'incertezza su q/z/dipendenza nei mercati reali.

Tutte le osservazioni sintetiche sono valide; posizioni IID nella singola cella.
Non vengono simulati dati mancanti, serialità, fill sovrapposti, magnitudini,
spread, costi o selezione endogena dei fill. q/z sono comuni alle quattro celle.
La dipendenza reale può essere diversa da tutti e tre i modelli e non è stimata.

D è soltanto una condizione. Il gate completo richiede anche median post-fill
move, touch-supported fill ratio, release ratio, blocked fraction, qualità e
completezza dell'evidenza: per gli stessi dati e la stessa definizione di PASS,
`P(PASS intero gate) <= P(PASS criterio D)`. Queste tabelle non stimano il PASS
del gate completo, né errori economici, redditività, performance Paper o edge.
Zero non è negativo, ma neppure prova guadagno dopo costi e rischio di inventory.

## 8. Misure necessarie su dati reali

Una successiva analisi empirica richiederebbe, senza cambiarne retroattivamente
questo protocollo:

- Identificativi di fill e timestamp sincronizzati per lato/orizzonte, legami
  fra misure 1s/5s e osservazioni BID/ASK, sessione, lineage e validità.
- Numeri validi/esclusi per cella e motivi di esclusione; frequenza degli zeri
  esatti con la precisione numerica dell'analizzatore, q fra i nonzero e
  magnitudini, separati per finestra/regime. Non assumere z=0.30 reale.
- Sovrapposizioni dei markout, autocorrelazione e clustering dei fill; stima
  della numerosità effettiva, che può essere inferiore al conteggio nominale.
- Distribuzione congiunta degli indicatori negativi e degli eventi PASS, con
  incertezza e numerosità dei dati allineati. Una sola correlazione media non
  descrive necessariamente la dipendenza rilevante per il PASS congiunto.
- Per conclusioni economiche servirebbero evidenze distinte su spread/fill,
  inventory, costi e tutte le altre condizioni del gate; questo studio non le fornisce.

## 9. Review interna, test e integrità

Review interna effettuata sul protocollo prima del primo commit, poi su codice
e risultati: formule trivalenti, cutoff letto dal gate, draw order/prefissi,
seed SHA-256, budget, Fréchet da marginali analitiche, denominatori e alert
strettamente sopra il 20%. Verifica Decimal indipendente di tutte le marginali;
verifica dei conteggi e dell'identità C con n uguali, senza nuovi esperimenti MC.

| Verifica | Risultato |
| --- | --- |
| Baseline `python -B run_tests.py` | 2647/2647 |
| Pytest focalizzato, -B e cache disabilitata | 36 pass, 25 subtest pass |
| Nuovo processo, PYTHONHASHSEED=0 | 36 pass, 25 subtest pass |
| Nuovo processo, PYTHONHASHSEED=12345 | 36 pass, 25 subtest pass |
| Suite completa finale `python -B run_tests.py` | 2683/2683 |
| Incremento dei test | 36; nessun test esistente modificato o indebolito |

Un test confronta direttamente output JSON degli stessi scenari in processi
con i due hash seed e nel processo corrente: risultati identici. Altri test
coprono gli estremi, zero, parità, pari/dispari, enumerazione, n eterogenei,
prodotto indipendente, prefissi, miscela, sentinelle e immutabilità del config.
Controlli statici degli import e blocchi runtime di file, socket e clock
verificano l'assenza di risorse esterne nel simulatore.

All'inizio erano presenti due modifiche locali non staged, preservate byte
per byte: `pair_selection/selector_files/market_universe_updated.py` e
`run_tests.py`. Nessuna era nell'indice. I commit dello studio contengono solo
il protocollo e, successivamente, simulatore/test/risultati autorizzati.
I digest dei 362 file inizialmente tracciati e dei 135 artefatti in
research/outputs e research/state sono invariati; il protocollo congelato
è verificato separatamente. Gli output sintetici temporanei sono fuori dal repo.

GATE_CONFIG, Discovery Gate, prescreen, R2, TTL, batch size, campagne, registry,
capture, OMS/Paper/Risk, roadmap e output storici invariati. Nessuna rete/exchange,
capitale reale, ordine, strategia, Recovery, gate v2, dichiarazione di edge o push.

## 10. Tabelle complete

Tutti i valori probabilistici seguenti sono percentuali, arrotondate a due
decimali; `0.00`/`100.00` analitici possono essere arrotondamenti, non estremi
esatti. p_neg resta visibile; ogni vettore segue BID1s/BID5s/ASK1s/ASK5s.
Le etichette dipendono da q: <=0.40 favorevole, 0.45 intermedia, 0.50 nulla,
>0.50 prevalenza negativa. Per i favorevoli valutare il rifiuto; per nulla o
prevalenza negativa valutare il PASS, senza etichette di errore economico.

### A. Indipendenza — 72 combinazioni analitiche

Marginali e joint esatti; IC Monte Carlo non applicabile. Fréchet è teorico.
Alert sentinella non applicabile al modello A.

| q | z | p_neg | n per cella | PASS marginali | PASS D | Rifiuto D | Fréchet |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.35 | 0.00 | 35.00 | 10/10/10/10 | 90.51; 90.51; 90.51; 90.51 | 67.10 | 32.90 | [62.03, 90.51] |
| 0.35 | 0.00 | 35.00 | 30/30/30/30 | 96.99; 96.99; 96.99; 96.99 | 88.50 | 11.50 | [87.97, 96.99] |
| 0.35 | 0.00 | 35.00 | 60/60/60/60 | 99.41; 99.41; 99.41; 99.41 | 97.66 | 2.34 | [97.64, 99.41] |
| 0.35 | 0.00 | 35.00 | 10/20/30/40 | 90.51; 94.68; 96.99; 98.27 | 81.68 | 18.32 | [80.45, 90.51] |
| 0.35 | 0.10 | 31.50 | 10/10/10/10 | 94.07; 94.07; 94.07; 94.07 | 78.31 | 21.69 | [76.28, 94.07] |
| 0.35 | 0.10 | 31.50 | 30/30/30/30 | 98.94; 98.94; 98.94; 98.94 | 95.82 | 4.18 | [95.75, 98.94] |
| 0.35 | 0.10 | 31.50 | 60/60/60/60 | 99.91; 99.91; 99.91; 99.91 | 99.63 | 0.37 | [99.63, 99.91] |
| 0.35 | 0.10 | 31.50 | 10/20/30/40 | 94.07; 97.52; 98.94; 99.54 | 90.34 | 9.66 | [90.06, 94.07] |
| 0.35 | 0.30 | 24.50 | 10/10/10/10 | 98.21; 98.21; 98.21; 98.21 | 93.05 | 6.95 | [92.86, 98.21] |
| 0.35 | 0.30 | 24.50 | 30/30/30/30 | 99.94; 99.94; 99.94; 99.94 | 99.74 | 0.26 | [99.74, 99.94] |
| 0.35 | 0.30 | 24.50 | 60/60/60/60 | 100.00; 100.00; 100.00; 100.00 | 100.00 | 0.00 | [100.00, 100.00] |
| 0.35 | 0.30 | 24.50 | 10/20/30/40 | 98.21; 99.67; 99.94; 99.99 | 97.81 | 2.19 | [97.80, 98.21] |
| 0.40 | 0.00 | 40.00 | 10/10/10/10 | 83.38; 83.38; 83.38; 83.38 | 48.32 | 51.68 | [33.50, 83.38] |
| 0.40 | 0.00 | 40.00 | 30/30/30/30 | 90.29; 90.29; 90.29; 90.29 | 66.47 | 33.53 | [61.18, 90.29] |
| 0.40 | 0.00 | 40.00 | 60/60/60/60 | 95.55; 95.55; 95.55; 95.55 | 83.36 | 16.64 | [82.21, 95.55] |
| 0.40 | 0.00 | 40.00 | 10/20/30/40 | 83.38; 87.25; 90.29; 92.56 | 60.80 | 39.20 | [53.48, 83.38] |
| 0.40 | 0.10 | 36.00 | 10/10/10/10 | 89.28; 89.28; 89.28; 89.28 | 63.53 | 36.47 | [57.11, 89.28] |
| 0.40 | 0.10 | 36.00 | 30/30/30/30 | 96.09; 96.09; 96.09; 96.09 | 85.26 | 14.74 | [84.36, 96.09] |
| 0.40 | 0.10 | 36.00 | 60/60/60/60 | 99.07; 99.07; 99.07; 99.07 | 96.32 | 3.68 | [96.27, 99.07] |
| 0.40 | 0.10 | 36.00 | 10/20/30/40 | 89.28; 93.55; 96.09; 97.60 | 78.33 | 21.67 | [76.52, 89.28] |
| 0.40 | 0.30 | 28.00 | 10/10/10/10 | 96.58; 96.58; 96.58; 96.58 | 87.01 | 12.99 | [86.32, 96.58] |
| 0.40 | 0.30 | 28.00 | 30/30/30/30 | 99.70; 99.70; 99.70; 99.70 | 98.80 | 1.20 | [98.80, 99.70] |
| 0.40 | 0.30 | 28.00 | 60/60/60/60 | 99.99; 99.99; 99.99; 99.99 | 99.96 | 0.04 | [99.96, 99.99] |
| 0.40 | 0.30 | 28.00 | 10/20/30/40 | 96.58; 99.00; 99.70; 99.91 | 95.24 | 4.76 | [95.19, 96.58] |
| 0.45 | 0.00 | 45.00 | 10/10/10/10 | 73.84; 73.84; 73.84; 73.84 | 29.73 | 70.27 | [0.00, 73.84] |
| 0.45 | 0.00 | 45.00 | 30/30/30/30 | 76.91; 76.91; 76.91; 76.91 | 34.99 | 65.01 | [7.64, 76.91] |
| 0.45 | 0.00 | 45.00 | 60/60/60/60 | 81.83; 81.83; 81.83; 81.83 | 44.83 | 55.17 | [27.31, 81.83] |
| 0.45 | 0.00 | 45.00 | 10/20/30/40 | 73.84; 75.07; 76.91; 78.70 | 33.55 | 66.45 | [4.52, 73.84] |
| 0.45 | 0.10 | 40.50 | 10/10/10/10 | 82.53; 82.53; 82.53; 82.53 | 46.39 | 53.61 | [30.11, 82.53] |
| 0.45 | 0.10 | 40.50 | 30/30/30/30 | 89.28; 89.28; 89.28; 89.28 | 63.54 | 36.46 | [57.12, 89.28] |
| 0.45 | 0.10 | 40.50 | 60/60/60/60 | 94.75; 94.75; 94.75; 94.75 | 80.59 | 19.41 | [78.99, 94.75] |
| 0.45 | 0.10 | 40.50 | 10/20/30/40 | 82.53; 86.25; 89.28; 91.60 | 58.21 | 41.79 | [49.65, 82.53] |
| 0.45 | 0.30 | 31.50 | 10/10/10/10 | 94.07; 94.07; 94.07; 94.07 | 78.31 | 21.69 | [76.28, 94.07] |
| 0.45 | 0.30 | 31.50 | 30/30/30/30 | 98.94; 98.94; 98.94; 98.94 | 95.82 | 4.18 | [95.75, 98.94] |
| 0.45 | 0.30 | 31.50 | 60/60/60/60 | 99.91; 99.91; 99.91; 99.91 | 99.63 | 0.37 | [99.63, 99.91] |
| 0.45 | 0.30 | 31.50 | 10/20/30/40 | 94.07; 97.52; 98.94; 99.54 | 90.34 | 9.66 | [90.06, 94.07] |
| 0.50 | 0.00 | 50.00 | 10/10/10/10 | 62.30; 62.30; 62.30; 62.30 | 15.07 | 84.93 | [0.00, 62.30] |
| 0.50 | 0.00 | 50.00 | 30/30/30/30 | 57.22; 57.22; 57.22; 57.22 | 10.72 | 89.28 | [0.00, 57.22] |
| 0.50 | 0.00 | 50.00 | 60/60/60/60 | 55.13; 55.13; 55.13; 55.13 | 9.24 | 90.76 | [0.00, 55.13] |
| 0.50 | 0.00 | 50.00 | 10/20/30/40 | 62.30; 58.81; 57.22; 56.27 | 11.80 | 88.20 | [0.00, 56.27] |
| 0.50 | 0.10 | 45.00 | 10/10/10/10 | 73.84; 73.84; 73.84; 73.84 | 29.73 | 70.27 | [0.00, 73.84] |
| 0.50 | 0.10 | 45.00 | 30/30/30/30 | 76.91; 76.91; 76.91; 76.91 | 34.99 | 65.01 | [7.64, 76.91] |
| 0.50 | 0.10 | 45.00 | 60/60/60/60 | 81.83; 81.83; 81.83; 81.83 | 44.83 | 55.17 | [27.31, 81.83] |
| 0.50 | 0.10 | 45.00 | 10/20/30/40 | 73.84; 75.07; 76.91; 78.70 | 33.55 | 66.45 | [4.52, 73.84] |
| 0.50 | 0.30 | 35.00 | 10/10/10/10 | 90.51; 90.51; 90.51; 90.51 | 67.10 | 32.90 | [62.03, 90.51] |
| 0.50 | 0.30 | 35.00 | 30/30/30/30 | 96.99; 96.99; 96.99; 96.99 | 88.50 | 11.50 | [87.97, 96.99] |
| 0.50 | 0.30 | 35.00 | 60/60/60/60 | 99.41; 99.41; 99.41; 99.41 | 97.66 | 2.34 | [97.64, 99.41] |
| 0.50 | 0.30 | 35.00 | 10/20/30/40 | 90.51; 94.68; 96.99; 98.27 | 81.68 | 18.32 | [80.45, 90.51] |
| 0.55 | 0.00 | 55.00 | 10/10/10/10 | 49.56; 49.56; 49.56; 49.56 | 6.03 | 93.97 | [0.00, 49.56] |
| 0.55 | 0.00 | 55.00 | 30/30/30/30 | 35.52; 35.52; 35.52; 35.52 | 1.59 | 98.41 | [0.00, 35.52] |
| 0.55 | 0.00 | 55.00 | 60/60/60/60 | 25.76; 25.76; 25.76; 25.76 | 0.44 | 99.56 | [0.00, 25.76] |
| 0.55 | 0.00 | 55.00 | 10/20/30/40 | 49.56; 40.86; 35.52; 31.56 | 2.27 | 97.73 | [0.00, 31.56] |
| 0.55 | 0.10 | 49.50 | 10/10/10/10 | 63.53; 63.53; 63.53; 63.53 | 16.29 | 83.71 | [0.00, 63.53] |
| 0.55 | 0.10 | 49.50 | 30/30/30/30 | 59.38; 59.38; 59.38; 59.38 | 12.43 | 87.57 | [0.00, 59.38] |
| 0.55 | 0.10 | 49.50 | 60/60/60/60 | 58.19; 58.19; 58.19; 58.19 | 11.46 | 88.54 | [0.00, 58.19] |
| 0.55 | 0.10 | 49.50 | 10/20/30/40 | 63.53; 60.56; 59.38; 58.76 | 13.42 | 86.58 | [0.00, 58.76] |
| 0.55 | 0.30 | 38.50 | 10/10/10/10 | 85.77; 85.77; 85.77; 85.77 | 54.13 | 45.87 | [43.10, 85.77] |
| 0.55 | 0.30 | 38.50 | 30/30/30/30 | 92.93; 92.93; 92.93; 92.93 | 74.57 | 25.43 | [71.71, 92.93] |
| 0.55 | 0.30 | 38.50 | 60/60/60/60 | 97.40; 97.40; 97.40; 97.40 | 89.99 | 10.01 | [89.59, 97.40] |
| 0.55 | 0.30 | 38.50 | 10/20/30/40 | 85.77; 89.96; 92.93; 94.97 | 68.10 | 31.90 | [63.63, 85.77] |
| 0.60 | 0.00 | 60.00 | 10/10/10/10 | 36.69; 36.69; 36.69; 36.69 | 1.81 | 98.19 | [0.00, 36.69] |
| 0.60 | 0.00 | 60.00 | 30/30/30/30 | 17.54; 17.54; 17.54; 17.54 | 0.09 | 99.91 | [0.00, 17.54] |
| 0.60 | 0.00 | 60.00 | 60/60/60/60 | 7.46; 7.46; 7.46; 7.46 | 0.00 | 100.00 | [0.00, 7.46] |
| 0.60 | 0.00 | 60.00 | 10/20/30/40 | 36.69; 24.47; 17.54; 12.98 | 0.20 | 99.80 | [0.00, 12.98] |
| 0.60 | 0.10 | 54.00 | 10/10/10/10 | 52.16; 52.16; 52.16; 52.16 | 7.40 | 92.60 | [0.00, 52.16] |
| 0.60 | 0.10 | 54.00 | 30/30/30/30 | 39.73; 39.73; 39.73; 39.73 | 2.49 | 97.51 | [0.00, 39.73] |
| 0.60 | 0.10 | 54.00 | 60/60/60/60 | 31.06; 31.06; 31.06; 31.06 | 0.93 | 99.07 | [0.00, 31.06] |
| 0.60 | 0.10 | 54.00 | 10/20/30/40 | 52.16; 44.43; 39.73; 36.24 | 3.34 | 96.66 | [0.00, 36.24] |
| 0.60 | 0.30 | 42.00 | 10/10/10/10 | 79.84; 79.84; 79.84; 79.84 | 40.63 | 59.37 | [19.36, 79.84] |
| 0.60 | 0.30 | 42.00 | 30/30/30/30 | 85.81; 85.81; 85.81; 85.81 | 54.22 | 45.78 | [43.24, 85.81] |
| 0.60 | 0.30 | 42.00 | 60/60/60/60 | 91.65; 91.65; 91.65; 91.65 | 70.55 | 29.45 | [66.59, 91.65] |
| 0.60 | 0.30 | 42.00 | 10/20/30/40 | 79.84; 82.95; 85.81; 88.16 | 50.10 | 49.90 | [36.76, 79.84] |

### B. Miscela alpha=0.50 — 72 scenari MC

10000 repliche per riga. Ogni PASS marginale/congiunto e rifiuto include IC 95%.
Fréchet usa le marginali esatte della corrispondente riga A.

| q | z | p_neg | n per cella | PASS marginali [IC] | PASS D [IC] | Rifiuto D [IC] | Fréchet | Alert |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.35 | 0.00 | 35.00 | 10/10/10/10 | 90.10 [89.50, 90.67]; 90.76 [90.18, 91.31]; 90.53 [89.94, 91.09]; 90.27 [89.67, 90.84] | 71.08 [70.18, 71.96] | 28.92 [28.04, 29.82] | [62.03, 90.51] | — |
| 0.35 | 0.00 | 35.00 | 30/30/30/30 | 96.94 [96.58, 97.26]; 97.06 [96.71, 97.37]; 96.84 [96.48, 97.17]; 96.87 [96.51, 97.19] | 89.05 [88.42, 89.65] | 10.95 [10.35, 11.58] | [87.97, 96.99] | — |
| 0.35 | 0.00 | 35.00 | 60/60/60/60 | 99.45 [99.28, 99.58]; 99.36 [99.18, 99.50]; 99.46 [99.30, 99.59]; 99.56 [99.41, 99.67] | 97.94 [97.64, 98.20] | 2.06 [1.80, 2.36] | [97.64, 99.41] | — |
| 0.35 | 0.00 | 35.00 | 10/20/30/40 | 90.71 [90.13, 91.26]; 94.89 [94.44, 95.30]; 96.92 [96.56, 97.24]; 98.30 [98.03, 98.54] | 82.92 [82.17, 83.64] | 17.08 [16.36, 17.83] | [80.45, 90.51] | S1: nessuno |
| 0.35 | 0.10 | 31.50 | 10/10/10/10 | 93.91 [93.42, 94.36]; 93.84 [93.35, 94.29]; 93.93 [93.44, 94.38]; 93.69 [93.20, 94.15] | 80.10 [79.31, 80.87] | 19.90 [19.13, 20.69] | [76.28, 94.07] | — |
| 0.35 | 0.10 | 31.50 | 30/30/30/30 | 98.78 [98.55, 98.98]; 98.99 [98.77, 99.17]; 98.90 [98.68, 99.09]; 98.90 [98.68, 99.09] | 95.87 [95.46, 96.24] | 4.13 [3.76, 4.54] | [95.75, 98.94] | — |
| 0.35 | 0.10 | 31.50 | 60/60/60/60 | 99.95 [99.88, 99.98]; 99.89 [99.80, 99.94]; 99.93 [99.86, 99.97]; 99.87 [99.78, 99.92] | 99.65 [99.51, 99.75] | 0.35 [0.25, 0.49] | [99.63, 99.91] | — |
| 0.35 | 0.10 | 31.50 | 10/20/30/40 | 94.05 [93.57, 94.50]; 97.50 [97.18, 97.79]; 98.98 [98.76, 99.16]; 99.56 [99.41, 99.67] | 90.71 [90.13, 91.26] | 9.29 [8.74, 9.87] | [90.06, 94.07] | — |
| 0.35 | 0.30 | 24.50 | 10/10/10/10 | 97.95 [97.65, 98.21]; 97.99 [97.70, 98.25]; 98.10 [97.81, 98.35]; 98.20 [97.92, 98.44] | 93.17 [92.66, 93.65] | 6.83 [6.35, 7.34] | [92.86, 98.21] | — |
| 0.35 | 0.30 | 24.50 | 30/30/30/30 | 99.95 [99.88, 99.98]; 99.92 [99.84, 99.96]; 99.96 [99.90, 99.98]; 99.93 [99.86, 99.97] | 99.76 [99.64, 99.84] | 0.24 [0.16, 0.36] | [99.74, 99.94] | — |
| 0.35 | 0.30 | 24.50 | 60/60/60/60 | 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00] | 100.00 [99.96, 100.00] | 0.00 [0.00, 0.04] | [100.00, 100.00] | — |
| 0.35 | 0.30 | 24.50 | 10/20/30/40 | 98.28 [98.01, 98.52]; 99.63 [99.49, 99.73]; 99.93 [99.86, 99.97]; 99.99 [99.94, 100.00] | 97.88 [97.58, 98.14] | 2.12 [1.86, 2.42] | [97.80, 98.21] | — |
| 0.40 | 0.00 | 40.00 | 10/10/10/10 | 82.67 [81.92, 83.40]; 83.57 [82.83, 84.28]; 82.82 [82.07, 83.55]; 83.31 [82.57, 84.03] | 54.61 [53.63, 55.58] | 45.39 [44.42, 46.37] | [33.50, 83.38] | — |
| 0.40 | 0.00 | 40.00 | 30/30/30/30 | 90.15 [89.55, 90.72]; 89.77 [89.16, 90.35]; 90.34 [89.75, 90.90]; 90.36 [89.77, 90.92] | 70.10 [69.20, 70.99] | 29.90 [29.01, 30.80] | [61.18, 90.29] | — |
| 0.40 | 0.00 | 40.00 | 60/60/60/60 | 95.47 [95.04, 95.86]; 95.69 [95.27, 96.07]; 95.45 [95.02, 95.84]; 95.14 [94.70, 95.54] | 84.64 [83.92, 85.33] | 15.36 [14.67, 16.08] | [82.21, 95.55] | — |
| 0.40 | 0.00 | 40.00 | 10/20/30/40 | 83.12 [82.37, 83.84]; 87.76 [87.10, 88.39]; 90.61 [90.02, 91.17]; 92.58 [92.05, 93.08] | 64.31 [63.37, 65.24] | 35.69 [34.76, 36.63] | [53.48, 83.38] | — |
| 0.40 | 0.10 | 36.00 | 10/10/10/10 | 89.47 [88.85, 90.06]; 88.31 [87.67, 88.93]; 89.20 [88.58, 89.79]; 89.24 [88.62, 89.83] | 67.75 [66.83, 68.66] | 32.25 [31.34, 33.17] | [57.11, 89.28] | — |
| 0.40 | 0.10 | 36.00 | 30/30/30/30 | 96.02 [95.62, 96.39]; 95.99 [95.59, 96.36]; 95.85 [95.44, 96.22]; 96.14 [95.74, 96.50] | 86.50 [85.82, 87.16] | 13.50 [12.84, 14.18] | [84.36, 96.09] | — |
| 0.40 | 0.10 | 36.00 | 60/60/60/60 | 99.07 [98.86, 99.24]; 99.00 [98.79, 99.18]; 99.04 [98.83, 99.21]; 98.88 [98.65, 99.07] | 96.27 [95.88, 96.62] | 3.73 [3.38, 4.12] | [96.27, 99.07] | — |
| 0.40 | 0.10 | 36.00 | 10/20/30/40 | 89.20 [88.58, 89.79]; 93.58 [93.08, 94.04]; 96.01 [95.61, 96.38]; 97.66 [97.34, 97.94] | 79.51 [78.71, 80.29] | 20.49 [19.71, 21.29] | [76.52, 89.28] | — |
| 0.40 | 0.30 | 28.00 | 10/10/10/10 | 96.67 [96.30, 97.00]; 96.79 [96.43, 97.12]; 96.53 [96.15, 96.87]; 96.57 [96.20, 96.91] | 88.43 [87.79, 89.04] | 11.57 [10.96, 12.21] | [86.32, 96.58] | — |
| 0.40 | 0.30 | 28.00 | 30/30/30/30 | 99.68 [99.55, 99.77]; 99.66 [99.53, 99.76]; 99.63 [99.49, 99.73]; 99.67 [99.54, 99.76] | 98.66 [98.42, 98.87] | 1.34 [1.13, 1.58] | [98.80, 99.70] | — |
| 0.40 | 0.30 | 28.00 | 60/60/60/60 | 100.00 [99.96, 100.00]; 99.98 [99.93, 99.99]; 99.98 [99.93, 99.99]; 99.99 [99.94, 100.00] | 99.95 [99.88, 99.98] | 0.05 [0.02, 0.12] | [99.96, 99.99] | — |
| 0.40 | 0.30 | 28.00 | 10/20/30/40 | 96.70 [96.33, 97.03]; 99.05 [98.84, 99.22]; 99.74 [99.62, 99.82]; 99.93 [99.86, 99.97] | 95.65 [95.23, 96.03] | 4.35 [3.97, 4.77] | [95.19, 96.58] | — |
| 0.45 | 0.00 | 45.00 | 10/10/10/10 | 74.47 [73.61, 75.32]; 73.76 [72.89, 74.61]; 73.81 [72.94, 74.66]; 73.86 [72.99, 74.71] | 38.35 [37.40, 39.31] | 61.65 [60.69, 62.60] | [0.00, 73.84] | — |
| 0.45 | 0.00 | 45.00 | 30/30/30/30 | 76.84 [76.00, 77.66]; 77.68 [76.85, 78.49]; 76.50 [75.66, 77.32]; 77.16 [76.33, 77.97] | 43.37 [42.40, 44.34] | 56.63 [55.66, 57.60] | [7.64, 76.91] | — |
| 0.45 | 0.00 | 45.00 | 60/60/60/60 | 82.41 [81.65, 83.14]; 81.86 [81.09, 82.60]; 82.38 [81.62, 83.11]; 81.44 [80.67, 82.19] | 52.27 [51.29, 53.25] | 47.73 [46.75, 48.71] | [27.31, 81.83] | — |
| 0.45 | 0.00 | 45.00 | 10/20/30/40 | 73.56 [72.69, 74.42]; 74.99 [74.13, 75.83]; 77.27 [76.44, 78.08]; 78.26 [77.44, 79.06] | 39.37 [38.42, 40.33] | 60.63 [59.67, 61.58] | [4.52, 73.84] | — |
| 0.45 | 0.10 | 40.50 | 10/10/10/10 | 82.32 [81.56, 83.06]; 82.18 [81.42, 82.92]; 81.81 [81.04, 82.55]; 82.55 [81.79, 83.28] | 53.01 [52.03, 53.99] | 46.99 [46.01, 47.97] | [30.11, 82.53] | — |
| 0.45 | 0.10 | 40.50 | 30/30/30/30 | 89.10 [88.47, 89.70]; 89.49 [88.87, 90.08]; 89.11 [88.48, 89.71]; 88.86 [88.23, 89.46] | 67.77 [66.85, 68.68] | 32.23 [31.32, 33.15] | [57.12, 89.28] | — |
| 0.45 | 0.10 | 40.50 | 60/60/60/60 | 94.43 [93.96, 94.86]; 94.84 [94.39, 95.26]; 94.99 [94.54, 95.40]; 94.74 [94.29, 95.16] | 82.30 [81.54, 83.04] | 17.70 [16.96, 18.46] | [78.99, 94.75] | — |
| 0.45 | 0.10 | 40.50 | 10/20/30/40 | 82.63 [81.87, 83.36]; 86.61 [85.93, 87.26]; 89.33 [88.71, 89.92]; 91.67 [91.11, 92.20] | 62.48 [61.53, 63.42] | 37.52 [36.58, 38.47] | [49.65, 82.53] | — |
| 0.45 | 0.30 | 31.50 | 10/10/10/10 | 94.25 [93.78, 94.69]; 94.25 [93.78, 94.69]; 94.25 [93.78, 94.69]; 94.22 [93.75, 94.66] | 81.18 [80.40, 81.93] | 18.82 [18.07, 19.60] | [76.28, 94.07] | — |
| 0.45 | 0.30 | 31.50 | 30/30/30/30 | 98.83 [98.60, 99.02]; 98.95 [98.73, 99.13]; 99.08 [98.87, 99.25]; 98.91 [98.69, 99.10] | 96.02 [95.62, 96.39] | 3.98 [3.61, 4.38] | [95.75, 98.94] | — |
| 0.45 | 0.30 | 31.50 | 60/60/60/60 | 99.84 [99.74, 99.90]; 99.90 [99.82, 99.95]; 99.97 [99.91, 99.99]; 99.94 [99.87, 99.97] | 99.65 [99.51, 99.75] | 0.35 [0.25, 0.49] | [99.63, 99.91] | — |
| 0.45 | 0.30 | 31.50 | 10/20/30/40 | 94.22 [93.75, 94.66]; 97.61 [97.29, 97.89]; 98.85 [98.62, 99.04]; 99.43 [99.26, 99.56] | 90.69 [90.10, 91.24] | 9.31 [8.76, 9.90] | [90.06, 94.07] | — |
| 0.50 | 0.00 | 50.00 | 10/10/10/10 | 62.40 [61.45, 63.34]; 62.40 [61.45, 63.34]; 62.86 [61.91, 63.80]; 63.02 [62.07, 63.96] | 24.23 [23.40, 25.08] | 75.77 [74.92, 76.60] | [0.00, 62.30] | — |
| 0.50 | 0.00 | 50.00 | 30/30/30/30 | 56.99 [56.02, 57.96]; 57.17 [56.20, 58.14]; 56.84 [55.87, 57.81]; 56.87 [55.90, 57.84] | 18.00 [17.26, 18.77] | 82.00 [81.23, 82.74] | [0.00, 57.22] | — |
| 0.50 | 0.00 | 50.00 | 60/60/60/60 | 55.68 [54.70, 56.65]; 55.39 [54.41, 56.36]; 55.24 [54.26, 56.21]; 54.68 [53.70, 55.65] | 16.56 [15.84, 17.30] | 83.44 [82.70, 84.16] | [0.00, 55.13] | — |
| 0.50 | 0.00 | 50.00 | 10/20/30/40 | 61.34 [60.38, 62.29]; 59.01 [58.04, 59.97]; 56.90 [55.93, 57.87]; 56.47 [55.50, 57.44] | 17.13 [16.40, 17.88] | 82.87 [82.12, 83.60] | [0.00, 56.27] | — |
| 0.50 | 0.10 | 45.00 | 10/10/10/10 | 74.61 [73.75, 75.45]; 73.67 [72.80, 74.52]; 73.78 [72.91, 74.63]; 73.08 [72.20, 73.94] | 38.41 [37.46, 39.37] | 61.59 [60.63, 62.54] | [0.00, 73.84] | — |
| 0.50 | 0.10 | 45.00 | 30/30/30/30 | 77.29 [76.46, 78.10]; 77.32 [76.49, 78.13]; 77.18 [76.35, 77.99]; 76.72 [75.88, 77.54] | 43.76 [42.79, 44.73] | 56.24 [55.27, 57.21] | [7.64, 76.91] | — |
| 0.50 | 0.10 | 45.00 | 60/60/60/60 | 81.63 [80.86, 82.38]; 81.91 [81.14, 82.65]; 82.06 [81.30, 82.80]; 81.97 [81.20, 82.71] | 51.64 [50.66, 52.62] | 48.36 [47.38, 49.34] | [27.31, 81.83] | — |
| 0.50 | 0.10 | 45.00 | 10/20/30/40 | 74.02 [73.15, 74.87]; 75.06 [74.20, 75.90]; 77.17 [76.34, 77.98]; 78.63 [77.82, 79.42] | 39.34 [38.39, 40.30] | 60.66 [59.70, 61.61] | [4.52, 73.84] | — |
| 0.50 | 0.30 | 35.00 | 10/10/10/10 | 90.03 [89.43, 90.60]; 90.26 [89.66, 90.83]; 90.66 [90.07, 91.21]; 90.08 [89.48, 90.65] | 70.83 [69.93, 71.71] | 29.17 [28.29, 30.07] | [62.03, 90.51] | — |
| 0.50 | 0.30 | 35.00 | 30/30/30/30 | 96.91 [96.55, 97.23]; 97.02 [96.67, 97.34]; 96.53 [96.15, 96.87]; 97.08 [96.73, 97.39] | 89.03 [88.40, 89.63] | 10.97 [10.37, 11.60] | [87.97, 96.99] | — |
| 0.50 | 0.30 | 35.00 | 60/60/60/60 | 99.44 [99.27, 99.57]; 99.47 [99.31, 99.59]; 99.22 [99.03, 99.37]; 99.43 [99.26, 99.56] | 97.72 [97.41, 97.99] | 2.28 [2.01, 2.59] | [97.64, 99.41] | — |
| 0.50 | 0.30 | 35.00 | 10/20/30/40 | 90.28 [89.68, 90.85]; 94.86 [94.41, 95.28]; 97.12 [96.77, 97.43]; 98.34 [98.07, 98.57] | 82.64 [81.89, 83.37] | 17.36 [16.63, 18.11] | [80.45, 90.51] | TIE_DRIVEN_PERMISSIVENESS_AT_SENTINEL |
| 0.55 | 0.00 | 55.00 | 10/10/10/10 | 49.06 [48.08, 50.04]; 49.87 [48.89, 50.85]; 49.42 [48.44, 50.40]; 49.87 [48.89, 50.85] | 12.58 [11.94, 13.24] | 87.42 [86.76, 88.06] | [0.00, 49.56] | — |
| 0.55 | 0.00 | 55.00 | 30/30/30/30 | 35.63 [34.70, 36.57]; 35.27 [34.34, 36.21]; 35.89 [34.96, 36.84]; 35.18 [34.25, 36.12] | 5.09 [4.68, 5.54] | 94.91 [94.46, 95.32] | [0.00, 35.52] | — |
| 0.55 | 0.00 | 55.00 | 60/60/60/60 | 25.89 [25.04, 26.76]; 25.47 [24.63, 26.33]; 26.82 [25.96, 27.70]; 26.57 [25.71, 27.44] | 2.26 [1.99, 2.57] | 97.74 [97.43, 98.01] | [0.00, 25.76] | — |
| 0.55 | 0.00 | 55.00 | 10/20/30/40 | 50.09 [49.11, 51.07]; 40.30 [39.34, 41.26]; 35.86 [34.93, 36.81]; 31.63 [30.73, 32.55] | 5.17 [4.75, 5.62] | 94.83 [94.38, 95.25] | [0.00, 31.56] | — |
| 0.55 | 0.10 | 49.50 | 10/10/10/10 | 62.75 [61.80, 63.69]; 63.86 [62.91, 64.80]; 62.22 [61.27, 63.17]; 62.91 [61.96, 63.85] | 24.30 [23.47, 25.15] | 75.70 [74.85, 76.53] | [0.00, 63.53] | — |
| 0.55 | 0.10 | 49.50 | 30/30/30/30 | 59.65 [58.68, 60.61]; 58.83 [57.86, 59.79]; 59.61 [58.64, 60.57]; 59.73 [58.77, 60.69] | 20.71 [19.93, 21.52] | 79.29 [78.48, 80.07] | [0.00, 59.38] | — |
| 0.55 | 0.10 | 49.50 | 60/60/60/60 | 57.52 [56.55, 58.49]; 57.47 [56.50, 58.44]; 58.65 [57.68, 59.61]; 58.43 [57.46, 59.39] | 19.13 [18.37, 19.91] | 80.87 [80.09, 81.63] | [0.00, 58.19] | — |
| 0.55 | 0.10 | 49.50 | 10/20/30/40 | 63.69 [62.74, 64.63]; 61.05 [60.09, 62.00]; 60.25 [59.29, 61.21]; 59.07 [58.10, 60.03] | 19.69 [18.92, 20.48] | 80.31 [79.52, 81.08] | [0.00, 58.76] | — |
| 0.55 | 0.30 | 38.50 | 10/10/10/10 | 86.02 [85.33, 86.69]; 85.60 [84.90, 86.27]; 86.38 [85.69, 87.04]; 85.81 [85.11, 86.48] | 61.00 [60.04, 61.95] | 39.00 [38.05, 39.96] | [43.10, 85.77] | — |
| 0.55 | 0.30 | 38.50 | 30/30/30/30 | 92.78 [92.26, 93.27]; 93.05 [92.53, 93.53]; 92.79 [92.27, 93.28]; 92.75 [92.23, 93.24] | 76.93 [76.09, 77.75] | 23.07 [22.25, 23.91] | [71.71, 92.93] | — |
| 0.55 | 0.30 | 38.50 | 60/60/60/60 | 97.48 [97.15, 97.77]; 97.45 [97.12, 97.74]; 97.13 [96.78, 97.44]; 97.19 [96.85, 97.50] | 90.48 [89.89, 91.04] | 9.52 [8.96, 10.11] | [89.59, 97.40] | — |
| 0.55 | 0.30 | 38.50 | 10/20/30/40 | 85.72 [85.02, 86.39]; 90.10 [89.50, 90.67]; 92.59 [92.06, 93.09]; 95.36 [94.93, 95.76] | 70.93 [70.03, 71.81] | 29.07 [28.19, 29.97] | [63.63, 85.77] | — |
| 0.60 | 0.00 | 60.00 | 10/10/10/10 | 36.38 [35.44, 37.33]; 36.49 [35.55, 37.44]; 36.21 [35.27, 37.16]; 36.29 [35.35, 37.24] | 5.47 [5.04, 5.93] | 94.53 [94.07, 94.96] | [0.00, 36.69] | — |
| 0.60 | 0.00 | 60.00 | 30/30/30/30 | 18.08 [17.34, 18.85]; 17.82 [17.08, 18.58]; 17.56 [16.83, 18.32]; 17.65 [16.92, 18.41] | 0.94 [0.77, 1.15] | 99.06 [98.85, 99.23] | [0.00, 17.54] | — |
| 0.60 | 0.00 | 60.00 | 60/60/60/60 | 7.44 [6.94, 7.97]; 7.66 [7.15, 8.20]; 7.04 [6.55, 7.56]; 7.10 [6.61, 7.62] | 0.08 [0.04, 0.16] | 99.92 [99.84, 99.96] | [0.00, 7.46] | — |
| 0.60 | 0.00 | 60.00 | 10/20/30/40 | 36.61 [35.67, 37.56]; 23.74 [22.92, 24.58]; 17.98 [17.24, 18.74]; 13.11 [12.46, 13.79] | 0.84 [0.68, 1.04] | 99.16 [98.96, 99.32] | [0.00, 12.98] | — |
| 0.60 | 0.10 | 54.00 | 10/10/10/10 | 51.31 [50.33, 52.29]; 51.65 [50.67, 52.63]; 51.94 [50.96, 52.92]; 51.39 [50.41, 52.37] | 14.13 [13.46, 14.83] | 85.87 [85.17, 86.54] | [0.00, 52.16] | — |
| 0.60 | 0.10 | 54.00 | 30/30/30/30 | 40.26 [39.30, 41.22]; 39.71 [38.76, 40.67]; 39.62 [38.67, 40.58]; 39.48 [38.53, 40.44] | 6.63 [6.16, 7.13] | 93.37 [92.87, 93.84] | [0.00, 39.73] | — |
| 0.60 | 0.10 | 54.00 | 60/60/60/60 | 30.45 [29.56, 31.36]; 31.33 [30.43, 32.25]; 31.29 [30.39, 32.21]; 31.20 [30.30, 32.12] | 3.44 [3.10, 3.82] | 96.56 [96.18, 96.90] | [0.00, 31.06] | — |
| 0.60 | 0.10 | 54.00 | 10/20/30/40 | 52.34 [51.36, 53.32]; 44.14 [43.17, 45.12]; 40.17 [39.21, 41.13]; 36.78 [35.84, 37.73] | 7.25 [6.76, 7.77] | 92.75 [92.23, 93.24] | [0.00, 36.24] | — |
| 0.60 | 0.30 | 42.00 | 10/10/10/10 | 80.18 [79.39, 80.95]; 79.57 [78.77, 80.35]; 79.60 [78.80, 80.38]; 79.25 [78.44, 80.03] | 48.27 [47.29, 49.25] | 51.73 [50.75, 52.71] | [19.36, 79.84] | — |
| 0.60 | 0.30 | 42.00 | 30/30/30/30 | 85.52 [84.82, 86.20]; 85.66 [84.96, 86.33]; 85.53 [84.83, 86.21]; 85.58 [84.88, 86.25] | 59.55 [58.58, 60.51] | 40.45 [39.49, 41.42] | [43.24, 85.81] | — |
| 0.60 | 0.30 | 42.00 | 60/60/60/60 | 91.32 [90.75, 91.86]; 91.43 [90.87, 91.96]; 91.55 [90.99, 92.08]; 91.47 [90.91, 92.00] | 73.65 [72.78, 74.50] | 26.35 [25.50, 27.22] | [66.59, 91.65] | — |
| 0.60 | 0.30 | 42.00 | 10/20/30/40 | 80.57 [79.78, 81.33]; 82.79 [82.04, 83.52]; 85.30 [84.59, 85.98]; 88.44 [87.80, 89.05] | 54.49 [53.51, 55.46] | 45.51 [44.54, 46.49] | [36.76, 79.84] | — |

### C. Sequenza condivisa e prefissi — 72 scenari MC

10000 repliche per riga. Ogni PASS marginale/congiunto e rifiuto include IC 95%.
Fréchet usa le marginali esatte della corrispondente riga A.

| q | z | p_neg | n per cella | PASS marginali [IC] | PASS D [IC] | Rifiuto D [IC] | Fréchet | Alert |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.35 | 0.00 | 35.00 | 10/10/10/10 | 90.74 [90.16, 91.29]; 90.74 [90.16, 91.29]; 90.74 [90.16, 91.29]; 90.74 [90.16, 91.29] | 90.74 [90.16, 91.29] | 9.26 [8.71, 9.84] | [62.03, 90.51] | — |
| 0.35 | 0.00 | 35.00 | 30/30/30/30 | 97.18 [96.84, 97.49]; 97.18 [96.84, 97.49]; 97.18 [96.84, 97.49]; 97.18 [96.84, 97.49] | 97.18 [96.84, 97.49] | 2.82 [2.51, 3.16] | [87.97, 96.99] | — |
| 0.35 | 0.00 | 35.00 | 60/60/60/60 | 99.54 [99.39, 99.65]; 99.54 [99.39, 99.65]; 99.54 [99.39, 99.65]; 99.54 [99.39, 99.65] | 99.54 [99.39, 99.65] | 0.46 [0.35, 0.61] | [97.64, 99.41] | — |
| 0.35 | 0.00 | 35.00 | 10/20/30/40 | 90.13 [89.53, 90.70]; 94.58 [94.12, 95.01]; 96.71 [96.34, 97.04]; 98.01 [97.72, 98.27] | 86.77 [86.09, 87.42] | 13.23 [12.58, 13.91] | [80.45, 90.51] | — |
| 0.35 | 0.10 | 31.50 | 10/10/10/10 | 94.16 [93.68, 94.60]; 94.16 [93.68, 94.60]; 94.16 [93.68, 94.60]; 94.16 [93.68, 94.60] | 94.16 [93.68, 94.60] | 5.84 [5.40, 6.32] | [76.28, 94.07] | — |
| 0.35 | 0.10 | 31.50 | 30/30/30/30 | 98.90 [98.68, 99.09]; 98.90 [98.68, 99.09]; 98.90 [98.68, 99.09]; 98.90 [98.68, 99.09] | 98.90 [98.68, 99.09] | 1.10 [0.91, 1.32] | [95.75, 98.94] | — |
| 0.35 | 0.10 | 31.50 | 60/60/60/60 | 99.95 [99.88, 99.98]; 99.95 [99.88, 99.98]; 99.95 [99.88, 99.98]; 99.95 [99.88, 99.98] | 99.95 [99.88, 99.98] | 0.05 [0.02, 0.12] | [99.63, 99.91] | — |
| 0.35 | 0.10 | 31.50 | 10/20/30/40 | 93.94 [93.46, 94.39]; 97.70 [97.39, 97.98]; 99.03 [98.82, 99.20]; 99.67 [99.54, 99.76] | 92.71 [92.18, 93.20] | 7.29 [6.80, 7.82] | [90.06, 94.07] | — |
| 0.35 | 0.30 | 24.50 | 10/10/10/10 | 98.04 [97.75, 98.29]; 98.04 [97.75, 98.29]; 98.04 [97.75, 98.29]; 98.04 [97.75, 98.29] | 98.04 [97.75, 98.29] | 1.96 [1.71, 2.25] | [92.86, 98.21] | — |
| 0.35 | 0.30 | 24.50 | 30/30/30/30 | 99.93 [99.86, 99.97]; 99.93 [99.86, 99.97]; 99.93 [99.86, 99.97]; 99.93 [99.86, 99.97] | 99.93 [99.86, 99.97] | 0.07 [0.03, 0.14] | [99.74, 99.94] | — |
| 0.35 | 0.30 | 24.50 | 60/60/60/60 | 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00] | 100.00 [99.96, 100.00] | 0.00 [0.00, 0.04] | [100.00, 100.00] | — |
| 0.35 | 0.30 | 24.50 | 10/20/30/40 | 98.19 [97.91, 98.43]; 99.69 [99.56, 99.78]; 99.93 [99.86, 99.97]; 99.96 [99.90, 99.98] | 98.08 [97.79, 98.33] | 1.92 [1.67, 2.21] | [97.80, 98.21] | — |
| 0.40 | 0.00 | 40.00 | 10/10/10/10 | 83.61 [82.87, 84.32]; 83.61 [82.87, 84.32]; 83.61 [82.87, 84.32]; 83.61 [82.87, 84.32] | 83.61 [82.87, 84.32] | 16.39 [15.68, 17.13] | [33.50, 83.38] | — |
| 0.40 | 0.00 | 40.00 | 30/30/30/30 | 90.42 [89.83, 90.98]; 90.42 [89.83, 90.98]; 90.42 [89.83, 90.98]; 90.42 [89.83, 90.98] | 90.42 [89.83, 90.98] | 9.58 [9.02, 10.17] | [61.18, 90.29] | — |
| 0.40 | 0.00 | 40.00 | 60/60/60/60 | 95.62 [95.20, 96.00]; 95.62 [95.20, 96.00]; 95.62 [95.20, 96.00]; 95.62 [95.20, 96.00] | 95.62 [95.20, 96.00] | 4.38 [4.00, 4.80] | [82.21, 95.55] | — |
| 0.40 | 0.00 | 40.00 | 10/20/30/40 | 83.89 [83.16, 84.60]; 87.07 [86.40, 87.71]; 89.83 [89.22, 90.41]; 92.39 [91.85, 92.89] | 75.06 [74.20, 75.90] | 24.94 [24.10, 25.80] | [53.48, 83.38] | — |
| 0.40 | 0.10 | 36.00 | 10/10/10/10 | 89.70 [89.09, 90.28]; 89.70 [89.09, 90.28]; 89.70 [89.09, 90.28]; 89.70 [89.09, 90.28] | 89.70 [89.09, 90.28] | 10.30 [9.72, 10.91] | [57.11, 89.28] | — |
| 0.40 | 0.10 | 36.00 | 30/30/30/30 | 96.12 [95.72, 96.48]; 96.12 [95.72, 96.48]; 96.12 [95.72, 96.48]; 96.12 [95.72, 96.48] | 96.12 [95.72, 96.48] | 3.88 [3.52, 4.28] | [84.36, 96.09] | — |
| 0.40 | 0.10 | 36.00 | 60/60/60/60 | 99.03 [98.82, 99.20]; 99.03 [98.82, 99.20]; 99.03 [98.82, 99.20]; 99.03 [98.82, 99.20] | 99.03 [98.82, 99.20] | 0.97 [0.80, 1.18] | [96.27, 99.07] | — |
| 0.40 | 0.10 | 36.00 | 10/20/30/40 | 88.99 [88.36, 89.59]; 93.06 [92.55, 93.54]; 96.16 [95.77, 96.52]; 97.49 [97.16, 97.78] | 84.77 [84.05, 85.46] | 15.23 [14.54, 15.95] | [76.52, 89.28] | — |
| 0.40 | 0.30 | 28.00 | 10/10/10/10 | 96.61 [96.24, 96.95]; 96.61 [96.24, 96.95]; 96.61 [96.24, 96.95]; 96.61 [96.24, 96.95] | 96.61 [96.24, 96.95] | 3.39 [3.05, 3.76] | [86.32, 96.58] | — |
| 0.40 | 0.30 | 28.00 | 30/30/30/30 | 99.76 [99.64, 99.84]; 99.76 [99.64, 99.84]; 99.76 [99.64, 99.84]; 99.76 [99.64, 99.84] | 99.76 [99.64, 99.84] | 0.24 [0.16, 0.36] | [98.80, 99.70] | — |
| 0.40 | 0.30 | 28.00 | 60/60/60/60 | 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00]; 100.00 [99.96, 100.00] | 100.00 [99.96, 100.00] | 0.00 [0.00, 0.04] | [99.96, 99.99] | — |
| 0.40 | 0.30 | 28.00 | 10/20/30/40 | 97.02 [96.67, 97.34]; 99.02 [98.81, 99.20]; 99.74 [99.62, 99.82]; 99.92 [99.84, 99.96] | 96.60 [96.23, 96.94] | 3.40 [3.06, 3.77] | [95.19, 96.58] | — |
| 0.45 | 0.00 | 45.00 | 10/10/10/10 | 73.69 [72.82, 74.54]; 73.69 [72.82, 74.54]; 73.69 [72.82, 74.54]; 73.69 [72.82, 74.54] | 73.69 [72.82, 74.54] | 26.31 [25.46, 27.18] | [0.00, 73.84] | — |
| 0.45 | 0.00 | 45.00 | 30/30/30/30 | 76.34 [75.50, 77.16]; 76.34 [75.50, 77.16]; 76.34 [75.50, 77.16]; 76.34 [75.50, 77.16] | 76.34 [75.50, 77.16] | 23.66 [22.84, 24.50] | [7.64, 76.91] | — |
| 0.45 | 0.00 | 45.00 | 60/60/60/60 | 81.81 [81.04, 82.55]; 81.81 [81.04, 82.55]; 81.81 [81.04, 82.55]; 81.81 [81.04, 82.55] | 81.81 [81.04, 82.55] | 18.19 [17.45, 18.96] | [27.31, 81.83] | — |
| 0.45 | 0.00 | 45.00 | 10/20/30/40 | 73.64 [72.77, 74.49]; 74.90 [74.04, 75.74]; 76.67 [75.83, 77.49]; 78.30 [77.48, 79.10] | 56.78 [55.81, 57.75] | 43.22 [42.25, 44.19] | [4.52, 73.84] | — |
| 0.45 | 0.10 | 40.50 | 10/10/10/10 | 82.29 [81.53, 83.03]; 82.29 [81.53, 83.03]; 82.29 [81.53, 83.03]; 82.29 [81.53, 83.03] | 82.29 [81.53, 83.03] | 17.71 [16.97, 18.47] | [30.11, 82.53] | — |
| 0.45 | 0.10 | 40.50 | 30/30/30/30 | 89.67 [89.06, 90.25]; 89.67 [89.06, 90.25]; 89.67 [89.06, 90.25]; 89.67 [89.06, 90.25] | 89.67 [89.06, 90.25] | 10.33 [9.75, 10.94] | [57.12, 89.28] | — |
| 0.45 | 0.10 | 40.50 | 60/60/60/60 | 94.47 [94.00, 94.90]; 94.47 [94.00, 94.90]; 94.47 [94.00, 94.90]; 94.47 [94.00, 94.90] | 94.47 [94.00, 94.90] | 5.53 [5.10, 6.00] | [78.99, 94.75] | — |
| 0.45 | 0.10 | 40.50 | 10/20/30/40 | 82.71 [81.96, 83.44]; 86.09 [85.40, 86.75]; 88.85 [88.22, 89.45]; 91.73 [91.17, 92.25] | 73.63 [72.76, 74.48] | 26.37 [25.52, 27.24] | [49.65, 82.53] | — |
| 0.45 | 0.30 | 31.50 | 10/10/10/10 | 94.20 [93.72, 94.64]; 94.20 [93.72, 94.64]; 94.20 [93.72, 94.64]; 94.20 [93.72, 94.64] | 94.20 [93.72, 94.64] | 5.80 [5.36, 6.28] | [76.28, 94.07] | — |
| 0.45 | 0.30 | 31.50 | 30/30/30/30 | 98.84 [98.61, 99.03]; 98.84 [98.61, 99.03]; 98.84 [98.61, 99.03]; 98.84 [98.61, 99.03] | 98.84 [98.61, 99.03] | 1.16 [0.97, 1.39] | [95.75, 98.94] | — |
| 0.45 | 0.30 | 31.50 | 60/60/60/60 | 99.93 [99.86, 99.97]; 99.93 [99.86, 99.97]; 99.93 [99.86, 99.97]; 99.93 [99.86, 99.97] | 99.93 [99.86, 99.97] | 0.07 [0.03, 0.14] | [99.63, 99.91] | — |
| 0.45 | 0.30 | 31.50 | 10/20/30/40 | 94.47 [94.00, 94.90]; 97.81 [97.50, 98.08]; 98.88 [98.65, 99.07]; 99.48 [99.32, 99.60] | 93.20 [92.69, 93.68] | 6.80 [6.32, 7.31] | [90.06, 94.07] | — |
| 0.50 | 0.00 | 50.00 | 10/10/10/10 | 62.40 [61.45, 63.34]; 62.40 [61.45, 63.34]; 62.40 [61.45, 63.34]; 62.40 [61.45, 63.34] | 62.40 [61.45, 63.34] | 37.60 [36.66, 38.55] | [0.00, 62.30] | — |
| 0.50 | 0.00 | 50.00 | 30/30/30/30 | 56.95 [55.98, 57.92]; 56.95 [55.98, 57.92]; 56.95 [55.98, 57.92]; 56.95 [55.98, 57.92] | 56.95 [55.98, 57.92] | 43.05 [42.08, 44.02] | [0.00, 57.22] | — |
| 0.50 | 0.00 | 50.00 | 60/60/60/60 | 54.71 [53.73, 55.68]; 54.71 [53.73, 55.68]; 54.71 [53.73, 55.68]; 54.71 [53.73, 55.68] | 54.71 [53.73, 55.68] | 45.29 [44.32, 46.27] | [0.00, 55.13] | — |
| 0.50 | 0.00 | 50.00 | 10/20/30/40 | 62.46 [61.51, 63.40]; 58.64 [57.67, 59.60]; 56.67 [55.70, 57.64]; 55.17 [54.19, 56.14] | 36.22 [35.28, 37.17] | 63.78 [62.83, 64.72] | [0.00, 56.27] | — |
| 0.50 | 0.10 | 45.00 | 10/10/10/10 | 75.04 [74.18, 75.88]; 75.04 [74.18, 75.88]; 75.04 [74.18, 75.88]; 75.04 [74.18, 75.88] | 75.04 [74.18, 75.88] | 24.96 [24.12, 25.82] | [0.00, 73.84] | — |
| 0.50 | 0.10 | 45.00 | 30/30/30/30 | 77.07 [76.24, 77.88]; 77.07 [76.24, 77.88]; 77.07 [76.24, 77.88]; 77.07 [76.24, 77.88] | 77.07 [76.24, 77.88] | 22.93 [22.12, 23.76] | [7.64, 76.91] | — |
| 0.50 | 0.10 | 45.00 | 60/60/60/60 | 82.02 [81.26, 82.76]; 82.02 [81.26, 82.76]; 82.02 [81.26, 82.76]; 82.02 [81.26, 82.76] | 82.02 [81.26, 82.76] | 17.98 [17.24, 18.74] | [27.31, 81.83] | — |
| 0.50 | 0.10 | 45.00 | 10/20/30/40 | 73.83 [72.96, 74.68]; 75.22 [74.36, 76.06]; 77.10 [76.27, 77.91]; 78.58 [77.76, 79.37] | 56.92 [55.95, 57.89] | 43.08 [42.11, 44.05] | [4.52, 73.84] | — |
| 0.50 | 0.30 | 35.00 | 10/10/10/10 | 90.79 [90.21, 91.34]; 90.79 [90.21, 91.34]; 90.79 [90.21, 91.34]; 90.79 [90.21, 91.34] | 90.79 [90.21, 91.34] | 9.21 [8.66, 9.79] | [62.03, 90.51] | — |
| 0.50 | 0.30 | 35.00 | 30/30/30/30 | 97.06 [96.71, 97.37]; 97.06 [96.71, 97.37]; 97.06 [96.71, 97.37]; 97.06 [96.71, 97.37] | 97.06 [96.71, 97.37] | 2.94 [2.63, 3.29] | [87.97, 96.99] | — |
| 0.50 | 0.30 | 35.00 | 60/60/60/60 | 99.53 [99.38, 99.65]; 99.53 [99.38, 99.65]; 99.53 [99.38, 99.65]; 99.53 [99.38, 99.65] | 99.53 [99.38, 99.65] | 0.47 [0.35, 0.62] | [97.64, 99.41] | — |
| 0.50 | 0.30 | 35.00 | 10/20/30/40 | 90.92 [90.34, 91.47]; 94.70 [94.24, 95.12]; 97.16 [96.82, 97.47]; 98.24 [97.96, 98.48] | 87.31 [86.64, 87.95] | 12.69 [12.05, 13.36] | [80.45, 90.51] | — |
| 0.55 | 0.00 | 55.00 | 10/10/10/10 | 49.20 [48.22, 50.18]; 49.20 [48.22, 50.18]; 49.20 [48.22, 50.18]; 49.20 [48.22, 50.18] | 49.20 [48.22, 50.18] | 50.80 [49.82, 51.78] | [0.00, 49.56] | — |
| 0.55 | 0.00 | 55.00 | 30/30/30/30 | 35.77 [34.84, 36.71]; 35.77 [34.84, 36.71]; 35.77 [34.84, 36.71]; 35.77 [34.84, 36.71] | 35.77 [34.84, 36.71] | 64.23 [63.29, 65.16] | [0.00, 35.52] | — |
| 0.55 | 0.00 | 55.00 | 60/60/60/60 | 26.15 [25.30, 27.02]; 26.15 [25.30, 27.02]; 26.15 [25.30, 27.02]; 26.15 [25.30, 27.02] | 26.15 [25.30, 27.02] | 73.85 [72.98, 74.70] | [0.00, 25.76] | — |
| 0.55 | 0.00 | 55.00 | 10/20/30/40 | 49.93 [48.95, 50.91]; 41.12 [40.16, 42.09]; 35.30 [34.37, 36.24]; 31.73 [30.82, 32.65] | 18.86 [18.11, 19.64] | 81.14 [80.36, 81.89] | [0.00, 31.56] | — |
| 0.55 | 0.10 | 49.50 | 10/10/10/10 | 63.39 [62.44, 64.33]; 63.39 [62.44, 64.33]; 63.39 [62.44, 64.33]; 63.39 [62.44, 64.33] | 63.39 [62.44, 64.33] | 36.61 [35.67, 37.56] | [0.00, 63.53] | — |
| 0.55 | 0.10 | 49.50 | 30/30/30/30 | 59.77 [58.81, 60.73]; 59.77 [58.81, 60.73]; 59.77 [58.81, 60.73]; 59.77 [58.81, 60.73] | 59.77 [58.81, 60.73] | 40.23 [39.27, 41.19] | [0.00, 59.38] | — |
| 0.55 | 0.10 | 49.50 | 60/60/60/60 | 58.73 [57.76, 59.69]; 58.73 [57.76, 59.69]; 58.73 [57.76, 59.69]; 58.73 [57.76, 59.69] | 58.73 [57.76, 59.69] | 41.27 [40.31, 42.24] | [0.00, 58.19] | — |
| 0.55 | 0.10 | 49.50 | 10/20/30/40 | 64.31 [63.37, 65.24]; 61.29 [60.33, 62.24]; 59.54 [58.57, 60.50]; 59.20 [58.23, 60.16] | 38.76 [37.81, 39.72] | 61.24 [60.28, 62.19] | [0.00, 58.76] | — |
| 0.55 | 0.30 | 38.50 | 10/10/10/10 | 86.07 [85.38, 86.73]; 86.07 [85.38, 86.73]; 86.07 [85.38, 86.73]; 86.07 [85.38, 86.73] | 86.07 [85.38, 86.73] | 13.93 [13.27, 14.62] | [43.10, 85.77] | — |
| 0.55 | 0.30 | 38.50 | 30/30/30/30 | 92.79 [92.27, 93.28]; 92.79 [92.27, 93.28]; 92.79 [92.27, 93.28]; 92.79 [92.27, 93.28] | 92.79 [92.27, 93.28] | 7.21 [6.72, 7.73] | [71.71, 92.93] | — |
| 0.55 | 0.30 | 38.50 | 60/60/60/60 | 97.14 [96.79, 97.45]; 97.14 [96.79, 97.45]; 97.14 [96.79, 97.45]; 97.14 [96.79, 97.45] | 97.14 [96.79, 97.45] | 2.86 [2.55, 3.21] | [89.59, 97.40] | — |
| 0.55 | 0.30 | 38.50 | 10/20/30/40 | 85.85 [85.15, 86.52]; 89.92 [89.31, 90.49]; 92.69 [92.16, 93.18]; 94.75 [94.30, 95.17] | 79.17 [78.36, 79.95] | 20.83 [20.05, 21.64] | [63.63, 85.77] | — |
| 0.60 | 0.00 | 60.00 | 10/10/10/10 | 36.03 [35.09, 36.98]; 36.03 [35.09, 36.98]; 36.03 [35.09, 36.98]; 36.03 [35.09, 36.98] | 36.03 [35.09, 36.98] | 63.97 [63.02, 64.91] | [0.00, 36.69] | — |
| 0.60 | 0.00 | 60.00 | 30/30/30/30 | 17.69 [16.95, 18.45]; 17.69 [16.95, 18.45]; 17.69 [16.95, 18.45]; 17.69 [16.95, 18.45] | 17.69 [16.95, 18.45] | 82.31 [81.55, 83.05] | [0.00, 17.54] | — |
| 0.60 | 0.00 | 60.00 | 60/60/60/60 | 7.00 [6.52, 7.52]; 7.00 [6.52, 7.52]; 7.00 [6.52, 7.52]; 7.00 [6.52, 7.52] | 7.00 [6.52, 7.52] | 93.00 [92.48, 93.48] | [0.00, 7.46] | — |
| 0.60 | 0.00 | 60.00 | 10/20/30/40 | 36.67 [35.73, 37.62]; 24.56 [23.73, 25.41]; 17.71 [16.97, 18.47]; 12.71 [12.07, 13.38] | 6.91 [6.43, 7.42] | 93.09 [92.58, 93.57] | [0.00, 12.98] | — |
| 0.60 | 0.10 | 54.00 | 10/10/10/10 | 52.68 [51.70, 53.66]; 52.68 [51.70, 53.66]; 52.68 [51.70, 53.66]; 52.68 [51.70, 53.66] | 52.68 [51.70, 53.66] | 47.32 [46.34, 48.30] | [0.00, 52.16] | — |
| 0.60 | 0.10 | 54.00 | 30/30/30/30 | 39.19 [38.24, 40.15]; 39.19 [38.24, 40.15]; 39.19 [38.24, 40.15]; 39.19 [38.24, 40.15] | 39.19 [38.24, 40.15] | 60.81 [59.85, 61.76] | [0.00, 39.73] | — |
| 0.60 | 0.10 | 54.00 | 60/60/60/60 | 31.52 [30.62, 32.44]; 31.52 [30.62, 32.44]; 31.52 [30.62, 32.44]; 31.52 [30.62, 32.44] | 31.52 [30.62, 32.44] | 68.48 [67.56, 69.38] | [0.00, 31.06] | — |
| 0.60 | 0.10 | 54.00 | 10/20/30/40 | 52.58 [51.60, 53.56]; 45.66 [44.69, 46.64]; 39.85 [38.89, 40.81]; 36.17 [35.23, 37.12] | 21.71 [20.91, 22.53] | 78.29 [77.47, 79.09] | [0.00, 36.24] | — |
| 0.60 | 0.30 | 42.00 | 10/10/10/10 | 79.22 [78.41, 80.00]; 79.22 [78.41, 80.00]; 79.22 [78.41, 80.00]; 79.22 [78.41, 80.00] | 79.22 [78.41, 80.00] | 20.78 [20.00, 21.59] | [19.36, 79.84] | — |
| 0.60 | 0.30 | 42.00 | 30/30/30/30 | 85.58 [84.88, 86.25]; 85.58 [84.88, 86.25]; 85.58 [84.88, 86.25]; 85.58 [84.88, 86.25] | 85.58 [84.88, 86.25] | 14.42 [13.75, 15.12] | [43.24, 85.81] | — |
| 0.60 | 0.30 | 42.00 | 60/60/60/60 | 91.95 [91.40, 92.47]; 91.95 [91.40, 92.47]; 91.95 [91.40, 92.47]; 91.95 [91.40, 92.47] | 91.95 [91.40, 92.47] | 8.05 [7.53, 8.60] | [66.59, 91.65] | — |
| 0.60 | 0.30 | 42.00 | 10/20/30/40 | 79.07 [78.26, 79.86]; 82.69 [81.94, 83.42]; 86.40 [85.71, 87.06]; 88.31 [87.67, 88.93] | 67.84 [66.92, 68.75] | 32.16 [31.25, 33.08] | [36.76, 79.84] | — |

Fine dello studio preregistrato. Nessuna modifica automatica del Discovery Gate.
