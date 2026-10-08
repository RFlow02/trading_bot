# Discovery Gate v1 — Numerical Near-Zero Addendum v1

Addendum offline del 2026-10-08 al [precedente audit empirico](DISCOVERY_EMPIRICAL_AUDIT_V1.md). Campagna `mexc_spot_discovery_20261006_v1`, repository `RFlow02/trading_bot`, branch `master`. Nessun nuovo dato di mercato o cambiamento di policy.

## 1. Riepilogo e limiti della conclusione

Sono analizzate **60 celle** BID/ASK × 1s/5s in **15 finestre simbolo / 5 sessioni**: 36 celle di calibrazione dai replay isolati del precedente audit, 12 celle delle tre finestre pulite originarie e 12 celle dei tre test puliti successivi, tenuti separati. Ogni osservazione proviene dalla reference cell R2 `CONTINUOUS / 3 bps / 500 ms / 250 ms`, senza pooling con altri scenari.

**Risultato:** nessun nonzero entra nelle bande fino a `1e-12` bps. Per tutte le bande `1e-11`, `1e-10`, `1e-9`, `1e-8` risultano gli stessi **7 nonzero in 6 celle**: 5 occorrenze in 5 celle di calibrazione e 2 in una cella pulita (LYN BID/5s). Sono 4 negativi e 3 positivi; magnitudini da **1.1266543253896089e-12** a **2.034816759532987e-12 bps**. Nessuna epsilon è selezionata come migliore.

La massima diminuzione del rapporto negativo sul totale valido è **2.941176 punti percentuali** (LYN BID/5s, 17/34 → 16/34). La massima variazione assoluta del rapporto sui soli fuori banda è **1.008403 punti percentuali** (CT ASK/1s). La massima crescita della frazione nella banda è **5.882353 punti percentuali** (LYN BID/5s). **Zero cambiamenti** della condizione numerica D e zero cambiamenti di D qualificato per i campioni/durata, in tutte le otto bande. Gli esiti ufficiali del gate rimangono quelli storici.

Epsilon=0 riconcilia **60/60** conteggi con l’audit precedente: 24 celle con R2 originale e 36 con i replay precedenti, non con report storici assenti. Si contano 238 zeri esatti, 1663 occorrenze valide e 351 mancanti sull’inventario delle celle. Questi totali sono conteggi contabili di **fill × orizzonte**, non un campione IID o un numero di trade indipendenti. Nessuna delle 60 celle è NOT_RECONSTRUCTABLE per il recupero dei valori individuali attualmente disponibili; i report R2 storici delle nove calibrazioni rimangono NOT_AVAILABLE.

La verifica indipendente riproduce tutti i movimenti validi. Per i sette quasi-zero il riferimento razionale esatto sui medesimi operandi binary64 è **non nullo in 7/7 casi**; la massima differenza di aritmetica finale è 8.0308681779057305e-16 bps. Non si dimostra che i sette valori siano interamente rumore floating-point, né che siano movimenti economicamente significativi. La formazione precedente dei mid/tick/quotazioni non è certificata da questo confronto.

## 2. Preflight, file nuovi e protezione dei byte

- HEAD iniziale verificato: `f2c31fcf307b80d798c7029dfb9ea1a3809d3c50`; Python `3.14.7`.
- Baseline prima dell’analisi: **2708/2708**, `OK` (151.508 s).
- Git iniziale: due modifiche locali non staged, `run_tests.py` e `pair_selection/selector_files/market_universe_updated.py`; index vuoto. Restano byte per byte identiche e non staged.
- Manifest di protezione iniziale: 369 file tracked e 135 file runtime in `research/outputs` / `research/state`, inclusi quelli ignorati. Confronto finale degli stessi byte e nomi; anche gli output di replay e il manifest del precedente audit fuori repo sono protetti tramite SHA-256.
- Solo tre nuovi file: questo documento, `research/research_files/discovery_near_zero_audit.py`, `research/research_tests/test_discovery_near_zero_audit.py`. Nessun sorgente o test esistente modificato; report empirico e studio di potenza invariati.

## 3. Provenance e finestre effettivamente disponibili

Si riusa l’inventario del precedente audit, verificandolo contro il registry attuale tramite `Registry.load()` e `campaign()`. Il path predefinito `research/state/exploration_registry.jsonl` rimane assente; la fonte effettiva è `research/outputs/mexc_spot_discovery_20261006_v1/state/exploration_registry.jsonl`. Identità degli eventi, campagna e SHA del registry coincidono col precedente audit. Tutti gli 88 riferimenti di fonte degli eventi sono riverificati, senza append o riparazioni.

| Window | Symbol | Cohort | Session / window ID | Origine delle osservazioni | Esito ufficiale invariato |
| --- | --- | --- | --- | --- | --- |
| W01 | CT/USDT | CALIBRATION | `13b854ad59b141bfa7bab89f70968f96` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W02 | CRV/USDT | CALIBRATION | `13b854ad59b141bfa7bab89f70968f96` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W03 | ZRO/USDT | CALIBRATION | `13b854ad59b141bfa7bab89f70968f96` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W04 | ZRO/USDT | CALIBRATION | `0069d3aa593746deae86b29a2ba06ee8` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W05 | DOT/USDT | CALIBRATION | `0069d3aa593746deae86b29a2ba06ee8` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W06 | INJ/USDT | CALIBRATION | `0069d3aa593746deae86b29a2ba06ee8` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W07 | DOT/USDT | CALIBRATION | `c81e30571b5c4e3c9894876d958536c9` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W08 | NMR/USDT | CALIBRATION | `c81e30571b5c4e3c9894876d958536c9` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W09 | ASTER/USDT | CALIBRATION | `c81e30571b5c4e3c9894876d958536c9` | ISOLATED_PREVIOUS_AUDIT_REPLAY | EXCLUDED_FROM_CAMPAIGN_TESTS |
| W10 | 龙虾/USDT | CLEAN_TEST | `117daa1e0caa49359d5e30156dfefd0b` | ORIGINAL_R2_JOURNAL | FAIL |
| W11 | MOVR/USDT | CLEAN_TEST | `117daa1e0caa49359d5e30156dfefd0b` | ORIGINAL_R2_JOURNAL | NOT_EVALUABLE |
| W12 | LYN/USDT | CLEAN_TEST | `117daa1e0caa49359d5e30156dfefd0b` | ORIGINAL_R2_JOURNAL | FAIL |
| W13 | USELESS/USDT | CLEAN_TEST | `9c906e551d55426689c64bc415ca1d01` | ORIGINAL_R2_JOURNAL | NOT_EVALUABLE |
| W14 | MBG/USDT | CLEAN_TEST | `9c906e551d55426689c64bc415ca1d01` | ORIGINAL_R2_JOURNAL | NOT_EVALUABLE |
| W15 | SAND/USDT | CLEAN_TEST | `9c906e551d55426689c64bc415ca1d01` | ORIGINAL_R2_JOURNAL | NOT_EVALUABLE |

W01–W09 sono `CALIBRATION`, con `EXCLUDED_FROM_CAMPAIGN_TESTS`: si leggono i journal **audit-only** già prodotti dal task precedente. Non viene generato alcun nuovo replay R2, né inventato un report storico. W10–W12 sono le tre finestre pulite della review originaria; W13–W15 sono tre test successivi, distinti. Nessuna CONFIRMATION e nessuna nuova finestra. RUN_VOIDED e ACQUISITION_FAILED rimangono esclusi.

Il journal originale W13–W15 mantiene la discrepanza già documentata: il report dichiara `r2.partial/r2.ledger.jsonl` (NOT_AVAILABLE); il file pubblicato `r2/r2.ledger.jsonl` ha lo SHA dichiarato esatto. Il contenuto è utilizzato come `HASH_VERIFIED_PATH_VARIANT`, senza correggere metadati o file. È una limitazione del path letterale, non un hash errato.

