# ER03 — Qualificazione dei dati

**GATE 1: `FAILED_NO_QUALIFIED_SESSION`. Zero sessioni ammesse, inclusa una eventuale replica parziale INJ. Nessun outcome nuovo calcolato.**

## Stato e perimetro

Repository RFlow02/trading_bot, `master`, HEAD `099eb7553dd4cbb785fadac0278fed2d3223cc76`. Stato iniziale: due modifiche (`pair_selection/selector_files/market_universe_updated.py`, `run_tests.py`) e un untracked (`Claude outputs/D1_3_3C_RECOVERY_CLOCK_UNAPPLIED.patch`). I log Git prima/dopo e gli hash di preservazione sono separati. Nessun commit, push, modifica produttiva o acquisizione.

Inventariati 4.246 contenitori JSONL/NDJSON nei tre root di `inventory_scope.json`, incluse copie e ignorati. Identificati 14 raw con SESSION_START, 14 session_id/SHA distinti. Hash iniziali per 22.111 file di repository/evidence/consent/Audit03/Audit04 e binari Python selezionati. Runtime e pin librerie in `runtime_attestation.json`. I 4 contenitori vuoti (retained_at_stop.ndjson, size zero) e i log non raw restano nel catalogo `data_containers.json`; non diventano sessioni eleggibili.

I file sotto sources/ del Project sono riferimenti di sola lettura. Nessuna ricevuta di consenso storica autorizza una cattura nuova. L’inventario non copre l’intero disco o dati remoti.

## Catture riconosciute

| File / percorso relativo | Simboli | Inizio–fine exchange UTC | Esito |
|---|---|---|---|
| trading_bot/research/outputs/mexc_public_session_001.jsonl | BTC/USDT | 2026-10-04T21:21:55.943+00:00 — 2026-10-04T21:22:54.842+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/mexc_public_session_002.jsonl | BTC/USDT | 2026-10-04T21:37:06.842+00:00 — 2026-10-04T21:38:05.742+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/mexc_public_session_003.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05T06:05:55.542+00:00 — 2026-10-05T06:35:54.243+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.raw.jsonl | CT/USDT, CRV/USDT, ZRO/USDT | 2026-10-06T09:02:21.056+00:00 — 2026-10-06T09:17:33.756+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.raw.jsonl | DOT/USDT, NMR/USDT, ASTER/USDT | 2026-10-06T16:34:38.626+00:00 — 2026-10-06T17:04:48.336+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.raw.jsonl | ZRO/USDT, DOT/USDT, INJ/USDT | 2026-10-06T12:06:27.222+00:00 — 2026-10-06T12:36:40.528+00:00 | NO_ASSOCIATED_Q0_PRE_AND_CLOSURE_FOUND, NO_ORIGINAL_RAW_MANIFEST_FOUND |
| trading_bot/research/outputs/adoption_v1/phase_a/adoption_phase_a_20261005_211513.raw.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05T19:15:50.543+00:00 — 2026-10-05T19:30:59.342+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/adoption_v1/phase_b/adoption_phase_b_20261005_211513.raw.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05T19:35:57.842+00:00 — 2026-10-05T19:51:05.748+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/adoption_v1/phase_c/adoption_soak_30m_20261005_211513.raw.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05T19:54:57.042+00:00 — 2026-10-05T20:25:07.542+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.raw.jsonl | 龙虾/USDT, ZANO/USDT, CASHCAT/USDT | 2026-10-07T06:02:40.251+00:00 — 2026-10-07T06:04:09.196+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.raw.jsonl | 龙虾/USDT, MOVR/USDT, LYN/USDT | 2026-10-07T06:55:39.350+00:00 — 2026-10-07T07:25:50.150+00:00 | NO_TARGET_SYMBOLS |
| trading_bot/research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.raw.jsonl | USELESS/USDT, MBG/USDT, SAND/USDT | 2026-10-07T10:41:57.508+00:00 — 2026-10-07T11:12:20.326+00:00 | NO_TARGET_SYMBOLS |
| stark_evidence/econ_research_02d/capture/capture.raw.jsonl | BRL/USDT, ETC/USDT, SHIB/USDT | 2026-10-12T17:08:50.279+00:00 — 2026-10-12T17:39:25.571+00:00 | NO_TARGET_SYMBOLS |
| stark_evidence/econ_research_02e/capture/capture.raw.jsonl | ENA/USDT, BNB/USDT, INJ/USDT | 2026-10-12T18:10:47.814+00:00 — 2026-10-12T18:41:01.114+00:00 | ORIGINAL_ER02E_SESSION |

