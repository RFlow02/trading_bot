# ER05-E3B-4 — Diagnostica economica condizionale

Prima valutazione economica della strategia congelata sull'intera sessione E2A (2 ore, APR/PAID/SMART/ETH), condotta
attraverso il percorso causale qualificato in E3B-3. È una misura condizionale al modello, non un'ottimizzazione.

- **Fee maker 0.** Perdita in tutti e quattro i mercati: APR −25,44, PAID −19,07, SMART −3,95, ETH −16,41 USDT su 1000.
- **Mercati larghi.** Lo spread catturato è positivo ma la selezione avversa e l'accumulo direzionale di inventario lo
  annullano.
- **ETH.** Ricicla davvero (156 cicli), ma ogni fill trade-through perde circa 1 bps.
- **Fee 0,1%.** Su ETH la fee fa scattare il limite Risk di perdita a metà sessione.
- **Decisione.** `CONTINUE_TO_NEXT_VALIDATION`, provvisoria: il determinismo ETH e le run ETH di timing sono PENDING.

| Documento | Contenuto |
|---|---|
| [REPORT.md](REPORT.md) | Risultati, decomposizione, markout, inventario, fee, mancata esecuzione, risposte e decisione |
| [PHASE1_REVIEW.md](PHASE1_REVIEW.md) | Revisione indipendente di E3B-3 |
| [PROTOCOL.json](PROTOCOL.json), [PREREGISTRATION.json](PREREGISTRATION.json) | Protocollo congelato (SHA256 `f84c827d…`) |
| [REPRODUCE.md](REPRODUCE.md) | Comandi deterministici |
| `results/TABLES.md`, `results/PRIMARY_EQUITY.svg` | Tabelle complete e grafico P&L/inventario |
| `results/runs/<scenario>/<mercato>/` | `ANALYSIS.json` (economia, audit, hash), `FILLS.csv`, `EQUITY_SERIES.json`, oppure `STATUS.json` per le run pendenti |
| `results/COMPARISONS.json`, `results/RUN_STATUS.json`, `results/DETERMINISM.json`, `results/PHASE1_REVIEW.json` | Confronti appaiati, stato delle run, determinismo, riproduzione di E3B-3 |
| `results/logs/` | Log di test, regressioni, catalogo, analisi e run |

Codice:
- [runner.py](runner.py): sessione completa sul percorso E3B-3, con traccia in streaming;
- [audit.py](audit.py): audit indipendente sui byte nativi;
- [economics.py](economics.py): misure economiche esatte;
- [analyze.py](analyze.py), [tables.py](tables.py), [charts.py](charts.py): aggregazione e presentazione;
- [test_economics.py](test_economics.py): validazione.

Nessun owner produttivo, parametro, matching o test esistente è stato modificato.
