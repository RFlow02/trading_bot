# ER05-RCA-01 — Riproduzione

Runtime: `stark_runtime/py3.14.7-sqlite3.54.0/python.exe` con `-B -s`, `PYTHONHASHSEED=0`, `PYTHONUTF8=1`. Nessuna rete.

Evidenze fuori dal repository, lette e mai riscritte:

- `stark_evidence/er05_e3b4/catalog`;
- `stark_evidence/er05_e3b4/runs_seed0/{PRIMARY,TIMING_FAST,TIMING_SLOW}/{APR,PAID,SMART,ETH}`;
- `stark_evidence/er05_e2a/run_20261014_102759` (solo `market_metadata.json`).

Ogni input viene confrontato con gli hash dei protocolli EXE-01 ed E3B-4 prima dell'uso.

```bash
PY=../stark_runtime/py3.14.7-sqlite3.54.0/python.exe
E=../stark_evidence
OUT=research/ER05_RCA01_COMMON_CAUSE/results
export PYTHONHASHSEED=0 PYTHONUTF8=1

# 1. ricostruzione e analisi delle 12 run esistenti (misurato: circa 4 min)
$PY -B -s -m research.ER05_RCA01_COMMON_CAUSE.rca --evidence $E/er05_e3b4 --dataset $E/er05_e2a/run_20261014_102759 --output $OUT

# 2. verdetti preregistrati, classificazione, prossimo esperimento
$PY -B -s -m research.ER05_RCA01_COMMON_CAUSE.evaluate $OUT

# 3. tabelle e grafici
$PY -B -s -m research.ER05_RCA01_COMMON_CAUSE.present $OUT

# 4. test mirati (RCA-01 ed EXE-01, che RCA-01 riusa)
$PY -B -s -m pytest -p no:cacheprovider -q research/ER05_RCA01_COMMON_CAUSE/test_rca.py research/ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS/test_exe01.py
```

Il passo 1, ripetuto con `PYTHONHASHSEED=12345`, produce 32 file su 32 identici byte per byte (`results/DETERMINISM.json`).