| Session | Raw | Summary | Report letto | Journal letto | Validi / missing nelle celle |
| --- | --- | --- | --- | --- | --- |
| 13b854ad59b141bfa7bab89f70968f96 | research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.raw.jsonl | research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.summary.json | C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/13b854ad59b141bfa7bab89f70968f96/audit_r2.json | C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/13b854ad59b141bfa7bab89f70968f96/audit_r2.ledger.jsonl | 380 / 100 |
| 0069d3aa593746deae86b29a2ba06ee8 | research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.raw.jsonl | research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.summary.json | C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/0069d3aa593746deae86b29a2ba06ee8/audit_r2.json | C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/0069d3aa593746deae86b29a2ba06ee8/audit_r2.ledger.jsonl | 730 / 150 |
| c81e30571b5c4e3c9894876d958536c9 | research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.raw.jsonl | research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.summary.json | C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/c81e30571b5c4e3c9894876d958536c9/audit_r2.json | C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/c81e30571b5c4e3c9894876d958536c9/audit_r2.ledger.jsonl | 195 / 23 |
| 117daa1e0caa49359d5e30156dfefd0b | research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.raw.jsonl | research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.summary.json | research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/r2.json | research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/r2.ledger.jsonl | 285 / 41 |
| 9c906e551d55426689c64bc415ca1d01 | research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.raw.jsonl | research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.summary.json | research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2/r2.json | research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2/r2.ledger.jsonl | 73 / 37 |

L’appendice B conserva path e SHA completi. Raw e summary sono nuovamente validati col loader pubblico schema 2 soltanto per ricercare i book futuri necessari alla verifica indipendente: COMPLETE/FAIL_STOP, identità e conteggi riconciliati. Nessun analizzatore R2 viene rieseguito per cambiare i report.

## 4. Bande fissate prima dei conteggi

La griglia è quella esplicitamente fissata dall’istruzione del task; è implementata prima dell’analisi e non modificata in base ai risultati:

```python
EPSILON_BPS = (0.0, 1e-14, 1e-13, 1e-12, 1e-11, 1e-10, 1e-9, 1e-8)
```

Tutte le bande sono in **bps**, inclusive ai bordi: NEGATIVE se `x < -epsilon`, ZERO_OR_NEAR_ZERO se `abs(x) <= epsilon`, POSITIVE se `x > epsilon`. Epsilon=0 conserva il segno originale e tratta `-0.0` come zero. NaN, infiniti e mancanti non sono zeri. Il reader usa le verifiche strette del precedente audit; dati JSON non finiti vengono rifiutati, `null` manca nel denominatore; sui valori validi non si aggiunge una tolleranza nascosta.

Per ogni banda e cella sono conservati n_valid e n_missing; `n_negative+n_zero_or_near_zero+n_positive=n_valid`. Il rapporto totale è `R=n_negative/n_valid`; il rapporto condizionato è `R_out=n_negative/(n_negative+n_positive)` sui soli fuori banda, oppure NOT_EVALUABLE se il denominatore è zero. `z_epsilon=n_zero_or_near_zero/n_valid`. Delta = valore a epsilon meno valore a epsilon=0. Per confronti fra rapporti il delta è espresso in **punti percentuali**, non variazione percentuale relativa.

## 5. D originale, D controfattuale e campioni insufficienti

La soglia è letta da `discovery_gate.GATE_CONFIG["max_negative_post_fill_ratio"]` (attualmente 0.50), senza numero magico nel modulo. La disuguaglianza descrittiva è `R <= soglia`, con uguaglianza ammessa. Il denominatore ufficiale rimane n_valid: non viene sostituito dai campioni fuori banda.

Si distinguono due colonne, entrambe relative al solo D: **D num** è la disuguaglianza numerica, anche se n è piccolo; **D qual** è la stessa condizione solo se il floor valido originale e la durata originale sono sufficienti, altrimenti NOT_EVALUABLE. Il floor è letto da GATE_CONFIG (10), la durata minima dalla campagna (25 min). Non si impone un nuovo floor ai fuori banda e non si rende PASS una cella con evidenza insufficiente. D qual è un’annotazione di sufficienza dell’addendum, non un nuovo esito ufficiale.

D num a epsilon=0 coincide con la condizione D originale dell’audit per 60/60 celle. Per le calibrazioni “originale” qui significa il precedente replay congelato, non una valutazione storica di campagna. Le classificazioni controfattuali per le altre epsilon trattano la banda come zero; non chiamano `evaluate_gate()` con nuove soglie. Result, reason codes e stato ufficiali non vengono riscritti. Un eventuale PASS di D non equivale al PASS del gate completo.

## 6. Riconciliazione e numerosità per cella

| W | Cella | n_valid | Missing | Neg/zero/pos a ε=0 | Fuori banda ε=0 | D num ε=0 | D qual ε=0 | Confronto ε=0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | ASK:1s | 51 | 9 | 23/16/12 | 35 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W01 | ASK:5s | 51 | 9 | 27/6/18 | 45 | FAIL | NOT_EVALUABLE | MATCH replay precedente |
| W01 | BID:1s | 64 | 2 | 23/28/13 | 36 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W01 | BID:5s | 54 | 12 | 29/8/17 | 46 | FAIL | NOT_EVALUABLE | MATCH replay precedente |
| W02 | ASK:1s | 4 | 0 | 1/3/0 | 1 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W02 | ASK:5s | 3 | 1 | 1/2/0 | 1 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W02 | BID:1s | 6 | 2 | 0/6/0 | 0 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W02 | BID:5s | 4 | 4 | 0/2/2 | 2 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W03 | ASK:1s | 37 | 10 | 13/15/9 | 22 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W03 | ASK:5s | 29 | 18 | 13/4/12 | 25 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W03 | BID:1s | 40 | 15 | 16/13/11 | 27 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W03 | BID:5s | 37 | 18 | 16/6/15 | 31 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W04 | ASK:1s | 102 | 24 | 52/11/39 | 91 | FAIL | FAIL | MATCH replay precedente |
| W04 | ASK:5s | 105 | 21 | 57/3/45 | 102 | FAIL | FAIL | MATCH replay precedente |
| W04 | BID:1s | 114 | 21 | 43/19/52 | 95 | PASS | PASS | MATCH replay precedente |
| W04 | BID:5s | 109 | 26 | 43/5/61 | 104 | PASS | PASS | MATCH replay precedente |
| W05 | ASK:1s | 12 | 3 | 1/4/7 | 8 | PASS | PASS | MATCH replay precedente |
| W05 | ASK:5s | 7 | 8 | 2/0/5 | 7 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W05 | BID:1s | 8 | 3 | 4/3/1 | 5 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W05 | BID:5s | 6 | 5 | 4/1/1 | 5 | FAIL | NOT_EVALUABLE | MATCH replay precedente |
| W06 | ASK:1s | 72 | 5 | 26/10/36 | 62 | PASS | PASS | MATCH replay precedente |
| W06 | ASK:5s | 68 | 9 | 37/2/29 | 66 | FAIL | FAIL | MATCH replay precedente |
| W06 | BID:1s | 64 | 12 | 24/3/37 | 61 | PASS | PASS | MATCH replay precedente |
| W06 | BID:5s | 63 | 13 | 21/4/38 | 59 | PASS | PASS | MATCH replay precedente |
| W07 | ASK:1s | 14 | 4 | 4/1/9 | 13 | PASS | PASS | MATCH replay precedente |
| W07 | ASK:5s | 10 | 8 | 4/0/6 | 10 | PASS | PASS | MATCH replay precedente |
| W07 | BID:1s | 12 | 3 | 3/3/6 | 9 | PASS | PASS | MATCH replay precedente |
| W07 | BID:5s | 9 | 6 | 3/0/6 | 9 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W08 | ASK:1s | 30 | 0 | 18/1/11 | 29 | FAIL | FAIL | MATCH replay precedente |
| W08 | ASK:5s | 29 | 1 | 19/0/10 | 29 | FAIL | FAIL | MATCH replay precedente |
| W08 | BID:1s | 30 | 0 | 24/0/6 | 30 | FAIL | FAIL | MATCH replay precedente |
| W08 | BID:5s | 30 | 0 | 20/0/10 | 30 | FAIL | FAIL | MATCH replay precedente |
| W09 | ASK:1s | 5 | 0 | 1/1/3 | 4 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W09 | ASK:5s | 5 | 0 | 1/0/4 | 5 | PASS | NOT_EVALUABLE | MATCH replay precedente |
| W09 | BID:1s | 10 | 1 | 7/0/3 | 10 | FAIL | FAIL | MATCH replay precedente |
| W09 | BID:5s | 11 | 0 | 8/0/3 | 11 | FAIL | FAIL | MATCH replay precedente |
| W10 | ASK:1s | 21 | 0 | 15/1/5 | 20 | FAIL | FAIL | MATCH R2 originale |
| W10 | ASK:5s | 21 | 0 | 13/0/8 | 21 | FAIL | FAIL | MATCH R2 originale |
| W10 | BID:1s | 34 | 0 | 20/2/12 | 32 | FAIL | FAIL | MATCH R2 originale |
| W10 | BID:5s | 34 | 0 | 19/0/15 | 34 | FAIL | FAIL | MATCH R2 originale |
| W11 | ASK:1s | 5 | 1 | 2/0/3 | 5 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W11 | ASK:5s | 3 | 3 | 1/0/2 | 3 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W11 | BID:1s | 6 | 1 | 3/1/2 | 5 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W11 | BID:5s | 7 | 0 | 6/0/1 | 7 | FAIL | NOT_EVALUABLE | MATCH R2 originale |
| W12 | ASK:1s | 43 | 7 | 17/14/12 | 29 | PASS | PASS | MATCH R2 originale |
| W12 | ASK:5s | 41 | 9 | 24/8/9 | 33 | FAIL | FAIL | MATCH R2 originale |
| W12 | BID:1s | 36 | 9 | 20/10/6 | 26 | FAIL | FAIL | MATCH R2 originale |
| W12 | BID:5s | 34 | 11 | 17/2/15 | 32 | PASS | PASS | MATCH R2 originale |
| W13 | ASK:1s | 6 | 0 | 4/0/2 | 6 | FAIL | NOT_EVALUABLE | MATCH R2 originale |
| W13 | ASK:5s | 6 | 0 | 2/0/4 | 6 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W13 | BID:1s | 9 | 0 | 3/1/5 | 8 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W13 | BID:5s | 9 | 0 | 4/0/5 | 9 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W14 | ASK:1s | 9 | 9 | 0/9/0 | 0 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W14 | ASK:5s | 5 | 13 | 0/5/0 | 0 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W14 | BID:1s | 2 | 6 | 0/2/0 | 0 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W14 | BID:5s | 1 | 7 | 0/0/1 | 1 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W15 | ASK:1s | 4 | 1 | 3/0/1 | 4 | FAIL | NOT_EVALUABLE | MATCH R2 originale |
| W15 | ASK:5s | 5 | 0 | 2/0/3 | 5 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W15 | BID:1s | 8 | 1 | 1/3/4 | 5 | PASS | NOT_EVALUABLE | MATCH R2 originale |
| W15 | BID:5s | 9 | 0 | 5/0/4 | 9 | FAIL | NOT_EVALUABLE | MATCH R2 originale |

