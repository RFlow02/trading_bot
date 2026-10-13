# ER05-B3 — Data readiness

Audit offline del 13 ottobre 2026. Inventario nei quattro repository indicati e nell'intero workspace locale, senza scritture nei dati storici o nelle sources sincronizzate. File .jsonl/.ndjson classificati per contenuto; journal, ledger derivati, clock/REST e copie non sono automaticamente sessioni di mercato indipendenti. I result/receipts dei driver probe sono inventariati separatamente.

**44 percorsi di cattura, 39 hash distinti: 15 raw legacy/validated e 24 native distinti (29 percorsi native).** Inoltre 15 driver probe, 13 source ID distinti, durata ~16–82 s; due replay_prefix riusano gli stessi receipt. Le quattro famiglie di copie identiche sono in results/DATA_AUDIT.json. Né hash diversi né source ID diversi provano indipendenza statistica. Un suffisso incompleto e un tentativo fallito restano nell'inventario; non diventano un campione qualificato.

## Inventario completo delle catture distinte per bytes

I tempi sono exchange originali, distinti dagli span monotonic. Non sono orari di disponibilità operativa né durata utile dopo bootstrap. SHA completi, percorsi assoluti, schema, conteggi, summary e provenienza sono nel JSON allegato. Alcune summary storiche mancano: assenza esplicita, nessuna manifest certification inventata.

