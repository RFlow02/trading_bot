# ER05-INV-01 — Riproduzione

Dalla root di `trading_bot`, runtime pinned, offline. Richiede il catalogo E3B-4 (`stark_evidence/er05_e3b4/catalog`,
vedi `ER05_E3B4_ECONOMIC_DIAGNOSTICS/REPRODUCE.md`) e le run E3B-4 PRIMARY come baseline; i loro hash sono fissati nel
protocollo.

```bash
cd /c/Users/flavi/Documents/Python/Progetti/trading_bot
PY=/c/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe
E=/c/Users/flavi/Documents/Python/Progetti/stark_evidence
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0

# Test (ripetere con PYTHONHASHSEED=12345)
$PY -B -s -m pytest -p no:cacheprovider -q research/ER05_INV01_INVENTORY_SKEW research/ER05_E3B4_ECONOMIC_DIAGNOSTICS quote_engine

# Run SKEW_030 (APR circa 8 min, SMART circa 13 min, PAID circa 27 min in parallelo); determinismo con seed 12345
research/ER05_INV01_INVENTORY_SKEW/launch.sh 0 $E/er05_inv01/runs_seed0 APR PAID SMART
research/ER05_INV01_INVENTORY_SKEW/launch.sh 12345 $E/er05_inv01/runs_seed12345 APR PAID

# Analisi appaiata (audit indipendenti inclusi), tabelle e grafico
$PY -B -s -m research.ER05_INV01_INVENTORY_SKEW.analyze --input $E/er05_e2a/run_20261014_102759 --catalog $E/er05_e3b4/catalog \
    --baseline-runs $E/er05_e3b4/runs_seed0/PRIMARY --skew-runs $E/er05_inv01/runs_seed0/SKEW_030 --output research/ER05_INV01_INVENTORY_SKEW/results
$PY -B -s -m research.ER05_INV01_INVENTORY_SKEW.present research/ER05_INV01_INVENTORY_SKEW/results
```

Una singola run, senza launcher:

```bash
$PY -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner run --protocol research/ER05_INV01_INVENTORY_SKEW/PROTOCOL.json \
    --parent-protocol research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json --input $E/er05_e2a/run_20261014_102759 \
    --catalog $E/er05_e3b4/catalog --scenario SKEW_030 --symbol APR/USDT --output <directory nuova>
```
