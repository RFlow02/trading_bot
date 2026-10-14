#!/bin/sh
# usage: launch.sh SEED OUTROOT SCENARIO...   (runs every cohort symbol for each scenario, 8 at a time)
SEED=$1; OUT=$2; shift 2
cd /c/Users/flavi/Documents/Python/Progetti/trading_bot
E=/c/Users/flavi/Documents/Python/Progetti/stark_evidence
PY=/c/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTHONHASHSEED=$SEED
mkdir -p $OUT/logs
for S in "$@"; do for M in APR PAID SMART ETH; do echo "$S $M"; done; done | xargs -P 8 -L 1 sh -c '
  start=$(date +%s)
  '"$PY"' -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner run --protocol research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json \
    --input '"$E"'/er05_e2a/run_20261014_102759 --catalog '"$E"'/er05_e3b4/catalog --scenario $0 --symbol $1/USDT \
    --output '"$OUT"'/$0/$1 > '"$OUT"'/logs/$0_$1.log 2>&1
  echo "exit=$? elapsed=$(( $(date +%s)-start ))" >> '"$OUT"'/logs/$0_$1.log'
