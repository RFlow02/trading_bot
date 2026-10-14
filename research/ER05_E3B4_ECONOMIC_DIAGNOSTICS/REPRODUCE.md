# ER05-E3B-4 — Riproduzione deterministica

Offline, dalla root di `trading_bot`, con il runtime pinned Python 3.14.7/SQLite 3.54.0 e l'archivio sigillato
`stark_evidence/er05_e2a/run_20261014_102759` (manifest `f8f7b16a…`). Nessuna rete, credenziale o ordine. Ogni output
va in una directory nuova; catalogo e run (circa 3 GB + 0,1–0,5 GB per run) restano fuori dal repository.

```bash
cd /c/Users/flavi/Documents/Python/Progetti/trading_bot
PY=/c/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe
E=/c/Users/flavi/Documents/Python/Progetti/stark_evidence
P=research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json      # SHA256 f84c827d…
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0

# 0. Test (ripetere con PYTHONHASHSEED=12345)
$PY -B -s -m pytest -p no:cacheprovider -q research/ER05_E3B4_ECONOMIC_DIAGNOSTICS research/ER05_E3B_CAUSAL_PAPER_INTEGRATION research/ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION

# 1. Catalogo venue dell'intera sessione (circa 6 minuti)
$PY -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner catalog --protocol $P --input $E/er05_e2a/run_20261014_102759 --output $E/er05_e3b4/catalog

# 2. Una run (scenario ∈ PRIMARY, FEE_STRESS, TIMING_FAST, TIMING_SLOW; simbolo ∈ coorte)
$PY -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner run --protocol $P --input $E/er05_e2a/run_20261014_102759 \
    --catalog $E/er05_e3b4/catalog --scenario PRIMARY --symbol ETH/USDT --output $E/er05_e3b4/runs_seed0/PRIMARY/ETH
#    oppure tutte le 16 run, 8 processi alla volta (circa 1 ora; ETH è la più lenta):
#    $E/er05_e3b4/launch.sh 0 $E/er05_e3b4/runs_seed0 PRIMARY FEE_STRESS TIMING_FAST TIMING_SLOW

# 3. Audit, analisi, confronti e tabelle
$PY -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.analyze --protocol $P --input $E/er05_e2a/run_20261014_102759 \
    --catalog $E/er05_e3b4/catalog --runs $E/er05_e3b4/runs_seed0 --output research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/results
$PY -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.charts research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/results PRIMARY research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/results/PRIMARY_EQUITY.svg
```

**Determinismo.** Le quattro run PRIMARY sono state ripetute con `PYTHONHASHSEED=12345` in processi distinti
(`runs_seed12345`). `TRACE.jsonl.gz` (gzip con mtime 0), `SUMMARY.json` e `ORDERS.json` devono essere byte-identici a
`runs_seed0`, e così le analisi derivate: vedi `results/DETERMINISM.json`.

**Riproduzione di E3B-3.** `results/PROTOCOL_REPRO.json` con lo stesso runner rigenera la finestra ETH di 300 s di
E3B-3 (stessa contabilità, 81 fill): `results/PHASE1_REVIEW.json`.

`launch.sh` (copiato nel package e in `stark_evidence/er05_e3b4`) è un wrapper di `xargs -P 8` sul comando del passo 2. I log dei processi
sono in `runs_*/logs`, il log del catalogo in `logs/catalog.log`.
