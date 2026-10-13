# STARK — ER05-D1: replay a maker fee zero e Projected Inventory Risk

**Esiti in breve.**

- **Parte A.** Rieseguendo integralmente ER05-C con maker fee 0, l'equity finale a mid è **999,65** contro **992,82**
  con fee .001. La differenza (+6,82 USDT) coincide quasi esattamente con le fee pagate nel run originale. Il programma
  diverge appena: primo comando diverso al ciclo 69, primo fill diverso al 73, effetto residuo −0,0005 USDT. Il lordo
  resta ≈ −0,35 USDT su ~6 826 USDT di turnover. È descrittivo, condizionale al modello Paper e dominato da fill
  trade-through; 9 fill restano non certificabili come maker.
- **Parte B.** Il primo superamento potenziale del limite di inventario è al **ciclo 69**, 4 cicli prima di quello
  realizzato (73). Al ciclo 69 il controllo attuale vede rapporto 0,80 e lascia passare BID che, se eseguiti, portano
  il rapporto a 1,00. Dal ciclo 70 l'esposizione è residente e nessun controllo pre-trade può impedirne i fill: il
  CANCEL deciso al ciclo 72 arriva dopo i fill dei cicli 73–74.
- **Proposta.** Un vincolo pre-trade proiettato sui soli nuovi BID ([PROPOSAL.md](PROPOSAL.md)). Interviene in 2 cicli
  su 348 e mantiene R2 ≤ 0,9 ovunque sia applicabile.

Nessun modulo produttivo o frozen è stato modificato. Strategia, bande, parametri e Pair Selector sono invariati.
Nessuna acquisizione live, nessun ordine reale.

## 1. Perimetro

- **Base di partenza.** Repository a HEAD `61721cc6`, ER05-C pubblicato: protocollo, `replay.py`, `TRACE.json`, test.
- **Protocollo D1.** Congelato prima del run a fee zero e prima di ogni proiezione (`results/PROTOCOL_FREEZE.json`).
- **Unico cambio al codice di ricerca ER05-C.** Un override opzionale delle fee in `replay.run()` e `--fees` da CLI. Il
  default riproduce byte per byte la traccia ER05-C pubblicata (`461cee69…`, `1a38781e…`), verificato prima del
  protocollo.
- **Tutto il resto.** Nel nuovo package isolato: confronto, proiezione, guardia di riferimento, test e risultati.

## 2. Parte A — confronto esatto dei due replay

Il programma è rieseguito per intero: decisioni, riserve, capacità, quantità, ordini, fill e Accounting. Il run a fee
zero è byte-identico fra due processi (PYTHONHASHSEED 0/12345). La tabella completa è in
[results/FEE_COMPARISON_TABLE.md](results/FEE_COMPARISON_TABLE.md); il JSON con divergenze e decomposizione in
[results/FEE_COMPARISON.json](results/FEE_COMPARISON.json).

| Misura | Maker fee 0.001 | Maker fee 0 |
|---|---|---|
| Equity finale a mid (iniziale 1000) | 992.8222 | 999.6458 |
| Variazione equity | −7.1778 | −0.3542 |
| P&L realizzato (Accounting) | −6.8462 | −0.3198 |
| Non realizzato al mid finale | −0.3316 | −0.0344 |
| Fee pagate | 6.8241 | 0 |
| USDT / ETH finali | 695.1470 / 0.11715 | 699.8362 / 0.11799 |
| Max drawdown (equity a mid) | 7.2000 | 0.4047 |
| Esposizione ETH massima a mid | 997.80 | 999.93 |
| Fill (BID/ASK) | 93 (47/46) | 93 (47/46) |
| Quantità BID / ASK | 1.40102 / 1.28387 | 1.40186 / 1.28387 |
| Turnover | 6824.10 USDT (6.82× capitale) | 6826.23 USDT (6.83×) |
| Cicli BUY → SELL → BUY | 10 | 10 |
| Azioni OMS PLACE / REPLACE / KEEP | 223 / 713 / 1032 | 222 / 715 / 1031 |
| Risk | ALLOW 333, DEGRADE 5, HARD_STOP 10 | identico |
| Arrivi incrociati / fill su ordini incrociati | 6 / 9 | 6 / 9 |
| Opportunità unknown_queue | 9 | 9 |

