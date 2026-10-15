#!/bin/sh
# usage: launch.sh all|closed|open   (parallel; closed = X0-excluded closed-loop replays,
#        open = open-loop delta 50/100 and X0-excluded delta 0)
MODE=${1:-all}
cd /c/Users/flavi/Documents/Python/Progetti/trading_bot
E=/c/Users/flavi/Documents/Python/Progetti/stark_evidence
PY=/c/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe
OUT=research/ER05_SIM02_BOOK_ALIGNMENT/results
CLOSED=$E/er05_sim02/runs_x0ex/PRIMARY
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTHONHASHSEED=0
mkdir -p $OUT/logs $CLOSED
job() {  # name, command...
  name=$1; shift
  ( start=$(date +%s); "$@" > $OUT/logs/$name.log 2>&1; echo "exit=$? elapsed=$(( $(date +%s) - start ))" >> $OUT/logs/$name.log ) &
}
for M in ETH PAID SMART APR; do
  [ "$MODE" = open ] || job closed_$M $PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.closed_loop --protocol research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json \
      --input $E/er05_e2a/run_20261014_102759 --catalog $E/er05_e3b4/catalog --scenario PRIMARY --symbol $M/USDT --output $CLOSED/$M
  [ "$MODE" = closed ] && continue
  for D in 50 100; do
    job open_${M}_$D $PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align run --evidence $E/er05_e3b4 \
        --dataset $E/er05_e2a/run_20261014_102759 --market $M --delta $D --output $OUT
  done
  job open_${M}_0_X0EX $PY -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align run --evidence $E/er05_e3b4 \
      --dataset $E/er05_e2a/run_20261014_102759 --market $M --delta 0 --exclude-x0 --output $OUT
done
wait