## Sessione originale ER02E

Session_id `0d8d9047968b43e4801d47be42712741`, SHA256 `3904b10d3b2cd6692d33f45569b94e34f96d1f21f5670bcdf5ec3ca5bab30107`; 12 ottobre 2026 18:10:47.814–18:41:01.114 UTC (20:10:47.814–20:41:01.114 Europe/Rome). 54.362 ticker, 24.854 book ACTIVE, 5.279 trades; ricezione raw 1.813,3153448 s inclusa fase iniziale/finale, receive window summary 1.800,0017234 s. Il totale raw è 84.509 record; 84.495 sono record market col timing. Session start/end e 12 stream events sono separati. Audit/ER02F/G non sono altre catture.

## Candidata realmente distinta con INJ

`trading_bot/research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.raw.jsonl`, session_id `0069d3aa593746deae86b29a2ba06ee8`, SHA256 `52252d0c147e6674daa06ad088e35d02ae02a53faa90231bfc8cb3e62b106340`. 6 ottobre 12:06:27.222–12:36:40.528 UTC (14:06–14:36 Europe/Rome), nessuna sovrapposizione exchange né receive-wall con ER02E. ZRO/DOT/INJ: 54.381 ticker, 24.338 book ACTIVE, 6.941 trades, zero JSON invalidi. Summary COMPLETE, receive window 1.800,0016688 s, zero drop/reject/recovery/troncamento e finale ACTIVE. Questi sono controlli preliminari raw/summary, non un pass del replay.

**Motivo di esclusione decisivo:** non trovati pre-selection/closure Q0 associati alla sessione; raw contiene zero CLOCK_SAMPLE. Nessun manifest originario raw individuato nel sottoalbero adoption_v1. Non si può riusare Q0 ER02E di sei giorni dopo né costruirlo dai soli wall timestamp. Mancano ENA e BNB, ma questa mancanza limita la portata e da sola non vieterebbe una replica parziale INJ. Nessun markout/fill economico della candidata è stato letto o calcolato.

## Integrità delle fonti

325 voci nei manifest storici allargati: 324 MATCH; una MISMATCH del manifest ER02D pre-fix contro il file corrente, con revisione originale archiviata che soddisfa quel digest. Il fix dello step è documentato nel report ER02D §2 e il manifest del fix verifica il file corrente; i pin successivi ER02E sono coerenti. Tutte le voci Audit03/Audit04 e tutti i manifest ER02E sono MATCH. Due errori iniziali di base relativa del manifest ER02D capture sono corretti nel nuovo verificatore con convenzione esplicita, senza alterare lo storico. Vedi JSON originali e resolved.

Tutti e sette i file del freeze Audit04 corrispondono ai digest. Python 3.14.7, ccxt 4.5.78, tre class source pin e cinque source pin della capture originali corrispondono; nessun exchange connesso istanziato per attestarli. Snapshot adapter disponibile nel workspace `outputs/economic_code_audit_04/`, dipendente da Audit03 e dagli script ER02E/02D/code_audit_02 effettivamente esistenti.

## Condizioni per procedere

Servono input distinti con Q0 proprio, manifest/provenienza, tre stream per simbolo, durata e qualità del protocollo. Poi runner parametrizzato isolato, parità completa ER02E, suite/regressioni concluse e freeze prima degli outcome. La nuova acquisizione pubblica richiede autorizzazione esplicita; istruzioni in ER03_CAPTURE_RUNBOOK.md. Gate 2–6 non superati in questa preparazione.
