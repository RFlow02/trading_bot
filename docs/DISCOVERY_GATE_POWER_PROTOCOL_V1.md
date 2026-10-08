# Discovery Gate D — protocollo di potenza v1

Preregistrazione del 2026-10-08. Repository `RFlow02/trading_bot`, branch
`master`, HEAD iniziale `e19b7f43c012b56c3f975e13a11446b10ff07be5`.
Python 3.14.7; baseline offline verificata: **2647/2647**.

Questo studio quantifica esclusivamente la capacità discriminante del criterio D
di `DISCOVERY_GATE_V1` sotto ipotesi sintetiche. Non è una validazione economica
del market making, un backtest o una validazione Paper. Non misura MEXC.

## 1. Contratto verificato prima della preregistrazione

Riferimenti al codice nell'HEAD iniziale, che rimane invariato:

| File e righe | Contratto effettivo |
| --- | --- |
| `pair_selection/selector_files/pair_metrics_updated.py:890–898` | `negative_ratio()` conta solo `value < 0` e divide per `len(values)`; zero, compreso -0.0, resta nel denominatore. Una sequenza vuota o `None` restituisce `None`. |
| stesso file:17–23, 755–778, 841–870 | Prezzi mancanti, non finiti o non positivi e lati invalidi producono `None` nei calcoli di markout/entry edge; il movimento post-fill è markout meno entry edge, oppure `None` se uno è mancante. |
| `research/research_files/quote_distance_fill_proxy.py:472–492` | Il futuro book deve essere disponibile, entro 250 ms dal target, successivo al trade e compatibile con generazione/lineage; altrimenti il futuro è mancante. Gli orizzonti sono 1s e 5s. |
| stesso file:286–291, 463–469 | Le distribuzioni omettono `None` e sollevano `ValueError` per risultati non finiti. Non vengono silenziosamente filtrati NaN/inf da un report riuscito. |
| `research/research_files/quote_distance_fill_proxy_v2_r1.py:394–397, 452–456` | Per `ALL`, il denominatore è il numero di movimenti post-fill diversi da `None` a quel lato/orizzonte; questo stesso elenco alimenta il rapporto negativo. |
| `research/research_files/quote_distance_fill_proxy_v2_r2.py:541, 550–554` | R2 aggiunge i markout e delega le metriche `sides[side].ALL` a R1. Queste sono le metriche consumate dal gate. |
| stesso file:411–428 | Anche le metriche per classe di evidenza omettono `None`, conservano zero e usano `len(values)`; non sostituiscono le metriche `ALL` del gate. |
| `research/research_files/discovery_gate.py:20, 24, 155–164` | Floor 10 per lato/orizzonte; soglia negativa letta da `GATE_CONFIG["max_negative_post_fill_ratio"]`, attualmente 0.50. D fallisce se e solo se il rapporto valido è **maggiore** della soglia. La parità passa. |

Precisazione: `negative_ratio()` non è di per sé un filtro di finitezza, malgrado
la sua docstring. Il suo contratto di input è una sequenza di numeri finiti;
l'esclusione dei mancanti e il controllo dei non finiti sono nei chiamanti.
Non gli passeremo NaN, inf o `None` come osservazioni sintetiche. Il contratto
operativo dei report R2 riusciti coincide con quello richiesto per lo studio.

Sono stati ispezionati i test esistenti del gate (parità, rapporto sopra soglia,
floor ed evidenza mancante) e R2 (denominatori validi per classe di evidenza).
Il denominatore non è il numero totale di fill né il numero di movimenti nonzero.

## 2. Modello trivalente e classificazione

Ogni osservazione valida ha tre esiti: negativo (-1), zero (0), positivo (+1).
I numeri sono etichette di segno, non magnitudini in bps.

```
z = P(movimento == 0)
q = P(negativo | movimento != 0)
p_neg = (1-z) * q
p_zero = z
p_pos = (1-z) * (1-q)
```

Con `z=1`, q è solo un parametro nominale del generatore: la probabilità
condizionata su un evento di probabilità zero non è identificabile.
L'ipotesi nulla di simmetria dei segni è `q=0.50`, non necessariamente
`p_neg=0.50`. Con `z=0.30`, sotto questa nulla `p_neg=0.35`.
Questa identità non costituisce vantaggio economico.