| Fonte originale/copia rappresentante | Simboli | Finestra exchange UTC (primo/ultimo evento) | Span ricezione s | SHA256, prefisso |
|---|---|---|---:|---|
| workspace/d1_4a/public_shadow/frames.ndjson | ETHUSDT | 2026-10-11 08:24:48 / 2026-10-11 08:24:48 | 0.000 | bf148e4fe8355cf9 |
| workspace/d1_4a/public_shadow_final/frames.ndjson | ETHUSDT | 2026-10-11 08:42:41 / 2026-10-11 08:44:07 | 85.506 | a609b66fdf8a3538 |
| workspace/final_paper_qualification_evidence/public_disabled_preflight/frames.ndjson | ETHUSDT | 2026-10-11 20:13:41 / 2026-10-11 20:14:53 | 71.104 | ce71b4ceb359d3d1 |
| workspace/outputs/d1_4b10_1/historical_copies/paper_trial3/frames.ndjson | ETHUSDT | 2026-10-12 08:23:24 / 2026-10-12 08:24:31 | 67.603 | 0b79654ee77be462 |
| workspace/outputs/d1_4b10_1/historical_copies/paper_trial4/frames.ndjson | ETHUSDT | 2026-10-12 08:37:16 / 2026-10-12 08:38:24 | 68.106 | 34167e721bc69c4a |
| workspace/outputs/economic_research_03_run_20261013_072000Z/capture/capture.raw.jsonl | ENA/USDT, BNB/USDT, INJ/USDT | 2026-10-13 07:20:07 / 2026-10-13 07:50:16 | 1808.985 | 3dc35b1c5519e7be |
| stark_evidence/d1_4b10/shadow_disabled/frames.ndjson | ETHUSDT | 2026-10-12 09:28:14 / 2026-10-12 09:29:25 | 71.498 | 57a0306a113c68a6 |
| stark_evidence/d1_4b4/public_shadow/frames.ndjson | ETHUSDT | 2026-10-11 12:35:38 / 2026-10-11 12:36:39 | 61.206 | 862c70e3ca5a7755 |
| stark_evidence/d1_4b4/public_shadow_bounded/frames.ndjson | ETHUSDT | 2026-10-11 12:41:13 / 2026-10-11 12:42:35 | 81.605 | f52f4204215f090e |
| stark_evidence/d1_4b4/public_shadow_final/frames.ndjson | ETHUSDT | 2026-10-11 12:52:46 / 2026-10-11 12:54:06 | 79.805 | 924fb4cf51bf1123 |
| stark_evidence/d1_4b4/public_shadow_owner_close/frames.ndjson | ETHUSDT | 2026-10-11 12:59:18 / 2026-10-11 13:00:40 | 81.911 | 6de7be68ffec7625 |
| stark_evidence/d1_4b5/public_shadow/frames.ndjson | ETHUSDT | 2026-10-11 16:33:56 / 2026-10-11 16:35:15 | 79.404 | bb958b080d17fcb9 |
| stark_evidence/d1_4b6/public_shadow/frames.ndjson | ETHUSDT | 2026-10-11 18:06:42 / 2026-10-11 18:12:35 | 352.410 | 24da5a664dcde946 |
| stark_evidence/d1_4b7/shadow_disabled_1/frames.ndjson | ETHUSDT | 2026-10-11 19:18:35 / 2026-10-11 19:19:47 | 72.002 | c53b7af7b6af6468 |
| stark_evidence/d1_4b7/shadow_disabled_2/frames.ndjson | ETHUSDT | 2026-10-11 19:20:21 / 2026-10-11 19:21:32 | 71.205 | 0d1a0a5166c6afe9 |
| stark_evidence/d1_4b7/shadow_disabled_final/frames.ndjson | ETHUSDT | 2026-10-11 19:38:07 / 2026-10-11 19:39:19 | 71.904 | a6880d79c5323d37 |
| stark_evidence/d1_4b8/shadow_disabled_1/frames.ndjson | ETHUSDT | 2026-10-12 06:50:36 / 2026-10-12 06:51:46 | 70.516 | 591f824200571bf4 |
| stark_evidence/d1_4b8/shadow_disabled_2/frames.ndjson | ETHUSDT | 2026-10-12 06:51:59 / 2026-10-12 06:53:10 | 71.301 | 2ad200419eaa3db7 |
| stark_evidence/econ_research_02d/capture/capture.raw.jsonl | BRL/USDT, ETC/USDT, SHIB/USDT | 2026-10-12 17:08:50 / 2026-10-12 17:39:25 | 1835.170 | 8cb2ffc0615200d4 |
| stark_evidence/econ_research_02e/capture/capture.raw.jsonl | ENA/USDT, BNB/USDT, INJ/USDT | 2026-10-12 18:10:47 / 2026-10-12 18:41:01 | 1813.315 | 3904b10d3b2cd669 |
| stark_evidence/first_supervised_paper_broute65/frames.ndjson | ETHUSDT | 2026-10-11 20:50:24 / 2026-10-11 20:51:26 | 62.209 | 9521d00bb20f220b |
| stark_evidence/prepaper_stress/shadow_gaps_1/frames.ndjson | ETHUSDT | 2026-10-12 06:17:36 / 2026-10-12 06:23:22 | 346.107 | 2a55064c12808374 |
| stark_evidence/trial2/gate0_shadow_disabled/frames.ndjson | ETHUSDT | 2026-10-12 07:50:59 / 2026-10-12 07:51:03 | 3.997 | 821b5192808cbcb4 |
| stark_evidence/trial2/gate0_shadow_disabled_2/frames.ndjson | ETHUSDT | 2026-10-12 07:52:32 / 2026-10-12 07:53:43 | 71.306 | 587f5d7389e56140 |
| stark_evidence/trial2/paper_trial2/frames.ndjson | ETHUSDT | 2026-10-12 08:02:51 / 2026-10-12 08:03:57 | 66.108 | 77b73078b34f1d3a |
| stark_evidence/trial3_prep/shadow_disabled/frames.ndjson | ETHUSDT | 2026-10-12 08:13:49 / 2026-10-12 08:15:00 | 71.599 | 482b3535364d0d1e |
| stark_evidence/trial5/paper_trial5/frames.ndjson | ETHUSDT | 2026-10-12 11:54:33 / 2026-10-12 11:55:41 | 67.704 | a55fb24b848df321 |
| trading_bot/research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.raw.jsonl | CT/USDT, CRV/USDT, ZRO/USDT | 2026-10-06 09:02:21 / 2026-10-06 09:17:33 | 912.673 | d4fbe0893067cec6 |
| trading_bot/research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.raw.jsonl | DOT/USDT, NMR/USDT, ASTER/USDT | 2026-10-06 16:34:38 / 2026-10-06 17:04:48 | 1809.709 | 843de395cba1ac63 |
| trading_bot/research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.raw.jsonl | ZRO/USDT, DOT/USDT, INJ/USDT | 2026-10-06 12:06:27 / 2026-10-06 12:36:40 | 1813.280 | 52252d0c147e6674 |
| trading_bot/research/outputs/adoption_v1/phase_a/adoption_phase_a_20261005_211513.raw.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05 19:15:50 / 2026-10-05 19:30:59 | 908.800 | 5d8e0dc3a26ce863 |
| trading_bot/research/outputs/adoption_v1/phase_b/adoption_phase_b_20261005_211513.raw.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05 19:35:57 / 2026-10-05 19:51:05 | 907.897 | 10b16c06f86ff66c |
| trading_bot/research/outputs/adoption_v1/phase_c/adoption_soak_30m_20261005_211513.raw.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05 19:54:57 / 2026-10-05 20:25:07 | 1810.511 | 19b6311e3872f68d |
| trading_bot/research/outputs/mexc_public_session_001.jsonl | BTC/USDT | 2026-10-04 21:21:55 / 2026-10-04 21:22:54 | 58.845 | c82142df244981bb |
| trading_bot/research/outputs/mexc_public_session_002.jsonl | BTC/USDT | 2026-10-04 21:37:06 / 2026-10-04 21:38:05 | 58.880 | 0fad1e522f7a2107 |
| trading_bot/research/outputs/mexc_public_session_003.jsonl | BTC/USDT, PYTH/USDT | 2026-10-05 06:05:55 / 2026-10-05 06:35:54 | 1798.690 | 5fa374c3e94e8428 |
| trading_bot/research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.raw.jsonl | 龙虾/USDT, ZANO/USDT, CASHCAT/USDT | 2026-10-07 06:02:40 / 2026-10-07 06:04:09 | 88.871 | f2cb3a68dac729ec |
| trading_bot/research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.raw.jsonl | 龙虾/USDT, MOVR/USDT, LYN/USDT | 2026-10-07 06:55:39 / 2026-10-07 07:25:50 | 1810.820 | f513b8cf7d8920f8 |
| trading_bot/research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.raw.jsonl | USELESS/USDT, MBG/USDT, SAND/USDT | 2026-10-07 10:41:57 / 2026-10-07 11:12:20 | 1822.770 | 4f591a95840cdec3 |

