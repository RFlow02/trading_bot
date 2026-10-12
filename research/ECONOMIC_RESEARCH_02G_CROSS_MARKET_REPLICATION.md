# Economic Research 02G — Cross-Market Adverse Selection Replication

**Decisione (regola pre-registrata): `MARKET_SPECIFIC`.** Si raggiunge per un margine minimo. L'esito sostanziale è più semplice: **nessuno dei meccanismi pre-decisione osservati su INJ si ripete su ENA e BNB.**

- **Flusso (H1):** l'effetto di INJ non compare né su ENA né su BNB.
- **Momentum (H2):** su ENA ha il segno **opposto** a INJ, su BNB è nullo.
- **Molteplicità dei fill (H3):** non si replica.

L'esito `MARKET_SPECIFIC` viene da un solo test di eterogeneità ENA − BNB sul momentum, con IC [+0,01; +1,79], senza correzione per confronti multipli. Va letto come «le ipotesi di INJ non generalizzano», non come prova di meccanismi diversi e stabili per mercato.

**Si replicano invece due risultati metodologici:**

- **Ordini incrociati all'arrivo.** Un ordine che arriva incrociato è inammissibile come `LIMIT_MAKER`; escluderlo riduce la perdita per decisione su tutti e tre i mercati (p ≈ 0,0005 ciascuno). Sono lo 0,3–0,9 % degli ordini ma il **14–21 %** della perdita.
- **Latenza d'arrivo.** Portarla da 105 a 0 ms recupera **al massimo il 10 %** della perdita per decisione, con entrambi i timing.

**Risposta alla domanda finale.** No: in questa sessione non emergono caratteristiche osservabili prima della decisione che anticipino in modo coerente una maggiore selezione avversa su più coppie. Il problema si restringe:

- la perdita non dipende dalla velocità d'invio;
- non si concentra in condizioni pre-decisione riconoscibili, fra quelle testate;
- in parte è un artefatto del motore, gli ordini incrociati, che va corretto in qualunque valutazione futura.

**Un solo segnale descrittivo coerente** (non pre-registrato per questa ricerca): nei momenti in cui lo spread è di soli 3–6 tick i fill sono più frequenti e più avversi che con spread ≥ 10 tick, su tutti e tre i mercati. È significativo solo su ENA. È un'ipotesi per il futuro, non un risultato.

Nessuna richiesta MEXC, nessuna cattura, nessun ordine, nessuna Paper, nessuna modifica al codice. Report non committato.

## 1. Integrità e riproduzione delle baseline

- **Repository:** HEAD = origin = `210a166`.
- **Modifiche locali preservate:**
  - `market_universe_updated.py`, solo spazi finali;
  - `run_tests.py`;
  - `Claude outputs/`;
  - report 02F non tracciato.
- **Hash verificati:**
  - ER02E: pre-cattura 17/17, cattura 6/6, analisi 13/13;
  - ER02F: script 5/5, output 29/29.
- **Q0:** valido come in ER02E. Selezione con 20/20 campioni, chiusura coerente, 0 falsificazioni su 84.495 record.
- **Strumenti:**
  - `lat02f.py` di ER02F, **non modificato** (hash `45b5576b…`);
  - riusato tramite `lat02g.py`, che imposta solo il simbolo del modulo e aggiunge test, Holm e confronti congiunti.
- **Riproduzione:**

| | Righe C ≥ 3 tick | Differenze contro ER02E | Markout dedup 5 s (ER02E = riprodotto) |
| --- | --- | --- | --- |
| ENA | 16.978 | 0 | −1,494 [−2,432; −0,521] |
| BNB | 13.528 | 0 | −0,522 [−0,747; −0,299] |
| INJ | 17.680 | 0 (ER02F) | −1,708 [−3,842; +0,229] |

Tolleranza: 1e-12. Riproduzione esatta.

## 2. Protocollo congelato

`PROTOCOL.md` `496b9467…` e `lat02g.py` `b98d3f3c…`, registrati prima di analizzare ENA e BNB.