| q | Etichetta preregistrata | Quantità diagnostica |
| --- | --- | --- |
| <= 0.40 | Favorevole rispetto allo sbilanciamento dei segni | P(D rifiuta) |
| 0.45 | Fascia intermedia, senza etichetta favorevole/sfavorevole | PASS e rifiuto descrittivi |
| 0.50 | Nulla di simmetria dei segni | P(D passa) |
| > 0.50 | Prevalenza di movimenti negativi | P(D passa) |

Questi sono errori rispetto a etichette sintetiche preregistrate, non false
positive/negative economiche. Anche uno scenario favorevole può non essere
profittevole dopo spread, fill, inventory risk e costi.

## 3. Griglia congelata

```
q = [0.35, 0.40, 0.45, 0.50, 0.55, 0.60]
z = [0.00, 0.10, 0.30]
ordine celle = [BID 1s, BID 5s, ASK 1s, ASK 5s]
profili n = [10,10,10,10], [30,30,30,30], [60,60,60,60], [10,20,30,40]
```

Il floor 10 deriva dalla configurazione congelata. Sono numerosità ipotetiche,
non frequenze osservate sui mercati reali. Tutte le osservazioni generate sono
valide: la mancanza di evidenza non viene simulata. q e z sono uguali nelle
quattro celle. All'interno di una cella le posizioni sono IID; non vengono
simulate autocorrelazione temporale, sovrapposizione dei fill o selezione dei fill.

## 4. Dipendenza preregistrata

Trasformazione di un uniforme U in [0,1): negativo se `U < p_neg`, zero se
`p_neg <= U < p_neg+z`, positivo altrimenti. Ripetizioni e posizioni sono
indipendenti; la dipendenza riguarda solo celle nella stessa posizione.

**A — INDEPENDENT.** Celle indipendenti. Risultati di studio solo analitici:
il PASS congiunto è il prodotto delle quattro probabilità marginali.

**B — MIXED.** Parametro sintetico fisso `alpha=0.50`. A ogni posizione j si
estrae un uniforme condiviso U_j. Per ogni cella ancora attiva, in ordine fisso,
si estraggono un uniforme selettore S_ij e un uniforme indipendente V_ij,
anche quando V_ij non sarà usato. Si usa U_j se `S_ij < alpha`, V_ij altrimenti.
Con uguali marginali non degeneri, la correlazione degli indicatori negativi
alla stessa posizione è alpha²=0.25, non alpha=0.50. Non è una correlazione
stimata sui dati. Le lunghezze diverse usano solo le proprie posizioni.

**C — PERFECT.** Ogni replica estrae una sequenza condivisa di uniformi lunga
`max(n_i)`; ogni cella usa il prefisso lungo n_i. Con numerosità e marginali
uguali gli esiti sono identici e il PASS congiunto coincide con quello di una
cella. Con n diversi si riporta la simulazione, senza assumere questa uguaglianza.

I tre modelli sono scenari di sensibilità, non stime della dipendenza osservata
né automaticamente limiti universali. Separatamente si calcolano i limiti
teorici di Fréchet, usando le marginali **analitiche**, non quelle MC rumorose:

```
lower = max(0, sum(p_i) - 3)
upper = min(p_i)
```

## 5. Benchmark esatto e budget Monte Carlo

Per ciascuna cella, con t letto dalla configurazione congelata:

```
P(PASS_i) = sum(comb(n_i,k) * p_neg**k * (1-p_neg)**(n_i-k)
                per k intero in [0,n_i] tale che k/n_i <= t)
P(PASS_D | indipendenza) = prodotto_i P(PASS_i)
P(rifiuto_D) = 1 - P(PASS_D)
```

Alla soglia attuale 0.50, il limite è floor(n_i/2), ma il programma deve
determinare l'accettazione con la soglia di `GATE_CONFIG`, senza hardcoding.
La somma binomiale viene valutata con aritmetica razionale dei parametri decimali
e poi convertita in float per presentazione. Il confronto `k/n_i <= t` mantiene
la semantica numerica del rapporto effettivo del gate.

72 combinazioni q/z/profilo, tre modelli: **216 righe** di risultato.
Solo B e C sono simulati: **144 scenari, 10000 repliche ciascuno**.
Seed globale congelato: **20261008**. Nessun tuning adattivo o arresto opzionale.
I benchmark analitici non richiedono Monte Carlo.

Ogni scenario ha un `random.Random` locale, inizializzato dall'intero big-endian
dei 32 byte SHA-256 della stringa UTF-8 canonica:

