# STARK — Temporal Observability & Sampling V1

Stato: **COMPLETE_OFFLINE_READOUT**.

Origine: **SYNTHETIC_DETERMINISTIC_NOT_MEXC**. Gli input di fixture sono simulati; non sono un'acquisizione MEXC.

Misure della sessione salvata; 400 ms è solo replay controfattuale sugli stessi campioni.

| Coppia | Tentativi | Accettati | Rifiutati | Native coverage % | Intersezione % | Snapshot identici % |
|---|---:|---:|---:|---:|---:|---:|
| IOTX/USDT | 1200 | 1196 | 4 | 100.000000 | 100.000000 | 49.8745 |
| ZK/USDT | 1200 | 1196 | 4 | 100.000000 | 100.000000 | 49.8745 |

Cause multicausa IOTX/USDT: `{"DEPTH_STALE": 1, "RECORD_REJECTED": 1, "TICKER_STALE": 3}`.

Cause multicausa ZK/USDT: `{"DEPTH_STALE": 1, "RECORD_REJECTED": 1, "TICKER_STALE": 3}`.


Il JSON contiene età p50/p95/p99/max per canale, sovrapposizioni, oversleep, ritardo cumulativo, tempi software/stream/record/callback, intervalli fra record e ledger dei gap esclusi, match/lag markout per lato, CPU/RSS/disco e costi delle fasi. Contatori watch-return non equivalgono a eventi di rete, aggiornamenti economicamente distinti o informazione indipendente. La freshness tra tentativi e la causalità rete/venue restano non identificabili.