Conteggi interi esatti e rapporto negativo coerente entro due ULP, tramite `compare_original()`: **24/24** R2 originali, **36/36** report replay precedenti. Nessun numero ricostruito da una mediana o da un rapporto aggregato. Ogni file è verificato col SHA e col numero globale di righe/fill prima di estrarre i valori. L’audit precedente rimane invariato.

## 7. Distribuzione dei quasi-zero e sensitività

### 7.1 Riepilogo completo per tutte le bande, coorti separate

| Cohort | ε bps | Celle con nonzero nella banda | Occorrenze quasi-zero | Negative/positive riclassificate | max \|ΔR\| pp | max \|ΔR_out\| pp | max Δz pp | Cambi D num | Cambi D qual |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CALIBRATION | 0 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CALIBRATION | 1e-14 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CALIBRATION | 1e-13 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CALIBRATION | 1e-12 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CALIBRATION | 1e-11 | 5 | 5 | 3/2 | 1.960784 | 1.008403 | 1.960784 | 0 | 0 |
| CALIBRATION | 1e-10 | 5 | 5 | 3/2 | 1.960784 | 1.008403 | 1.960784 | 0 | 0 |
| CALIBRATION | 1e-09 | 5 | 5 | 3/2 | 1.960784 | 1.008403 | 1.960784 | 0 | 0 |
| CALIBRATION | 1e-08 | 5 | 5 | 3/2 | 1.960784 | 1.008403 | 1.960784 | 0 | 0 |
| CLEAN_TEST | 0 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CLEAN_TEST | 1e-14 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CLEAN_TEST | 1e-13 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CLEAN_TEST | 1e-12 | 0 | 0 | 0/0 | 0.000000 | 0.000000 | 0.000000 | 0 | 0 |
| CLEAN_TEST | 1e-11 | 1 | 2 | 1/1 | 2.941176 | 0.208333 | 5.882353 | 0 | 0 |
| CLEAN_TEST | 1e-10 | 1 | 2 | 1/1 | 2.941176 | 0.208333 | 5.882353 | 0 | 0 |
| CLEAN_TEST | 1e-09 | 1 | 2 | 1/1 | 2.941176 | 0.208333 | 5.882353 | 0 | 0 |
| CLEAN_TEST | 1e-08 | 1 | 2 | 1/1 | 2.941176 | 0.208333 | 5.882353 | 0 | 0 |

Il gruppo clean successivo W13–W15 non contiene alcun quasi-zero in questa griglia; tutti i due quasi-zero clean appartengono al gruppo originario W10–W12. I conteggi sono descrittivi e non un confronto inferenziale fra coorti o una frequenza di mercato.

### 7.2 Le sei celle interessate, per ε ≥ 1e-11 bps

| W | Symbol | Cella | n | Zero esatto → banda | Near neg/pos | Fuori banda prima → dopo | R prima → dopo | ΔR pp | R_out prima → dopo | ΔR_out pp | D num / D qual invariati |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | CT/USDT | ASK:1s | 51 | 16 → 17 | 1/0 | 35 → 34 | 45.098039% → 43.137255% | -1.960784 | 65.714286% → 64.705882% | -1.008403 | PASS / NOT_EVALUABLE |
| W04 | ZRO/USDT | ASK:5s | 105 | 3 → 4 | 1/0 | 102 → 101 | 54.285714% → 53.333333% | -0.952381 | 55.882353% → 55.445545% | -0.436808 | FAIL / FAIL |
| W04 | ZRO/USDT | BID:1s | 114 | 19 → 20 | 1/0 | 95 → 94 | 37.719298% → 36.842105% | -0.877193 | 45.263158% → 44.680851% | -0.582307 | PASS / PASS |
| W06 | INJ/USDT | ASK:1s | 72 | 10 → 11 | 0/1 | 62 → 61 | 36.111111% → 36.111111% | +0.000000 | 41.935484% → 42.622951% | +0.687467 | PASS / PASS |
| W06 | INJ/USDT | ASK:5s | 68 | 2 → 3 | 0/1 | 66 → 65 | 54.411765% → 54.411765% | +0.000000 | 56.060606% → 56.923077% | +0.862471 | FAIL / FAIL |
| W12 | LYN/USDT | BID:5s | 34 | 2 → 4 | 1/1 | 32 → 30 | 50.000000% → 47.058824% | -2.941176 | 53.125000% → 53.333333% | +0.208333 | PASS / PASS |

CT ASK/1s rimane D qual NOT_EVALUABLE per la durata della prima calibrazione (~15 minuti). ZRO BID/1s della seconda sessione rimane D qual PASS, con campioni e durata sufficienti nel replay. Nessuno dei due è un nuovo esito di campagna. Per INJ la rimozione di un positivo aumenta R_out pur lasciando invariato R sul totale; quindi il rapporto condizionato non ha la monotonicità del rapporto negativo sul totale.

LYN BID/5s: 17 negativi, 2 zeri, 15 positivi a epsilon=0; alle bande ≥1e-11 diventano 16 negativi, 4 in banda, 14 positivi. R passa da 0.50 a 0.470588235294, sempre D num PASS; R_out passa da 17/32 a 16/30, leggermente crescente. Le altre celle del mercato non cambiano: esito ufficiale LYN FAIL per D BID/1s e ASK/5s. MOVR/USELESS/MBG/SAND restano NOT_EVALUABLE. Nessuna epsilon produce una promozione storica.

Valori aggregati quasi-zero e mediane non sono intercambiabili: per esempio la mediana R2 INJ ASK/1s (~5.6666e-13) o LYN BID/5s (~−8.4777e-13) nel precedente report non implica un’osservazione individuale di quella magnitudine. I sette valori individuali qui contati sono tutti sopra 1e-12 bps; si osservano direttamente nel journal.

## 8. Zero esatto, quasi-zero e verifica indipendente