**Dove e perché divergono.** Al ciclo 69, senza fee, la capacità BID (cassa/(1+f)) è più alta e i BID salgono da
0,02595 a 0,02623 ETH. Il primo fill diverso è al ciclo 73. Il resto della sessione (inventario, riciclo, interventi
Risk) segue la stessa struttura.

**Decomposizione.** Variazione del run con fee al netto delle fee: −0,35366. Variazione a fee zero: −0,35418.
Differenza dovuta al programma diverso: −0,0005 USDT. Aggiungere le fee al P&L precedente sarebbe stato quasi esatto
qui, ma solo a posteriori: il run completo era necessario per saperlo.

**Lettura.** Nel regime maker 0 il replay chiude circa in pari (−0,35 USDT, −0,035%) su 6 minuti. È un risultato di
una sola sessione, con:

- 89 fill su 93 da convenzione trade-through;
- 9 fill su ordini arrivati incrociati, che un LIMIT_MAKER reale avrebbe visto rifiutati;
- FIFO reale non osservata.

Non è un'evidenza di edge né di esecuzioni MEXC valide. La fee del conto reale va verificata alla fonte.

## 3. Parte B — esposizione proiettata

Le definizioni sono nel [protocollo](PROTOCOL.md). In sintesi, per ogni ciclo k:

- stato dopo il feedback k−1 e mark = mid a D_k;
- scenario prudenziale: tutti i BUY eseguibili riempiti al loro prezzo (residui parziali, pending arrival,
  cancel-pending, BID in cancellazione nello stesso batch) e nessun SELL eseguito;
- stessa definizione di rapporto di Quote Engine e Risk, in aritmetica esatta.

| Limite esistente | R0 attuale | R1 BID residenti | R2 con nuovo batch | Realizzato |
|---|---:|---:|---:|---:|
| `max_base_ratio` 0,9 (strategico) | 74 | 70 | **69** | 73 |
| Risk `hard_max_base_ratio` 0,95 | 75 | 70 | **69** | 74 |
| Risk `max_base_notional` 900 USDT | — | 70 | **69** | 73 |

I valori sono i primi cicli di superamento; i risultati sono identici con la traccia a fee zero. La traccia completa nel
tempo è in [results/PROJECTED_EXPOSURE_FEE_0_001.json](results/PROJECTED_EXPOSURE_FEE_0_001.json) e
[results/PROJECTED_EXPOSURE_FEE_0.json](results/PROJECTED_EXPOSURE_FEE_0.json), con 348 righe ciascuno; le tabelle
dell'episodio in [results/PROJECTED_EXPOSURE_FEE_0_001.md](results/PROJECTED_EXPOSURE_FEE_0_001.md) e
[results/PROJECTED_EXPOSURE_FEE_0.md](results/PROJECTED_EXPOSURE_FEE_0.md).

**Episodio t+62–78 s (fee .001).**

| Ciclo | R0 | R1 | R2 | Cosa succede |
|---:|---:|---:|---:|---|
| 63 | 0.501 | 0.501 | 0.802 | Tre nuovi BID; proiezione entro il limite |
| 68 | 0.505 | 0.802 | 0.802 | I tre BID vengono riempiti; il rapporto realizzato sale a 0.802 |
| 69 | 0.802 | 0.802 | **1.000** | La policy vede 0.80 e propone 3 BID (0.02595 ciascuno), cioè tutta la cassa. **Primo superamento potenziale; qui è prevenibile** |
| 70–71 | 0.80 | **1.000** | 1.000 | BID residenti: esposizione non prevenibile pre-trade |
| 72 | 0.801 | 1.000 | 1.000 | La policy emette CANCEL dei 3 BID (prezzi cambiati) |
| 73 | 0.801 | 1.000 | 1.000 | Prima del cancel effettivo: fill 0.02595 + 0.01703. Realizzato **0.911** |
| 74 | 0.911 | 1.000 | 1.000 | Altri fill (0.00892 + 0.02595). Realizzato **1.000**; Risk DEGRADE |
| 78 | 1.000 | — | — | Le ASK rivendono 0.106 ETH; rapporto 0.729 |
| 79 | 0.729 | 0.729 | **1.000** | Di nuovo tutta la cassa in BID: secondo superamento potenziale |
| 80–83 | ~0.70 | 0.971 | 0.971 | BID residenti sopra il limite in proiezione; non vengono eseguiti. Al ciclo 83 le ASK riportano il realizzato a 0.399 |

