#!/bin/sh
# usage: launch.sh SEED OUTROOT MARKET...   (SKEW_030 under the INV-01 protocol, reusing the E3B-4 catalog)
SEED=$1; OUT=$2; shift 2
cd /c/Users/flavi/Documents/Python/Progetti/trading_bot
E=/c/Users/flavi/Documents/Python/Progetti/stark_evidence
PY=/c/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTHONHASHSEED=$SEED
mkdir -p $OUT/logs $OUT/SKEW_030
for M in "$@"; do echo "$M"; done | xargs -P 8 -L 1 sh -c '
  start=$(date +%s)
  '"$PY"' -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner run --protocol research/ER05_INV01_INVENTORY_SKEW/PROTOCOL.json \
    --parent-protocol research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json \
    --input '"$E"'/er05_e2a/run_20261014_102759 --catalog '"$E"'/er05_e3b4/catalog --scenario SKEW_030 --symbol $0/USDT \
    --output '"$OUT"'/SKEW_030/$0 > '"$OUT"'/logs/SKEW_030_$0.log 2>&1
  echo "exit=$? elapsed=$(( $(date +%s)-start ))" >> '"$OUT"'/logs/SKEW_030_$0.log'
