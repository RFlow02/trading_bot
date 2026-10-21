# Smoke pubblico finale e replay

20 ottobre 2026, 130 secondi, codice di revisione con receipt OFFLINE_QUALIFIED
limitata al trial Paper. Metadata: 336 coppie; sei candidate automatiche.
Esito **NO_ADMITTED_PAIRS**, shortlist vuota, 0 ordini venue. Nessuna credenziale,
query account o operazione firmata. La receipt corretta non sostituisce i gate.

2210 frame: {'bbo': 1837, 'clock': 130, 'l2Book': 150, 'trades': 93}. Capture COMPLETE,
2212 record, 2360649 byte payload.
Receive→processing locale: p50 1.0ms,
p95 8ms, max 19ms.
Non è latenza del matching engine né un benchmark di esecuzione reale.

| Coin | L2 intervallo p50 /p95 ms | BBO intervallo p50 /p95 ms | Gate non PASS |
| --- | --- | --- | --- |
| @142 | 5373.0 / 5502 | 138 / 1011 | coverage_ratio:FAIL, post_fill_move_sample_count:FAIL, spread_mean_bps:FAIL, spread_persistence_ratio:FAIL, two_sided_depth_persistence:UNAVAILABLE |
| @107 | 5373.0 / 5502 | 193 / 817 | coverage_ratio:FAIL, two_sided_depth_persistence:UNAVAILABLE |
| @151 | 5372.5 / 5502 | 183.0 / 974 | coverage_ratio:FAIL, post_fill_move_sample_count:UNAVAILABLE, spread_mean_bps:FAIL, spread_persistence_ratio:FAIL |
| @272 | 5372.0 / 5502 | 181 / 865 | coverage_ratio:FAIL, post_fill_move_sample_count:UNAVAILABLE |
| @334 | 5372.0 / 5502 | 3065.0 / 24964 | coverage_ratio:FAIL, post_fill_move_sample_count:UNAVAILABLE, volatility_to_spread_ratio:UNAVAILABLE |
| @260 | 5372.5 / 5502 | 729.0 / 7362 | coverage_ratio:FAIL, post_fill_move_sample_count:UNAVAILABLE, two_sided_depth_persistence:FAIL |

Snapshot L2 sostituiscono tutto il book. Il campione non giustifica 100ms né
qualifica una SLA: feed/cadenza sono quelli osservati su questa connessione.
Freshness configurata 5000 ms: può escludere intervalli L2 più lunghi e i gate
mantengono UNAVAILABLE su depth troncata o markout insufficienti. Nessun aumento
dei limiti per ottenere tre coppie. I 179 print trade stale iniziali esclusi non
sono fill Paper ricostruiti; dopo ammissione un caso simile causa quarantena.

Replay offline: **EXACT_REPLAY, 2212 record verificati**, inclusi selezione e report.
Questo dataset pubblico non ha cicli di esecuzione, quindi non dimostra fill
pubblici. Quelli sintetici hanno 417 record con traiettoria completa e confronto
per decisione. Nessun PnL sintetico attribuito al mercato reale.

DB SHA256 `72a44edf79a9f114acb605e842cd98203cff8dc355bb8585fdba36b611cb523b`.
Header SHA256 `4e0c1b97a619199798025b2088941bb05b326cb640c9bc61d24d1c412c82cb12`.
Sorgenti SHA256 `49ca064f9d282c111c0e84d44db55a771eee0d4c8bc4307ce027f77d9a4226c5` (431 file normalizzati).
Dataset grezzo conservato nel workspace `hl_migration_20261020/public_smoke_review/capture`;
non caricato su Git. Frame WS includono wire_text/hash; metadata/candele REST
sono payload JSON nel header/eventi con log di richiesta e digest della risposta,
non una copia separata di ogni byte HTTP. Le evidenze sintetiche sono rigenerabili.

Operazioni:

```powershell
python -B -s -m research.run_hyperliquid_paper run --config config/hyperliquid_u1_paper_pilot_v1.json --output <nuovo-output> --seconds 180 --max-candidates 6
python -B -s -m research.run_hyperliquid_paper inspect --capture <output>/capture
python -B -s -m research.run_hyperliquid_paper replay --capture <output>/capture --output <nuovo-replay>
```

Runtime sigma in MarketState: stimatore nativo su 5 rendimenti di snapshot;
volatilità V1: rendimenti a orizzonte fisso su ricezioni. Non sono lo stesso
orizzonte economico. Calibrazione HL e sensibilità al feed rimangono necessarie;
non si trasferisce una qualificazione MEXC a queste nuove assunzioni.
