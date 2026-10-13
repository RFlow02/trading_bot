# ER05-D1 — Replay a maker fee zero e Projected Inventory Risk

**Parte A.** Il replay ER05-C è stato rieseguito integralmente con maker fee 0.

- Equity finale a mid: 999,65 contro 992,82 con fee .001. La differenza coincide con le fee pagate (6,82 USDT).
- Divergenza del programma: primo comando diverso al ciclo 69, primo fill diverso al 73, effetto −0,0005 USDT.
- Lordo ≈ −0,35 USDT su ~6 826 USDT di turnover.
- Risultato descrittivo, condizionale al Paper: 89/93 fill trade-through, 9 fill su ordini arrivati incrociati e non
  certificabili come maker.

**Parte B.** Il primo superamento potenziale del limite di inventario cade al ciclo 69; quello realizzato al 73.

- Il controllo attuale vede rapporto 0,80 e lascia collocare BID che portano la proiezione a 1,00.
- Dal ciclo 70 l'esposizione è residente: i fill ai cicli 73–74 arrivano su BID già in cancellazione, che nessun
  pre-trade può fermare.
- Proposta: vincolo pre-trade proiettato sui soli nuovi BID. Interviene in 2 cicli su 348 e mantiene R2 ≤ 0,9 dove
  applicabile.

Nessun modulo produttivo modificato.

| Documento | Contenuto |
|---|---|
| [REPORT.md](REPORT.md) | Confronto, episodio, causa strutturale, limiti |
| [PROPOSAL.md](PROPOSAL.md) | Correzione minima, punto di integrazione, test di accettazione A1–A12 e P1–P5 |
| [PROTOCOL.md](PROTOCOL.md) | Congelato prima degli outcome ([results/PROTOCOL_FREEZE.json](results/PROTOCOL_FREEZE.json)) |
| [results/FEE_COMPARISON_TABLE.md](results/FEE_COMPARISON_TABLE.md), [results/FEE_COMPARISON.json](results/FEE_COMPARISON.json) | Confronto esatto dei due replay |
| [results/PROJECTED_EXPOSURE_FEE_0_001.md](results/PROJECTED_EXPOSURE_FEE_0_001.md) e `.json` | Esposizione proiettata nel tempo (fee .001) |
| [results/PROJECTED_EXPOSURE_FEE_0.md](results/PROJECTED_EXPOSURE_FEE_0.md) e `.json` | Esposizione proiettata nel tempo (fee 0) |
| [results/TRACE_ZERO_FEE.md](results/TRACE_ZERO_FEE.md) e `.json` | Traccia cronologica completa del replay a fee zero |
| [VALIDATION.md](VALIDATION.md), [REPRODUCE.md](REPRODUCE.md) | Test, regressioni, suite, determinismo, comandi |

Codice: [compare_fees.py](compare_fees.py), [projected_risk.py](projected_risk.py) (proiezione e guardia di
riferimento) e [test_projected_risk.py](test_projected_risk.py). Il replay è quello di ER05-C (`--fees`).
