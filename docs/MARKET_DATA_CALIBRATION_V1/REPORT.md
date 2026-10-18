# Market Data Calibration V1 — valutazione tecnica A (500 ms) vs C (200 ms)

Branch `research/autonomous-market-data-calibration-v1`.
- Campagna congelata su `e7182fe` (piano, protocollo e codice committati e pubblicati prima della prima finestra).
- Analisi su `5846450`.
- Dati pubblici MEXC, solo `ZK/USDT`; nessuna credenziale, nessun ordine, nessuna Paper.
- 18/10/2026, 12:25–12:59 UTC (domenica), stesso host e runtime.

## Risposta breve

**Quale configurazione misura il mercato con maggiore fedeltà temporale, restando affidabile, sostenibile e integra?**

- **Su ogni dimensione misurabile, in ciascuno dei tre blocchi, C (200 ms) misura meglio di A (500 ms).**
  - Intervalli fra record più regolari: p95 0,216 s contro 1,0–2,6 s.
  - Più stati di mercato distinti al secondo.
  - Molti più proxy di fill trasformati in markout validi a 1 s: 22 su 29 contro 11 su 30.
  - Costo di CPU praticamente identico, RAM invariata e circa 2,2 volte i byte di evidenza.
  - Affidabilità identica: 12 finestre su 12 qualificate, nessun problema di bootstrap.
- **Secondo la regola pre-registrata l'esito formale è `INSUFFICIENT_EVIDENCE`.** Nel blocco 3 le due finestre A non
  hanno prodotto nessun markout valido a 1 s, quindi il criterio del lag è non misurabile in quel blocco. La regola
  richiede l'accordo in ogni blocco qualificato.
- **Raccomandazione:** C è il **candidato** da qualificare con l'esperimento minimo descritto in fondo. A resta il
  default operativo: nessuna promozione automatica.
- **Il limite principale non è la cadenza ma il campione.** ZK ha prodotto 4–6 proxy di fill per finestra, troppo pochi
  per stimare con precisione la distribuzione dei markout.

## 1. Tutte le finestre

| # | Finestra | Classe | Accettati / tentativi | Coverage nativa | Rifiuti DEPTH_STALE | Età depth p95 / max (ms) | Warm-up (s / tentativi) | Wall runner (s) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 1 | A1 | QUALIFIED | 185/240 | 0,728 | 55 (22,9%) | 6.096 / 9.153 | 40,8 / 80 | 174,5 |
| 2 | C1 | QUALIFIED | 548/600 | 0,912 | 52 (8,7%) | 2.707 / 5.745 | 30,9 / 150 | 165,4 |
| 3 | C2 | QUALIFIED | 555/600 | 0,931 | 45 (7,5%) | 2.219 / 3.671 | 31,6 / 154 | 166,4 |
| 4 | A2 | QUALIFIED | 189/240 | 0,745 | 51 (21,3%) | 5.162 / 9.437 | 32,1 / 63 | 165,9 |
| 5 | C3 | QUALIFIED | 432/600 | 0,708 | 168 (28,0%) | 6.558 / 10.985 | 16,9 / 81 | 150,7 |
| 6 | A3 | QUALIFIED | 163/240 | 0,619 | 77 (32,1%) | 8.103 / 12.180 | 20,9 / 41 | 154,6 |
| 7 | A4 | QUALIFIED | 171/240 | 0,688 | 69 (28,8%) | 6.947 / 10.462 | 33,6 / 66 | 167,3 |
| 8 | C4 | QUALIFIED | 449/600 | 0,738 | 151 (25,2%) | 6.288 / 10.657 | 24,1 / 118 | 159,0 |
| 9 | A5 | QUALIFIED | 145/240 | 0,555 | 95 (39,6%) | 7.473 / 11.992 | 31,1 / 61 | 164,6 |
| 10 | C5 | QUALIFIED | 396/600 | 0,657 | 204 (34,0%) | 10.096 / 16.228 | 30,1 / 147 | 164,4 |
| 11 | C6 | QUALIFIED | 417/600 | 0,699 | 183 (30,5%) | 9.892 / 16.039 | 42,3 / 207 | 176,2 |
| 12 | A6 | QUALIFIED | 185/240 | 0,728 | 55 (22,9%) | 7.504 / 13.644 | 10,7 / 21 | 144,2 |