**A — Zero esatto:** 238 valori x==0 (incluso −0.0) nelle 60 celle. **B — Quasi-zero:** solo i nonzero che rientrano nelle bande fissate; sette alle quattro bande maggiori, zero alle quattro minori. **C — Rumore floating-point dimostrato:** non viene attribuita automaticamente questa etichetta a B.

Per la verifica indipendente si caricano i medesimi raw/summary con il loader pubblico, si seleziona il futuro book secondo il contratto v1 (`quote_distance_fill_proxy.py:472–492`: bisect wall time, lag massimo 250 ms, indice dopo il trade, medesima generation e lineage) e si riproduce il valore con la funzione pubblica `post_fill_move_bps()`. Nessun helper privato importato. Si riconciliano **1663/1663** validi e **351/351** mancanti; zero mismatch. Questo è un controllo aritmetico, non un’esecuzione del gate.

Il riferimento indipendente è **razionale esatto**, tramite `Fraction` applicato agli stessi operandi binary64 originali: BID `(future_mid-entry_mid)*10000/fill_price`; ASK cambia il segno. È l’espressione algebrica di gross markout meno entry edge (`pair_metrics_updated.py:755–778, 841–870`) senza roundoff delle operazioni intermedie. La verifica isola l’aritmetica finale, non sostituisce il mid originale con un nuovo modello di prezzo.

| W / Symbol / Cella | Trade raw index | Future book index | Fill price float | Entry mid float | Future mid float | x salvato bps | Razionale esatto bps (arrotondato per display) | \|errore aritmetica\| bps |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 CT/USDT ASK:1s | 40028 | 40069 | 0.384165215 | 0.3838 | 0.38380000000000003 | -1.4441781104324036e-12 | -1.4449811972501942e-12 | 8.0308681779057305e-16 |
| W04 ZRO/USDT ASK:5s | 6198 | 6407 | 2.182304495 | 2.18165 | 2.1816500000000003 | -2.034816759532987e-12 | -2.0349553000854845e-12 | 1.3854055249743551e-16 |
| W06 INJ/USDT ASK:1s | 32499 | 32567 | 7.83985125 | 7.8455 | 7.8454999999999995 | 1.1333156635373598e-12 | 1.132902132167527e-12 | 4.135313698326836e-16 |
| W04 ZRO/USDT BID:1s | 37246 | 37306 | 2.1947413800000004 | 2.1941 | 2.1940999999999997 | -2.0232704400768853e-12 | -2.0234238707891063e-12 | 1.5343071222124227e-16 |
| W06 INJ/USDT ASK:5s | 45257 | 45540 | 7.885364899999999 | 7.8875 | 7.887499999999999 | 1.1266543253896089e-12 | 1.1263631182117207e-12 | 2.912071778881241e-16 |
| W12 LYN/USDT BID:5s | 48710 | 48984 | 0.0201589505 | 0.020159999999999997 | 0.02016 | 1.7210677327739177e-12 | 1.721045424439935e-12 | 2.2308333982706726e-17 |
| W12 LYN/USDT BID:5s | 80353 | 80614 | 0.0204588605 | 0.020445 | 0.020444999999999998 | -1.695532603207539e-12 | -1.6958163197572096e-12 | 2.8371654967049264e-16 |

La tabella include **tutti e sette** i quasi-zero, non un campione scelto per un risultato favorevole. Ogni riferimento razionale è nonzero e conserva il segno; i mid di ingresso/futuro differiscono di una ULP nei sette casi. La differenza massima fra R2 e il riferimento è 8.0308681779057305e-16 bps, molto inferiore alla magnitudine dei quasi-zero. Nessun nonzero di questi sette è dimostrato come prodotto esclusivo dell’aritmetica finale applicata a un riferimento esattamente nullo.

Questo **non esclude** rumore introdotto prima, nella rappresentazione delle quotazioni o nel calcolo del mid `(bid+ask)/2`, né prova che un mid differente di una ULP abbia significato economico. Non si ricostruiscono qui prezzi decimali exchange storicamente autorevoli/tick né si certifica la formazione dei mid. L’attribuzione causale completa a floating-point rimane **NOT_VERIFIED**. Nessun bug dichiarato o correzione automatica: A e B sono misure; C richiede un ulteriore confronto end-to-end dagli operandi di prezzo originari.

## 9. Limiti e prossimo passo di ricerca

- La calibrazione riusa replay audit-only congelati: i nove R2 storici rimangono assenti, non sono rimpiazzati con nuove evidenze di campagna. Zero celle non ricostruibili **per questo addendum**, dato che i journal precedenti sono ancora disponibili e hash-coerenti.
- Tre finestre clean conservano il path journal dichiarato assente ma contenuto verificato. È mantenuta la distinzione; non si modifica il report originale.
- Sette occorrenze e sessanta celle selezionate non stimano una distribuzione universale né errori economici. I 1663 validi non sono IID: orizzonti e lati condividono fill/capture e le sessioni si riferiscono a regimi limitati.
- Epsilon numerica in bps non è tick, costo, spread minimo eseguibile o soglia economica. Tick storici autorevoli rimangono NOT_VERIFIED. PASS di D non è PASS del gate completo; tutte le finestre conservano lo stato registrato.
- Il riferimento esatto controlla soltanto gli stessi prezzi/mid float già costruiti. Un errore aritmetico finale piccolo è misurato; non basta ad attribuire a roundoff l’intero valore né a dimostrare la sua rilevanza economica.

**Prossimo passo raccomandato:** se si decide di approfondire la semantica numerica, preregistrare un confronto end-to-end sui medesimi prezzi bid/ask originali, mantenendo distinti valore decimal serializzato, rappresentazione binary64, costruzione del mid e operazioni del post-fill. Accompagnare l’eventuale studio con precisioni/tick storici autorevoli e una nuova decisione metodologica esplicita. Questo addendum non avvia tale studio, non sceglie epsilon e non propone automaticamente Gate v2.

## 10. Test e verifica finale

| Controllo | Esito |
| --- | --- |
| Baseline prima dell’analisi | 2708/2708 OK (151.508 s) |
| Focused pytest, -B e -p no:cacheprovider | 28 passed (0.18 s) |
| Nuovo processo PYTHONHASHSEED=0 | 28 passed (0.17 s) |
| Nuovo processo PYTHONHASHSEED=12345 | 28 passed (0.18 s) |
| Confronto risultati serializzati in processi/hash seed distinti | Identici (test deterministico incluso) |
| Suite offline completa finale | 2736/2736 OK (152.842 s); +28 nuovi test |
| Epsilon=0 vs precedente audit / R2 target | 60/60 MATCH, 24 originali + 36 replay |
| Riproduzione originale con stessi operandi/futuro | 1663/1663 validi; 351/351 missing; zero mismatch |
| Classificazioni D cambiate per le otto epsilon | 0 D num; 0 D qual |
| Protezione byte dei file preesistenti e dei replay precedenti | SHA-256 invariati; diff utente preservati |
| Git diff --check / staging | Verificati; solo tre nuovi file autorizzati |

La prima esecuzione della suite finale è rimasta interrotta senza riepilogo e non è conteggiata come verde; il risultato sopra è una nuova esecuzione completa. Nessun test preesistente modificato, indebolito o escluso.

Un solo commit autorizzato: `research: audit numerical near-zero sensitivity in post-fill moves`. Nessun push. Conferme di scope:

```text
DISCOVERY_GATE_V1 UNCHANGED
R2 UNCHANGED
NO NEW CAPTURE
NO ECONOMIC EDGE CLAIM
RECOVERY NOT STARTED
NO PUSH
```

GATE_CONFIG, campagne, prescreen, TTL, batch size, registry, raw, summary, report, journal, cache/state, OMS/Paper/Risk e roadmap invariati; nessuna rete, API, exchange, WebSocket, ordine o nuova strategia. Il gate ufficiale non è rieseguito con nuove soglie. I due diff locali iniziali restano non staged.

## Appendice A. Tutte le distribuzioni, otto bande per cella

`Neg/≈/Pos` sono i tre conteggi (≈ include gli zeri esatti); n_valid e Missing sono nella tabella §6 e non cambiano con epsilon. `Fuori` è Neg+Pos. `z_ε` è la frazione nella banda. Delta sono pp rispetto a epsilon=0; NOT_EVALUABLE significa denominatore zero, mai un valore inventato. D num e D qual hanno le definizioni del §5. Tutti i numeri decisionali usano i float integrali; percentuali in display a sei decimali.

### CALIBRATION — replay precedenti, esplorativi