**Prevenire nuovi ordini o impedire fill su ordini in cancellazione.**

- **Ordini nuovi.** La parte R2 − R1 è dei nuovi BID del batch. Un controllo pre-trade la può limitare: al ciclo 69
  avrebbe tenuto R2 = 0.900.
- **Ordini residenti.** R1 è esposizione già residente. In 13 cicli (70–78, 80–83) R1 > 0.9: lì il pre-trade non può
  fare nulla. I fill ai cicli 73–74 avvengono su ordini il cui CANCEL era già stato deciso al ciclo 72. Nel modello
  attuale il CANCEL diventa effettivo ~0.24 s dopo la decisione (~2.5 s dopo la frontiera Paper precedente).

  I test non fingono mai una cancellazione immediata.

**Causa strutturale.** `apply_inventory_ratio_limits` è binario sul rapporto attuale. Sotto 0.9 il budget BID è
limitato solo dalla capacità di cassa. Al ciclo 69 la capacità residua (~199 USDT) basta a portare il rapporto da 0.80
a 1.00 in un solo batch. Il limite massimo è quindi un interruttore sullo stato, non un tetto sul risultato del batch.

## 4. Proposta minima

Un vincolo pre-trade proiettato, applicato solo ai nuovi PLACE BID dopo il diff OMS e prima della preparazione dei
comandi. Usa i limiti esistenti (`max_base_ratio`, `max_base_notional`) e uno snapshot coerente di capitale e ordini.
Riduce o scarta i nuovi BID, dal più lontano dal touch, finché lo scenario prudenziale resta entro il limite. Se
l'esposizione residente è già oltre, blocca ogni nuovo BID e lo segnala, senza cancellazioni finte.

Formule, test di accettazione A1–A12 e criteri post-integrazione P1–P5 sono in [PROPOSAL.md](PROPOSAL.md). La
valutazione su ER05-C è statica: dopo un intervento la traccia reale conserva gli ordini originali, quindi i cicli
successivi non sono un counterfactual. Un counterfactual completo richiede di integrare la guardia nel percorso
decisionale, cosa che va autorizzata.

## 5. Verifica

Dettagli in [VALIDATION.md](VALIDATION.md).

- **Test.** ER05-D1 (13) ed ER05-C (12): 25/25 in due processi.
- **Determinismo.** Run a fee zero byte-identico cross-process. ER05-C con il default riprodotto byte per byte.
- **Regressioni.** Componenti riusati ed ER05-B.
- **Suite completa.** Confrontata con gli 8 negativi storici.

## 6. Cosa resta non identificabile

- FIFO reale, fill reali, reject LIMIT_MAKER, fee del conto: L2 aggregato e convenzione trade-through.
- Edge e regimi: una sola sessione di 6 minuti; il risultato lordo ≈ 0 non è inferenza.
- Effetto dinamico della guardia sul resto della sessione: richiede l'integrazione autorizzata e un nuovo replay (P1).
- Superamenti dovuti al movimento del mark senza fill: non coperti da un controllo sui nuovi ordini; restano compito di
  Risk.

## 7. Prossimo passo prioritario

Autorizzare l'integrazione del vincolo pre-trade proiettato nel ciclo decisionale e rieseguire ER05-C ed ER05-D1 con i
criteri P1–P5. Questo è l'intervento di sicurezza identificato. Ogni ulteriore analisi economica ha senso solo dopo,
e su catture più lunghe.