- **Esiti:** nessun FAIL, PARTIAL o UNAVAILABLE.
- **Integrità di ogni finestra:**
  - runner con exit 0, sessione nativa `COMPLETE` e telemetria `COMPLETE`;
  - readout `COMPLETE_OFFLINE_READOUT` con lo SHA-256 della propria acquisizione, compresa la riconciliazione dei
    contatori nativi e del buffer;
  - nessuna riga persa.
- **Budget:** 12 finestre usate su 12 autorizzate; nessuna ripetuta o sostituita.

## 2. Confronto A/C per blocco (unità pre-registrata)

| Misura (media dei trattamenti nel blocco) | Blocco 1 A → C | Blocco 2 A → C | Blocco 3 A → C |
|---|---|---|---|
| Lag p95 dei markout a 1 s, lati aggregati (ms) | 168 → **151** | 235 → **161** | non misurabile → 112 |
| p95 dell'intervallo wall fra record (s) | 1,258 → **0,216** | 1,279 → **0,216** | 1,785 → **0,216** |
| Record con nuovo watch return / s (criterio 2) | 1,52 → **4,47** | 1,36 → **3,58** | 1,34 → **3,30** |
| Snapshot **distinti** / s (secondaria) | 0,49 → **1,00** | 0,55 → **0,76** | 0,50 → **0,66** |
| Finestre non qualificate | 0 / 0 | 0 / 0 | 0 / 0 |

Esito per criterio: nei blocchi 1 e 2 tutti i criteri sono a favore di C. Nel blocco 3 sono a favore di C tutti tranne
il lag a 1 s, non misurabile per A. Verdetto formale: **`INSUFFICIENT_EVIDENCE`**.

**Il criterio 2 è saturo.** Il ticker restituisce a ogni tentativo, quindi «con nuovo watch return» vale per il 100%
dei record accettati e il criterio misura soltanto il tasso di record accettati. È un difetto del mio disegno
pre-registrato. L'ho lasciato invariato e lo affianco alla misura secondaria degli snapshot distinti.

**Markout validi a 1 s, tolleranza 250 ms:**

| | A | C |
|---|---:|---:|
| Proxy di fill grezzi totali (6 finestre) | 30 | 29 |
| Post-fill validi a 1 s (BID+ASK) | **11 (37%)** | **22 (76%)** |
| Post-fill validi a 5 s | 10 (33%) | 18 (62%) |
| Per blocco, validi a 1 s / grezzi | 7/11, 4/10, 0/9 | 9/10, 6/9, 7/10 |

Il meccanismo è geometrico e identificabile. Con passo 500 ms, un mid entro ±250 ms dal target esiste solo per circa
metà delle fasi; con passo 200 ms esiste sempre (FUTURE_ACQUISITION_PROTOCOL: 50% contro 100%, ideale). I tassi
osservati (37% e 76%) sono inferiori a quel limite ideale per colpa dei buchi stale. È l'unico guadagno di
informazione utile direttamente misurabile su questi dati.

## 3. Variabilità fra finestre e robustezza al periodo

- **Il mercato è cambiato durante la campagna.** La frazione di rifiuti `DEPTH_STALE` cresce nel tempo per entrambi i
  trattamenti: circa 22% per A e 8% per C nel blocco 1, poi 29–40% per A e 25–34% per C nei blocchi 2–3. La depth p95
  di C sale da 2,2–2,7 s a 10 s.
- **Coverage:** la differenza di coverage fra A e C del blocco 1 (circa 0,74 contro 0,92) non si ripete nei blocchi 2–3
  (circa 0,62–0,74 contro 0,66–0,74). Va attribuita in parte al regime di mercato del momento, non alla cadenza.
  Coerente con l'avvertenza iniziale: non è un criterio.
