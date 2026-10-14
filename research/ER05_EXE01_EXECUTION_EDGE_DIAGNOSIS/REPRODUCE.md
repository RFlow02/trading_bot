# ER05-EXE-01 — Riproduzione

Runtime usato: `stark_runtime/py3.14.7-sqlite3.54.0/python.exe`, sempre con `-B -s`, `PYTHONHASHSEED=0`, `PYTHONUTF8=1`. Nessuna
rete. Le evidenze restano fuori dal repository e non vengono riscritte:

- `stark_evidence/er05_e3b4/catalog` (catalogo del venue, CATALOG.json con SHA256 nel protocollo);
- `stark_evidence/er05_e3b4/runs_seed0/{PRIMARY,TIMING_FAST,TIMING_SLOW,FEE_STRESS}/{APR,PAID,SMART,ETH}` (16 run completate);
- `stark_evidence/er05_e2a/run_20261014_102759` (solo `market_metadata.json`).

Ogni file di input viene confrontato con l'hash in [PROTOCOL.json](PROTOCOL.json) prima dell'uso; una differenza ferma l'analisi.

## Comandi (dalla radice del repository)

```bash
PY=../stark_runtime/py3.14.7-sqlite3.54.0/python.exe
E=../stark_evidence
OUT=research/ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS/results
export PYTHONHASHSEED=0 PYTHONUTF8=1

# 1. diagnosi delle 16 run esistenti (~2 min)
$PY -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose --evidence $E/er05_e3b4 \
    --dataset $E/er05_e2a/run_20261014_102759 --output $OUT

# 2. strumento open-loop su PRIMARY, un processo per mercato (misurati: APR 2,5 min, SMART 3,8, PAID 13, ETH 32)
sh research/ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS/launch_reexecution.sh PRIMARY ETH PAID SMART APR

# 3. valutazione preregistrata e tabelle
$PY -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.evaluate $OUT
$PY -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.present $OUT

# 4. test mirati (solo questo pacchetto)
$PY -B -s -m pytest -p no:cacheprovider -q research/ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS/test_exe01.py
```

I tempi misurati sono nei log in `results/logs/`. I passi 1, 3 e 4 sono deterministici: con gli stessi input producono gli stessi
file. Lo strumento open-loop scrive un JSON per mercato senza tempi di esecuzione al suo interno.
