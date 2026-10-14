#!/bin/sh
# usage: launch_reexecution.sh RUN MARKET...   (open-loop Paper instrument, one process per market, in parallel)
RUN=$1; shift
cd /c/Users/flavi/Documents/Python/Progetti/trading_bot
E=/c/Users/flavi/Documents/Python/Progetti/stark_evidence
PY=/c/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe
OUT=research/ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS/results
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTHONHASHSEED=0
mkdir -p $OUT/logs
for M in "$@"; do
  (
    start=$(date +%s)
    $PY -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.reexecute --evidence $E/er05_e3b4 \
      --dataset $E/er05_e2a/run_20261014_102759 --run $RUN --market $M --output $OUT > $OUT/logs/reexecute_${RUN}_$M.log 2>&1
    echo "exit=$? elapsed=$(( $(date +%s) - start ))" >> $OUT/logs/reexecute_${RUN}_$M.log
  ) &
done
wait
