# ER05-SIM-01 — Riproduzione

Runtime `stark_runtime/py3.14.7-sqlite3.54.0/python.exe` con `-B -s`, `PYTHONHASHSEED=0`, `PYTHONUTF8=1`; nessuna rete.

Input in sola lettura:

- `stark_evidence/er05_e3b4/catalog`;
- `stark_evidence/er05_e3b4/runs_seed0/PRIMARY/{APR,PAID,SMART,ETH}`;
- `stark_evidence/er05_e2a/run_20261014_102759` (`SUMMARY.json`, `market_metadata.json`).

Gli hash sono verificati contro i protocolli EXE-01 ed E3B-4.

```bash
PY=../stark_runtime/py3.14.7-sqlite3.54.0/python.exe
E=../stark_evidence
OUT=research/ER05_SIM01_SIMULATOR_CONSISTENCY/results
export PYTHONHASHSEED=0 PYTHONUTF8=1

# audit dei quattro mercati e verdetti (misurato: circa 1 min)
$PY -B -s -m research.ER05_SIM01_SIMULATOR_CONSISTENCY.audit --evidence $E/er05_e3b4 --dataset $E/er05_e2a/run_20261014_102759 --output $OUT

# tabelle
$PY -B -s -m research.ER05_SIM01_SIMULATOR_CONSISTENCY.present $OUT

# test mirati
$PY -B -s -m pytest -p no:cacheprovider -q research/ER05_SIM01_SIMULATOR_CONSISTENCY/test_sim01.py
```

Con `PYTHONHASHSEED=12345` l'audit produce 17 file su 17 identici byte per byte (`results/DETERMINISM.json`).