- **Base invariata da ER02F:**
  - politica C (+1 tick, spread ≥ 3 tick), ordini da 20 USDT, griglia di 200 ms, informazione con ricezione ≤ D;
  - markout dal mid del book ticker a 1 e 5 s;
  - scenari di latenza L = 0, 50, 105, 200 ms, Q0 primario e L_p1 di controllo;
  - gruppi pre-decisione identici;
  - soglie di evidenza insufficiente: < 30 eventi o < 10 blocchi.
- **Analisi delle ipotesi:** su **MAKER_VALID**, Q0, 105 ms. Direzioni fissate da INJ:
  - H1 flusso a 5 s, WITH − AGAINST < 0;
  - H2 momentum a 5 s, WITH − AGAINST < 0;
  - H3 molteplicità, eventi da 1–5 fill meno eventi da > 15 fill < 0;
  - H4 latenza: recupero < 50 % della perdita;
  - H5 il filtro maker-valid riduce la perdita.
- **Statistica:**
  - p unilaterale bootstrap;
  - Holm su {H1, H2, H3} × {ENA, BNB};
  - test congiunto ENA+BNB sugli stessi blocchi ricampionati, con Holm su {H1, H2, H3};
  - eterogeneità ENA − BNB.
- **Decisione:**
  - `REPLICATED_PATTERN` se H1 o H2 è significativa nel test congiunto dopo Holm, con entrambe le stime nella direzione attesa;
  - `MARKET_SPECIFIC` se gli IC per simbolo sono opposti, oppure se l'IC dell'eterogeneità esclude 0;
  - `INCONCLUSIVE` altrimenti.
- **Natura della verifica:** ENA e BNB sono **altri simboli nella stessa sessione**, non una replica nel tempo. INJ non conta come conferma.

## 3. MAKER_VALID (primario)

Filtro esterno: le righe il cui prezzo è incrociato dal top del book ticker all'arrivo non producono fill. Il motore è invariato, e le righe con top sconosciuto restano ammesse.