- **Differenze stabili:** l'intervallo fra record, gli snapshot distinti al secondo e la quota di proxy convertiti in
  markout hanno lo stesso segno in tutti e tre i blocchi, compreso il blocco 2 in ordine inverso C-A-A-C. Quindi non
  dipendono dalla posizione della finestra nel blocco.
- **Stima dell'effetto:** è debole. Con 3 blocchi un test dei segni unilaterale non scende sotto p = 0,125, e i
  conteggi dei markout sono a una cifra per finestra.

## 4. Cause dei problemi di freshness

- **L'unica causa osservata in 12 finestre è `DEPTH_STALE`.** Ticker e flow hanno età p95 di circa 100–110 ms. Non
  compaiono mai clock mancanti o futuri, book non consumabili o rifiuti di record.
- **L'età della depth cresce perché il book di ZK resta fermo per secondi:** p95 da 2,2 a 10 s, massimo fino a 16 s. Il
  clock `depth_received_ms` avanza solo quando `watch_order_book` restituisce un book modificato.
- **Non identificabile con questa telemetria:** se il silenzio sia del venue (book davvero fermo), del trasporto o del
  buffer dell'adapter. Un book statico valido non prova inattività economica, e un book fresco non prova un
  cambiamento.
- **Nessuna modifica proposta alla freshness.** Considerare "fresco" un book fermo ma valido sarebbe un cambio di
  policy, che richiede un'evidenza di vitalità del canale (heartbeat o snapshot periodico verificato) e una
  qualificazione separata. Resta una proposta aperta.

## 5. Bootstrap del book

- **12 bootstrap su 12 riusciti**, senza blocchi in `BOOTSTRAPPING` o `VALIDATING`. Il warm-up è durato tra 10,7 e
  42,3 s (media A 28,2 s, C 29,3 s): nessuna differenza fra trattamenti.
- **Lo stallo del pilot precedente non si è riprodotto.** Questi dati quindi non dicono se fosse transitorio o
  sistematico.
- **Nessun cambio a timeout o validazione:** il budget nominale di 60 s non è mai stato raggiunto.

## 6. Accuratezza dei markout

- **Lag p95 a 1 s:** 112–235 ms per A, 109–194 ms per C.
- **Lag p50 a 1 s:** 60–203 ms per A, 61–149 ms per C.
- **Lettura:** la differenza di lag è piccola rispetto alla dispersione fra finestre. L'effetto robusto è sulla
  **disponibilità** del markout, non sulla sua precisione.
- **Campione insufficiente:** con 4–6 proxy per finestra non è possibile stimare la distribuzione del lag per
  trattamento.
- **Nessuna conclusione economica:** nessun valore di markout è usato come indicatore di redditività.

## 7. Costi computazionali misurati (per finestra)

| | A | C |
|---|---:|---:|
| CPU del processo runner (s, comprese le importazioni) | 4,31–4,59 | 4,28–4,69 |
| CPU della fase di osservazione (s) | 0,50–0,81 | 0,56–0,86 |
| CPU del thread writer della telemetria (s) | 0,06–0,14 | 0,03–0,13 |
| Picco del working set | 176–177 MiB | 176 MiB |
| JSON della sessione | 124–148 KiB | 246–326 KiB |
| Telemetria | 197–238 KB | 512–599 KB |
| Evidenze totali per finestra | 373–418 KiB | 803–917 KiB |
| Costruzione dei profili | 2,7–4,2 ms | 10,3–18,9 ms |
| Corpo del loop p95 / callback p95 / record p95 (ms) | ~0,10 / 0,002 / 0,012 | ~0,10 / 0,002 / 0,012 |

- **Rispetto ai budget dichiarati** (1 GiB, 50% di CPU, 64 MiB), entrambi i trattamenti usano meno del 3% di CPU e
  circa 1/80 dei byte consentiti.
- **Il costo di C è nel disco (circa 2,2×), non nella CPU.**