## Due sessioni lunghe del set storico già qualificato

ER02E: session_id 0d8d9047968b43e4801d47be42712741, 24854 book /54362 ticker /5279 trade. ER03: e0692d72adc943b98bd72d297fc2c2fe, 34149/54221/11026. Originali manifest raw/summary verificati nuovamente; conteggi esatti, un solo session_id e cinque pin del recorder/supervisor uguali ai source correnti per ciascuna. Recorder COMPLETE, zero drop/reject, banda100 bps per touch, cap5000/lato non troncato, bootstrap2000/lato e FAIL_STOP. Entrambe una sola lineage1/simbolo, nonce osservati non regressivi. Continuità attestata dal produttore, non verifica indipendente di tutti i fromVersion/toVersion/byte wire.

Le altre catture non ereditano questo gate: schema1/legacy non ha continuità certificata; adoption/recovery mantiene tentativi e invalidità proprie; discovery/ranking e ledger fill proxy non sono esecuzioni. Non serve acquisire OHLCV per il path mid/spread senza adattamenti opzionali. Le due candele daily archiviate non sarebbero un feed di esecuzione.

## Geometria multibanda verificata senza outcome

QuoteConfig del protocollo: tre livelli, k2/step2, target300/300, decay1. Tick storici ENA .00001, BNB .01, INJ .001. Per ciascun simbolo griglia1 s dal primo all'ultimo book; ultima fotografia già ricevuta, age<=1000 ms. generate_quotes pubblico **senza inventario** produce la geometria potenziale dei due lati. Non è un book finanziato: in un runtime iniziale cash-only ASK sarebbe zero. Nessun OMS/Paper/Accounting nel calcolo. I campi non utilizzati dell'oggetto di analisi non rappresentano nuove osservazioni.

| Sessione / simbolo | Slot 1 s / freschi / stale | Prezzi teorici coperti / fuori banda | Livelli positivi / assenti entro banda | Trade coincidenti con book ms / gruppi fingerprint identici |
|---|---|---|---|---|
| ER02E ENA/USDT | 1800 / 1514 / 286 | 9084 / 0 | 3269 / 5815 | 0 / 0 |
| ER02E BNB/USDT | 1805 / 1801 / 4 | 10806 / 0 | 4501 / 6305 | 9 / 1 |
| ER02E INJ/USDT | 1803 / 1693 / 110 | 10158 / 0 | 6225 / 3933 | 0 / 9 |
| ER03 ENA/USDT | 1801 / 1733 / 68 | 10398 / 0 | 3758 / 6640 | 4 / 0 |
| ER03 BNB/USDT | 1800 / 1800 / 0 | 10800 / 0 | 4095 / 6705 | 1 / 3 |
| ER03 INJ/USDT | 1801 / 1774 / 27 | 10644 / 0 | 7187 / 3457 | 524 / 3 |

