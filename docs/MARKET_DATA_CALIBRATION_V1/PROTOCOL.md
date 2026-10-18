# Protocollo pre-registrato — Market Data Calibration V1

Scritto e committato **prima** della prima finestra pubblica. Il piano macchina è [PLAN.json](PLAN.json), il cui
SHA-256 viene registrato in ogni riga del ledger. Il checkout deve restare pulito e alla stessa HEAD per tutta la
campagna; l'orchestratore rifiuta altrimenti.

## Trattamenti

| | Campionamento | Tolleranza markout | Osservazione | Warm-up massimo nominale | Tentativi nominali |
|---|---:|---:|---:|---:|---:|
| A (baseline) | 500 ms | 250 ms | 120 s | 60 s (120 tentativi) | 240 |
| C (candidato) | 200 ms | 250 ms | 120 s | 60 s (300 tentativi) | 600 |

Stesso strumento (`ZK/USDT`), stessi filtri, soglie, configurazione del Selector (SHA nel piano), limiti di freshness
(2.000 ms per ticker, depth e flow), `max_gap_seconds` 1 s, telemetria attiva, scheduler a sleep relativo invariato.
Il warm-up di 60 s è un budget nominale di sleep (`--experimental-warmup-seconds 60`), non una deadline wall.
Si osserva un solo strumento alla volta, con un solo observer alla volta.

Sequenza dichiarata: `block1` A1-C1-C2-A2, `block2` C3-A3-A4-C4 (ordine inverso), `block3` A5-C5-C6-A6. Budget
massimo di 12 finestre, contando anche quelle fallite. Nessuna finestra viene ripetuta o sostituita.

## Qualifica di una finestra

Una finestra è **QUALIFIED** solo se sono vere tutte queste condizioni:
- il runner esce con codice 0;
- la sessione nativa è `COMPLETE`;
- la telemetria è `COMPLETE`;
- il readout `temporal_sampling_diagnostic` è `COMPLETE_OFFLINE_READOUT`, con il digest della sua acquisizione;
- risorse ed evidenze sono entro il budget.

Qualsiasi altro esito viene conservato come evidenza diagnostica, con la sua classe, e non entra nel confronto.

**Arresto automatico:**
- errore di runner, telemetria o readout;
- ammissione fallita;
- risorse oltre il budget;
- 2 fallimenti di bootstrap o warm-up consecutivi.

**Prosecuzione oltre `block1`:** solo se le 4 finestre del blocco hanno prodotto JSON, telemetria e readout
verificabili, comprese quelle eventualmente non qualificate per cause di mercato documentate.

## Budget di risorse dichiarati (per finestra, questo host)

- Picco di working set del processo runner ≤ 1 GiB.
- CPU del processo ≤ 50% del tempo wall.
- Evidenze ≤ 64 MiB.

## Misure (dal readout; nessuna nuova formula)

| Gruppo | Misura |
|---|---|
| Precisione temporale | lag dei match markout accettati a 1 s e 5 s (p50/p95) per lato; intervalli wall fra record (p95, gap > 1 s) |
| Freshness | rifiuti per causa (multicausa), età di ticker, depth e flow (p50/p95/p99/max) |
| Scheduling | oversleep p95, deriva cumulativa finale e per tentativo, corpo del loop, callback, record |
| Informazione | record accettati per secondo; quota di record accettati con un nuovo watch return ticker/depth/trade; snapshot identici consecutivi |
| Coverage | coverage nativa e intersezione (riportate, **non criterio di decisione**) |
| Markout | proxy grezzi, match e campioni post-fill BID/ASK a 1 e 5 s con tolleranza 250 ms (riportati, **non criterio**) |
| Costi | CPU e picco RAM del runner, byte di evidenza, tempo wall |

## Regola di decisione (fissata prima dei risultati)

L'unità di confronto è il **blocco**: media C del blocco contro media A dello stesso blocco, solo con finestre
QUALIFIED e solo se il blocco ha almeno una finestra qualificata per trattamento. C è raccomandabile solo se,
**in ogni blocco qualificato** e con almeno 2 blocchi qualificati, valgono tutte queste condizioni:

1. **Precisione temporale migliore:** p95 del lag dei match markout a 1 s (lati aggregati) e p95 dell'intervallo
   wall fra record accettati, entrambi più bassi per C.
2. **Più informazione nuova:** il numero di record accettati al secondo con un nuovo watch return è più alto per C.
3. **Costi sostenibili:** ogni finestra C rispetta il budget dichiarato.
4. **Affidabilità non peggiore:** C non ha più fallimenti di bootstrap o warm-up né più finestre non qualificate di A.
5. **Integrità:** tutti i readout delle finestre confrontate sono completi.

Se il segno di un criterio non è coerente fra i blocchi, l'esito è **"non dimostrato"**. Coverage, PASS del Selector e
markout positivi non contano da soli. L'aumento degli snapshot identici è un costo informativo e viene riportato;
non è decisivo, a meno che non cresca anche il tasso di informazione nuova.

**Limiti dichiarati:**
- con 3 blocchi un test dei segni unilaterale non scende sotto p = 0,125: anche un esito coerente è un'indicazione,
  non una prova statistica;
- le finestre avvengono in momenti diversi, quindi nessuna attribuzione causale alla sola cadenza;
- nessun cambio di default discende da questa campagna.

## Correzioni durante la campagna

Nessuna modifica al codice o alla configurazione durante la campagna. Un difetto trovato viene riprodotto con un
test e corretto dopo la campagna. Se la correzione cambia la semantica dell'acquisizione, i dati raccolti prima e
dopo sono trattamenti distinti e non vengono aggregati. Senza budget residuo per una validazione indipendente, la
correzione resta "candidata".