```
DISCOVERY_GATE_D_POWER_V1|20261008|q=Q.QQ|z=Z.ZZ|n=N1,N2,N3,N4|model=MODEL
```

q/z hanno due decimali; nessuno spazio; MODEL è MIXED o PERFECT.
Il seed non dipende dal `hash()` Python, da clock, processi o ordine di esecuzione.
I test possono usare piccoli n e budget inferiori per verificare gli algoritmi;
questi esercizi deterministici non sono risultati dello studio.

Per ogni scenario MC si conservano conteggi e PASS marginali/congiunto,
rifiuto congiunto e intervalli Wilson bilaterali al 95% per ogni PASS;
l'intervallo del rifiuto è il complemento di quello del PASS congiunto.
La costante normale è `NormalDist().inv_cdf(0.975)`. Sono intervalli puntuali,
non simultanei sulla griglia, e descrivono solo errore MC, non incertezza sui
parametri reali. Nei risultati analitici l'incertezza MC è non applicabile.

## 6. Sentinelle e arresto dello studio

Entrambe usano MIXED e il profilo `[10,20,30,40]`:

| Sentinella | Parametri | Criterio diagnostico strettamente maggiore di 20% |
| --- | --- | --- |
| S1 — sensibilità | q=0.35, z=0.00 | Stima P(rifiuto_D)>0.20: `LIMITED_SENSITIVITY_AT_SENTINEL` |
| S2 — permissività sotto simmetria | q=0.50, z=0.30 | Stima P(PASS_D)>0.20: `TIE_DRIVEN_PERMISSIVENESS_AT_SENTINEL` |

L'alert segue la stima puntuale. Se il relativo intervallo Wilson include o
tocca 0.20, la conclusione è marcata `NEAR_CRITERION` (non stabile al livello
di incertezza MC scelto); altrimenti `STABLE_MC`. Non si generano altre repliche
per risolvere tale incertezza. Il 20% è diagnostico dello studio, non un parametro
del gate o di trading. Riportare sempre stima, intervallo e stato di stabilità.

Uno o entrambi gli alert suggeriscono una review metodologica, senza modificare
il gate, aprire campagne o alterare quelle correnti. Nessun alert non prova edge.

## 7. Interpretazione, verifiche e integrità

D è una sola condizione: il PASS completo richiede anche median post-fill move,
touch-supported fill ratio, release ratio, blocked fraction, qualità e
completezza dell'evidenza. Per gli stessi dati e la stessa definizione di PASS:
`P(PASS intero gate) <= P(PASS criterio D)`. Il secondo non stima il primo.
Nessuna inferenza su P&L, edge o frequenza reale dei pareggi è autorizzata.

Per applicare lo studio ai dati servirebbero osservazioni sincronizzate per
fill/lato/orizzonte, validità e motivi di esclusione, z e q per cella, numerosità
effettive e dipendenza fra celle e nel tempo. Magnitudini, costi e altri criteri
del gate richiederebbero analisi distinta; questo protocollo non li valuta.

Prima dell'implementazione, review interna e commit del solo documento:
`docs(research): preregister discovery gate D power protocol`.
Dopo il commit il protocollo resta identico; un errore bloccante impone STOP,
non una correzione retroattiva guidata dai risultati.

Implementazione compatta con sola libreria standard e lettura del gate esistente;
nessun I/O di registry/capture/exchange, clock o rete. Test deterministici su
estremi q/z, zeri, parità, pari/dispari, enumerazione trivalente per piccoli n,
profilo eterogeneo, prodotto indipendente, prefissi condivisi, probabilità e
Fréchet, sentinelle, seed/processi, assenza di I/O e immutabilità di GATE_CONFIG.
Eseguire pytest senza cache, ripetere in processi con hash seed 0 e 12345,
quindi `python -B run_tests.py`; i 2647 test preesistenti devono restare verdi.

Secondo commit solo simulatore, nuovi test e risultati:
`research: quantify discovery gate D statistical power offline`.
Solo i quattro file autorizzati; modifiche locali preesistenti preservate.
Gate, R2, prescreen, TTL, batch, registry, campagne, capture, OMS/Paper/Risk,
roadmap e output storici invariati. Nessuna rete, ordine, nuova strategia,
Recovery, gate v2 o push. Arresto dopo risultati, verifica e due commit.