Sempre tre prezzi per lato sui book freschi, tutti entro100 bps. Questo qualifica la **coverage statica del desired al D**, non quella di vecchi ordini in-flight, quote resting durante drift, arrivi o intera profondità. Un livello assente entro una fotografia completa è assenza osservata in quella fotografia; non si estende a un altro istante o oltre banda. Scadenza non è level zero. Nei risultati non vengono simulati fill su quelle assenze.

## Timestamp, disponibilità e identità

Legacy conserva exchange_ms, receive-wall/monotonic, recorder_enqueued_monotonic_ns e writer_dequeued_monotonic_ns. **L'enqueue è campionato dopo payload_factory()**, quindi offre un limite conservativo after-copy per il prefisso del recorder, verificabile nel source pinned raw_market_recorder.py:118–120. Tutti i record market delle due sessioni hanno receive<=enqueue<=dequeue. Può essere una base per uno smoke causale del prefisso registrato; non è il bracket originale available_at di CausalFrame, né l'istante in cui una futura strategia avrebbe osservato il dato. Nessuna assenza totale di timing viene affermata.

Tutti i public_trade_id delle due sessioni sono nulli (5279 e11026). La linea raw/session/hash identifica **il record**, non il trade venue: fingerprint uguali non dimostrano duplicazione e non autorizzano dedup euristica, record distinti non provano print venue distinti. Non si inventano trade_id MEXC. La priorità same-ms trade→book è convenzione Paper; ER03 INJ ha524 trade al ms di un book. I gap di fotografia (ENA ER03 max4.699 s; INJ2.802 s; BNB1.107 s) indicano osservabilità/freshness, non necessariamente version gap.

Native conserva raw wire, receipt originale, decode/apply/available, accepted_trade_indices, from/to version, source/generation/sequence, nonce, top autorevole e prefix digest. Verificati bytes SHA, sequenza e catena dei29 percorsi, zero mismatch; accepted trade IDs presenti, zero duplicate accepted IDs nel singolo file. Questa è integrità del materiale salvato, non prova indipendente di completezza exchange o replay economico.

Il candidato native più lungo senza fault driver è D1.4B-6/public_shadow: SHA24da5a664dcd… (completo nel JSON),7478 frame,3463 depth APPLIED/ACTIVE con top,1345 trade accettati, span ACTIVE348.383 s. Seed REST e qualification sono archiviati. Max receipt→availability4.022 s include bootstrap; sugli ACTIVE del file61.338 ms. Le definizioni non coincidono con la fase ACTIVE consumer storica. Il confronto indipendente WS/REST salvato ha **0 trade verificati,1345 non comparabili, retention non provata**. Gli ID native non garantiscono completezza. Perdita upstream non diventa zero.

I driver probe permettono replay semantico del reducer con seed e seed-point osservato, non Paper multibanda né durabilità economica. Alcuni native trial V2 hanno prove semantiche degli owner per il loro programma originale a un BID: non trasferibili alla nuova ladder; operational paper_qualified=false non è, da solo, una bocciatura dei loro dati. Nessun loro outcome/Policy A è usato per scegliere parametri o concludere redditività.

## Gate finali separati

| Livello | ER02E/ER03 | Native ETH / probe | Decisione ER05-B3 |
|---|---|---|---|
| G1 smoke tecnico | PASS: integrità, top, trades e geometry coverage | Input native utili; qualità dei singoli tentativi distinta | Possibile, non equivale a qualifica economica |
| G2 replay causale qualificato | NOT_EVALUABLE per la qualifica forte richiesta: record identity/upstream multiplicity e feed/arrival semantics incompleti; after-copy può sostenere un modello condizionale dichiarato | Candidato a replay **condizionale del prefix ricevuto**, non già qualificato per questa ladder/coverage/arrival. Full stateful qualification non eseguita | Non attribuire PASS a un programma non eseguito; nessun harness economico pubblicato |
| G3 inferenza economica/statistica | NOT_EVALUABLE: due finestre30 min, stessi giorni/mercati selezionati; niente protocollo OOS multibanda | Sessioni secondi/minuti, scopi shadow/safety; niente campione economico rappresentativo | STOP_CREDIBLE_ECONOMIC_EVALUATION / piano dati |

L'assenza di L3/FIFO reale non vieta ogni replay condizionale. L'assenza di G3 non annullerebbe una futura misura descrittiva qualificata G2. Qui si applica il fallback richiesto: non presentare risultati economici come credibili quando le ipotesi di esecuzione/identità rimangono non identificate. Il piano distingue prima qualifica offline dei native già disponibili, poi acquisizione eventualmente necessaria, mai avviata.
