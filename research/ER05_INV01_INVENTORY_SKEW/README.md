# ER05-INV-01 — Esperimento controllato sullo skew d'inventario

Una sola variabile: `k_skew_strength` 0,0 (baseline E3B-4 PRIMARY, riusata) contro 0,30. Stessi dati, timing T1000,
fee maker 0, Risk, OMS, Paper e Accounting. Mercati primari APR e PAID, secondario SMART; ETH non eseguito (stima nel
report).

**Esito preregistrato: `NOT_PROMISING`.** Lo skew peggiora esposizione, drawdown e P&L in APR e PAID. Con base
iniziale zero e target 0,5 rende i BID più aggressivi per quasi tutta la sessione, quindi favorisce l'accumulo nei
mercati in calo; aiuta il riciclo solo quando l'inventario supera il target. Esplorativo, in-sample, una sola
acquisizione.

| Documento | Contenuto |
|---|---|
| [REPORT.md](REPORT.md) | Interpretazione, ingresso precoce contro eccesso, risposte appaiate, decisione, limiti, esperimento successivo |
| [PROTOCOL.json](PROTOCOL.json), [PREREGISTRATION.json](PREREGISTRATION.json) | Protocollo derivato da E3B-4, SHA256 `23868d81…` |
| [REPRODUCE.md](REPRODUCE.md) | Comandi |
| `results/PAIRED_TABLES.md`, `results/INVENTORY_EQUITY.svg` | Tabelle appaiate e serie di inventario e P&L |
| `results/PAIRED.json`, `results/DETERMINISM.json` | Confronti, criteri, decisione, determinismo |
| `results/runs/{baseline,skew}/<mercato>/` | `ANALYSIS.json` (con audit indipendente), `FILLS.csv`, `SERIES.json` |
| `results/logs/` | Log di run, analisi e test |

Codice:
- [analyze.py](analyze.py): analisi appaiata, fasce d'inventario, criteri;
- [present.py](present.py): tabelle e SVG;
- [launch.sh](launch.sh): run;
- [test_skew.py](test_skew.py): test;
- `fixtures/e3b4_decisions.json`: 8 decisioni E3B-4 registrate.

Unica modifica a codice esistente: `--parent-protocol` nel runner E3B-4, che permette a un protocollo derivato di
riusare il catalogo del padre. Il riuso è vincolato al suo SHA256 e alle differenze dichiarate; senza protocollo
derivato il comportamento è byte-identico.