| W | Cella | ε bps | Neg/≈/Pos | Fuori | z_ε | Δz pp | R totale | ΔR pp | R fuori | ΔR fuori pp | D num | D qual |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | ASK:1s | 0 | 23/16/12 | 35 | 31.372549% | +0.000000 | 45.098039% | +0.000000 | 65.714286% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | ASK:1s | 1e-14 | 23/16/12 | 35 | 31.372549% | +0.000000 | 45.098039% | +0.000000 | 65.714286% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | ASK:1s | 1e-13 | 23/16/12 | 35 | 31.372549% | +0.000000 | 45.098039% | +0.000000 | 65.714286% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | ASK:1s | 1e-12 | 23/16/12 | 35 | 31.372549% | +0.000000 | 45.098039% | +0.000000 | 65.714286% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | ASK:1s | 1e-11 | 22/17/12 | 34 | 33.333333% | +1.960784 | 43.137255% | -1.960784 | 64.705882% | -1.008403 | PASS | NOT_EVALUABLE |
| W01 | ASK:1s | 1e-10 | 22/17/12 | 34 | 33.333333% | +1.960784 | 43.137255% | -1.960784 | 64.705882% | -1.008403 | PASS | NOT_EVALUABLE |
| W01 | ASK:1s | 1e-09 | 22/17/12 | 34 | 33.333333% | +1.960784 | 43.137255% | -1.960784 | 64.705882% | -1.008403 | PASS | NOT_EVALUABLE |
| W01 | ASK:1s | 1e-08 | 22/17/12 | 34 | 33.333333% | +1.960784 | 43.137255% | -1.960784 | 64.705882% | -1.008403 | PASS | NOT_EVALUABLE |
| W01 | ASK:5s | 0 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | ASK:5s | 1e-14 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | ASK:5s | 1e-13 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | ASK:5s | 1e-12 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | ASK:5s | 1e-11 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | ASK:5s | 1e-10 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | ASK:5s | 1e-09 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | ASK:5s | 1e-08 | 27/6/18 | 45 | 11.764706% | +0.000000 | 52.941176% | +0.000000 | 60.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:1s | 0 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:1s | 1e-14 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:1s | 1e-13 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:1s | 1e-12 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:1s | 1e-11 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:1s | 1e-10 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:1s | 1e-09 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:1s | 1e-08 | 23/28/13 | 36 | 43.750000% | +0.000000 | 35.937500% | +0.000000 | 63.888889% | +0.000000 | PASS | NOT_EVALUABLE |
| W01 | BID:5s | 0 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:5s | 1e-14 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:5s | 1e-13 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:5s | 1e-12 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:5s | 1e-11 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:5s | 1e-10 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:5s | 1e-09 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W01 | BID:5s | 1e-08 | 29/8/17 | 46 | 14.814815% | +0.000000 | 53.703704% | +0.000000 | 63.043478% | +0.000000 | FAIL | NOT_EVALUABLE |
| W02 | ASK:1s | 0 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:1s | 1e-14 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:1s | 1e-13 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:1s | 1e-12 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:1s | 1e-11 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:1s | 1e-10 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:1s | 1e-09 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:1s | 1e-08 | 1/3/0 | 1 | 75.000000% | +0.000000 | 25.000000% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 0 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 1e-14 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 1e-13 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 1e-12 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 1e-11 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 1e-10 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 1e-09 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | ASK:5s | 1e-08 | 1/2/0 | 1 | 66.666667% | +0.000000 | 33.333333% | +0.000000 | 100.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 0 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 1e-14 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 1e-13 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 1e-12 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 1e-11 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 1e-10 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 1e-09 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:1s | 1e-08 | 0/6/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 0 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 1e-14 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 1e-13 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 1e-12 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 1e-11 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 1e-10 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 1e-09 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W02 | BID:5s | 1e-08 | 0/2/2 | 2 | 50.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 0 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 1e-14 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 1e-13 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 1e-12 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 1e-11 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 1e-10 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 1e-09 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:1s | 1e-08 | 13/15/9 | 22 | 40.540541% | +0.000000 | 35.135135% | +0.000000 | 59.090909% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 0 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 1e-14 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 1e-13 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 1e-12 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 1e-11 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 1e-10 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 1e-09 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | ASK:5s | 1e-08 | 13/4/12 | 25 | 13.793103% | +0.000000 | 44.827586% | +0.000000 | 52.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 0 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 1e-14 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 1e-13 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 1e-12 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 1e-11 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 1e-10 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 1e-09 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:1s | 1e-08 | 16/13/11 | 27 | 32.500000% | +0.000000 | 40.000000% | +0.000000 | 59.259259% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 0 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 1e-14 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 1e-13 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 1e-12 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 1e-11 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 1e-10 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 1e-09 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W03 | BID:5s | 1e-08 | 16/6/15 | 31 | 16.216216% | +0.000000 | 43.243243% | +0.000000 | 51.612903% | +0.000000 | PASS | NOT_EVALUABLE |
| W04 | ASK:1s | 0 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:1s | 1e-14 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:1s | 1e-13 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:1s | 1e-12 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:1s | 1e-11 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:1s | 1e-10 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:1s | 1e-09 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:1s | 1e-08 | 52/11/39 | 91 | 10.784314% | +0.000000 | 50.980392% | +0.000000 | 57.142857% | +0.000000 | FAIL | FAIL |
| W04 | ASK:5s | 0 | 57/3/45 | 102 | 2.857143% | +0.000000 | 54.285714% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W04 | ASK:5s | 1e-14 | 57/3/45 | 102 | 2.857143% | +0.000000 | 54.285714% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W04 | ASK:5s | 1e-13 | 57/3/45 | 102 | 2.857143% | +0.000000 | 54.285714% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W04 | ASK:5s | 1e-12 | 57/3/45 | 102 | 2.857143% | +0.000000 | 54.285714% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W04 | ASK:5s | 1e-11 | 56/4/45 | 101 | 3.809524% | +0.952381 | 53.333333% | -0.952381 | 55.445545% | -0.436808 | FAIL | FAIL |
| W04 | ASK:5s | 1e-10 | 56/4/45 | 101 | 3.809524% | +0.952381 | 53.333333% | -0.952381 | 55.445545% | -0.436808 | FAIL | FAIL |
| W04 | ASK:5s | 1e-09 | 56/4/45 | 101 | 3.809524% | +0.952381 | 53.333333% | -0.952381 | 55.445545% | -0.436808 | FAIL | FAIL |
| W04 | ASK:5s | 1e-08 | 56/4/45 | 101 | 3.809524% | +0.952381 | 53.333333% | -0.952381 | 55.445545% | -0.436808 | FAIL | FAIL |
| W04 | BID:1s | 0 | 43/19/52 | 95 | 16.666667% | +0.000000 | 37.719298% | +0.000000 | 45.263158% | +0.000000 | PASS | PASS |
| W04 | BID:1s | 1e-14 | 43/19/52 | 95 | 16.666667% | +0.000000 | 37.719298% | +0.000000 | 45.263158% | +0.000000 | PASS | PASS |
| W04 | BID:1s | 1e-13 | 43/19/52 | 95 | 16.666667% | +0.000000 | 37.719298% | +0.000000 | 45.263158% | +0.000000 | PASS | PASS |
| W04 | BID:1s | 1e-12 | 43/19/52 | 95 | 16.666667% | +0.000000 | 37.719298% | +0.000000 | 45.263158% | +0.000000 | PASS | PASS |
| W04 | BID:1s | 1e-11 | 42/20/52 | 94 | 17.543860% | +0.877193 | 36.842105% | -0.877193 | 44.680851% | -0.582307 | PASS | PASS |
| W04 | BID:1s | 1e-10 | 42/20/52 | 94 | 17.543860% | +0.877193 | 36.842105% | -0.877193 | 44.680851% | -0.582307 | PASS | PASS |
| W04 | BID:1s | 1e-09 | 42/20/52 | 94 | 17.543860% | +0.877193 | 36.842105% | -0.877193 | 44.680851% | -0.582307 | PASS | PASS |
| W04 | BID:1s | 1e-08 | 42/20/52 | 94 | 17.543860% | +0.877193 | 36.842105% | -0.877193 | 44.680851% | -0.582307 | PASS | PASS |
| W04 | BID:5s | 0 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W04 | BID:5s | 1e-14 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W04 | BID:5s | 1e-13 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W04 | BID:5s | 1e-12 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W04 | BID:5s | 1e-11 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W04 | BID:5s | 1e-10 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W04 | BID:5s | 1e-09 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W04 | BID:5s | 1e-08 | 43/5/61 | 104 | 4.587156% | +0.000000 | 39.449541% | +0.000000 | 41.346154% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 0 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 1e-14 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 1e-13 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 1e-12 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 1e-11 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 1e-10 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 1e-09 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:1s | 1e-08 | 1/4/7 | 8 | 33.333333% | +0.000000 | 8.333333% | +0.000000 | 12.500000% | +0.000000 | PASS | PASS |
| W05 | ASK:5s | 0 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | ASK:5s | 1e-14 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | ASK:5s | 1e-13 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | ASK:5s | 1e-12 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | ASK:5s | 1e-11 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | ASK:5s | 1e-10 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | ASK:5s | 1e-09 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | ASK:5s | 1e-08 | 2/0/5 | 7 | 0.000000% | +0.000000 | 28.571429% | +0.000000 | 28.571429% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 0 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 1e-14 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 1e-13 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 1e-12 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 1e-11 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 1e-10 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 1e-09 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:1s | 1e-08 | 4/3/1 | 5 | 37.500000% | +0.000000 | 50.000000% | +0.000000 | 80.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W05 | BID:5s | 0 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W05 | BID:5s | 1e-14 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W05 | BID:5s | 1e-13 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W05 | BID:5s | 1e-12 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W05 | BID:5s | 1e-11 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W05 | BID:5s | 1e-10 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W05 | BID:5s | 1e-09 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W05 | BID:5s | 1e-08 | 4/1/1 | 5 | 16.666667% | +0.000000 | 66.666667% | +0.000000 | 80.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W06 | ASK:1s | 0 | 26/10/36 | 62 | 13.888889% | +0.000000 | 36.111111% | +0.000000 | 41.935484% | +0.000000 | PASS | PASS |
| W06 | ASK:1s | 1e-14 | 26/10/36 | 62 | 13.888889% | +0.000000 | 36.111111% | +0.000000 | 41.935484% | +0.000000 | PASS | PASS |
| W06 | ASK:1s | 1e-13 | 26/10/36 | 62 | 13.888889% | +0.000000 | 36.111111% | +0.000000 | 41.935484% | +0.000000 | PASS | PASS |
| W06 | ASK:1s | 1e-12 | 26/10/36 | 62 | 13.888889% | +0.000000 | 36.111111% | +0.000000 | 41.935484% | +0.000000 | PASS | PASS |
| W06 | ASK:1s | 1e-11 | 26/11/35 | 61 | 15.277778% | +1.388889 | 36.111111% | +0.000000 | 42.622951% | +0.687467 | PASS | PASS |
| W06 | ASK:1s | 1e-10 | 26/11/35 | 61 | 15.277778% | +1.388889 | 36.111111% | +0.000000 | 42.622951% | +0.687467 | PASS | PASS |
| W06 | ASK:1s | 1e-09 | 26/11/35 | 61 | 15.277778% | +1.388889 | 36.111111% | +0.000000 | 42.622951% | +0.687467 | PASS | PASS |
| W06 | ASK:1s | 1e-08 | 26/11/35 | 61 | 15.277778% | +1.388889 | 36.111111% | +0.000000 | 42.622951% | +0.687467 | PASS | PASS |
| W06 | ASK:5s | 0 | 37/2/29 | 66 | 2.941176% | +0.000000 | 54.411765% | +0.000000 | 56.060606% | +0.000000 | FAIL | FAIL |
| W06 | ASK:5s | 1e-14 | 37/2/29 | 66 | 2.941176% | +0.000000 | 54.411765% | +0.000000 | 56.060606% | +0.000000 | FAIL | FAIL |
| W06 | ASK:5s | 1e-13 | 37/2/29 | 66 | 2.941176% | +0.000000 | 54.411765% | +0.000000 | 56.060606% | +0.000000 | FAIL | FAIL |
| W06 | ASK:5s | 1e-12 | 37/2/29 | 66 | 2.941176% | +0.000000 | 54.411765% | +0.000000 | 56.060606% | +0.000000 | FAIL | FAIL |
| W06 | ASK:5s | 1e-11 | 37/3/28 | 65 | 4.411765% | +1.470588 | 54.411765% | +0.000000 | 56.923077% | +0.862471 | FAIL | FAIL |
| W06 | ASK:5s | 1e-10 | 37/3/28 | 65 | 4.411765% | +1.470588 | 54.411765% | +0.000000 | 56.923077% | +0.862471 | FAIL | FAIL |
| W06 | ASK:5s | 1e-09 | 37/3/28 | 65 | 4.411765% | +1.470588 | 54.411765% | +0.000000 | 56.923077% | +0.862471 | FAIL | FAIL |
| W06 | ASK:5s | 1e-08 | 37/3/28 | 65 | 4.411765% | +1.470588 | 54.411765% | +0.000000 | 56.923077% | +0.862471 | FAIL | FAIL |
| W06 | BID:1s | 0 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:1s | 1e-14 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:1s | 1e-13 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:1s | 1e-12 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:1s | 1e-11 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:1s | 1e-10 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:1s | 1e-09 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:1s | 1e-08 | 24/3/37 | 61 | 4.687500% | +0.000000 | 37.500000% | +0.000000 | 39.344262% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 0 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 1e-14 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 1e-13 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 1e-12 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 1e-11 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 1e-10 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 1e-09 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W06 | BID:5s | 1e-08 | 21/4/38 | 59 | 6.349206% | +0.000000 | 33.333333% | +0.000000 | 35.593220% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 0 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 1e-14 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 1e-13 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 1e-12 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 1e-11 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 1e-10 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 1e-09 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:1s | 1e-08 | 4/1/9 | 13 | 7.142857% | +0.000000 | 28.571429% | +0.000000 | 30.769231% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 0 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 1e-14 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 1e-13 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 1e-12 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 1e-11 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 1e-10 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 1e-09 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | ASK:5s | 1e-08 | 4/0/6 | 10 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 0 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 1e-14 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 1e-13 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 1e-12 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 1e-11 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 1e-10 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 1e-09 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:1s | 1e-08 | 3/3/6 | 9 | 25.000000% | +0.000000 | 25.000000% | +0.000000 | 33.333333% | +0.000000 | PASS | PASS |
| W07 | BID:5s | 0 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W07 | BID:5s | 1e-14 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W07 | BID:5s | 1e-13 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W07 | BID:5s | 1e-12 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W07 | BID:5s | 1e-11 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W07 | BID:5s | 1e-10 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W07 | BID:5s | 1e-09 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W07 | BID:5s | 1e-08 | 3/0/6 | 9 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W08 | ASK:1s | 0 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:1s | 1e-14 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:1s | 1e-13 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:1s | 1e-12 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:1s | 1e-11 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:1s | 1e-10 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:1s | 1e-09 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:1s | 1e-08 | 18/1/11 | 29 | 3.333333% | +0.000000 | 60.000000% | +0.000000 | 62.068966% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 0 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 1e-14 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 1e-13 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 1e-12 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 1e-11 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 1e-10 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 1e-09 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | ASK:5s | 1e-08 | 19/0/10 | 29 | 0.000000% | +0.000000 | 65.517241% | +0.000000 | 65.517241% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 0 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 1e-14 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 1e-13 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 1e-12 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 1e-11 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 1e-10 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 1e-09 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:1s | 1e-08 | 24/0/6 | 30 | 0.000000% | +0.000000 | 80.000000% | +0.000000 | 80.000000% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 0 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 1e-14 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 1e-13 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 1e-12 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 1e-11 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 1e-10 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 1e-09 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W08 | BID:5s | 1e-08 | 20/0/10 | 30 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | FAIL |
| W09 | ASK:1s | 0 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:1s | 1e-14 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:1s | 1e-13 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:1s | 1e-12 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:1s | 1e-11 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:1s | 1e-10 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:1s | 1e-09 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:1s | 1e-08 | 1/1/3 | 4 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | 25.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 0 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 1e-14 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 1e-13 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 1e-12 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 1e-11 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 1e-10 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 1e-09 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | ASK:5s | 1e-08 | 1/0/4 | 5 | 0.000000% | +0.000000 | 20.000000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W09 | BID:1s | 0 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:1s | 1e-14 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:1s | 1e-13 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:1s | 1e-12 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:1s | 1e-11 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:1s | 1e-10 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:1s | 1e-09 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:1s | 1e-08 | 7/0/3 | 10 | 0.000000% | +0.000000 | 70.000000% | +0.000000 | 70.000000% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 0 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 1e-14 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 1e-13 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 1e-12 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 1e-11 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 1e-10 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 1e-09 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W09 | BID:5s | 1e-08 | 8/0/3 | 11 | 0.000000% | +0.000000 | 72.727273% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |

### CLEAN_TEST — originali, gruppi distinti tramite W10–W12 / W13–W15

| W | Cella | ε bps | Neg/≈/Pos | Fuori | z_ε | Δz pp | R totale | ΔR pp | R fuori | ΔR fuori pp | D num | D qual |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W10 | ASK:1s | 0 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:1s | 1e-14 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:1s | 1e-13 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:1s | 1e-12 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:1s | 1e-11 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:1s | 1e-10 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:1s | 1e-09 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:1s | 1e-08 | 15/1/5 | 20 | 4.761905% | +0.000000 | 71.428571% | +0.000000 | 75.000000% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 0 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 1e-14 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 1e-13 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 1e-12 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 1e-11 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 1e-10 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 1e-09 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | ASK:5s | 1e-08 | 13/0/8 | 21 | 0.000000% | +0.000000 | 61.904762% | +0.000000 | 61.904762% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 0 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 1e-14 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 1e-13 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 1e-12 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 1e-11 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 1e-10 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 1e-09 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:1s | 1e-08 | 20/2/12 | 32 | 5.882353% | +0.000000 | 58.823529% | +0.000000 | 62.500000% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 0 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 1e-14 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 1e-13 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 1e-12 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 1e-11 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 1e-10 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 1e-09 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W10 | BID:5s | 1e-08 | 19/0/15 | 34 | 0.000000% | +0.000000 | 55.882353% | +0.000000 | 55.882353% | +0.000000 | FAIL | FAIL |
| W11 | ASK:1s | 0 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:1s | 1e-14 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:1s | 1e-13 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:1s | 1e-12 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:1s | 1e-11 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:1s | 1e-10 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:1s | 1e-09 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:1s | 1e-08 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 0 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 1e-14 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 1e-13 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 1e-12 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 1e-11 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 1e-10 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 1e-09 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | ASK:5s | 1e-08 | 1/0/2 | 3 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 0 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 1e-14 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 1e-13 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 1e-12 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 1e-11 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 1e-10 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 1e-09 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:1s | 1e-08 | 3/1/2 | 5 | 16.666667% | +0.000000 | 50.000000% | +0.000000 | 60.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W11 | BID:5s | 0 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W11 | BID:5s | 1e-14 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W11 | BID:5s | 1e-13 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W11 | BID:5s | 1e-12 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W11 | BID:5s | 1e-11 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W11 | BID:5s | 1e-10 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W11 | BID:5s | 1e-09 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W11 | BID:5s | 1e-08 | 6/0/1 | 7 | 0.000000% | +0.000000 | 85.714286% | +0.000000 | 85.714286% | +0.000000 | FAIL | NOT_EVALUABLE |
| W12 | ASK:1s | 0 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:1s | 1e-14 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:1s | 1e-13 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:1s | 1e-12 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:1s | 1e-11 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:1s | 1e-10 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:1s | 1e-09 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:1s | 1e-08 | 17/14/12 | 29 | 32.558140% | +0.000000 | 39.534884% | +0.000000 | 58.620690% | +0.000000 | PASS | PASS |
| W12 | ASK:5s | 0 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | ASK:5s | 1e-14 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | ASK:5s | 1e-13 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | ASK:5s | 1e-12 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | ASK:5s | 1e-11 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | ASK:5s | 1e-10 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | ASK:5s | 1e-09 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | ASK:5s | 1e-08 | 24/8/9 | 33 | 19.512195% | +0.000000 | 58.536585% | +0.000000 | 72.727273% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 0 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 1e-14 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 1e-13 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 1e-12 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 1e-11 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 1e-10 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 1e-09 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:1s | 1e-08 | 20/10/6 | 26 | 27.777778% | +0.000000 | 55.555556% | +0.000000 | 76.923077% | +0.000000 | FAIL | FAIL |
| W12 | BID:5s | 0 | 17/2/15 | 32 | 5.882353% | +0.000000 | 50.000000% | +0.000000 | 53.125000% | +0.000000 | PASS | PASS |
| W12 | BID:5s | 1e-14 | 17/2/15 | 32 | 5.882353% | +0.000000 | 50.000000% | +0.000000 | 53.125000% | +0.000000 | PASS | PASS |
| W12 | BID:5s | 1e-13 | 17/2/15 | 32 | 5.882353% | +0.000000 | 50.000000% | +0.000000 | 53.125000% | +0.000000 | PASS | PASS |
| W12 | BID:5s | 1e-12 | 17/2/15 | 32 | 5.882353% | +0.000000 | 50.000000% | +0.000000 | 53.125000% | +0.000000 | PASS | PASS |
| W12 | BID:5s | 1e-11 | 16/4/14 | 30 | 11.764706% | +5.882353 | 47.058824% | -2.941176 | 53.333333% | +0.208333 | PASS | PASS |
| W12 | BID:5s | 1e-10 | 16/4/14 | 30 | 11.764706% | +5.882353 | 47.058824% | -2.941176 | 53.333333% | +0.208333 | PASS | PASS |
| W12 | BID:5s | 1e-09 | 16/4/14 | 30 | 11.764706% | +5.882353 | 47.058824% | -2.941176 | 53.333333% | +0.208333 | PASS | PASS |
| W12 | BID:5s | 1e-08 | 16/4/14 | 30 | 11.764706% | +5.882353 | 47.058824% | -2.941176 | 53.333333% | +0.208333 | PASS | PASS |
| W13 | ASK:1s | 0 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:1s | 1e-14 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:1s | 1e-13 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:1s | 1e-12 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:1s | 1e-11 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:1s | 1e-10 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:1s | 1e-09 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:1s | 1e-08 | 4/0/2 | 6 | 0.000000% | +0.000000 | 66.666667% | +0.000000 | 66.666667% | +0.000000 | FAIL | NOT_EVALUABLE |
| W13 | ASK:5s | 0 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | ASK:5s | 1e-14 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | ASK:5s | 1e-13 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | ASK:5s | 1e-12 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | ASK:5s | 1e-11 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | ASK:5s | 1e-10 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | ASK:5s | 1e-09 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | ASK:5s | 1e-08 | 2/0/4 | 6 | 0.000000% | +0.000000 | 33.333333% | +0.000000 | 33.333333% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 0 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 1e-14 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 1e-13 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 1e-12 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 1e-11 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 1e-10 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 1e-09 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:1s | 1e-08 | 3/1/5 | 8 | 11.111111% | +0.000000 | 33.333333% | +0.000000 | 37.500000% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 0 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 1e-14 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 1e-13 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 1e-12 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 1e-11 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 1e-10 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 1e-09 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W13 | BID:5s | 1e-08 | 4/0/5 | 9 | 0.000000% | +0.000000 | 44.444444% | +0.000000 | 44.444444% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 0 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 1e-14 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 1e-13 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 1e-12 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 1e-11 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 1e-10 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 1e-09 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:1s | 1e-08 | 0/9/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 0 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 1e-14 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 1e-13 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 1e-12 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 1e-11 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 1e-10 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 1e-09 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | ASK:5s | 1e-08 | 0/5/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 0 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 1e-14 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 1e-13 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 1e-12 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 1e-11 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 1e-10 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 1e-09 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:1s | 1e-08 | 0/2/0 | 0 | 100.000000% | +0.000000 | 0.000000% | +0.000000 | NOT_EVALUABLE | NOT_EVALUABLE | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 0 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 1e-14 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 1e-13 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 1e-12 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 1e-11 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 1e-10 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 1e-09 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W14 | BID:5s | 1e-08 | 0/0/1 | 1 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | 0.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:1s | 0 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:1s | 1e-14 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:1s | 1e-13 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:1s | 1e-12 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:1s | 1e-11 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:1s | 1e-10 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:1s | 1e-09 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:1s | 1e-08 | 3/0/1 | 4 | 0.000000% | +0.000000 | 75.000000% | +0.000000 | 75.000000% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | ASK:5s | 0 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:5s | 1e-14 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:5s | 1e-13 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:5s | 1e-12 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:5s | 1e-11 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:5s | 1e-10 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:5s | 1e-09 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | ASK:5s | 1e-08 | 2/0/3 | 5 | 0.000000% | +0.000000 | 40.000000% | +0.000000 | 40.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 0 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 1e-14 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 1e-13 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 1e-12 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 1e-11 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 1e-10 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 1e-09 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:1s | 1e-08 | 1/3/4 | 5 | 37.500000% | +0.000000 | 12.500000% | +0.000000 | 20.000000% | +0.000000 | PASS | NOT_EVALUABLE |
| W15 | BID:5s | 0 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | BID:5s | 1e-14 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | BID:5s | 1e-13 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | BID:5s | 1e-12 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | BID:5s | 1e-11 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | BID:5s | 1e-10 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | BID:5s | 1e-09 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |
| W15 | BID:5s | 1e-08 | 5/0/4 | 9 | 0.000000% | +0.000000 | 55.555556% | +0.000000 | 55.555556% | +0.000000 | FAIL | NOT_EVALUABLE |

