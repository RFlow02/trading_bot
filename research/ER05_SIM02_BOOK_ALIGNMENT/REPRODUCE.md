# ER05-SIM-02 — Riproduzione

Runtime `stark_runtime/py3.14.7-sqlite3.54.0/python.exe` con `-B -s`, `PYTHONHASHSEED=0`, `PYTHONUTF8=1`; nessuna rete. Input
verificati con SHA256 contro i protocolli SIM-01, EXE-01 ed E3B-4.

```bash
PY=../stark_runtime/py3.14.7-sqlite3.54.0/python.exe
E=../stark_evidence
OUT=research/ER05_SIM02_BOOK_ALIGNMENT/results
export PYTHONHASHSEED=0 PYTHONUTF8=1

# 1. flusso riallineato a delta 0 identico all'originale, evento per evento (circa 1 min)
$PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align validate --evidence $E/er05_e3b4 --output $OUT

# 2. curva di allineamento (circa 15 s)
$PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align curve --evidence $E/er05_e3b4 --output $OUT

# 3. evidenza sui print X0 (circa 1 min) e test di priorità di prezzo (circa 1 min)
$PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align x0 --evidence $E/er05_e3b4 --output $OUT
$PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align priority --evidence $E/er05_e3b4 --output $OUT

# 4. replay a ciclo chiuso senza X0 e open-loop (16 processi in parallelo; ETH circa 45 min)
sh research/ER05_SIM02_BOOK_ALIGNMENT/launch.sh all

# 5. confronto a ciclo chiuso (circa 5 min) e verdetti preregistrati
$PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.analyze_closed --evidence $E/er05_e3b4 \
    --corrected $E/er05_sim02/runs_x0ex/PRIMARY --dataset $E/er05_e2a/run_20261014_102759 --output $OUT
$PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align evaluate --output $OUT

# 6. test
$PY -B -s -m pytest -p no:cacheprovider -q research/ER05_SIM02_BOOK_ALIGNMENT/test_sim02.py
```

I passi 1, 2, 3 e 5 danno file identici con `PYTHONHASHSEED=12345` (`results/DETERMINISM.json`). Le run del passo 4 sono state
eseguite una volta; gli hash delle run a ciclo chiuso sono in `results/CLOSED_LOOP_RUNS.json`.