**Scheduling.**
- **Oversleep:** p95 di 13,9–14,6 ms per A e 15,3–15,5 ms per C. È compatibile con la granularità del timer di
  Windows (circa 15,6 ms); è un'inferenza, non una misura diretta del timer.
- **Deriva cumulativa:** con lo sleep relativo si accumula la deriva. A finisce con 2,25–2,31 s (circa 9,5 ms per
  tentativo, +1,9% sul passo); C con 2,75–3,19 s (circa 4,6–5,3 ms per tentativo, +2,5%).
- **Durata effettiva dell'osservazione:** circa 122–123 s contro 120 nominali in entrambi i casi.
- **Proposta:** scheduler a scadenze assolute, solo come esperimento separato (vedi protocollo).

## 8. Modifiche apportate e loro qualificazione

Nessuna modifica alla semantica di acquisizione, all'observer, alla freshness o al Selector.

- **`research.temporal_sampling_diagnostic`:** il Markdown non chiama più "fixture simulata" un'acquisizione salvata.
  5 test, che falliscono sul testo precedente; le metriche restano identiche.
- **`research.market_data_calibration_campaign`:** orchestratore sequenziale (7 test). Garantisce:
  - nessun overwrite, ledger solo in append, budget rigido;
  - HEAD, piano e configurazione del Selector congelati;
  - classi di fallimento e arresti automatici, senza retry.
- **`research.market_data_calibration_analysis`:** analisi con la regola pre-registrata (6 test).
- **FULL finale su `5846450`:** 4.304 test, PASS. Rispetto alla baseline di 4.286 a `cb95fff`: 0 mancanti, 0 esiti
  cambiati, 18 nuovi, unici non-ok i 3 skip documentati.

## 9. Limiti e incertezze

- **Mercato:** un solo strumento, una sola sessione di circa 35 minuti di domenica, con finestre in momenti diversi.
  Nessuna attribuzione causale alla sola cadenza.
- **Statistica:** con 3 blocchi p ≥ 0,125. I conteggi dei markout sono a una cifra per finestra. Il criterio 2
  pre-registrato è saturo.
- **Telemetria:** non distingue venue, trasporto o adapter nella staleness della depth, e non osserva la freshness fra
  un tentativo e l'altro.
- **Processo:**
  - durante C3 (circa 12:38:18 UTC) ho eseguito un test offline di circa 2 s di CPU; le misure di C3 non mostrano
    anomalie, con oversleep p95 di 15,26 ms come le altre finestre C;
  - lo script di analisi è stato scritto dopo aver visto la struttura del readout di A1 e committato dopo la campagna;
    la regola che applica è quella di `PROTOCOL.md`, committata prima.

## 10. Configurazione raccomandata

- **Default operativo: resta A (500 ms).** La regola pre-registrata non consente la promozione e nessun cambio di
  default discende da questa campagna.
- **Candidato da qualificare: C (200 ms).** È superiore su ogni misura disponibile, in ogni blocco: regolarità
  temporale, stati distinti al secondo, conversione dei proxy in markout. Ha un costo trascurabile in CPU e RAM e circa
  2,2× in disco, con la stessa affidabilità.
  - **Rischio principale:** più snapshot identici (76–85% contro 53–69%), cioè più dati ridondanti. È un costo di
    spazio, non di correttezza.

**Esperimento minimo per decidere:** risolvere il criterio non misurabile richiede più proxy di fill per finestra, non
più finestre corte.
- **Opzione 1:** 3 blocchi A-C-C-A con finestre da 600 s, che danno circa 5 volte i proxy.
- **Opzione 2:** uno strumento con più scambi, oltre a ZK, nella stessa finestra, con le stesse regole e lo stesso
  protocollo pre-registrato.
- **In entrambi i casi:** sostituire il criterio 2 con il tasso di snapshot distinti, dichiarato prima della nuova
  campagna.

C sarebbe qualificato se in tutti i blocchi il lag a 1 s risultasse misurabile e coerente.