| | ENA | BNB | INJ |
| --- | --- | --- | --- |
| Ordini esclusi (CROSSED) | 79 (0,47 %) | 122 (0,90 %) | 51 (0,29 %) |
| Eventi rimossi (markout medio 5 s) | 23 (−5,85) | 17 (−2,02) | 11 (−11,21) |
| Quota della perdita dagli eventi CROSSED | **20,6 %** | **13,9 %** | **17,4 %** |
| Markout dedup 5 s: originale → MV | −1,49 → **−1,27 [−2,05; −0,47]** | −0,52 → **−0,47 [−0,72; −0,22]** | −1,71 → **−1,48 [−3,36; +0,27]** |
| Per decisione (bps dell'ordine): originale → MV | −0,182 → −0,165 | −0,053 → −0,046 | −0,081 → −0,064 |
| Δ per decisione [IC95], p | +0,017 [+0,004; +0,035], 0,0005 | +0,007 [+0,004; +0,011], 0,0005 | +0,017 [+0,003; +0,039], 0,0005 |
| Δ markout dedup [IC95] | +0,22 [0,00; +0,43] | +0,05 [+0,01; +0,11] | +0,23 [−0,01; +0,48] |

**H5 replicata.** Gli ordini incrociati sono pochi ma molto avversi, quindi il motore congelato **sovrastima la perdita del 9–21 % per decisione**.

Il filtro è una diagnostica esterna, non una prova del comportamento reale di MEXC: il top del ticker è un'approssimazione, e restano casi con top sconosciuto. **Anche dopo il filtro il markout resta negativo su tutti e tre.**

## 4. Replica delle cinque ipotesi (MV, Q0, L = 105)

| Ipotesi | ENA | BNB | INJ (origine dell'ipotesi) |
| --- | --- | --- | --- |
| **H1 flusso 5 s** WITH − AGAINST (< 0 atteso) | +0,64 [−1,96; +4,17], p 0,63 (85/22 contro 123/21) | −0,29 [−0,90; +0,33], p 0,17 (179/26 contro 149/25) | −4,93 [−11,46; +0,19], p 0,04 |
| **H2 momentum 5 s** WITH − AGAINST (< 0 atteso) | **+0,90 [+0,10; +1,76]**, p 0,99: segno **opposto** | +0,07 [−0,33; +0,49], p 0,63 | −2,58 [−7,55; +1,52], p 0,23 |
| **H3 molteplicità** 1–5 − > 15 (< 0 atteso) | −0,26 [−1,32; +0,88], p 0,34 | +0,05 [−0,41; +0,51], p 0,59 | −1,85 [−4,29; +0,73], p 0,10 |
| **H4 latenza**: recupero L0 contro L105 (< 50 % atteso) | Q0 1,3 %, L_p1 2,0 % | Q0 −0,1 %, L_p1 2,8 % | Q0 6,9 %, L_p1 9,5 % |
| **H5 maker-valid** riduce la perdita | Sì | Sì | Sì |

Tra parentesi: eventi / blocchi per gruppo. Tutti i gruppi hanno evidenza sufficiente.

**Esito per ipotesi:**

- **H1:** non replicata; nessun test nominale, nessun test Holm.
- **H2:** non replicata. Su ENA nominalmente opposta: dopo un movimento a favore del proprio lato i fill sono **meno** avversi.
- **H3:** non replicata. Su BNB tutte le classi di molteplicità sono simili (−0,42…−0,55); su ENA gli eventi con un solo fill sono i meno avversi (−0,52).
- **H4:** replicata come risultato sul meccanismo. La latenza d'arrivo spiega poco ovunque. A 0 ms il markout dedup MV resta negativo:
  - ENA: −1,30 (Q0) e −1,25 (L_p1);
  - BNB: −0,47 e −0,41;
  - INJ: −1,18 e −0,90.

  «0 ms» è un limite teorico, non realizzabile, e non equivale a un'informazione istantanea.
- **H5:** replicata (§3).

**Holm sui 6 test per simbolo:** nessuno rifiutato. Il p minimo è 0,17 (H1 su BNB) contro una soglia di 0,0083.

**Test congiunti ENA+BNB** (media dei due contrasti, stessi blocchi):

| | Media dei contrasti [IC95] | p unilaterale | Eterogeneità ENA − BNB [IC95] |
| --- | --- | --- | --- |
| H1 | +0,18 [−1,10; +1,92] | 0,57 | +0,93 [−1,72; +4,51] |
| H2 | +0,49 [+0,02; +0,96] | 0,98 | **+0,84 [+0,01; +1,79]** |
| H3 | −0,10 [−0,67; +0,47] | 0,38 | −0,31 [−1,59; +0,97] |

## 5. Confronto ENA / BNB / INJ (maker-valid, Q0, L = 105)

| | ENA | BNB | INJ |
| --- | --- | --- | --- |
| Spread mediano (ER02E) | 5,51 bps, 12 tick | 1,07 bps, 8 tick | 10,55 bps, 8 tick |
| Trade / min | 67 | 61 | 47 |
| KNOWN C | 77 % | 98 % | 92 % |
| Decisioni con fill | 15,0 % | 17,8 % | 15,4 % |
| Fill / eventi distinti | 3.494 / 450 | 3.931 / 519 | 4.153 / 450 |
| Markout dedup 5 s | −1,27 [−2,05; −0,47] | −0,47 [−0,72; −0,22] | −1,48 [−3,36; +0,27] |
| Mediana dedup [IC95] | −0,46 [−1,14; −0,00] | −0,27 [−0,60; −0,07] | −0,66 [−1,33; +0,66] |
| Quota di eventi negativi / positivi | 57 % / 39 % | 61 % / 37 % | 51 % / 45 % |
| Quota della perdita dei 10 eventi peggiori | 36 % | 12 % | 39 % |
| Media senza i 10 estremi per coda / winsorizzata 5 % (diagnostiche) | −1,03 / −1,07 | −0,49 / −0,49 | −1,39 / −1,58 |
| BID / ASK | −1,36 / −1,21 | −0,56 / −0,44 | −2,16 / −1,00 |

**Profili diversi:**

- **BNB:** perdita piccola ma regolare, senza code; il valore è circa pari al semispread.
- **ENA e INJ:** code sinistre pesanti. Su INJ la mediana non è distinguibile da zero.
- **BID / ASK:** BID più avverso di ASK in tutti e tre, ma mai in modo significativo.

**Contrasti descrittivi di `lat02f`** (non pre-registrati come ipotesi di ER02G):

| | ENA | BNB | INJ |
| --- | --- | --- | --- |
| Spread ≥ 10 tick − spread 3–6 tick | **+1,78 [+0,44; +3,35]** | +0,27 [−0,15; +0,74] | +0,95 [−3,88; +5,95] |
| Fill rate con 3–6 tick / con ≥ 10 tick | 30,9 % / 12,1 % | 30,4 % / 13,9 % | 23,9 % / 8,1 % |
| Momentum 1 s WITH − AGAINST | +0,22 [−0,63; +1,38] | +0,17 [−0,13; +0,50] | +0,20 [−1,29; +1,57] |
| Book imbalance | quasi tutto NEUTRAL; gruppi estremi insufficienti | idem | idem |

**L'unico andamento con lo stesso segno nei tre mercati è lo spread in tick.** Con spread stretto, i fill sono 2–3 volte più frequenti e più avversi. Non era un'ipotesi pre-registrata, va trattato come post hoc.

## 6. Incertezza statistica

- **Blocchi:** 29 di 60 s, una sola sessione e un solo regime orario.
- **Correlazione fra simboli delle medie per blocco** (MV, dedup 5 s): ENA–BNB −0,17, ENA–INJ −0,03, BNB–INJ −0,03, su 28 blocchi comuni. I markout per blocco non sono correlati in modo apprezzabile. Resta però la dipendenza di regime, perché la sessione è la stessa; per questo il test congiunto ricampiona gli stessi blocchi per i due simboli.
- **Confronti multipli:** la famiglia principale (6 test) non ha rifiuti dopo Holm. Nessun risultato è «robusto».
- **Risultati nominali:**
  - H2 su ENA, ma nella direzione opposta;
  - eterogeneità di H2;
  - spread su ENA, solo descrittivo;
  - H5 in tutti e tre, metodologico, con p 0,0005 che resiste a qualsiasi correzione ragionevole.
- **Potenza:** gli IC dei contrasti su ENA e INJ sono larghi (±2–6 bps). Effetti di 1 bps non sarebbero rilevabili.
- **Dipendenza fra decisioni:** gestita con l'unità deduplicata e il bootstrap per blocchi.

## 7. Impatto economico (nessun P&L realizzabile)

| | ENA | BNB | INJ |
| --- | --- | --- | --- |
| Spread catturabile con C (spread − 2 tick, mediana) | ~4,6 bps | ~0,8 bps | ~7,9 bps |
| Markout pesato per nozionale (MV) | −1,25 | −0,36 | −0,50 |
| Per decisione (bps dell'ordine, MV) | −0,165 [−0,280; −0,074] | −0,046 [−0,069; −0,021] | −0,064 [−0,225; +0,094] |
| Programma non sovrapposto, dedup 5 s (MV) | −1,63 [−2,36; −0,90] | −0,50 [−0,79; −0,23] | −0,89 [−2,45; +0,59] |
| Inventario massimo del programma non sovrapposto | ~144 USDT | ~177 USDT | ~186 USDT |
| Quota della perdita da ordini incrociati | 21 % | 14 % | 17 % |
| Latenza 0 contro 105 ms (recupero per decisione, Q0 MV) | 1,3 % | ~0 % | 6,9 % |

**Il markout include già lo spread catturato.** Una media negativa significa che il movimento avverso dopo il fill supera il margine incassato.

**Limiti economici:**

- **Inventario:** nessuno integrato. Il programma non sovrapposto accumula inventari di 144–186 USDT, ben oltre un budget di 10 USDT.
- **Fee:** maker effettiva e taker dichiarata (0,05 %) non verificate.
- **Liquidazione:** un'uscita taker costerebbe 5 bps più metà spread, più di qualsiasi margine osservato.

## 8. Limiti delle evidenze

- **Una sola sessione di 30 minuti:** ENA, BNB e INJ nello stesso regime, quindi la «replica» è fra mercati, non nel tempo.
- **Modello:**
  - eventi derivati da snapshot entro 90 bps;
  - nessun ID di trade né L3;
  - mercato esogeno;
  - ordini BID e ASK indipendenti;
  - nessun OMS, Risk o inventario.
- **Ordini incrociati:** il filtro maker-valid dipende dal book ticker; nessun rifiuto viene modellato dentro il motore.
- **Q0:** prudente; L_p1 è l'unica alternativa. La latenza informativa non è identificabile (ER02F).
- **Ipotesi:** nate da una sola esplorazione su INJ. Lo spread in tick emerge post hoc.

## 9. Decisione

| Esito | Motivo |
| --- | --- |
| `REPLICATED_PATTERN` | **No.** Nessuna ipotesi pre-decisione è significativa nel test congiunto dopo Holm (H1 p 0,57; H2 p 0,98) |
| **`MARKET_SPECIFIC`** | **Sì, per regola.** L'IC dell'eterogeneità di H2 (ENA − BNB) esclude 0: [+0,01; +1,79]. ENA ha il segno opposto a INJ, BNB è nullo |
| `INCONCLUSIVE` | Non applicato per regola. Sostanzialmente vicino: l'eterogeneità è al limite e non corretta per confronti multipli |

**Risultati metodologici confermati, distinti dalle ipotesi economiche:**

1. Il filtro `LIMIT_MAKER`-valid va applicato a qualunque valutazione futura: senza, la perdita è sovrastimata del 9–21 %.
2. La latenza d'arrivo nell'intervallo 0–200 ms non è la leva principale su nessuno dei tre mercati.

**Ipotesi economiche predittive:** nessuna generalizza. **Non c'è base empirica per una Quoting Policy v2** fondata su flusso, momentum o imbalance.

## 10. Un solo prossimo esperimento raccomandato

**Una seconda cattura pubblica di 30 minuti su ENA, BNB e INJ, in un orario diverso.** Richiede autorizzazione esplicita: è una nuova acquisizione. Lo scopo è una replica **nel tempo** con un protocollo congelato prima della cattura:

- **Analisi:** maker-valid primario, stessi script con hash, stessi gruppi e soglie.
- **Ipotesi primaria, unica e pre-registrata:** su tutti e tre i mercati, con spread di soli 3–6 tick il markout dedup a 5 s è peggiore che con spread ≥ 10 tick. Test congiunto sui tre simboli, Holm se servono test aggiuntivi.
- **Falsificazione dichiarata:** H1 e H2 ripetute come test di falsificazione, non per cercarne la conferma.
- **Costo:** ~30 minuti di dati pubblici e ~1 ora d'analisi offline con strumenti già collaudati.

**Esiti:**

- **Se lo spread in tick si conferma nel tempo:** diventa la prima ipotesi concreta per una Quoting Policy v2 separata, da progettare e validare offline, senza modificare il Quote Engine. Ad esempio: non migliorare il prezzo quando lo spread è stretto.
- **Se non si conferma:** si chiude la ricerca di condizioni pre-decisione su questo stack, e il problema va riformulato nella distanza di quotazione e nella gestione dell'inventario, non nella selezione dei momenti.

---

Artefatti fuori dal repository: `stark_evidence/econ_research_02g/`:

- `PROTOCOL.md`, `lat02g.py`;
- `ENA/`, `BNB/`: 8 scenari ciascuno, feature, log;
- `analysis.json`;
- hash in `pre_run.sha256` e `outputs.sha256` (38 file).

Non è stato avviato nient'altro.