## Appendice B. SHA-256 delle fonti e dei replay riusati

Root repository `C:/Users/flavi/Documents/Python/Progetti/trading_bot`. Path sotto la root relativi; replay temporanei assoluti. Nessun percorso dichiarato è corretto silenziosamente; il precedente audit contiene il dettaglio completo del path variant e degli eventi. Gli hash senza dichiarazione storica indicano conservazione dei byte dell’audit, non una provenance storica inventata.

| Path | SHA-256 osservato | Stato |
| --- | --- | --- |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_audit_completed_data.json | `c7ab3cb459aa47e2cfb78aee090f7d4e72e5259471dbb337944d39caa6737a1e` | PRESERVED_PREVIOUS_AUDIT_BYTES |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/0069d3aa593746deae86b29a2ba06ee8/audit_r2.json | `00ddeec15ca7daec4957c5c4e15f7115d3a73f16ff858ccc931c8ced95df91f8` | HASH_RECORDED_NO_DECLARATION |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/0069d3aa593746deae86b29a2ba06ee8/audit_r2.ledger.jsonl | `38853fa21a54e667229b164379540437149427c747b665ae0551eb8f6ef2049c` | VERIFIED |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/0069d3aa593746deae86b29a2ba06ee8/audit_r2.md | `b6638da1269ea88b8189dfb78e1daa4c16cf2f33ff0d4ed9a02868b5bcfe130d` | PRESERVED_PREVIOUS_AUDIT_BYTES |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/13b854ad59b141bfa7bab89f70968f96/audit_r2.json | `1a2e5abefd4aa0907eb317c2f42f927b1bc5caf3576ba4468a0054dfa59b0514` | HASH_RECORDED_NO_DECLARATION |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/13b854ad59b141bfa7bab89f70968f96/audit_r2.ledger.jsonl | `e05ee5d36689ffedda89f28d307288aeb5a88895b246c68bffc651e2f174c474` | VERIFIED |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/13b854ad59b141bfa7bab89f70968f96/audit_r2.md | `5803fb2656ffe9aadddf82a1815e1f2ead53a511db3cedd914ef5f18b883b4e2` | PRESERVED_PREVIOUS_AUDIT_BYTES |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/c81e30571b5c4e3c9894876d958536c9/audit_r2.json | `68eeab87d89c2708993efd48b4965fa1341e6057424d3476c64269000ced3717` | HASH_RECORDED_NO_DECLARATION |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/c81e30571b5c4e3c9894876d958536c9/audit_r2.ledger.jsonl | `549136555e057ac139202a0289e9b090124a3a0037df19003dba19f45990903a` | VERIFIED |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/c81e30571b5c4e3c9894876d958536c9/audit_r2.md | `9e1a74d1104e12a308c01f5243c60ac4b971f98b9be70ef490f4d03f7be5fd1f` | PRESERVED_PREVIOUS_AUDIT_BYTES |
| C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/manifest.json | `4bfe984159c51fea3824968f998452cb36edd7d5c6e98832e55417ccbf7fe9b5` | PRESERVED_PREVIOUS_AUDIT_BYTES |
| research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.raw.jsonl | `d4fbe0893067cec62dceecb90055e24957f1c102b73afb30fc9cacced58bfa83` | VERIFIED |
| research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.summary.json | `b40c9f3accf3a50157a584c291837309711f414b71648d61cd70f85df8930979` | VERIFIED |
| research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.raw.jsonl | `843de395cba1ac63897637550203909692f8d168e2e8701f675ed903825c1823` | HASH_RECORDED_NO_DECLARATION |
| research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.summary.json | `8bf10b5ec68374571b97648bd987f9fac49061040e43b80e783d283e3b81316a` | VERIFIED |
| research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.raw.jsonl | `52252d0c147e6674daa06ad088e35d02ae02a53faa90231bfc8cb3e62b106340` | VERIFIED |
| research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.summary.json | `9e90c0d781086dae64889f298ca58b5d6ec55e9cc7b6d567fc85ca471ea3a9b9` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.raw.jsonl | `f2cb3a68dac729ec7e916cd6698ff9d96477b054c2fe13cbd38e63be8b0aad93` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.summary.json | `0a44bf321d87622a7157cd30a965de6684af9c5f0b182848fe17f255ae621152` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/prescreen_only.json | `b21ed2839276cb09261500419989ccb615e563b7b6afe90821bff551c19fdcbb` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.raw.jsonl | `f513b8cf7d8920f8d081f64f7e5cfc89390c6119ba6fd66c4bd5f106d2e6bf02` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.summary.json | `7096ed00ff031940f7786fb4c55bc02ed34be605d2947d80a2bd0d4b99ad2ba3` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/prescreen_only.json | `45c5589b53b8a69534f7a645c93570e4121abc06988718b69718461f9dcdde1c` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/r2.json | `2b9cae23494f55ee8ce2bf6cd0b4f8ffa5a420e62a29c7e5cde22b7e4f3995eb` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/r2.ledger.jsonl | `7fdad9edefbf8ad96dbb2034f59b41fdcc5d943f88ac701155e392388a4e33d9` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.raw.jsonl | `4f591a95840cdec3bfe03651a55367443e02335645eb60fd68c78bc3a80a721f` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.summary.json | `ee8b3b685f634b18e7125785057c5b242696e89d115cec852d664dd08ac4a610` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/prescreen_only.json | `7268ca9b4c26a066265a0d4258025f96bc11a78c0a8b7a7a2fdf9b19a5403ee0` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2/r2.json | `727f5f2226cf9c50b04bc9f7060f9957bbe639412d02922c4d8cbd27359b113e` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2/r2.ledger.jsonl | `e3e2b45f0ff52a581ce710883660583d9736325f96ca20c3eb31cd1b734181be` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/selector_batch1/pair_selection.json | `b4dd001d7abadbd6a40ece2121e20ec57a0b4c94e320da403517e6f2ce2395d2` | VERIFIED |
| research/outputs/mexc_spot_discovery_20261006_v1/state/exploration_registry.jsonl | `18a6e6c5d69d5e87a31649f1303f2a0f69c8bae7e97d8a989ac981953b775e46` | HASH_RECORDED_NO_DECLARATION |

Per le fonti degli eventi e i ledger la dichiarazione SHA coincide col digest osservato; i replay/doc precedenti sono confrontati con i digest già registrati e con un manifest di protezione acquisito prima dell’analisi. Tutti i file elencati restano invariati.

## Appendice C. Riproduzione

Leggere in sola lettura registry/config e il manifest del precedente audit; verificare SHA e identità. `read_reference_values()` riusa `stream_fill_metrics()` del precedente modulo e conserva soltanto i singoli post-fill della cella di riferimento. `window_profiles()` restituisce tutte le otto bande per ciascuna delle quattro celle, mantenendo cohort/window_id e la sufficienza della durata originale. Il modulo non scrive file e non richiama il gate evaluator.

La verifica indipendente usa il loader pubblico dei raw e `independent_arithmetic()` sugli stessi fill_price, pre_fill_mid e future.mid; non ricalcola fills/R2. La selezione del futuro viene riconciliata esattamente con i movimenti salvati. Eseguire i test nuovi con i comandi del task; ogni analisi deriva esclusivamente dai valori individuali, senza inferenze da mediane o aggregati. Non registrare risultati controfattuali né modificare le fonti.
